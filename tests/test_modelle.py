"""Dateizugriff ohne Home Assistant."""

import gzip
import os
import time
import unicodedata

import pytest

from custom_components.live_twin import karte as k, modelle as m
from hilfe import KARTE, glb


@pytest.mark.parametrize(("datei", "name"), [("eg.glb", "eg"), ("eg.glb.gz", "eg"), ("EG.GLB", "EG"), ("Erd geschoß-2.glb", "Erd geschoß-2"), ("eg.v2.glb", "eg.v2")])
def test_name(datei, name):
    assert m.modellname(datei) == name


@pytest.mark.parametrize("datei", ["", ".glb", " .glb", ".eg.glb", "eg.txt", "eg.gz", "eg.glb.png", "../eg.glb", "a/eg.glb", "a\\eg.glb", "c:eg.glb", "eg\0.glb", "..", "secrets.yaml"])
def test_kein_modell(datei):
    assert m.modellname(datei) is None


def zeit(pfad, sekunden):
    os.utime(pfad, (sekunden, sekunden))


def inhalt(ordner, datei):
    fund = m.oeffne(ordner, datei)
    if fund is None:
        return None
    daten, _, gepackt = fund
    if not isinstance(daten, bytes):
        with daten:
            daten = daten.read()
    assert gepackt == (daten[:2] == b"\x1f\x8b")
    return gzip.decompress(daten) if gepackt else daten


def test_nur_dateien_im_ordner(tmp_path):
    o = tmp_path / "live_twin"
    assert m.vorhandene(o) == {} and m.oeffne(o, "eg.glb") is None
    o.mkdir()
    (o / "eg.glb").write_bytes(glb())
    (o / "ordner.glb").mkdir()
    (tmp_path / "geheim.glb").write_bytes(b"x")
    (o / "geheim.txt").write_bytes(b"x")
    (o / "raus.glb").symlink_to(tmp_path / "geheim.glb")
    (o / "text.glb").symlink_to(o / "geheim.txt")
    (o / "tot.glb").symlink_to(o / "nix.glb")
    assert list(m.vorhandene(o)) == ["eg"] and inhalt(o, "eg.glb") == glb()
    assert [m.oeffne(o, n) for n in ("ordner.glb", "raus.glb", "text.glb", "tot.glb", "fehlt.glb")] == [None] * 5


def test_neuere_datei_gewinnt_und_beide_adressen_gehen(tmp_path):
    (tmp_path / "eg.glb").write_bytes(glb("alt"))
    (tmp_path / "eg.glb.gz").write_bytes(gzip.compress(glb("neu")))
    zeit(tmp_path / "eg.glb", 1000)
    zeit(tmp_path / "eg.glb.gz", 2000)
    assert inhalt(tmp_path, "eg.glb") == inhalt(tmp_path, "eg.glb.gz") == glb("neu")
    assert m.oeffne(tmp_path, "eg.glb")[2] is False, "alte Browser brauchen es ungepackt"
    zeit(tmp_path / "eg.glb", 3000)
    assert inhalt(tmp_path, "eg.glb") == inhalt(tmp_path, "eg.glb.gz") == glb("alt")


def test_lies_prueft(tmp_path, monkeypatch):
    p = tmp_path / "x"
    for gut in (glb(), gzip.compress(glb()), glb() + b"\0\0"):
        p.write_bytes(gut)
        assert m.lies(p).startswith(b"glTF")
    kaputt = glb().replace(b'{"asset"', b"xxasset}")
    for schlecht in (b"", b"PK..", glb()[:-1], gzip.compress(glb())[:-5], gzip.compress(b"nein"), kaputt, glb()[:4] + b"\1" + glb()[5:]):
        p.write_bytes(schlecht)
        with pytest.raises(m.Unlesbar):
            m.lies(p)
    monkeypatch.setattr(m, "GROESSTE", 1000)
    p.write_bytes(gzip.compress(bytes(5000)))
    with pytest.raises(m.Unlesbar):
        m.lies(p)


def test_ablegen(tmp_path):
    o = tmp_path / "neu"
    m.lege_ab(o, "eg", glb("1"))
    m.lege_ab(o, "eg", glb("2"))
    assert [p.name for p in o.iterdir()] == ["eg.glb.gz"] and inhalt(o, "eg.glb") == glb("2")
    for name in ("../raus", ".versteckt", "a/b", ""):
        with pytest.raises(ValueError):
            m.lege_ab(o, name, glb())
    assert [p.name for p in tmp_path.iterdir()] == ["neu"] and len(list(o.iterdir())) == 1


def test_vergleich(tmp_path):
    frei, o = tmp_path / "frei", tmp_path / "live_twin"
    frei.mkdir()
    v = m.Vergleich()
    s = v.pruefe(frei, o)
    assert (s.neu, s.unlesbar, s.installiert, s.bereit) == ({}, {}, None, None)
    (frei / "eg.glb").write_bytes(glb("1"))
    (frei / "og.glb.gz").write_bytes(gzip.compress(glb("1")))
    (frei / "halb.glb").write_bytes(glb()[:-3])
    s = v.pruefe(frei, o)
    assert list(s.neu) == ["eg", "og"] and list(s.unlesbar) == ["halb"] and s.installiert is None and s.bereit
    m.uebernimm(s.neu, o)
    s2 = v.pruefe(frei, o)
    assert not s2.neu and s2.installiert[0] == s.bereit[0]
    # Nur anders gepackt oder neu kopiert ist nichts Neues, ein eigenes Modell daneben bleibt
    (frei / "og.glb.gz").write_bytes(gzip.compress(glb("1"), 1))
    m.lege_ab(o, "keller", glb("k"))
    assert not v.pruefe(frei, o).neu
    # Fertig kopiert
    (frei / "halb.glb").write_bytes(glb("h"))
    s = v.pruefe(frei, o)
    assert list(s.neu) == ["halb"] and not s.unlesbar and s.installiert[0] != s.bereit[0]
    # Verschwindet etwas von der Freigabe, bleibt es installiert
    (frei / "eg.glb").unlink()
    assert "eg" in m.vorhandene(o) and list(v.pruefe(frei, o).neu) == ["halb"]
    with pytest.raises(OSError):
        v.pruefe(tmp_path / "weg", o)


def test_uebernehmen_ganz_oder_gar_nicht(tmp_path):
    (tmp_path / "a.glb").write_bytes(glb())
    (tmp_path / "b.glb").write_bytes(b"kaputt")
    with pytest.raises(m.Unlesbar):
        m.uebernimm({"a": tmp_path / "a.glb", "b": tmp_path / "b.glb"}, tmp_path / "o")
    assert not (tmp_path / "o").exists()


def test_ordner(tmp_path):
    cfg = tmp_path / "config"
    eigener = cfg / "live_twin"
    for p in ("config/live_twin/unter", "config/www/haus", "share/nas/modelle/tief", "share/.versteckt"):
        (tmp_path / p).mkdir(parents=True)
    (tmp_path / "share/datei").write_text("")
    (tmp_path / "share/link").symlink_to(cfg / "www")
    f = lambda p: m.ordnerfehler(str(p), cfg, eigener)
    assert f(tmp_path / "share/nas") is None
    assert [f("share/nas"), f(tmp_path / "nix"), f(tmp_path / "share/datei"), f(cfg / "www/haus"), f(tmp_path / "share/link"), f(eigener), f(eigener / "unter")] == ["nicht_absolut", "nicht_da", "nicht_da", "oeffentlich", "oeffentlich", "eigener", "eigener"]
    assert [p.removeprefix(str(tmp_path)) for p in m.ordner_vorschlaege([tmp_path / "share", tmp_path / "gibtsnicht"])] == ["/share/link", "/share/link/haus", "/share/nas", "/share/nas/modelle"]


def test_neues_gilt_auch_gegen_datum_in_der_zukunft(tmp_path):
    frei, o = tmp_path / "frei", tmp_path / "live_twin"
    frei.mkdir(), o.mkdir()
    (o / "eg.glb").write_bytes(glb("alt"))
    os.utime(o / "eg.glb", (time.time() + 9999,) * 2)
    m.lege_ab(o, "eg", glb("hoch"))
    assert m.oeffne(o, "eg.glb")[0] == glb("hoch")
    os.utime(o / "eg.glb", (time.time() + 99999,) * 2)
    (frei / "eg.glb").write_bytes(glb("frei"))
    v = m.Vergleich()
    m.uebernimm(v.pruefe(frei, o).neu, o)
    assert m.oeffne(o, "eg.glb")[0] == glb("frei") and not v.pruefe(frei, o).neu


def test_uebersicht_zeigt_verdeckte_fassung(tmp_path):
    assert m.uebersicht(tmp_path / "fehlt") == m.uebersicht(tmp_path) == "-"
    (tmp_path / "eg.glb").write_bytes(glb("neu"))
    os.utime(tmp_path / "eg.glb", (1_000_000_000,) * 2)
    m.lege_ab(tmp_path, "og", glb())
    (tmp_path / "eg.glb.gz").write_bytes(gzip.compress(glb("alt")))
    zeilen = m.uebersicht(tmp_path).splitlines()
    assert zeilen[0].startswith("- **eg**: eg.glb.gz, ") and "~~eg.glb, 2001-09-09" in zeilen[0] and "~~" not in zeilen[1]


def test_umlaute_vom_mac(tmp_path):
    for n in ("küche.glb", "karte_küche.yaml"):
        (tmp_path / unicodedata.normalize("NFD", n)).write_bytes(KARTE if n.endswith("yaml") else glb())
    for form in ("NFC", "NFD"):
        offen = m.oeffne(tmp_path, unicodedata.normalize(form, "küche.glb"))
        assert offen and not offen[0].close()
        assert k.oeffne_karte(tmp_path, unicodedata.normalize(form, "karte_küche.yaml"))


def test_bekanntes_wird_nicht_entpackt(tmp_path, monkeypatch):
    m.lege_ab(tmp_path, "eg", glb())
    kennung = m.oeffne(tmp_path, "eg.glb")[1]
    monkeypatch.setattr(m, "_entpacke", lambda _: pytest.fail("entpackt"))
    assert m.oeffne(tmp_path, "eg.glb", kennung.__eq__) == (None, kennung, True)


def test_gleicher_inhalt_mit_neuem_datum_ist_derselbe_stand(tmp_path):
    frei, o = tmp_path / "frei", tmp_path / "o"
    frei.mkdir(), o.mkdir()
    (frei / "eg.glb").write_bytes(glb())
    v = m.Vergleich()
    a = v.pruefe(frei, o).bereit
    os.utime(frei / "eg.glb", (time.time() + 99,) * 2)
    assert v.pruefe(frei, o).bereit[0] == a[0]


def test_modell_heisst_nicht_wie_eine_yaml():
    assert m.modellname("karte.yaml.glb") is None
