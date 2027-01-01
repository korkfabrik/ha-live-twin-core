"""Nennt die YAML Objekte, die es im neuen Modell nicht mehr gibt? Ohne Home Assistant, damit gut testbar.

Gemeldet wird nur, was vorher da war oder was eine neue YAML vergeblich sucht. Sonst stünde dort dauerhaft Bekanntes.
"""

from collections.abc import Iterable
from dataclasses import dataclass
import json
import struct
from urllib.parse import unquote, urlsplit

_FELDER = ("objekt", "boden", "object_name")  # das letzte aus dem früheren Format der Karte
_PFLANZEN = ("laub", "immergruen", "rasen", "gras", "blueten", "ignorieren")
_ADRESSE = "/api/live_twin/"


@dataclass(frozen=True)
class Gebraucht:
    """Was eine YAML der Karte verlangt."""

    objekte: frozenset[str] = frozenset()
    dateien: frozenset[str] = frozenset()  # Dateinamen der Modelle, die von uns kommen
    fremd: bool = False  # mindestens ein Modell liegt woanders, dann wissen wir nicht, was darin steht


def objekte_im_modell(glb: bytes) -> frozenset[str]:
    """Namen, unter denen die Karte etwas findet: die der Objekte, ersatzweise die ihrer Netze. glb muss geprüft sein."""
    daten = json.loads(glb[20 : 20 + struct.unpack("<I", glb[12:16])[0]])
    namen: set[str] = set()
    try:
        netze = daten.get("meshes") or []
        for knoten in daten.get("nodes") or []:
            if knoten.get("name"):
                namen.add(knoten["name"])
            if "mesh" in knoten:
                netz = netze[knoten["mesh"]]
                # Ein Netz aus mehreren Materialien wird beim Laden zu mehreren Teilen mit eigenem Namen
                if netz.get("name") and (not knoten.get("name") or len(netz.get("primitives") or []) > 1):
                    namen.add(netz["name"])
    except (AttributeError, IndexError, TypeError):
        pass  # ungewöhnlich aufgebaut: lieber mit den gefundenen Namen vergleichen als das Modell ablehnen
    return frozenset(n for n in namen if isinstance(n, str))


def gebraucht(karte: dict) -> Gebraucht:
    """Alle Objektnamen und Modelle aus einer YAML der Karte."""
    objekte: set[str] = set()
    dateien: set[str] = set()
    fremd = False

    def nimm(wert: object) -> None:
        for w in wert if isinstance(wert, list) else [wert]:
            if w is not None and not isinstance(w, (dict, list)):
                objekte.add(str(w))

    offen: list[object] = [karte]
    while offen:
        d = offen.pop()
        if isinstance(d, list):
            offen.extend(d)
        elif isinstance(d, dict):
            for feld, wert in d.items():
                if feld in _FELDER:
                    nimm(wert)
                elif feld in ("modell", "model") and isinstance(wert, str):
                    pfad = unquote(urlsplit(wert).path)
                    if pfad.startswith(_ADRESSE):
                        dateien.add(pfad.removeprefix(_ADRESSE))
                    else:
                        fremd = True
                else:
                    offen.append(wert)
    if isinstance(licht := karte.get("licht"), dict):
        nimm(licht.get("raeume"))
    if isinstance(jahr := karte.get("jahreszeiten"), dict):
        for art in _PFLANZEN:
            nimm(jahr.get(art))
    return Gebraucht(frozenset(objekte), frozenset(dateien), fremd)


def verschwunden(vorher: Iterable[str], nachher: Iterable[str], verlangt: Iterable[str]) -> list[str]:
    """Diese Namen benutzt die YAML, das alte Modell hatte sie, das neue nicht."""
    return sorted((set(vorher) & set(verlangt)) - set(nachher))


def kurz(namen: list[str], hoechstens: int = 8) -> str:
    """Liste für eine Zeile."""
    rest = len(namen) - hoechstens
    return ", ".join(namen[:hoechstens]) + (f" (+{rest})" if rest > 0 else "")
