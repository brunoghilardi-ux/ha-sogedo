"""Client de l'agence en ligne SOGEDO (mon-compte.sogedo.fr).

Connexion : Azure AD B2C (politique B2C_1A_SIGNUP_SIGNIN), flux « authorization
code + PKCE » rejoué comme le fait le navigateur :
  1. GET  /authorize                  -> page de connexion (csrf + transId)
  2. POST /SelfAsserted               -> envoi e-mail / mot de passe
  3. GET  /api/CombinedSigninAndSignup/confirmed -> redirection avec ?code=
  4. POST /token                      -> jeton d'accès + jeton de rafraîchissement
Les données viennent ensuite de l'API JSON du portail (/api/...).
"""

from __future__ import annotations

import base64
from datetime import date
import hashlib
import logging
import re
import secrets
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

import aiohttp

from .const import (
    API_BASE,
    B2C_POLICY,
    B2C_TENANT,
    CLIENT_ID,
    LOGIN_HOST,
    PORTAL_ORIGIN,
    REDIRECT_URI,
    SCOPE,
)

_LOGGER = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Safari/605.1.15"
)
_TIMEOUT = aiohttp.ClientTimeout(total=30)
_AUTHORIZE_URL = f"{LOGIN_HOST}/{B2C_TENANT}/{B2C_POLICY}/oauth2/v2.0/authorize"
_TOKEN_URL = f"{LOGIN_HOST}/{B2C_TENANT}/{B2C_POLICY}/oauth2/v2.0/token"


class SogedoError(Exception):
    """Erreur générique SOGEDO."""


class SogedoAuthError(SogedoError):
    """Identifiants refusés ou connexion impossible."""


class SogedoApiError(SogedoError):
    """Réponse inattendue de l'API."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _api_date(value: date) -> str:
    # Le portail envoie les dates sous la forme « 2026, 12, 14 ».
    return f"{value.year}, {value.month:02d}, {value.day:02d}"


class SogedoClient:
    """Accès authentifié à l'API du portail SOGEDO."""

    def __init__(self, session: aiohttp.ClientSession, email: str, password: str) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._access_token: str | None = None
        self._expires_at = 0.0
        self._refresh_token: str | None = None

    # ------------------------------------------------------------------ auth
    async def async_login(self) -> None:
        """Connexion complète par le formulaire B2C."""
        verifier = _b64url(secrets.token_bytes(32))
        challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
        params = {
            "client_id": CLIENT_ID,
            "response_type": "code",
            "redirect_uri": REDIRECT_URI,
            "response_mode": "query",
            "scope": SCOPE,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": secrets.token_urlsafe(16),
            "nonce": secrets.token_urlsafe(16),
            "prompt": "login",
        }
        headers = {"User-Agent": _USER_AGENT, "Accept-Language": "fr-FR,fr;q=0.9"}

        # Session dédiée : B2C s'appuie sur ses propres cookies (x-ms-cpim-*).
        # quote_cookie=False : B2C refuse les valeurs mises entre guillemets par aiohttp.
        async with aiohttp.ClientSession(
            cookie_jar=aiohttp.CookieJar(quote_cookie=False), timeout=_TIMEOUT, headers=headers
        ) as login:
            async with login.get(_AUTHORIZE_URL, params=params) as resp:
                if resp.status != 200:
                    raise SogedoAuthError(f"Page de connexion indisponible ({resp.status})")
                page = await resp.text()
                authorize_url = str(resp.url)

            csrf = _search(r'"csrf":"([^"]+)"', page)
            trans_id = _search(r'"transId":"([^"]+)"', page)
            tenant_path = _search(r'"tenant":"([^"]+)"', page)
            policy = _search(r'"policy":"([^"]+)"', page)
            if not (csrf and trans_id and tenant_path and policy):
                raise SogedoAuthError("Formulaire de connexion SOGEDO non reconnu")

            query = f"tx={quote(trans_id, safe='')}&p={quote(policy, safe='')}"
            async with login.post(
                f"{LOGIN_HOST}{tenant_path}/SelfAsserted?{query}",
                data={
                    "request_type": "RESPONSE",
                    "signInName": self._email,
                    "password": self._password,
                    "rememberMe": "false",
                },
                headers={
                    "X-CSRF-TOKEN": csrf,
                    "X-Requested-With": "XMLHttpRequest",
                    "Origin": LOGIN_HOST,
                    "Referer": authorize_url,
                },
            ) as resp:
                body = await resp.text()
            status = _search(r'"status"\s*:\s*"?(\d+)', body)
            if status != "200":
                message = _search(r'"message"\s*:\s*"([^"]*)"', body)
                if message is None:
                    title = _search(r"<title>([^<]*)", body) or body[:120]
                    raise SogedoAuthError(
                        f"Réponse inattendue de SOGEDO (HTTP {resp.status}) : {title.strip()}"
                    )
                raise SogedoAuthError(f"Connexion refusée : {message}")

            next_url: str | None = (
                f"{LOGIN_HOST}{tenant_path}/api/CombinedSigninAndSignup/confirmed"
                f"?rememberMe=false&csrf_token={quote(csrf, safe='')}&{query}"
            )
            code: str | None = None
            for _ in range(6):
                async with login.get(
                    next_url, allow_redirects=False, headers={"Referer": authorize_url}
                ) as resp:
                    location = resp.headers.get("Location")
                if not location:
                    break
                if location.startswith(REDIRECT_URI):
                    parsed = urlparse(location)
                    values = parse_qs(parsed.query or parsed.fragment)
                    if "error" in values:
                        raise SogedoAuthError(
                            values.get("error_description", values["error"])[0]
                        )
                    code = values.get("code", [None])[0]
                    break
                next_url = location if location.startswith("http") else f"{LOGIN_HOST}{location}"
            if not code:
                raise SogedoAuthError("Aucun code d'autorisation reçu de SOGEDO")

        await self._async_token_request(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "code_verifier": verifier,
            }
        )
        _LOGGER.debug("Connexion SOGEDO réussie")

    async def _async_token_request(self, data: dict[str, str]) -> None:
        payload = {"client_id": CLIENT_ID, "scope": SCOPE, **data}
        # Le client B2C est de type « SPA » : l'en-tête Origin est obligatoire.
        async with self._session.post(
            _TOKEN_URL,
            data=payload,
            headers={"Origin": PORTAL_ORIGIN, "User-Agent": _USER_AGENT},
            timeout=_TIMEOUT,
        ) as resp:
            result = await resp.json(content_type=None)
            if resp.status != 200 or "access_token" not in result:
                raise SogedoAuthError(
                    result.get("error_description") or f"Jeton refusé ({resp.status})"
                )
        self._access_token = result["access_token"]
        self._expires_at = time.time() + int(result.get("expires_in", 3600))
        self._refresh_token = result.get("refresh_token") or self._refresh_token

    async def _async_ensure_token(self) -> str:
        if self._access_token and time.time() < self._expires_at - 120:
            return self._access_token
        if self._refresh_token:
            try:
                await self._async_token_request(
                    {"grant_type": "refresh_token", "refresh_token": self._refresh_token}
                )
                return self._access_token  # type: ignore[return-value]
            except (SogedoAuthError, aiohttp.ClientError) as err:
                _LOGGER.debug("Rafraîchissement SOGEDO impossible (%s), reconnexion", err)
                self._refresh_token = None
        await self.async_login()
        return self._access_token  # type: ignore[return-value]

    # ------------------------------------------------------------------- api
    async def _async_get(self, path: str, params: dict[str, str] | None = None) -> Any:
        for attempt in range(2):
            token = await self._async_ensure_token()
            async with self._session.get(
                f"{API_BASE}/{path}",
                params=params,
                headers={"Authorization": f"Bearer {token}", "User-Agent": _USER_AGENT},
                timeout=_TIMEOUT,
            ) as resp:
                if resp.status == 401 and attempt == 0:
                    self._access_token = None
                    self._refresh_token = None
                    continue
                if resp.status != 200:
                    raise SogedoApiError(f"{path} : HTTP {resp.status}")
                return await resp.json(content_type=None)
        raise SogedoAuthError("Accès refusé par l'API SOGEDO")

    async def async_get_contact_id(self) -> str:
        data = await self._async_get(f"Contacts/GetContactsByEmail/{quote(self._email)}")
        contacts = data if isinstance(data, list) else [data]
        for contact in contacts:
            if isinstance(contact, dict) and contact.get("contactId"):
                return contact["contactId"]
        raise SogedoApiError("Aucun contact associé à ce compte")

    async def async_get_subscriptions(self, contact_id: str) -> list[dict[str, Any]]:
        data = await self._async_get(f"Contacts/getSubscriptions/{contact_id}")
        return [s for s in (data or []) if isinstance(s, dict) and s.get("id")]

    async def async_get_daily(self, subscription_id: str, start: date, end: date) -> list[dict]:
        return await self._async_get(
            f"Consumption/GetDailyMeterConsumption/{subscription_id}",
            {"startDate": _api_date(start), "endDate": _api_date(end)},
        ) or []

    async def async_get_all_meter(self, subscription_id: str) -> list[dict]:
        return await self._async_get(f"Consumption/GetAllConsumptionsMeter/{subscription_id}") or []


def _search(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text)
    return match.group(1) if match else None
