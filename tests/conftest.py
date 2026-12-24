"""Shared fixtures: a simulated printer, and Home Assistant connected to it."""

import asyncio
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fake_printer import ACCESS_CODE, SERIAL, FakePrinter, make_certificates
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.print_drop import printer as printer_module
from custom_components.print_drop.const import DOMAIN

DATA = {
    "host": "127.0.0.1",
    "access_code": ACCESS_CODE,
    "serial": SERIAL,
    "verify_certificate": True,
}


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations, socket_enabled):
    """Load the integration from this repository and allow local connections."""


@pytest.fixture(scope="session")
def certificates(tmp_path_factory):
    """Create the certificates once."""
    return make_certificates(tmp_path_factory.mktemp("certs"))


@pytest.fixture
def fake(certificates, monkeypatch):
    """Run a simulated printer that the integration connects to."""
    ca_file, chain = certificates
    device = FakePrinter(chain)
    monkeypatch.setattr(printer_module, "_CA_FILE", ca_file)
    monkeypatch.setattr(printer_module, "MQTT_PORT", device.mqtt_port)
    monkeypatch.setattr(printer_module, "FTPS_PORT", device.ftps_port)
    yield device
    device.close()


@pytest.fixture
def cache(tmp_path):
    """Keep staged files out of the shared test folder."""
    with patch(
        "homeassistant.core_config.Config.cache_path",
        lambda self, *path: str(tmp_path.joinpath("cache", *path)),
    ):
        yield tmp_path / "cache" / DOMAIN


async def until(check, timeout=10):
    """Wait for something that happens on another thread."""
    async with asyncio.timeout(timeout):
        while not check():
            await asyncio.sleep(0.02)


@pytest.fixture
async def entry(hass, fake, cache):
    """Set up a printer and wait for its status."""
    config_entry = MockConfigEntry(
        domain=DOMAIN, data=DATA, unique_id=SERIAL, title="P1S"
    )
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await until(lambda: config_entry.runtime_data.snapshot()["connected"])
    yield config_entry
    await hass.config_entries.async_unload(config_entry.entry_id)
