# Carte scolaire Sud 92 — module d’isochrones V3

## Résultat

V3 remplace les appels navigateur OpenRouteService et l’ancien téléchargement Overpass par une chaîne reproductible :

1. fichier OSM régional `.osm.pbf` téléchargé une fois ou fourni localement ;
2. extrait local Sud 92 avec `osmium extract` ;
3. graphe piéton construit depuis les voies OSM autorisées à pied ;
4. recherche des accès de gare OSM et accrochage contrôlé au graphe ;
5. Dijkstra multi-source à 600 et 900 secondes ;
6. polygones GeoJSON 0–10 et 10–15 minutes ;
7. validation puis commit dans GitHub Pages.

Au moment de consulter la carte, le module V3 effectue uniquement un `fetch` **même origine** vers `data/isochrones-pietons.geojson`. Il n’appelle ni service de routage, ni Overpass et ne demande aucune clé API. Les appels existants de la V2 qui ne concernent pas les isochrones (par exemple le fond de carte ou le géocodage d’adresse) ne sont pas modifiés.

## Fichiers importants

- `.github/workflows/build-isochrones-v3.yml` : génération automatique.
- `tools/generate_isochrones_v3.py` : calcul local.
- `tools/validate_isochrones_v3.py` : contrôles bloquants.
- `tools/patch_index_v3.py` : branche V3 sans remplacer l’application.
- `js/isochrones-v3.js` : affichage statique Leaflet.
- `data/isochrones-pietons.geojson` : fichier publié.
- `data/isochrones-v3-report.json` : diagnostic par gare.

Voir `INSTALLATION-V3.md` et `METHODOLOGIE-V3.md`.
