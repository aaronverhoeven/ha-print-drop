"""Shows the current transfer, so automations can react to it."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PrintDropConfigEntry, PrinterCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrintDropConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensor."""
    async_add_entities(
        [TransferSensor(entry.runtime_data), WatcherSensor(entry.runtime_data)]
    )


class TransferSensor(SensorEntity):
    """What happened to the last file."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "transfer"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        "idle",
        "sending",
        "starting",
        "sent",
        "printing",
        "unconfirmed",
        "failed",
        "cancelled",
    ]

    def __init__(self, coordinator: PrinterCoordinator) -> None:
        """Initialize the sensor."""
        self._coordinator = coordinator
        self._attr_unique_id = f"{coordinator.serial}_transfer"
        self._attr_device_info = coordinator.device_info
        self._shown: tuple[Any, ...] | None = None

    async def async_added_to_hass(self) -> None:
        """Follow the printer."""
        self.async_on_remove(self._coordinator.async_add_listener(self._changed))

    def _changed(self) -> None:
        # Printer reports arrive every second. Only write what this sensor shows, and
        # leave the percentage to the page so it doesn't fill the history.
        job = self._coordinator.job
        shown = (job.phase, job.name, job.error) if job else None
        if shown != self._shown:
            self._shown = shown
            self.async_write_ha_state()

    @property
    def native_value(self) -> str:
        """Return the phase of the last transfer."""
        job = self._coordinator.job
        return job.phase if job else "idle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the file and what went wrong with it."""
        job = self._coordinator.job
        return {"file": job.name, "error": job.error} if job else {}


class WatcherSensor(SensorEntity):
    """What the print watcher thinks of the print."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "watcher"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["off", "waiting", "watching", "ok", "unsure", "failed", "error"]

    def __init__(self, coordinator: PrinterCoordinator) -> None:
        """Initialize the sensor."""
        self._coordinator = coordinator
        self._attr_unique_id = f"{coordinator.serial}_watcher_status"
        self._attr_device_info = coordinator.device_info
        self._shown: str | None = None

    async def async_added_to_hass(self) -> None:
        """Follow the watcher."""
        self.async_on_remove(self._coordinator.async_add_listener(self._changed))

    def _changed(self) -> None:
        if self._shown != self.native_value:
            self._shown = self.native_value
            self.async_write_ha_state()

    @property
    def native_value(self) -> str:
        """Return the watcher's state."""
        return self._coordinator.watcher.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what the AI saw when it gave this verdict."""
        last = self._coordinator.watcher.last
        return {"reason": last.reason} if last else {}
