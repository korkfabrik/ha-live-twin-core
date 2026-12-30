"""Dateizugriff: Modelle finden, prüfen, senden, ablegen. Ohne Home Assistant, damit gut testbar.

Ein Modell heißt nach seiner Datei ohne Endung. `eg.glb` und `eg.glb.gz` sind dasselbe Modell, es zählt die neuere Datei.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
import gzip
import hashlib
from io import BufferedReader, BytesIO
import json
import os
from pathlib import Path
import stat
import struct
import tempfile
import zlib

from .const import ENDUNGEN, GROESSTE, YAML
from .karte import Fremd, Kaputt, karten_in, lies_karte


class Unlesbar(Exception):
    """Kein vollständiges GLB. Kommt auch vor, solange eine Datei noch kopiert wird."""


def modellname(datei: str) -> str | None:
    """`eg.glb.gz` wird zu `eg`. None, wenn es kein reiner Dateiname eines Modells ist."""
    if datei.startswith(".") or any(z in "/\\:" or ord(z) < 32 for z in datei):
        return None
    for endung in ENDUNGEN:
        if datei.lower().endswith(endung):
            return datei[: -len(endung)].strip() or None
    return None


def finde(ordner: Path) -> dict[str, Path]:
    """Alle Modelle direkt im Ordner, je Name die neuere Datei. Links nach außen zählen nicht."""
    aus: dict[str, tuple[int, Path]] = {}
    wurzel = ordner.resolve(strict=True)
    for eintrag in ordner.iterdir():
        name = modellname(eintrag.name)
        if not name:
            continue
        try:
            pfad = eintrag.resolve(strict=True)
            info = pfad.stat()
        except OSError:
            continue
        if pfad.parent != wurzel or not modellname(pfad.name) or not stat.S_ISREG(info.st_mode):
            continue
        if name not in aus or info.st_mtime_ns > aus[name][0]:
            aus[name] = (info.st_mtime_ns, pfad)
    return {name: pfad for name, (_, pfad) in sorted(aus.items())}


def vorhandene(ordner: Path) -> dict[str, Path]:
    """Wie finde, aber leer, wenn es den Ordner noch nicht gibt."""
    try:
        return finde(ordner)
    except OSError:
        return {}


def oeffne(ordner: Path, datei: str) -> tuple[BufferedReader | bytes, str, bool] | None:
    """Inhalt, Kennung und ob gepackt. Wer `.glb` verlangt, bekommt es immer ungepackt."""
    name = modellname(datei)
    if not name or not (pfad := vorhandene(ordner).get(name)):
        return None
    try:
        offen = pfad.open("rb")
    except OSError:
        return None
    info = os.fstat(offen.fileno())
    gepackt = pfad.name.lower().endswith(".gz")
    kennung = f"{info.st_mtime_ns:x}-{info.st_size:x}"
    if gepackt and not datei.lower().endswith(".gz"):
        with offen:
            try:
                return _entpacke(offen), f"{kennung}-u", False
            except Unlesbar:
                return None
    return offen, kennung, gepackt


def _entpacke(datei: BufferedReader | BytesIO) -> bytes:
    try:
        with gzip.GzipFile(fileobj=datei) as g:
            daten = g.read(GROESSTE + 1)
    except (OSError, EOFError, zlib.error) as e:
        raise Unlesbar("gzip") from e
    if len(daten) > GROESSTE:
        raise Unlesbar("zu groß")
    return daten


def lies(pfad: Path) -> bytes:
    """Ungepackter Inhalt, nur wenn es ein vollständiges GLB ist. Ob es gepackt ist, sagt der Inhalt, nicht die Endung."""
    with pfad.open("rb") as datei:
        if os.fstat(datei.fileno()).st_size > GROESSTE:
            raise Unlesbar("zu groß")
        daten = datei.read()
    if daten[:2] == b"\x1f\x8b":
        daten = _entpacke(BytesIO(daten))
    if len(daten) < 20 or daten[:4] != b"glTF":
        raise Unlesbar("kein GLB")
    version, laenge, json_laenge, json_art = struct.unpack("<III4s", daten[4:20])
    if version != 2 or json_art != b"JSON" or len(daten) < laenge or 20 + json_laenge > laenge:
        raise Unlesbar("unvollständig")
    try:
        json.loads(daten[20 : 20 + json_laenge])
    except ValueError as e:
        raise Unlesbar("beschädigt") from e
    return daten


def lege_ab(ordner: Path, name: str, daten: bytes) -> None:
    """Als `<name>.glb.gz` ablegen. Erst vollständig schreiben, dann in einem Schritt tauschen."""
    if modellname(f"{name}.glb") != name:
        raise ValueError(name)
    puffer = BytesIO()
    with gzip.GzipFile(filename="", fileobj=puffer, mode="wb", compresslevel=6, mtime=0) as g:
        g.write(daten)
    _tausche(ordner, f"{name}.glb.gz", puffer.getvalue())


def _tausche(ordner: Path, datei: str, inhalt: bytes) -> None:
    ordner.mkdir(exist_ok=True)
    kennung, vorlaeufig = tempfile.mkstemp(prefix=".neu-", dir=ordner)
    try:
        with os.fdopen(kennung, "wb") as roh:
            roh.write(inhalt)
            roh.flush()
            os.fsync(roh.fileno())
        os.chmod(vorlaeufig, 0o644)
        os.replace(vorlaeufig, ordner / datei)
    except BaseException:
        Path(vorlaeufig).unlink(missing_ok=True)
        raise


@dataclass
class Stand:
    """Ergebnis eines Vergleichs zwischen Freigabe und eigenem Ordner."""

    neu: dict[str, Path] = field(default_factory=dict)
    unlesbar: dict[str, str] = field(default_factory=dict)  # Name und Grund
    installiert: tuple[str, float] | None = None  # Kennung und Zeit der jüngsten Datei
    bereit: tuple[str, float] | None = None


def _inhalt(pfad: Path) -> bytes:
    return lies_karte(pfad) if pfad.name.endswith(YAML) else lies(pfad)


class Vergleich:
    """Vergleicht den Inhalt, nicht Datum oder Packung. Unveränderte Dateien liest er nur einmal."""

    def __init__(self) -> None:
        """Leerer Merker."""
        self._merker: dict[Path, tuple[tuple[int, int], str | None, str | None]] = {}

    def _summe(self, pfad: Path) -> tuple[str | None, str | None]:
        """Prüfsumme, oder None und der Grund. Beides None: Die Datei geht uns nichts an."""
        info = pfad.stat()
        stempel = (info.st_mtime_ns, info.st_size)
        if self._merker.get(pfad, (None,))[0] != stempel:
            try:
                summe, grund = hashlib.sha256(_inhalt(pfad)).hexdigest(), ""
            except Fremd:
                summe, grund = None, None
            except (Unlesbar, Kaputt) as e:
                summe, grund = None, str(e)
            self._merker[pfad] = (stempel, summe, grund)
        return self._merker[pfad][1:]

    def pruefe(self, freigabe: Path, ordner: Path) -> Stand:
        """Neu ist, was auf der Freigabe lesbar ist und hier fehlt oder anders aussieht."""
        stand = Stand()
        hier: dict[str, tuple[str, Path]] = {}
        for name, pfad in {**vorhandene(ordner), **karten_in(ordner)}.items():
            summe, grund = self._summe(pfad)
            if grund is not None:
                hier[name] = (summe or "", pfad)
        danach = dict(hier)
        for name, pfad in {**finde(freigabe), **karten_in(freigabe)}.items():
            summe, grund = self._summe(pfad)
            if grund is None:
                continue
            if summe is None:
                stand.unlesbar[name] = grund
            elif name not in hier or hier[name][0] != summe:
                stand.neu[name] = pfad
                danach[name] = (summe, pfad)
        stand.installiert = _kennung(hier.items())
        stand.bereit = _kennung(danach.items())
        self._merker = {p: w for p, w in self._merker.items() if p.exists()}
        return stand


def _kennung(modelle: Iterable[tuple[str, tuple[str, Path]]]) -> tuple[str, float] | None:
    liste = sorted(modelle)
    if not liste:
        return None
    text = "\n".join(f"{name} {summe}" for name, (summe, _) in liste)
    return hashlib.sha256(text.encode()).hexdigest()[:6], max(p.stat().st_mtime for _, (_, p) in liste)


def uebernimm(modelle: dict[str, Path], ordner: Path) -> None:
    """Modelle und YAML von der Freigabe holen. Erst alle prüfen, dann ablegen, damit nichts halb Neues entsteht."""
    inhalte = {name: _inhalt(pfad) for name, pfad in modelle.items()}
    for name, daten in sorted(inhalte.items(), key=lambda x: x[0].endswith(YAML)):  # YAML zuletzt, sie verweist auf die Modelle
        if name.endswith(YAML):
            _tausche(ordner, name, daten)
        else:
            lege_ab(ordner, name, daten)


def ordner_vorschlaege(wurzeln: Iterable[Path], hoechstens: int = 60) -> list[str]:
    """Ordner zur Auswahl. Netzwerkspeicher hängt Home Assistant unter /share und /media ein."""
    aus: list[str] = []
    ebene = [w for w in wurzeln if w.is_dir()]
    for _ in range(2):
        naechste: list[Path] = []
        for ordner in ebene:
            try:
                unter = sorted(p for p in ordner.iterdir() if p.is_dir() and not p.name.startswith("."))
            except OSError:
                continue
            naechste += unter
        aus += [str(p) for p in naechste]
        if len(aus) >= hoechstens:
            break
        ebene = naechste
    return sorted(aus[:hoechstens])


def ordnerfehler(eingabe: str, config: Path, eigener: Path) -> str | None:
    """Warum dieser Ordner als Freigabe nicht taugt, sonst None."""
    pfad = Path(eingabe)
    if not pfad.is_absolute():
        return "nicht_absolut"
    try:
        echt = pfad.resolve(strict=True)
        if not echt.is_dir():
            return "nicht_da"
        next(iter(echt.iterdir()), None)
    except OSError:
        return "nicht_da"
    if echt.is_relative_to((config / "www").resolve()):
        return "oeffentlich"
    if echt.is_relative_to(eigener.resolve()):
        return "eigener"
    return None
