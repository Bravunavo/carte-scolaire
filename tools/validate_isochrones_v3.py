#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, math
from pathlib import Path
from shapely.geometry import shape

EXPECTED_IDS = {"robinson", "sceaux", "bourg-la-reine", "parc-de-sceaux", "la-croix-de-berny", "antony"}
EXPECTED_BANDS = {"0-10", "10-15"}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("path", nargs="?", type=Path, default=Path("data/isochrones-pietons.geojson")); a=ap.parse_args()
    obj=json.loads(a.path.read_text(encoding="utf-8")); fs=obj.get("features",[])
    errors=[]
    if obj.get("type")!="FeatureCollection": errors.append("type racine incorrect")
    if obj.get("metadata",{}).get("status")!="GENERATED": errors.append("metadata.status != GENERATED")
    if len(fs)!=12: errors.append(f"12 géométries attendues, {len(fs)} trouvées")
    pairs={}
    for i,f in enumerate(fs):
        p=f.get("properties",{}); sid=p.get("station_id"); band=p.get("band"); geom=shape(f.get("geometry"))
        if sid not in EXPECTED_IDS: errors.append(f"feature {i}: station_id inconnu {sid!r}")
        if band not in EXPECTED_BANDS: errors.append(f"feature {i}: bande inconnue {band!r}")
        if geom.is_empty or not geom.is_valid: errors.append(f"feature {i}: géométrie vide/invalide")
        if geom.geom_type not in {"Polygon","MultiPolygon"}: errors.append(f"feature {i}: {geom.geom_type}, polygone attendu")
        if not geom.bounds or geom.bounds[0] < 2.20 or geom.bounds[2] > 2.38 or geom.bounds[1] < 48.70 or geom.bounds[3] > 48.84:
            errors.append(f"feature {i}: bornes hors Sud 92 {geom.bounds}")
        if (sid,band) in pairs: errors.append(f"doublon {(sid,band)}")
        pairs[(sid,band)]=geom
    expected={(s,b) for s in EXPECTED_IDS for b in EXPECTED_BANDS}
    missing=expected-set(pairs)
    if missing: errors.append(f"couples manquants: {sorted(missing)}")
    for sid in EXPECTED_IDS:
        a10=pairs.get((sid,"0-10")); ring=pairs.get((sid,"10-15"))
        if a10 is not None and ring is not None:
            overlap=a10.intersection(ring).area
            if overlap > max(a10.area,1e-15)*0.01: errors.append(f"{sid}: chevauchement excessif entre bandes")
            if ring.area < a10.area*0.08: errors.append(f"{sid}: anneau 10-15 min anormalement petit")
    if errors:
        raise SystemExit("VALIDATION ÉCHOUÉE\n- " + "\n- ".join(errors))
    print("VALIDATION OK: 6 gares, 12 polygones, bandes 0-10 et 10-15 minutes")
if __name__=="__main__": main()
