"""Dateizugriff. Nur lesend, nur Modelle, nur aus einem Ordner."""

from io import BufferedReader
import os
from pathlib import Path
import stat

from .const import ENDUNGEN


def erlaubt(name: str) -> bool:
    """Reiner Dateiname eines Modells: kein Pfad, nicht versteckt."""
    return (
        name.lower().endswith(ENDUNGEN)
        and not name.startswith(".")
        and not any(z in "/\\:" or ord(z) < 32 for z in name)
    )


def oeffne(ordner: Path, name: str) -> tuple[BufferedReader, os.stat_result] | None:
    """Modell zum Lesen öffnen. None, wenn es keins ist oder ein Link aus dem Ordner hinausführt."""
    if not erlaubt(name):
        return None
    try:
        pfad = (ordner / name).resolve(strict=True)
        if pfad.parent != ordner.resolve(strict=True) or not erlaubt(pfad.name) or not pfad.is_file():
            return None
        datei = pfad.open("rb")
    except (OSError, ValueError):
        return None
    info = os.fstat(datei.fileno())
    if not stat.S_ISREG(info.st_mode):
        datei.close()
        return None
    return datei, info


def liste(ordner: Path) -> list[str]:
    """Namen aller Modelle im Ordner."""
    try:
        return sorted(p.name for p in ordner.iterdir() if erlaubt(p.name) and p.is_file())
    except OSError:
        return []
