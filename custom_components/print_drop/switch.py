"""Turns the print watcher on and off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PrintDropConfigEntry, PrinterCoordinator
from .errors import PrintDropError


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrintDropConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switch."""
    async_add_entities(
        [WatcherSwitch(entry.runtime_data), CompareSwitch(entry.runtime_data)]
    )


class WatcherSwitch(SwitchEntity):
    """The print watcher."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "watcher"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: PrinterCoordinator) -> None:
        """Initialize the switch."""
        self._coordinator = coordinator
        self._shown = coordinator.watcher.enabled
        self._attr_unique_id = f"{coordinator.serial}_watcher"
        self._attr_device_info = coordinator.device_info

    async def async_added_to_hass(self) -> None:
        """Follow changes made on the page."""
        self.async_on_remove(self._coordinator.async_add_listener(self._changed))

    def _changed(self) -> None:
        if self._shown != self.is_on:
            self._shown = self.is_on
            self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        """Tell if the watcher is on."""
        return self._coordinator.watcher.enabled

    async def _async_set(self, enabled: bool) -> None:
        try:
            await self._coordinator.watcher.async_enable(enabled)
        except PrintDropError as err:
            raise HomeAssistantError(err.message) from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the watcher on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the watcher off."""
        await self._async_set(False)


class CompareSwitch(SwitchEntity):
    """Sends earlier photos along with the current one."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "compare"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: PrinterCoordinator) -> None:
        """Initialize the switch."""
        self._coordinator = coordinator
        self._shown = coordinator.watcher.compare
        self._attr_unique_id = f"{coordinator.serial}_compare"
        self._attr_device_info = coordinator.device_info

    async def async_added_to_hass(self) -> None:
        """Follow changes made on the page."""
        self.async_on_remove(self._coordinator.async_add_listener(self._changed))

    def _changed(self) -> None:
        if self._shown != self.is_on:
            self._shown = self.is_on
            self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        """Tell if earlier photos are sent along."""
        return self._coordinator.watcher.compare

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Send earlier photos along."""
        await self._coordinator.watcher.async_set_compare(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Send only the current photo."""
        await self._coordinator.watcher.async_set_compare(False)
