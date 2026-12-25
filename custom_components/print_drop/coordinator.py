"""Follows one printer and runs its transfers."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import asdict, dataclass
import json
import logging
from pathlib import Path, PurePosixPath
import threading
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo

from .const import (
    ACTIVE_STATES,
    CONF_ACCESS_CODE,
    CONF_SERIAL,
    CONF_VERIFY_CERT,
    DOMAIN,
    MAX_UPLOAD_SIZE,
    MODEL_NAMES,
    MODELS,
    READY_STATES,
)
from .errors import PrintDropError
from .printer import (
    PrinterFiles,
    PrinterLink,
    build_control,
    build_print_command,
    create_ssl_context,
    developer_mode,
    external_spool,
    light_on,
    loaded_trays,
    merge_status,
    reply_error,
)
from .project import EXTERNAL_SPOOL, Plate, clean_filename, match_filaments, same_type
from .staging import StagedFile, Staging
from .watcher import PrintWatcher

_LOGGER = logging.getLogger(__name__)

_REPLY_TIMEOUT = 15
_START_TIMEOUT = 30

# What the printer does before and between printing, by its own number.
STAGES = {
    1: "Leveling the bed",
    2: "Heating the bed",
    3: "Measuring vibration",
    4: "Changing filament",
    7: "Heating the nozzle",
    8: "Calibrating extrusion",
    9: "Scanning the bed",
    13: "Homing",
    14: "Cleaning the nozzle",
    19: "Calibrating flow",
    22: "Unloading filament",
    24: "Loading filament",
}
_ERROR_TEXTS = Path(__file__).parent / "error_texts.json"
_VERBS = {
    "pause": "pause",
    "resume": "resume",
    "stop": "stop",
    "speed": "change speed",
}

type PrintDropConfigEntry = ConfigEntry[PrinterCoordinator]


@dataclass
class Job:
    """The current or last transfer."""

    # sending, starting, sent, printing, unconfirmed, failed or cancelled
    phase: str
    name: str
    percent: int = 0
    error: str | None = None
    code: str | None = None

    @property
    def busy(self) -> bool:
        """Tell if the transfer is still going."""
        return self.phase in ("sending", "starting")


class PrinterCoordinator:
    """Everything Print Drop knows and does for one printer."""

    def __init__(
        self, hass: HomeAssistant, entry: PrintDropConfigEntry, staging: Staging
    ) -> None:
        """Initialize the coordinator."""
        self.hass = hass
        self.entry = entry
        self.serial: str = entry.data[CONF_SERIAL]
        self._error_texts: dict[str, dict[str, str]] = {}
        self.model, self.model_id = MODELS.get(self.serial[:3], ("printer", None))
        self.job: Job | None = None
        self.connected = False
        # Counts prints, so that nothing meant for one print reaches the next.
        self.print_number = 0
        self.photo_entity: str | None = None
        self.async_photo_taken: Callable[[], None] = lambda: None
        self.earlier_entities: list[str] = []
        self._earlier_listeners: list[Callable[[], None]] = []
        self.watcher = PrintWatcher(hass, self)
        self._last_print: str | None = None
        self._staging = staging
        self._state: dict[str, Any] = {}
        self._listeners: set[CALLBACK_TYPE] = set()
        self._cancel = threading.Event()
        self._replies: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._files: PrinterFiles
        self._link: PrinterLink | None = None
        # The P1 series can't handle several file connections at the same time.
        self._file_lock = asyncio.Lock()

    async def async_start(self) -> None:
        """Connect in the background."""
        data = self.entry.data
        self._error_texts = await self.hass.async_add_executor_job(_load_error_texts)
        context = await self.hass.async_add_executor_job(
            create_ssl_context, self.serial, data[CONF_VERIFY_CERT]
        )
        self._files = PrinterFiles(data[CONF_HOST], data[CONF_ACCESS_CODE], context)
        loop = self.hass.loop
        self._link = PrinterLink(
            data[CONF_HOST],
            self.serial,
            data[CONF_ACCESS_CODE],
            context,
            on_report=lambda r: loop.call_soon_threadsafe(self._on_report, r),
            on_connection=lambda c, r: loop.call_soon_threadsafe(
                self._on_connection, c, r
            ),
        )
        self.watcher.async_start()
        await self.hass.async_add_executor_job(self._link.start)

    async def async_stop(self) -> None:
        """Stop any transfer and disconnect."""
        self._cancel.set()
        self.watcher.async_stop()
        if self._link:
            await self.hass.async_add_executor_job(self._link.stop)
            self._link = None

    # Status

    @property
    def device_info(self) -> DeviceInfo:
        """Describe the printer to Home Assistant."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.serial)},
            name=self.entry.title,
            manufacturer="Bambu Lab",
            model=self.model,
            serial_number=self.serial,
        )

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> Callable[[], None]:
        """Call listener whenever something changes."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def async_notify(self) -> None:
        """Tell everyone that something changed."""
        for listener in list(self._listeners):
            listener()

    @callback
    def _on_connection(self, connected: bool, refused: bool) -> None:
        if refused and self._link:
            # Don't keep knocking with a code that is wrong.
            link, self._link = self._link, None
            self.hass.async_add_executor_job(link.stop)
            self.entry.async_start_reauth(self.hass)
        if not connected:
            # Don't show or act on a status that may have changed since.
            self._state = {}
        if connected != self.connected:
            self.connected = connected
            self.async_notify()

    @callback
    def _on_report(self, report: dict[str, Any]) -> None:
        command = report.get("command")
        if command and command != "push_status":
            waiting = self._replies.get(str(report.get("sequence_id")))
            if waiting and command == "project_file" and not waiting.done():
                waiting.set_result(report)
            return
        merge_status(self._state, report)
        self._count_prints()
        self.async_notify()

    @callback
    def _count_prints(self) -> None:
        state = self._state.get("gcode_state")
        if state in READY_STATES:
            self._last_print = None
        elif state in ACTIVE_STATES:
            # A lost connection in between doesn't make it another print.
            current = str(self._state.get("subtask_name") or "")
            if self._last_print is None or self._last_print != current:
                self._last_print = current
                self.print_number += 1

    @property
    def print_state(self) -> str | None:
        """Return the printer's own word for what it is doing."""
        return self._state.get("gcode_state") if self.connected else None

    @property
    def is_laying_plastic(self) -> bool:
        """Tell if there is a print on the plate that can go wrong right now."""
        try:
            layer = int(self._state.get("layer_num") or 0)
        except TypeError, ValueError:
            layer = 0
        return (
            self.print_state == "RUNNING"
            and layer >= 1
            and self._state.get("stg_cur") in (None, 0, -1, 255)
        )

    @property
    def light(self) -> bool | None:
        """Tell if the chamber light is on."""
        return light_on(self._state)

    @callback
    def async_add_earlier(self, entity_id: str, changed: Callable[[], None]) -> None:
        """Register an entity that shows one of the earlier photos."""
        self.earlier_entities = sorted([*self.earlier_entities, entity_id])
        self._earlier_listeners.append(changed)

    @callback
    def async_earlier_changed(self) -> None:
        """Tell those entities that there are other photos to show."""
        for changed in self._earlier_listeners:
            changed()

    @callback
    def snapshot(self) -> dict[str, Any]:
        """Describe the printer for the page."""
        state = self._state
        return {
            "id": self.entry.entry_id,
            "name": self.entry.title,
            "model": self.model,
            "connected": self.connected and bool(state),
            "developer_mode": developer_mode(state),
            "state": self.print_state,
            "progress": state.get("mc_percent"),
            "minutes_left": state.get("mc_remaining_time"),
            "layer": state.get("layer_num"),
            "layers": state.get("total_layer_num"),
            "current": state.get("subtask_name") or None,
            "card": state.get("sdcard"),
            "trays": loaded_trays(state),
            "external": external_spool(state),
            "tray_now": _integer(_nested(state, "ams", "tray_now")),
            "nozzle": _temperature(state, "nozzle"),
            "bed": _temperature(state, "bed"),
            "speed": _integer(state.get("spd_lvl")),
            "light": self.light,
            "stage": STAGES.get(_integer(state.get("stg_cur"))),
            "problem": self._problem(),
            "camera": self.watcher.camera,
            "watcher": self.watcher.snapshot(),
            "job": {**asdict(self.job), "busy": self.job.busy} if self.job else None,
        }

    @property
    def camera(self) -> str | None:
        """Find this printer's camera from the ha-bambulab integration, if any."""
        devices = dr.async_get(self.hass).async_get_devices(
            identifiers={("bambu_lab", self.serial)}
        )
        registry = er.async_get(self.hass)
        for device in devices:
            for entity in er.async_entries_for_device(registry, device.id):
                if entity.domain == "camera":
                    return entity.entity_id
        return None

    def _problem(self) -> dict[str, str | None] | None:
        """Return the printer's error code as its screen shows it, and what it means."""
        number = _integer(self._state.get("print_error"))
        if not number or number < 0:
            return None
        code = f"{number:08X}"
        texts = self._error_texts.get(code, {})
        return {
            "code": f"{code[:4]}-{code[4:]}",
            "text": texts.get(self.model) or texts.get(""),
        }

    def plan(self, plate: Plate) -> dict[str, Any]:
        """Suggest a slot per filament and list what the user should know."""
        chosen = match_filaments(plate.filaments, loaded_trays(self._state))
        return {
            "mapping": {str(k): v for k, v in chosen.items()},
            "model_mismatch": self._model_mismatch(plate),
        }

    def _model_mismatch(self, plate: Plate) -> str | None:
        """Return the name of the printer the file was sliced for, if another."""
        if not plate.model_id or not self.model_id or plate.model_id == self.model_id:
            return None
        return MODEL_NAMES.get(plate.model_id, "a different printer")

    # Controls

    async def async_control(self, action: str, value: Any = None) -> None:
        """Pause, resume or stop the print, or change its speed or the light."""
        if not self.connected or not self._state or self._link is None:
            raise PrintDropError("offline", "The printer isn't connected.")
        if developer_mode(self._state) is False:
            raise PrintDropError(
                "developer_mode",
                "The printer only takes commands from here in Developer Mode.",
            )
        allowed = {
            "pause": {"RUNNING", "PREPARE"},
            "resume": {"PAUSE"},
            "stop": ACTIVE_STATES,
            "speed": {"RUNNING", "PAUSE"},
        }
        if action in allowed and self.print_state not in allowed[action]:
            raise PrintDropError(
                "wrong_state", f"The printer can't {_VERBS[action]} right now."
            )
        link = self._link
        await self.hass.async_add_executor_job(
            link.publish, build_control(action, value, link.next_sequence())
        )

    async def async_control_and_wait(self, action: str, seconds: float) -> bool:
        """Pause or stop the print and tell if the printer did it."""
        wanted = {"PAUSE"} if action == "pause" else READY_STATES
        reached = asyncio.Event()

        @callback
        def watch() -> None:
            if self.print_state in wanted:
                reached.set()

        remove = self.async_add_listener(watch)
        try:
            await self.async_control(action)
            async with asyncio.timeout(seconds):
                await reached.wait()
        except TimeoutError:
            return False
        finally:
            remove()
        return True

    # Files on the printer

    async def _async_files[T](self, method: Callable[..., T], *args: Any) -> T:
        async with self._file_lock:
            return await self.hass.async_add_executor_job(method, *args)

    def _require_idle(self) -> None:
        if self.job and self.job.busy:
            raise PrintDropError("busy", "Another file is being sent. Try again soon.")

    async def async_list_files(self) -> list[dict[str, Any]]:
        """List the sliced files on the SD card."""
        self._require_idle()
        return await self._async_files(self._files.list)

    async def async_delete_file(self, path: str) -> None:
        """Delete a file from the SD card."""
        self._require_idle()
        _check_path(path)
        self._require_not_printing(path)
        await self._async_files(self._files.delete, path)

    async def async_open_file(self, path: str) -> StagedFile:
        """Copy a file from the card so that its plates can be shown."""
        self._require_idle()
        _check_path(path)
        target = await self._staging.async_new_path(MAX_UPLOAD_SIZE // 4)
        try:
            await self._async_files(self._files.download, path, target, MAX_UPLOAD_SIZE)
            return await self._staging.async_adopt(
                target, PurePosixPath(path).name, (self.entry.entry_id, path)
            )
        except BaseException:
            await self.hass.async_add_executor_job(
                lambda: target.unlink(missing_ok=True)
            )
            raise

    def _require_not_printing(self, path: str) -> None:
        if self.print_state not in ACTIVE_STATES:
            return
        stem = clean_filename(path).lower().removesuffix(".3mf").removesuffix(".gcode")
        for key in ("subtask_name", "gcode_file"):
            if current := str(self._state.get(key) or ""):
                current = clean_filename(current).lower()
                if current.removesuffix(".3mf").removesuffix(".gcode") == stem:
                    raise PrintDropError(
                        "in_use", "The printer is printing that file right now."
                    )

    # Sending and printing

    @callback
    def async_begin(
        self,
        file: StagedFile,
        *,
        start: bool,
        plate: int = 1,
        mapping: dict[int, int] | None = None,
        external: bool = False,
        options: dict[str, bool] | None = None,
        overwrite: bool = False,
        plate_clear: bool = False,
        accept_mismatch: bool = False,
    ) -> asyncio.Task[Job]:
        """Check everything that can be checked now, then send in the background."""
        self._require_idle()
        command = None
        if start:
            if not plate_clear:
                raise PrintDropError(
                    "plate_not_clear", "Confirm that the build plate is empty."
                )
            self._require_ready()
            chosen = file.project.plate(plate)
            command = {
                "plate": plate,
                "mapping": self._mapping(
                    file, chosen, mapping, external, accept_mismatch
                ),
                "options": options or {},
            }
        self._cancel = threading.Event()
        job = self.job = Job("sending", file.name)
        self.async_notify()
        file.in_use += 1
        return self.entry.async_create_background_task(
            self.hass,
            self._async_run(job, file, command, overwrite),
            "print_drop transfer",
        )

    def _require_ready(self) -> None:
        """Refuse to start unless the printer is known to be free."""
        if not self.connected or not self._state:
            raise PrintDropError("offline", "The printer isn't connected.")
        if developer_mode(self._state) is False:
            raise PrintDropError(
                "developer_mode",
                "Turn on Developer Mode on the printer to start prints from here. "
                "You can still send the file and start it on the printer's screen.",
            )
        if self.print_state not in READY_STATES:
            raise PrintDropError("printing", "The printer is busy with another print.")

    def _mapping(
        self,
        file: StagedFile,
        plate: Plate,
        chosen: dict[int, int] | None,
        external: bool,
        accept_mismatch: bool,
    ) -> list[int] | None:
        """Turn the chosen slots into the list the printer expects."""
        if not accept_mismatch and (other := self._model_mismatch(plate)):
            raise PrintDropError(
                "wrong_model", f"This file was sliced for {other}, not {self.model}."
            )
        if external:
            if len(plate.filaments) > 1:
                raise PrintDropError(
                    "external_multi",
                    "The external spool can't be used for more than one filament.",
                )
            return None
        if chosen is None:
            matched = match_filaments(plate.filaments, loaded_trays(self._state))
            chosen = {k: v for k, v in matched.items() if v is not None}
        loaded = {tray["slot"]: tray for tray in loaded_trays(self._state)}
        result = [-1] * file.project.filament_count
        for filament in plate.filaments:
            tray = loaded.get(chosen.get(filament.id, EXTERNAL_SPOOL))
            if tray is None:
                raise PrintDropError(
                    "no_filament",
                    f"Choose a loaded AMS slot for the {filament.type} filament.",
                )
            if not accept_mismatch and not same_type(filament.type, tray["type"]):
                raise PrintDropError(
                    "wrong_filament",
                    f"The file needs {filament.type}, but slot {tray['label']} "
                    f"holds {tray['type']}.",
                )
            result[filament.id - 1] = tray["slot"]
        if not plate.filaments:
            raise PrintDropError(
                "no_filament_info",
                "This file doesn't say which filaments it uses. Send it and start "
                "it on the printer's screen.",
            )
        return result

    @callback
    def async_cancel(self) -> None:
        """Stop sending. A print that has started is not affected."""
        self._cancel.set()

    async def _async_run(
        self,
        job: Job,
        file: StagedFile,
        command: dict[str, Any] | None,
        overwrite: bool,
    ) -> Job:
        try:
            if file.origin and file.origin[0] == self.entry.entry_id:
                path = file.origin[1]
            else:
                path = f"/{file.name}"
                await self._async_send(job, file, path, overwrite)
            if command is None:
                job.phase = "sent"
            else:
                job.phase = "starting"
                self.async_notify()
                job.phase = await self._async_print(path, command)
        except PrintDropError as err:
            job.phase = "cancelled" if err.code == "cancelled" else "failed"
            job.error, job.code = err.message, err.code
        except asyncio.CancelledError:
            self._cancel.set()
            job.phase = "cancelled"
            raise
        except Exception:
            _LOGGER.exception("Unexpected error while sending %s", file.name)
            job.phase = "failed"
            job.error, job.code = "Something went wrong. Check the logs.", "unknown"
        finally:
            file.in_use -= 1
            self.async_notify()
        return job

    async def _async_send(
        self, job: Job, file: StagedFile, path: str, overwrite: bool
    ) -> None:
        self._require_not_printing(path)
        cancelled = self._cancel
        if (
            not overwrite
            and await self._async_files(self._files.size, path) is not None
        ):
            raise PrintDropError(
                "exists", f"{file.name} is already on the printer's SD card."
            )

        @callback
        def show(percent: int) -> None:
            job.percent = percent
            self.async_notify()

        last = 0

        def progress(sent: int) -> None:
            nonlocal last
            percent = min(100, sent * 100 // max(file.size, 1))
            if percent != last:
                last = percent
                self.hass.loop.call_soon_threadsafe(show, percent)

        await self._async_files(
            self._files.upload, file.path, path, progress, cancelled
        )

    async def _async_print(self, path: str, command: dict[str, Any]) -> str:
        """Start the print and find out whether it really started."""
        if self._cancel.is_set():
            raise PrintDropError("cancelled", "Sent, but not started.")
        # Sending can take minutes, so look again right before starting.
        self._require_ready()
        link = self._link
        if link is None:
            raise PrintDropError("offline", "The printer isn't connected.")
        sequence = link.next_sequence()
        message = build_print_command(
            model_id=self.model_id, path=path, sequence_id=sequence, **command
        )
        reply: asyncio.Future[dict[str, Any]] = self.hass.loop.create_future()
        started = asyncio.Event()

        @callback
        def watch() -> None:
            if self.print_state in ACTIVE_STATES:
                started.set()

        self._replies[sequence] = reply
        remove = self.async_add_listener(watch)
        try:
            await self.hass.async_add_executor_job(link.publish, message)
            moving = asyncio.ensure_future(started.wait())
            try:
                await asyncio.wait(
                    {reply, moving},
                    timeout=_REPLY_TIMEOUT,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if reply.done() and (error := reply_error(reply.result())):
                    raise error
                await asyncio.wait({moving}, timeout=_START_TIMEOUT)
            finally:
                moving.cancel()
        finally:
            remove()
            self._replies.pop(sequence, None)
        # Never send the command twice: the first one may still be on its way.
        return "printing" if started.is_set() else "unconfirmed"


def _nested(state: dict[str, Any], *keys: str) -> Any:
    value: Any = state
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _integer(value: Any) -> int | None:
    try:
        return int(value)
    except TypeError, ValueError:
        return None


def _temperature(state: dict[str, Any], part: str) -> list[int | None]:
    """Return the current and target temperature in °C."""
    return [
        round(value) if isinstance(value, (int, float)) else None
        for value in (state.get(f"{part}_temper"), state.get(f"{part}_target_temper"))
    ]


def _load_error_texts() -> dict[str, dict[str, str]]:
    """Read Bambu Lab's explanations of the error codes."""
    return json.loads(_ERROR_TEXTS.read_text(encoding="utf-8"))


def _check_path(path: str) -> None:
    """Only touch 3MF files, and only by a plain absolute path."""
    if (
        not path.startswith("/")
        or ".." in path.split("/")
        or not path.lower().endswith(".3mf")
        or any(ord(char) < 32 for char in path)
    ):
        raise PrintDropError("bad_path", "That isn't a file Print Drop can use.")
