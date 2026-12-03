#!/usr/bin/env python3
"""Generate static walking isochrones for six RER B stations.

The generator queries OpenStreetMap/Overpass for mapped station entrances, calls
Valhalla's pedestrian isochrone endpoint once per entrance, unions the results,
and writes cumulative 10/15-minute polygons plus a non-overlapping 10–15 minute
band. It never creates Euclidean circles.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

import requests
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

DEFAULT_OVERPASS = os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
DEFAULT_VALHALLA = os.getenv("VALHALLA_URL", "https://valhalla1.openstreetmap.de/isochrone")
USER_AGENT = "carte-scolaire-sud92-v2/2.0 (static isochrone builder)"


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_stations(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    features = data.get("features", [])
    if len(features) != 6:
        raise ValueError(f"Six gares attendues, {len(features)} trouvées dans {path}")
    ids = [f["properties"]["station_id"] for f in features]
    if len(set(ids)) != 6:
        raise ValueError("Les station_id doivent être uniques")
    return features


def overpass_query(lat: float, lon: float, radius: int) -> str:
    # 1) Entrées explicitement cartographiées comme accès de station.
    # 2) Nœuds d'entrée appartenant à une emprise railway=station ou
    #    building=train_station proche du centre de recherche.
    return f"""[out:json][timeout:60];
(
  node(around:{radius},{lat},{lon})[\"railway\"=\"subway_entrance\"];
  node(around:{radius},{lat},{lon})[\"public_transport\"=\"station_entrance\"];
  node(around:{radius},{lat},{lon})[\"entrance\"][\"railway\"];
  way(around:{min(radius, 250)},{lat},{lon})[\"railway\"=\"station\"]->.stationways;
  node(w.stationways)[\"entrance\"];
  way(around:{min(radius, 250)},{lat},{lon})[\"building\"=\"train_station\"]->.buildings;
  node(w.buildings)[\"entrance\"];
);
out body;"""


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = a
    lon2, lat2 = b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2-lat1), math.radians(lon2-lon1)
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 6371000 * 2 * math.asin(math.sqrt(h))


def dedupe_accesses(items: list[dict[str, Any]], center: tuple[float, float]) -> list[dict[str, Any]]:
    # Keep only plausible points inside the requested search radius, then merge
    # near-identical mapped entrances (< 4 m).
    items.sort(key=lambda x: haversine_m(center, (x["lon"], x["lat"])))
    kept: list[dict[str, Any]] = []
    for item in items:
        coord = (float(item["lon"]), float(item["lat"]))
        if any(haversine_m(coord, (x["lon"], x["lat"])) < 4 for x in kept):
            continue
        kept.append(item)
    return kept[:8]  # guard public service and avoid implausible station-wide fan-out


def find_accesses(session: requests.Session, station: dict[str, Any], url: str) -> tuple[list[dict[str, Any]], str]:
    lon, lat = map(float, station["geometry"]["coordinates"])
    radius = int(station["properties"].get("search_radius_m", 400))
    response = session.post(url, data={"data": overpass_query(lat, lon, radius)}, timeout=90)
    response.raise_for_status()
    elements = response.json().get("elements", [])
    accesses = [
        {
            "lat": float(e["lat"]),
            "lon": float(e["lon"]),
            "osm_type": e.get("type", "node"),
            "osm_id": e.get("id"),
            "tags": e.get("tags", {}),
        }
        for e in elements if "lat" in e and "lon" in e
    ]
    accesses = dedupe_accesses(accesses, (lon, lat))
    if accesses:
        return accesses, "osm_station_entrances"
    # Honest fallback: Valhalla snaps this station reference point to the
    # pedestrian graph. It is still network-based, but the exact access has not
    # been verified and is explicitly flagged in the output and UI.
    return [{"lat": lat, "lon": lon, "osm_type": None, "osm_id": None, "tags": {}}], "station_center_fallback_unverified"


def call_valhalla(session: requests.Session, origin: dict[str, Any], url: str) -> dict[int, Any]:
    payload = {
        "locations": [{"lat": origin["lat"], "lon": origin["lon"], "type": "break"}],
        "costing": "pedestrian",
        "contours": [{"time": 10}, {"time": 15}],
        "polygons": True,
        "denoise": 0.15,
        "generalize": 8,
        "show_locations": False,
    }
    response = session.post(url, json=payload, timeout=120)
    response.raise_for_status()
    data = response.json()
    contours: dict[int, Any] = {}
    for feature in data.get("features", []):
        raw = feature.get("properties", {}).get("contour")
        if raw is None:
            raw = feature.get("properties", {}).get("time")
        minute = int(round(float(raw))) if raw is not None else -1
        if minute in (10, 15):
            geom = shape(feature["geometry"])
            if geom.is_valid and not geom.is_empty:
                contours[minute] = geom
    if set(contours) != {10, 15}:
        raise RuntimeError(f"Réponse Valhalla incomplète: contours reçus {sorted(contours)}")
    return contours


def clean_polygon(geom: Any) -> Any:
    geom = geom.buffer(0)
    if geom.is_empty:
        raise RuntimeError("Géométrie vide après nettoyage")
    if geom.geom_type not in {"Polygon", "MultiPolygon"}:
        raise RuntimeError(f"Géométrie surfacique attendue, reçu {geom.geom_type}")
    return geom


def feature(station: dict[str, Any], geom: Any, **props: Any) -> dict[str, Any]:
    base = {
        "station_id": station["properties"]["station_id"],
        "station_name": station["properties"]["station_name"],
        "engine": "Valhalla pedestrian / OpenStreetMap",
    }
    base.update(props)
    return {"type": "Feature", "properties": base, "geometry": mapping(clean_polygon(geom))}


def build_station(session: requests.Session, station: dict[str, Any], overpass: str, valhalla: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    accesses, confidence = find_accesses(session, station, overpass)
    by_minute: dict[int, list[Any]] = {10: [], 15: []}
    for idx, origin in enumerate(accesses):
        contours = call_valhalla(session, origin, valhalla)
        for minute in (10, 15):
            by_minute[minute].append(contours[minute])
        if idx + 1 < len(accesses):
            time.sleep(1.0)
    p10 = clean_polygon(unary_union(by_minute[10]))
    p15 = clean_polygon(unary_union(by_minute[15]).union(p10))
    band = clean_polygon(p15.difference(p10))
    generated = utc_now()
    common = {
        "generated_at": generated,
        "access_count": len(accesses),
        "access_confidence": confidence,
        "access_osm_ids": [a["osm_id"] for a in accesses if a.get("osm_id")],
    }
    features = [
        feature(station, p10, kind="cumulative", minutes=10, value=600, band="0-10", display=True, **common),
        feature(station, p15, kind="cumulative", minutes=15, value=900, band="0-15", display=False, **common),
        feature(station, band, kind="band", minutes=15, value=900, band="10-15", display=True, **common),
    ]
    ledger = {
        "station_id": station["properties"]["station_id"],
        "station_name": station["properties"]["station_name"],
        "access_count": len(accesses),
        "access_confidence": confidence,
        "accesses": accesses,
        "areas_square_degrees": {"10": p10.area, "15": p15.area, "10-15": band.area},
    }
    return features, ledger


def generate(stations_path: Path, output_path: Path, report_path: Path, overpass: str, valhalla: str) -> None:
    stations = load_stations(stations_path)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    all_features: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    for station in stations:
        print(f"Calcul de {station['properties']['station_name']}…", flush=True)
        features, row = build_station(session, station, overpass, valhalla)
        all_features.extend(features)
        ledger.append(row)
    fallbacks = [r["station_name"] for r in ledger if "fallback" in r["access_confidence"]]
    now = utc_now()
    result = {
        "type": "FeatureCollection",
        "name": "Isochrones piétons statiques — six gares RER B",
        "metadata": {
            "status": "GENERATED",
            "generated_at": now,
            "method": "Shortest-path pedestrian network contours computed by Valhalla on OpenStreetMap; station-access polygons unioned; 10–15 minute band obtained by geometric difference.",
            "not_air_distance": True,
            "engine": "Valhalla public FOSSGIS service",
            "network": "OpenStreetMap pedestrian graph used by the service",
            "network_snapshot": "Unknown: public service does not expose its exact OSM extract date",
            "access_fallback_stations": fallbacks,
            "verification": "Automated topology and count checks only; no field survey or manual route comparison performed in this environment.",
            "licence": "OpenStreetMap data © contributors, ODbL",
            "expected_station_count": 6,
            "feature_count": len(all_features),
        },
        "features": all_features,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    report = {"generated_at": now, "stations": ledger, "warnings": {"access_fallback_stations": fallbacks}}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stations", type=Path, default=Path("data/stations-v2.json"))
    parser.add_argument("--output", type=Path, default=Path("data/isochrones-pietons.geojson"))
    parser.add_argument("--report", type=Path, default=Path("data/isochrones-generation-report.json"))
    parser.add_argument("--overpass", default=DEFAULT_OVERPASS)
    parser.add_argument("--valhalla", default=DEFAULT_VALHALLA)
    args = parser.parse_args()
    try:
        generate(args.stations, args.output, args.report, args.overpass, args.valhalla)
    except Exception as exc:
        print(f"ERREUR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
