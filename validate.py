#!/usr/bin/env python3
"""Validation locale déterministe des fichiers structurés de la carte."""
from pathlib import Path
import json, sys
root=Path(__file__).parent
errors=[]

def load(rel):
    try:return json.loads((root/rel).read_text())
    except Exception as e:errors.append(f'{rel}: JSON invalide: {e}');return {}

schools=load('data/schools.geojson');stations=load('data/stations.geojson');sectors=load('data/sectors.geojson');sources=load('data/sources.json')
source_ids={s.get('id') for s in sources}
for label,g in [('schools',schools),('stations',stations),('sectors',sectors)]:
    if g.get('type')!='FeatureCollection':errors.append(f'{label}: FeatureCollection attendu')
    if not isinstance(g.get('features'),list):errors.append(f'{label}: features absent')
for f in schools.get('features',[]):
    p=f.get('properties',{});c=f.get('geometry',{}).get('coordinates',[])
    for k in ['id','name','level','sector','address','commune']:
        if not p.get(k):errors.append(f"school {p.get('id','?')}: propriété {k} absente")
    if p.get('level') not in {'maternelle','elementaire','college','lycee'}:errors.append(f"{p.get('id')}: level invalide")
    if p.get('sector') not in {'public','private'}:errors.append(f"{p.get('id')}: sector invalide")
    if len(c)!=2 or not (2.20<c[0]<2.40 and 48.70<c[1]<48.85):errors.append(f"{p.get('id')}: coordonnées hors périmètre {c}")
    for sid in p.get('source_ids',[]):
        if sid not in source_ids:errors.append(f"{p.get('id')}: source inconnue {sid}")
ids=[f.get('properties',{}).get('id') for f in schools.get('features',[])]
if len(ids)!=len(set(ids)):errors.append('schools: identifiants dupliqués')
for f in stations.get('features',[]):
    c=f.get('geometry',{}).get('coordinates',[])
    if len(c)!=2 or not (2.20<c[0]<2.40 and 48.70<c[1]<48.85):errors.append(f"station hors périmètre {c}")
print(f"Écoles/points: {len(schools.get('features',[]))}; gares: {len(stations.get('features',[]))}; secteurs empaquetés: {len(sectors.get('features',[]))}; sources: {len(sources)}")
if errors:
    print('\n'.join('ERREUR: '+e for e in errors));sys.exit(1)
print('Validation structurelle réussie.')
