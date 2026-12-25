"""A stand-in for a P1S: implicit FTPS and MQTT over TLS, as far as Print Drop needs."""

from __future__ import annotations

import contextlib
import datetime
import json
from pathlib import Path
import socket
import socketserver
import ssl
import struct
import threading
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

SERIAL = "01P00A000000001"
ACCESS_CODE = "12345678"

DEVELOPER_ON = "3EC18FFF9CFF"
DEVELOPER_OFF = "3EC1AFFF9CFF"


def tray(tray_id, kind, name, color):
    """Return a loaded slot as the printer reports it."""
    return {
        "id": str(tray_id),
        "tray_type": kind,
        "tray_sub_brands": name,
        "tray_color": color,
        "remain": 80,
    }


def make_certificates(folder: Path, serial: str = SERIAL) -> tuple[Path, Path]:
    """Create a CA and a printer certificate that names the serial number."""

    def name(text):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])

    now = datetime.datetime.now(datetime.UTC)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def sign(subject, public_key, is_ca):
        return (
            x509.CertificateBuilder()
            .subject_name(name(subject))
            .issuer_name(name("Fake CA"))
            .public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.BasicConstraints(is_ca, None), critical=True)
            .sign(ca_key, hashes.SHA256())
        )

    pem = serialization.Encoding.PEM
    ca_file, chain = folder / "ca.pem", folder / "printer.pem"
    ca_file.write_bytes(sign("Fake CA", ca_key.public_key(), True).public_bytes(pem))
    chain.write_bytes(
        sign(serial, key.public_key(), False).public_bytes(pem)
        + key.private_bytes(
            pem,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return ca_file, chain


class FakePrinter:
    """The printer. Attributes can be changed while it runs."""

    def __init__(self, chain: Path, mqtt_port=0, ftps_port=0, host="127.0.0.1"):
        self.files: dict[str, bytes] = {}
        self.logins: list[str] = []
        self.commands: list[dict] = []
        self.data_sessions_reused: list[bool] = []
        self.closing = False
        self.replies = True
        self.truncate = False
        self.reply_426 = False
        self.stor_error: str | None = None
        self.write_delay = 0.0
        self.start_works = True
        self.state = {
            "gcode_state": "IDLE",
            "mc_percent": 0,
            "sdcard": True,
            "fun": DEVELOPER_ON,
            "subtask_name": "",
            "ams": {
                "tray_exist_bits": "f",
                "ams": [
                    {
                        "id": "0",
                        "tray": [
                            tray(0, "PLA", "PLA Matte", "9B9EA0FF"),
                            tray(1, "ABS", "ABS", "000000FF"),
                            tray(2, "PLA", "PLA Matte", "0078BFFF"),
                            tray(3, "PA6-GF", "PA6-GF", "6E4B3AFF"),
                        ],
                    }
                ],
            },
            "nozzle_temper": 25.4,
            "nozzle_target_temper": 0,
            "bed_temper": 24.0,
            "bed_target_temper": 0,
            "spd_lvl": 2,
            "stg_cur": 0,
            "lights_report": [{"node": "chamber_light", "mode": "off"}],
            "vt_tray": {"id": "254", "tray_type": "", "tray_color": "00000000"},
        }
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.maximum_version = ssl.TLSVersion.TLSv1_2
        self.context.load_cert_chain(chain)
        self._clients: set[ssl.SSLSocket] = set()
        self._open: set[ssl.SSLSocket] = set()
        self._threads: set[threading.Thread] = set()
        self._servers = [
            self._serve(host, mqtt_port, self._mqtt),
            self._serve(host, ftps_port, self._ftp),
        ]
        self.mqtt_port, self.ftps_port = (s.server_address[1] for s in self._servers)

    def _serve(self, host, port, session):
        fake, context = self, self.context

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                fake._threads.add(threading.current_thread())
                with contextlib.suppress(OSError, struct.error, IndexError):
                    with context.wrap_socket(self.request, server_side=True) as sock:
                        fake._open.add(sock)
                        try:
                            session(sock)
                        finally:
                            fake._open.discard(sock)

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True
            block_on_close = False

        server = Server((host, port), Handler)
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        return server

    def close(self):
        self.closing = True
        for server in self._servers:
            server.shutdown()
            server.server_close()
        for sock in list(self._open):
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
        for thread in list(self._threads):
            thread.join(5)

    # MQTT

    def report(self, **changes):
        """Send a partial status, like a P1S does."""
        self._publish({"print": {"command": "push_status", **changes}})

    def _publish(self, message):
        topic = f"device/{SERIAL}/report".encode()
        body = struct.pack("!H", len(topic)) + topic + json.dumps(message).encode()
        length, size = b"", len(body)
        while True:
            size, digit = divmod(size, 128)
            length += bytes([digit | (128 if size else 0)])
            if not size:
                break
        for client in list(self._clients):
            with contextlib.suppress(OSError):
                client.sendall(b"\x30" + length + body)

    @staticmethod
    def _packet(stream):
        kind = stream.read(1)[0]
        size = shift = 0
        while True:
            digit = stream.read(1)[0]
            size |= (digit & 127) << shift
            shift += 7
            if not digit & 128:
                return kind >> 4, stream.read(size)

    def _mqtt(self, sock):
        stream = sock.makefile("rb")
        _, body = self._packet(stream)
        at, fields = 10, []
        for _ in range(3):  # client id, user name, password
            size = struct.unpack_from("!H", body, at)[0]
            fields.append(body[at + 2 : at + 2 + size].decode())
            at += 2 + size
        self.logins.append(fields[2])
        if fields[1:] != ["bblp", ACCESS_CODE]:
            sock.sendall(b"\x20\x02\x00\x05")
            return
        sock.sendall(b"\x20\x02\x00\x00")
        try:
            while True:
                kind, body = self._packet(stream)
                if kind == 8:
                    size = struct.unpack_from("!H", body, 2)[0]
                    topic = body[4 : 4 + size].decode()
                    sock.sendall(b"\x90\x03" + body[:2] + b"\x00")
                    if topic == f"device/{SERIAL}/report":
                        self._clients.add(sock)
                elif kind == 3:
                    size = struct.unpack_from("!H", body)[0]
                    self._request(json.loads(body[2 + size :]))
                elif kind == 12:
                    sock.sendall(b"\xd0\x00")
                elif kind == 14:
                    return
        finally:
            self._clients.discard(sock)

    def _request(self, message):
        if "pushing" in message:
            self.report(**self.state)
            return
        self.commands.append(message)
        if not self.replies:
            return
        if "project_file" not in json.dumps(message):
            self._control(message)
            return
        command = message["print"]
        reply = {k: command[k] for k in ("sequence_id", "command")}
        if self.state["fun"] == DEVELOPER_OFF:
            reply |= {
                "result": "failed",
                "reason": "mqtt message verify failed",
                "err_code": 84033543,
            }
            self._publish({"print": reply})
            return
        self._publish({"print": {**reply, "result": "success"}})
        if self.start_works:
            self.state |= {
                "gcode_state": "RUNNING",
                "subtask_name": command["subtask_name"],
            }
            time.sleep(0.05)
            self.report(
                gcode_state="RUNNING",
                subtask_name=command["subtask_name"],
                mc_percent=3,
                layer_num=4,
                total_layer_num=120,
                mc_remaining_time=95,
            )

    def _control(self, message):
        """Do what the buttons on the page ask for."""
        command = next(iter(message.values()))
        match command["command"]:
            case "ledctrl":
                light = {"node": command["led_node"], "mode": command["led_mode"]}
                change = {"lights_report": [light]}
            case "print_speed":
                change = {"spd_lvl": int(command["param"])}
            case name:
                states = {"pause": "PAUSE", "resume": "RUNNING", "stop": "FAILED"}
                change = {"gcode_state": states[name]}
        self.state |= change
        self.report(**change)

    # FTPS

    def _ftp(self, sock):
        def say(text):
            sock.sendall(f"{text}\r\n".encode())

        listener = None
        user = None
        say("220 (vsFTPd 3.0.5)")
        for raw in sock.makefile("rb"):
            verb, _, value = raw.decode().strip().partition(" ")
            path = value if value.startswith("/") else f"/{value}"
            match verb.upper():
                case "USER":
                    user = value
                    say("331 Please specify the password.")
                case "PASS":
                    self.logins.append(value)
                    if (user, value) != ("bblp", ACCESS_CODE):
                        say("530 Login incorrect.")
                        return
                    say("230 Login successful.")
                case "PBSZ" | "PROT" | "TYPE":
                    say("200 OK.")
                case "PASV":
                    listener = socket.create_server((sock.getsockname()[0], 0))
                    port = listener.getsockname()[1]
                    # The address in the reply is nonsense on real printers as well.
                    say(f"227 Passive (0,0,0,0,{port >> 8},{port & 255}).")
                case "SIZE":
                    if path in self.files:
                        say(f"213 {len(self.files[path])}")
                    else:
                        say("550 Could not get file size.")
                case "DELE":
                    if self.files.pop(path, None) is None:
                        say("550 Delete operation failed.")
                    else:
                        say("250 Delete operation successful.")
                case "STOR" if self.stor_error:
                    listener.close()
                    say(self.stor_error)
                case "STOR":
                    say("150 Ok to send data.")
                    data = bytearray()
                    self.files[path] = b""
                    with self._data(listener) as conn, contextlib.suppress(OSError):
                        while chunk := conn.recv(65536):
                            data += chunk
                            if self.closing:
                                return
                            time.sleep(self.write_delay)
                    if path in self.files:  # not deleted in the meantime
                        self.files[path] = bytes(data[:-10] if self.truncate else data)
                    say(
                        "426 Failure reading network stream."
                        if self.reply_426
                        else "226 Transfer complete."
                    )
                case "LIST" | "RETR":
                    if verb.upper() == "RETR":
                        body = self.files.get(path)
                    elif value in ("/", "/cache"):
                        folder = "/" if value == "/" else "/cache/"
                        body = "".join(
                            f"-rwxr-xr-x    1 103      107      {len(data):8} "
                            f"Dec 23 18:04 {name.removeprefix(folder)}\r\n"
                            for name, data in self.files.items()
                            if name.startswith(folder)
                            and "/" not in name.removeprefix(folder)
                        ).encode()
                        body += b"drwxr-xr-x    2 103      107          4096 Dec 01 10:00 timelapse\r\n"
                    else:
                        body = None
                    if body is None:
                        listener.close()
                        say("550 Failed to open file.")
                        continue
                    say("150 Here it comes.")
                    with self._data(listener) as conn:
                        conn.sendall(body)
                    say("226 Done.")
                case "QUIT":
                    say("221 Goodbye.")
                    return
                case _:
                    say("500 Unknown command.")

    @contextlib.contextmanager
    def _data(self, listener):
        raw, _ = listener.accept()
        listener.close()
        with self.context.wrap_socket(raw, server_side=True) as conn:
            self.data_sessions_reused.append(conn.session_reused)
            yield conn
