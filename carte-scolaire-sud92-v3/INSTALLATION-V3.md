# Installation V3 — pas à pas

Cette V3 est un **complément** de la carte existante : elle ne remplace ni les écoles, ni les indicateurs, ni l’analyse d’adresse, ni la comparaison. Elle remplace seulement l’ancien mécanisme d’isochrones.

## 1. Sauvegarder la V2

Dans `Bravunavo/carte-scolaire`, cliquez sur **Code > Download ZIP** et conservez cette sauvegarde.

## 2. Copier les fichiers V3

Décompressez `carte-scolaire-sud92-v3.zip`. Dans GitHub, à la racine du dépôt, utilisez **Add file > Upload files**, puis déposez **le contenu** du dossier V3 en conservant les sous-dossiers :

- `.github/workflows/build-isochrones-v3.yml`
- `css/isochrones-v3.css`
- `data/stations-rer-b-v3.geojson`
- `data/isochrones-pietons.geojson`
- `data/isochrones-v3-report.json`
- `js/isochrones-v3.js`
- `tools/*v3*`
- `osm/README.md`

Acceptez le remplacement des fichiers `data/isochrones-pietons.geojson` et `data/isochrones-v3-report.json`, puis cliquez sur **Commit changes**.

## 3. Lancer la génération

1. Ouvrez l’onglet **Actions**.
2. Dans la colonne de gauche, choisissez **Générer les isochrones piétons V3**.
3. Cliquez sur **Run workflow**, puis encore **Run workflow**.
4. Attendez la coche verte (le premier téléchargement OSM peut prendre plusieurs minutes).

Le workflow télécharge directement le fichier régional OpenStreetMap de Geofabrik, l’enregistre localement sur le runner, en extrait le secteur utile, calcule les trajets sur le réseau piéton puis publie les polygones dans le dépôt. **Overpass n’est jamais appelé.**

## 4. Contrôler le résultat

Dans `data/isochrones-pietons.geojson`, recherchez :

- `"status":"GENERATED"`
- `"feature_count":12`
- `"station_count":6`
- `"overpass_used":false`

Dans `data/isochrones-v3-report.json`, chaque gare doit avoir `"status": "OK"`. Le champ `access_mode` indique si des accès OSM explicites ont été trouvés. Un mode `station_centre_fallback` est signalé comme avertissement et n’est jamais masqué.

## 5. Ouvrir la carte

GitHub Pages est redéployé après le commit automatique. Ouvrez :

`https://bravunavo.github.io/carte-scolaire/`

Puis utilisez **Ctrl + F5**. Deux cases apparaissent sur la carte :

- vert : **0–10 min** ;
- jaune : **10–15 min**.

## Si le workflow ne peut pas pousser le résultat

Ouvrez **Settings > Actions > General > Workflow permissions**, sélectionnez **Read and write permissions**, puis relancez le workflow.

## Option sans téléchargement automatique

Vous pouvez déposer vous-même un fichier déjà téléchargé sous `osm/ile-de-france-latest.osm.pbf`. Le workflow le détectera et n’effectuera aucun téléchargement. Ne conservez pas ce gros fichier dans le dépôt après génération.
