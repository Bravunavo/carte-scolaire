#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from shapely.geometry import shape

EXPECTED = {"robinson", "sceaux", "bourg-la-reine", "parc-de-sceaux", "la-croix-de-berny", "antony"}

def main() -> int:
    p=argparse.ArgumentParser(); p.add_argument("path", nargs="?", type=Path, default=Path("data/isochrones-pietons.geojson")); a=p.parse_args()
    data=json.loads(a.path.read_text(encoding="utf-8"))
    if data.get("metadata",{}).get("status") != "GENERATED": raise ValueError("Fichier non généré")
    feats=data.get("features",[])
    if len(feats) != 18: raise ValueError(f"18 géométries attendues, {len(feats)} reçues")
    ids={f.get("properties",{}).get("station_id") for f in feats}
    if ids != EXPECTED: raise ValueError(f"Gares inattendues: {ids ^ EXPECTED}")
    for sid in EXPECTED:
        rows=[f for f in feats if f["properties"]["station_id"]==sid]
        keys={(f["properties"]["kind"], f["properties"]["band"]) for f in rows}
        if keys != {("cumulative","0-10"),("cumulative","0-15"),("band","10-15")}: raise ValueError(f"Jeu incomplet pour {sid}: {keys}")
        geoms={f["properties"]["band"]:shape(f["geometry"]) for f in rows}
        for k,g in geoms.items():
            if g.is_empty or not g.is_valid or g.geom_type not in {"Polygon","MultiPolygon"}: raise ValueError(f"Géométrie invalide {sid}/{k}")
        if not geoms["0-10"].within(geoms["0-15"].buffer(1e-10)): raise ValueError(f"Le 10 min n'est pas inclus dans le 15 min pour {sid}")
        if geoms["0-10"].intersection(geoms["10-15"]).area > 1e-9: raise ValueError(f"Bandes chevauchantes pour {sid}")
    if data["metadata"].get("not_air_distance") is not True: raise ValueError("Méthode réseau non attestée dans les métadonnées")
    print("OK: 6 gares, 18 géométries réseau valides, bandes non chevauchantes.")
    return 0

if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception as exc: print(f"ERREUR: {exc}", file=sys.stderr); raise SystemExit(1)
