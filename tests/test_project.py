"""Reading sliced files and choosing spools."""

import pytest
from samples import sliced, unsliced

from custom_components.print_drop.errors import PrintDropError
from custom_components.print_drop.printer import (
    build_print_command,
    developer_mode,
    loaded_trays,
    merge_status,
)
from custom_components.print_drop.project import (
    Filament,
    clean_filename,
    match_filaments,
    read_project,
)


def read(tmp_path, data):
    path = tmp_path / "file.3mf"
    path.write_bytes(data)
    return read_project(path)


def test_reads_plates(tmp_path):
    project = read(
        tmp_path,
        sliced(
            plates=[(2, [(3, "PLA", "#112233FF")]), (1, [(1, "ABS", "red")])], colors=4
        ),
    )
    assert [p.index for p in project.plates] == [1, 2]
    assert project.filament_count == 4
    plate = project.plate(2)
    assert plate.filaments[0].id == 3
    assert plate.filaments[0].color == "#112233"
    assert (plate.seconds, plate.model_id, plate.bed_type) == (
        5460,
        "C12",
        "textured_plate",
    )
    assert plate.thumbnail.startswith("data:image/png;base64,")
    # A color that isn't one must not reach the page's style attributes.
    assert project.plate(1).filaments[0].color == "#808080"


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (unsliced(), "not_sliced"),
        (b"solid stl", "not_3mf"),
        (b"", "not_3mf"),
        (sliced()[:-40], "not_3mf"),
    ],
)
def test_refuses_what_cannot_print(tmp_path, data, code):
    with pytest.raises(PrintDropError) as err:
        read(tmp_path, data)
    assert err.value.code == code


def test_non_png_thumbnail_is_dropped(tmp_path):
    assert read(tmp_path, sliced(thumbnail=b"<svg/>")).plates[0].thumbnail is None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("part.gcode.3mf", "part.gcode.3mf"),
        ("../../etc/part.3mf", "part.3mf"),
        ("a\r\nDELE b.3mf", "a__DELE b.3mf"),
        ("C:\\x\\w?h*.GCODE.3MF", "w_h_.gcode.3mf"),
        ("part.gcode (1).3mf", "part.gcode (1).3mf"),
        ("noextension", "noextension.3mf"),
        ("", "print.3mf"),
        ("ø" * 90 + ".3mf", "ø" * 50 + ".3mf"),
    ],
)
def test_clean_filename(name, expected):
    assert clean_filename(name) == expected


def spool(slot, kind, color):
    return {"slot": slot, "type": kind, "color": color}


def test_matching_prefers_material_then_color():
    trays = [
        spool(0, "PLA", "#9B9EA0"),
        spool(1, "ABS", "#000000"),
        spool(2, "PLA", "#0078BF"),
    ]
    # Black PLA must not become black ABS.
    assert match_filaments([Filament(1, "PLA", "#000000")], trays)[1] != 1
    assert match_filaments(
        [Filament(1, "PLA", "#1070C0"), Filament(4, "pla", "#0078BF")], trays
    ) == {1: 0, 4: 2}
    assert match_filaments([Filament(1, "PETG", "#000000")], trays) == {1: None}


def test_partial_reports_keep_what_they_leave_out():
    state = {
        "gcode_state": "IDLE",
        "ams": {
            "tray_exist_bits": "3",
            "ams": [
                {
                    "id": "0",
                    "humidity": "4",
                    "tray": [
                        {"id": "0", "tray_type": "PLA", "tray_color": "FFFFFFFF"},
                        {"id": "1", "tray_type": "ABS", "tray_color": "000000FF"},
                    ],
                }
            ],
        },
    }
    merge_status(state, {"mc_percent": 5})
    merge_status(
        state, {"ams": {"ams": [{"id": "0", "tray": [{"id": "0", "remain": 9}]}]}}
    )
    assert [t["type"] for t in loaded_trays(state)] == ["PLA", "ABS"]
    assert state["gcode_state"] == "IDLE"
    # Slot 2 is emptied.
    merge_status(state, {"ams": {"ams": [{"id": "0", "tray": [{"id": "1"}]}]}})
    assert [t["type"] for t in loaded_trays(state)] == ["PLA"]
    merge_status(state, {"ams": {"tray_exist_bits": "0"}})
    assert loaded_trays(state) == []


def test_developer_mode():
    assert developer_mode({"fun": "3EC18FFF9CFF"}) is True
    assert developer_mode({"fun": "3EC1AFFF9CFF"}) is False
    assert developer_mode({"flag3": 0x10010}) is False
    assert developer_mode({}) is None


def test_newer_printers_use_another_address():
    def url(model):
        return build_print_command(
            model_id=model,
            path="/a b.3mf",
            plate=1,
            mapping=None,
            options={},
            sequence_id="20001",
        )["print"]["url"]

    assert url("C12") == "file:///sdcard/a b.3mf"
    assert url("N7") == "ftp:///a b.3mf"
