"""Einrichten und Konfigurieren über die Oberfläche."""

from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import FileSelector, FileSelectorConfig, SelectSelector, SelectSelectorConfig, SelectSelectorMode
from homeassistant.util import dt as dt_util

from .abgleich import kurz
from .const import DOMAIN, FREIGABE
from .karte import kartennamen
from .koordinator import modellordner
from .meldung import melde
from .modelle import Unlesbar, fehlt_nach, lege_ab, lies, modellname, ordner_vorschlaege, ordnerfehler, uebersicht, vorhandene

DATEI = "datei"
NAME = "name"


def _auswahl(werte: list[str]) -> SelectSelector:
    """Liste zum Auswählen, ein eigener Wert geht auch."""
    return SelectSelector(SelectSelectorConfig(options=werte, custom_value=True, mode=SelectSelectorMode.DROPDOWN))


async def _freigabe_schema(hass: HomeAssistant, bisher: str | None) -> vol.Schema:
    ordner = await hass.async_add_executor_job(ordner_vorschlaege, [Path("/share"), Path("/media")])
    return vol.Schema({vol.Optional(FREIGABE, description={"suggested_value": bisher}): _auswahl(ordner)})


async def _freigabe(hass: HomeAssistant, eingabe: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Geprüfte Einstellung und Fehler. Leer heißt: ohne Freigabe."""
    pfad = str(eingabe.get(FREIGABE) or "").strip()
    if not pfad:
        return {}, {}
    fehler = await hass.async_add_executor_job(ordnerfehler, pfad, Path(hass.config.config_dir), modellordner(hass))
    return {FREIGABE: pfad}, {FREIGABE: fehler} if fehler else {}


class LiveTwinConfigFlow(ConfigFlow, domain=DOMAIN):
    """Einrichten: zeigt den Ordner, fragt nach der Freigabe."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> LiveTwinOptionsFlow:
        """Knopf „Konfigurieren“."""
        return LiveTwinOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Einziger Schritt."""
        fehler: dict[str, str] = {}
        if user_input is not None:
            optionen, fehler = await _freigabe(self.hass, user_input)
            if not fehler:
                return self.async_create_entry(title="HA Live Twin", data={}, options=optionen)
        ordner = modellordner(self.hass)
        modelle = await self.hass.async_add_executor_job(vorhandene, ordner)
        return self.async_show_form(
            step_id="user",
            data_schema=await _freigabe_schema(self.hass, (user_input or {}).get(FREIGABE)),
            errors=fehler,
            description_placeholders={"ordner": str(ordner), "modelle": ", ".join(modelle) or "-"},
        )


class LiveTwinOptionsFlow(OptionsFlowWithReload):
    """Konfigurieren: Modell hochladen oder Freigabe ändern."""

    _name = ""  # zuletzt hochgeladenes Modell
    _wartet: bytes | None = None  # geprüft, aber es fehlen Namen: erst nach Rückfrage speichern
    _fehlt: list[str] = []

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Auswahl."""
        ordner = modellordner(self.hass)
        modelle = await self.hass.async_add_executor_job(uebersicht, ordner, dt_util.get_default_time_zone())
        karten = await self.hass.async_add_executor_job(kartennamen, ordner)
        platz = {"modelle": modelle, "karten": ", ".join(f"`/api/live_twin/{k}`" for k in karten) or "-"}
        return self.async_show_menu(step_id="init", menu_options=["hochladen", "freigabe"], description_placeholders=platz)

    async def async_step_freigabe(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ordner der Freigabe ändern oder leeren."""
        fehler: dict[str, str] = {}
        if user_input is not None:
            optionen, fehler = await _freigabe(self.hass, user_input)
            if not fehler:
                return self.async_create_entry(data=optionen)
        bisher = (user_input if user_input is not None else self.config_entry.options).get(FREIGABE)
        return self.async_show_form(step_id="freigabe", data_schema=await _freigabe_schema(self.hass, bisher), errors=fehler)

    async def async_step_hochladen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Eine Datei vom eigenen Gerät annehmen."""
        self._wartet = None
        fehler: dict[str, str] = {}
        ordner = modellordner(self.hass)
        if user_input is not None:
            name, art = await self.hass.async_add_executor_job(self._nimm_an, user_input[DATEI], user_input.get(NAME), ordner)
            if not art:
                self._name = name
                return await (self.async_step_namen() if self._wartet else self._gespeichert())
            fehler["base"] = art
        modelle = await self.hass.async_add_executor_job(vorhandene, ordner)
        schema = vol.Schema({
            vol.Required(DATEI): FileSelector(FileSelectorConfig(accept=".glb,.gz")),
            vol.Optional(NAME, description={"suggested_value": (user_input or {}).get(NAME)}): _auswahl(list(modelle)),
        })
        return self.async_show_form(step_id="hochladen", data_schema=schema, errors=fehler)

    async def async_step_namen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Die YAML nennt Objekte, die im neuen Modell fehlen: nachfragen, noch ist nichts ersetzt."""
        return self.async_show_menu(step_id="namen", menu_options=["trotzdem", "hochladen"], description_placeholders={"name": self._name, "namen": kurz([f"`{n}`" for n in self._fehlt], 20)})

    async def async_step_trotzdem(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Nach der Rückfrage doch speichern."""
        daten, self._wartet = self._wartet, None
        try:
            if daten:
                await self.hass.async_add_executor_job(lege_ab, modellordner(self.hass), self._name, daten)
        except (OSError, ValueError):
            return self.async_abort(reason="nicht_gespeichert")
        return await self._gespeichert()

    async def _gespeichert(self) -> ConfigFlowResult:
        await melde(self.hass)
        if koordinator := getattr(self.config_entry, "runtime_data", None):
            await koordinator.async_request_refresh()
        return await self.async_step_hochgeladen()

    async def async_step_hochgeladen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Bestätigen und die Adresse für die Karte zeigen."""
        return self.async_show_menu(
            step_id="hochgeladen",
            menu_options=["hochladen", "fertig"],
            description_placeholders={"name": self._name, "adresse": f"/api/live_twin/{self._name}.glb.gz"},
        )

    def _nimm_an(self, kennung: str, wunsch: str | None, ordner: Path) -> tuple[str, str | None]:
        """Prüfen und ablegen. Läuft im Hintergrund, Name und Fehler zurück."""
        try:
            with process_uploaded_file(self.hass, kennung) as datei:
                wunsch = (wunsch or "").strip()
                name = (modellname(wunsch) or modellname(f"{wunsch}.glb")) if wunsch else modellname(datei.name)
                if not name:
                    return "", "name_ungueltig" if wunsch else "keine_glb"
                daten = lies(datei)
                self._fehlt = fehlt_nach(ordner, name, daten)
                if self._fehlt:
                    self._wartet = daten
                else:
                    lege_ab(ordner, name, daten)
        except Unlesbar:
            return "", "keine_glb"
        except (OSError, ValueError):
            return "", "nicht_gespeichert"
        return name, None

    async def async_step_fertig(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Schließen, Einstellungen bleiben."""
        return self.async_create_entry(data=dict(self.config_entry.options))
