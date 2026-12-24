"""Read sliced 3MF files and match their filaments to the loaded spools."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import re
from typing import Any
from xml.etree import ElementTree
import zipfile

from .errors import PrintDropError

_PLATE_GCODE = re.compile(r"^Metadata/plate_(\d+)\.gcode$")
_MAX_XML = 2 * 1024 * 1024
_MAX_SETTINGS = 8 * 1024 * 1024
_MAX_THUMBNAIL = 1024 * 1024
_MAX_THUMBNAILS_TOTAL = 8 * 1024 * 1024
_MAX_PLATES = 100
_MAX_FILAMENT_ID = 64
_PNG = b"\x89PNG\r\n\x1a\n"

EXTERNAL_SPOOL = 254


@dataclass
class Filament:
    """A filament that a plate uses. The id is its 1-based place in the project."""

    id: int
    type: str
    color: str
    grams: float | None = None


@dataclass
class Plate:
    """One sliced plate."""

    index: int
    filaments: list[Filament] = field(default_factory=list)
    seconds: int | None = None
    grams: float | None = None
    model_id: str | None = None
    nozzle: str | None = None
    bed_type: str | None = None
    thumbnail: str | None = None


@dataclass
class Project:
    """What the page needs to know about a sliced file."""

    plates: list[Plate]
    filament_count: int

    def plate(self, index: int) -> Plate:
        """Return a plate by its number."""
        for plate in self.plates:
            if plate.index == index:
                return plate
        raise PrintDropError("no_plate", f"This file has no sliced plate {index}.")

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly copy."""
        return asdict(self)


def _read(archive: zipfile.ZipFile, name: str, limit: int) -> bytes | None:
    """Read one member, refusing anything larger than expected (zip bombs)."""
    try:
        with archive.open(name) as member:
            data = member.read(limit + 1)
    except KeyError:
        return None
    return data if len(data) <= limit else None


def _number(value: Any, kind: type = float) -> Any:
    try:
        return kind(float(value))
    except TypeError, ValueError, OverflowError:
        return None


def _color(value: Any) -> str:
    """Return #RRGGBB. Only this form may reach the page."""
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})(?:[0-9a-fA-F]{2})?", str(value or ""))
    return f"#{match[1].upper()}" if match else "#808080"


def read_project(path: Path) -> Project:
    """Parse a sliced 3MF. Raises PrintDropError when it cannot be printed."""
    try:
        with zipfile.ZipFile(path) as archive:
            return _parse(archive)
    except (zipfile.BadZipFile, zipfile.LargeZipFile) as err:
        raise PrintDropError(
            "not_3mf",
            "This isn't a sliced 3MF. In Bambu Studio, slice the plate and use "
            "File > Export > Export plate sliced file.",
        ) from err
    except (OSError, RuntimeError, NotImplementedError, EOFError, ValueError) as err:
        raise PrintDropError("damaged", "This file is damaged or incomplete.") from err


def _parse(archive: zipfile.ZipFile) -> Project:
    names = archive.namelist()
    indexes = sorted(int(m[1]) for n in names if (m := _PLATE_GCODE.match(n)))
    if not indexes:
        raise PrintDropError(
            "not_sliced",
            "This 3MF hasn't been sliced, so there is nothing to print yet. In "
            "Bambu Studio, slice the plate and use File > Export > Export plate "
            "sliced file.",
        )
    plates = {index: Plate(index) for index in indexes[:_MAX_PLATES]}

    if raw := _read(archive, "Metadata/slice_info.config", _MAX_XML):
        _read_slice_info(raw, plates)

    count = 0
    if raw := _read(archive, "Metadata/project_settings.config", _MAX_SETTINGS):
        try:
            settings = json.loads(raw)
        except ValueError, RecursionError:
            settings = None
        if isinstance(settings, dict):
            colors = settings.get("filament_colour")
            if isinstance(colors, list):
                count = min(len(colors), _MAX_FILAMENT_ID)
    used = [f.id for plate in plates.values() for f in plate.filaments]
    count = max([count, *used])

    budget = _MAX_THUMBNAILS_TOTAL
    for plate in plates.values():
        image = _read(archive, f"Metadata/plate_{plate.index}.png", _MAX_THUMBNAIL)
        if image and image.startswith(_PNG) and len(image) <= budget:
            budget -= len(image)
            plate.thumbnail = (
                f"data:image/png;base64,{base64.b64encode(image).decode()}"
            )
        if raw := _read(archive, f"Metadata/plate_{plate.index}.json", _MAX_XML):
            try:
                bed = json.loads(raw).get("bed_type")
            except ValueError, AttributeError, RecursionError:
                bed = None
            if isinstance(bed, str):
                plate.bed_type = bed[:40]
    return Project(list(plates.values()), count)


def _read_slice_info(raw: bytes, plates: dict[int, Plate]) -> None:
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise PrintDropError("damaged", "This file has unexpected content.")
    try:
        root = ElementTree.fromstring(raw)  # noqa: S314
    except ElementTree.ParseError:
        return
    for element in root.findall("plate"):
        meta = {m.get("key"): m.get("value") for m in element.findall("metadata")}
        plate = plates.get(_number(meta.get("index"), int) or 0)
        if plate is None:
            continue
        plate.seconds = _number(meta.get("prediction"), int)
        plate.grams = _number(meta.get("weight"))
        plate.model_id = (meta.get("printer_model_id") or "")[:40] or None
        plate.nozzle = (meta.get("nozzle_diameters") or "").split(",")[0][:8] or None
        for item in element.findall("filament"):
            filament_id = _number(item.get("id"), int)
            if filament_id is None or not 1 <= filament_id <= _MAX_FILAMENT_ID:
                continue
            plate.filaments.append(
                Filament(
                    filament_id,
                    (item.get("type") or "?")[:40],
                    _color(item.get("color")),
                    _number(item.get("used_g")),
                )
            )


def _distance(first: str, second: str) -> float:
    """Compare two colors, weighted for how eyes see them."""
    a, b = ([int(_color(c)[i : i + 2], 16) for i in (1, 3, 5)] for c in (first, second))
    mean = (a[0] + b[0]) / 2
    red, green, blue = (x - y for x, y in zip(a, b, strict=True))
    return (
        (2 + mean / 256) * red**2 + 4 * green**2 + (2 + (255 - mean) / 256) * blue**2
    ) ** 0.5


def same_type(first: str, second: str) -> bool:
    """Tell if two filament types are the same material."""
    return first.strip().upper() == second.strip().upper()


def match_filaments(
    filaments: list[Filament], trays: list[dict[str, Any]]
) -> dict[int, int | None]:
    """Pick a loaded tray for each filament: same material, then closest color.

    Closest pairs are settled first so one filament can't take another's exact match.
    """
    pairs = sorted(
        (_distance(f.color, tray["color"]), f.id, tray["slot"])
        for f in filaments
        for tray in trays
        if tray["type"] and same_type(f.type, tray["type"])
    )
    result: dict[int, int | None] = {f.id: None for f in filaments}
    taken: set[int] = set()
    for _, filament_id, slot in pairs:
        if result[filament_id] is None and slot not in taken:
            result[filament_id] = slot
            taken.add(slot)
    # Two filaments of one material may share a spool when there is no other choice.
    for _, filament_id, slot in pairs:
        if result[filament_id] is None:
            result[filament_id] = slot
    return result


def clean_filename(name: str) -> str:
    """Return a name that is safe on the printer's FAT32 card."""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "_", name).strip(" .")
    for ending in (".gcode.3mf", ".3mf"):
        if name.lower().endswith(ending):
            name = name[: -len(ending)]
            break
    else:
        ending = ".3mf"
    while len(name.encode()) > 100:
        name = name[:-1]
    return f"{name.strip(' .') or 'print'}{ending}"
