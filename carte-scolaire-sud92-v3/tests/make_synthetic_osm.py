#!/usr/bin/env python3
"""Create a deterministic 2.4 km pedestrian grid for local generator tests."""
import json
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree
root=Path(__file__).resolve().parent; osm=Element('osm',version='0.6',generator='v3-test')
lon0,lat0=2.3000,48.7700; n=25; step_lat=100/111320; step_lon=100/(111320*0.66)
ids={}
for row in range(n):
  for col in range(n):
    nid=row*n+col+1; ids[row,col]=nid
    node=SubElement(osm,'node',id=str(nid),lon=f'{lon0+(col-12)*step_lon:.8f}',lat=f'{lat0+(row-12)*step_lat:.8f}')
    if row==12 and col==12:
      SubElement(node,'tag',k='railway',v='subway_entrance'); SubElement(node,'tag',k='name',v='Gare Test')
wid=10000
for row in range(n):
  way=SubElement(osm,'way',id=str(wid)); wid+=1
  for col in range(n): SubElement(way,'nd',ref=str(ids[row,col]))
  SubElement(way,'tag',k='highway',v='residential'); SubElement(way,'tag',k='foot',v='yes')
for col in range(n):
  way=SubElement(osm,'way',id=str(wid)); wid+=1
  for row in range(n): SubElement(way,'nd',ref=str(ids[row,col]))
  SubElement(way,'tag',k='highway',v='footway')
ElementTree(osm).write(root/'synthetic.osm',encoding='utf-8',xml_declaration=True)
stations={'type':'FeatureCollection','features':[{'type':'Feature','properties':{'id':'test','name':'Gare Test'},'geometry':{'type':'Point','coordinates':[lon0,lat0]}}]}
(root/'synthetic-stations.geojson').write_text(json.dumps(stations),encoding='utf-8')
