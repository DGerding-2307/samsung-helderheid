"""De knop om de tv aan te zetten."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HelderheidEntry
from .api import TvFout
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HelderheidEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Maak de knop."""
    async_add_entities([Aanzetten(entry)])


class Aanzetten(ButtonEntity):
    """Zet de tv aan; blijft beschikbaar als de tv niet antwoordt."""

    _attr_has_entity_name = True
    _attr_translation_key = "aanzetten"
    _attr_icon = "mdi:power"

    def __init__(self, entry: HelderheidEntry) -> None:
        self._tv = entry.runtime_data.tv
        self._attr_unique_id = f"{entry.entry_id}_aanzetten"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer="Samsung",
            name=entry.title,
        )

    async def async_press(self) -> None:
        """Zet de tv aan."""
        try:
            await self._tv.zet_aan()
        except TvFout as fout:
            raise HomeAssistantError(f"De tv ging niet aan: {fout}") from fout
