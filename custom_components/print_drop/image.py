"""The photo that the print watcher looked at last."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import PrintDropConfigEntry, PrinterCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PrintDropConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the photo."""
    async_add_entities([WatcherPhoto(hass, entry.runtime_data)])


class WatcherPhoto(ImageEntity):
    """What the AI saw. Notifications show it as well."""

    _attr_has_entity_name = True
    _attr_translation_key = "photo"

    def __init__(self, hass: HomeAssistant, coordinator: PrinterCoordinator) -> None:
        """Initialize the photo."""
        super().__init__(hass)
        self._coordinator = coordinator
        self._attr_unique_id = f"{coordinator.serial}_photo"
        self._attr_device_info = coordinator.device_info

    async def async_added_to_hass(self) -> None:
        """Tell the watcher where to find this entity."""
        self._coordinator.photo_entity = self.entity_id
        self._coordinator.async_photo_taken = self._taken

    def _taken(self) -> None:
        self._attr_content_type = self._coordinator.watcher.frame_type
        self._attr_image_last_updated = dt_util.utcnow()
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Return the photo."""
        return self._coordinator.watcher.frame
