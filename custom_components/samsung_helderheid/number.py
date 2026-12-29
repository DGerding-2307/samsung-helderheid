"""De schuif voor de helderheid."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import HelderheidCoordinator, HelderheidEntry
from .api import TvFout
from .const import DOMAIN, MAX_HELDERHEID


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HelderheidEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Maak de schuif."""
    async_add_entities([Helderheid(entry)])


class Helderheid(CoordinatorEntity[HelderheidCoordinator], NumberEntity):
    """Achtergrondverlichting van de tv."""

    _attr_has_entity_name = True
    _attr_translation_key = "helderheid"
    _attr_icon = "mdi:brightness-6"
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = 0
    _attr_native_max_value = MAX_HELDERHEID
    _attr_native_step = 1

    def __init__(self, entry: HelderheidEntry) -> None:
        super().__init__(entry.runtime_data)
        self._attr_unique_id = f"{entry.entry_id}_helderheid"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer="Samsung",
            name=entry.title,
        )

    @property
    def native_value(self) -> int | None:
        """De laatst gelezen helderheid."""
        return self.coordinator.data

    async def async_set_native_value(self, value: float) -> None:
        """Stel de helderheid in."""
        try:
            await self.coordinator.tv.zet_helderheid(int(value))
        except TvFout as fout:
            raise HomeAssistantError(
                f"De tv nam de helderheid niet over: {fout}"
            ) from fout
        self.coordinator.async_set_updated_data(int(value))
        # Lees terug, zodat een waarde die de tv negeert niet blijft staan.
        await self.coordinator.async_request_refresh()
