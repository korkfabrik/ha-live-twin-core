"""Feste Werte."""

from datetime import timedelta

DOMAIN = "live_twin"
ORDNER = "live_twin"  # unterhalb von /config
ENDUNGEN = (".glb.gz", ".glb")
YAML = ".yaml"  # die YAML der Karte liegt neben den Modellen, der Name ist frei
GROESSTE_KARTE = 5 * 1024 * 1024
FREIGABE = "freigabe"  # Einstellung: Ordner, in dem neue Modelle bereitgelegt werden
TAKT = timedelta(minutes=5)
GROESSTE = 500 * 1024 * 1024  # entpackt, schützt vor Dateien, die beim Entpacken alles füllen
