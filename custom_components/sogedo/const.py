"""Constantes de l'intégration SOGEDO."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "sogedo"

# Portail client (agence en ligne) et fournisseur d'identité Azure AD B2C
LOGIN_HOST = "https://login.mon-compte.sogedo.fr"
B2C_TENANT = "aelb2cprod.onmicrosoft.com"
B2C_POLICY = "B2C_1A_SIGNUP_SIGNIN"
CLIENT_ID = "f2889c1f-a3a8-486a-9465-9e279e83ae18"
PORTAL_ORIGIN = "https://mon-compte.sogedo.fr"
REDIRECT_URI = f"{PORTAL_ORIGIN}/auth"
SCOPE = (
    "openid profile offline_access "
    f"https://{B2C_TENANT}/{CLIENT_ID}/read"
)
API_BASE = f"{PORTAL_ORIGIN}/api"

CONF_CONTACT_ID = "contact_id"
CONF_SUBSCRIPTION_ID = "subscription_id"
CONF_SERIAL = "serial"
CONF_ADDRESS = "address"

# Les relevés télérelevés arrivent une fois par jour : inutile d'interroger plus souvent.
UPDATE_INTERVAL = timedelta(hours=6)
DAILY_WINDOW_DAYS = 45
