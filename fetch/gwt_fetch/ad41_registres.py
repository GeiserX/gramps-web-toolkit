"""archives41.fr: the parish and civil registers of one commune and one stretch of years, as a table.

The archive's own register search answers with a table, one row per register: the link to the viewer, the call
number, the commune, the parish, what the register holds, the years and a remark (a lacuna, a missing cover, an
antiphonal written on the binding). That row is the ficha a reader needs before asking for the book, and until now
it was copied by hand.

The search is
`/archive/recherche/etatcivil/n:19?Rech_commune=<commune>&Rech_registre[0]=registre+paroissial&RECH_unitdate_debut=<a>&RECH_unitdate_fin=<b>`,
and its answer is a `table` whose header names the columns (`Vues`, `Cote`, `Commune`, `Paroisse`, `Description`,
`Années`, `Remarques`) and whose rows are `tr` with one `td` per column, the first one holding the
`/ark:/57457/<ark>/...` link that opens the viewer. The columns are read by their header, never by position.

Like the catalogue search, this one is behind the archive's proof-of-work gate for a client that is not a browser.
The toolkit does not solve it: the reader saves the page from their own browser and passes it with `--page`, or the
command asks once, names the gate and stops.
"""
from __future__ import annotations

import re

from .ad41_catalogue import VIEWER, PACE, from_page, is_challenge, text
from .net import Client

SEARCH = 'https://www.archives41.fr/archive/recherche/etatcivil/n:19'
COLUMNS = ('vues', 'cote', 'commune', 'paroisse', 'description', 'annees', 'remarques')
TABLE = re.compile(r'<table[^>]*>(.*?)</table>', re.S)
TR = re.compile(r'<tr[^>]*>(.*?)</tr>', re.S)
TD = re.compile(r'<td[^>]*>(.*?)</td>', re.S)
TH = re.compile(r'<th[^>]*>(.*?)</th>', re.S)
ARK = re.compile(r'href="([^"]*/ark:/57457/([A-Za-z0-9]+)/[^"]*)"')


def _fold(header: str) -> str:
    table = str.maketrans('áàâäãéèêëíìîïóòôöõúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn')
    return re.sub(r'\s+', ' ', header.lower().translate(table)).strip(' .')


def search_url(commune: str, first: str, last: str, registre: str = 'registre paroissial') -> str:
    from urllib.parse import quote
    return (f'{SEARCH}?Rech_commune={quote(commune.strip())}&Rech_registre%5B0%5D={quote(regissafe(registre))}'
            f'&RECH_unitdate_debut={quote(str(first))}&RECH_unitdate_fin={quote(str(last))}')


def regissafe(registre: str) -> str:
    return registre.replace(' ', '+')


def header_columns(page: str) -> dict:
    """Which column holds what, read from the table's own header. A table without a `cote` header is not this page."""
    for table in TABLE.findall(page or ''):
        heads = [_fold(text(h)) for h in TH.findall(table)]
        if 'cote' not in heads:
            continue
        return {name: heads.index(name) for name in COLUMNS if name in heads}
    return {}


def rows(page: str) -> list[dict]:
    """The registers one results page lists, read by the header. A row with no call number is left out."""
    cols = header_columns(page)
    if not cols:
        return []
    width = max(cols.values()) + 1
    out = []
    for table in TABLE.findall(page or ''):
        for row in TR.findall(table):
            cells = [text(c) for c in TD.findall(row)]
            if len(cells) < width:
                continue
            cote = cells[cols['cote']]
            if not cote:
                continue
            ark = ARK.search(row)
            item = {name: (cells[i] if i < len(cells) else '') for name, i in cols.items()}
            item['cote'] = cote
            item['ark'] = ark.group(2) if ark else ''
            item['url'] = (ark.group(1) if ark and ark.group(1).startswith('http')
                           else VIEWER + ark.group(1).lstrip('/') if ark else '')
            out.append(item)
    return out


def keep(rows_: list[dict], commune: str | None = None, serie: str | None = None,
         first: str | None = None, last: str | None = None) -> list[dict]:
    """The rows a reader asked for: one commune, one series of call numbers, and the years the search was made for."""
    out = rows_
    if commune:
        want = _fold(commune)
        out = [r for r in out if _fold(r.get('commune', '')) == want]
    if serie:
        want = _fold(serie)
        out = [r for r in out if _fold(r.get('cote', '')).startswith(want)]
    if first or last:
        lo = int(first) if first else 0
        hi = int(last) if last else 9999
        def overlaps(r):
            years = re.findall(r'[0-9]{3,4}', r.get('annees', ''))
            if not years:
                return False
            return int(years[0]) <= hi and int(years[-1]) >= lo
        out = [r for r in out if overlaps(r)]
    return out


def probe(commune: str, first: str, last: str, *, registre: str = 'registre paroissial',
          client: Client | None = None, page: str | None = None) -> list[dict]:
    """One search as a list of registers. With `page` nothing is requested; without it the archive is asked once and
    a proof-of-work answer stops the run instead of being solved."""
    if page is None:
        client = client or Client(delay=PACE, stop_on_refusal=True)
        answer = client.get(search_url(commune, first, last, registre), referer=VIEWER)
        answer.raise_for_status()
        page = answer.text
    if is_challenge(page):
        raise SystemExit('gwt-fetch: the archive answered with its proof-of-work gate ("Making sure you are not a '
                         'bot!"), not with registers. Nothing was retried and no gate was solved: save the results '
                         'page from your own browser and pass it with --page FILE')
    return rows(page)


def queue_rows(found: list[dict], name: str = '') -> list[dict]:
    """The rows `gwt-book-queue --filas` reads, one per register: the parish, the years, the call number and the
    viewer of the register. A field the table does not give is empty, never invented."""
    out = []
    for row in found:
        out.append({'nombre': name, 'sosa': '', 'gen': '', 'acta': '', 'parroquia': row.get('paroisse', ''),
                    'anios': row.get('annees', ''), 'cote': row.get('cote', ''), 'ark_vista1': row.get('url', '')})
    return out


def run(args) -> int:
    import json
    found = probe(args.commune, args.first, args.last,
                  registre=getattr(args, 'registre', None) or 'registre paroissial',
                  page=from_page(args.page) if getattr(args, 'page', None) else None)
    found = keep(found, getattr(args, 'commune', None), getattr(args, 'serie', None),
                 getattr(args, 'first', None), getattr(args, 'last', None))
    if getattr(args, 'filas', False):
        cols = ('nombre', 'sosa', 'gen', 'acta', 'parroquia', 'anios', 'cote', 'ark_vista1')
        print('\t'.join(cols))
        for row in queue_rows(found, getattr(args, 'name', '') or ''):
            print('\t'.join(row[c] or '-' for c in cols))
        return 0
    if getattr(args, 'json', False):
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return 0
    cols = ('cote', 'commune', 'paroisse', 'description', 'annees', 'remarques')
    print('\t'.join(cols))
    for row in found:
        print('\t'.join(row.get(c, '') or '-' for c in cols))
    print(f'gwt-fetch: {len(found)} registers', file=__import__('sys').stderr)
    return 0
