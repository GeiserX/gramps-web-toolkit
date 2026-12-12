"""gwt-fulltext: query URLs for the FamilySearch full-text search, and a check of a pasted image transcript.

  gwt-fulltext url --group DGS --text PHRASE [--text PHRASE ...] [--variants NAME] [--table FILE]
  gwt-fulltext variants NAME [--table FILE]
  gwt-fulltext scan FILE --name NAME [--name NAME ...] [--cutoff 0.75]
  gwt-fulltext phrase FILE --phrase PHRASE [--phrase PHRASE ...]
  gwt-fulltext transcript RESULT.json [--entities] [--header]
  gwt-fulltext filtra RESULTS.json [--lugar TEXT] [--tipo TEXT] [--desde YEAR] [--hasta YEAR] [--ark-prefix PREFIX] [--detalle]
  gwt-fulltext log HITS.csv --group DGS --image N --name NAME [--phrase PHRASE] [--note TEXT]
  gwt-fulltext log HITS.csv --group DGS --from SEEN.tsv
  gwt-fulltext arkmap-check ARKMAP [--total N]
  gwt-fulltext nuevo CANDIDATES.csv YACONSTAN.csv
  gwt-fulltext nuevo --persons PERSONS.tsv --evento Birth YACONSTAN.csv
  gwt-fulltext ingest RESULTS.json HITS.csv --group DGS [--lugar TEXT]

This tool works offline. `url` prints an address for manual use. `scan` reads a text file you saved from an image's TRANSCRIPT. The transcript is a machine reading:
a name found in a different spelling is listed as "check on the image", never as a finding. `phrase` finds a
multi-word phrase in the whole transcript and marks each hit whose words are joined by a line break or a wide
gap as doubtful: the OCR can join the last word of one column with the first of the next into a false phrase.
"""
import argparse
import csv
import datetime
import difflib
import json
import os
import re
import sys
import unicodedata
import urllib.parse

try:
    from gwt_rank import normalized_event_kind
except ModuleNotFoundError:  # run from a repository clone
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rank'))
    from gwt_rank import normalized_event_kind

BASE = 'https://www.familysearch.org/en/search/full-text/results'
SWAPS = (('b', 'v'), ('v', 'b'), ('r', 's'), ('s', 'r'), ('z', 'c'), ('c', 'z'), ('y', 'i'), ('i', 'y'), ('ll', 'y'),
         ('r', 'l'), ('l', 'r'), ('(?<!i)e', 'ie'), ('ie', 'e'),
         ('s', 'z'), ('z', 's'), ('a', 'e'), ('e', 'a'), ('un$', 'o'), ('o$', 'un'))
WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


TILDE = '\u0303'  # the combining tilde; the one after an n is part of the letter, so it stays


def without_accents(text):
    """The text without accents or cedillas, in composed form. The n with a tilde keeps its tilde."""
    out = []
    for ch in unicodedata.normalize('NFKD', text):
        if unicodedata.combining(ch) and not (ch == TILDE and out and out[-1] == 'n'):
            continue
        out.append(ch)
    return unicodedata.normalize('NFC', ''.join(out))


ARTICLES = ('la', 'el')  # the article a clerk fused with the name or wrote apart from it


VOWELS = 'aeiou'  # a doubled r only stands between vowels or at the start of a word in Spanish


def doubled(base, head=True):
    """The name with each rr made single and each single r doubled where Spanish writes it: between vowels
    or at the start of a word. Larosa and Larrosa are one name; a rr never comes before a consonant or at the end.
    With head=False the word start does not count: a word split off an article is not the start the clerk wrote."""
    out = []
    for m in re.finditer('r', base):
        before = base[m.start() - 1:m.start()]
        after = base[m.end():m.end() + 1]
        if before == 'r':
            out.append(base[:m.start()] + base[m.end():])  # an rr is also written r
        elif after and after in VOWELS and ((head and m.start() == 0) or (before and before in VOWELS)):
            out.append(base[:m.start()] + 'rr' + base[m.end():])  # a single r where rr can stand is also written rr
    return out


def articles(base):
    """The name with the article la or el split from it when the rest still has four letters or more (Larosa
    and Rosa are one name, but Elena is not la plus ena), or, for a name of one word, the article fused with
    it: fusing la onto 'de la Rosa' only makes noise, and the article never fuses onto a name that already
    starts with it (elelena is noise, but laorden is a real fused form a clerk wrote)."""
    for art in ARTICLES:
        if base.startswith(art) and len(base) >= len(art) + 4:
            return [base[len(art):]]
    if ' ' in base:
        return []
    return [art + base for art in ARTICLES if not base.startswith(art)]  # elelena and lalaura are only noise


def variants(name, basic=False):
    """The name as written, then the spellings a hurried hand or a machine reading makes, the most plausible
    first so a list cut short keeps them: the accent dropped, the one-letter changes (b/v, r/s, z/c, y/i, ll/y,
    r/l, e/ie, s/z, a/e, a final un/o, a final s added or dropped), the r doubled where a rr can stand or made
    single, and last the article fused or split and its doubled-r forms (the article never fuses onto a name
    that already starts with it, and a word split from an article never doubles its first r). A letter with an
    accent or a cedilla
    is also tried without it, and the changes are made on that form (the n with a tilde stays). The name itself
    is never merged into another spelling. With basic=True the article forms and their combined
    doubled-r spellings are left out (the quick first pass); the default is unchanged, and the order stays
    most plausible first so a list cut short by the per-turn limit drops the combined forms last."""
    written = unicodedata.normalize('NFC', name.strip().lower())
    base = without_accents(written)  # an index often drops the accent, a name with one is still the same name
    out = [written] + ([base] if base != written else [])
    for a, b in SWAPS:
        for m in re.finditer(a, base):
            out.append(base[:m.start()] + b + base[m.end():])
    out.append(base[:-1] if base.endswith('s') else base + 's')  # a final s a clerk added or dropped
    out.extend(doubled(base))
    if basic:
        return out  # the quick first pass stops here; a negative from it is only PARTIAL
    fused = articles(base)
    out.extend(fused)
    for f in fused:
        out.extend(doubled(f, head=False))
    return out


def table_variants(path, name):
    """The spellings a local JSON table (the gwt-fetch variants format) lists for the name; the key ignores case."""
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError('the variants table is a JSON object of name: [spellings]: ' + path)
    out = []
    for key, spellings in data.items():
        if key.strip().lower() != name.strip().lower():
            continue
        if not isinstance(spellings, list) or not all(isinstance(x, str) for x in spellings):
            raise ValueError('the spellings of ' + key + ' must be a list of strings')
        out.extend(x.strip().lower() for x in spellings if x.strip())
    return out


def warn_basic_pass(cmd):
    """A first pass with --variants-basic never grounds a firm negative: say so on stderr."""
    print('variants: basic; a negative from this pass is PARTIAL, never firme (' + cmd + ')', file=sys.stderr)


def all_variants(name, table=None, basic=False):
    """The letter changes first, then the spellings from the table, each once."""
    found = variants(name, basic)
    if table:
        found += table_variants(table, name)
    return list(dict.fromkeys(found))


def query_url(group, text):
    if not re.fullmatch(r'\d{9}', group):
        raise ValueError('the DGS number is nine digits, leading zeros included: ' + group)
    return BASE + '?' + urllib.parse.urlencode({'q.groupName': group, 'q.text': text})


def scan(lines, names, cutoff):
    hits = []
    for number, line in enumerate(lines, 1):
        for word in WORD.findall(line):
            hits.extend(match_word(number, word, names, cutoff))
    return hits


def phrase_hits(text, phrase):
    """Each place the phrase's words appear in order, adjacent but for whitespace: (line, kind, phrase, why).
    kind is 'exact' when single spaces on one line join the words, 'doubtful' when a line break or a wider gap
    does: the OCR may have joined two columns into one false phrase."""
    words = phrase.split()
    if not words:
        raise ValueError('the phrase needs at least one word')
    pat = re.compile(r'\b' + r'(\s+)'.join(re.escape(w) for w in words) + r'\b', re.IGNORECASE)
    hits = []
    for m in pat.finditer(text):
        gaps = m.groups()
        why = '+'.join(dict.fromkeys('line break' if '\n' in g else 'wide gap' for g in gaps if g != ' '))
        hits.append((text.count('\n', 0, m.start()) + 1, 'doubtful' if why else 'exact', ' '.join(words), why))
    return hits


def match_word(number, word, names, cutoff):
    found = []
    for name in names:
        low = word.lower()
        if low == name.lower():
            found.append((number, 'exact', word, name))
        elif difflib.SequenceMatcher(None, low, name.lower()).ratio() >= cutoff:
            found.append((number, 'check on the image', word, name))
    return found


LOG_COLUMNS = ('group', 'image', 'name', 'phrase', 'note')


def log_key(group, image, name):
    return (group.strip(), image.strip(), name.strip().lower())


def log_rows(path):
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return []
    with open(path, encoding='utf-8-sig', newline='') as fh:
        reader = csv.DictReader(fh, strict=True)
        if tuple(reader.fieldnames or ()) != LOG_COLUMNS:
            raise ValueError('not a hits file (columns ' + ','.join(LOG_COLUMNS) + '): ' + path)
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError('a hits row does not match the header')
        return rows


def log_add(path, new):
    """Append the rows whose (group, image, name) is not in the file yet; return (added, skipped)."""
    rows = log_rows(path)
    seen = {log_key(r['group'], r['image'], r['name']) for r in rows}
    fresh, skipped = [], []
    for row in new:
        key = log_key(row['group'], row['image'], row['name'])
        (skipped if key in seen else fresh).append(row)
        seen.add(key)
    if fresh:
        fresh_file = not rows and not os.path.exists(path)
        fresh_file = fresh_file or (os.path.exists(path) and os.path.getsize(path) == 0)
        needs_newline = False
        if not fresh_file:
            with open(path, 'rb') as existing:
                existing.seek(-1, os.SEEK_END)
                needs_newline = existing.read(1) not in (b'\r', b'\n')
        with open(path, 'a', encoding='utf-8', newline='') as fh:
            if needs_newline:
                fh.write('\r\n')
            writer = csv.DictWriter(fh, fieldnames=LOG_COLUMNS)
            if fresh_file:
                writer.writeheader()
            writer.writerows(fresh)
    return fresh, skipped


def cmd_log(args):
    if not re.fullmatch(r'\d{9}', args.group):
        raise ValueError('the DGS number is nine digits, leading zeros included: ' + args.group)
    new = []
    if args.src:
        with open(args.src, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            for number, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                cells = line.rstrip('\n').split('\t')
                if len(cells) < 2 or not cells[0].strip().isdigit() or not cells[1].strip():
                    raise ValueError(f'line {number}: want image, name, phrase, note separated by tabs')
                cells += [''] * (4 - len(cells))
                new.append(dict(zip(LOG_COLUMNS, [args.group] + cells[:4])))
    else:
        if not args.image or not args.name:
            raise ValueError('give --image and --name, or --from FILE')
        if not args.image.isdigit():
            raise ValueError('the image is a number: ' + args.image)
        new.append(dict(zip(LOG_COLUMNS, [args.group, args.image, args.name, args.phrase, args.note])))
    fresh, skipped = log_add(args.csv, new)
    for row in fresh:
        print(f"added\t{row['image']}\t{row['name']}")
    for row in skipped:
        print(f"already logged\t{row['image']}\t{row['name']}")
    return 0 if fresh else 1


YEAR = re.compile(r'\b(1[4-9]\d\d)\b')


def plain(text):
    text = unicodedata.normalize('NFD', (text or '').lower())
    return ''.join(c for c in text if unicodedata.category(c) != 'Mn')


def cmd_ingest(args):
    if not re.fullmatch(r'\d{9}', args.group):
        raise ValueError('the DGS number is nine digits, leading zeros included: ' + args.group)
    with open(args.results, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        data = json.load(fh)
    results = data.get('results') if isinstance(data, dict) else None
    if not isinstance(results, list):
        raise ValueError('not a sweep result: want a JSON object with a results list')
    new = []
    for r in results:
        if not isinstance(r, dict) or not all(isinstance(r.get(k), str) and r[k].strip() for k in ('id', 'query')):
            raise ValueError('each result needs a nonempty text id and query')
        if any(r.get(k) is not None and not isinstance(r[k], str) for k in ('recordType', 'recordPlace', 'fragment')):
            raise ValueError('recordType, recordPlace and fragment must be text or null')
        if args.lugar and plain(args.lugar) not in plain(r.get('recordPlace')):
            continue
        fragment = ' '.join((r.get('fragment') or '').split())
        found = YEAR.search(fragment)
        note = ' | '.join(x for x in (r.get('recordType') or '', ('year in text ' + found.group(1)) if found else '',
                                       fragment[:160]) if x)
        new.append({'group': args.group, 'image': str(r['id']), 'name': r['query'], 'phrase': 'sweep', 'note': note})
    fresh, skipped = log_add(args.csv, new)
    print(f'added {len(fresh)}, already logged {len(skipped)}')
    if not fresh:
        return 1
    return 0


ARKMAP_HEADERS = ('image', 'imagen', 'im', 'n', 'num', 'number', 'numero')  # the first column name of a header line


def arkmap_entries(path):
    """The (place, image text, reference) rows of an arkmap TSV or of a JSON object of image number to reference.
    The first line is skipped only when its first column is the name of a column (image, imagen, number...);
    any other first line is a row, so a bad number there is reported."""
    with open(path, encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004
        text = fh.read()
    if text.lstrip()[:1] in ('{', '['):
        # Preserve repeated image keys for the same duplicate check as a TSV. JSON arrays stay lists.
        data = json.loads(text, object_pairs_hook=tuple)
        if not isinstance(data, tuple):
            raise ValueError('a JSON map is an object of image number to reference: ' + str(path))
        if any(v is not None and not isinstance(v, str) for _, v in data):
            raise ValueError('JSON map references must be text or null')
        return [('key ' + k, k, '' if v is None else str(v)) for k, v in data]
    rows = []
    for number, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        parts = raw.split('\t')
        if number == 1 and parts[0].strip().lower() in ARKMAP_HEADERS:
            continue
        rows.append(('line ' + str(number), parts[0], parts[1] if len(parts) > 1 else ''))
    return rows


def arkmap_gaps(seen, top):
    """The image numbers from 1 to top that are not in seen, as ranges: '3', '7-9'."""
    gaps, prev = [], 0
    for n in sorted(x for x in seen if x <= top) + [top + 1]:
        if n > prev + 1:
            gaps.append(str(prev + 1) if n == prev + 2 else str(prev + 1) + '-' + str(n - 1))
        prev = n
    return gaps


def arkmap_problems(rows, total=None):
    """One sentence per problem of an arkmap: an image number that is not a whole number or is below 1 or above
    the total, an image without a reference, an image number twice, a reference on two images, and the numbers
    missing between 1 and the total (or the highest number). An empty list means the map is whole."""
    problems, seen, refs = [], {}, {}
    for where, text, ref in rows:
        if not re.fullmatch(r'[0-9]+', text):
            problems.append(where + ': the image number is not a whole number: ' + repr(text))
            continue
        n = int(text)
        if n < 1:
            problems.append(where + ': image number ' + str(n) + ' is below 1')
            continue
        if total and n > total:
            problems.append(where + ': image ' + str(n) + ' is above the total ' + str(total))
        if not ref.strip():
            problems.append(where + ': image ' + str(n) + ' has no reference')
        elif ref != ref.strip():
            problems.append(where + ': the reference of image ' + str(n) + ' has spaces around it')
        if n in seen:
            problems.append(where + ': image ' + str(n) + ' is repeated (first at ' + seen[n] + ')')
        else:
            seen[n] = where
        if ref.strip() and refs.setdefault(ref, n) != n:
            problems.append(where + ': the reference of image ' + str(n) + ' is also the one of image ' + str(refs[ref]))
    if not seen and not problems:
        problems.append('the map has no rows')
    top = total or max(seen, default=0)
    gaps = arkmap_gaps(seen, top) if seen else []
    if gaps:
        problems.append('images missing: ' + ', '.join(gaps))
    return problems


def cmd_arkmap_check(args):
    if args.total is not None and args.total < 1:
        raise ValueError('--total is at least 1')
    rows = arkmap_entries(args.arkmap)
    problems = arkmap_problems(rows, args.total)
    for line in problems:
        print(line)
    if not problems:
        print('ok ' + str(len(rows)) + ' images')
    return 1 if problems else 0


def cmd_url(args):
    texts = list(args.text)
    if args.variants:
        texts.extend(variants(args.variants, args.variants_basic))
        if args.table:
            texts.extend(table_variants(args.table, args.variants))
    if args.variants and args.variants_basic:
        warn_basic_pass('url')
    for text in dict.fromkeys(texts):
        print(query_url(args.group, text))
    return 0


def cmd_variants(args):
    print('\n'.join(all_variants(args.name, args.table, args.variants_basic)))
    if args.variants_basic:
        warn_basic_pass('variants')
    return 0


def cmd_phrase(args):
    with open(args.file, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        text = fh.read()
    hits = []
    for phrase in args.phrase:
        hits.extend(phrase_hits(text, phrase))
    if not hits:
        return 1
    hits.sort(key=lambda h: (h[0], h[2]))
    for line, kind, phrase, why in hits:
        print(f'{line}\t{kind}\t{phrase}\t{why or "-"}')
    return 0


def cmd_scan(args):
    with open(args.file, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        lines = fh.read().splitlines()
    hits = scan(lines, args.name, args.cutoff)
    for number, kind, word, name in hits:
        print(f'{number}\t{kind}\t{word}\t{name}\t{lines[number - 1].strip()}')
    return 0 if hits else 1


JOIN_TIGHT = (',', '.', ';', ':', ')', '!', '?')
JOIN_OPEN = ('¿', '¡', '(')


def sls_stuff(data):
    """The `stuff` object of a saved image-records answer, bare or inside a saved envelope ({"json": ...})."""
    if isinstance(data, dict) and isinstance(data.get('json'), dict):
        data = data['json']
    stuff = data.get('stuff') if isinstance(data, dict) else None
    if not isinstance(stuff, dict) or not isinstance(stuff.get('regions'), list):
        raise ValueError('not an image-records answer: want a JSON object with stuff.regions')
    return stuff


def sls_header(stuff):
    """The image's own properties as a name -> value dict (image id, collection, creator, custodian)."""
    meta = stuff.get('metadata')
    props = meta.get('properties') if isinstance(meta, dict) else None
    out = {}
    for prop in props if isinstance(props, list) else []:
        if isinstance(prop, dict) and isinstance(prop.get('name'), str):
            out[prop['name']] = str(prop.get('value', ''))
    return out


def sls_lines(stuff):
    """[(line text, [token, ...])] in the answer's own reading order: regions, then lines, then tokens.

    A token with no text is skipped; a comma or full stop is joined to the word before it, and an opening mark to the word after it.
    """
    out = []
    for region in stuff['regions']:
        for line in region.get('lines', []) if isinstance(region, dict) else []:
            tokens = [t for t in (line.get('tokens', []) if isinstance(line, dict) else [])
                      if isinstance(t, dict) and isinstance(t.get('text'), str) and t['text'].strip()]
            text = ''
            for tok in tokens:
                word = tok['text'].strip()
                text += word if (not text or word in JOIN_TIGHT or text[-1] in JOIN_OPEN) else ' ' + word
            if text:
                out.append((text, tokens))
    return out


def cmd_transcript(args):
    try:
        with open(args.result, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ValueError(f'{args.result} is not complete JSON ({exc.msg}): a capture cut short cannot be read') from exc
    stuff = sls_stuff(data)
    lines = sls_lines(stuff)
    if args.header:
        props = sls_header(stuff)
        for name in ('FS_IMAGE_ID', 'FS_IMAGE_APID', 'GROUP_APID', 'FS_COLLECTION_ID', 'CREATOR', 'CUSTODIAN'):
            value = props.get(name)
            if value:
                print(f'# {name}: {value}')
    if not lines:
        print('gwt-fulltext: the image has no transcription (an empty answer is the answer)', file=sys.stderr)
        return 1
    for number, (text, tokens) in enumerate(lines, 1):
        if not args.entities:
            print(text)
            continue
        for tok in tokens:
            if tok.get('type'):
                print(f"{number}\t{tok['type']}\t{tok.get('subType') or '-'}\t{tok['text'].strip()}\t{tok.get('orig') or '-'}")
    return 0


def parse_years(text):
    """The first and last four-digit year of a date range like '1963-1974', or (None, None) when there are none."""
    years = [int(y) for y in re.findall(r'(?<!\d)(1[4-9]\d\d|20\d\d)(?!\d)', text or '')]
    return (min(years), max(years)) if years else (None, None)


def entry_row(entry):
    """One results entry as a flat row: image ARK, date range, act type, place and the collapsed transcript."""
    content = entry.get('content') or {}
    return {
        'id': str(entry.get('id') or ''),
        'date': str(content.get('recordDate') or ''),
        'type': str(content.get('recordType') or ''),
        'place': str(content.get('recordPlace') or ''),
        'text': ' '.join(str(content.get('textDocument') or '').split()),
    }


def cmd_filtra(args):
    with open(args.file, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        data = json.load(fh)
    entries = data.get('entries') if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError('not a saved results answer (no entries list): ' + args.file)
    kept = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        row = entry_row(entry)
        if args.lugar and args.lugar.lower() not in row['place'].lower():
            continue
        if args.tipo and args.tipo.lower() not in row['type'].lower():
            continue
        if args.ark_prefix and not row['id'].startswith(args.ark_prefix):
            continue
        if args.desde or args.hasta:
            low, high = parse_years(row['date'])
            if low is None:
                continue
            if args.hasta and low > args.hasta:
                continue
            if args.desde and high < args.desde:
                continue
        kept.append(row)
    for row in kept:
        line = '\t'.join([row['id'], row['date'], row['type'], row['place']])
        if args.detalle:
            line += '\t' + row['text'][:160]
        print(line)
    print(f'gwt-fulltext: {len(kept)} of {len(entries)} entries kept', file=sys.stderr)
    return 0 if kept else 1


CRUZAR_COLUMNS = ('familia_id', 'padre_id', 'padre_nombre', 'padre_apellidos', 'madre_id', 'madre_nombre',
                  'madre_apellidos', 'boda_anio', 'boda_lugar', 'boda_evento_id', 'n_hijos', 'lado')
CRUZAR_STATES = ('consta con IDs', 'consta sin IDs')


def cruzar(rows, name, table=None):
    """Families of a couples index whose father or mother surname is the name or one of its spellings.
    Returns (state, via, [rows]) groups, one per pair of parents. A word of the surname field must equal a spelling
    (accents and case ignored); a part of a word does not count. A name of several words (Sefra Meyra) matches
    the same words in a row, with at most one of them a spelling. State is 'consta con IDs' when a family of the
    group has both parent IDs, else 'consta sin IDs'. The wedding event is a separate fact: see has_event."""
    words = WORD.findall(plain(name))
    if not words:
        raise ValueError('the surname has no letters: ' + name)
    spellings = [{plain(v) for v in all_variants(w, table)} for w in words]  # the table is keyed by one word
    groups = {}
    for row in rows:
        via = ''
        for field in ('padre_apellidos', 'madre_apellidos'):
            tokens = WORD.findall(plain(row.get(field)))
            for k in range(len(tokens) - len(words) + 1):
                window = tokens[k:k + len(words)]
                changed = [t for t, w in zip(window, words) if t != w]
                if len(changed) <= 1 and all(t in sp for t, sp in zip(window, spellings)):
                    via = via or ('variante ' + ' '.join(window) if changed else 'exacto')
        if not via:
            continue
        pair = (row.get('padre_id') or '', row.get('madre_id') or '')
        key = pair if all(pair) else ('familia', row.get('familia_id') or '')
        entry = groups.setdefault(key, [via, []])
        if entry[0] != 'exacto' and via == 'exacto':
            entry[0] = via
        entry[1].append(row)
    out = []
    for entry in groups.values():
        rows_ = entry[1]
        full = any(r.get('padre_id') and r.get('madre_id') for r in rows_)
        out.append((CRUZAR_STATES[0] if full else CRUZAR_STATES[1], entry[0], rows_))
    out.sort(key=lambda g: (CRUZAR_STATES.index(g[0]), g[2][0].get('familia_id') or ''))
    return out


def has_event(rows):
    """'con evento' when a family of the group has a wedding event ID, else 'sin evento'."""
    return 'con evento' if any(r.get('boda_evento_id') for r in rows) else 'sin evento'


def cmd_cruzar(args):
    with open(args.index, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
        reader = csv.DictReader(fh)
        missing = [c for c in CRUZAR_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError('not a couples index, missing columns: ' + ', '.join(missing))
        rows = list(reader)
    groups = cruzar(rows, args.name, args.table)
    if not groups:
        print('no consta\t' + args.name)
        return 1
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(('estado', 'via', 'boda') + CRUZAR_COLUMNS)
    for state, via, members in groups:
        for r in members:
            writer.writerow((state, via, has_event(members)) + tuple(r.get(c) or '' for c in CRUZAR_COLUMNS))
    return 0


YA_COLUMNS = ('persona_id', 'persona', 'evento', 'anio', 'fecha', 'lugar', 'evento_id')
CANDIDATE_COLUMNS = ('persona', 'evento', 'anio')
BIRTH_KINDS = ('birth', 'baptism', 'christening')  # one person, one start of life: told apart by a person
NUEVO_OUT = ('estado', 'motivo', 'persona', 'evento', 'anio', 'fecha', 'lugar', 'evento_id', 'ya_persona_id',
             'ya_evento_id')


def read_table(path, needed, what):
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
        reader = csv.DictReader(fh)
        lacking = [c for c in needed if c not in (reader.fieldnames or [])]
        if lacking:
            raise ValueError('not ' + what + ', missing columns: ' + ', '.join(lacking))
        return list(reader)


def person_words(text):
    return frozenset(WORD.findall(plain(text)))


def full_date(text, year):
    """True when text is a real year-month-day date in that year: the only date precise enough to tell namesakes apart."""
    m = re.fullmatch(r'([0-9]{4})-([0-9]{2})-([0-9]{2})', text)
    if not m:
        return False
    return iso_date(m.group(3) + '/' + m.group(2) + '/' + m.group(1), int(year)) == text  # a real day in that year


def nuevo_state(cand, known):
    """Compare one candidate act with the acts the tree already holds. Returns (state, reason, known row or None).
    'ya consta' only with meaningful corroboration: the candidate has the event ID of a known act, or the same
    person (the same words of the name, in any order, at least two of them), the same kind of act and the same
    complete date (year-month-day on both sides), with no place that contradicts it. 'revisar' when the person
    and the kind of act match but that is not enough (a one-word name, a year or a partial date only) or
    something differs (another year, a date or a place that disagrees, an empty year), or when the name is the
    same plus more words in the same year. Else 'nuevo'. A namesake born the same year is never hidden."""
    cid = (cand.get('evento_id') or '').strip()
    if cid:
        for row in known:
            if (row.get('evento_id') or '').strip() == cid:
                return 'ya consta', 'mismo evento_id', row
    who = person_words(cand['persona'])
    kind = plain(cand['evento']).strip()
    year = (cand['anio'] or '').strip()
    if not re.fullmatch(r'\d{4}', year):
        raise ValueError('the year must be four digits: ' + year + ' (' + cand['persona'].strip() + ')')
    if kind == 'unclassified':
        return 'revisar', 'tipo de acto sin clasificar; revisar el indice', None
    review = None
    for row in known:
        rkind = plain(row.get('evento')).strip()
        if rkind != kind:
            if kind in BIRTH_KINDS and rkind in BIRTH_KINDS and who and person_words(row.get('persona')) == who:
                byear = (row.get('anio') or '').strip()
                if byear.isdigit() and abs(int(byear) - int(year)) <= 1:
                    review = review or ('revisar', 'mismo nombre, nacimiento y bautismo', row)
            continue
        other = person_words(row.get('persona'))
        if not who or not other:
            continue
        ryear = (row.get('anio') or '').strip()
        if who == other:
            if ryear != year:
                reason = 'mismo nombre y acto, anio vacio en ya-constan' if not ryear else 'mismo nombre y acto, otro anio'
                review = review or ('revisar', reason, row)
                continue
            cdate, rdate = (cand.get('fecha') or '').strip(), (row.get('fecha') or '').strip()
            if cdate and rdate and not (cdate.startswith(rdate) or rdate.startswith(cdate)):
                review = review or ('revisar', 'mismo nombre, acto y anio, otra fecha', row)
                continue
            cplace, rplace = plain(cand.get('lugar')).strip(), plain(row.get('lugar')).strip()
            if cplace and rplace and cplace != rplace:
                review = review or ('revisar', 'mismo nombre, acto y anio, otro lugar', row)
                continue
            if len(who) < 2:
                review = review or ('revisar', 'nombre de una palabra, mismo acto y anio', row)
                continue
            if not (full_date(cdate, year) and cdate == rdate):
                review = review or ('revisar', 'mismo nombre, acto y anio, sin fecha completa', row)
                continue
            return 'ya consta', 'mismo nombre, acto y fecha completa', row
        if ryear == year and min(len(who), len(other)) >= 2 and (who < other or other < who):
            review = review or ('revisar', 'nombre parcial, mismo acto y anio', row)
    return review or ('nuevo', 'sin acto parecido en ya-constan', None)


def iso_date(text, year):
    """A day-month-year date as year-month-day, or '' when it is not a real day or its year is not the event year."""
    m = re.fullmatch(r'\s*([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})\s*', text or '')
    if not m or int(m.group(3)) != year:
        return ''
    try:
        datetime.date(year, int(m.group(2)), int(m.group(1)))
    except ValueError:
        return ''  # 45/13/1773 is not a day
    return '%04d-%02d-%02d' % (year, int(m.group(2)), int(m.group(1)))


def normalized_rows(data):
    """One candidate act per event of a normalized candidates object ({"candidates": [...]}, the shape gwt-rank
    reads): the name, the event key with a capital (birth is Birth), the year, the place and, when the candidate
    has a single event, its date. Returns (rows, skipped): an event with no four-digit year (or a range of years),
    or a candidate with no name, is skipped and counted."""
    if type(data) is not dict or type(data.get('candidates')) is not list:
        raise ValueError('not a candidates file: expected an object with a candidates list')
    rows, skipped = [], 0
    for cand in data['candidates']:
        events = cand.get('events') if type(cand) is dict else None
        if not events or type(events) is not dict:
            skipped += 1  # a candidate with no events is counted, not lost
            continue
        for kind, ev in events.items():
            year = str(ev.get('year') or '') if type(ev) is dict else ''
            name = str(cand.get('name') or '').strip()
            if type(ev) is dict and ev.get('year_to') not in (None, ev.get('year')):
                year = ''  # a range of years is not one year
            if not name or not re.fullmatch(r'[0-9]{4}', year):
                skipped += 1
                continue
            date = iso_date(cand.get('date'), int(year)) if len(events) == 1 else ''
            kind = normalized_event_kind(cand, kind)
            rows.append({'persona': name, 'evento': str(kind).capitalize(), 'anio': year, 'fecha': date,
                         'lugar': str(ev.get('place') or '').strip(), 'evento_id': ''})
    return rows, skipped


def candidate_rows(path):
    """The candidate acts of a CSV (persona, evento, anio ...) or of a normalized candidates JSON file."""
    with open(path, encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004
        text = fh.read()
    if text.lstrip().startswith(('{', '[')):
        rows, skipped = normalized_rows(json.loads(text))
        return rows, skipped, True
    return read_table(path, CANDIDATE_COLUMNS, 'a candidates file'), 0, False


PERSON_EVENTS = {'birth': 'Birth', 'baptism': 'Baptism', 'christening': 'Christening', 'marriage': 'Marriage',
                 'death': 'Death'}
_STATE_RANK = {'ya consta': 0, 'revisar': 1, 'nuevo': 2}


def _parent_hit(row, known):
    """The ya-constan row of a parent already in the tree, or None. A parent is the father or mother column, or
    one of the names `parents` joins with ' / ' (the index gives no sex there). The match is the same word set in
    any order, and a name shorter than two words never matches: 'Rosa' alone is noise."""
    names = [row.get('father') or '', row.get('mother') or ''] + (row.get('parents') or '').split(' / ')
    wants = [person_words(n) for n in names]
    wants = [w for w in wants if len(w) >= 2]
    if not wants:
        return None
    for k in known:
        who = person_words(k.get('persona'))
        if who and who in wants:
            return k
    return None


def person_results(path, evento, known):
    """One answer per person of a persons.tsv that gwt-read writes, crossed with ya-constan as the event `evento`.
    Returns (results, skipped): results are (row, state, reason, known row, arks). A years range is tried at both
    ends and the better state kept; a person with no year or an unreadable one is `revisar`, never `nuevo`; a person
    with no name is skipped and counted. The places are not compared: a person holds the places of every record."""
    with open(path, encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004
        lines = [l.rstrip('\n').split('\t') for l in fh if l.strip()]
    if not lines or lines[0][:3] != ['name', 'years', 'father']:
        raise ValueError(path + ': not a persons.tsv (header missing); nothing crossed')
    head = lines[0]
    results, skipped = [], 0
    for line in lines[1:]:
        row = dict(zip(head, line + [''] * (len(head) - len(line))))
        name = (row.get('name') or '').strip()
        if not person_words(name):
            skipped += 1
            continue
        cand = {'persona': name, 'evento': evento, 'anio': '', 'fecha': '', 'lugar': '', 'evento_id': ''}
        m = re.fullmatch(r'\s*([0-9]{4})(?:\s*-\s*([0-9]{4}))?\s*', row.get('years') or '')
        arks = row.get('arks') or ''
        if not m:
            cand['anio'] = (row.get('years') or '').strip()
            reason = 'sin anio: nada que cruzar' if not cand['anio'] else 'anio ilegible'
            results.append((cand, 'revisar', reason, None, arks))
            continue
        best = None
        for year in dict.fromkeys((m.group(1), m.group(2) or m.group(1))):
            got = nuevo_state(dict(cand, anio=year), known)
            if best is None or _STATE_RANK[got[0]] < _STATE_RANK[best[0][0]]:
                best = (got, year)
        cand['anio'] = best[1]
        got = best[0]
        if got[0] == 'nuevo':
            hit = _parent_hit(row, known)
            if hit is not None:
                pid = (hit.get('persona_id') or '').strip()
                label = (hit.get('persona') or '').strip() + (' (' + pid + ')' if pid else '')
                got = ('revisar', 'un progenitor ya consta: ' + label, None)
        results.append((cand,) + got + (arks,))
    return results, skipped


def cmd_nuevo_persons(args):
    if len(args.files) != 1 or not args.evento:
        raise ValueError('with --persons give one file, the ya-constan CSV, and --evento (Birth, Baptism, Christening, Marriage or Death)')
    kind = PERSON_EVENTS.get(plain(args.evento).strip())
    if not kind:
        raise ValueError('--evento must be Birth, Baptism, Christening, Marriage or Death: ' + args.evento)
    known = read_table(args.files[0], YA_COLUMNS, 'a ya-constan file')
    results, nameless = person_results(args.persons, kind, known)
    tally = {'ya consta': 0, 'revisar': 0, 'nuevo': 0}
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(NUEVO_OUT + ('arks',))
    for cand, state, reason, row, arks in results:
        tally[state] += 1
        writer.writerow((state, reason) + tuple(cand[c] for c in ('persona', 'evento', 'anio', 'fecha', 'lugar', 'evento_id'))
                        + ((row.get('persona_id') or '', row.get('evento_id') or '') if row else ('', '')) + (arks,))
    print('gwt-fulltext: ' + str(len(results)) + ' people as ' + kind + ': ' + str(tally['ya consta']) + ' ya consta, '
          + str(tally['revisar']) + ' revisar, ' + str(tally['nuevo']) + ' nuevo', file=sys.stderr)
    if nameless:
        print('gwt-fulltext: ' + str(nameless) + ' people skipped: no name', file=sys.stderr)
    return 0


def cmd_nuevo(args):
    if args.persons:
        return cmd_nuevo_persons(args)
    if len(args.files) != 2 or args.evento:
        raise ValueError('give the candidates file and the ya-constan CSV (--evento is only for --persons)')
    args.candidates, args.known = args.files
    known = read_table(args.known, YA_COLUMNS, 'a ya-constan file')
    cands, skipped, from_json = candidate_rows(args.candidates)
    tally = {'ya consta': 0, 'revisar': 0, 'nuevo': 0}
    results = [(cand,) + nuevo_state(cand, known) for cand in cands]  # a bad year stops before any row is printed
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(NUEVO_OUT)
    for cand, state, reason, row in results:
        tally[state] += 1
        writer.writerow((state, reason) + tuple((cand.get(c) or '').strip() for c in
                                                ('persona', 'evento', 'anio', 'fecha', 'lugar', 'evento_id'))
                        + ((row.get('persona_id') or '', row.get('evento_id') or '') if row else ('', '')))
    print('gwt-fulltext: ' + str(len(cands)) + ' candidates: ' + str(tally['ya consta']) + ' ya consta, '
          + str(tally['revisar']) + ' revisar, ' + str(tally['nuevo']) + ' nuevo', file=sys.stderr)
    if from_json and tally['ya consta']:
        print('gwt-fulltext: note: a candidate match is a reading lead; verify the original before treating it as the same act', file=sys.stderr)
    if skipped:
        print('gwt-fulltext: ' + str(skipped) + ' events skipped: no name, no events or no four-digit year', file=sys.stderr)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-fulltext', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    u = sub.add_parser('url', help='the full-text search address for a group and a phrase')
    u.add_argument('--group', required=True, help='the DGS number of the film, nine digits')
    u.add_argument('--text', action='append', default=[], help='a phrase to search (repeatable)')
    u.add_argument('--variants', default='', help='also one address per spelling variant of this surname')
    u.add_argument('--table', help='a JSON file of name: [spellings] whose entry for --variants is added')
    u.add_argument('--variants-basic', action='store_true', help='quick first pass without the article spellings; a negative from it is PARTIAL')
    u.set_defaults(fn=cmd_url)
    v = sub.add_parser('variants', help='spelling variants of a name')
    v.add_argument('name')
    v.add_argument('--table', help='a JSON file of name: [spellings] whose entry for the name is added')
    v.add_argument('--variants-basic', action='store_true', help='quick first pass without the article spellings; a negative from it is PARTIAL')
    v.set_defaults(fn=cmd_variants)
    s = sub.add_parser('scan', help='where the names appear in a saved image transcript')
    s.add_argument('file')
    s.add_argument('--name', action='append', required=True, help='a name to look for (repeatable)')
    s.add_argument('--cutoff', type=float, default=0.75, help='how close a word must be to count as a doubtful reading')
    s.set_defaults(fn=cmd_scan)
    p = sub.add_parser('phrase', help='where a phrase appears in a saved transcript; a line break or wide gap between its words marks the hit doubtful')
    p.add_argument('file')
    p.add_argument('--phrase', action='append', required=True, help='a phrase to look for (repeatable)')
    p.set_defaults(fn=cmd_phrase)
    t = sub.add_parser('transcript', help='the plain text lines of a saved image-records answer, ready for scan and phrase; --entities lists its tagged names')
    t.add_argument('result')
    t.add_argument('--entities', action='store_true', help='print one line per tagged token: line, type, subtype, text, the OCR original')
    t.add_argument('--header', action='store_true', help='first print the image id, collection, creator and custodian as # lines')
    t.set_defaults(fn=cmd_transcript)
    f = sub.add_parser('filtra', help='keep only the entries of a saved results answer that match a place, act type, years or ARK prefix')
    f.add_argument('file', help='the search answer saved as JSON (it has an entries list)')
    f.add_argument('--lugar', default='', help='keep entries whose place contains this text, ignoring case')
    f.add_argument('--tipo', default='', help='keep entries whose act type contains this text, ignoring case')
    f.add_argument('--desde', type=int, default=0, help='drop entries whose date range ends before this year')
    f.add_argument('--hasta', type=int, default=0, help='drop entries whose date range starts after this year')
    f.add_argument('--ark-prefix', dest='ark_prefix', default='', help='keep entries whose image ARK starts with this prefix')
    f.add_argument('--detalle', action='store_true', help='add the first 160 characters of the transcript to each row')
    f.set_defaults(fn=cmd_filtra)
    g = sub.add_parser('log', help='add a hit you have seen to a CSV, skipping one already there')
    g.add_argument('csv')
    g.add_argument('--group', required=True, help='the DGS number of the film, nine digits')
    g.add_argument('--image', help='the image number the hit is on')
    g.add_argument('--name', help='the name that was found')
    g.add_argument('--phrase', default='', help='the phrase that was searched')
    g.add_argument('--note', default='', help='a short note')
    g.add_argument('--from', dest='src', help='a tab-separated file of image, name, phrase, note lines instead of one hit')
    g.set_defaults(fn=cmd_log)
    i = sub.add_parser('ingest', help='add the hits of a saved sweep result to a hits CSV, skipping repeats')
    i.add_argument('results')
    i.add_argument('csv')
    i.add_argument('--group', required=True, help='the DGS number of the film, nine digits')
    i.add_argument('--lugar', help='keep only results whose record place contains this text (accents and case ignored)')
    i.set_defaults(fn=cmd_ingest)
    c = sub.add_parser('cruzar', help='which families of a couples index carry a surname or one of its spellings: consta con IDs, consta sin IDs or no consta')
    c.add_argument('index', help='the couples index CSV (familia_id, padre_id, padre_apellidos, madre_id, ... boda_evento_id)')
    c.add_argument('name', help='the surname to look for')
    c.add_argument('--table', help='a JSON file of name: [spellings] whose entry for the name is added')
    c.set_defaults(fn=cmd_cruzar)
    n = sub.add_parser('nuevo', help='before marking an act as new: does the tree already hold it? ya consta, revisar or nuevo for each candidate')
    n.add_argument('files', nargs='+', help='a CSV of candidate acts (persona, evento, anio; optional fecha, lugar, evento_id) or a '
                   'normalized candidates JSON file, then the ya-constan CSV (persona_id, persona, evento, anio, fecha, lugar, '
                   'evento_id); with --persons only the ya-constan CSV')
    n.add_argument('--persons', help='a persons.tsv of gwt-read in place of the candidates file: one answer per person')
    n.add_argument('--evento', help='with --persons, the event every person is crossed as: Birth, Baptism, Christening, Marriage or Death')
    n.set_defaults(fn=cmd_nuevo)
    m = sub.add_parser('arkmap-check', help='check an arkmap before a scan: gaps, repeated numbers or references, numbers out of range')
    m.add_argument('arkmap', help='the arkmap TSV (image number, reference) or a JSON object of image number to reference')
    m.add_argument('--total', type=int, help='the number of images of the film, to catch numbers above it and a missing tail')
    m.set_defaults(fn=cmd_arkmap_check)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError, csv.Error) as exc:
        print('gwt-fulltext:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
