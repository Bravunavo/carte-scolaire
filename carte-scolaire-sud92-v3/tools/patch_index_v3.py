#!/usr/bin/env python3
"""Idempotently connect V3 to the existing page without replacing app.js."""
from __future__ import annotations
import argparse, re
from pathlib import Path

CSS='<link rel="stylesheet" href="css/isochrones-v3.css" data-isochrones-v3="style">'
JS='<script src="js/isochrones-v3.js" data-isochrones-v3="loader"></script>'
CSS_BLOCK=f'<!-- ISOCHRONES_V3_CSS_START -->\n  {CSS}\n  <!-- ISOCHRONES_V3_CSS_END -->'
JS_BLOCK=f'<!-- ISOCHRONES_V3_JS_START -->\n  {JS}\n  <!-- ISOCHRONES_V3_JS_END -->'

def patch(text:str)->str:
    # Remove an earlier marked V3 block and legacy dedicated isochrone loader tags.
    text=re.sub(r'[ \t]*<!-- ISOCHRONES_V3_CSS_START -->.*?<!-- ISOCHRONES_V3_CSS_END -->[ \t]*\n?', '', text, flags=re.I|re.S)
    text=re.sub(r'[ \t]*<!-- ISOCHRONES_V3_JS_START -->.*?<!-- ISOCHRONES_V3_JS_END -->[ \t]*\n?', '', text, flags=re.I|re.S)
    text=re.sub(r'<link[^>]+data-isochrones-v3=["\']style["\'][^>]*>[ \t]*\n?', '', text, flags=re.I)
    text=re.sub(r'<script[^>]+data-isochrones-v3=["\']loader["\'][^>]*>[ \t]*</script>[ \t]*\n?', '', text, flags=re.I)
    text=re.sub(r'<script[^>]+src=["\'][^"\']*isochrones?(?:[-_](?:v2|static|pietons?))?[^"\']*\.js[^"\']*["\'][^>]*>[ \t]*</script>[ \t]*\n?', '', text, flags=re.I)
    if re.search(r'</head\s*>',text,re.I): text=re.sub(r'</head\s*>',f'  {CSS_BLOCK}\n</head>',text,count=1,flags=re.I)
    else: raise ValueError('Balise </head> absente')
    # V3 must run after Leaflet but before the existing application creates L.map.
    app_patterns=[r'<script[^>]+src=["\'][^"\']*(?:js/)?app\.js[^"\']*["\'][^>]*>', r'<script[^>]+src=["\'][^"\']*main\.js[^"\']*["\'][^>]*>']
    for pattern in app_patterns:
        m=re.search(pattern,text,re.I)
        if m:
            block=JS_BLOCK
            if re.search(r'\bdefer\b', m.group(0), re.I) or re.search(r'type=["\']module["\']', m.group(0), re.I):
                block=JS_BLOCK.replace('<script ', '<script defer ', 1)
            text=text[:m.start()]+'  '+block+'\n'+text[m.start():]
            break
    else:
        # Fallback: insert before </body>; diagnostics will clearly flag a late map capture.
        if not re.search(r'</body\s*>',text,re.I): raise ValueError('Balise </body> absente')
        text=re.sub(r'</body\s*>',f'  {JS_BLOCK}\n</body>',text,count=1,flags=re.I)
    return text

def main():
    p=argparse.ArgumentParser(); p.add_argument('index',nargs='?',type=Path,default=Path('index.html')); a=p.parse_args()
    original=a.index.read_text(encoding='utf-8'); updated=patch(original)
    a.index.write_text(updated,encoding='utf-8')
    print(f'index.html V3: {"modifié" if updated!=original else "déjà à jour"}')
if __name__=='__main__': main()
