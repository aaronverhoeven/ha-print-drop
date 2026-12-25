"""Constants for Print Drop."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "print_drop"

CONF_ACCESS_CODE: Final = "access_code"
CONF_SERIAL: Final = "serial"
CONF_VERIFY_CERT: Final = "verify_certificate"

PANEL_URL: Final = "print-drop"
STATIC_URL: Final = "/print_drop_static"

MQTT_PORT: Final = 8883
FTPS_PORT: Final = 990
USERNAME: Final = "bblp"

MEGABYTE: Final = 1024 * 1024
MAX_UPLOAD_SIZE: Final = 500 * MEGABYTE
# Never fill the disk Home Assistant itself runs from.
MIN_FREE_SPACE: Final = 500 * MEGABYTE
STAGED_TTL: Final = 24 * 60 * 60

# First characters of the serial number -> (model name, model id used by slicers).
MODELS: Final[dict[str, tuple[str, str]]] = {
    "00M": ("X1 Carbon", "BL-P001"),
    "00W": ("X1", "BL-P002"),
    "03W": ("X1E", "C13"),
    "01S": ("P1P", "C11"),
    "01P": ("P1S", "C12"),
    "030": ("A1 mini", "N1"),
    "039": ("A1", "N2S"),
    "22E": ("P2S", "N7"),
}
MODEL_NAMES: Final = {model_id: name for name, model_id in MODELS.values()}

# These printers address the SD card with file:///sdcard/. Newer ones use ftp:///.
SDCARD_URL_MODELS: Final = {
    "BL-P001",
    "BL-P002",
    "C13",
    "C11",
    "C12",
    "N1",
    "N2S",
}

# gcode_state values in which the printer accepts a new job.
READY_STATES: Final = {"IDLE", "FINISH", "FAILED"}
ACTIVE_STATES: Final = {"PREPARE", "SLICING", "RUNNING", "PAUSE"}

# Print watcher settings, in the entry's options.
CONF_WATCH: Final = "watch"
CONF_AI_ENTITY: Final = "ai_entity"
CONF_CAMERA: Final = "camera"
CONF_INTERVAL: Final = "interval"
CONF_REACTION: Final = "reaction"
CONF_NOTIFY: Final = "notify"
CONF_LIGHT: Final = "light"
CONF_COMPARE: Final = "compare"
CONF_BY_LAYER: Final = "by_layer"
CONF_REFERENCE_EVERY: Final = "reference_every"
DEFAULT_INTERVAL: Final = 60
DEFAULT_REFERENCE_EVERY: Final = 5
REACTION_NOTIFY: Final = "notify"
REACTION_PAUSE: Final = "pause"
REACTION_STOP: Final = "stop"
