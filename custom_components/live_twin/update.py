"""Neue Modelle auf der Freigabe erscheinen wie jedes andere Update."""

from typing import Any

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .koordinator import Koordinator, LiveTwinEntry


async def async_setup_entry(hass: HomeAssistant, entry: LiveTwinEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    """Eine Entität für alle Modelle zusammen."""
    if entry.runtime_data:
        async_add_entities([ModellUpdate(entry.runtime_data, entry.entry_id)])


def _text(stand: tuple[str, float] | None) -> str:
    if stand is None:
        return "-"
    kennung, zeit = stand
    return f"{dt_util.as_local(dt_util.utc_from_timestamp(zeit)):%Y-%m-%d %H:%M} ({kennung})"


class ModellUpdate(CoordinatorEntity[Koordinator], UpdateEntity):
    """Vergleicht die Freigabe mit dem eigenen Ordner."""

    _attr_has_entity_name = True
    _attr_name = None  # heißt wie das Gerät: Hausmodelle
    _attr_supported_features = UpdateEntityFeature.INSTALL

    def __init__(self, koordinator: Koordinator, entry_id: str) -> None:
        """Kennungen vergeben."""
        super().__init__(koordinator)
        self._attr_unique_id = f"{entry_id}-modelle"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry_id)}, translation_key="modelle", entry_type=DeviceEntryType.SERVICE)

    @property
    def available(self) -> bool:
        """Erst nach dem ersten Vergleich, und nur solange die Freigabe da ist."""
        return super().available and self.coordinator.data is not None

    @property
    def installed_version(self) -> str | None:
        """Stand der installierten Modelle."""
        return _text(self.coordinator.data.installiert) if self.coordinator.data else None

    @property
    def latest_version(self) -> str | None:
        """Stand nach dem Übernehmen. Ohne Neues derselbe Text, dann ist nichts zu tun."""
        d = self.coordinator.data
        return None if not d else _text(d.bereit) if d.neu else _text(d.installiert)

    @property
    def release_summary(self) -> str | None:
        """Was neu ist."""
        return ", ".join(self.coordinator.data.neu)[:255] or None if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Für Automationen und zur Fehlersuche."""
        d = self.coordinator.data
        return {"neu": list(d.neu), "unlesbar": list(d.unlesbar), "grund": d.unlesbar} if d else {}

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Jeder andere Stand gilt als neu, auch ein älteres Modell."""
        return latest_version != installed_version

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        """Übernehmen."""
        await self.coordinator.uebernimm()
