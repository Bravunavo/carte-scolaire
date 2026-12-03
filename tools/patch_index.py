#!/usr/bin/env python3
"""Insert the V2 loader after Leaflet JS without replacing the existing app."""
from __future__ import annotations
import argparse, re, sys
from pathlib import Path
TAG = '<script src="js/v2-static-isochrones.js"></script>'
PATTERN = re.compile(r'(<script\b[^>]*\bsrc=["\'][^"\']*leaflet(?:\.min)?\.js[^"\']*["\'][^>]*>\s*</script>)', re.I)

def patch(path: Path) -> bool:
    text=path.read_text(encoding='utf-8')
    if 'js/v2-static-isochrones.js' in text:
        print(f'{path}: intégration V2 déjà présente')
        return False
    matches=list(PATTERN.finditer(text))
    if not matches:
        raise ValueError("script Leaflet JavaScript introuvable; utiliser la méthode manuelle du guide")
    m=matches[-1]
    updated=text[:m.end()]+'\n'+TAG+text[m.end():]
    path.write_text(updated, encoding='utf-8')
    print(f'{path}: ligne V2 insérée après Leaflet')
    return True

def main() -> int:
    p=argparse.ArgumentParser(); p.add_argument('path', nargs='?', type=Path, default=Path('index.html')); a=p.parse_args()
    try: patch(a.path)
    except Exception as exc: print(f'ERREUR: {exc}', file=sys.stderr); return 1
    return 0
if __name__ == '__main__': raise SystemExit(main())
