"""Diagnostics without anything that identifies or unlocks the printer."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_VERIFY_CERT
from .coordinator import PrintDropConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PrintDropConfigEntry
) -> dict[str, Any]:
    """Return a hand-picked summary, so new fields never leak by accident."""
    state = entry.runtime_data.snapshot()
    return {
        "verify_certificate": entry.data[CONF_VERIFY_CERT],
        **{
            key: state[key]
            for key in ("model", "connected", "developer_mode", "state", "card")
        },
        "slots": [
            {"slot": tray["slot"], "type": tray["type"]} for tray in state["trays"]
        ],
        "watcher": {
            key: state["watcher"][key]
            for key in ("enabled", "watching", "interval", "reaction", "notifies")
        },
        "last_transfer": {
            key: state["job"][key] for key in ("phase", "percent", "code")
        }
        if state["job"]
        else None,
    }
