#!/usr/bin/env python3
"""Strict validation of V3 station access diagnostics and static GeoJSON."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter, defaultdict
from pathlib import Path
from shapely.geometry import shape
from shapely.validation import explain_validity


def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument("--geojson",type=Path,default=Path("data/isochrones-pietons.geojson")); p.add_argument("--report",type=Path,default=Path("data/isochrones-v3-report.json")); p.add_argument("--stations",type=Path,default=Path("data/stations-rer-b-v3.geojson")); p.add_argument("--strict-mapped-access",action="store_true"); a=p.parse_args(argv)
    errors=[]; warnings=[]
    try: gj=json.loads(a.geojson.read_text(encoding="utf-8")); report=json.loads(a.report.read_text(encoding="utf-8")); stations=json.loads(a.stations.read_text(encoding="utf-8"))["features"]
    except Exception as e: print(f"ERREUR lecture JSON: {e}"); return 2
    expected={s["properties"]["id"]:s["properties"]["name"] for s in stations}
    if gj.get("type")!="FeatureCollection": errors.append("Racine GeoJSON != FeatureCollection")
    if gj.get("metadata",{}).get("overpass_used") is not False: errors.append("overpass_used doit être false")
    if gj.get("metadata",{}).get("external_runtime_api") is not False: errors.append("external_runtime_api doit être false")
    features=gj.get("features",[]); counts=Counter(); geoms=defaultdict(dict)
    for i,f in enumerate(features):
        props=f.get("properties",{}); sid=props.get("station_id"); minutes=props.get("minutes")
        if sid not in expected: errors.append(f"Feature {i}: station inconnue {sid!r}")
        if minutes not in {10,15}: errors.append(f"Feature {i}: minutes invalide")
        if props.get("band") != ("0-10" if minutes==10 else "10-15"): errors.append(f"Feature {i}: bande incohérente")
        try:
            geom=shape(f.get("geometry"));
            if geom.is_empty: errors.append(f"Feature {i}: géométrie vide")
            if not geom.is_valid: errors.append(f"Feature {i}: {explain_validity(geom)}")
            if geom.geom_type not in {"Polygon","MultiPolygon"}: errors.append(f"Feature {i}: type {geom.geom_type}")
            geoms[sid][minutes]=geom
        except Exception as e: errors.append(f"Feature {i}: géométrie illisible ({e})")
        counts[(sid,minutes)]+=1
    for sid,name in expected.items():
        for m in (10,15):
            if counts[(sid,m)]!=1: errors.append(f"{name}: {counts[(sid,m)]} feature(s) pour {m} min au lieu de 1")
        if 10 in geoms[sid] and 15 in geoms[sid]:
            cumulative=geoms[sid][10].union(geoms[sid][15])
            if cumulative.area <= geoms[sid][10].area: errors.append(f"{name}: la zone 15 min n'ajoute aucune surface")
    rmap={r.get("station"):r for r in report.get("stations",[])}
    for sid,name in expected.items():
        r=rmap.get(name)
        if not r: errors.append(f"{name}: absent du rapport"); continue
        if r.get("status")!="OK": errors.append(f"{name}: génération {r.get('status')}")
        if r.get("access_count",0)<1: errors.append(f"{name}: aucun accès réseau")
        if r.get("reachable_nodes_10",0)<20: errors.append(f"{name}: réseau 10 min trop faible")
        if r.get("reachable_nodes_15",0)<=r.get("reachable_nodes_10",0): errors.append(f"{name}: réseau 15 min non supérieur au réseau 10 min")
        snaps=[c.get("snap_distance_m",9999) for c in r.get("candidates",[])]
        if snaps and min(snaps)>120: errors.append(f"{name}: accès à plus de 120 m du réseau")
        if r.get("access_mode")=="station_centre_fallback":
            msg=f"{name}: accès OSM explicite absent; centre de gare utilisé"
            (errors if a.strict_mapped_access else warnings).append(msg)
    if len(features)!=2*len(expected): errors.append(f"Nombre de features {len(features)} != {2*len(expected)}")
    print(f"Validation V3: {len(expected)} gares, {len(features)} polygones, {len(warnings)} avertissement(s), {len(errors)} erreur(s)")
    for w in warnings: print("AVERTISSEMENT:",w)
    for e in errors: print("ERREUR:",e)
    return 1 if errors else 0
if __name__=="__main__": raise SystemExit(main())
