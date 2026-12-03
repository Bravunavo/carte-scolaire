# Tests

Le test synthétique crée une grille piétonne OSM locale, génère deux polygones et exécute le validateur :

```bash
python tests/make_synthetic_osm.py
python tools/generate_isochrones_v3.py --pbf tests/synthetic.osm --stations tests/synthetic-stations.geojson --output tests/out.geojson --report tests/report.json
python tools/validate_isochrones_v3.py --geojson tests/out.geojson --report tests/report.json --stations tests/synthetic-stations.geojson
```

Le workflow de production refait ensuite les mêmes validations sur les six gares et le PBF réel.
