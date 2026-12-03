#!/usr/bin/env python3
"""Generate 10/15-minute pedestrian isochrones from a LOCAL OSM PBF.

No network request is made. The school application and its datasets are not read
or changed; only the requested output GeoJSON and generation report are written.
"""
from __future__ import annotations

import argparse
import datetime as dt
import heapq
import json
import math
import os
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Iterable

import osmium
from scipy.spatial import Delaunay, cKDTree
from shapely.geometry import MultiPoint, Point, Polygon, mapping
from shapely.ops import transform, unary_union
from shapely.validation import make_valid

DEFAULT_PBF = Path("osm/sud92-rer-b.osm.pbf")
DEFAULT_STATIONS = Path("data/stations-rer-b-v3.geojson")
DEFAULT_OUTPUT = Path("data/isochrones-pietons.geojson")
DEFAULT_REPORT = Path("data/isochrones-generation-report-v3.json")
EXPECTED_STATIONS = 6
CUTS = (600, 900)
MAX_SNAP_METERS = 180.0
ENTRANCE_RADIUS_METERS = 350.0

# Highways that are not pedestrian network candidates.
EXCLUDED_HIGHWAYS = {
    "motorway", "motorway_link", "trunk", "trunk_link", "raceway",
    "construction", "proposed", "abandoned", "platform", "bus_guideway",
}
UNPAVED = {"unpaved", "gravel", "fine_gravel", "ground", "dirt", "earth", "mud", "sand", "grass"}


def local_projection(lon0: float, lat0: float):
    coslat = math.cos(math.radians(lat0))
    def fwd(lon: float, lat: float, z=None):
        return ((lon - lon0) * 111_320.0 * coslat, (lat - lat0) * 110_540.0)
    def inv(x: float, y: float, z=None):
        return (lon0 + x / (111_320.0 * coslat), lat0 + y / 110_540.0)
    return fwd, inv


def walkable(tags) -> bool:
    highway = tags.get("highway")
    if not highway or highway in EXCLUDED_HIGHWAYS:
        return False
    if tags.get("area") == "yes":
        return False
    foot = tags.get("foot")
    access = tags.get("access")
    if foot in {"no", "private"}:
        return False
    if access in {"private", "no"} and foot not in {"yes", "designated", "permissive", "destination"}:
        return False
    return True


def edge_speed(tags) -> float:
    highway = tags.get("highway", "")
    speed = 1.35  # m/s, ordinary urban walking speed
    if highway == "steps":
        speed = 0.72
    elif highway in {"path", "track"}:
        speed = 1.15
    elif highway in {"primary", "secondary"} and tags.get("sidewalk") in {"no", "none"}:
        speed = 1.05
    if tags.get("surface") in UNPAVED:
        speed *= 0.80
    if tags.get("lit") == "no":
        speed *= 0.97
    return max(speed, 0.55)


class PedestrianGraph(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.coords: dict[int, tuple[float, float]] = {}
        self.adj: dict[int, list[tuple[int, float]]] = defaultdict(list)
        self.edges: list[tuple[int, int]] = []
        self.entrances: list[dict] = []
        self.ways_seen = 0
        self.ways_kept = 0

    def node(self, n):
        tags = n.tags
        railway = tags.get("railway")
        public_transport = tags.get("public_transport")
        if railway in {"subway_entrance", "train_station_entrance", "station", "halt"} or public_transport in {"station", "stop_position"}:
            if n.location.valid():
                self.entrances.append({
                    "osm_id": int(n.id), "lon": float(n.location.lon), "lat": float(n.location.lat),
                    "name": tags.get("name", ""), "kind": railway or public_transport,
                })

    def way(self, w):
        self.ways_seen += 1
        if not walkable(w.tags):
            return
        nodes = []
        for n in w.nodes:
            if n.location.valid():
                nid = int(n.ref)
                self.coords[nid] = (float(n.location.lon), float(n.location.lat))
                nodes.append(nid)
        if len(nodes) < 2:
            return
        self.ways_kept += 1
        speed = edge_speed(w.tags)
        one_way_foot = w.tags.get("oneway:foot") in {"yes", "1", "true"}
        reverse_foot = w.tags.get("oneway:foot") == "-1"
        for a, b in zip(nodes, nodes[1:]):
            lon1, lat1 = self.coords[a]; lon2, lat2 = self.coords[b]
            mx = (lon2 - lon1) * 111_320.0 * math.cos(math.radians((lat1 + lat2) / 2))
            my = (lat2 - lat1) * 110_540.0
            seconds = math.hypot(mx, my) / speed
            if seconds <= 0 or seconds > 1800:
                continue
            if reverse_foot:
                self.adj[b].append((a, seconds))
            else:
                self.adj[a].append((b, seconds))
                if not one_way_foot:
                    self.adj[b].append((a, seconds))
            self.edges.append((a, b))


def read_graph(pbf: Path) -> PedestrianGraph:
    if not pbf.is_file():
        raise FileNotFoundError(f"Extrait local introuvable: {pbf}")
    if pbf.stat().st_size < 100_000:
        raise RuntimeError(f"Extrait local anormalement petit ({pbf.stat().st_size} octets): {pbf}")
    g = PedestrianGraph()
    g.apply_file(str(pbf), locations=True, idx="flex_mem")
    if len(g.coords) < 1_000 or len(g.edges) < 1_000:
        raise RuntimeError(f"Réseau piéton insuffisant: {len(g.coords)} nœuds, {len(g.edges)} segments")
    return g


def load_stations(path: Path) -> list[dict]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    stations = []
    for f in obj.get("features", []):
        if f.get("geometry", {}).get("type") != "Point":
            continue
        lon, lat = f["geometry"]["coordinates"]
        p = f.get("properties", {})
        stations.append({"id": p["id"], "name": p["name"], "lon": float(lon), "lat": float(lat)})
    if len(stations) != EXPECTED_STATIONS or len({s["id"] for s in stations}) != EXPECTED_STATIONS:
        raise RuntimeError(f"Il faut exactement {EXPECTED_STATIONS} gares distinctes; trouvé: {len(stations)}")
    return stations


def multi_source_dijkstra(adj, sources: Iterable[int], cutoff: float) -> dict[int, float]:
    dist = {}
    q = []
    for s in set(sources):
        dist[s] = 0.0
        heapq.heappush(q, (0.0, s))
    while q:
        d, u = heapq.heappop(q)
        if d != dist.get(u) or d > cutoff:
            continue
        for v, w in adj.get(u, ()):
            nd = d + w
            if nd <= cutoff and nd < dist.get(v, float("inf")):
                dist[v] = nd
                heapq.heappush(q, (nd, v))
    return dist


def nearest_graph_nodes(g: PedestrianGraph, station: dict, fwd, ids, tree) -> tuple[list[int], list[dict], float]:
    sx, sy = fwd(station["lon"], station["lat"])
    usable = []
    evidence = []
    for ent in g.entrances:
        ex, ey = fwd(ent["lon"], ent["lat"])
        station_distance = math.hypot(ex - sx, ey - sy)
        if station_distance > ENTRANCE_RADIUS_METERS:
            continue
        snap_d, idx = tree.query((ex, ey), k=1)
        if snap_d <= 90.0:
            nid = ids[int(idx)]
            usable.append(nid)
            evidence.append({**ent, "station_distance_m": round(station_distance, 1), "network_snap_m": round(float(snap_d), 1), "network_node": nid})
    if usable:
        return sorted(set(usable)), evidence, max(e["network_snap_m"] for e in evidence)
    snap_d, idx = tree.query((sx, sy), k=1)
    if snap_d > MAX_SNAP_METERS:
        raise RuntimeError(f"{station['name']}: réseau piéton le plus proche à {snap_d:.1f} m (> {MAX_SNAP_METERS:.0f} m)")
    nid = ids[int(idx)]
    return [nid], [{"kind": "station-centre", "network_node": nid, "network_snap_m": round(float(snap_d), 1)}], float(snap_d)


def alpha_polygon(points_xy: list[tuple[float, float]]):
    if len(points_xy) < 4:
        return MultiPoint(points_xy).convex_hull.buffer(35)
    # Deduplicate rounded projected coordinates before Delaunay.
    pts = list(dict.fromkeys((round(x, 2), round(y, 2)) for x, y in points_xy))
    if len(pts) < 4:
        return MultiPoint(pts).convex_hull.buffer(35)
    tri = Delaunay(pts)
    polygons = []
    max_circumradius = 260.0
    for ia, ib, ic in tri.simplices:
        a, b, c = pts[ia], pts[ib], pts[ic]
        ab = math.dist(a, b); bc = math.dist(b, c); ca = math.dist(c, a)
        area2 = abs((b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]))
        if area2 < 1e-6:
            continue
        circumradius = ab * bc * ca / (2.0 * area2)
        if circumradius <= max_circumradius:
            polygons.append(Polygon((a, b, c)))
    if not polygons:
        return MultiPoint(pts).convex_hull.buffer(35)
    geom = unary_union(polygons).buffer(22).buffer(-12)
    return make_valid(geom)


def polygonal(geom):
    """Keep only polygon components after validity repairs/differences."""
    geom = make_valid(geom)
    if geom.geom_type in {"Polygon", "MultiPolygon"}:
        return geom
    if hasattr(geom, "geoms"):
        polys = [p for p in geom.geoms if p.geom_type in {"Polygon", "MultiPolygon"}]
        if polys:
            return make_valid(unary_union(polys))
    return Polygon()


def polygon_for(dist: dict[int, float], cutoff: int, g: PedestrianGraph, fwd):
    reachable = {nid for nid, seconds in dist.items() if seconds <= cutoff}
    xy = [fwd(*g.coords[nid]) for nid in reachable if nid in g.coords]
    if len(xy) < 80:
        raise RuntimeError(f"Isochrone {cutoff}s trop pauvre: {len(xy)} nœuds")
    geom = alpha_polygon(xy)
    if geom.is_empty:
        raise RuntimeError(f"Isochrone {cutoff}s vide")
    return polygonal(geom), len(reachable)


def atomic_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        raise


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbf", type=Path, default=DEFAULT_PBF)
    ap.add_argument("--stations", type=Path, default=DEFAULT_STATIONS)
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = ap.parse_args()

    stations = load_stations(args.stations)
    lon0 = sum(s["lon"] for s in stations) / len(stations)
    lat0 = sum(s["lat"] for s in stations) / len(stations)
    fwd, inv = local_projection(lon0, lat0)
    graph = read_graph(args.pbf)
    ids = list(graph.coords)
    tree = cKDTree([fwd(*graph.coords[nid]) for nid in ids])

    features = []
    station_reports = []
    for st in stations:
        sources, access_evidence, max_snap = nearest_graph_nodes(graph, st, fwd, ids, tree)
        dist = multi_source_dijkstra(graph.adj, sources, max(CUTS))
        p600m, n600 = polygon_for(dist, 600, graph, fwd)
        p900m, n900 = polygon_for(dist, 900, graph, fwd)
        # Projected geometries are converted back to WGS84 only after set operations.
        p600m = polygonal(p600m)
        p900m = polygonal(p900m)
        ringm = polygonal(p900m.difference(p600m))
        if ringm.is_empty or p900m.area <= p600m.area * 1.04:
            raise RuntimeError(f"{st['name']}: la zone 15 min n'étend pas suffisamment la zone 10 min")
        p600 = transform(inv, p600m)
        ring = transform(inv, ringm)
        common = {
            "station_id": st["id"], "station_name": st["name"], "mode": "foot",
            "source": "OpenStreetMap local PBF", "generator": "generate_isochrones_v3.py",
        }
        features.append({"type": "Feature", "properties": {**common, "band": "0-10", "min_seconds": 0, "max_seconds": 600}, "geometry": mapping(p600)})
        features.append({"type": "Feature", "properties": {**common, "band": "10-15", "min_seconds": 600, "max_seconds": 900}, "geometry": mapping(ring)})
        station_reports.append({
            "station_id": st["id"], "station_name": st["name"], "source_nodes": sources,
            "access_evidence": access_evidence, "maximum_snap_m": round(max_snap, 1),
            "reachable_nodes_600s": n600, "reachable_nodes_900s": n900,
        })
        print(f"{st['name']}: {n600} nœuds à 10 min; {n900} à 15 min; {len(sources)} accès")

    generated = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    collection = {
        "type": "FeatureCollection",
        "name": "Isochrones piétons RER B — Sud 92",
        "metadata": {
            "status": "GENERATED", "generated_at": generated, "feature_count": len(features),
            "station_count": len(stations), "bands_seconds": list(CUTS), "pbf": args.pbf.as_posix(),
            "offline_generation": True,
        },
        "features": features,
    }
    report = {
        "status": "GENERATED", "generated_at": generated, "pbf": args.pbf.as_posix(),
        "pbf_bytes": args.pbf.stat().st_size, "graph_nodes": len(graph.coords),
        "graph_edges": len(graph.edges), "ways_seen": graph.ways_seen, "ways_kept": graph.ways_kept,
        "stations": station_reports,
    }
    atomic_json(args.output, collection)
    atomic_json(args.report, report)
    print(f"OK: {len(features)} géométries écrites dans {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
