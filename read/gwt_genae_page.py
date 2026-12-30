#!/usr/bin/env python3
"""gwt_genae_page: read a Genae results page a person already has, and turn it into candidates.

Genae's robots.txt disallows automated access (`Disallow: /`, with a short allow-list that does not include
`/buscar`), so the toolkit never opens the site: `gwt read genae` refuses before any request. What a person can
do is open the search in their own browser, run it by hand, and keep the page. This module reads that page from
the disk (or from stdin) and gives back the candidates `gwt_genae.candidates` writes, so the rest of the chain -
`gwt-genae-act-link`, `gwt-acts check`, `gwt-ledger` - reads them unchanged.

It is the manual-assisted case of the site readers (see docs/site-readers.md): a search address a person opens,
a page a person kept, and a citable lead. Nothing here builds a URL from another field, opens a connection or
turns an index row into an act: every row is an `indexed-lead` until a person has the crop in front of them.

Usage:
    gwt-genae-page PAGE.html --tsv rows.tsv --json candidates.json
    gwt-genae-page - --url 'https://genae.org/buscar?...' < saved.html

Exit codes: 0 rows found, 1 the page is not a Genae results block (or holds no rows), 2 error.
"""
import argparse
import json
import re
import sys
import urllib.parse

import gwt_genae

INDEX_HOSTS = ('genae.org', 'www.genae.org')
PROVENANCE = 'indexed-lead'   # an index row is a lead for the search, never the act
COLUMNS = ('block', 'kind', 'candidate_id', 'year', 'phonetic', 'name', 'spouse', 'date', 'locality', 'url',
           'provenance')
EVENTS = ('baptism', 'marriage', 'death')


def cell(value):
    """One output cell: one line, no tab, no leading spreadsheet-formula character."""
    out = re.sub(r'\s+', ' ', str(value or '')).strip()
    return "'" + out if out[:1] in ('=', '+', '-', '@') else out


def url_problem(url):
    """None when url is a plain https URL on genae.org; else the reason. The URL is never changed."""
    if not isinstance(url, str) or not url or re.search(r'[\s\x00-\x1f\x7f]', url):
        return 'not a single-token URL'
    try:
        p = urllib.parse.urlsplit(url)
        p.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError:
        return 'not a URL'
    if p.scheme != 'https' or not p.hostname:
        return 'not an https URL with a host'
    if p.username is not None or p.password is not None:
        return 'URL carries credentials'
    if p.hostname.lower() not in INDEX_HOSTS:
        return f"host {p.hostname} is not one of {', '.join(INDEX_HOSTS)}"
    return None


def _section(page, block):
    """(the HTML inside that block's section, the section's attributes), or None when the page carries no such block.

    A page saved from the results tab can hold one block or all four. Reading only the section asked for is what
    keeps a burial from being checked as a baptism: `gwt_genae.rows` scans whatever HTML it is given, so it is
    given one section."""
    for m in re.finditer(r'<section id="bloque-(\w+)"([^>]*)>', page or ''):
        if m.group(1) != block:
            continue
        end = page.find('</section>', m.end())
        inside = page[m.end():end if end >= 0 else len(page)]
        if '<table' not in inside and not re.search(r'data-aviso-cobertura="[^"]+"', m.group(2) or ''):
            return None            # an empty frame is not an answer for this block
        return inside, m.group(2) or ''
    return None


def section_of(page, block):
    """The HTML inside the section the site marks for that block, or None when the page carries no such block."""
    found = _section(page, block)
    return found[0] if found else None


def notice_of(page, block):
    """The site's own notice for a block it has no indexed books for, or empty when the block has a table."""
    found = _section(page, block)
    if not found or '<table' in found[0]:
        return ''
    m = re.search(r'data-aviso-cobertura="([^"]+)"', found[1])
    return m.group(1).strip() if m else ''


def block_of(page, asked='auto'):
    """The block to read: the one asked for when the page carries it, else the first one it answers with."""
    if asked != 'auto':
        return asked if section_of(page, asked) is not None else None
    for block in gwt_genae.BLOCKS:
        if section_of(page, block) is not None:
            return block
    return None


def candidates_of(page, block, url=''):
    """The rows of that one block as `gwt_genae.candidates` writes them, each marked as an index lead."""
    section = section_of(page, block)
    if section is None:
        return []
    out = []
    for cand in gwt_genae.candidates(section, block, url or gwt_genae.HOST + '/buscar'):
        cand['url'] = url            # the address the person had, or empty: never the default search address
        cand['provenance'] = PROVENANCE
        out.append(cand)
    return out


def _year_of(cand):
    for event in EVENTS:
        held = (cand.get('events') or {}).get(event) or {}
        if held.get('year'):
            return held['year']
    return ''


def _spouse_of(cand):
    return '; '.join(r.get('name', '') for r in cand.get('relatives') or [] if r.get('role') == 'spouse')


def _tsv(cands, block):
    lines = ['\t'.join(COLUMNS)]
    for c in cands:
        row = {'block': block, 'kind': c.get('role', ''), 'candidate_id': c.get('id', ''),
               'year': _year_of(c), 'phonetic': c.get('phonetic', ''), 'name': c.get('name', ''),
               'spouse': _spouse_of(c), 'date': c.get('date', ''), 'locality': c.get('locality', ''),
               'url': c.get('url', ''), 'provenance': c.get('provenance', '')}
        lines.append('\t'.join(cell(row[k]) for k in COLUMNS))
    return '\n'.join(lines) + '\n'


def _parse_args(argv):
    ap = argparse.ArgumentParser(
        prog='gwt-genae-page',
        description='Read a Genae results page a person kept from their own browser and print its rows as '
                    'citable leads. Offline: it opens no connection and never builds a URL from another field.')
    ap.add_argument('page', help='the saved page (an .html file), or - to read it from stdin')
    ap.add_argument('--block', default='auto', choices=('auto',) + gwt_genae.BLOCKS,
                    help='which block of the page to read (default: the one the page carries)')
    ap.add_argument('--url', default='',
                    help='the address the page was at, copied verbatim into every row (never built from a field)')
    ap.add_argument('--tsv', metavar='FILE', help='write the rows as TSV here (default: stdout)')
    ap.add_argument('--json', metavar='FILE', help='write the candidates as JSON here, in the shape gwt-genae-act-link reads')
    return ap.parse_args(argv)


def main(argv=None):
    a = _parse_args(argv)
    problem = url_problem(a.url) if a.url else None
    if problem:
        print(f'gwt-genae-page: --url {problem}; the rows are written with an empty url', file=sys.stderr)
        a.url = ''
    try:
        if a.page == '-':
            page = sys.stdin.read()
        else:
            with open(a.page, encoding='utf-8', errors='replace') as fh:
                page = fh.read()
    except OSError as e:
        print(f'gwt-genae-page: {e}', file=sys.stderr)
        return 2
    if not page.strip():
        print('gwt-genae-page: the page is empty', file=sys.stderr)
        return 2
    block = block_of(page, a.block)
    if block is None:
        asked = 'any block' if a.block == 'auto' else f'block {a.block!r}'
        print(f'gwt-genae-page: this is not a Genae results page with {asked}: nothing is read. '
              f'Save the page the search answered, not the form.', file=sys.stderr)
        return 1
    cands = candidates_of(page, block, a.url)
    if not cands:
        notice = notice_of(page, block)
        print(f'gwt-genae-page: block {block} holds no rows'
              + (f'; the site answered: {notice}' if notice else '') + '. Nothing is read.', file=sys.stderr)
        return 1
    tsv = _tsv(cands, block)
    if a.tsv:
        try:
            with open(a.tsv, 'w', encoding='utf-8') as fh:
                fh.write(tsv)
        except OSError as e:
            print(f'gwt-genae-page: {e}', file=sys.stderr)
            return 2
    else:
        sys.stdout.write(tsv)
    if a.json:
        try:
            with open(a.json, 'w', encoding='utf-8') as fh:
                json.dump(cands, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
        except OSError as e:
            print(f'gwt-genae-page: {e}', file=sys.stderr)
            return 2
    rows = len(cands)
    phonetic = sum(1 for c in cands if c.get('phonetic'))
    cut = gwt_genae.is_cut(rows)
    print(f'gwt-genae-page: {rows} candidate(s) from block {block}, {phonetic} of them a phonetic suggestion'
          + (f'; the block filled its first page ({rows}), so the search may hold more: narrow it' if cut else '')
          + '. Every row is an index lead: it is not the act.', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
