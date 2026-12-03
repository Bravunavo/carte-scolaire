# Rapport de tests V3

Date de préparation : 3 décembre 2026.

## Tests réussis dans l’environnement de préparation

- compilation Python de tous les scripts ;
- contrôle syntaxique JavaScript avec Node.js ;
- validation syntaxique YAML du workflow ;
- validation JSON/GeoJSON des fichiers livrés ;
- absence d’URL Overpass ou `/api/interpreter` dans le paquet ;
- test d’idempotence du patch `index.html` pour scripts classiques, `defer` et modules ;
- ordre Leaflet → V3 → application contrôlé ;
- génération sur un réseau OSM synthétique de 625 nœuds ;
- production de deux polygones valides pour la gare de test ;
- validation complète : zéro erreur et zéro avertissement.

## Validation de production

Le binaire régional Geofabrik et le dépôt GitHub cible n’étaient pas téléchargeables depuis l’environnement de préparation. Le GeoJSON inclus est donc volontairement marqué `NOT_GENERATED` et ne contient aucun cercle ou polygone factice.

La validation réelle des six gares est exécutée dans GitHub Actions après installation. Le workflow ne publie les douze polygones que si le calcul et les contrôles réussissent. Le rapport produit consigne, pour chaque gare, les objets OSM retenus, le mode d’accès, la distance d’accrochage, le nombre de nœuds atteints et les surfaces.
