from datetime import timedelta
from unittest.mock import patch

import pytest
from aiohttp import web

from homeassistant import config_entries
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.sogedo import api
from custom_components.sogedo.const import DOMAIN

from .fake_sogedo import EMAIL, PASSWORD, SUB_A, FakeSogedo


@pytest.fixture
async def fake(socket_enabled):
    srv = FakeSogedo(dt_util.now().date())
    runner = web.AppRunner(srv.app)
    await runner.setup()
    site = web.TCPSite(runner, "localhost", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base = f"http://localhost:{port}"      # session de connexion B2C (cookies)
    ip = f"http://127.0.0.1:{port}"        # session partagée de HA (résolveur de test)
    t = "aelb2cprod.onmicrosoft.com/B2C_1A_SIGNUP_SIGNIN/oauth2/v2.0"
    with patch.object(api, "LOGIN_HOST", base), \
         patch.object(api, "_AUTHORIZE_URL", f"{base}/{t}/authorize"), \
         patch.object(api, "_TOKEN_URL", f"{ip}/{t}/token"), \
         patch.object(api, "API_BASE", f"{ip}/api"):
        yield srv
    await runner.cleanup()


async def test_flow_bad_password(recorder_mock, hass: HomeAssistant, fake) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL, "password": "faux"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_flow_and_setup(recorder_mock, hass: HomeAssistant, fake) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": EMAIL, "password": PASSWORD})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "subscription"
    opts = result["data_schema"].schema["subscription_id"].container
    assert set(opts) == {SUB_A, "66666666-7777-4888-9999-000000000000"}  # résilié exclu
    print("choix :", list(opts.values()))
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"subscription_id": SUB_A})
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    print("titre :", result["title"])
    await hass.async_block_till_done()

    today = dt_util.now().date()
    for eid in ("sensor.sogedo_eau_index", "sensor.sogedo_eau_dernier_jour", "sensor.sogedo_eau_moyenne_7j",
                "sensor.sogedo_eau_mois", "sensor.sogedo_eau_dernier_releve"):
        st = hass.states.get(eid)
        assert st is not None, eid
        print(eid, "=", st.state, st.attributes.get("unit_of_measurement"), dict(st.attributes).get("date", ""))
    last = fake.history[-1]
    assert float(hass.states.get("sensor.sogedo_eau_index").state) == last["indexValue"]
    # le dernier jour complet est l'avant-dernier relevé (le dernier n'a pas encore son lendemain)
    assert hass.states.get("sensor.sogedo_eau_dernier_jour").attributes["date"] == (today - timedelta(days=2)).isoformat()
    assert int(float(hass.states.get("sensor.sogedo_eau_dernier_jour").state)) == fake.history[-2]["consumptionLiterValue"]

    await async_wait_recording_done(hass)
    stat_id = "sogedo:eau_111111112222"
    stats = await hass.async_add_executor_job(
        statistics_during_period, hass, dt_util.now() - timedelta(days=90), None, {stat_id}, "day", None, {"sum", "change"})
    rows = stats[stat_id]
    print("statistiques :", len(rows), "jours ; premier", rows[0]["change"], "dernier sum", rows[-1]["sum"])
    assert len(rows) == len(fake.history) - 1
    expected = round(sum(r["consumptionValue"] for r in fake.history[:-1]), 3)
    assert abs(rows[-1]["sum"] - expected) < 1e-6
    assert any(c[0].startswith("Consumption/GetAllConsumptionsMeter") for c in fake.calls)

    # Nouveau relevé le lendemain : un seul jour ajouté, la somme continue sans doublon
    nxt = today
    fake.history.append({"isIndexValueAvailable": True, "indexValue": round(last["indexValue"] + last["consumptionValue"], 3),
                         "consumptionValue": 0.3, "consumptionLiterValue": 300, "indexDate": f"{nxt.isoformat()}T00:00:00Z"})
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    fake.calls.clear()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)
    stats2 = await hass.async_add_executor_job(
        statistics_during_period, hass, dt_util.now() - timedelta(days=90), None, {stat_id}, "day", None, {"sum"})
    rows2 = stats2[stat_id]
    assert len(rows2) == len(rows) + 1
    assert abs(rows2[-1]["sum"] - round(expected + last["consumptionValue"], 3)) < 1e-6
    assert not any(c[0].startswith("Consumption/GetAllConsumptionsMeter") for c in fake.calls)
    assert fake.logins == 2  # assistant + démarrage ; le rafraîchissement réutilise le jeton
    print("après un jour de plus :", len(rows2), "jours, sum", rows2[-1]["sum"])


async def test_reauth_when_password_changes(recorder_mock, hass: HomeAssistant, fake) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=SUB_A, data={
        "email": EMAIL, "password": "ancien", "contact_id": "CONTACT1",
        "subscription_id": SUB_A, "serial": "11223344", "address": "x"})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert flows and flows[0]["context"]["source"] == "reauth"
    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {"password": PASSWORD})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert hass.states.get("sensor.sogedo_eau_index") is not None
