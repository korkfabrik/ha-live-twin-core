"""Dateizugriff: Modelle finden, prüfen, senden, ablegen. Ohne Home Assistant, damit gut testbar.

Ein Modell heißt nach seiner Datei ohne Endung. `eg.glb` und `eg.glb.gz` sind dasselbe Modell, es zählt die neuere Datei.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
import gzip
import hashlib
from io import BufferedReader, BytesIO
import json
import os
from pathlib import Path
import stat
import struct
import tempfile
import unicodedata
import zlib

from .abgleich import Gebraucht, gebraucht, objekte_im_modell, verschwunden
from .const import ENDUNGEN, GROESSTE, YAML
from .karte import Fremd, Kaputt, als_daten, karten_in, lies_karte


class Unlesbar(Exception):
    """Kein vollständiges GLB. Kommt auch vor, solange eine Datei noch kopiert wird."""


def modellname(datei: str) -> str | None:
    """`eg.glb.gz` wird zu `eg`. None, wenn es kein reiner Dateiname eines Modells ist."""
    if datei.startswith(".") or any(z in "/\\:" or ord(z) < 32 for z in datei):
        return None
    for endung in ENDUNGEN:
        if datei.lower().endswith(endung):
            name = unicodedata.normalize("NFC", datei[: -len(endung)].strip())  # macOS schreibt Umlaute zerlegt
            return None if name.endswith(YAML) else name or None
    return None


def _fassungen(ordner: Path) -> dict[str, list[tuple[int, Path]]]:
    """Alle Modelle direkt im Ordner, je Name die neuere Datei zuerst. Links nach außen zählen nicht."""
    aus: dict[str, list[tuple[int, Path]]] = {}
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
        aus.setdefault(name, []).append((info.st_mtime_ns, pfad))
    return {name: sorted(liste, key=lambda f: f[0], reverse=True) for name, liste in sorted(aus.items())}


def finde(ordner: Path) -> dict[str, Path]:
    """Je Modell die Datei, die gilt."""
    return {name: liste[0][1] for name, liste in _fassungen(ordner).items()}


def uebersicht(ordner: Path, zone: tzinfo | None = None) -> str:
    """Für das Zahnrad: welche Datei je Modell gilt und von wann sie ist. Verdeckte Fassungen stehen durchgestrichen dahinter."""
    try:
        alle = _fassungen(ordner)
    except OSError:
        return "-"
    text = lambda f: f"{f[1].name}, {datetime.fromtimestamp(f[0] / 1e9, zone):%Y-%m-%d %H:%M}"
    return "\n".join(f"- **{name}**: {text(liste[0])}" + "".join(f" ~~{text(f)}~~" for f in liste[1:]) for name, liste in alle.items()) or "-"


def vorhandene(ordner: Path) -> dict[str, Path]:
    """Wie finde, aber leer, wenn es den Ordner noch nicht gibt."""
    try:
        return finde(ordner)
    except OSError:
        return {}


def oeffne(ordner: Path, datei: str, bekannt: Callable[[str], bool] = lambda _: False) -> tuple[BufferedReader | bytes | None, str, bool] | None:
    """Inhalt, Kennung und ob gepackt. Wer `.glb` verlangt, bekommt es immer ungepackt. Ohne Inhalt, wenn die Kennung schon bekannt ist."""
    name = modellname(datei)
    if not name or not (pfad := vorhandene(ordner).get(name)):
        return None
    try:
        offen = pfad.open("rb")
    except OSError:
        return None
    info = os.fstat(offen.fileno())
    gepackt = pfad.name.lower().endswith(".gz")
    auspacken = gepackt and not datei.lower().endswith(".gz")
    kennung = f"{info.st_mtime_ns:x}-{info.st_size:x}{'-u' if auspacken else ''}"
    if bekannt(kennung):
        offen.close()
        return None, kennung, gepackt
    if auspacken:
        with offen:
            try:
                return _entpacke(offen), kennung, False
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
    """Als `<name>.glb.gz` ablegen. Gilt ab sofort, auch wenn daneben eine Datei mit Datum in der Zukunft liegt."""
    if modellname(f"{name}.glb") != name:
        raise ValueError(name)
    puffer = BytesIO()
    with gzip.GzipFile(filename="", fileobj=puffer, mode="wb", compresslevel=6, mtime=0) as g:
        g.write(daten)
    _tausche(ordner, f"{name}.glb.gz", puffer.getvalue(), nach=_fassungen(ordner).get(name, [(0,)])[0][0] if ordner.is_dir() else 0)


def _tausche(ordner: Path, datei: str, inhalt: bytes, nach: int = 0) -> None:
    """Erst vollständig schreiben, dann in einem Schritt tauschen. Das Datum liegt immer nach `nach`."""
    ordner.mkdir(exist_ok=True)
    kennung, vorlaeufig = tempfile.mkstemp(prefix=".neu-", dir=ordner)
    try:
        with os.fdopen(kennung, "wb") as roh:
            roh.write(inhalt)
            roh.flush()
            os.fsync(roh.fileno())
        os.chmod(vorlaeufig, 0o644)
        if os.stat(vorlaeufig).st_mtime_ns <= nach:
            os.utime(vorlaeufig, ns=(nach + 2_000_000_000,) * 2)  # manche Dateisysteme kennen nur gerade Sekunden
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
    fehlt: dict[str, list[str]] = field(default_factory=dict)  # Modell oder YAML und Namen, die danach ins Leere gehen


def _namen(pfad: Path, daten: bytes) -> frozenset[str] | Gebraucht:
    return gebraucht(als_daten(daten)) if pfad.name.endswith(YAML) else objekte_im_modell(daten)


def _inhalt(pfad: Path) -> bytes:
    return lies_karte(pfad) if pfad.name.endswith(YAML) else lies(pfad)


class Vergleich:
    """Vergleicht den Inhalt, nicht Datum oder Packung. Unveränderte Dateien liest er nur einmal."""

    def __init__(self) -> None:
        """Leerer Merker."""
        self._merker: dict[Path, tuple[tuple[int, int], str | None, str | None]] = {}
        self._namen: dict[Path, frozenset[str] | Gebraucht] = {}

    def _summe(self, pfad: Path) -> tuple[str | None, str | None]:
        """Prüfsumme, oder None und der Grund. Beides None: Die Datei geht uns nichts an."""
        info = pfad.stat()
        stempel = (info.st_mtime_ns, info.st_size)
        if self._merker.get(pfad, (None,))[0] != stempel:
            try:
                daten = _inhalt(pfad)
                summe, grund = hashlib.sha256(daten).hexdigest(), ""
                self._namen[pfad] = _namen(pfad, daten)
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
        stand.fehlt = self._fehlt(stand, hier, danach)
        self._merker = {p: w for p, w in self._merker.items() if p.exists()}
        self._namen = {p: n for p, n in self._namen.items() if p in self._merker}
        return stand

    def _fehlt(self, stand: Stand, hier: dict[str, tuple[str, Path]], danach: dict[str, tuple[str, Path]]) -> dict[str, list[str]]:
        """Namen aus der YAML, die nach dem Übernehmen kein Objekt mehr finden."""
        fehlt: dict[str, list[str]] = {}
        neue = {name: pfad for name, pfad in stand.neu.items() if name.endswith(YAML)}
        karten = neue or juengste({name: pfad for name, (summe, pfad) in danach.items() if name.endswith(YAML) and summe})
        verlangt = {name: self._namen[pfad] for name, pfad in karten.items()}
        alle = frozenset().union(*(g.objekte for g in verlangt.values()))
        for name, pfad in stand.neu.items():
            if name not in neue and name in hier and hier[name][0]:
                if weg := verschwunden(self._namen[hier[name][1]], self._namen[pfad], alle):
                    fehlt[name] = weg
        # Eine neue YAML sucht in ihren eigenen Modellen. Kennen wir eines davon nicht, bleibt es offen
        for name in neue:
            g = verlangt[name]
            modelle = [danach.get(modellname(d) or "") for d in g.dateien]
            if g.fremd or not modelle or not all(q and q[0] for q in modelle):
                continue
            schon = {n for liste in fehlt.values() for n in liste}
            if weg := sorted(g.objekte - schon - frozenset().union(*(self._namen[q[1]] for q in modelle))):
                fehlt[name] = weg
        return fehlt


def juengste(karten: dict[str, Path]) -> dict[str, Path]:
    """Liegen mehrere Fassungen der YAML da, zählt für den Abgleich die neueste."""
    if not karten:
        return {}
    name = max(karten, key=lambda n: karten[n].stat().st_mtime_ns)
    return {name: karten[name]}


def fehlt_nach(ordner: Path, name: str, daten: bytes) -> list[str]:
    """Abgleich vor dem Hochladen. Leer, wenn es nichts zu vergleichen gibt."""
    karten = {}
    for datei, pfad in karten_in(ordner).items():
        try:
            lies_karte(pfad)
        except (Kaputt, OSError):
            continue
        karten[datei] = pfad
    try:
        if not (alt := vorhandene(ordner).get(name)) or not (karte := juengste(karten)):
            return []
        verlangt = gebraucht(als_daten(lies_karte(next(iter(karte.values())))))
        return verschwunden(objekte_im_modell(lies(alt)), objekte_im_modell(daten), verlangt.objekte)
    except (Kaputt, Unlesbar, OSError):
        return []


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
