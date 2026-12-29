"""Helderheid van een Samsung-tv via IP Remote."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SamsungTv, TvFout, TvSleutelFout
from .const import CONF_VINGERAFDRUK, DOMAIN

PLATFORMS = [Platform.BUTTON, Platform.NUMBER]

type HelderheidEntry = ConfigEntry[HelderheidCoordinator]


class HelderheidCoordinator(DataUpdateCoordinator[int]):
    """Leest elke 30 seconden de helderheid."""

    def __init__(
        self, hass: HomeAssistant, entry: HelderheidEntry, tv: SamsungTv
    ) -> None:
        super().__init__(
            hass,
            logging.getLogger(__name__),
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=30),
        )
        self.tv = tv

    async def _async_update_data(self) -> int:
        try:
            return await self.tv.lees_helderheid()
        except TvSleutelFout as fout:
            raise ConfigEntryAuthFailed(str(fout)) from fout
        except TvFout as fout:
            raise UpdateFailed(str(fout)) from fout


async def async_setup_entry(hass: HomeAssistant, entry: HelderheidEntry) -> bool:
    """Start de koppeling, ook als de tv nu uit staat."""
    tv = SamsungTv(
        async_get_clientsession(hass),
        entry.data[CONF_HOST],
        entry.data[CONF_VINGERAFDRUK],
        entry.data[CONF_TOKEN],
    )
    entry.runtime_data = HelderheidCoordinator(hass, entry, tv)
    await entry.runtime_data.async_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HelderheidEntry) -> bool:
    """Stop de koppeling."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
