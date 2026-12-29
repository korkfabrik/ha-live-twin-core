"""Einrichtung über die Oberfläche: ein Klick, keine Angaben."""

from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN, ORDNER
from .modelle import liste


class LiveTwinConfigFlow(ConfigFlow, domain=DOMAIN):
    """Zeigt den Ordner und wie viele Modelle schon darin liegen."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Einziger Schritt."""
        if user_input is not None:
            return self.async_create_entry(title="HA Live Twin", data={})
        ordner = Path(self.hass.config.path(ORDNER))
        modelle = await self.hass.async_add_executor_job(liste, ordner)
        return self.async_show_form(
            step_id="user",
            description_placeholders={"ordner": str(ordner), "anzahl": str(len(modelle))},
        )
