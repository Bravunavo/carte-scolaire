#!/usr/bin/env python3
"""Generate static walking isochrones from a local OpenStreetMap extract.

No Overpass or routing web service is used. The input is a previously downloaded
.osm.pbf (preferred) or .osm/.xml file. The result is a same-origin GeoJSON file
for GitHub Pages.
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Sequence, Tuple

import networkx as nx
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiPoint, Point, mapping, shape
from shapely.ops import transform, unary_union
from shapely.validation import make_valid

WALKABLE_HIGHWAYS = {
    "footway", "pedestrian", "path", "steps", "living_street", "residential",
    "service", "track", "unclassified", "tertiary", "secondary", "primary",
    "road", "corridor",
}
FORBIDDEN_ACCESS = {"no", "private"}
ALLOW_FOOT = {"yes", "designated", "permissive", "destination", "official"}
WGS84_TO_L93 = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)
L93_TO_WGS84 = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def haversine_m(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    lon1, lat1 = a; lon2, lat2 = b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371008.8 * 2 * math.atan2(math.sqrt(h), math.sqrt(1 - h))


def tags_dict(tags) -> Dict[str, str]:
    return {str(k): str(v) for k, v in tags}


def is_walkable(tags: Mapping[str, str]) -> bool:
    highway = tags.get("highway", "")
    if highway not in WALKABLE_HIGHWAYS:
        return False
    if tags.get("area") == "yes":
        return False
    if tags.get("foot") in FORBIDDEN_ACCESS:
        return False
    if tags.get("access") in FORBIDDEN_ACCESS and tags.get("foot") not in ALLOW_FOOT:
        return False
    if tags.get("construction") or tags.get("proposed"):
        return False
    return True


def walking_speed(tags: Mapping[str, str], base: float) -> float:
    speed = base
    if tags.get("highway") == "steps": speed *= 0.62
    elif tags.get("highway") in {"path", "track"}: speed *= 0.88
    if tags.get("surface") in {"gravel", "fine_gravel", "unpaved", "ground", "dirt", "sand", "mud"}: speed *= 0.83
    if tags.get("smoothness") in {"bad", "very_bad", "horrible", "very_horrible", "impassable"}: speed *= 0.72
    return max(speed, 0.45)


def access_like(tags: Mapping[str, str]) -> bool:
    if tags.get("railway") in {"subway_entrance", "station", "halt"}: return True
    if tags.get("public_transport") in {"station", "stop_position", "platform"}: return True
    if tags.get("entrance") and (tags.get("railway") or tags.get("public_transport")): return True
    return False


@dataclass
class RawWay:
    osm_id: int
    nodes: List[int]
    tags: Dict[str, str]


class OsmData:
    def __init__(self):
        self.coords: Dict[int, Tuple[float, float]] = {}
        self.node_tags: Dict[int, Dict[str, str]] = {}
        self.ways: List[RawWay] = []


def read_osm_xml(path: Path, station_centres: Sequence[Tuple[float, float]]) -> OsmData:
    data = OsmData()
    context = ET.iterparse(path, events=("end",))
    for _, elem in context:
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag == "node":
            node_id = int(elem.attrib["id"])
            lon, lat = float(elem.attrib["lon"]), float(elem.attrib["lat"])
            data.coords[node_id] = (lon, lat)
            tags = {t.attrib["k"]: t.attrib["v"] for t in elem.findall("./tag")}
            if tags: data.node_tags[node_id] = tags
        elif tag == "way":
            tags = {t.attrib["k"]: t.attrib["v"] for t in elem.findall("./tag")}
            if is_walkable(tags):
                refs = [int(n.attrib["ref"]) for n in elem.findall("./nd")]
                if len(refs) >= 2: data.ways.append(RawWay(int(elem.attrib["id"]), refs, tags))
        if tag in {"node", "way"}:
            elem.clear()
    return data


def read_osm_pbf(path: Path, station_centres: Sequence[Tuple[float, float]]) -> OsmData:
    try:
        import osmium
    except ImportError as exc:
        raise SystemExit("Le paquet Python 'osmium' est requis pour lire un .osm.pbf") from exc

    data = OsmData(); needed = set()
    class Ways(osmium.SimpleHandler):
        def way(self, w):
            tags = tags_dict(w.tags)
            if is_walkable(tags):
                refs = [n.ref for n in w.nodes]
                if len(refs) >= 2:
                    data.ways.append(RawWay(w.id, refs, tags)); needed.update(refs)
    Ways().apply_file(str(path), locations=False)

    pad = 0.0045  # about 500 m, enough to identify mapped station access objects
    class Nodes(osmium.SimpleHandler):
        def node(self, n):
            if not n.location.valid(): return
            if n.id in needed:
                data.coords[n.id] = (n.location.lon, n.location.lat)
            tags = tags_dict(n.tags)
            if tags and access_like(tags):
                lon, lat = n.location.lon, n.location.lat
                if any(abs(lon-c[0]) <= pad and abs(lat-c[1]) <= pad for c in station_centres):
                    data.node_tags[n.id] = tags
                    data.coords[n.id] = (lon, lat)
    Nodes().apply_file(str(path), locations=True)
    return data


def build_graph(data: OsmData, base_speed: float) -> nx.DiGraph:
    graph = nx.DiGraph()
    for way in data.ways:
        speed = walking_speed(way.tags, base_speed)
        foot_oneway = way.tags.get("oneway:foot") in {"yes", "1", "true"}
        reverse = way.tags.get("oneway:foot") == "-1"
        for u, v in zip(way.nodes, way.nodes[1:]):
            if u not in data.coords or v not in data.coords: continue
            a, b = data.coords[u], data.coords[v]
            length = haversine_m(a, b)
            if length <= 0 or length > 1000: continue
            graph.add_node(u, lon=a[0], lat=a[1]); graph.add_node(v, lon=b[0], lat=b[1])
            attrs = {"length_m": length, "time_s": length / speed, "way_id": way.osm_id,
                     "highway": way.tags.get("highway"), "surface": way.tags.get("surface")}
            if reverse:
                graph.add_edge(v, u, **attrs)
            else:
                graph.add_edge(u, v, **attrs)
                if not foot_oneway: graph.add_edge(v, u, **attrs)
    return graph


def largest_component_nodes(graph: nx.DiGraph) -> set:
    if not graph: return set()
    return max(nx.weakly_connected_components(graph), key=len)


def nearest_nodes(graph: nx.DiGraph, component: set):
    ids = list(component)
    coords = [(graph.nodes[n]["lon"], graph.nodes[n]["lat"]) for n in ids]
    xy = [WGS84_TO_L93.transform(lon, lat) for lon, lat in coords]
    return ids, coords, cKDTree(xy)


def station_accesses(station: Mapping, data: OsmData, graph: nx.DiGraph,
                     component: set, node_ids: Sequence[int], tree: cKDTree,
                     max_snap_m: float) -> Tuple[List[int], dict]:
    centre = tuple(station["geometry"]["coordinates"])
    sname = station["properties"]["name"]
    candidates = []
    for nid, tags in data.node_tags.items():
        coord = data.coords.get(nid)
        if not coord: continue
        distance = haversine_m(centre, coord)
        if distance <= 230 and access_like(tags):
            candidates.append((nid, coord, tags, distance))

    # Prefer entrance objects; station/platform nodes are a secondary source.
    entrances = [c for c in candidates if c[2].get("railway") == "subway_entrance" or c[2].get("entrance")]
    chosen = entrances or candidates
    mode = "osm_mapped_entrances" if entrances else ("osm_station_objects" if candidates else "station_centre_fallback")
    if not chosen: chosen = [(None, centre, {"fallback": "station_centre"}, 0.0)]

    snapped, records = [], []
    for osm_id, coord, tags, centre_distance in chosen:
        x, y = WGS84_TO_L93.transform(*coord)
        snap_distance, idx = tree.query((x, y), k=1)
        node_id = int(node_ids[int(idx)])
        record = {
            "osm_node_id": osm_id, "input_coordinates": [round(coord[0], 7), round(coord[1], 7)],
            "centre_distance_m": round(float(centre_distance), 1), "snapped_network_node": node_id,
            "snap_distance_m": round(float(snap_distance), 1),
            "tags": {k: tags[k] for k in ("name", "ref", "entrance", "railway", "public_transport", "fallback") if k in tags},
        }
        records.append(record)
        if snap_distance <= max_snap_m and node_id in component: snapped.append(node_id)
    snapped = sorted(set(snapped))
    warnings = []
    if mode == "station_centre_fallback": warnings.append("Aucun accès OSM explicite trouvé; centre de gare accroché au réseau piéton.")
    if not snapped: warnings.append("Aucun accès ne respecte la distance maximale d'accrochage.")
    if any(r["snap_distance_m"] > 50 for r in records): warnings.append("Au moins un accès est à plus de 50 m du réseau piéton retenu.")
    return snapped, {"station": sname, "access_mode": mode, "access_count": len(snapped),
                     "candidates": records, "warnings": warnings}


def dijkstra(graph: nx.DiGraph, sources: Sequence[int], cutoff: float) -> Dict[int, float]:
    distances = {s: 0.0 for s in sources}; queue = [(0.0, s) for s in sources]; heapq.heapify(queue)
    while queue:
        distance, u = heapq.heappop(queue)
        if distance != distances.get(u) or distance > cutoff: continue
        for v, attrs in graph[u].items():
            nd = distance + attrs["time_s"]
            if nd <= cutoff and nd < distances.get(v, float("inf")):
                distances[v] = nd; heapq.heappush(queue, (nd, v))
    return distances


def reached_lines(graph: nx.DiGraph, distances: Mapping[int, float], threshold: float):
    lines = []
    for u, v, attrs in graph.edges(data=True):
        du = distances.get(u)
        if du is None or du > threshold: continue
        a = (graph.nodes[u]["lon"], graph.nodes[u]["lat"])
        b = (graph.nodes[v]["lon"], graph.nodes[v]["lat"])
        remain = threshold - du
        fraction = min(1.0, remain / attrs["time_s"]) if attrs["time_s"] else 1.0
        if fraction <= 0: continue
        ax, ay = WGS84_TO_L93.transform(*a); bx, by = WGS84_TO_L93.transform(*b)
        end = (ax + (bx-ax)*fraction, ay + (by-ay)*fraction)
        lines.append(LineString([(ax, ay), end]))
    return lines


def polygon_for(graph: nx.DiGraph, distances: Mapping[int, float], threshold: float,
                corridor_m: float, close_m: float):
    lines = reached_lines(graph, distances, threshold)
    if not lines: raise ValueError("Aucun segment de réseau atteint")
    metric = unary_union(lines).buffer(corridor_m, cap_style="round", join_style="round")
    if close_m > 0: metric = metric.buffer(close_m).buffer(-close_m)
    metric = make_valid(metric).simplify(4.0, preserve_topology=True)
    if metric.geom_type == "GeometryCollection":
        polys = [g for g in metric.geoms if g.geom_type in {"Polygon", "MultiPolygon"} and g.area >= 150]
        metric = unary_union(polys)
    return transform(L93_TO_WGS84.transform, metric), metric.area / 1_000_000


def feature(station: Mapping, geometry, minutes: int, band: str, area_km2: float, report: Mapping) -> dict:
    props = station["properties"]
    return {"type": "Feature", "properties": {
        "station_id": props["id"], "station": props["name"], "minutes": minutes,
        "band": band, "colour": "#2f8f5b" if minutes == 10 else "#d6a21c",
        "area_km2": round(area_km2, 3), "method": "local_osm_pedestrian_network",
        "walking_speed_m_s": report["walking_speed_m_s"], "access_mode": report["access_mode"],
        "access_count": report["access_count"], "generated_at": report["generated_at"],
    }, "geometry": mapping(geometry)}


def load_stations(path: Path) -> List[dict]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    stations = obj["features"]
    required = {"id", "name"}
    for s in stations:
        if s.get("geometry", {}).get("type") != "Point" or not required <= set(s.get("properties", {})):
            raise SystemExit("Fichier des gares invalide")
    return stations


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pbf", required=True, type=Path, help="Extrait local .osm.pbf ou .osm/.xml")
    parser.add_argument("--stations", type=Path, default=Path("data/stations-rer-b-v3.geojson"))
    parser.add_argument("--output", type=Path, default=Path("data/isochrones-pietons.geojson"))
    parser.add_argument("--report", type=Path, default=Path("data/isochrones-v3-report.json"))
    parser.add_argument("--speed", type=float, default=1.25, help="Vitesse de base en m/s")
    parser.add_argument("--max-snap", type=float, default=120.0)
    parser.add_argument("--corridor", type=float, default=32.0)
    parser.add_argument("--close", type=float, default=28.0)
    args = parser.parse_args(argv)
    if not args.pbf.exists(): raise SystemExit(f"Fichier OSM introuvable: {args.pbf}")

    stations = load_stations(args.stations)
    centres = [tuple(s["geometry"]["coordinates"]) for s in stations]
    suffix = args.pbf.name.lower()
    data = read_osm_pbf(args.pbf, centres) if suffix.endswith((".pbf", ".osm.pbf")) else read_osm_xml(args.pbf, centres)
    graph = build_graph(data, args.speed)
    if graph.number_of_nodes() < 100: raise SystemExit("Réseau piéton insuffisant (<100 nœuds)")
    component = largest_component_nodes(graph)
    if len(component) < 100: raise SystemExit("Composante piétonne principale insuffisante")
    node_ids, _, tree = nearest_nodes(graph, component)
    generated = utc_now(); features = []; station_reports = []

    for station in stations:
        sources, access_report = station_accesses(station, data, graph, component, node_ids, tree, args.max_snap)
        access_report.update({"generated_at": generated, "walking_speed_m_s": args.speed})
        if not sources:
            access_report["status"] = "ERROR"; station_reports.append(access_report); continue
        distances = dijkstra(graph, sources, 900.0)
        try:
            p10, a10 = polygon_for(graph, distances, 600.0, args.corridor, args.close)
            p15, a15 = polygon_for(graph, distances, 900.0, args.corridor, args.close)
            if not p10.within(p15.buffer(1e-10)):
                p15 = make_valid(p15.union(p10)); a15 = transform(WGS84_TO_L93.transform, p15).area / 1_000_000
            ring15 = make_valid(p15.difference(p10))
            features.append(feature(station, p10, 10, "0-10", a10, access_report))
            features.append(feature(station, ring15, 15, "10-15", max(0.0, a15-a10), access_report))
            access_report.update({"status": "OK", "reachable_nodes_10": sum(d <= 600 for d in distances.values()),
                                  "reachable_nodes_15": sum(d <= 900 for d in distances.values()),
                                  "area_10_km2": round(a10, 3), "area_15_cumulative_km2": round(a15, 3)})
        except Exception as exc:
            access_report.update({"status": "ERROR", "error": str(exc)})
        station_reports.append(access_report)

    root = {"type": "FeatureCollection", "name": "Isochrones piétons RER B — Sud 92 — V3",
            "metadata": {"status": "GENERATED" if len(features) == 2*len(stations) else "PARTIAL",
                         "generated_at": generated, "source_file": args.pbf.name,
                         "source": "OpenStreetMap local extract", "overpass_used": False,
                         "external_runtime_api": False, "walking_speed_m_s": args.speed,
                         "feature_count": len(features), "station_count": len(stations),
                         "bands": {"10": "0–10 minutes", "15": "10–15 minutes"}},
            "features": features}
    report = {"schema_version": 3, "status": root["metadata"]["status"], "generated_at": generated,
              "input": str(args.pbf), "overpass_used": False,
              "graph": {"nodes": graph.number_of_nodes(), "directed_edges": graph.number_of_edges(),
                        "main_component_nodes": len(component), "walkable_ways": len(data.ways)},
              "stations": station_reports}
    args.output.parent.mkdir(parents=True, exist_ok=True); args.report.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(root, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = len(features) == 2 * len(stations)
    print(f"V3: {len(features)} polygones, {len(stations)} gares, {graph.number_of_nodes()} nœuds, status={root['metadata']['status']}")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
