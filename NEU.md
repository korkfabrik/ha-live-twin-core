- Neu: Die YAML der Karte kommt zusammen mit den Modellen von der Netzwerkfreigabe. Leg sie dort als `karte.yaml` ab, beides erscheint als ein Update „Hausmodelle“
- Im Dashboard genügt dann `type: custom:ha-live-twin` und `datei: /api/live_twin/karte.yaml`. Braucht die Karte [HA Live Twin](https://github.com/korkfabrik/ha-live-twin) ab 0.16.0
- Eine YAML mit Schreibfehlern wird nicht übernommen. Den Grund mit Zeilennummer nennt das Protokoll

Nach dem Update Home Assistant neu starten. Bisherige Modelle und Einstellungen bleiben.
