# Rapport de validation — 3 décembre 2026

## Tests exécutés

- validation JSON/GeoJSON : réussie ;
- validation des identifiants, niveaux, secteurs, sources et emprise des coordonnées : réussie ;
- contrôle syntaxique JavaScript avec Node.js : réussi ;
- service HTTP local : `index.html`, JavaScript, CSS et cinq fichiers de données ont répondu HTTP 200 ;
- unicité des identifiants HTML : réussie ;
- cohérence des trois cas d’adresse avec la fonction de gare la plus proche : réussie.

## Cas contrôlés

| Adresse de contrôle | Gare géométriquement la plus proche | Distance de contrôle | Comportement scolaire attendu dans la V1 |
|---|---|---:|---|
| 6 rue Marguerite-Renaudin, Sceaux | Sceaux | 0,63 km à vol d’oiseau | Affectations à confirmer sans polygone officiel |
| Place de la Gare, Bourg-la-Reine | Bourg-la-Reine | 0,00 km | Affectations à confirmer sans polygone officiel |
| 22 bis avenue Jeanne-d’Arc, Antony | Antony | 0,44 km à vol d’oiseau | Affectations à confirmer sans polygone officiel |

Les distances ci-dessus servent uniquement à vérifier l’algorithme de proximité. Elles ne sont jamais présentées dans l’interface comme des temps de marche.

## Tests réseau restant à exécuter dans le navigateur de destination

L’environnement de fabrication bloquait les téléchargements de navigateur et les appels directs aux API externes. Les tests de bout en bout suivants sont donc préparés mais doivent être rejoués après publication :

1. géocoder les trois adresses avec la Géoplateforme/ancienne BAN ;
2. saisir une clé ORS et calculer les six paires d’isochrones 10/15 min ;
3. vérifier un itinéraire piéton vers chaque gare ;
4. contrôler le chargement CORS de la couche officielle des collèges ;
5. importer un GeoJSON primaire officiel de test et vérifier le point-dans-polygone ;
6. calculer une intersection favorable seulement lorsque les trois niveaux officiels et les isochrones sont présents ;
7. répéter les contrôles à 390 px de largeur sur smartphone.

Le code dégrade explicitement les fonctions réseau : aucune affectation ni aucun temps piéton n’est inventé en cas d’échec.
