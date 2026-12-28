"""The snippet that enumerates an AD37 unit's views from inside the viewer page itself.

The view list answers 403 to a plain client even with a valid viewer session: where that wall is up, the
honest route is not to imitate a browser from outside but to run the enumeration inside the page the reader
already has open, where the request is the browser's own. This module only builds that snippet: it never
runs it, never touches the network and never reads a cookie.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ARK = r'[0-9A-Za-z]{12}'
CHUNK = 15  # what the whole-list answer carries before it cuts

TEMPLATE = """// Pega esto en la consola de la pagina del visor de AD37, con la unidad {ark} abierta.
// Pide la lista de vistas desde la propia pagina (misma sesion, mismo navegador), junta las
// respuestas y deja el JSON en la consola y en un fichero que puedas guardar como base.json.
// No toca ninguna otra direccion, no descarga imagenes y para al primer rechazo.
(async () => {{
  const ARK = '{ark}';
  const API = 'https://archives.touraine.fr/visualizer/api';
  const ask = async (extra) => {{
    const url = `${{API}}?arkName=${{ARK}}${{extra}}&group=0`;
    const answer = await fetch(url, {{headers: {{Accept: 'application/json'}}, credentials: 'same-origin'}});
    if (!answer.ok) throw new Error(`${{answer.status}} en ${{url}}; para aqui, sin reintentar`);
    return answer.json();
  }};
  const first = await ask('');
  const total = first && first.counts ? first.counts.media : 0;
  const media = (first.media || []).slice();
  for (let start = media.length; start < total; start += {chunk}) {{
    const end = Math.min(start + {chunk} - 1, total - 1);
    const part = await ask(`&start=${{start}}&end=${{end}}`);
    for (const key of Object.keys(part)) media.push(part[key]);
  }}
  const out = {{ark: ARK, total, media}};
  console.log(`${{media.length}} de ${{total}} vistas`);
  const blob = new Blob([JSON.stringify(out)], {{type: 'application/json'}});
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = `base-${{ARK}}.json`;
  link.click();
  return out;
}})();
"""


def snippet(ark):
    """The snippet for one unit's ark. A malformed ark is refused before anything is built."""
    if not re.fullmatch(ARK, ark or ''):
        raise ValueError('an ark is 12 letters and digits: ' + str(ark))
    return TEMPLATE.format(ark=ark, chunk=CHUNK)


def run(ark, out=None):
    try:
        text = snippet(ark)
    except ValueError as error:
        print(f'gwt-fetch ad37-js: {error}', file=sys.stderr)
        return 2
    if out:
        path = Path(out)
        path.write_text(text, encoding='utf-8')
        print(f'gwt-fetch ad37-js: snippet en {path}', file=sys.stderr)
        return 0
    print(text, end='')
    return 0
