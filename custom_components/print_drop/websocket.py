"""WebSocket commands for the Print Drop page. All of them are for admins only."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN
from .coordinator import PrinterCoordinator
from .errors import PrintDropError
from .staging import Staging

SIGNAL_PRINTERS = f"{DOMAIN}_printers"

type _Handler = Callable[[HomeAssistant, dict[str, Any]], Awaitable[Any]]


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the commands."""
    for command in (
        ws_subscribe,
        ws_files,
        ws_open,
        ws_delete,
        ws_plan,
        ws_send,
        ws_cancel,
        ws_discard,
    ):
        websocket_api.async_register_command(hass, command)


def _printers(hass: HomeAssistant) -> list[PrinterCoordinator]:
    return [e.runtime_data for e in hass.config_entries.async_loaded_entries(DOMAIN)]


def _printer(hass: HomeAssistant, msg: dict[str, Any]) -> PrinterCoordinator:
    for printer in _printers(hass):
        if printer.entry.entry_id == msg["printer"]:
            return printer
    raise PrintDropError("offline", "That printer isn't set up.")


def _command(func: _Handler) -> Any:
    """Send the handler's result, or its error in words the page can show."""

    @wraps(func)
    async def handle(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        try:
            result = await func(hass, msg)
        except PrintDropError as err:
            connection.send_error(msg["id"], err.code, err.message)
        else:
            connection.send_result(msg["id"], result)

    return handle


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the state of all printers now and after every change."""
    removers: list[Callable[[], None]] = []

    @callback
    def send() -> None:
        printers = [printer.snapshot() for printer in _printers(hass)]
        connection.send_event(msg["id"], {"printers": printers})

    @callback
    def follow() -> None:
        while removers:
            removers.pop()()
        removers.extend(p.async_add_listener(send) for p in _printers(hass))
        send()

    disconnect = async_dispatcher_connect(hass, SIGNAL_PRINTERS, follow)

    @callback
    def unsubscribe() -> None:
        disconnect()
        while removers:
            removers.pop()()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])
    follow()


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/files", vol.Required("printer"): str}
)
@websocket_api.async_response
@_command
async def ws_files(hass: HomeAssistant, msg: dict[str, Any]) -> Any:
    """List the files on the SD card."""
    return await _printer(hass, msg).async_list_files()


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/open",
        vol.Required("printer"): str,
        vol.Required("path"): str,
    }
)
@websocket_api.async_response
@_command
async def ws_open(hass: HomeAssistant, msg: dict[str, Any]) -> Any:
    """Read a file on the SD card so that it can be printed again."""
    file = await _printer(hass, msg).async_open_file(msg["path"])
    return file.as_dict()


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/delete",
        vol.Required("printer"): str,
        vol.Required("path"): str,
    }
)
@websocket_api.async_response
@_command
async def ws_delete(hass: HomeAssistant, msg: dict[str, Any]) -> Any:
    """Delete a file from the SD card."""
    await _printer(hass, msg).async_delete_file(msg["path"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/plan",
        vol.Required("printer"): str,
        vol.Required("file"): str,
        vol.Required("plate"): int,
    }
)
@websocket_api.async_response
@_command
async def ws_plan(hass: HomeAssistant, msg: dict[str, Any]) -> Any:
    """Suggest which spool to use for each filament."""
    staging: Staging = hass.data[DOMAIN]
    plate = staging.get(msg["file"]).project.plate(msg["plate"])
    return _printer(hass, msg).plan(plate)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/send",
        vol.Required("printer"): str,
        vol.Required("file"): str,
        vol.Required("start"): bool,
        vol.Optional("plate", default=1): int,
        vol.Optional("mapping"): {vol.Coerce(int): int},
        vol.Optional("external", default=False): bool,
        vol.Optional("options", default={}): {
            vol.In(["bed_leveling", "flow_cali", "vibration_cali", "timelapse"]): bool
        },
        vol.Optional("overwrite", default=False): bool,
        vol.Optional("plate_clear", default=False): bool,
        vol.Optional("accept_mismatch", default=False): bool,
    }
)
@websocket_api.async_response
@_command
async def ws_send(hass: HomeAssistant, msg: dict[str, Any]) -> Any:
    """Send a file, and print it when asked to. Progress arrives by subscription."""
    staging: Staging = hass.data[DOMAIN]
    _printer(hass, msg).async_begin(
        staging.get(msg["file"]),
        start=msg["start"],
        plate=msg["plate"],
        mapping=msg.get("mapping"),
        external=msg["external"],
        options=msg["options"],
        overwrite=msg["overwrite"],
        plate_clear=msg["plate_clear"],
        accept_mismatch=msg["accept_mismatch"],
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/cancel", vol.Required("printer"): str}
)
@websocket_api.async_response
@_command
async def ws_cancel(hass: HomeAssistant, msg: dict[str, Any]) -> Any:
    """Stop sending."""
    _printer(hass, msg).async_cancel()


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/discard", vol.Required("file"): str}
)
@websocket_api.async_response
@_command
async def ws_discard(hass: HomeAssistant, msg: dict[str, Any]) -> Any:
    """Forget a file that was uploaded but not sent."""
    staging: Staging = hass.data[DOMAIN]
    await staging.async_discard(msg["file"])
