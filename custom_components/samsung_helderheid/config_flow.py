"""Koppelen vanuit Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_TOKEN
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SamsungTv, TvFout, TvOnbereikbaar, TvSleutelFout, haal_vingerafdruk
from .const import CONF_VINGERAFDRUK, DOMAIN, POORT

_LOGGER = logging.getLogger(__name__)


class HelderheidConfigFlow(ConfigFlow, domain=DOMAIN):
    """Vraag het IP-adres en laat de tv om toestemming vragen."""

    VERSION = 1

    async def _koppel(self, host: str) -> tuple[dict[str, Any], str | None]:
        try:
            afdruk = await self.hass.async_add_executor_job(
                haal_vingerafdruk, host, POORT
            )
            tv = SamsungTv(async_get_clientsession(self.hass), host, afdruk)
            sleutel = await tv.koppel()
        except TvOnbereikbaar as fout:
            _LOGGER.warning("Tv niet bereikbaar bij koppelen: %s", fout)
            return {}, "cannot_connect"
        except TvSleutelFout as fout:
            _LOGGER.warning("Tv weigert de koppeling: %s", fout)
            return {}, "geweigerd"
        except TvFout as fout:
            _LOGGER.warning("Koppelen mislukt: %s", fout)
            return {}, "unknown"
        return {
            CONF_HOST: host,
            CONF_VINGERAFDRUK: afdruk,
            CONF_TOKEN: sleutel,
        }, None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Eerste koppeling."""
        fouten: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            self._async_abort_entries_match({CONF_HOST: host})
            data, fout = await self._koppel(host)
            if fout is None:
                return self.async_create_entry(title="Samsung TV", data=data)
            fouten["base"] = fout
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_HOST): str}), user_input
            ),
            errors=fouten,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """De tv accepteert de sleutel niet meer."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Koppel opnieuw."""
        fouten: dict[str, str] = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            data, fout = await self._koppel(entry.data[CONF_HOST])
            if fout is None:
                return self.async_update_reload_and_abort(entry, data=data)
            fouten["base"] = fout
        return self.async_show_form(step_id="reauth_confirm", errors=fouten)
