"""Sagt offenen Karten Bescheid, wenn es neue Modelle oder eine neue YAML gibt."""

import hashlib
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send

from .const import DOMAIN, ENDUNGEN, YAML
from .koordinator import modellordner

SIGNAL = f"{DOMAIN}_stand"


def stand(ordner: Path) -> str:
    """Kennung für alles im Ordner. Verrät weder Namen noch Inhalt, ändert sich aber mit jeder Datei."""
    teile = []
    try:
        for pfad in ordner.iterdir():
            if pfad.name.startswith(".") or not pfad.name.endswith((*ENDUNGEN, YAML)):
                continue
            try:
                info = pfad.stat()
            except OSError:
                continue  # gerade ersetzt oder gelöscht
            teile.append(f"{pfad.name}|{info.st_mtime_ns}|{info.st_size}")
    except OSError:
        pass
    return hashlib.sha256("\n".join(sorted(teile)).encode()).hexdigest()[:16]


async def melde(hass: HomeAssistant) -> None:
    """Nach jeder Änderung im eigenen Ordner rufen."""
    async_dispatcher_send(hass, SIGNAL, await hass.async_add_executor_job(stand, modellordner(hass)))


@callback
def melde_wenn_bereit(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Nach einem Neustart sind Tablets oft schneller wieder da als wir. Sie warten dann auf diese Meldung."""

    @callback
    def geaendert() -> None:
        if entry.state is ConfigEntryState.LOADED:
            hass.async_create_task(melde(hass), "live_twin bereit")

    entry.async_on_unload(entry.async_on_state_change(geaendert))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/abonniere"})
@websocket_api.async_response
async def abonniere(hass: HomeAssistant, verbindung: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Schickt den Stand, sobald Dateien zu haben sind, und bei jeder Änderung. Für jeden angemeldeten Nutzer, Tablets sind selten Administratoren."""

    @callback
    def sende(kennung: str) -> None:
        verbindung.send_message(websocket_api.event_message(msg["id"], {"stand": kennung}))

    verbindung.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL, sende)
    verbindung.send_result(msg["id"])
    if hass.config_entries.async_loaded_entries(DOMAIN):  # sonst gäbe es noch keine Dateien, melde_wenn_bereit holt es nach
        sende(await hass.async_add_executor_job(stand, modellordner(hass)))
