"""Adresse, unter der die Karte ihre Modelle abholt."""

from http import HTTPStatus

from aiohttp import hdrs, web

from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import HomeAssistantView

from .const import DOMAIN
from .koordinator import modellordner
from .modelle import oeffne


class ModellView(HomeAssistantView):
    """GET /api/live_twin/<datei>, nur mit Anmeldung."""

    url = "/api/live_twin/{name}"
    name = "api:live_twin:modell"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        """Ordner festlegen."""
        self._hass = hass
        self._ordner = modellordner(hass)

    async def get(self, request: web.Request, name: str) -> web.StreamResponse:
        """Modell senden, oder 304, wenn der Browser es schon hat."""
        if not self._hass.config_entries.async_loaded_entries(DOMAIN):
            raise web.HTTPNotFound
        fund = await self._hass.async_add_executor_job(oeffne, self._ordner, name)
        if fund is None:
            raise web.HTTPNotFound
        inhalt, kennung, gepackt = fund
        # Der Browser darf die Datei behalten, fragt aber jedes Mal nach, ob sie noch gilt
        kopf = {hdrs.CACHE_CONTROL: "private, no-cache", hdrs.ETAG: f'"{kennung}"'}
        if any(t.value in (kennung, "*") for t in request.if_none_match or ()):
            if not isinstance(inhalt, bytes):
                await self._hass.async_add_executor_job(inhalt.close)
            return web.Response(status=HTTPStatus.NOT_MODIFIED, headers=kopf)
        kopf["X-Content-Type-Options"] = "nosniff"
        return web.Response(body=inhalt, content_type="application/gzip" if gepackt else "model/gltf-binary", headers=kopf)
