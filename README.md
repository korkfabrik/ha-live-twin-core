# HA Live Twin Core

Integration für Home Assistant. Sie liefert deine 3D-Hausmodelle an die Karte [HA Live Twin](https://github.com/korkfabrik/ha-live-twin) aus, aber nur an angemeldete Nutzer. Unter `/config/www` (`/local/`) könnte sie jeder herunterladen, der die Adresse kennt.

Ein Haus steckt hier nicht drin, die Modelle bringst du selbst mit.

## Einrichten

1. Einstellungen, Marketplace, „Add from link“: die Adresse dieses Repos eintragen, Typ Integration. Installieren und Home Assistant neu starten.
2. Im Ordner `/config` einen Ordner `live_twin` anlegen und die Modelle (`.glb` oder `.glb.gz`) hineinlegen, zum Beispiel über Samba.
3. Einstellungen, Geräte & Dienste, Integration hinzufügen: „HA Live Twin Core“. Das Fenster zeigt den Ordner und wie viele Modelle darin liegen.
4. In der Karte die Adressen ändern, dafür braucht sie Version 0.10.0 oder neuer:

```yaml
modell: /api/live_twin/eg.glb.gz      # vorher /local/haus/eg.glb.gz
```

5. Läuft alles, die alten Dateien unter `/config/www` löschen. Solange sie dort liegen, bleiben sie offen abrufbar.

## Neue Modelle

Datei im Ordner ersetzen, fertig. Der Browser fragt bei jedem Laden nach und überträgt das Modell nur, wenn es sich geändert hat. Eine Versionsnummer wie `?v=3` brauchst du nicht mehr. Ein neues Modell erscheint beim nächsten Laden der Karte.

## Was sie tut und was nicht

- Sie liest nur Dateien mit `.glb` und `.glb.gz` direkt in `/config/live_twin`, keine Unterordner und keine Verknüpfungen nach außen.
- Sie schreibt und löscht nichts, auch nicht beim Entfernen. Ins Internet schickt sie nichts.
- Jeder angemeldete Nutzer deines Home Assistant kann die Modelle laden, nicht nur Administratoren.
- Updates fassen den Ordner nicht an. In einer Sicherung von `/config` ist er enthalten.

## Entwickeln

In einer eigenen Python-Umgebung (venv) `pip install -r tests/requirements.txt`, dann `pytest`. Die Tests starten ein eigenes Home Assistant mit einem erfundenen Modell. Echte Hausmodelle, Adressen und Entity-IDs gehören nicht in dieses Repo.

## Rechte

Alle Rechte vorbehalten.
