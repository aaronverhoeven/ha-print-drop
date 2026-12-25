"""Talk to a Bambu Lab printer over the local network: FTPS for files, MQTT for control."""

from __future__ import annotations

from collections.abc import Callable
import contextlib
import ftplib
import json
import logging
from pathlib import Path
import re
import socket
import ssl
import threading
import time
from typing import Any
import uuid

from cryptography import x509
from cryptography.x509.oid import NameOID
import paho.mqtt.client as mqtt

from .const import FTPS_PORT, MQTT_PORT, SDCARD_URL_MODELS, USERNAME
from .errors import (
    Cancelled,
    CannotConnect,
    CertificateError,
    InvalidAuth,
    PrintDropError,
)

_LOGGER = logging.getLogger(__name__)

_CA_FILE = Path(__file__).parent / "certs" / "bambu_ca.pem"
_CHUNK = 64 * 1024
_COMMAND_TIMEOUT = 15
# A P1S can stop reading for a long time while its SD card catches up.
_DATA_TIMEOUT = 120
_LIST_LINE = re.compile(
    r"^-\S*\s+\d+\s+\S+\s+\S+\s+(\d+)\s+(\S+\s+\d+\s+[\d:]+)\s(.+)$"
)

# Printers with authorization control answer unsigned commands with this code.
_ERR_VERIFY_FAILED = 84033543


def _common_name(der: bytes) -> str:
    names = x509.load_der_x509_certificate(der).subject.get_attributes_for_oid(
        NameOID.COMMON_NAME
    )
    return str(names[0].value) if names else ""


def create_ssl_context(serial: str | None, verify: bool) -> ssl.SSLContext:
    """Create a context that only finishes a handshake with the expected printer.

    Each printer's certificate is signed by Bambu Lab and names its serial number.
    Checking that during the handshake means the access code is never sent to another
    device that took over the printer's address. This does blocking I/O.
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    # Some firmware never answers a TLS 1.3 hello.
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    if not verify:
        context.verify_mode = ssl.CERT_NONE
        return context
    context.load_verify_locations(cafile=_CA_FILE)
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT

    if serial is not None:

        class PrinterSocket(ssl.SSLSocket):
            """A socket that checks the serial number as part of the handshake."""

            def do_handshake(self, block: bool = False) -> None:
                super().do_handshake(block)
                der = self.getpeercert(binary_form=True)
                if der is None or _common_name(der) != serial:
                    raise ssl.SSLCertVerificationError(
                        "certificate is for a different printer"
                    )

        context.sslsocket_class = PrinterSocket
    return context


def _translate(err: Exception) -> PrintDropError:
    """Turn a network error into one the user can act on."""
    if isinstance(err, PrintDropError):
        return err
    if isinstance(err, ssl.SSLCertVerificationError):
        return CertificateError(
            "certificate",
            "The device at this address couldn't prove it is this printer, so "
            "nothing was sent to it.",
        )
    if isinstance(err, ftplib.error_perm):
        reply = str(err)[:3]
        if reply == "530":
            return InvalidAuth("invalid_auth", "The printer refused the access code.")
        if reply in ("552", "452"):
            return PrintDropError("card_full", "The printer's SD card is full.")
        if reply in ("550", "553"):
            return PrintDropError(
                "card_refused",
                "The printer wouldn't accept that file operation. Check that the SD "
                "card is in and not write-protected.",
            )
    if isinstance(err, (OSError, EOFError, ftplib.Error)):
        return CannotConnect(
            "cannot_connect", "Lost contact with the printer. Is it on and on Wi-Fi?"
        )
    raise err


def read_serial(host: str, verify: bool) -> str:
    """Return the serial number in the printer's certificate."""
    context = create_ssl_context(None, verify)
    try:
        with (
            socket.create_connection((host, MQTT_PORT), timeout=10) as raw,
            context.wrap_socket(raw) as sock,
        ):
            der = sock.getpeercert(binary_form=True)
    except (OSError, ValueError) as err:
        if isinstance(err, UnicodeError):
            raise CannotConnect("cannot_connect", "That address isn't valid.") from err
        raise _translate(err) from err
    return _common_name(der) if der else ""


class _PrinterFTP(ftplib.FTP_TLS):
    """FTPS client for the printer: TLS from the first byte, reused on data channels."""

    _socket: ssl.SSLSocket | None = None

    @property
    def sock(self) -> ssl.SSLSocket | None:
        """Return the control socket."""
        return self._socket

    @sock.setter
    def sock(self, value: socket.socket | None) -> None:
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value)
        self._socket = value

    def ntransfercmd(self, cmd: str, rest: Any = None) -> tuple[socket.socket, Any]:
        """Open a data channel in the control channel's TLS session."""
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)  # noqa: S321
        try:
            conn.settimeout(_DATA_TIMEOUT)
            conn = self.context.wrap_socket(conn, session=self.sock.session)
        except BaseException:
            conn.close()
            raise
        return conn, size


class PrinterFiles:
    """The printer's SD card. Every method blocks and opens its own connection."""

    def __init__(self, host: str, access_code: str, context: ssl.SSLContext) -> None:
        """Initialize the client."""
        self._host = host
        self._access_code = access_code
        self._context = context

    @contextlib.contextmanager
    def _connect(self) -> Any:
        ftp = _PrinterFTP(context=self._context, timeout=_COMMAND_TIMEOUT)
        try:
            ftp.connect(self._host, FTPS_PORT)
            ftp.login(USERNAME, self._access_code)
            ftp.prot_p()
            yield ftp
            with contextlib.suppress(OSError, EOFError, ftplib.Error):
                ftp.quit()
        except (OSError, EOFError, ftplib.Error) as err:
            _LOGGER.debug("FTPS failed: %s: %s", type(err).__name__, err)
            raise _translate(err) from err
        finally:
            ftp.close()

    def test(self) -> None:
        """Check that the printer accepts the access code."""
        with self._connect():
            pass

    def size(self, path: str) -> int | None:
        """Return a file's size, or None when it isn't there."""
        with self._connect() as ftp:
            return self._size(ftp, path)

    @staticmethod
    def _size(ftp: ftplib.FTP, path: str) -> int | None:
        ftp.voidcmd("TYPE I")
        try:
            return ftp.size(path)
        except ftplib.error_perm:
            return None

    def list(self) -> list[dict[str, Any]]:
        """List the 3MF files in the folders that slicers use."""
        files: list[dict[str, Any]] = []
        with self._connect() as ftp:
            for folder in ("/", "/cache"):
                try:
                    listing = self._read(ftp, f"LIST {folder}")
                except ftplib.error_perm:
                    continue
                for line in listing.decode(errors="replace").splitlines():
                    match = _LIST_LINE.match(line)
                    if match and match[3].lower().endswith(".3mf"):
                        files.append(
                            {
                                "path": f"{folder.rstrip('/')}/{match[3]}",
                                "name": match[3],
                                "size": int(match[1]),
                                "modified": match[2],
                            }
                        )
        return files

    @staticmethod
    def _read(ftp: ftplib.FTP, command: str) -> bytes:
        """Read a short answer, without the TLS goodbye that printers may skip."""
        ftp.voidcmd("TYPE A")
        data = bytearray()
        with ftp.transfercmd(command) as conn:
            while chunk := conn.recv(_CHUNK):
                data += chunk
        ftp.voidresp()
        return bytes(data)

    def upload(
        self,
        source: Path,
        target: str,
        progress: Callable[[int], None],
        cancelled: threading.Event,
    ) -> None:
        """Send a file and check that all of it arrived."""
        total = source.stat().st_size
        with self._connect() as ftp:
            started = False
            try:
                ftp.voidcmd("TYPE I")
                with source.open("rb") as handle:
                    conn = ftp.transfercmd(f"STOR {target}")
                    started = True
                    sent = 0
                    # Closed without a TLS goodbye: the printer never answers one.
                    with conn:
                        while chunk := handle.read(_CHUNK):
                            if cancelled.is_set():
                                raise Cancelled
                            conn.sendall(chunk)
                            sent += len(chunk)
                            progress(sent)
                ftp.sock.settimeout(_DATA_TIMEOUT)
                try:
                    ftp.voidresp()
                except ftplib.error_temp as err:
                    # Some firmware reports 426 because of the missing goodbye. The
                    # size check below decides whether the file is really there.
                    if not str(err).startswith("426"):
                        raise
                ftp.sock.settimeout(_COMMAND_TIMEOUT)
                if self._size(ftp, target) != total:
                    raise PrintDropError(
                        "incomplete", "The printer didn't receive the whole file."
                    )
            except Exception:
                if started:
                    self._remove_partial(target)
                raise

    def _remove_partial(self, target: str) -> None:
        """Delete a half-sent file so nobody prints it."""
        try:
            with self._connect() as ftp:
                ftp.delete(target)
        except PrintDropError:
            _LOGGER.warning("Could not remove the incomplete file %s", target)

    def download(self, path: str, target: Path, limit: int) -> None:
        """Copy a file from the SD card."""
        with self._connect() as ftp:
            size = self._size(ftp, path)
            if size is None:
                raise PrintDropError("missing", "That file is no longer on the card.")
            if size > limit:
                raise PrintDropError("too_large", "That file is too large to open.")
            received = 0
            with target.open("wb") as handle, ftp.transfercmd(f"RETR {path}") as conn:
                while received < size and (chunk := conn.recv(_CHUNK)):
                    received += len(chunk)
                    handle.write(chunk)
            if received != size:
                raise PrintDropError("incomplete", "The file didn't download fully.")

    def delete(self, path: str) -> None:
        """Delete a file from the SD card."""
        with self._connect() as ftp:
            ftp.delete(path)


def merge_status(state: dict[str, Any], update: dict[str, Any]) -> None:
    """Fold a partial report into the known state, as P1 printers only send changes."""
    for key, value in update.items():
        known = state.get(key)
        if key == "ams" and isinstance(value, dict) and isinstance(known, dict):
            units = value.get("ams")
            known.update({k: v for k, v in value.items() if k != "ams"})
            if isinstance(units, list):
                known["ams"] = _merge_units(known.get("ams"), units)
        elif isinstance(value, dict) and isinstance(known, dict):
            merge_status(known, value)
        else:
            state[key] = value


def _by_id(items: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(items, list):
        return {}
    return {str(i["id"]): i for i in items if isinstance(i, dict) and "id" in i}


def _merge_units(known: Any, units: list[Any]) -> list[dict[str, Any]]:
    old = _by_id(known)
    # A unit that is unplugged disappears from the list, so the new list decides.
    merged = []
    for unit_id, unit in _by_id(units).items():
        before = old.get(unit_id, {})
        trays = _by_id(before.get("tray"))
        for tray_id, tray in _by_id(unit.get("tray")).items():
            # An emptied slot is reported with nothing but its id and state.
            if set(tray) <= {"id", "state"}:
                trays[tray_id] = tray
            else:
                trays[tray_id] = {**trays.get(tray_id, {}), **tray}
        merged.append({**before, **unit, "tray": list(trays.values())})
    return merged


def loaded_trays(state: dict[str, Any]) -> list[dict[str, Any]]:
    """List the AMS slots that hold a known filament."""
    ams = state.get("ams")
    if not isinstance(ams, dict):
        return []
    try:
        present = int(str(ams.get("tray_exist_bits")), 16)
    except ValueError:
        present = None
    trays = []
    for unit in _by_id(ams.get("ams")).values():
        for tray in _by_id(unit.get("tray")).values():
            try:
                unit_id, tray_id = int(unit["id"]), int(tray["id"])
            except TypeError, ValueError:
                continue
            # A single-slot AMS HT is addressed by its own id, from 128 up.
            slot = unit_id if unit_id >= 128 else unit_id * 4 + tray_id
            if present is not None and slot < 16 and not present >> slot & 1:
                continue
            if not tray.get("tray_type"):
                continue
            trays.append(
                _describe(tray, slot, f"{chr(65 + unit_id % 128)}{tray_id + 1}")
            )
    return trays


def external_spool(state: dict[str, Any]) -> dict[str, Any] | None:
    """Return what the printer thinks is on the external spool holder."""
    tray = state.get("vt_tray")
    if not isinstance(tray, dict):
        return None
    return _describe(tray, 254, "External")


def _describe(tray: dict[str, Any], slot: int, label: str) -> dict[str, Any]:
    color = str(tray.get("tray_color") or "")
    remain = tray.get("remain")
    return {
        "slot": slot,
        "label": label,
        "type": str(tray.get("tray_type") or ""),
        "name": str(tray.get("tray_sub_brands") or tray.get("tray_type") or ""),
        "color": f"#{color[:6]}"
        if re.fullmatch(r"[0-9a-fA-F]{6,8}", color)
        else "#808080",
        "remain": remain if isinstance(remain, int) and 0 < remain <= 100 else None,
    }


def developer_mode(state: dict[str, Any]) -> bool | None:
    """Tell if the printer accepts commands from here. None when it doesn't say."""
    fun = state.get("fun")
    if isinstance(fun, str) and fun:
        try:
            return not int(fun, 16) & 0x20000000
        except ValueError:
            return None
    flags = state.get("flag3")
    if isinstance(flags, int):
        return not flags & 0x10
    return None


def build_print_command(
    *,
    model_id: str | None,
    path: str,
    plate: int,
    mapping: list[int] | None,
    options: dict[str, bool],
    sequence_id: str,
) -> dict[str, Any]:
    """Build the MQTT message that starts a file on the SD card.

    mapping has one AMS slot per filament of the project, -1 for those this plate
    doesn't use. None prints from the external spool.
    """
    relative = path.lstrip("/")
    legacy = model_id in SDCARD_URL_MODELS
    leveling = options.get("bed_leveling", True)
    flow = options.get("flow_cali", False)
    return {
        "print": {
            "sequence_id": sequence_id,
            "command": "project_file",
            "param": f"Metadata/plate_{plate}.gcode",
            "url": f"file:///sdcard/{relative}" if legacy else f"ftp:///{relative}",
            "bed_type": "auto",
            "timelapse": options.get("timelapse", False),
            "bed_leveling": leveling,
            "auto_bed_leveling": int(leveling),
            "flow_cali": flow,
            "extrude_cali_flag": int(flow),
            "vibration_cali": options.get("vibration_cali", True),
            "layer_inspect": False,
            "use_ams": mapping is not None,
            "ams_mapping": mapping if mapping is not None else [-1],
            "subtask_name": re.sub(
                r"(\.gcode)?\.3mf$", "", relative.rsplit("/", 1)[-1]
            ),
            "profile_id": "0",
            "project_id": "0",
            "subtask_id": "0",
            "task_id": "0",
        }
    }


def light_on(state: dict[str, Any]) -> bool | None:
    """Tell if the chamber light is on. None when the printer has none."""
    for light in state.get("lights_report") or []:
        if isinstance(light, dict) and light.get("node") == "chamber_light":
            return light.get("mode") != "off"
    return None


def build_control(action: str, value: Any, sequence_id: str) -> dict[str, Any]:
    """Build the MQTT message for a control on the page."""
    if action == "light":
        return {
            "system": {
                "sequence_id": sequence_id,
                "command": "ledctrl",
                "led_node": "chamber_light",
                "led_mode": "on" if value else "off",
                "led_on_time": 500,
                "led_off_time": 500,
                "loop_times": 0,
                "interval_time": 0,
            }
        }
    if action == "speed":
        return {
            "print": {
                "sequence_id": sequence_id,
                "command": "print_speed",
                "param": str(value),
            }
        }
    return {"print": {"sequence_id": sequence_id, "command": action}}


def reply_error(reply: dict[str, Any]) -> PrintDropError | None:
    """Return why the printer turned down a command, or None if it accepted it."""
    result = str(reply.get("result", "")).lower()
    code = reply.get("err_code")
    if result in ("", "success") and not code:
        return None
    reason = str(reply.get("reason") or "")[:200]
    if code == _ERR_VERIFY_FAILED or "verif" in reason.lower():
        return PrintDropError(
            "developer_mode",
            "The printer only starts prints from Home Assistant in Developer Mode. "
            "The file is on its SD card, so you can start it on the printer's screen.",
        )
    detail = reason or (f"code {code}" if code else "no reason given")
    return PrintDropError("refused", f"The printer refused to start: {detail}.")


class PrinterLink:
    """A lasting MQTT connection. Callbacks run on the MQTT thread."""

    def __init__(
        self,
        host: str,
        serial: str,
        access_code: str,
        context: ssl.SSLContext,
        *,
        on_report: Callable[[dict[str, Any]], None],
        on_connection: Callable[[bool, bool], None],
    ) -> None:
        """Initialize the link. on_connection gets (connected, access code refused)."""
        self._host = host
        self._serial = serial
        self._on_report = on_report
        self._on_connection = on_connection
        # Bambu Lab's own clients count in this range and some firmware insists on it.
        self._sequence = 20000
        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"print-drop-{uuid.uuid4().hex[:12]}",
            protocol=mqtt.MQTTv311,
        )
        self._client.username_pw_set(USERNAME, access_code)
        self._client.tls_set_context(context)
        self._client.reconnect_delay_set(2, 120)
        self._client.on_connect = self._connected
        self._client.on_disconnect = self._disconnected
        self._client.on_message = self._message

    def start(self) -> None:
        """Connect in the background and keep reconnecting."""
        self._client.connect_async(self._host, MQTT_PORT, keepalive=30)
        self._client.loop_start()

    def stop(self) -> None:
        """Disconnect. This blocks until the thread ends."""
        self._client.disconnect()
        self._client.loop_stop()

    def next_sequence(self) -> str:
        """Return an id to recognize the printer's reply by."""
        self._sequence = 20000 + (self._sequence - 19999) % 10000
        return str(self._sequence)

    def publish(self, message: dict[str, Any]) -> None:
        """Send a command."""
        info = self._client.publish(
            f"device/{self._serial}/request", json.dumps(message)
        )
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise CannotConnect("cannot_connect", "The printer isn't connected.")

    def _connected(
        self, client: mqtt.Client, _userdata: Any, _flags: Any, reason: Any, _props: Any
    ) -> None:
        if reason.is_failure:
            refused = reason.value in (134, 135)
            self._on_connection(False, refused)
            return
        client.subscribe(f"device/{self._serial}/report")
        self._on_connection(True, False)
        # Ask for everything once. P1 printers struggle when this is asked often.
        self.publish(
            {
                "pushing": {
                    "sequence_id": self.next_sequence(),
                    "command": "pushall",
                    "version": 1,
                    "push_target": 1,
                }
            }
        )

    def _disconnected(
        self,
        _client: mqtt.Client,
        _userdata: Any,
        _flags: Any,
        _reason: Any,
        _props: Any,
    ) -> None:
        self._on_connection(False, False)

    def _message(
        self, _client: mqtt.Client, _userdata: Any, message: mqtt.MQTTMessage
    ) -> None:
        try:
            payload = json.loads(message.payload)
        except ValueError:
            return
        if isinstance(payload, dict) and isinstance(payload.get("print"), dict):
            self._on_report(payload["print"])


def check_link(
    host: str, serial: str, access_code: str, context: ssl.SSLContext
) -> None:
    """Check that the printer answers over MQTT with this serial and access code."""
    done = threading.Event()
    outcome: dict[str, bool] = {}

    def on_connection(connected: bool, refused: bool) -> None:
        outcome["connected"] = outcome.get("connected", False) or connected
        if refused:
            outcome["refused"] = True
            done.set()

    def on_report(_report: dict[str, Any]) -> None:
        outcome["report"] = True
        done.set()

    link = PrinterLink(
        host,
        serial,
        access_code,
        context,
        on_report=on_report,
        on_connection=on_connection,
    )
    link.start()
    deadline = time.monotonic() + 15
    done.wait(max(0, deadline - time.monotonic()))
    link.stop()
    if outcome.get("refused"):
        raise InvalidAuth("invalid_auth", "The printer refused the access code.")
    if not outcome.get("report"):
        raise CannotConnect("no_report", "The printer didn't send its status.")
