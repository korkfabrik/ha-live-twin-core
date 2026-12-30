"""Schaut regelmäßig auf der Freigabe nach neuen Modellen."""

import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, FREIGABE, ORDNER, TAKT, YAML
from .karte import Kaputt
from .modelle import Stand, Unlesbar, Vergleich, uebernimm

_LOGGER = logging.getLogger(__name__)

type LiveTwinEntry = ConfigEntry[Koordinator | None]


def modellordner(hass: HomeAssistant) -> Path:
    """Eigener Ordner der Integration."""
    return Path(hass.config.path(ORDNER))


class Koordinator(DataUpdateCoordinator[Stand]):
    """Hält den letzten Vergleich. Ist die Freigabe weg, laufen die installierten Modelle weiter."""

    config_entry: LiveTwinEntry

    def __init__(self, hass: HomeAssistant, entry: LiveTwinEntry) -> None:
        """Freigabe aus den Einstellungen übernehmen."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=TAKT)
        self._freigabe = Path(entry.options[FREIGABE])
        self._ordner = modellordner(hass)
        self._vergleich = Vergleich()
        self._gemeldet: dict[str, str] = {}

    async def _async_update_data(self) -> Stand:
        try:
            stand = await self.hass.async_add_executor_job(self._vergleich.pruefe, self._freigabe, self._ordner)
        except OSError as e:
            raise UpdateFailed(f"Ordner {self._freigabe} nicht lesbar: {e.strerror}") from e
        # Eine kaputte YAML wird nicht angeboten. Damit das auffällt, steht der Grund einmal im Protokoll
        kaputt = {name: grund for name, grund in stand.unlesbar.items() if name.endswith(YAML)}
        for name, grund in kaputt.items():
            if self._gemeldet.get(name) != grund:
                _LOGGER.warning("%s auf der Freigabe wird nicht übernommen: %s", name, grund)
        self._gemeldet = kaputt
        return stand

    async def uebernimm(self) -> None:
        """Alles Neue in den eigenen Ordner holen."""
        await self.async_refresh()
        if not self.last_update_success:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="freigabe_weg")
        try:
            await self.hass.async_add_executor_job(uebernimm, self.data.neu, self._ordner)
        except (OSError, Unlesbar, Kaputt) as e:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="uebernehmen", translation_placeholders={"fehler": str(e)}) from e
        finally:
            await self.async_refresh()
