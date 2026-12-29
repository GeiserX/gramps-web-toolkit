"""archives41.fr: search the catalogue by name and keep what came back, so the folio queue gets it.

A search on the archive's own site answers with notices, each one a register: its call number (`cote`), the
commune, the years and how many views it holds, plus the ark the viewer opens. That list is reading work already
done, and until now it lived in a browser tab.

The search is the site's own simple search (`/archives/recherche/simple?RECH_S=<term>`), which redirects to a
results page carrying `<tr class="... type-notice ...">` rows: the ark in a `/ark:/57457/<ark>/...` link, the call
number in `span.cote`, the view count in `p.nb_vues`, the title in the `toglong` `span.unittitle`, the years in
`span.date` and the commune after `strong.arc_libelle_strong`. The shape was read off the archive's own answer on
2026-12-29; the tests use invented registers with the same markup.

The saved file holds the term, the series asked for, the day it was probed and the call numbers it found. Asking
again prints the ones that were not there last time, which is the point: a new call number is a new register to
open, and the rest is already in the queue.

Nothing here guesses: a notice without an ark or without a call number is counted and left out, and a page that
answers with no results is said to have none, never read as "the archive has nothing".
"""
from __future__ import annotations

import html as htmllib
import json
import re
from datetime import date

from .net import Client

SEARCH = 'https://www.archives41.fr/archives/recherche/simple'
VIEWER = 'https://www.archives41.fr/'
PACE = 3.0  # the archive answers one request every three seconds; the client keeps the gap
ROW = re.compile(r'<tr[^>]*class="[^"]*type-notice[^"]*"[^>]*>.*?</tr>', re.S)
ARK = re.compile(r'href="([^"]*/ark:/57457/([A-Za-z0-9]+)/[^"]*)"')
COTE = re.compile(r'<span[^>]*class="cote"[^>]*>([^<]+)</span>')
VIEWS = re.compile(r'<p[^>]*class="nb_vues"[^>]*>\s*([0-9]+)\s*vues')
TITLE = re.compile(r'<div[^>]*class="toglong"[^>]*>\s*<span[^>]*class="unittitle"[^>]*>(.*?)</span>', re.S)
YEARS = re.compile(r'<span[^>]*class="date"[^>]*>([^<]+)</span>')
COMMUNE = re.compile(r'<strong[^>]*class="arc_libelle_strong"[^>]*>\s*Commune[^<]*</strong>(.*?)</div>', re.S)
TOTAL = re.compile(r'(?<![0-9])([0-9]{1,7})\s*réponses?\s*dans\s*([0-9]{1,7})\s*inventaires?')
FONDS = re.compile(r'<a[^>]*href="([^"]*resultats/simple/lineaire/[^"]+)"[^>]*>(.*?)</a>', re.S)
TAG = re.compile(r'<[^>]+>')


def text(fragment: str) -> str:
    """The words of an HTML fragment: tags and the archive's highlight marks gone, entities read, spaces folded.
    A mark sits inside a word (`Villa<mark>demo</mark>`), so a tag closes up instead of splitting it."""
    return re.sub(r'\s+', ' ', htmllib.unescape(TAG.sub('', fragment or ''))).strip()


GATE = ('making sure you\'re not a bot', 'anubis', 'proof-of-work')


def is_challenge(page: str) -> bool:
    """Whether the answer is the archive's proof-of-work gate instead of a results page. The catalogue now serves
    one to a client that is not a browser; the toolkit does not solve it, it says so."""
    low = (page or '').lower()
    return all(marker in low for marker in GATE[:2]) or 'proof-of-work' in low and 'anubis' in low


def from_page(path: str) -> str:
    """The HTML of a results page the reader saved from their own browser."""
    with open(path, encoding='utf-8', errors='replace') as fh:
        return fh.read()


def search_url(term: str) -> str:
    """The site's simple search for one term; it answers with a redirect to the results page."""
    from urllib.parse import quote
    return f'{SEARCH}?RECH_S={quote(term.strip())}'


def notices(page: str) -> list[dict]:
    """The registers one results page lists, in page order. A row without an ark or a call number is left out."""
    out = []
    for row in ROW.findall(page or ''):
        ark = ARK.search(row)
        cote = COTE.search(row)
        if not ark or not cote:
            continue
        views = VIEWS.search(row)
        title = TITLE.search(row)
        years = YEARS.search(row)
        commune = COMMUNE.search(row)
        place = ''
        if commune:
            place = text(commune.group(1))
            place = re.sub(r'\s*\([^)]*\)\s*-\s*$', '', place).rstrip(' -')
        out.append({
            'cote': text(cote.group(1)),
            'commune': place,
            'years': text(years.group(1)) if years else '',
            'views': int(views.group(1)) if views else None,
            'title': text(title.group(1)) if title else '',
            'ark': ark.group(2),
            'url': ark.group(1) if ark.group(1).startswith('http') else VIEWER + ark.group(1).lstrip('/'),
        })
    return out


def total(page: str) -> tuple[int, int] | None:
    """(answers, inventories) the page announces, or None when it announces no count."""
    m = TOTAL.search(text(page))
    if not m:
        return None
    return int(m.group(1).replace(' ', '')), int(m.group(2).replace(' ', ''))


def fonds(page: str) -> list[dict]:
    """The per-fonds breakdown the page lists: label, count and the address of that fonds' results."""
    out = []
    for href, label in FONDS.findall(page or ''):
        said = text(label)
        m = re.search(r'([0-9]+)\s*résultat', said)
        if not m:
            continue
        out.append({'fonds': said[:m.start()].strip(' -'), 'count': int(m.group(1)),
                    'url': href if href.startswith('http') else VIEWER + href.lstrip('/')})
    return out


def keep_serie(rows: list[dict], serie: str | None) -> list[dict]:
    """Only the notices whose call number starts with the series asked for, case and accents apart."""
    if not serie:
        return rows
    want = _fold(serie)
    return [r for r in rows if _fold(r['cote']).startswith(want)]


def _fold(s: str) -> str:
    table = str.maketrans('áàâäãéèêëíìîïóòôöõúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn')
    return re.sub(r'\s+', ' ', s.lower().translate(table)).strip()


def probe(term: str, serie: str | None = None, *, client: Client | None = None, today: str | None = None,
          page: str | None = None) -> dict:
    """One search, as a record ready to save: the term, the series, the day and the registers found.

    With `page`, the HTML is one the reader saved from their own browser and nothing is requested. Without it the
    archive is asked once; if it answers with its proof-of-work gate instead of results, the run stops: the toolkit
    does not solve the gate, it says which one it met and how to get the page the other way."""
    if page is None:
        client = client or Client(delay=PACE, stop_on_refusal=True)
        answer = client.get(search_url(term), referer=VIEWER)
        answer.raise_for_status()
        page = answer.text
    if is_challenge(page):
        raise SystemExit('gwt-fetch: the archive answered with its proof-of-work gate ("Making sure you are not a '
                         'bot!"), not with results. Nothing was retried and no gate was solved: save the results '
                         'page from your own browser and pass it with --page FILE')
    rows = keep_serie(notices(page), serie)
    return {'term': term.strip(), 'serie': serie or '', 'probed': today or date.today().isoformat(),
            'answers': (total(page) or (0, 0))[0], 'cotes': {r['cote']: r for r in rows}}


def merge(saved: dict | None, record: dict) -> tuple[dict, list[str]]:
    """The record with what was known before added, and the call numbers that are new. A notice already known
    keeps its first date: the day it appeared is the useful one."""
    if not saved:
        for cote, row in record['cotes'].items():
            record['cotes'][cote] = dict(row, seen=record['probed'])
        return record, sorted(record['cotes'])
    known = dict(saved.get('cotes') or {})
    fresh = sorted(c for c in record['cotes'] if c not in known)
    for cote, row in record['cotes'].items():
        if cote in known:
            known[cote] = dict(row, seen=known[cote].get('seen') or saved.get('probed'))
        else:
            known[cote] = dict(row, seen=record['probed'])
    return dict(record, cotes=known), fresh


def queue_rows(record: dict) -> list[dict]:
    """The rows `gwt-book-queue --filas` reads, one per register: the name searched, its call number, the years,
    the commune and the viewer of its first view. Nothing is invented: a field the notice does not give is empty."""
    out = []
    for cote, row in sorted(record['cotes'].items()):
        out.append({'nombre': record['term'], 'sosa': '', 'gen': '', 'acta': '', 'parroquia': row.get('commune', ''),
                    'anios': row.get('years', ''), 'cote': cote, 'ark_vista1': row.get('url', '')})
    return out


def load(path: str) -> dict | None:
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get('cotes'), dict):
        raise SystemExit(f'gwt-fetch: {path} is not a saved catalogue search')
    return data


def save(path: str, record: dict) -> None:
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write('\n')


def run(args) -> int:
    """The command: search, keep the record, and say which call numbers were not there last time."""
    saved = load(args.save) if getattr(args, 'save', None) else None
    record = probe(args.term, getattr(args, 'serie', None), today=getattr(args, 'today', None),
                    page=from_page(args.page) if getattr(args, 'page', None) else None)
    merged, fresh = merge(saved, record)
    if getattr(args, 'save', None):
        save(args.save, merged)
    if getattr(args, 'filas', False):
        import sys
        cols = ('nombre', 'sosa', 'gen', 'acta', 'parroquia', 'anios', 'cote', 'ark_vista1')
        print('\t'.join(cols))
        for row in queue_rows(merged):
            print('\t'.join(row[c] or '-' for c in cols))
        return 0
    if getattr(args, 'json', False):
        import json as _json
        print(_json.dumps(merged, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    import sys
    print(f"gwt-fetch: {len(merged['cotes'])} registers for {merged['term']!r}"
          + (f" in {merged['serie']}" if merged['serie'] else '') + f", probed {merged['probed']}")
    if saved:
        print(f"gwt-fetch: {len(fresh)} new since {saved.get('probed')}: " + (', '.join(fresh) if fresh else 'none'))
    for cote in fresh:
        row = merged['cotes'][cote]
        print(f"gwt-fetch: new\t{cote}\t{row.get('years', '')}\t{row.get('commune', '')}")
    return 0
