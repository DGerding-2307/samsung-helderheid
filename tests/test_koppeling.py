"""Tests tegen een nagebouwde tv met echte HTTPS."""

import json
import ssl
import subprocess

from aiohttp import web
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.samsung_helderheid import api, config_flow
from custom_components.samsung_helderheid.const import DOMAIN
from homeassistant.exceptions import HomeAssistantError


@pytest.fixture(autouse=True)
def _aan(enable_custom_integrations, socket_enabled):
    return


@pytest.fixture
async def tv(tmp_path, monkeypatch):
    cert, key = tmp_path / "c.pem", tmp_path / "k.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=tv",
         "-keyout", key, "-out", cert], check=True, capture_output=True)
    staat = {"backlight": 34, "code": None, "negeer": False, "aan": False, "verzoeken": []}

    async def antwoord(request):
        # De echte tv geeft een lege HTTP 400 zonder deze headers.
        if any(request.headers.get(h) != "application/json"
               for h in ("Accept", "Content-Type")):
            return web.Response(status=400)
        b = await request.json()
        staat["verzoeken"].append(b)
        if staat["code"]:
            r = {"error": {"code": staat["code"]}}
        elif b["method"] == "createAccessToken":
            r = {"result": {"AccessToken": "geheim"}}
        elif b["params"].get("AccessToken") != "geheim":
            r = {"error": {"code": -32010}}
        elif b["method"] == "powerControl":
            staat["aan"] = b["params"]["power"] == "powerOn"
            r = {"result": {"power": b["params"]["power"]}}
        else:
            if "backlight" in b["params"] and not staat["negeer"]:
                staat["backlight"] = b["params"]["backlight"]
            r = {"result": {"backlight": staat["backlight"]}}
        return web.Response(text=json.dumps({"jsonrpc": "2.0", "id": "1", **r}))

    app = web.Application()
    app.router.add_post("/", antwoord)
    runner = web.AppRunner(app)
    await runner.setup()
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(cert, key)
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=ctx)
    await site.start()
    poort = site._server.sockets[0].getsockname()[1]
    monkeypatch.setattr(config_flow, "POORT", poort)
    monkeypatch.setattr(api.SamsungTv.__init__, "__defaults__", (None, poort))
    staat["runner"] = runner
    yield staat
    await runner.cleanup()


async def koppel(hass):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "127.0.0.1"})
    await hass.async_block_till_done()
    return r


async def schuif(hass):
    (s,) = hass.states.async_all("number")
    return s


async def zet(hass, waarde):
    s = await schuif(hass)
    await hass.services.async_call("number", "set_value",
        {"entity_id": s.entity_id, "value": waarde}, blocking=True)
    await hass.async_block_till_done()


async def test_koppelen_lezen_instellen(hass, tv):
    r = await koppel(hass)
    assert r["type"] == "create_entry"
    s = await schuif(hass)
    assert s.state == "34"
    assert (s.attributes["min"], s.attributes["max"]) == (0, 50)
    await zet(hass, 12)
    assert tv["backlight"] == 12
    assert (await schuif(hass)).state == "12"


async def test_geweigerd(hass, tv):
    tv["code"] = -32010
    r = await koppel(hass)
    assert r["errors"] == {"base": "geweigerd"}


async def test_tv_onbereikbaar(hass, tv):
    await tv["runner"].cleanup()
    r = await koppel(hass)
    assert r["errors"] == {"base": "cannot_connect"}


async def test_opdracht_niet_ondersteund(hass, tv):
    await koppel(hass)
    tv["code"] = -32601
    with pytest.raises(HomeAssistantError):
        await zet(hass, 5)
    assert tv["backlight"] == 34


async def test_ander_certificaat_krijgt_geen_sleutel(hass, tv):
    e = MockConfigEntry(domain=DOMAIN, data={"host": "127.0.0.1",
        "vingerafdruk": "00" * 32, "token": "geheim"})
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    assert (await schuif(hass)).state == "unavailable"
    assert tv["verzoeken"] == []


async def test_verlopen_sleutel_opnieuw_koppelen(hass, tv):
    await koppel(hass)
    (e,) = hass.config_entries.async_entries(DOMAIN)
    hass.config_entries.async_update_entry(e, data={**e.data, "token": "oud"})
    await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    (f,) = hass.config_entries.flow.async_progress()
    r = await hass.config_entries.flow.async_configure(f["flow_id"], {})
    await hass.async_block_till_done()
    assert r["reason"] == "reauth_successful"
    assert (await schuif(hass)).state == "34"


async def test_foutcode_komt_in_het_logboek(hass, tv, caplog):
    tv["code"] = -32601
    r = await koppel(hass)
    assert r["errors"] == {"base": "unknown"}
    assert "Koppelen mislukt: Code -32601" in caplog.text


async def test_sleutel_komt_niet_in_het_logboek(hass, tv, caplog):
    await koppel(hass)
    assert "geheim" not in caplog.text


async def druk(hass):
    (k,) = hass.states.async_all("button")
    await hass.services.async_call("button", "press", {"entity_id": k.entity_id}, blocking=True)


async def test_aanzetten(hass, tv):
    await koppel(hass)
    await druk(hass)
    assert tv["aan"]


async def test_aanzetten_nu_niet_is_geen_fout(hass, tv):
    await koppel(hass)
    tv["code"] = -32002
    await druk(hass)


async def test_aanzetten_mislukt(hass, tv):
    await koppel(hass)
    tv["code"] = -32601
    with pytest.raises(HomeAssistantError):
        await druk(hass)
