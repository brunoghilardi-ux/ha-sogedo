"""Faux portail SOGEDO (B2C + API) pour les tests."""
import base64
import hashlib
from datetime import date, timedelta
from aiohttp import web

EMAIL = "utilisateur@example.com"
PASSWORD = "secret"
SUB_A = "11111111-2222-4333-8444-555555555555"
SUB_B = "66666666-7777-4888-9999-000000000000"


def make_days(start: date, end: date, base=100.0):
    out, idx, d = [], base, start
    while d <= end:
        cons = 0.25 + (d.day % 5) * 0.01
        out.append({"isIndexValueAvailable": True, "indexValue": round(idx, 3),
                    "consumptionValue": round(cons, 3), "consumptionLiterValue": int(cons * 1000),
                    "indexDate": f"{d.isoformat()}T00:00:00Z"})
        idx += cons
        d += timedelta(days=1)
    return out


class FakeSogedo:
    def __init__(self, today: date):
        self.today = today
        self.history = make_days(today - timedelta(days=60), today - timedelta(days=1))
        self.challenge = None
        self.calls = []
        self.logins = 0
        app = web.Application()
        t = "/aelb2cprod.onmicrosoft.com"
        app.router.add_get(t + "/B2C_1A_SIGNUP_SIGNIN/oauth2/v2.0/authorize", self.authorize)
        app.router.add_post(t + "/B2C_1A_signup_signin/SelfAsserted", self.self_asserted)
        app.router.add_get(t + "/B2C_1A_signup_signin/api/CombinedSigninAndSignup/confirmed", self.confirmed)
        app.router.add_post(t + "/B2C_1A_SIGNUP_SIGNIN/oauth2/v2.0/token", self.token)
        app.router.add_get("/api/{tail:.*}", self.api)
        self.app = app

    async def authorize(self, req):
        q = req.query
        assert q["client_id"] == "f2889c1f-a3a8-486a-9465-9e279e83ae18"
        assert q["code_challenge_method"] == "S256"
        self.challenge = q["code_challenge"]
        html = ('<script>var SETTINGS = {"remoteResource":"x","api":"CombinedSigninAndSignup",'
                '"csrf":"CSRF123","transId":"StateProperties=abc","pageViewId":"p",'
                '"hosts":{"tenant":"/aelb2cprod.onmicrosoft.com/B2C_1A_signup_signin",'
                '"policy":"B2C_1A_signup_signin","static":"x"}};</script>')
        resp = web.Response(text=html, content_type="text/html")
        resp.set_cookie("x-ms-cpim-csrf", "CSRF123")
        # Valeurs réelles en base64 (avec = et /) : aiohttp ne doit pas les mettre entre guillemets
        resp.headers.add("Set-Cookie", "x-ms-cpim-trans=eyJUSUQ/abc+def==; path=/; HttpOnly")
        resp.headers.add("Set-Cookie", "x-ms-cpim-cache|-qeb7c3rkkmvmalntgaoiq_0=AbC/dEf+gh==; path=/; HttpOnly")
        return resp

    async def self_asserted(self, req):
        assert req.headers.get("X-CSRF-TOKEN") == "CSRF123"
        assert req.cookies.get("x-ms-cpim-csrf") == "CSRF123", "cookie B2C perdu"
        raw = req.headers.get("Cookie", "")
        if 'x-ms-cpim-trans=eyJUSUQ/abc+def==' not in raw or 'AbC/dEf+gh==' not in raw or '"' in raw:
            return web.Response(text="<!DOCTYPE html><html><title>Erreur B2C</title></html>", content_type="text/html")
        assert req.query["tx"] == "StateProperties=abc" and req.query["p"] == "B2C_1A_signup_signin"
        form = await req.post()
        if form["signInName"] == EMAIL and form["password"] == PASSWORD:
            return web.json_response({"status": "200"})
        return web.json_response({"status": "400", "errorCode": "AADB2C90225", "message": "Mot de passe incorrect"})

    async def confirmed(self, req):
        assert req.query["csrf_token"] == "CSRF123"
        raise web.HTTPFound("https://mon-compte.sogedo.fr/auth?state=s&code=CODE42")

    async def token(self, req):
        assert req.headers.get("Origin") == "https://mon-compte.sogedo.fr"
        form = await req.post()
        if form["grant_type"] == "authorization_code":
            assert form["code"] == "CODE42"
            ver = form["code_verifier"]
            ch = base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).rstrip(b"=").decode()
            assert ch == self.challenge, "PKCE invalide"
            self.logins += 1
        elif form["grant_type"] == "refresh_token":
            assert form["refresh_token"] == "RT"
        return web.json_response({"access_token": "AT", "expires_in": 3600, "refresh_token": "RT"})

    async def api(self, req):
        assert req.headers.get("Authorization") == "Bearer AT"
        path = req.match_info["tail"]
        self.calls.append((path, dict(req.query)))
        if path.startswith("Contacts/GetContactsByEmail/"):
            return web.json_response([{"emailAddress": EMAIL, "contactId": "CONTACT1"}])
        if path == "Contacts/getSubscriptions/CONTACT1":
            return web.json_response([
                {"id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "statusCode": "Résilié", "serialNumberCompteur": "99000011", "address": "2 IMPASSE DU TEST 33100 BORDEAUX"},
                {"id": SUB_A, "statusCode": "Ouvert", "serialNumberCompteur": "11223344", "address": "1 RUE DE L’EXEMPLE 33000 BORDEAUX"},
                {"id": SUB_B, "statusCode": "Ouvert", "serialNumberCompteur": "55667788", "address": "3 ALLÉE FICTIVE 33200 BORDEAUX"},
            ])
        if path.startswith("Consumption/GetAllConsumptionsMeter/"):
            return web.json_response([{k: v for k, v in r.items() if k != "isIndexValueAvailable"} for r in self.history])
        if path.startswith("Consumption/GetDailyMeterConsumption/"):
            y, m, d = (int(x) for x in req.query["startDate"].split(","))
            start = date(y, m, d)
            return web.json_response([r for r in self.history if r["indexDate"][:10] >= start.isoformat()])
        raise web.HTTPNotFound()
