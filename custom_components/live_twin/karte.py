"""Die YAML der Karte: lesen, prüfen, als JSON ausliefern. Ohne Home Assistant, damit gut testbar.

Bewusst nicht der YAML-Leser von Home Assistant: Der kennt `!secret` und `!include` und gäbe damit fremde Dateien heraus.
"""

import json
import os
from pathlib import Path
import stat

import yaml

from .const import GROESSTE_KARTE, YAML


class Kaputt(Exception):
    """Die YAML ist nicht zu gebrauchen. Der Text ist für den Nutzer."""


class Fremd(Kaputt):
    """Eine andere YAML, etwa eine Automation. Sie geht uns nichts an und wird nicht gemeldet."""


# Daran ist eine YAML der Karte auch dann zu erkennen, wenn sie sich nicht lesen lässt
_MERKMALE = (b"custom:ha-live-twin", b"custom:haus-3d-karte", b"etagen:", b"floors:")
_LESER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # einfache Werte, sonst nichts


def _lade(text: bytes) -> object:
    leser = _LESER(text)
    try:
        wurzel = leser.get_single_node()
        if wurzel is None:
            return None
        _keine_doppelten(wurzel)
        return leser.construct_document(wurzel)
    finally:
        leser.dispose()


def _keine_doppelten(wurzel: yaml.Node) -> None:
    """YAML nimmt sonst still den letzten von zwei gleichen Schlüsseln, ein Block ginge verloren."""
    offen, fertig = [wurzel], set()
    while offen:
        node = offen.pop()
        if id(node) in fertig:
            continue
        fertig.add(id(node))
        if isinstance(node, yaml.SequenceNode):
            offen.extend(node.value)
        elif isinstance(node, yaml.MappingNode):
            gesehen = set()
            for schluessel, wert in node.value:
                offen.append(wert)
                if not isinstance(schluessel, yaml.ScalarNode):
                    raise Kaputt(f"Zeile {schluessel.start_mark.line + 1}: Schlüssel ist kein einfacher Text")
                if schluessel.value in gesehen and schluessel.value != "<<":
                    raise Kaputt(f"Zeile {schluessel.start_mark.line + 1}: „{schluessel.value}“ steht doppelt")
                gesehen.add(schluessel.value)


def ist_yaml(datei: str) -> bool:
    """Reiner Dateiname mit Endung .yaml, nicht versteckt."""
    return datei.endswith(YAML) and not datei.startswith(".") and not any(z in "/\\:" or ord(z) < 32 for z in datei)


def karten_in(ordner: Path) -> dict[str, Path]:
    """Alle YAML-Dateien direkt im Ordner. Links nach außen zählen nicht. Ob sie zur Karte gehören, zeigt erst der Inhalt."""
    aus: dict[str, Path] = {}
    try:
        wurzel = ordner.resolve(strict=True)
        eintraege = sorted(p for p in ordner.iterdir() if ist_yaml(p.name))
    except OSError:
        return aus
    for eintrag in eintraege:
        try:
            pfad = eintrag.resolve(strict=True)
            if pfad.parent == wurzel and ist_yaml(pfad.name) and stat.S_ISREG(pfad.stat().st_mode):
                aus[eintrag.name] = pfad
        except OSError:
            continue
    return aus


def kartennamen(ordner: Path) -> list[str]:
    """Nur die Dateien, mit denen die Karte etwas anfangen kann."""
    aus = []
    for name, pfad in karten_in(ordner).items():
        try:
            lies_karte(pfad)
        except (Kaputt, OSError):
            continue
        aus.append(name)
    return aus


def als_json(text: bytes) -> bytes:
    """Geprüfter Inhalt als JSON. Ob jedes Feld stimmt, weiß nur die Karte selbst."""
    try:
        daten = _lade(text)
    except yaml.MarkedYAMLError as e:
        zeile = f"Zeile {e.problem_mark.line + 1}: " if e.problem_mark else ""
        raise Kaputt(f"{zeile}{e.problem or 'kein gültiges YAML'}") from e
    except (yaml.YAMLError, ValueError, TypeError, RecursionError) as e:
        raise Kaputt("kein gültiges YAML, bitte als UTF-8 speichern") from e
    alt = daten.get("karte") if isinstance(daten, dict) else None
    if not isinstance(daten, dict) or not ((isinstance(daten.get("etagen"), list) and daten["etagen"]) or (isinstance(alt, dict) and "floors" in alt)):
        raise Fremd("Das ist keine YAML der Karte, `etagen` fehlt")
    try:
        _zaehle(daten)
        return json.dumps(daten, ensure_ascii=False, allow_nan=False, default=_datum).encode()
    except (ValueError, TypeError, RecursionError) as e:
        raise Kaputt("Ein Wert lässt sich nicht übertragen") from e


def _zaehle(daten: object) -> None:
    """Verweise (&, *) können aus wenigen Zeilen riesige Mengen machen."""
    offen, anzahl = [daten], 0
    while offen:
        d = offen.pop()
        anzahl += 1
        if anzahl > 200_000:
            raise ValueError("zu viel")
        if isinstance(d, dict):
            offen.extend(d.values())
        elif isinstance(d, list):
            offen.extend(d)


def _datum(wert: object) -> str:
    if hasattr(wert, "isoformat"):
        return wert.isoformat()
    raise TypeError(type(wert))


def lies_karte(pfad: Path) -> bytes:
    """Inhalt der Datei, nur wenn die Karte damit etwas anfangen kann."""
    with pfad.open("rb") as datei:
        text = datei.read(GROESSTE_KARTE + 1)
    if len(text) > GROESSTE_KARTE:
        raise Fremd("Die Datei ist zu groß")
    try:
        als_json(text)
    except Kaputt as e:
        if any(m in text for m in _MERKMALE):
            raise Kaputt(str(e)) from e
        raise Fremd(str(e)) from e
    return text


def oeffne_karte(ordner: Path, name: str) -> tuple[bytes, str] | None:
    """JSON und Kennung der installierten YAML, None wenn es keine gibt."""
    if not (pfad := karten_in(ordner).get(name)):
        return None
    try:
        with pfad.open("rb") as datei:
            info = os.fstat(datei.fileno())
            text = datei.read(GROESSTE_KARTE + 1)
    except OSError:
        return None
    if len(text) > GROESSTE_KARTE:
        raise Kaputt("Die Datei ist zu groß")
    return als_json(text), f"{info.st_mtime_ns:x}-{info.st_size:x}-j"
