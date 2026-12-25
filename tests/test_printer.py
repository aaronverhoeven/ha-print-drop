"""The connection to the printer, and transfers from start to end."""

import asyncio
import json
import logging

from conftest import until
from fake_printer import (
    ACCESS_CODE,
    DEVELOPER_OFF,
    SERIAL,
    FakePrinter,
    make_certificates,
)
import pytest
from samples import sliced, unsliced

from custom_components.print_drop import coordinator as coordinator_module
from custom_components.print_drop import printer as printer_module
from custom_components.print_drop.const import DOMAIN
from custom_components.print_drop.diagnostics import async_get_config_entry_diagnostics
from custom_components.print_drop.errors import PrintDropError
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError


async def stage(hass, data=None, name="part.gcode.3mf"):
    data = sliced() if data is None else data

    async def chunks():
        for at in range(0, len(data), 1000):
            yield data[at : at + 1000]

    return await hass.data[DOMAIN].async_receive(name, len(data), chunks())


async def send(hass, entry, data=None, **options):
    file = await stage(hass, data)
    return await entry.runtime_data.async_begin(file, **options)


async def test_send_and_print(hass, fake, entry):
    data = sliced(
        plates=[
            (1, [(1, "PLA", "#FFFFFF")]),
            (2, [(2, "PLA", "#0078BF"), (4, "ABS", "#000000")]),
        ],
        colors=5,
        padding=300_000,
    )
    job = await send(hass, entry, data, start=True, plate=2, plate_clear=True)
    assert (job.phase, job.error, job.percent) == ("printing", None, 100)
    assert fake.files == {"/part.gcode.3mf": data}
    (message,) = fake.commands
    command = message["print"]
    assert command["param"] == "Metadata/plate_2.gcode"
    assert command["url"] == "file:///sdcard/part.gcode.3mf"
    assert command["use_ams"] is True
    assert command["ams_mapping"] == [-1, 2, -1, 1, -1]
    assert command["subtask_name"] == "part"
    assert 20000 <= int(command["sequence_id"]) < 30000
    # Printers with vsftpd-style rules refuse data channels without this.
    assert fake.data_sessions_reused == [True]
    assert hass.states.get("sensor.p1s_file_transfer").state == "printing"


async def test_only_send_while_printing(hass, fake, entry):
    fake.report(gcode_state="RUNNING", subtask_name="other")
    await until(lambda: entry.runtime_data.print_state == "RUNNING")
    job = await send(hass, entry, start=False)
    assert job.phase == "sent"
    assert fake.commands == []
    with pytest.raises(PrintDropError, match="busy"):
        await send(hass, entry, start=True, plate_clear=True)


async def test_does_not_replace_the_file_being_printed(hass, fake, entry):
    fake.files["/part.gcode.3mf"] = b"old"
    fake.report(gcode_state="RUNNING", subtask_name="part")
    await until(lambda: entry.runtime_data.print_state == "RUNNING")
    job = await send(hass, entry, start=False, overwrite=True)
    assert job.code == "in_use"
    with pytest.raises(PrintDropError):
        await entry.runtime_data.async_delete_file("/part.gcode.3mf")
    assert fake.files["/part.gcode.3mf"] == b"old"


async def test_asks_before_replacing(hass, fake, entry):
    fake.files["/part.gcode.3mf"] = b"old"
    job = await send(hass, entry, start=False)
    assert (job.phase, job.code) == ("failed", "exists")
    assert fake.files["/part.gcode.3mf"] == b"old"
    assert (await send(hass, entry, start=False, overwrite=True)).phase == "sent"
    assert fake.files["/part.gcode.3mf"] == sliced()


@pytest.mark.parametrize(
    ("change", "options", "code"),
    [
        ({}, {"plate_clear": False}, "plate_not_clear"),
        ({"fun": DEVELOPER_OFF}, {}, "developer_mode"),
        ({"gcode_state": "PAUSE"}, {}, "printing"),
        ({}, {"plate": 9}, "no_plate"),
        ({}, {"mapping": {1: 1}}, "wrong_filament"),
        ({}, {"mapping": {1: 7}}, "no_filament"),
        ({}, {"data": sliced(model="N1")}, "wrong_model"),
        ({}, {"data": sliced(plates=[(1, [(1, "PETG", "#000000")])])}, "no_filament"),
        ({}, {"data": sliced(plates=[(1, [])])}, "no_filament_info"),
    ],
)
async def test_refuses_to_start(hass, fake, entry, change, options, code):
    if change:
        fake.report(**change)
        await until(lambda: change.items() <= entry.runtime_data._state.items())
    with pytest.raises(PrintDropError) as err:
        await send(hass, entry, **{"start": True, "plate_clear": True, **options})
    assert err.value.code == code
    assert fake.commands == []
    assert fake.files == {}


async def test_accepted_mismatch_and_external_spool(hass, fake, entry):
    await send(
        hass, entry, start=True, plate_clear=True, mapping={1: 1}, accept_mismatch=True
    )
    assert fake.commands[0]["print"]["ams_mapping"] == [1]
    fake.state["gcode_state"] = "FINISH"
    fake.report(gcode_state="FINISH")
    await until(lambda: entry.runtime_data.print_state == "FINISH")
    await send(hass, entry, start=True, plate_clear=True, external=True, overwrite=True)
    assert fake.commands[1]["print"]["use_ams"] is False


async def test_printer_turns_the_command_down(hass, fake, entry):
    # The status said nothing about Developer Mode, but the printer still refuses.
    entry.runtime_data._state.pop("fun")
    fake.state["fun"] = DEVELOPER_OFF
    job = await send(hass, entry, start=True, plate_clear=True)
    assert (job.phase, job.code) == ("failed", "developer_mode")
    assert "/part.gcode.3mf" in fake.files


async def test_silent_printer_is_not_asked_twice(hass, fake, entry, monkeypatch):
    monkeypatch.setattr(coordinator_module, "_REPLY_TIMEOUT", 0.2)
    monkeypatch.setattr(coordinator_module, "_START_TIMEOUT", 0.2)
    fake.replies = False
    job = await send(hass, entry, start=True, plate_clear=True)
    assert job.phase == "unconfirmed"
    assert len(fake.commands) == 1


async def test_print_that_began_during_the_upload_is_left_alone(hass, fake, entry):
    fake.write_delay = 0.05
    file = await stage(hass, sliced(padding=500_000))
    task = entry.runtime_data.async_begin(file, start=True, plate_clear=True)
    await until(lambda: fake.data_sessions_reused)
    fake.report(gcode_state="RUNNING", subtask_name="other")
    job = await task
    assert job.code == "printing"
    assert fake.commands == []


async def test_cancel_removes_the_partial_file(hass, fake, entry):
    fake.write_delay = 0.05
    file = await stage(hass, sliced(padding=20_000_000))
    task = entry.runtime_data.async_begin(file, start=False)
    with pytest.raises(PrintDropError, match="Another file"):
        entry.runtime_data.async_begin(file, start=False)
    await until(lambda: fake.data_sessions_reused)
    entry.runtime_data.async_cancel()
    assert (await task).phase == "cancelled"
    assert fake.files == {}


async def test_incomplete_transfer_is_noticed(hass, fake, entry):
    fake.truncate = True
    job = await send(hass, entry, start=True, plate_clear=True)
    assert job.code == "incomplete"
    assert (fake.files, fake.commands) == ({}, [])


async def test_harmless_426_is_ignored(hass, fake, entry):
    fake.reply_426 = True
    assert (await send(hass, entry, start=False)).phase == "sent"


@pytest.mark.parametrize(
    ("reply", "code"),
    [("552 Disk full.", "card_full"), ("553 Could not create file.", "card_refused")],
)
async def test_card_problems(hass, fake, entry, reply, code):
    fake.stor_error = reply
    assert (await send(hass, entry, start=False)).code == code


async def test_files_on_the_card(hass, fake, entry):
    printer = entry.runtime_data
    fake.files = {
        "/my part.gcode.3mf": sliced(),
        "/cache/old.3mf": unsliced(),
        "/notes.txt": b"",
    }
    listed = await printer.async_list_files()
    assert [f["path"] for f in listed] == ["/my part.gcode.3mf", "/cache/old.3mf"]
    file = await printer.async_open_file("/my part.gcode.3mf")
    job = await printer.async_begin(file, start=True, plate_clear=True)
    assert job.phase == "printing"
    assert fake.commands[0]["print"]["url"] == "file:///sdcard/my part.gcode.3mf"
    with pytest.raises(PrintDropError, match="sliced"):
        await printer.async_open_file("/cache/old.3mf")
    await printer.async_delete_file("/cache/old.3mf")
    assert "/cache/old.3mf" not in fake.files
    for path in ("/notes.txt", "/../x.3mf", "x.3mf", "/a\r\nDELE b.3mf"):
        with pytest.raises(PrintDropError):
            await printer.async_delete_file(path)


async def test_status_is_forgotten_when_the_printer_disappears(hass, fake, entry):
    fake.close()
    await until(lambda: not entry.runtime_data.connected)
    assert entry.runtime_data.snapshot()["trays"] == []
    job = await send(hass, entry, start=False)
    assert job.code == "cannot_connect"


async def test_staged_files_are_cleaned_up(hass, entry, cache):
    staging = hass.data[DOMAIN]
    for data in (unsliced(), b"nope"):
        with pytest.raises(PrintDropError):
            await stage(hass, data)
    assert list(cache.iterdir()) == []
    file = await stage(hass)
    file.created = 0
    await staging.async_prune()
    assert list(cache.iterdir()) == []


async def test_upload_page_api(
    hass,
    fake,
    entry,
    hass_client,
    hass_client_no_auth,
    hass_ws_client,
    hass_read_only_access_token,
):
    url = "/api/print_drop/upload?name=part.gcode.3mf"
    assert (await (await hass_client_no_auth()).post(url, data=b"x")).status == 401
    assert (
        await (await hass_client(hass_read_only_access_token)).post(url, data=b"x")
    ).status == 401
    client = await hass_client()
    response = await client.post(url, data=unsliced())
    assert (response.status, (await response.json())["code"]) == (400, "not_sliced")
    # More than the 16 MB that Home Assistant normally accepts.
    data = sliced(padding=18_000_000)
    response = await client.post(url, data=data)
    assert response.status == 200
    file = await response.json()

    reader = await hass_ws_client(hass, hass_read_only_access_token)
    await reader.send_json_auto_id({"type": "print_drop/subscribe"})
    assert (await reader.receive_json())["error"]["code"] == "unauthorized"

    ws = await hass_ws_client(hass)
    base = {"printer": entry.entry_id, "file": file["id"]}
    await ws.send_json_auto_id({"type": "print_drop/plan", "plate": 1, **base})
    assert (await ws.receive_json())["result"]["mapping"] == {"1": 0}
    await ws.send_json_auto_id({"type": "print_drop/send", "start": True, **base})
    assert (await ws.receive_json())["error"]["code"] == "plate_not_clear"
    await ws.send_json_auto_id({"type": "print_drop/subscribe"})
    assert (await ws.receive_json())["success"]
    (shown,) = (await ws.receive_json())["event"]["printers"]
    assert shown["state"] == "IDLE"
    assert ACCESS_CODE not in json.dumps(shown)
    await ws.send_json_auto_id(
        {
            "type": "print_drop/send",
            "start": True,
            "plate_clear": True,
            "mapping": {"1": 2},
            "options": {"timelapse": True},
            **base,
        }
    )
    await until(lambda: fake.commands)
    command = fake.commands[0]["print"]
    assert (command["ams_mapping"], command["timelapse"]) == ([2], True)
    assert fake.files["/part.gcode.3mf"] == data


async def test_action(hass, fake, entry, tmp_path):
    path = tmp_path / "from automation.3mf"
    path.write_bytes(sliced())
    call = {"config_entry_id": entry.entry_id, "path": str(path)}

    async def run(**extra):
        return await hass.services.async_call(
            DOMAIN, "send_file", {**call, **extra}, blocking=True, return_response=True
        )

    with pytest.raises(ServiceValidationError, match="allowed"):
        await run()
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    with pytest.raises(HomeAssistantError, match="plate is empty"):
        await run(start=True)
    assert await run(start=True, plate_clear=True) == {
        "result": "printing",
        "file": "from automation.3mf",
    }
    assert hass.data[DOMAIN]._files == {}


async def test_access_code_stays_secret(hass, fake, entry, caplog):
    caplog.set_level(logging.DEBUG)
    await send(hass, entry, start=True, plate_clear=True)
    diagnostics = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    for secret in (ACCESS_CODE, SERIAL):
        assert secret not in diagnostics
    assert ACCESS_CODE not in caplog.text


async def test_code_never_goes_to_another_device(hass, fake, tmp_path, certificates):
    """Same CA or not: a device with another serial number learns nothing."""
    ca_file, chain = make_certificates(tmp_path, "01P00A999999999")
    other = FakePrinter(chain)
    try:
        for trusted in (ca_file, certificates[0]):
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(printer_module, "_CA_FILE", trusted)
                patch.setattr(printer_module, "MQTT_PORT", other.mqtt_port)
                patch.setattr(printer_module, "FTPS_PORT", other.ftps_port)
                context = printer_module.create_ssl_context(SERIAL, True)
                files = printer_module.PrinterFiles("127.0.0.1", ACCESS_CODE, context)
                with pytest.raises(PrintDropError) as err:
                    await hass.async_add_executor_job(files.test)
                assert err.value.code == "certificate"
                link = printer_module.PrinterLink(
                    "127.0.0.1",
                    SERIAL,
                    ACCESS_CODE,
                    context,
                    on_report=lambda r: None,
                    on_connection=lambda c, r: None,
                )
                link.start()
                await asyncio.sleep(0.5)
                await hass.async_add_executor_job(link.stop)
        assert other.logins == []
    finally:
        other.close()


@pytest.mark.parametrize(
    ("number", "code", "text"),
    [
        (0x03008005, "0300-8005", "Toolhead front cover fell off."),
        (0x0300FFFF, "0300-FFFF", None),
    ],
)
async def test_errors_are_explained(hass, fake, entry, number, code, text):
    printer = entry.runtime_data
    fake.report(print_error=number)
    await until(lambda: printer.snapshot()["problem"])
    problem = printer.snapshot()["problem"]
    assert problem["code"] == code
    assert (problem["text"] or "").startswith(text or "")
    assert bool(problem["text"]) == bool(text)
    fake.report(print_error=0)
    await until(lambda: printer.snapshot()["problem"] is None)
