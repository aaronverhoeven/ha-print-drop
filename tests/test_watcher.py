"""Tests for the controls and the print watcher, with a pretend AI and camera."""

import asyncio
from types import SimpleNamespace

from conftest import until
import pytest

from custom_components.print_drop import watcher as watcher_module
from custom_components.print_drop.errors import PrintDropError
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError

PRINTING = {
    "gcode_state": "RUNNING",
    "subtask_name": "cube",
    "layer_num": 5,
    "total_layer_num": 50,
    "mc_percent": 10,
}


def names(fake):
    """List the commands that reached the printer."""
    return [next(iter(m.values()))["command"] for m in fake.commands]


@pytest.fixture
async def world(hass, entry, monkeypatch):
    """Set up a pretend AI, camera and phone, and turn the watcher on."""
    seen = SimpleNamespace(
        verdicts=[], default="ok", asked=[], alerts=[], photos=0, broken=False
    )

    async def ask(call):
        seen.asked.append(call.data)
        if seen.broken:
            raise HomeAssistantError("quota used up")
        verdict = seen.verdicts.pop(0) if seen.verdicts else seen.default
        return {"data": {"verdict": verdict, "reason": "Strands everywhere."}}

    async def photo(_hass, _entity_id, **_kwargs):
        seen.photos += 1
        return SimpleNamespace(
            content=b"photo %d" % seen.photos, content_type="image/jpeg"
        )

    async def alert(call):
        seen.alerts.append(call.data)

    hass.services.async_register(
        "ai_task", "generate_data", ask, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register("notify", "mobile_app_phone", alert)
    hass.states.async_set("camera.printer", "idle")
    monkeypatch.setattr("homeassistant.components.camera.async_get_image", photo)
    monkeypatch.setattr(watcher_module, "_SECOND_LOOK", 0.05)
    monkeypatch.setattr(watcher_module, "_POLL", 0.02)
    monkeypatch.setattr(watcher_module, "_AFTER_ALERT", 0.1)
    hass.config_entries.async_update_entry(
        entry,
        options={
            "ai_entity": "ai_task.test",
            "camera": "camera.printer",
            "interval": 0.1,
            "reaction": "pause",
            "notify": ["mobile_app_phone"],
            "light": False,
            "watch": True,
        },
    )
    return seen


def change(hass, entry, **options):
    """Change watcher settings."""
    hass.config_entries.async_update_entry(entry, options=entry.options | options)


def tap(hass, alert, title):
    """Press a button on a notification."""
    action = next(a for a in alert["data"]["actions"] if a["title"] == title)
    hass.bus.async_fire("mobile_app_notification_action", {"action": action["action"]})


async def test_controls(hass, fake, entry):
    printer = entry.runtime_data
    with pytest.raises(PrintDropError, match="can't pause"):
        await printer.async_control("pause")
    await printer.async_control("light", True)
    await until(lambda: printer.light)
    fake.report(**PRINTING)
    await until(lambda: printer.print_state == "RUNNING")
    with pytest.raises(PrintDropError, match="can't resume"):
        await printer.async_control("resume")
    await printer.async_control("speed", 3)
    await until(lambda: printer.snapshot()["speed"] == 3)
    assert await printer.async_control_and_wait("pause", 5)
    await printer.async_control("resume")
    await until(lambda: printer.print_state == "RUNNING")
    assert await printer.async_control_and_wait("stop", 5)
    assert names(fake) == ["ledctrl", "print_speed", "pause", "resume", "stop"]


async def test_controls_need_developer_mode(hass, fake, entry):
    printer = entry.runtime_data
    fake.report(fun="3EC1AFFF9CFF", **PRINTING)
    await until(lambda: printer.print_state == "RUNNING")
    with pytest.raises(PrintDropError, match="Developer Mode"):
        await printer.async_control("stop")
    assert fake.commands == []


async def test_good_print_is_left_alone(hass, fake, entry, world):
    fake.report(**PRINTING)
    await until(lambda: len(world.asked) >= 3)
    assert fake.commands == []
    assert world.alerts == []
    asked = world.asked[0]
    assert "layer 5 of 50" in asked["instructions"]
    assert asked["attachments"][0]["media_content_id"] == (
        f"media-source://image/{entry.runtime_data.photo_entity}"
    )
    assert entry.runtime_data.watcher.status == "ok"


async def test_only_looks_while_printing(hass, fake, entry, world):
    fake.report(**PRINTING | {"layer_num": 0, "stg_cur": 1})
    await asyncio.sleep(0.3)
    assert world.asked == []
    fake.report(layer_num=1, stg_cur=0)
    await until(lambda: world.asked)
    fake.report(gcode_state="FINISH")
    await until(lambda: entry.runtime_data.print_state == "FINISH")
    count = len(world.asked)
    await asyncio.sleep(0.3)
    assert len(world.asked) == count


@pytest.mark.parametrize("verdicts", [["failed", "failed", "ok"], ["unsure"] * 4])
async def test_doubt_does_not_stop_a_print(hass, fake, entry, world, verdicts):
    world.verdicts = verdicts
    fake.report(**PRINTING)
    await until(lambda: len(world.asked) >= 5)
    assert fake.commands == []
    assert world.alerts == []


async def test_failed_print_is_paused_then_resumed(hass, fake, entry, world):
    world.default = "failed"
    fake.report(**PRINTING)
    await until(lambda: world.alerts)
    assert names(fake) == ["pause"]
    alert = world.alerts[0]
    assert alert["title"] == "Print paused"
    assert "Strands everywhere." in alert["message"]
    assert alert["data"]["image"].startswith("/api/image_proxy/image.")
    # Someone who resumes has looked at it, so it isn't paused again.
    tap(hass, alert, "Resume")
    await until(lambda: len(world.alerts) >= 2)
    assert names(fake) == ["pause", "resume"]
    assert world.alerts[1]["title"] == "Check your print"


async def test_stop_and_notify_reactions(hass, fake, entry, world):
    change(hass, entry, reaction="notify")
    world.default = "failed"
    fake.report(**PRINTING)
    await until(lambda: world.alerts)
    assert fake.commands == []
    # A new print gets the full reaction again.
    fake.report(gcode_state="FINISH")
    await until(lambda: entry.runtime_data.print_state == "FINISH")
    change(hass, entry, reaction="stop")
    count = len(world.alerts)
    fake.report(**PRINTING)
    await until(lambda: len(world.alerts) > count)
    assert names(fake) == ["stop"]
    assert world.alerts[-1]["title"] == "Print stopped"


async def test_old_or_forged_buttons_do_nothing(hass, fake, entry, world):
    world.default = "failed"
    fake.report(**PRINTING)
    await until(lambda: world.alerts)
    world.default = "ok"
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": "PRINT_DROP_STOP_0123456789abcdef"}
    )
    fake.report(gcode_state="FAILED")
    await until(lambda: entry.runtime_data.print_state == "FAILED")
    fake.report(**PRINTING)
    await until(lambda: entry.runtime_data.print_state == "RUNNING")
    tap(hass, world.alerts[0], "Stop")
    await asyncio.sleep(0.2)
    assert names(fake) == ["pause"]


async def test_unconfirmed_pause_is_reported(hass, fake, entry, world, monkeypatch):
    monkeypatch.setattr(watcher_module, "_CONFIRM_TIMEOUT", 0.2)
    world.default = "failed"
    fake.replies = False
    fake.report(**PRINTING)
    await until(lambda: world.alerts)
    assert world.alerts[0]["title"] == "Check your print now"


async def test_blind_watcher_says_so_once(hass, fake, entry, world):
    world.broken = True
    fake.report(**PRINTING)
    await until(lambda: len(world.asked) >= 8)
    assert [a["title"] for a in world.alerts] == ["Print watcher can't see the print"]
    assert "quota used up" in world.alerts[0]["message"]
    assert fake.commands == []
    world.broken = False
    await until(lambda: entry.runtime_data.watcher.status == "ok")


async def test_light_is_on_only_while_watching(hass, fake, entry, world, monkeypatch):
    change(hass, entry, light=True)
    monkeypatch.setattr(watcher_module, "_LIGHT_DELAY", 0)
    fake.report(**PRINTING)
    await until(lambda: world.asked)
    assert entry.runtime_data.light
    # It stays on while paused, for a look at what went wrong.
    fake.report(gcode_state="PAUSE")
    await until(lambda: entry.runtime_data.print_state == "PAUSE")
    await asyncio.sleep(0.2)
    assert entry.runtime_data.light
    fake.report(gcode_state="FINISH")
    await until(lambda: entry.runtime_data.light is False)


async def test_switch_and_settings(hass, fake, entry, world):
    switch = next(
        e for e in hass.states.async_entity_ids("switch") if e.endswith("watcher")
    )
    assert hass.states.get(switch).state == "on"
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": switch}, blocking=True
    )
    assert hass.states.get(switch).state == "off"
    fake.report(**PRINTING)
    await until(lambda: entry.runtime_data.print_state == "RUNNING")
    await asyncio.sleep(0.2)
    assert world.asked == []

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {"interval": 30, "reaction": "stop", "notify": [], "light": True},
    )
    assert result["type"] == "create_entry"
    assert entry.options["interval"] == 30
    with pytest.raises(HomeAssistantError, match="Choose an AI"):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": switch}, blocking=True
        )


def attached(asked):
    """List the pictures that went with one question."""
    return [a["media_content_id"] for a in asked["attachments"]]


async def test_compare_sends_earlier_layers(hass, fake, entry, world):
    change(hass, entry, compare=True)
    printer = entry.runtime_data
    for layer in (1, 5, 10, 15):
        fake.report(**PRINTING | {"layer_num": layer})
        await until(lambda layer=layer: printer.snapshot()["layer"] == layer)
        count = len(world.asked)
        await until(lambda count=count: len(world.asked) >= count + 2)
    asked = world.asked[-1]
    assert attached(asked) == [
        f"media-source://image/{entity}"
        for entity in (*printer.earlier_entities, printer.photo_entity)
    ]
    assert (
        "photo 1 at layer 5, photo 2 at layer 10, photo 3 at layer 15"
        in (asked["instructions"])
    )


async def test_compare_is_off_until_chosen(hass, fake, entry, world):
    printer = entry.runtime_data
    for layer in (1, 10):
        fake.report(**PRINTING | {"layer_num": layer})
        await until(lambda layer=layer: printer.snapshot()["layer"] == layer)
        count = len(world.asked)
        await until(lambda count=count: len(world.asked) >= count + 2)
    assert len(world.asked[-1]["attachments"]) == 1


async def test_saving_settings_keeps_compare(hass, fake, entry, world):
    change(hass, entry, compare=True)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "ai_entity": "ai_task.test",
            "interval": 30,
            "reaction": "pause",
            "notify": [],
            "light": False,
        },
    )
    assert entry.options["compare"] is True


async def to_layer(fake, printer, layer):
    """Let the print reach a layer."""
    fake.report(**PRINTING | {"layer_num": layer})
    await until(lambda: printer.snapshot()["layer"] == layer)


async def test_check_at_every_layer(hass, fake, entry, world):
    change(hass, entry, by_layer=True)
    printer = entry.runtime_data
    await to_layer(fake, printer, 1)
    await until(lambda: len(world.asked) == 1)
    await asyncio.sleep(0.3)
    assert len(world.asked) == 1
    await to_layer(fake, printer, 2)
    await until(lambda: len(world.asked) == 2)


async def test_a_long_layer_is_still_checked(hass, fake, entry, world, monkeypatch):
    monkeypatch.setattr(watcher_module, "_LONGEST_WAIT", 0.1)
    change(hass, entry, by_layer=True)
    fake.report(**PRINTING)
    await until(lambda: len(world.asked) >= 3)


async def test_reference_spacing_can_be_chosen(hass, fake, entry, world):
    change(hass, entry, by_layer=True, compare=True, reference_every=2)
    printer = entry.runtime_data
    for count, layer in enumerate(range(1, 7), 1):
        await to_layer(fake, printer, layer)
        await until(lambda count=count: len(world.asked) == count)
    assert (
        "photo 1 at layer 2, photo 2 at layer 4, photo 3 at layer 6"
        in (world.asked[-1]["instructions"])
    )
