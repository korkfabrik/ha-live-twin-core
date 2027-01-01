"""Kennung des Ordners für offene Karten."""

import os

from custom_components.live_twin.meldung import stand


def test_stand(tmp_path):
    leer = stand(tmp_path)
    assert stand(tmp_path / "fehlt") == leer and len(leer) == 16
    (tmp_path / "eg.glb").write_bytes(b"1")
    eins = stand(tmp_path)
    assert eins != leer and "eg" not in eins
    for name in (".neu-abc", "notiz.txt"):
        (tmp_path / name).write_bytes(b"x")
    assert stand(tmp_path) == eins, "Halbfertiges und Fremdes zählt nicht"
    os.utime(tmp_path / "eg.glb", (1, 1))
    zwei = stand(tmp_path)
    (tmp_path / "haus.yaml").write_bytes(b"x")
    assert len({leer, eins, zwei, stand(tmp_path)}) == 4
