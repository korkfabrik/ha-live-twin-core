"""Erfundene Modelle für die Tests."""

import json
import struct


def glb(inhalt="a", fuellung=0, namen=(), mehr=None):
    """Kleinstes gültiges GLB, der Inhalt unterscheidet die Fassungen."""
    j = json.dumps({"asset": {"version": "2.0", "generator": inhalt}, **({"nodes": [{"name": n} for n in namen]} if namen else {}), **(mehr or {})}).encode()
    j += b" " * (-len(j) % 4)
    b = bytes(i % 251 for i in range(fuellung - fuellung % 4))
    teil = struct.pack("<I4s", len(j), b"JSON") + j + (struct.pack("<I4s", len(b), b"BIN\0") + b if b else b"")
    return struct.pack("<4sII", b"glTF", 2, 12 + len(teil)) + teil


KARTE = b"""type: custom:ha-live-twin
etagen:
  - { id: eg, name: EG, modell: /api/live_twin/eg.glb }
symbole:
  - { etage: eg, entity: light.beispiel_flur, x: 1, y: 1.5, z: 2 }
"""
