<img src="custom_components/live_twin/brand/icon.png" width="96" height="96" alt="">

# HA Live Twin Core

Integration für Home Assistant. Sie liefert deine 3D-Hausmodelle an die Karte [HA Live Twin](https://github.com/korkfabrik/ha-live-twin) aus, aber nur an angemeldete Nutzer. Unter `/config/www` (`/local/`) könnte sie jeder herunterladen, der die Adresse kennt.

Ein Haus steckt hier nicht drin, die Modelle bringst du selbst mit. Die Karte läuft auch ohne diese Integration, dann ohne diesen Schutz.

## Grundsatz: Hausmodelle bleiben zu Hause

Ein 3D-Modell verrät Grundriss, Fenster, Türen und oft, wo Kameras und Schlösser sitzen. Lege es deshalb nicht in die Cloud, auch nicht in ein privates GitHub-Repo. Das ginge zwar, aber ein falscher Klick oder ein verlorenes Passwort macht den Plan öffentlich. Alle drei Wege unten bleiben im eigenen Netz, und die Integration schickt nichts ins Internet.

## Einrichten

1. Einstellungen, Marketplace, „Add from link“: die Adresse dieses Repos eintragen, Typ Integration. Installieren und Home Assistant neu starten.
2. Einstellungen, Geräte & Dienste, Integration hinzufügen: „HA Live Twin Core“. Den Ordner mit neuen Modellen kannst du gleich wählen (Weg 3) oder leer lassen.
3. Modelle auf einem der drei Wege einspielen.
4. In der Karte die Adressen ändern, dafür braucht sie Version 0.10.0 oder neuer:

```yaml
modell: /api/live_twin/eg.glb.gz      # vorher /local/haus/eg.glb.gz
```

5. Läuft alles, die alten Dateien unter `/config/www` löschen. Solange sie dort liegen, bleiben sie offen abrufbar.

## Drei Wege für neue Modelle

Erlaubt sind `.glb` und `.glb.gz`. Ein Modell heißt nach seiner Datei ohne Endung: `eg.glb` und `eg.glb.gz` sind beide das Modell `eg`, es zählt die neuere Datei. In der Karte darfst du beide Endungen schreiben.

### 1. Hochladen

Geräte & Dienste, HA Live Twin Core, Zahnrad, „Modell hochladen“. Das geht am Rechner und am Handy, bis 100 MB je Datei. Fehlen im neuen Modell Objekte, die deine YAML benutzt, fragt die Integration vorher nach. Heißt deine Datei anders als das Modell, etwa `eg_v48.glb`, wählst du darunter aus, welches Modell sie ersetzt. Das neue Modell gilt sofort.

### 2. Selbst pflegen

Dateien direkt in `/config/live_twin/` legen oder ersetzen, zum Beispiel über Samba. Den Ordner legst du an, falls es ihn noch nicht gibt. Auch das gilt sofort, geprüft wird hier nichts.

Liegen `eg.glb` und `eg.glb.gz` nebeneinander, entscheidet das Datum der Datei. Beim Kopieren bleibt oft das alte Datum erhalten, dann gilt weiter die andere. Welche Datei gerade gilt, siehst du beim Zahnrad, die verdeckte steht dort durchgestrichen. Hochladen und Aktualisieren gelten immer.

### 3. Von einer Netzwerkfreigabe holen

Dein Rechner legt neue Modelle auf einer Netzwerkfreigabe ab, Home Assistant holt sie dort.

1. Einstellungen, System, Speicher, Netzwerkspeicher hinzufügen. Als Verwendung „Freigabe“ oder „Medien“ wählen. Der Ordner erscheint dann unter `/share/NAME` oder `/media/NAME`. Leserechte genügen. Läuft Home Assistant als reiner Container, hängst du den Ordner selbst ein.
2. Den Ordner beim Einrichten der Integration auswählen oder später über das Zahnrad, „Netzwerkfreigabe einstellen“. Tiefer liegende Ordner tippst du als Pfad ein. Unterordner durchsucht die Integration nicht.
3. Alle fünf Minuten schaut sie nach. Unterscheidet sich ein Modell vom installierten, erscheint „Hausmodelle“ bei den Updates. Nach „Aktualisieren“ gilt es. Passt es dir nicht, überspringst du es.

Verglichen wird der Inhalt, nicht das Datum. Halb kopierte oder kaputte Dateien werden nicht angeboten, sie stehen im Attribut `unlesbar`. Ist die Freigabe weg, läuft das Haus mit den installierten Modellen weiter. Gelöscht wird nie etwas, auch wenn ein Modell von der Freigabe verschwindet.

Lädst du ein Modell zusätzlich von Hand hoch, bietet die Integration danach wieder das von der Freigabe an. Bleib je Modell am besten bei einem Weg.

Soll es ohne Nachfrage gehen, reicht eine Automation: Auslöser `update.hausmodelle` wechselt auf `on`, Aktion `update.install`. Mit der Bedingung `{{ not state_attr('update.hausmodelle', 'fehlende_namen') }}` wartet sie, wenn Namen fehlen.

## Offene Karten laden von selbst neu

Nach „Aktualisieren“ oder „Modell hochladen“ sagt die Integration allen offenen Karten Bescheid. Sie holen nur, was sich geändert hat, auch auf Tablets ohne Administratorrechte. Dafür brauchst du die Karte ab 0.28.0. Dateien, die du von Hand in den Ordner legst, meldet die Integration nicht: Ein Modell kommt dann beim nächsten Etagenwechsel, eine YAML beim Neuladen der Seite.

## Warnung, wenn Namen fehlen

Heißt ein Objekt im neuen Modell anders, reagiert die Lampe oder der Rollladen dazu in der Karte nicht mehr. Die Integration vergleicht deshalb vor jedem Hochladen und Aktualisieren das Modell mit deiner YAML und nennt dir die Namen, die verloren gehen. Im Update stehen sie unter den Neuerungen und im Attribut `fehlende_namen`. Übernehmen kannst du trotzdem.

- Die YAML muss dafür in `/config/live_twin/` oder auf der Freigabe liegen. Steht sie nur im Dashboard, kennt die Integration sie nicht. Bei mehreren Fassungen zählt die neueste.
- Gemeldet wird, was das bisherige Modell hatte und das neue nicht. Bei einer neuen YAML auch, was in keinem ihrer Modelle vorkommt.
- Dateien, die du selbst in den Ordner legst, vergleicht sie nicht.

## Die YAML gleich mitliefern

Liegt neben den Modellen eine YAML der Karte, holt die Integration sie auf Weg 3 mit. Der Dateiname ist frei, nur die Endung muss `.yaml` sein. Modelle und YAML erscheinen dann als ein Update. Die Datei darf auch von Hand in `/config/live_twin/` liegen. Im Dashboard steht nur noch (Karte ab 0.16.0):

```yaml
type: custom:ha-live-twin
datei: /api/live_twin/karte.yaml      # hier dein Dateiname
```

Die fertige Adresse zeigt dir das Zahnrad der Integration.

Zur Karte gehört eine Datei, wenn sie `etagen` enthält, oder den früheren Block `karte` mit `floors`. Andere YAML-Dateien im Ordner, etwa Automationen, lässt die Integration liegen. Liegen dort mehrere Fassungen der Karte, bietet sie alle an, es gilt die bei `datei` eingetragene.

Lässt sich die YAML nicht lesen, bleibt die bisherige. Den Grund mit Zeilennummer findest du im Protokoll und im Attribut `grund`. Ob jedes Feld stimmt, prüft erst die Karte. `!secret` und `!include` gehen nicht, damit keine anderen Dateien herauskommen. Lesen kann die YAML jeder angemeldete Nutzer, Passwörter gehören nicht hinein.

## Neues Modell ansehen

Ein neues Modell erscheint beim nächsten Laden der Karte. Der Browser fragt jedes Mal nach und überträgt es nur, wenn es sich geändert hat. Eine Versionsnummer wie `?v=3` brauchst du nicht mehr.

## Was sie tut und was nicht

- Sie liefert nur Modelle und die YAML der Karte direkt aus `/config/live_twin` aus, keine Unterordner und keine Verknüpfungen nach außen.
- Sie schreibt nur dorthin, und nur wenn du hochlädst oder aktualisierst. Die Freigabe liest sie nur.
- Hochladen und einstellen dürfen nur Administratoren. Ansehen kann die Modelle jeder angemeldete Nutzer.
- Ein Ordner unter `/config/www` geht als Freigabe nicht, weil er offen abrufbar wäre.
- Updates und das Entfernen der Integration lassen deine Modelle liegen. In einer Sicherung von `/config` sind sie enthalten.

## Wenn etwas nicht geht

| Meldung | Ursache |
|---|---|
| Karte: „Datei liegt nicht in /config/live_twin …“ | Name in der YAML und Modellname sind verschieden, oder die Integration ist nicht hinzugefügt |
| „Das ist kein vollständiges GLB-Modell“ | Datei abgebrochen, falsches Format (etwa `.gltf` oder `.zip`) |
| „Diesen Ordner gibt es nicht …“ | Netzwerkspeicher nicht verbunden oder Pfad vertippt |
| Neue YAML erscheint nicht als Update | Schreibfehler, Grund im Protokoll. Oder `etagen` fehlt, oder sie liegt in einem Unterordner |
| Neues Modell im Ordner, die Karte zeigt das alte | Zwei Fassungen, die andere hat das neuere Datum. Das Zahnrad zeigt, welche gilt |
| „Hausmodelle“ ist nicht verfügbar | Die Freigabe antwortet nicht, die Karte läuft weiter |

## Entwickeln

In einer eigenen Python-Umgebung (venv) `pip install -r tests/requirements.txt`, dann `pytest`. Die Tests starten ein eigenes Home Assistant mit erfundenen Modellen. Echte Hausmodelle, Adressen und Entity-IDs gehören nicht in dieses Repo.

Neue Version: Nummer in `manifest.json` erhöhen, Neuerungen in `NEU.md` schreiben, auf `main` pushen. Sind die Prüfungen grün, legt GitHub das Release an.

## Rechte

Alle Rechte vorbehalten.
