# Méthodologie et fiabilité V3

## Ce qui est calculé

Les temps sont calculés sur un graphe de voies OpenStreetMap praticables à pied. Sont inclus notamment `footway`, `pedestrian`, `path`, `steps`, `living_street`, les rues résidentielles et les voies routières où la marche n’est pas interdite. Les voies `foot=no`, `access=private/no`, en construction ou proposées sont exclues. Les escaliers et surfaces difficiles reçoivent une vitesse réduite.

Hypothèse centrale : **1,25 m/s (4,5 km/h)** sur voie ordinaire. Il s’agit d’un temps de marche modélisé : attente aux feux, encombrement, travaux temporaires, dénivelé non renseigné et temps à l’intérieur de la gare peuvent créer un écart réel.

## Accès aux gares

Pour chaque gare, le générateur recherche à moins de 230 m les objets OSM `railway=subway_entrance`, les entrées ferroviaires et les objets `public_transport`. Il préfère les entrées explicites. Chaque point est accroché au réseau piéton et la distance d’accrochage est enregistrée.

Le rapport distingue :

- `osm_mapped_entrances` : accès OSM explicites ;
- `osm_station_objects` : objet gare/quai utilisé faute d’entrée explicite ;
- `station_centre_fallback` : centre de gare utilisé, avec avertissement visible.

Un accrochage supérieur à 120 m, une composante déconnectée, moins de 20 nœuds atteignables ou une géométrie invalide fait échouer la validation.

## Construction des polygones

Dijkstra calcule les coûts cumulés jusqu’à 600 et 900 secondes. Les segments atteints sont tronqués exactement à la limite temporelle. Ils sont ensuite tamponnés en coordonnées Lambert-93 pour créer une surface lisible, sans utiliser de rayon à vol d’oiseau. La zone jaune est obtenue par différence `15 min - 10 min`.

Le tampon cartographique remplit les petits îlots entre rues proches ; il ne transforme pas un cercle en isochrone et sa forme reste déterminée par les segments réellement atteints.

## Contrôles automatiques

- six gares attendues ;
- exactement douze géométries non vides et valides ;
- une zone 0–10 min et une couronne 10–15 min par gare ;
- réseau 15 min plus étendu que le réseau 10 min ;
- accès relié à la composante piétonne principale ;
- provenance et distances d’accrochage consignées ;
- `overpass_used=false` et `external_runtime_api=false`.

## Contrôle humain recommandé après chaque mise à jour OSM

Ouvrir `data/isochrones-v3-report.json`, vérifier les six modes d’accès, puis afficher les deux couches sur la carte. Examiner spécialement les franchissements de la voie ferrée, l’A86, les parcs fermés et les passages souterrains. Si OSM contient une erreur, la corriger dans OSM puis régénérer plutôt que retoucher manuellement le polygone.
