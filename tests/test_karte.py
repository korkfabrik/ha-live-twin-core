"""Die YAML der Karte, ohne Home Assistant. Alle Namen sind erfunden."""

import json

import pytest

from custom_components.live_twin import karte as k, modelle as m
from hilfe import KARTE, glb


def test_als_json():
    d = json.loads(k.als_json(KARTE))
    assert d["etagen"][0]["modell"] == "/api/live_twin/eg.glb" and d["symbole"][0]["y"] == 1.5 and d["type"] == "custom:ha-live-twin"
    # Schlüssel on und off werden wahr und falsch, das heilt die Karte. Datum bleibt lesbar, Umlaute auch, BOM stört nicht
    d = json.loads(k.als_json(b"\xef\xbb\xbf" + "karte: {floors: []}\nx: {on: 1, off: 2}\nseit: 2026-01-02\nname: Küche\n".encode()))
    assert d["x"] == {"true": 1, "false": 2} and d["seit"] == "2026-01-02" and d["name"] == "Küche"
    d = json.loads(k.als_json(b"etagen: [&a {id: eg, name: E}, {<<: *a, id: og}, &b {<<: *a, name: X}, {<<: *b, id: ug}]"))
    assert [(e["id"], e["name"]) for e in d["etagen"]] == [("eg", "E"), ("og", "E"), ("eg", "X"), ("ug", "X")]


@pytest.mark.parametrize(("text", "grund"), [
    (b"", "etagen"), (b"- a\n", "etagen"), (b"automation: []\n", "etagen"), (b"etagen: []\n", "etagen"),
    (b"etagen: [1]\nx: [", "Zeile"), (b"etagen: [1]\nstart: a\nstart: b\n", "Zeile 3: „start“ steht doppelt"),
    (b"etagen: [1]\nx: !secret geheim\n", "Zeile 2"), (b"etagen: !include ../secrets.yaml\n", "Zeile 1"), (b"etagen: !!python/object/apply:os.getcwd []\n", "Zeile 1"),
    (b"etagen: [1]\nx: .nan\n", "Wert"), (b"etagen: [1]\nx: &a [*a]\n", "Wert"), (b"etagen: [1]\nx: \xff\xfe\xfa\n", "UTF-8"), (b"etagen: [1]\0", "UTF-8"), (b"etagen: [1]\n---\na: 1\n", "Zeile"), (b"etagen: [1]\n? [a]\n: 1\n", "Zeile 2"),
])
def test_kaputt(text, grund):
    with pytest.raises(k.Kaputt, match=grund):
        k.als_json(text)


def test_verweise_werden_nicht_riesig():
    zeilen = ["a0: &a0 [1, 1, 1, 1, 1, 1, 1, 1, 1]", *(f"a{i}: &a{i} [{', '.join([f'*a{i - 1}'] * 9)}]" for i in range(1, 9)), "etagen: [1]"]
    with pytest.raises(k.Kaputt):
        k.als_json("\n".join(zeilen).encode())


def test_zusammengefuehrte_bloecke_werden_nicht_riesig():
    zeilen = ["a0: &a0 {k: 1}", *(f"a{i}: &a{i} {{<<: [*a{i - 1}, *a{i - 1}]}}" for i in range(1, 60)), "etagen: [1]"]
    with pytest.raises(k.Kaputt, match="Verweise"):
        k.als_json("\n".join(zeilen).encode())
    with pytest.raises(k.Kaputt):
        k.als_json(b"etagen: &a [*a]")
    assert json.loads(k.als_json(b"v: &v {tippen: info}\netagen: [{<<: *v, id: eg}]"))["etagen"] == [{"tippen": "info", "id": "eg"}]


def test_nur_im_ordner(tmp_path):
    o = tmp_path / "live_twin"
    o.mkdir()
    (tmp_path / "secrets.yaml").write_bytes(KARTE)
    assert k.oeffne_karte(o, "karte.yaml") is None and k.oeffne_karte(tmp_path / "weg", "karte.yaml") is None
    (o / "karte.yaml").symlink_to(tmp_path / "secrets.yaml")
    assert k.oeffne_karte(o, "karte.yaml") is None
    (o / "karte.yaml").unlink()
    (o / "karte.yaml").write_bytes(KARTE)
    assert json.loads(k.oeffne_karte(o, "karte.yaml")[0])["etagen"]


def test_zusammen_mit_modellen(tmp_path):
    frei, o = tmp_path / "frei", tmp_path / "o"
    frei.mkdir()
    (frei / "eg.glb").write_bytes(glb("1"))
    (frei / "andere.yaml").write_text("x: 1")
    (frei / "karte.yaml").write_bytes(KARTE)
    v = m.Vergleich()
    s = v.pruefe(frei, o)
    assert list(s.neu) == ["eg", "karte.yaml"] and not s.unlesbar
    m.uebernimm(s.neu, o)
    assert (o / "karte.yaml").read_bytes() == KARTE and sorted(p.name for p in o.iterdir()) == ["eg.glb.gz", "karte.yaml"]
    s2 = v.pruefe(frei, o)
    assert not s2.neu and s2.installiert[0] == s.bereit[0]
    assert list(m.vorhandene(o)) == ["eg"], "steht nicht bei den Modellen"
    # Kaputt: wird nicht angeboten, die alte bleibt
    (frei / "karte.yaml").write_bytes(b"etagen: [")
    s = v.pruefe(frei, o)
    assert not s.neu and s.unlesbar["karte.yaml"].startswith("Zeile ")
    (frei / "eg.glb").write_bytes(glb("2"))
    with pytest.raises(k.Kaputt):
        m.uebernimm({"eg": frei / "eg.glb", "karte.yaml": frei / "karte.yaml"}, o)
    assert m.lies(o / "eg.glb.gz") == glb("1") and (o / "karte.yaml").read_bytes() == KARTE


def test_name_ist_frei_fremdes_bleibt_draussen(tmp_path):
    frei, o = tmp_path / "frei", tmp_path / "o"
    frei.mkdir()
    (frei / "Mein Haus v49.yaml").write_bytes(KARTE)
    (frei / "alt.yaml").write_bytes(b"type: custom:haus-3d-karte\nkarte: {floors: [{id: eg}]}\n")
    (frei / "kaputt.yaml").write_bytes(b"type: custom:ha-live-twin\netagen: [\n")
    # Andere YAML im selben Ordner: weder angeboten noch als Fehler gemeldet
    (frei / "licht.yaml").write_bytes(b"- alias: Licht\n")
    (frei / "secrets.yaml").write_bytes(b"geheim: ja\n")
    (frei / "schrott.yaml").write_bytes(b"a: [")
    (frei / "karte_ha.yaml").write_bytes(b"karte: Text\n")
    (frei / ".versteckt.yaml").write_bytes(KARTE)
    (frei / "ordner.yaml").mkdir()
    v = m.Vergleich()
    s = v.pruefe(frei, o)
    assert list(s.neu) == ["Mein Haus v49.yaml", "alt.yaml"] and list(s.unlesbar) == ["kaputt.yaml"]
    m.uebernimm(s.neu, o)
    assert k.kartennamen(o) == ["Mein Haus v49.yaml", "alt.yaml"] and not v.pruefe(frei, o).neu
    # Fremdes im eigenen Ordner zählt nicht und kommt nicht heraus
    (o / "secrets.yaml").write_bytes(b"geheim: ja\n")
    assert v.pruefe(frei, o).installiert[0] == s.bereit[0] and len(k.kartennamen(o)) == 2
    with pytest.raises(k.Kaputt) as f:
        k.oeffne_karte(o, "secrets.yaml")
    assert "geheim" not in str(f.value)
    for falsch in ("../secrets.yaml", "a/b.yaml", "karte.yml", ".versteckt.yaml", "karte\0.yaml"):
        assert k.oeffne_karte(o, falsch) is None
