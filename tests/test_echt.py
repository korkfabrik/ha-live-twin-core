"""Gegen ein echtes, frisch gestartetes Home Assistant. Das Modell ist erfunden."""

import asyncio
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

WURZEL = Path(__file__).parents[1]
MODELL = b"glTF" + bytes(range(256)) * 4000  # 1 MB
P = "/api/live_twin/"


@pytest.fixture(scope="module")
def ha(tmp_path_factory):
    cfg = tmp_path_factory.mktemp("cfg")
    shutil.copytree(WURZEL / "custom_components", cfg / "custom_components")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    (cfg / "configuration.yaml").write_text(f"http:\n  server_port: {port}\n  server_host: 127.0.0.1\nauth:\nconfig:\n")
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
    async with aiohttp.ClientSession() as s:
        h = await anmelden(s, u)

        async def hole(pfad, **kopf):
            async with s.get(u + pfad, headers={**h, **kopf}) as r:
                return r.status, await r.read(), r.headers

        assert (await hole(P + "eg.glb"))[0] == 404, "vor dem Einrichten"

        # Einrichten über die Oberfläche, genau einmal
        fluss = u + "/api/config/config_entries/flow"
        async with s.post(fluss, json={"handler": "live_twin"}, headers=h) as r:
            form = await r.json()
        assert form["step_id"] == "user" and form["description_placeholders"] == {"ordner": str(cfg / "live_twin"), "anzahl": "1"}
        async with s.post(f"{fluss}/{form['flow_id']}", json={}, headers=h) as r:
            fertig = await r.json()
        assert fertig["type"] == "create_entry"
        async with s.post(fluss, json={"handler": "live_twin"}, headers=h) as r:
            assert (await r.json())["reason"] == "single_instance_allowed"

        # Mit Anmeldung kommt die Datei, ohne nicht
        status, inhalt, kopf = await hole(P + "eg.glb")
        assert (status, inhalt) == (200, MODELL)
        assert kopf["Content-Length"] == str(len(MODELL)) and kopf["Cache-Control"] == "private, no-cache"
        for falsch in ({}, {"Authorization": "Bearer falsch"}):
            async with s.get(u + P + "eg.glb", headers=falsch) as r:
                assert r.status == 401 and b"glTF" not in await r.read()
        for methode in ("post", "put", "delete"):
            async with s.request(methode, u + P + "eg.glb", headers=h) as r:
                assert r.status == 405

        # Nichts außerhalb des Ordners
        for n in ("secrets.yaml", "..%2Fsecrets.yaml", "%2e%2e%2fsecrets.yaml", "..%5Csecrets.yaml", "fehlt.glb", "eg.glb%00", "%2Fetc%2Fpasswd"):
            async with s.get(URL(u + P + n, encoded=True), headers=h) as r:
                assert r.status in (400, 404) and b"geheim" not in await r.read(), n

        # Unverändert nur 304, neue Datei sofort, auch gleich groß
        etag = kopf["ETag"]
        assert (await hole(P + "eg.glb?v=2", **{"If-None-Match": etag}))[:2] == (304, b"")
        neu = cfg / "neu"
        neu.write_bytes(MODELL[::-1])
        os.replace(neu, cfg / "live_twin" / "eg.glb")
        assert (await hole(P + "eg.glb", **{"If-None-Match": etag}))[:2] == (200, MODELL[::-1])

        # Gelöscht heißt: antwortet nicht mehr, Modelle bleiben liegen
        async with s.delete(f"{u}/api/config/config_entries/entry/{fertig['result']['entry_id']}", headers=h) as r:
            assert r.status == 200
        assert (await hole(P + "eg.glb"))[0] == 404 and (cfg / "live_twin" / "eg.glb").exists()

    log = (cfg / "log.txt").read_text()
    assert "custom_components/live_twin/" not in log, "Fehler aus unserem Code:\n" + log
    assert "Detected blocking call" not in log
