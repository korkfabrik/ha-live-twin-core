"""Gegen ein echtes, frisch gestartetes Home Assistant. Das Modell ist erfunden."""

import asyncio
import gzip
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

import aiohttp
import pytest
from yarl import URL

from hilfe import KARTE, glb

WURZEL = Path(__file__).parents[1]
MODELL = glb("eins", 1_000_000)
P = "/api/live_twin/"


@pytest.fixture(scope="module")
def ha(tmp_path_factory):
    cfg = tmp_path_factory.mktemp("cfg")
    shutil.copytree(WURZEL / "custom_components", cfg / "custom_components")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    (cfg / "configuration.yaml").write_text(f"homeassistant:\n  language: de\nhttp:\n  server_port: {port}\n  server_host: 127.0.0.1\nauth:\nconfig:\n")
    (cfg / "secrets.yaml").write_text("geheim: ja\n")
    (cfg / "live_twin").mkdir()
    (cfg / "live_twin" / "eg.glb").write_bytes(MODELL)
    hass = [sys.executable, "-m", "homeassistant"]
    r = subprocess.run([*hass, "--script", "auth", "-c", str(cfg), "add", "test", "nur-hier"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    with (cfg / "log.txt").open("w") as log:
        p = subprocess.Popen([*hass, "-c", str(cfg)], stdout=log, stderr=log)
        try:
            for _ in range(120):
                with socket.socket() as s:
                    if s.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.5)
            yield f"http://127.0.0.1:{port}", cfg
        finally:
            p.terminate()
            p.wait(30)


async def anmelden(s, u):
    c = u + "/"
    for _ in range(40):  # der Port ist kurz vor der Anmeldung offen
        async with s.post(u + "/auth/login_flow", json={"client_id": c, "handler": ["homeassistant", None], "redirect_uri": c}) as r:
            if r.status == 200:
                fluss = (await r.json())["flow_id"]
                break
        await asyncio.sleep(0.5)
    async with s.post(f"{u}/auth/login_flow/{fluss}", json={"client_id": c, "username": "test", "password": "nur-hier"}) as r:
        code = (await r.json())["result"]
    async with s.post(u + "/auth/token", data={"grant_type": "authorization_code", "code": code, "client_id": c}) as r:
        return {"Authorization": "Bearer " + (await r.json())["access_token"]}


def test_ablauf(ha):
    asyncio.run(ablauf(*ha))


async def ablauf(u, cfg):
    eigen, frei = cfg / "live_twin", cfg / "frei"
    async with aiohttp.ClientSession() as s:
        h = await anmelden(s, u)

        async def hole(pfad, **kopf):
            async with s.get(u + pfad, headers={**h, **kopf}) as r:
                return r.status, await r.read(), r.headers

        async def sende(pfad, daten=None, status=200):
            async with s.post(u + pfad, json=daten or {}, headers=h) as r:
                assert r.status == status, await r.text()
                return await r.json()

        async def entitaet(bis=lambda z: True):
            for _ in range(60):
                async with s.get(u + "/api/states/update.hausmodelle", headers=h) as r:
                    z = await r.json() if r.status == 200 else None
                if z and bis(z):
                    return z
                await asyncio.sleep(0.25)
            raise AssertionError(z)

        async def lade_hoch(dateiname, inhalt, **mehr):
            form = aiohttp.FormData()
            form.add_field("file", inhalt, filename=dateiname)
            async with s.post(u + "/api/file_upload", data=form, headers=h) as r:
                return {"datei": (await r.json())["file_id"], **mehr}

        # --- Einrichten, ohne Freigabe, genau einmal
        assert (await hole(P + "eg.glb"))[0] == 404, "vor dem Einrichten"
        fluss, optionen = "/api/config/config_entries/flow", "/api/config/config_entries/options/flow"
        form = await sende(fluss, {"handler": "live_twin"})
        assert form["step_id"] == "user" and form["description_placeholders"] == {"ordner": str(eigen), "modelle": "eg"}
        assert (await sende(f"{fluss}/{form['flow_id']}", {"freigabe": str(cfg / "gibtsnicht")}))["errors"] == {"freigabe": "nicht_da"}
        fertig = await sende(f"{fluss}/{form['flow_id']}")
        assert fertig["type"] == "create_entry"
        eintrag = fertig["result"]["entry_id"]
        assert (await sende(fluss, {"handler": "live_twin"}))["reason"] == "single_instance_allowed"

        # --- Mit Anmeldung kommt die Datei, ohne nicht
        status, inhalt, kopf = await hole(P + "eg.glb")
        assert (status, inhalt) == (200, MODELL)
        assert kopf["Content-Length"] == str(len(MODELL)) and kopf["Cache-Control"] == "private, no-cache"
        for falsch in ({}, {"Authorization": "Bearer falsch"}):
            async with s.get(u + P + "eg.glb", headers=falsch) as r:
                assert r.status == 401 and b"glTF" not in await r.read()
        for methode in ("post", "put", "delete"):
            async with s.request(methode, u + P + "eg.glb", headers=h) as r:
                assert r.status == 405

        # --- Nichts außerhalb des Ordners
        for n in ("secrets.yaml", "..%2Fsecrets.yaml", "%2e%2e%2fsecrets.yaml", "..%5Csecrets.yaml", "fehlt.glb", "eg.glb%00", "%2Fetc%2Fpasswd"):
            async with s.get(URL(u + P + n, encoded=True), headers=h) as r:
                assert r.status in (400, 404) and b"geheim" not in await r.read(), n

        # --- Selbst gepflegt: unverändert nur 304, neue Datei sofort, auch gleich groß
        etag = kopf["ETag"]
        assert (await hole(P + "eg.glb?v=2", **{"If-None-Match": etag}))[:2] == (304, b"")
        neu = cfg / "neu"
        neu.write_bytes(MODELL[::-1])
        os.replace(neu, eigen / "eg.glb")
        assert (await hole(P + "eg.glb", **{"If-None-Match": etag}))[:2] == (200, MODELL[::-1])

        # --- Hochladen über „Konfigurieren“
        async def menue(wahl):
            f = await sende(optionen, {"handler": eintrag})
            assert f["type"] == "menu" and f["menu_options"] == ["hochladen", "freigabe"]
            return (await sende(f"{optionen}/{f['flow_id']}", {"next_step_id": wahl}))["flow_id"]

        f = await menue("hochladen")
        for datei, fehler in (({"name": "eg_v2.glb", "inhalt": b"nein"}, "keine_glb"), ({"name": "eg.glb", "inhalt": glb()[:-2]}, "keine_glb"), ({"name": "bild.png", "inhalt": glb()}, "keine_glb"), ({"name": "eg.glb", "inhalt": glb(), "als": "../raus"}, "name_ungueltig")):
            eingabe = await lade_hoch(datei["name"], datei["inhalt"], **({"name": datei["als"]} if "als" in datei else {}))
            assert (await sende(f"{optionen}/{f}", eingabe))["errors"] == {"base": fehler}
        r = await sende(f"{optionen}/{f}", await lade_hoch("eg_v2.glb", glb("hoch"), name="eg"))
        assert r["step_id"] == "hochgeladen" and r["description_placeholders"] == {"name": "eg", "adresse": "/api/live_twin/eg.glb.gz"}
        await sende(f"{optionen}/{f}", {"next_step_id": "hochladen"})
        await sende(f"{optionen}/{f}", await lade_hoch("og.glb.gz", gzip.compress(glb("og"))))
        assert (await sende(f"{optionen}/{f}", {"next_step_id": "fertig"}))["type"] == "create_entry"
        assert gzip.decompress((await hole(P + "eg.glb.gz"))[1]) == (await hole(P + "eg.glb"))[1] == glb("hoch")
        assert (await hole(P + "og.glb"))[1] == glb("og")
        assert sorted(p.name for p in eigen.iterdir()) == ["eg.glb", "eg.glb.gz", "og.glb.gz"], "keine Reste"

        # --- Netzwerkfreigabe: neues Modell erscheint als Update
        frei.mkdir()
        (frei / "eg.glb").write_bytes(glb("frei"))
        (frei / "og.glb").write_bytes(glb("og"))
        (frei / "ug.glb").write_bytes(glb()[:-2])
        f = await menue("freigabe")
        assert (await sende(f"{optionen}/{f}", {"freigabe": str(eigen)}))["errors"] == {"freigabe": "eigener"}
        assert (await sende(f"{optionen}/{f}", {"freigabe": str(frei)}))["type"] == "create_entry"
        z = await entitaet(lambda z: z["state"] == "on")
        a = z["attributes"]
        assert (a["neu"], a["unlesbar"], a["release_summary"]) == (["eg"], ["ug"], "eg") and a["installed_version"] != a["latest_version"]
        assert (await hole(P + "eg.glb"))[1] == glb("hoch"), "vor dem Installieren bleibt das alte"
        wer = {"entity_id": "update.hausmodelle"}
        await sende("/api/services/update/install", wer)
        z = await entitaet(lambda z: z["state"] == "off")
        assert z["attributes"]["installed_version"] == z["attributes"]["latest_version"]
        assert (await hole(P + "eg.glb"))[1] == glb("frei")

        # --- YAML der Karte: kaputt wird nicht angeboten, richtig kommt sie als Update und nur mit Anmeldung heraus
        async def vergleiche():
            await sende(f"/api/config/config_entries/entry/{eintrag}/reload")

        assert (await hole(P + "haus_v49.yaml"))[0] == 404
        (frei / "haus_v49.yaml").write_bytes(b"etagen: [1]\nx: !include ../secrets.yaml\n")
        await vergleiche()
        z = await entitaet(lambda z: "haus_v49.yaml" in z["attributes"].get("unlesbar", []))
        assert z["state"] == "off" and "Zeile 2" in z["attributes"]["grund"]["haus_v49.yaml"]
        (frei / "haus_v49.yaml").write_bytes(KARTE)
        await vergleiche()
        assert (await entitaet(lambda z: z["state"] == "on"))["attributes"]["neu"] == ["haus_v49.yaml"]
        await sende("/api/services/update/install", wer)
        await entitaet(lambda z: z["state"] == "off")
        status, inhalt, kopf = await hole(P + "haus_v49.yaml")
        assert status == 200 and kopf["Content-Type"].startswith("application/json") and json.loads(inhalt)["etagen"][0]["id"] == "eg"
        assert (await hole(P + "haus_v49.yaml", **{"If-None-Match": kopf["ETag"]}))[:2] == (304, b"")
        async with s.get(u + P + "haus_v49.yaml") as r:
            assert r.status == 401
        (eigen / "haus_v49.yaml").write_bytes(b"etagen: [1]\nx: !secret geheim\n")
        status, inhalt, _ = await hole(P + "haus_v49.yaml")
        assert status == 422 and "Zeile 2" in json.loads(inhalt)["message"]
        (frei / "haus_v49.yaml").unlink()
        (eigen / "haus_v49.yaml").write_bytes(KARTE)
        f = await sende(optionen, {"handler": eintrag})
        platz = f["description_placeholders"]
        assert platz["karten"] == "`/api/live_twin/haus_v49.yaml`" and "- **eg**: eg.glb.gz, " in platz["modelle"] and "~~eg.glb, " in platz["modelle"]

        # --- Offene Karten erfahren sofort davon
        async with s.ws_connect(u + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": h["Authorization"].split()[1]})
            await ws.receive_json()
            await ws.send_json({"id": 1, "type": "live_twin/abonniere"})
            assert (await ws.receive_json())["success"]
            stand = (await ws.receive_json())["event"]
            assert list(stand) == ["stand"] and len(stand["stand"]) == 16
            f = await menue("hochladen")
            await sende(f"{optionen}/{f}", await lade_hoch("neu.glb", glb("meldung")))
            zweiter = (await ws.receive_json(timeout=5))["event"]
            assert zweiter != stand
            (frei / "og.glb").write_bytes(glb("meldung"))
            await vergleiche()
            await entitaet(lambda z: z["state"] == "on")
            await sende("/api/services/update/install", wer)
            # Lädt die Integration neu, kommt derselbe Stand noch einmal. Die Karte übergeht ihn
            while (dritter := (await ws.receive_json(timeout=5))["event"]) == zweiter:
                pass
            assert dritter != stand
            await entitaet(lambda z: z["state"] == "off")
        (eigen / "neu.glb.gz").unlink()
        # Noch nicht bereit, wie kurz nach einem Neustart: erst keine Meldung, dann von selbst
        async with s.ws_connect(u + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": h["Authorization"].split()[1]})
            await ws.receive_json()
            await ws.send_json({"id": 1, "type": "config_entries/disable", "entry_id": eintrag, "disabled_by": "user"})
            assert (await ws.receive_json())["success"]
            await ws.send_json({"id": 2, "type": "live_twin/abonniere"})
            assert (await ws.receive_json())["success"]
            await ws.send_json({"id": 3, "type": "config_entries/disable", "entry_id": eintrag, "disabled_by": None})
            antworten = [await ws.receive_json(timeout=5) for _ in range(2)]
            assert sorted((a["id"], a["type"]) for a in antworten) == [(2, "event"), (3, "result")]
            assert (await hole(P + "eg.glb"))[0] == 200

        # --- Namensabgleich: das neue Modell kennt ein Objekt aus der YAML nicht mehr
        (eigen / "haus_v49.yaml").write_bytes(KARTE + b"rolllaeden: [{ objekt: eg_rollo, entity: cover.beispiel_a }]\n")
        f = await menue("hochladen")
        assert (await sende(f"{optionen}/{f}", await lade_hoch("eg.glb", glb("mit", namen=["eg_rollo"]))))["step_id"] == "hochgeladen"
        await sende(f"{optionen}/{f}", {"next_step_id": "hochladen"})
        r = await sende(f"{optionen}/{f}", await lade_hoch("eg.glb", glb("ohne")))
        assert (r["step_id"], r["menu_options"], r["description_placeholders"]) == ("namen", ["trotzdem", "hochladen"], {"name": "eg", "namen": "`eg_rollo`"})
        assert (await hole(P + "eg.glb"))[1] == glb("mit", namen=["eg_rollo"]), "vor der Antwort bleibt das alte"
        await vergleiche()
        z = await entitaet(lambda z: z["state"] == "on")
        assert z["attributes"]["fehlende_namen"] == {"eg": ["eg_rollo"]} and "eg (1)" in z["attributes"]["release_summary"]
        async with s.ws_connect(u + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": h["Authorization"].split()[1]})
            await ws.receive_json()
            await ws.send_json({"id": 1, "type": "update/release_notes", "entity_id": "update.hausmodelle"})
            assert "- eg: `eg_rollo`" in (await ws.receive_json())["result"]["release_notes"]
        assert (await sende(f"{optionen}/{f}", {"next_step_id": "trotzdem"}))["step_id"] == "hochgeladen"
        assert (await hole(P + "eg.glb"))[1] == glb("ohne")
        await sende("/api/services/update/install", wer)
        await entitaet(lambda z: z["state"] == "off")

        # --- Freigabe fällt aus: Haus bleibt da, auch nach dem Neuladen. Danach geht es weiter
        frei.rename(cfg / "weg")
        await sende(f"/api/config/config_entries/entry/{eintrag}/reload")
        assert (await hole(P + "eg.glb"))[1] == glb("frei")
        await entitaet(lambda z: z["state"] == "unavailable")
        (cfg / "weg").rename(frei)
        (frei / "ug.glb").write_bytes(glb("ug"))
        await sende(f"/api/config/config_entries/entry/{eintrag}/reload")
        assert (await entitaet(lambda z: z["state"] == "on"))["attributes"]["neu"] == ["ug"]

        # --- Freigabe wieder abschalten: Entität verschwindet, Modelle bleiben
        f = await menue("freigabe")
        assert (await sende(f"{optionen}/{f}", {}))["type"] == "create_entry"
        async with s.get(u + "/api/states/update.hausmodelle", headers=h) as r:
            assert r.status == 404
        assert (await hole(P + "og.glb"))[0] == 200

        # --- Gelöscht heißt: antwortet nicht mehr, Modelle bleiben liegen
        async with s.delete(f"{u}/api/config/config_entries/entry/{eintrag}", headers=h) as r:
            assert r.status == 200
        assert (await hole(P + "eg.glb"))[0] == 404 and (eigen / "eg.glb.gz").exists()

    log = (cfg / "log.txt").read_text()
    assert "custom_components/live_twin/" not in log, "Fehler aus unserem Code:\n" + log
    assert "Detected blocking call" not in log and "Detected that custom integration" not in log, log
