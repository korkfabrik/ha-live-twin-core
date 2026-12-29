"""Liefert Hausmodelle aus /config/live_twin an angemeldete Nutzer aus."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .view import ModellView

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Adresse anmelden. Home Assistant kann sie nicht wieder entfernen, deshalb nur einmal."""
    hass.http.register_view(ModellView(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Ab hier antwortet die Adresse, siehe ModellView."""
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Ohne geladenen Eintrag antwortet die Adresse mit 404."""
    return True
