"""Dateizugriff ohne Home Assistant."""

import pytest

from custom_components.live_twin.modelle import erlaubt, liste, oeffne


@pytest.mark.parametrize("name", ["eg.glb", "eg.glb.gz", "EG.GLB", "Erd geschoß-2.glb"])
def test_erlaubt(name):
    assert erlaubt(name)


@pytest.mark.parametrize("name", ["", ".glb", ".eg.glb", "eg.txt", "eg.glb.png", "../eg.glb", "a/eg.glb", "a\\eg.glb", "c:eg.glb", "eg\0.glb", "..", "secrets.yaml"])
def test_verboten(name):
    assert not erlaubt(name)


def test_nur_echte_dateien_im_ordner(tmp_path):
    ordner = tmp_path / "live_twin"
    assert liste(ordner) == [] and oeffne(ordner, "eg.glb") is None
    ordner.mkdir()
    (ordner / "eg.glb").write_bytes(b"glTF")
    (ordner / "ordner.glb").mkdir()
    (tmp_path / "geheim.glb").write_bytes(b"x")
    (ordner / "geheim.txt").write_bytes(b"x")
    (ordner / "raus.glb").symlink_to(tmp_path / "geheim.glb")
    (ordner / "text.glb").symlink_to(ordner / "geheim.txt")
    datei, info = oeffne(ordner, "eg.glb")
    with datei:
        assert datei.read() == b"glTF" and info.st_size == 4
    assert [oeffne(ordner, n) for n in ("ordner.glb", "raus.glb", "text.glb", "fehlt.glb")] == [None] * 4
