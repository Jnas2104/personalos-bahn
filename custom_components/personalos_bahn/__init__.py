"""Aktion personalos_bahn.zuege: der passende Zug für Claude und den Echo."""

import voluptuous as vol

from homeassistant.core import SupportsResponse
from homeassistant.helpers import config_validation as cv

from .bahn import zuege

DOMAIN = "personalos_bahn"
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)
SCHEMA = vol.Schema({vol.Optional("tag"): cv.date})


async def async_setup(hass, config):
    async def frage(call):
        return await hass.async_add_executor_job(zuege, call.data.get("tag"))

    hass.services.async_register(DOMAIN, "zuege", frage, schema=SCHEMA, supports_response=SupportsResponse.ONLY)
    return True
