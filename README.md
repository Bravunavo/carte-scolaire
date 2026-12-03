# Carte scolaire interactive — Sceaux, Bourg-la-Reine, nord d’Antony

Version : **1.0 — 3 décembre 2026**

Cette application Leaflet statique transforme l’étude précédente en un outil utilisable sur ordinateur et smartphone. Elle privilégie la fiabilité : **aucune adresse n’est affectée à une école publique sans intersection avec un polygone déclaré officiel**.

## Ouvrir la carte

Le navigateur doit servir les fichiers par HTTP (et non par simple double-clic, car les navigateurs bloquent souvent `fetch` sur `file://`).

```bash
cd school-map
python3 -m http.server 8000
```

Puis ouvrir `http://localhost:8000`.

## Fonctions livrées

- couches indépendantes : gares, isochrones 10/15 min, public/privé par niveau, secteurs par niveau ;
- 6 gares RER B pertinentes ;
- 40 points scolaires structurés (les groupes privés multi-niveaux sont dupliqués pour permettre les couches indépendantes) ;
- fiches cliquables avec adresse, appréciation, indicateurs IVAC/IVAL 2025, année, source et fiabilité ;
- recherche d’adresse par géocodeur public ;
- itinéraire piéton vers la gare et isochrones réels via OpenRouteService ;
- affectation publique par test point-dans-polygone uniquement ;
- comparaison de deux adresses ;
- import de GeoJSON officiels et export des isochrones calculés ;
- mise en page responsive.

## OpenRouteService

1. Créer une clé gratuite sur <https://openrouteservice.org/>.
2. Ouvrir **Couches > Isochrones piétons réels (ORS)**.
3. Coller la clé et cliquer **Calculer 10/15 min**.
4. Les polygones sont stockés dans le `localStorage` du navigateur et peuvent être exportés en GeoJSON.

La clé est conservée uniquement dans la session du navigateur. Elle n’est pas écrite dans les fichiers ni envoyée ailleurs qu’à ORS.

Sans clé, la carte **n’affiche pas de faux cercles**. Pour une adresse, elle indique seulement la distance à vol d’oiseau et précise que le temps piéton n’est pas calculé.

## Sectorisation officielle

### Collèges

L’application tente de charger dynamiquement le jeu officiel du Département des Hauts-de-Seine. Si ce service est indisponible, le panneau affiche l’échec et l’affectation reste « Affectation à confirmer ».

### Maternelles et élémentaires

Les sources municipales 2026-2027 trouvées sont des PDF, des listes de rues ou un moteur d’adresse, et non des polygones SIG directement exploitables. Cette V1 ne géoréférence pas à la main des frontières ambiguës.

Pour ajouter des limites :

1. obtenir de la mairie un GeoJSON officiel, ou géoréférencer le PDF dans QGIS avec des points de contrôle et documenter l’erreur résiduelle ;
2. produire un `FeatureCollection` en WGS84 (`EPSG:4326`) ;
3. ajouter pour chaque polygone :

```json
{
  "level": "maternelle",
  "school_name": "Nom officiel",
  "school_year": "2026-2027",
  "source_url": "https://...",
  "official": true,
  "reliability": "A — officiel"
}
```

4. dans la carte, choisir le niveau, cocher la confirmation de provenance officielle, puis importer le fichier.

Pour un déploiement permanent, placer les objets dans `data/sectors.geojson` et conserver les mêmes propriétés. Ne jamais fermer un polygone à partir d’une simple liste de rues sans validation municipale.

## Données modifiables

| Fichier | Rôle |
|---|---|
| `data/stations.geojson` | gares et accès utilisés par ORS |
| `data/schools.geojson` | établissements, appréciations, métriques et sources |
| `data/sectors.geojson` | polygones officiels empaquetés (vide dans la V1) |
| `data/sources.json` | inventaire des sources, dates et fiabilité |
| `data/test_addresses.json` | cas de contrôle manuels |

Les coordonnées sont en GeoJSON WGS84 : `[longitude, latitude]`.

## Contrôles à effectuer avant décision immobilière

- confirmer le portail exact de la gare ;
- recalculer ORS après une mise à jour majeure du réseau OSM ;
- vérifier l’année scolaire du polygone et le numéro/côté de rue ;
- contacter la mairie pour septembre 2027 ;
- vérifier le collège sur la carte/délibération départementale opposable ;
- vérifier Affelnet pour les lycées ;
- consulter directement les établissements privés pour admission et frais 2027-2028.

## Tests manuels

Les trois cas sont documentés dans `data/test_addresses.json` :

- Sceaux : `6 rue Marguerite Renaudin 92330 Sceaux` ;
- Bourg-la-Reine : `Place de la Gare 92340 Bourg-la-Reine` ;
- Antony : `22 bis avenue Jeanne d'Arc 92160 Antony`.

Résultat attendu sans secteurs importés : géocodage et gare proche fonctionnent ; les trois affectations publiques restent « Affectation à confirmer ». Après chargement d’un polygone officiel couvrant le point, l’affectation devient « Polygone officiel ».

## Publier sur GitHub Pages

1. Créer un dépôt GitHub public ou privé compatible Pages.
2. Copier **tout le contenu** de ce dossier à la racine du dépôt.
3. Dans GitHub : **Settings > Pages > Build and deployment > Deploy from a branch**.
4. Choisir `main` et `/ (root)`, puis **Save**.
5. Ouvrir l’URL fournie, par exemple `https://utilisateur.github.io/nom-du-depot/`.

Aucun serveur applicatif n’est nécessaire. Le fond OSM, le géocodeur, l’open data départemental et ORS nécessitent Internet. Ne publiez jamais une clé ORS dans le dépôt.

## Limites importantes

- La carte n’est pas une décision d’affectation opposable.
- Les appréciations du primaire sont opérationnelles et qualitatives, jamais des classements officiels.
- Les taux 2025 doivent être remplacés quand la DEPP publie un nouveau millésime.
- Les mentions DNB ne sont pas affichées quand elles ne sont pas vérifiées dans les données réutilisées.
- Les tarifs privés 2027-2028 ne sont pas inventés.
- Les zones favorables par intersection ne peuvent être calculées honnêtement avant la disponibilité conjointe des isochrones ORS et des polygones primaires officiels.
