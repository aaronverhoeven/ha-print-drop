"""Print Drop: send sliced files to a Bambu Lab printer from Home Assistant."""

from __future__ import annotations

from datetime import timedelta
import hashlib
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from . import websocket
from .const import DOMAIN, PANEL_URL, STATIC_URL
from .coordinator import PrintDropConfigEntry, PrinterCoordinator
from .http import UploadView
from .services import async_register_services
from .staging import Staging

PLATFORMS = [Platform.IMAGE, Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_PANEL_FILE = Path(__file__).parent / "frontend" / "print-drop-panel.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up what all printers share."""
    staging = Staging(hass)
    await staging.async_setup()
    hass.data[DOMAIN] = staging

    async def prune(_now: object) -> None:
        await staging.async_prune()

    async_track_time_interval(hass, prune, timedelta(hours=1), cancel_on_shutdown=True)
    hass.http.register_view(UploadView)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(_PANEL_FILE.parent), True)]
    )
    # The same file holds the dashboard card, so every page has to load it.
    frontend.add_extra_js_url(hass, await _async_module_url(hass))
    websocket.async_register(hass)
    async_register_services(hass)
    return True


async def _async_module_url(hass: HomeAssistant) -> str:
    """Return the address of the page's code."""
    # The hash makes browsers fetch the code again after an update.
    digest = await hass.async_add_executor_job(
        lambda: hashlib.sha256(_PANEL_FILE.read_bytes()).hexdigest()[:12]
    )
    return f"{STATIC_URL}/{_PANEL_FILE.name}?v={digest}"


async def async_setup_entry(hass: HomeAssistant, entry: PrintDropConfigEntry) -> bool:
    """Set up a printer."""
    coordinator = PrinterCoordinator(hass, entry, hass.data[DOMAIN])
    entry.runtime_data = coordinator
    await coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if PANEL_URL not in hass.data.get(frontend.DATA_PANELS, {}):
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL,
            webcomponent_name="print-drop-panel",
            sidebar_title="Print Drop",
            sidebar_icon="mdi:printer-3d-nozzle",
            module_url=await _async_module_url(hass),
            require_admin=True,
        )
    entry.async_on_unload(entry.add_update_listener(_async_options_changed))
    # The entry only counts as loaded once this function has returned.
    entry.async_on_state_change(
        lambda: async_dispatcher_send(hass, websocket.SIGNAL_PRINTERS)
    )
    return True


async def _async_options_changed(
    hass: HomeAssistant, entry: PrintDropConfigEntry
) -> None:
    """Show and apply new watcher settings. Nothing needs to be reloaded."""
    entry.runtime_data.async_notify()


async def async_unload_entry(hass: HomeAssistant, entry: PrintDropConfigEntry) -> bool:
    """Unload a printer."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_stop()
    others = hass.config_entries.async_loaded_entries(DOMAIN)
    if all(other.entry_id == entry.entry_id for other in others):
        frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    return True
