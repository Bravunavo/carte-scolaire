#!/usr/bin/env python3
"""Génère les isochrones piétons réels des six gares RER B de la carte.

Principes de sécurité :
- plusieurs serveurs Overpass et Valhalla, avec rotation et backoff ;
- aucune géométrie de secours artificielle (aucun cercle) ;
- données OSM et réponse de routage validées avant publication ;
- écriture atomique : le GeoJSON existant n'est remplacé qu'après succès complet.

Dépendances : requests, shapely
Usage normal : python tools/generate_isochrones.py
Test réseau seul : python tools/generate_isochrones.py --check-only
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import sys
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence, Tuple

import requests
from requests import Response, Session
from shapely.geometry import GeometryCollection, MultiPolygon, Point, Polygon, mapping, shape
from shapely.ops import unary_union


USER_AGENT = os.getenv(
    "ISOCHRONES_USER_AGENT",
    "carte-scolaire-sud92/2.1 (GitHub Actions; contact: repository owner)",
)

DEFAULT_OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.nchc.org.tw/api/interpreter",
)
DEFAULT_VALHALLA_ENDPOINTS = (
    "https://valhalla1.openstreetmap.de",
    "https://valhalla.openstreetmap.de",
)

RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
CONTOURS = (10, 15)
MAX_ACCESSES_PER_STATION = int(os.getenv("MAX_ACCESSES_PER_STATION", "4"))


@dataclass(frozen=True)
class Station:
    station_id: str
    name: str
    lat: float
    lon: float
    aliases: Tuple[str, ...] = ()


# Les coordonnées servent uniquement d'ancrage à la requête OSM. Les points publiés
# viennent d'Overpass, puis les polygones viennent du réseau piéton Valhalla/OSM.
STATIONS: Tuple[Station, ...] = (
    Station("robinson", "Robinson", 48.78028, 2.28111),
    Station("sceaux", "Sceaux", 48.781471, 2.297143),
    Station("bourg-la-reine", "Bourg-la-Reine", 48.78028, 2.31250),
    Station("parc-de-sceaux", "Parc de Sceaux", 48.77056, 2.31028),
    Station(
        "la-croix-de-berny",
        "La Croix de Berny",
        48.76250,
        2.30472,
        aliases=("Croix de Berny",),
    ),
    Station("antony", "Antony", 48.75437778, 2.300716667),
)


class GenerationError(RuntimeError):
    """Erreur contrôlée empêchant la publication du GeoJSON."""


class EndpointError(GenerationError):
    """Tous les serveurs d'un service ont échoué."""


class JsonLogger:
    """Journal lisible dans GitHub Actions, sans dépendance supplémentaire."""

    def __init__(self) -> None:
        self.events: List[Dict[str, Any]] = []

    def log(self, event: str, **details: Any) -> None:
        row = {
            "time": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **details,
        }
        self.events.append(row)
        printable = " ".join(f"{key}={value!r}" for key, value in details.items())
        print(f"[{event}] {printable}", flush=True)


LOGGER = JsonLogger()


def _csv_env(name: str, defaults: Sequence[str]) -> List[str]:
    raw = os.getenv(name, "")
    values = [part.strip().rstrip("/") for part in raw.split(",") if part.strip()]
    return values or [value.rstrip("/") for value in defaults]


def _normalise(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
    return value


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _retry_after(response: Optional[Response], attempt: int) -> float:
    if response is not None:
        value = response.headers.get("Retry-After")
        if value:
            try:
                return min(30.0, max(1.0, float(value)))
            except ValueError:
                pass
    # Backoff exponentiel, avec une petite gigue pour éviter que plusieurs jobs
    # GitHub réessaient exactement au même instant.
    return min(20.0, 2.0 ** attempt) + random.uniform(0.0, 0.75)


def _response_json(response: Response, service: str) -> Dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        sample = response.text[:180].replace("\n", " ")
        raise GenerationError(f"{service}: réponse non JSON ({sample!r})") from exc
    if not isinstance(data, dict):
        raise GenerationError(f"{service}: réponse JSON inattendue ({type(data).__name__})")
    return data


class RotatingJsonClient:
    """Client HTTP avec rotation des serveurs et tentatives espacées."""

    def __init__(
        self,
        service: str,
        endpoints: Sequence[str],
        rounds: int,
        connect_timeout: float,
        read_timeout: float,
        session: Optional[Session] = None,
    ) -> None:
        if not endpoints:
            raise ValueError(f"Aucun serveur configuré pour {service}")
        self.service = service
        self.endpoints = list(dict.fromkeys(endpoint.rstrip("/") for endpoint in endpoints))
        self.rounds = max(1, rounds)
        self.timeout = (connect_timeout, read_timeout)
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        self.successful_endpoint: Optional[str] = None

    def _promote(self, endpoint: str) -> None:
        self.successful_endpoint = endpoint
        if self.endpoints[0] != endpoint:
            self.endpoints.remove(endpoint)
            self.endpoints.insert(0, endpoint)

    def request(
        self,
        *,
        method: str,
        path: str = "",
        data: Optional[Mapping[str, Any]] = None,
        json_body: Optional[Mapping[str, Any]] = None,
        validator=None,
    ) -> Tuple[Dict[str, Any], str]:
        errors: List[str] = []
        attempt = 0
        for round_index in range(self.rounds):
            # Copie : _promote peut réordonner la liste après un succès.
            for endpoint in list(self.endpoints):
                attempt += 1
                url = f"{endpoint}{path}"
                response: Optional[Response] = None
                try:
                    LOGGER.log(
                        "http_attempt",
                        service=self.service,
                        endpoint=endpoint,
                        round=round_index + 1,
                        attempt=attempt,
                    )
                    response = self.session.request(
                        method,
                        url,
                        data=data,
                        json=json_body,
                        timeout=self.timeout,
                    )
                    if response.status_code in RETRYABLE_STATUS:
                        raise requests.HTTPError(
                            f"HTTP {response.status_code} (réponse temporaire)",
                            response=response,
                        )
                    response.raise_for_status()
                    payload = _response_json(response, self.service)
                    if validator is not None:
                        validator(payload)
                    self._promote(endpoint)
                    LOGGER.log(
                        "http_success",
                        service=self.service,
                        endpoint=endpoint,
                        status=response.status_code,
                    )
                    return payload, endpoint
                except (requests.RequestException, GenerationError) as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    message = f"{endpoint}: {type(exc).__name__}: {exc}"
                    errors.append(message)
                    LOGGER.log(
                        "http_failure",
                        service=self.service,
                        endpoint=endpoint,
                        status=status,
                        error=str(exc)[:300],
                    )
                    # Une erreur 4xx non temporaire peut être propre à ce serveur ;
                    # on essaie tout de même le serveur suivant, sans attendre.
                    if status is None or status in RETRYABLE_STATUS:
                        is_last = round_index == self.rounds - 1 and endpoint == self.endpoints[-1]
                        if not is_last:
                            time.sleep(_retry_after(response, round_index + 1))
        joined = " | ".join(errors[-8:])
        raise EndpointError(f"{self.service}: aucun serveur disponible. {joined}")


class OverpassClient:
    def __init__(self, session: Optional[Session] = None) -> None:
        self.http = RotatingJsonClient(
            "Overpass",
            _csv_env("OVERPASS_ENDPOINTS", DEFAULT_OVERPASS_ENDPOINTS),
            rounds=int(os.getenv("OVERPASS_RETRY_ROUNDS", "2")),
            connect_timeout=float(os.getenv("OVERPASS_CONNECT_TIMEOUT", "10")),
            read_timeout=float(os.getenv("OVERPASS_READ_TIMEOUT", "75")),
            session=session,
        )

    @property
    def endpoint(self) -> Optional[str]:
        return self.http.successful_endpoint

    @staticmethod
    def _validate(payload: Mapping[str, Any]) -> None:
        remark = str(payload.get("remark", ""))
        if "error" in remark.lower() or "timed out" in remark.lower():
            raise GenerationError(f"Overpass: {remark}")
        if not isinstance(payload.get("elements"), list):
            raise GenerationError("Overpass: champ 'elements' absent")

    def station_elements(self, station: Station) -> Tuple[List[Dict[str, Any]], str]:
        query = f"""
[out:json][timeout:45];
(
  nwr(around:700,{station.lat:.8f},{station.lon:.8f})[\"railway\"=\"station\"];
  nwr(around:700,{station.lat:.8f},{station.lon:.8f})[\"public_transport\"=\"station\"];
  node(around:450,{station.lat:.8f},{station.lon:.8f})[\"railway\"=\"subway_entrance\"];
  node(around:450,{station.lat:.8f},{station.lon:.8f})[\"entrance\"][\"public_transport\"];
);
out center tags;
""".strip()
        payload, endpoint = self.http.request(
            method="POST",
            data={"data": query},
            validator=self._validate,
        )
        return payload["elements"], endpoint


def _element_point(element: Mapping[str, Any]) -> Optional[Tuple[float, float]]:
    try:
        if "lat" in element and "lon" in element:
            return float(element["lat"]), float(element["lon"])
        center = element.get("center")
        if isinstance(center, Mapping) and "lat" in center and "lon" in center:
            return float(center["lat"]), float(center["lon"])
    except (TypeError, ValueError):
        return None
    return None


def _osm_ref(element: Mapping[str, Any]) -> str:
    return f"{element.get('type', 'element')}/{element.get('id', 'unknown')}"


def choose_accesses(
    station: Station, elements: Sequence[Mapping[str, Any]]
) -> Tuple[List[Dict[str, Any]], str, List[str]]:
    """Choisit des accès OSM réels ; sinon le point de la gare OSM réelle.

    Aucun point géométrique inventé n'est renvoyé. L'ancrage statique de STATIONS
    sert seulement à sélectionner la bonne gare et à mesurer la proximité.
    """

    targets = {_normalise(station.name), *(_normalise(alias) for alias in station.aliases)}
    entrances: List[Dict[str, Any]] = []
    named_stations: List[Dict[str, Any]] = []
    nearby_stations: List[Dict[str, Any]] = []

    for raw in elements:
        point = _element_point(raw)
        if point is None:
            continue
        lat, lon = point
        distance = _haversine_m(station.lat, station.lon, lat, lon)
        tags = raw.get("tags") if isinstance(raw.get("tags"), Mapping) else {}
        railway = str(tags.get("railway", ""))
        public_transport = str(tags.get("public_transport", ""))
        name = _normalise(str(tags.get("name", "")))
        record = {
            "lat": lat,
            "lon": lon,
            "osm": _osm_ref(raw),
            "distance_to_anchor_m": round(distance, 1),
            "name": tags.get("name"),
        }

        if railway == "subway_entrance" and distance <= 450:
            entrances.append(record)
            continue

        is_station = railway == "station" or public_transport == "station"
        if not is_station:
            continue
        nearby_stations.append(record)
        if name and any(target == name or target in name or name in target for target in targets):
            named_stations.append(record)

    # Les accès sont triés pour rendre le résultat déterministe. On limite leur
    # nombre afin de ne pas surcharger les services publics.
    entrances.sort(key=lambda item: (item["distance_to_anchor_m"], item["osm"]))
    if entrances:
        selected = entrances[:MAX_ACCESSES_PER_STATION]
        return selected, "osm_subway_entrance", [item["osm"] for item in selected]

    candidates = named_stations or nearby_stations
    candidates.sort(key=lambda item: (item["distance_to_anchor_m"], item["osm"]))
    if candidates and candidates[0]["distance_to_anchor_m"] <= 700:
        # Repli strict : point central d'un objet gare réellement renvoyé par OSM.
        # Ce n'est pas un cercle ni une coordonnée synthétique ; le routeur accroche
        # ensuite ce point au réseau piéton. Le rapport le signale explicitement.
        selected = [candidates[0]]
        return selected, "osm_station_feature_no_mapped_entrance", [selected[0]["osm"]]

    raise GenerationError(
        f"{station.name}: aucun accès ni objet gare OSM réel trouvé ; génération arrêtée"
    )


class ValhallaClient:
    def __init__(self, session: Optional[Session] = None) -> None:
        self.http = RotatingJsonClient(
            "Valhalla",
            _csv_env("VALHALLA_ENDPOINTS", DEFAULT_VALHALLA_ENDPOINTS),
            rounds=int(os.getenv("VALHALLA_RETRY_ROUNDS", "2")),
            connect_timeout=float(os.getenv("VALHALLA_CONNECT_TIMEOUT", "10")),
            read_timeout=float(os.getenv("VALHALLA_READ_TIMEOUT", "75")),
            session=session,
        )
        self.cache: Dict[Tuple[float, float], Tuple[Dict[int, Any], str]] = {}

    @property
    def endpoint(self) -> Optional[str]:
        return self.http.successful_endpoint

    @staticmethod
    def _parse(payload: Mapping[str, Any]) -> Dict[int, Any]:
        if payload.get("type") != "FeatureCollection" or not isinstance(
            payload.get("features"), list
        ):
            message = payload.get("error") or payload.get("error_code") or "format inattendu"
            raise GenerationError(f"Valhalla: réponse isochrone invalide ({message})")
        contours: Dict[int, Any] = {}
        for feature in payload["features"]:
            if not isinstance(feature, Mapping):
                continue
            properties = feature.get("properties")
            geometry = feature.get("geometry")
            if not isinstance(properties, Mapping) or not isinstance(geometry, Mapping):
                continue
            try:
                minutes = int(round(float(properties.get("contour"))))
            except (TypeError, ValueError):
                continue
            if minutes not in CONTOURS:
                continue
            candidate = shape(geometry)
            if candidate.is_empty or candidate.geom_type not in {"Polygon", "MultiPolygon"}:
                continue
            contours[minutes] = candidate
        missing = [minutes for minutes in CONTOURS if minutes not in contours]
        if missing:
            raise GenerationError(f"Valhalla: contours manquants {missing}")
        return contours

    def isochrones(self, lat: float, lon: float) -> Tuple[Dict[int, Any], str]:
        key = (round(lat, 7), round(lon, 7))
        if key in self.cache:
            return self.cache[key]
        body = {
            "locations": [{"lat": lat, "lon": lon}],
            "costing": "pedestrian",
            "contours": [{"time": 10}, {"time": 15}],
            "polygons": True,
            "denoise": 1.0,
            "generalize": 20,
            "show_locations": False,
        }
        payload, endpoint = self.http.request(
            method="POST",
            path="/isochrone",
            json_body=body,
            validator=self._parse,
        )
        result = (self._parse(payload), endpoint)
        self.cache[key] = result
        return result


def _polygonal(geometry: Any, label: str) -> Any:
    if geometry.is_empty:
        raise GenerationError(f"{label}: géométrie vide")
    if not geometry.is_valid:
        geometry = geometry.buffer(0)
    if isinstance(geometry, (Polygon, MultiPolygon)):
        result = geometry
    elif isinstance(geometry, GeometryCollection):
        polygons = [part for part in geometry.geoms if isinstance(part, (Polygon, MultiPolygon))]
        result = unary_union(polygons) if polygons else geometry
    else:
        result = geometry
    if result.is_empty or result.geom_type not in {"Polygon", "MultiPolygon"}:
        raise GenerationError(f"{label}: géométrie non polygonale ({result.geom_type})")
    if not result.is_valid:
        raise GenerationError(f"{label}: géométrie invalide après réparation topologique")
    return result


def _station_features(
    station: Station,
    accesses: Sequence[Mapping[str, Any]],
    access_source: str,
    osm_refs: Sequence[str],
    router: ValhallaClient,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    contours_by_minute: Dict[int, List[Any]] = {10: [], 15: []}
    route_endpoints: List[str] = []

    for access in accesses:
        contours, endpoint = router.isochrones(float(access["lat"]), float(access["lon"]))
        route_endpoints.append(endpoint)
        for minutes in CONTOURS:
            contours_by_minute[minutes].append(contours[minutes])

    inner = _polygonal(unary_union(contours_by_minute[10]), f"{station.name} 0-10 min")
    outer_raw = _polygonal(unary_union(contours_by_minute[15]), f"{station.name} 0-15 min")
    # Un contour 10 min est, par définition, inclus dans le contour 15 min. Les
    # deux géométries proviennent du routeur ; cette union évite seulement un trou
    # numérique dû au calcul polygonal, sans créer de zone artificielle.
    outer = _polygonal(unary_union([outer_raw, inner]), f"{station.name} 0-15 min consolidé")
    ring = _polygonal(outer.difference(inner), f"{station.name} 10-15 min")

    first = accesses[0]
    common = {
        "station_id": station.station_id,
        "station": station.name,
        "station_name": station.name,
        "gare": station.name,
        "line": "RER B",
        "routing_profile": "pedestrian",
        "network_source": "OpenStreetMap",
        "routing_engine": "Valhalla",
        "real_network": True,
        "approximation": False,
        "access_source": access_source,
        "access_count": len(accesses),
        "osm_refs": list(osm_refs),
    }

    station_feature = {
        "type": "Feature",
        "id": f"station-{station.station_id}",
        "properties": {
            **common,
            "name": station.name,
            "kind": "station",
            "feature_type": "station",
            "layer": "gares-rer-b",
            "category": "gare",
            "accesses": [
                {
                    "lat": item["lat"],
                    "lon": item["lon"],
                    "osm": item["osm"],
                    "name": item.get("name"),
                }
                for item in accesses
            ],
        },
        "geometry": {
            "type": "Point",
            "coordinates": [float(first["lon"]), float(first["lat"])],
        },
    }

    inner_feature = {
        "type": "Feature",
        "id": f"isochrone-{station.station_id}-0-10",
        "properties": {
            **common,
            "name": f"{station.name} — 0 à 10 min à pied",
            "kind": "isochrone",
            "feature_type": "isochrone",
            "layer": "isochrones-10",
            "category": "isochrone-10",
            "band": "0-10",
            "zone": "0-10",
            "min_minutes": 0,
            "max_minutes": 10,
            "minutes": 10,
        },
        "geometry": mapping(inner),
    }

    ring_feature = {
        "type": "Feature",
        "id": f"isochrone-{station.station_id}-10-15",
        "properties": {
            **common,
            "name": f"{station.name} — 10 à 15 min à pied",
            "kind": "isochrone",
            "feature_type": "isochrone",
            "layer": "isochrones-15",
            "category": "isochrone-15",
            "band": "10-15",
            "zone": "10-15",
            "min_minutes": 10,
            "max_minutes": 15,
            "minutes": 15,
        },
        "geometry": mapping(ring),
    }

    report = {
        "station_id": station.station_id,
        "station": station.name,
        "status": "GENERATED",
        "access_source": access_source,
        "access_count": len(accesses),
        "osm_refs": list(osm_refs),
        "routing_endpoints": sorted(set(route_endpoints)),
        "feature_ids": [station_feature["id"], inner_feature["id"], ring_feature["id"]],
    }
    return [station_feature, inner_feature, ring_feature], report


def validate_collection(collection: Mapping[str, Any]) -> None:
    if collection.get("type") != "FeatureCollection":
        raise GenerationError("Le résultat n'est pas une FeatureCollection")
    features = collection.get("features")
    if not isinstance(features, list):
        raise GenerationError("Le tableau features est absent")
    expected = len(STATIONS) * 3
    if len(features) != expected or collection.get("feature_count") != expected:
        raise GenerationError(f"Nombre de géométries incorrect : {len(features)} au lieu de {expected}")

    by_station: Dict[str, List[Mapping[str, Any]]] = {}
    for feature in features:
        if not isinstance(feature, Mapping) or feature.get("type") != "Feature":
            raise GenerationError("Une entrée GeoJSON n'est pas une Feature")
        properties = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(properties, Mapping) or not isinstance(geometry, Mapping):
            raise GenerationError("Feature sans propriétés ou géométrie")
        station_id = str(properties.get("station_id", ""))
        by_station.setdefault(station_id, []).append(feature)
        geom = shape(geometry)
        if geom.is_empty or not geom.is_valid:
            raise GenerationError(f"{feature.get('id')}: géométrie vide ou invalide")
        if properties.get("approximation") is not False:
            raise GenerationError(f"{feature.get('id')}: indicateur d'approximation incorrect")

    for station in STATIONS:
        station_features = by_station.get(station.station_id, [])
        kinds = sorted(
            (
                str(item["properties"].get("kind")),
                str(item["properties"].get("band", "")),
            )
            for item in station_features
        )
        expected_kinds = sorted([("station", ""), ("isochrone", "0-10"), ("isochrone", "10-15")])
        if kinds != expected_kinds:
            raise GenerationError(f"{station.name}: jeu de 3 géométries incomplet ({kinds})")


def build_collection(
    overpass: OverpassClient, router: ValhallaClient
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    started = datetime.now(timezone.utc)
    features: List[Dict[str, Any]] = []
    station_reports: List[Dict[str, Any]] = []
    overpass_endpoints: List[str] = []

    for station in STATIONS:
        LOGGER.log("station_start", station=station.name)
        elements, overpass_endpoint = overpass.station_elements(station)
        overpass_endpoints.append(overpass_endpoint)
        accesses, access_source, osm_refs = choose_accesses(station, elements)
        LOGGER.log(
            "station_accesses",
            station=station.name,
            source=access_source,
            count=len(accesses),
            refs=osm_refs,
        )
        station_features, station_report = _station_features(
            station, accesses, access_source, osm_refs, router
        )
        features.extend(station_features)
        station_report["overpass_endpoint"] = overpass_endpoint
        station_reports.append(station_report)
        LOGGER.log("station_success", station=station.name, features=len(station_features))

    finished = datetime.now(timezone.utc)
    collection: Dict[str, Any] = {
        "type": "FeatureCollection",
        "name": "isochrones-pietons-rer-b-sud92",
        "status": "GENERATED",
        "feature_count": len(features),
        "generated_at": finished.isoformat(),
        "metadata": {
            "description": "Isochrones piétons réels de 10 et 15 minutes, calculés sur le réseau OSM",
            "station_count": len(STATIONS),
            "bands": ["0-10", "10-15"],
            "routing_profile": "pedestrian",
            "routing_engine": "Valhalla",
            "network_source": "OpenStreetMap",
            "no_approximation": True,
            "overpass_endpoints_used": sorted(set(overpass_endpoints)),
            "valhalla_endpoint_used": router.endpoint,
        },
        "features": features,
    }
    validate_collection(collection)

    report: Dict[str, Any] = {
        "status": "GENERATED",
        "generated_at": finished.isoformat(),
        "duration_seconds": round((finished - started).total_seconds(), 3),
        "station_count": len(STATIONS),
        "feature_count": len(features),
        "geojson_replaced": True,
        "no_approximation": True,
        "overpass_endpoints_used": sorted(set(overpass_endpoints)),
        "valhalla_endpoint_used": router.endpoint,
        "stations": station_reports,
        "events": LOGGER.events,
    }
    return collection, report


def _write_json_temp(destination: Path, payload: Mapping[str, Any]) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        # Relire le fichier temporaire avant toute publication.
        with temp_path.open(encoding="utf-8") as stream:
            json.load(stream)
        return temp_path
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def publish_atomically(
    geojson_path: Path,
    report_path: Path,
    collection: Mapping[str, Any],
    report: Mapping[str, Any],
) -> None:
    """Prépare tout, puis remplace le GeoJSON en dernier.

    Le fichier affiché par la carte reste donc l'ancienne version valide tant que
    la génération complète n'a pas réussi.
    """

    geojson_temp = _write_json_temp(geojson_path, collection)
    report_temp = _write_json_temp(report_path, report)
    try:
        os.replace(report_temp, report_path)
        os.replace(geojson_temp, geojson_path)
    finally:
        geojson_temp.unlink(missing_ok=True)
        report_temp.unlink(missing_ok=True)


def check_services(overpass: OverpassClient, router: ValhallaClient) -> Dict[str, Any]:
    """Effectue un vrai petit parcours de données, sans écrire de GeoJSON."""

    station = STATIONS[0]
    elements, overpass_endpoint = overpass.station_elements(station)
    accesses, source, osm_refs = choose_accesses(station, elements)
    contours, valhalla_endpoint = router.isochrones(
        float(accesses[0]["lat"]), float(accesses[0]["lon"])
    )
    if set(contours) != set(CONTOURS):
        raise GenerationError("Le service de routage n'a pas renvoyé les deux contours")
    result = {
        "status": "SERVICES_AVAILABLE",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "overpass_endpoint": overpass_endpoint,
        "valhalla_endpoint": valhalla_endpoint,
        "test_station": station.name,
        "access_source": source,
        "osm_refs": osm_refs,
        "contours": list(CONTOURS),
    }
    LOGGER.log("services_available", **result)
    return result


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/isochrones-pietons.geojson"),
        help="GeoJSON publié (défaut : data/isochrones-pietons.geojson)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/isochrones-generation-report.json"),
        help="Rapport de génération",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Vérifie Overpass et Valhalla avec des données réelles, sans écrire de fichier",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    overpass = OverpassClient()
    router = ValhallaClient()
    try:
        check = check_services(overpass, router)
        if args.check_only:
            print(json.dumps(check, ensure_ascii=False, indent=2))
            return 0

        collection, report = build_collection(overpass, router)
        publish_atomically(args.output, args.report, collection, report)
        LOGGER.log(
            "publication_success",
            geojson=str(args.output),
            report=str(args.report),
            features=collection["feature_count"],
        )
        return 0
    except Exception as exc:
        # Important : aucun GeoJSON vide ou approximatif n'est écrit ici.
        LOGGER.log("generation_failed", error=f"{type(exc).__name__}: {exc}")
        print(
            "ERREUR : génération annulée. Le GeoJSON existant n'a pas été remplacé.\n"
            f"Cause : {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
