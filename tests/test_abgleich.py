"""Namen aus der YAML gegen Objekte im Modell. Alles erfunden."""

import os
import time

from custom_components.live_twin import abgleich as a, modelle as m
from custom_components.live_twin.karte import als_daten
from hilfe import glb

YAML = b"""etagen:
  - { id: eg, modell: "/api/live_twin/eg.glb.gz?v=3" }
  - { id: og, modell: /api/live_twin/og.glb }
schalter:
  - { entity: light.beispiel_a, objekt: [eg_licht_a, eg_licht_b] }
rolllaeden: [{ objekt: eg_rollo, entity: cover.beispiel_a }]
waerme: { etagen: { eg: [{ name: Flur, boden: eg_boden }] } }
licht: { raeume: [og_boden] }
jahreszeiten: { laub: [busch_a] }
symbole: [{ etage: eg, entity: light.beispiel_a, x: 1, y: 1, z: 1 }]
"""
EG, OG = ["eg_licht_a", "eg_licht_b", "eg_rollo", "eg_boden", "busch_a", "unbenutzt"], ["og_boden"]


def test_was_die_yaml_verlangt():
    g = a.gebraucht(als_daten(YAML))
    assert g.objekte == {"eg_licht_a", "eg_licht_b", "eg_rollo", "eg_boden", "og_boden", "busch_a"} and g.dateien == {"eg.glb.gz", "og.glb"} and not g.fremd
    alt = a.gebraucht(als_daten(b"karte: { floors: [{ id: eg, model: /local/eg.glb, interactive_objects: [{ object_name: lampe, entity: light.beispiel_a }] }] }"))
    assert alt.objekte == {"lampe"} and alt.fremd
    assert a.gebraucht({"etagen": [1], "schalter": None, "licht": [], "jahreszeiten": True}).objekte == frozenset()


def test_namen_im_modell():
    netze = {"meshes": [{"name": "netz_a", "primitives": [{}]}, {"name": "netz_b", "primitives": [{}, {}]}], "nodes": [{"name": "a", "mesh": 0}, {"mesh": 0}, {"name": "b", "mesh": 1}, {}]}
    assert a.objekte_im_modell(glb(mehr=netze)) == {"a", "b", "netz_a", "netz_b"}
    assert a.objekte_im_modell(glb(mehr={"nodes": [{"name": "a"}, 7]})) == {"a"} and a.objekte_im_modell(glb()) == frozenset()
    assert a.objekte_im_modell(glb(mehr={"nodes": [{"name": "a", "mesh": 9}]})) == {"a"}


def test_kurz():
    assert a.kurz(["a", "b"]) == "a, b" and a.kurz(list("abcd"), 2) == "a, b (+2)"


def aufbau(tmp_path):
    frei, o = tmp_path / "frei", tmp_path / "o"
    frei.mkdir(), o.mkdir()
    m.lege_ab(o, "eg", glb(namen=EG))
    m.lege_ab(o, "og", glb(namen=OG))
    (o / "haus.yaml").write_bytes(YAML)
    return frei, o, m.Vergleich()


def test_neues_modell_verliert_namen(tmp_path):
    frei, o, v = aufbau(tmp_path)
    (frei / "eg.glb").write_bytes(glb(namen=[n for n in EG if n not in ("eg_licht_b", "unbenutzt")]))
    s = v.pruefe(frei, o)
    assert s.fehlt == {"eg": ["eg_licht_b"]}, "nur was die YAML benutzt"
    (frei / "eg.glb").write_bytes(glb("besser", namen=EG))
    assert v.pruefe(frei, o).fehlt == {}
    # Was schon bisher nirgends war, ist nichts Neues
    (o / "haus.yaml").write_bytes(YAML + b"tore: [{ objekt: gab_es_nie, entity: cover.beispiel_b }]\n")
    assert v.pruefe(frei, o).fehlt == {}


def test_neue_yaml_wird_gegen_ihre_modelle_geprueft(tmp_path):
    frei, o, v = aufbau(tmp_path)
    (frei / "haus.yaml").write_bytes(YAML.replace(b"eg_rollo", b"eg_rolo"))
    assert v.pruefe(frei, o).fehlt == {"haus.yaml": ["eg_rolo"]}
    # Umbenannt in beiden zusammen passt, und die alte YAML daneben stört nicht
    (frei / "haus.yaml").unlink()
    (frei / "haus_neu.yaml").write_bytes(YAML.replace(b"eg_rollo", b"eg_laden"))
    (frei / "eg.glb").write_bytes(glb(namen=[n.replace("eg_rollo", "eg_laden") for n in EG]))
    s = v.pruefe(frei, o)
    assert sorted(s.neu) == ["eg", "haus_neu.yaml"] and s.fehlt == {}
    # Ein Modell, das wir nicht kennen: lieber nichts behaupten
    (frei / "haus_neu.yaml").write_bytes(YAML.replace(b"eg_rollo", b"eg_laden").replace(b"og_boden", b"gibt_es_nicht").replace(b"/api/live_twin/og.glb", b"/local/og.glb"))
    assert v.pruefe(frei, o).fehlt == {}


def test_vor_dem_hochladen(tmp_path):
    _, o, _ = aufbau(tmp_path)
    assert m.fehlt_nach(o, "eg", glb(namen=["eg_boden"])) == ["busch_a", "eg_licht_a", "eg_licht_b", "eg_rollo"]
    assert m.fehlt_nach(o, "eg", glb(namen=EG)) == m.fehlt_nach(o, "ug", glb()) == []
    (o / "fremd.yaml").write_bytes(b"- alias: etwas\n")
    os.utime(o / "fremd.yaml", (time.time() + 99,) * 2)
    assert m.fehlt_nach(o, "eg", glb(namen=EG[1:])) == ["eg_licht_a"]
    (o / "haus.yaml").unlink()
    assert m.fehlt_nach(o, "eg", glb()) == [], "ohne YAML nichts zu vergleichen"
