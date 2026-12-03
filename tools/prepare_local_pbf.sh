#!/usr/bin/env bash
set -euo pipefail
# Reproduit l'extrait local à partir d'un PBF source déjà téléchargé.
# Usage: tools/prepare_local_pbf.sh /chemin/vers/ile-de-france-latest.osm.pbf
SOURCE=${1:?"Usage: $0 /chemin/source.osm.pbf"}
OUT=${2:-osm/sud92-rer-b.osm.pbf}
BBOX="2.245,48.735,2.340,48.805"
command -v osmium >/dev/null || { echo "osmium-tool est requis" >&2; exit 2; }
mkdir -p "$(dirname "$OUT")"
osmium extract --strategy=complete_ways --bbox "$BBOX" --overwrite "$SOURCE" -o "$OUT"
osmium fileinfo -e "$OUT"
sha256sum "$OUT" > "$OUT.sha256"
echo "Créé: $OUT ($(du -h "$OUT" | cut -f1))"
