"""Adding a printer."""

from conftest import DATA, until
from fake_printer import ACCESS_CODE, SERIAL
import pytest

from custom_components.print_drop import printer as printer_module
from custom_components.print_drop.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

INPUT = {k: v for k, v in DATA.items() if k != "serial"}


async def start(hass, user_input):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_add_printer(hass, fake, cache):
    result = await start(hass, {**INPUT, "access_code": f" {ACCESS_CODE} "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "P1S"
    assert result["data"] == DATA
    entry = result["result"]
    assert entry.unique_id == SERIAL
    await until(lambda: entry.runtime_data.snapshot()["connected"])
    assert "print-drop" in hass.data["frontend_panels"]
    # The dashboard card is in the same file, so every page loads it.
    urls = hass.data["frontend_extra_module_url"].urls
    assert any("/print-drop-panel.js?v=" in url for url in urls)
    result = await start(hass, INPUT)
    assert result["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "print-drop" not in hass.data["frontend_panels"]


async def test_wrong_code_then_right(hass, fake, cache):
    result = await start(hass, {**INPUT, "access_code": "00000000"})
    assert result["errors"] == {"access_code": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_errors(hass, fake, cache, tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(printer_module, "MQTT_PORT", 1)
        assert (await start(hass, INPUT))["errors"] == {"base": "cannot_connect"}
    # The genuine Bambu Lab CA did not sign the simulated printer.
    real = printer_module.Path(printer_module.__file__).parent / "certs/bambu_ca.pem"
    with monkeypatch.context() as patch:
        patch.setattr(printer_module, "_CA_FILE", real)
        assert (await start(hass, INPUT))["errors"] == {"base": "certificate"}
        assert fake.logins == []
        result = await start(hass, {**INPUT, "verify_certificate": False})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.config_entries.async_unload(result["result"].entry_id)


async def test_changed_code_asks_for_the_new_one(hass, fake, entry, monkeypatch):
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "access_code": "old"}
    )
    await hass.config_entries.async_reload(entry.entry_id)

    def flows():
        return [
            flow
            for flow in hass.config_entries.flow.async_progress()
            if flow["context"]["source"] == SOURCE_REAUTH
        ]

    await until(flows)
    result = await hass.config_entries.flow.async_configure(
        flows()[0]["flow_id"], {"access_code": ACCESS_CODE}
    )
    assert result["reason"] == "reauth_successful"
    await until(lambda: entry.runtime_data.snapshot()["connected"])


@pytest.mark.parametrize("verify", [True, False])
async def test_reconfigure(hass, fake, entry, verify):
    result = await entry.start_reconfigure_flow(hass)
    assert ACCESS_CODE not in str(result["data_schema"].schema)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**INPUT, "verify_certificate": verify}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["verify_certificate"] is verify
    await hass.async_block_till_done()
    await until(lambda: entry.runtime_data.snapshot()["connected"])
