"""Liefert Hausmodelle und die YAML der Karte aus /config/live_twin an angemeldete Nutzer aus."""

from homeassistant.components import websocket_api
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, FREIGABE
from .koordinator import Koordinator, LiveTwinEntry
from .meldung import abonniere, melde_wenn_bereit
from .view import ModellView

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATTFORMEN = [Platform.UPDATE]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Adresse anmelden. Home Assistant kann sie nicht wieder entfernen, deshalb nur einmal."""
    hass.http.register_view(ModellView(hass))
    websocket_api.async_register_command(hass, abonniere)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LiveTwinEntry) -> bool:
    """Ab hier antwortet die Adresse, siehe ModellView. Mit Freigabe kommt die Update-Entität dazu."""
    entry.runtime_data = Koordinator(hass, entry) if entry.options.get(FREIGABE) else None
    if entry.runtime_data:
        # Im Hintergrund: Eine Freigabe, die nicht antwortet, darf weder den Start noch das Haus aufhalten
        entry.async_create_background_task(hass, entry.runtime_data.async_refresh(), "live_twin erster Vergleich")
    else:
        register = dr.async_get(hass)
        for geraet in dr.async_entries_for_config_entry(register, entry.entry_id):
            register.async_remove_device(geraet.id)
    melde_wenn_bereit(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATTFORMEN)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LiveTwinEntry) -> bool:
    """Ohne geladenen Eintrag antwortet die Adresse mit 404."""
    return await hass.config_entries.async_unload_platforms(entry, PLATTFORMEN)
