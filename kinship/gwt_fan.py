#!/usr/bin/env python3
"""gwt-fan: a fan chart of the direct ancestors of one person, as an SVG, offline and read-only.

  gwt-fan --dump DUMP.json[.gz] --root I1 --out fan.svg [--generations 12] [--new NEW.txt] [--theme dark|light]
          [--mobile | --compact] [--root-label LABEL] [--table fan.tsv]

The root is always the centre. Ring 1 holds the parents, ring 2 the grandparents, and so on. Each cell is one place of
the Sosa numbering (the father of n is 2n, the mother 2n+1); the number is only in the hover text and the table. Rings 1
to 3 write the tree id, the name and the years; from ring 4 the name and the years. The four lines of the
grandparents get four colours, lighter ring by ring. Ancestors named in --new (a text file of tree ids or Sosa
numbers, one per line or separated by commas or spaces) are drawn in amber. A grey cell is a gap: the child is known
and the parent is not. A person met on two lines keeps one dashed cell on each. The image carries its own legend, the counts of known and new direct ancestors per ring and
the date of the dump. The canvas is computed from the number of rings, so nothing is cut.

--mobile writes a tall image 1080 px wide with large type, at most 6 rings. With more rings it writes one image per
grandparent line (fan-1.svg ... fan-4.svg from fan.svg) so each cell stays readable on a phone. Possibly living people
are never named: only their id. --table writes every cell as TSV (sosa, id, name, years, status) for the rings where
a label does not fit. The dump is a `gwt-check dump` file. Standard library only, no network.

Exit 0 when the image is written, 2 on bad input.
"""
import argparse, colorsys, gzip, json, math, os, sys
from collections import Counter
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import gwt_siblings as sib
from gwt_consulta import name_of

MAX_GEN = 20
MAX_DRAWN = 40000        # a sector count above this makes an unreadable and huge file
BRANCH_HUES = (212, 168, 276, 336)   # blue, green, violet, rose: the four grandparent lines
AMBER = '#f59e0b'
ALT_STEP = 0.045          # lightness added to every other cell of a ring
HATCH = {'dark': '#555c6b', 'light': '#aab0bd'}   # the diagonal lines drawn over a gap
GAP = {'dark': '#3a3f4b', 'light': '#d4d7de'}
THEME = {'dark': {'bg': '#14171f', 'ink': '#f3f4f6', 'soft': '#9ca3af', 'line': '#14171f'},
         'light': {'bg': '#ffffff', 'ink': '#111827', 'soft': '#4b5563', 'line': '#ffffff'}}
MOBILE_WIDTH, MOBILE_RINGS, MOBILE_FONT, DESKTOP_FONT, PAD = 1080, 6, 24, 9, 20
OUTER_RING, OUTER_FONT = 9, 5   # past this ring the cells are narrow: a label may be as small as OUTER_FONT px (the SVG zooms)
LOOK = {'outer_from': None}   # set by --outer-from: from that ring on the cells carry colour only, no text
ID_RINGS = 3             # the first rings also show the tree id of each person; the outer ones show the name only
NAMES_FROM = 4           # from this ring on, a person with no events whose descendant on the line was born before 1900 is named


def load(path):
    objs = sib.load_dump(path)
    with open(path, 'rb') as fh:  # skipcq: PTC-W6004 - the file the user named
        raw = fh.read()
    raw = gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw
    return objs, json.loads(raw.decode('utf-8')).get('dumped_at') or ''


def years(tree, person):
    b = [y for _, y in tree.event_years(person, ('Birth', 'Baptism', 'Christening')) if y]
    d = [y for _, y in tree.event_years(person, ('Death', 'Burial')) if y]
    if not b and not d:
        return ''
    return (str(min(b)) if b else '') + '-' + (str(min(d)) if d else '')


def parents_of(tree, pid):
    """(father id or None, mother id or None) from the first family of the person that names a parent."""
    for h in (tree.people.get(pid) or {}).get('parent_family_list') or []:
        fam = tree.families.get(h) or {}
        f, m = tree.by_handle.get(fam.get('father_handle') or ''), tree.by_handle.get(fam.get('mother_handle') or '')
        if f or m:
            return f, m
    return None, None


def ancestors(tree, root, generations):
    """{sosa: id} for the root (1) and every known direct ancestor up to the given ring. A person who is an ancestor
    along two lines (cousins who married) keeps one place per line; a person who would be their own ancestor is skipped."""
    found, queue = {1: root}, [(1, root)]
    while queue:
        n, pid = queue.pop(0)
        if n.bit_length() > generations:
            continue
        f, m = parents_of(tree, pid)
        for k, parent in ((2 * n, f), (2 * n + 1, m)):
            if parent and not on_own_line(found, n, parent):
                found[k] = parent
                queue.append((k, parent))
    return found


def on_own_line(found, n, pid):
    """True when pid is already the person at n or at one of the places above n (a loop in the data)."""
    while n:
        if found[n] == pid:
            return True
        n >>= 1
    return False


def repeats(sosa):
    """{sosa: first sosa of the same person} for every place that repeats a person met at a lower number."""
    first, out = {}, {}
    for n in sorted(sosa):
        if sosa[n] in first:
            out[n] = first[sosa[n]]
        else:
            first[sosa[n]] = n
    return out


def read_new(path, tree, sosa):
    """The set of Sosa numbers named in the file: a tree id counts for its place in the chart, a number as is."""
    ids = {}
    for k, v in sosa.items():
        ids.setdefault(v, set()).add(k)
    out = set()
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004 - the file the user named
        words = fh.read().replace(',', ' ').split()
    for w in words:
        if w.isdigit():
            out.add(int(w))
        elif w in ids:
            out |= ids[w]
    return out & set(sosa)


def unlocked(tree, sosa, n, names_from):
    """True when the cell of Sosa number n may show a name although the tree calls the person possibly living only
    because the person has no events at all (a person with any event, a private one included, keeps the rule of the
    tree): the ring is names_from or more and the nearest person below on the line with a birth year was born before
    1900, so nobody on that line above can be alive."""
    if tree.people[sosa[n]].get('private'):
        return False
    if n.bit_length() - 1 < names_from or tree.people[sosa[n]].get('event_ref_list'):
        return False
    m = n // 2
    while m >= 1:
        born = tree.birth_year(tree.people[sosa[m]])
        if born:
            return born < sib.LIVING_FROM
        m //= 2
    return False


def cell_info(tree, pid, unlock=False):
    """(label parts, status) of a person: a possibly living person is only an id."""
    person = tree.people.get(pid)
    if unlock:
        return [name_of(person) or pid, years(tree, person)], 'sin fechas'
    if person is None or tree.living(person):
        return [pid], 'vivo'
    return [name_of(person) or pid, years(tree, person)], 'consta'


def colour(branch, gen, new, theme, gap=False, alt=False):
    if gap:
        return GAP[theme]
    if new:
        return AMBER
    if branch is None:
        return '#6b7280'
    light = (0.34 + 0.035 * gen) if theme == 'dark' else (0.40 + 0.035 * gen)
    light += ALT_STEP if alt else 0.0   # neighbours on one ring differ a little, so each cell reads on its own
    r, g, b = colorsys.hls_to_rgb(BRANCH_HUES[branch] / 360.0, min(light, 0.82), 0.62)
    return '#%02x%02x%02x' % (round(r * 255), round(g * 255), round(b * 255))


def branch_of(n):
    """0..3 for the line of a grandparent (the Sosa 4..7 the cell descends from), 0 or 1 for a parent, None for the root."""
    g = n.bit_length() - 1
    if g == 0:
        return None
    if g == 1:
        return (n - 2) * 2        # the father is the first blue line, the mother the violet one
    return (n >> (g - 2)) - 4


def on_branch(n, root_n):
    g, h = n.bit_length(), root_n.bit_length()
    return g >= h and (n >> (g - h)) == root_n


def textcolour(fill):
    r, g, b = int(fill[1:3], 16), int(fill[3:5], 16), int(fill[5:7], 16)
    return '#111827' if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else '#ffffff'


def halo(fill, size):
    """A thin outline in the opposite shade, drawn under the letters, so small type stays readable on any cell colour."""
    ink = textcolour(fill)
    return (f'stroke="{"#111827" if ink == "#ffffff" else "#ffffff"}" stroke-opacity="0.35" stroke-width="{max(size * 0.1, 0.4):.2f}" '
            'stroke-linejoin="round" paint-order="stroke"')


def fit(parts, arc, width, minfont):
    """(lines, size) with the largest type that fits the cell, dropping years then the name until it does."""
    for keep in range(len(parts), 0, -1):
        lines = parts[:keep]
        longest = max(len(x) for x in lines)
        size = min(arc * 0.9 / (len(lines) * 1.15), width * 0.94 / (longest * 0.56))
        if size >= minfont:
            return lines, min(size, 34)
    return None, 0


def colour_only(g):
    """True when ring g is at or past --outer-from: its cells carry no text."""
    start = LOOK['outer_from']
    return start is not None and g >= start


def polar(cx, cy, r, deg):
    a = math.radians(deg)
    return cx + r * math.cos(a), cy + r * math.sin(a)


def sector_path(cx, cy, r0, r1, a0, a1, digits=1):
    x0, y0 = polar(cx, cy, r1, a0)
    x1, y1 = polar(cx, cy, r1, a1)
    x2, y2 = polar(cx, cy, r0, a1)
    x3, y3 = polar(cx, cy, r0, a0)
    big = 1 if (a1 - a0) > 180 else 0
    return (f'M{x0:.{digits}f},{y0:.{digits}f} A{r1:.{digits}f},{r1:.{digits}f} 0 {big} 1 {x1:.{digits}f},{y1:.{digits}f} '
            f'L{x2:.{digits}f},{y2:.{digits}f} A{r0:.{digits}f},{r0:.{digits}f} 0 {big} 0 {x3:.{digits}f},{y3:.{digits}f} Z')


def geometry(rings, mobile, quarter):
    """(ring width, core radius, outer radius, first ring drawn) so the whole chart fits its canvas."""
    first = 2 if quarter else 1
    count = rings - first + 1
    if quarter:
        w = (MOBILE_WIDTH - 2 * PAD) / (count + 0.5) if mobile else 118.0
        return w, w * 0.5, w * 0.5 + w * count, first
    w = (MOBILE_WIDTH / 2.0 - PAD) / (rings + 0.9) if mobile else 118.0
    return w, w * 0.9, w * 0.9 + w * rings, first


def lines_svg(lines, size, x):
    """tspans for the lines of one label, the block centred on its anchor."""
    out = []
    for i, line in enumerate(lines):
        dy = -(len(lines) - 1) / 2.0 * size * 1.15 if i == 0 else size * 1.15
        out.append(f'<tspan x="{x}" dy="{dy:.1f}">{escape(line)}</tspan>')
    return ''.join(out)


def compact_markers(points, cx, cy, background):
    """Group marks that would overlap on a phone, with one numbered callout per group."""
    groups = []
    for x, y in points:
        near, far = [], []
        for group in groups:
            (near if any(math.hypot(x - gx, y - gy) <= 56 for gx, gy in group) else far).append(group)
        groups = far + [[(x, y)] + [point for group in near for point in group]]
    out = []
    for group in groups:
        count = len(group)
        x = sum(x for x, _ in group) / count
        y = sum(y for _, y in group) / count
        if count == 1:
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="{AMBER}" '
                       f'stroke="{background}" stroke-width="2"/>')
            continue
        dx, dy = x - cx, y - cy
        dist = math.hypot(dx, dy) or 1
        # Leave room at the edge of the circle for a callout centred 30 px from its cells.
        step = 30 if dist <= 485 else -30
        bx, by = x + step * dx / dist, y + step * dy / dist
        out.append(f'<g class="new-callout" data-count="{count}">'
                   f'<path d="M{x:.1f},{y:.1f} L{bx:.1f},{by:.1f}" stroke="{AMBER}" stroke-width="3"/>'
                   f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="19" fill="{AMBER}" '
                   f'stroke="{background}" stroke-width="2"/>'
                   f'<text x="{bx:.1f}" y="{by + 9:.1f}" text-anchor="middle" font-size="26" '
                   f'font-weight="bold" fill="#111827">{count}</text></g>')
    return out


def compact_legend(sosa, new, rings, theme, width, cut):
    """Place the update outside the circle. Count only new positions actually drawn."""
    pal = THEME[theme]
    visible = Counter(n.bit_length() - 1 for n in new if n in sosa and 1 <= n.bit_length() - 1 <= rings)
    n = sum(visible.values())
    if cut > 0:
        text = f'{cut} casillas sin dibujar · usa menos generaciones'
    elif not n:
        text = f'{rings} anillos'
    else:
        detail = f'generación {next(iter(visible)) + 1}' if len(visible) == 1 else f'{len(visible)} generaciones'
        text = f'{n} {"nuevo" if n == 1 else "nuevos"} · {detail}'
    ink = ('#fbbf24' if theme == 'dark' else '#92400e') if (n or cut) else pal['ink']
    headline = (f'<text x="{width / 2:.0f}" y="48" text-anchor="middle" font-size="36" '
                f'font-weight="bold" fill="{ink}">{escape(text)}</text>')
    empty = rings - max((n.bit_length() - 1 for n in sosa), default=0)
    if empty > 0:
        note = '1 anillo sin datos' if empty == 1 else f'{empty} anillos sin datos'
        headline += (f'<text x="{width / 2:.0f}" y="79" text-anchor="middle" font-size="26" '
                     f'fill="{pal["soft"]}">{note}</text>')
        return headline, 95
    return headline, 66


def render(tree, sosa, new, root_label, rings, theme='dark', dumped='', mobile=False, branch=None, stats=None, names_from=NAMES_FROM, *, compact=False, center_label=None):
    """The SVG text. `branch` (a Sosa number 4..7) draws only that grandparent line as a quarter fan."""
    pal = THEME[theme]
    minfont = MOBILE_FONT if mobile else DESKTOP_FONT
    quarter = branch is not None
    ring_w, core, outer, first = geometry(rings, mobile, quarter)
    if compact:
        margin = 12
        outer = MOBILE_WIDTH / 2 - margin
        core = max(84, outer * 0.15)
        ring_w = (outer - core) / rings
        cx = cy = MOBILE_WIDTH / 2
        cw = ch = MOBILE_WIDTH
        full = 360.0
    elif quarter:
        cx, cy, cw = PAD, outer + PAD, outer + 2 * PAD
        ch = cw
        full = 90.0
    else:
        margin = max(PAD, outer * 0.02)
        cx = cy = outer + margin
        cw = ch = 2 * (outer + margin)
        full = 360.0
    again = repeats(sosa)
    cells = [(n, False) for n in sorted(sosa) if n.bit_length() - 1 <= rings]
    cells += [(k, True) for n in sorted(sosa) if n.bit_length() - 1 < rings for k in (2 * n, 2 * n + 1) if k not in sosa]
    body, labels, markers, cut, drawn_new = [], [], [], 0, set()
    for n, is_gap in cells:
        g = n.bit_length() - 1
        if g < first or (quarter and not on_branch(n, branch)):
            continue
        if len(body) >= MAX_DRAWN:
            cut += 1
            continue
        if quarter:
            rel, base, sectors = g - 2, branch << (g - 2), 1 << (g - 2)
        else:
            rel, base, sectors = g - 1, 1 << g, 1 << g
        r0, r1 = core + ring_w * rel, core + ring_w * (rel + 1)
        a0 = -90.0 + (n - base) * full / sectors
        a1 = a0 + full / sectors
        fill = colour(branch_of(n), g, n in new, theme, gap=is_gap, alt=bool(n & 1))
        narrow = compact and r1 * math.radians(a1 - a0) < 2.5
        path = sector_path(cx, cy, r0, r1, a0, a1, digits=4 if compact else 1)
        border = (f'stroke="{pal["ink"]}" stroke-dasharray="6 3" stroke-width="{0.5 if narrow else 3}"'
                  if n in again else 'stroke="none"' if narrow else f'stroke="{pal["line"]}" stroke-width="1.5"')
        body.append(f'<path d="{path}" fill="{fill}" {border}><title>Sosa {n}'
                    + (f' (repetido: es el mismo que {again[n]})' if n in again else '') + '</title></path>')
        if not is_gap and n in new:
            drawn_new.add(n)
            # At phone width a deep cell can be less than a pixel across. Mark its position without changing its colour.
            if compact and len(new) <= 12:
                mx, my = polar(cx, cy, (r0 + r1) / 2, (a0 + a1) / 2)
                markers.append((mx, my))
        if is_gap:
            body.append(f'<path d="{path}" fill="url(#gap-hatch)" stroke="none"/>')
            continue
        if colour_only(g):
            continue
        parts, status = cell_info(tree, sosa[n], unlocked(tree, sosa, n, names_from))
        mid, rm = (a0 + a1) / 2, (r0 + r1) / 2
        text = ([sosa[n]] if g <= ID_RINGS and status != 'vivo' else []) + [x for x in parts if x]
        lines, size = fit(text, rm * math.radians(a1 - a0), ring_w, OUTER_FONT if g > OUTER_RING else minfont)
        if not lines:
            continue
        x, y = polar(cx, cy, rm, mid)
        rot = mid + 180 if 90 < (mid % 360) < 270 else mid
        labels.append(f'<text transform="translate({x:.1f},{y:.1f}) rotate({rot:.1f})" text-anchor="middle" '
                      f'dominant-baseline="central" font-size="{size:.1f}" fill="{textcolour(fill)}" {halo(fill, size)}>{lines_svg(lines, size, 0)}</text>')
    if not quarter:
        for k in range(4):   # a clear seam between the four grandparent lines
            x2, y2 = polar(cx, cy, outer, -90.0 + 90.0 * k)
            body.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{pal["bg"]}" stroke-width="4"/>')
        body.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{core:.1f}" fill="#6b7280" stroke="{pal["line"]}" stroke-width="1.5"/>')
        parts, _ = cell_info(tree, sosa[1])
        if compact or center_label:
            name = center_label or parts[0]
            words = name.split()
            if len(words) > 1 and len(name) > 9:
                split = min(range(1, len(words)), key=lambda i: abs(len(' '.join(words[:i])) - len(' '.join(words[i:]))))
                center_lines = [' '.join(words[:split]), ' '.join(words[split:])]
            else:
                center_lines = [name]
            size = min(42, core * 0.48, 2 * core * 0.76 / max(1, max(map(len, center_lines))) / 0.62)
        else:
            center_lines = [sosa[1]] + [x for x in parts if x and x != sosa[1]]
            size = max(min(core * 0.2, 34), minfont)
        labels.append(f'<text text-anchor="middle" dominant-baseline="central" font-size="{size:.1f}" fill="#ffffff" '
                      f'y="{cy:.1f}">{lines_svg(center_lines, size, f"{cx:.1f}")}</text>')
    empty_guides = []
    if compact:
        known_depth = max((n.bit_length() - 1 for n in sosa), default=0)
        for g in range(known_depth + 1, rings + 1):
            empty_guides.append(f'<circle class="empty-ring" cx="{cx:.1f}" cy="{cy:.1f}" '
                                f'r="{core + ring_w * g:.2f}" fill="none" stroke="{pal["soft"]}" '
                                'stroke-width="1.6" stroke-opacity="0.52"/>')
    head, top = (compact_legend(sosa, drawn_new, rings, theme, cw, cut) if compact else
                 legend(tree, sosa, new, root_label, rings, theme, dumped, cw, mobile, branch, cut))
    if stats is not None:
        stats['cut'] = cut
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cw:.0f} {ch + top:.0f}" width="{cw:.0f}" height="{ch + top:.0f}" '
            f'font-family="DejaVu Sans, Verdana, sans-serif">\n<defs><pattern id="gap-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<line x1="0" y1="0" x2="0" y2="8" stroke="{HATCH[theme]}" stroke-width="2"/></pattern></defs>\n'
            f'<rect width="100%" height="100%" fill="{pal["bg"]}"/>\n{head}\n'
            f'<g transform="translate(0,{top:.0f})">\n' + '\n'.join(empty_guides + body + labels + compact_markers(markers, cx, cy, pal["bg"])) + '\n</g>\n</svg>\n')


def legend(tree, sosa, new, root_label, rings, theme, dumped, width, mobile, branch, cut=0):
    """(svg text drawn above the fan, its height)."""
    pal = THEME[theme]
    fs = 15 if not mobile else 30
    lh = fs * 1.45
    known = {}
    news = {}
    for n in sosa:
        g = n.bit_length() - 1
        known[g] = known.get(g, 0) + 1
        if n in new:
            news[g] = news.get(g, 0) + 1
    again = repeats(sosa)
    total, total_new = len(sosa) - 1, len([n for n in new if n != 1])
    gaps = sum(1 for n in sosa for k in (2 * n, 2 * n + 1) if k not in sosa and n.bit_length() - 1 < rings)
    y = lh
    out = [f'<text x="{fs}" y="{y:.0f}" font-size="{fs * 1.35:.0f}" font-weight="bold" fill="{pal["ink"]}">Abanico de ascendientes: {escape(root_label)}</text>']
    y += lh
    lines = ['Centro: la persona raiz. Cada anillo es una generacion (1 padres, 2 abuelos, 3 bisabuelos...).',
             'Hasta la generacion 3 cada casilla lleva su id del arbol; desde la 4 solo el nombre y los anos.']
    if mobile:
        lines = ['Centro: la raiz. Cada anillo = una generacion.', 'Hasta la generacion 3, id; desde la 4, nombre.']
    for t in lines:
        out.append(f'<text x="{fs}" y="{y:.0f}" font-size="{fs}" fill="{pal["soft"]}">{escape(t)}</text>')
        y += lh
    items = [(colour(i, 3, False, theme), 'Linea de ' + (label_of(tree, sosa, 4 + i))) for i in range(4) if 4 + i in sosa]
    items += [(AMBER, f'Nuevo ({total_new})'), (GAP[theme], f'Hueco: no consta ({gaps})')]
    if again:
        items.append((pal['soft'], f'Repetido (borde discontinuo): mismo antepasado por otra linea ({len(again)})'))
    if branch is not None:
        items = [(colour(branch - 4, 3, False, theme), 'Linea de ' + label_of(tree, sosa, branch))] + items[-2:]
    x = fs
    for fill, text in items:
        w = fs * (len(text) * 0.58 + 2.6)
        if x + w > width and x > fs:
            x, y = fs, y + lh
        out.append(f'<rect x="{x:.0f}" y="{y - fs * 0.85:.0f}" width="{fs}" height="{fs}" rx="3" fill="{fill}"/>'
                   f'<text x="{x + fs * 1.4:.0f}" y="{y:.0f}" font-size="{fs}" fill="{pal["ink"]}">{escape(text)}</text>')
        x += w
    y += lh
    if cut:
        out.append(f'<text x="{fs}" y="{y:.0f}" font-size="{fs}" font-weight="bold" fill="{AMBER}">'
                   f'Recortado: {cut} casillas sin dibujar (demasiadas). Usa menos generaciones.</text>')
        y += lh
    twice = f' Repetidos: {len(again)}.' if again else ''
    summary = f'Directos conocidos: {total}. Nuevos: {total_new}.{twice} Anillos: {rings}. Volcado: {dumped[:10] or "sin fecha"}.'
    out.append(f'<text x="{fs}" y="{y:.0f}" font-size="{fs}" fill="{pal["ink"]}">{escape(summary)}</text>')
    y += lh
    if not mobile:
        row = ' '.join(f'{g}:{known.get(g, 0)}/{1 << g}' + (f'(+{news[g]})' if g in news else '') for g in range(1, rings + 1) if known.get(g))
        out.append(f'<text x="{fs}" y="{y:.0f}" font-size="{fs * 0.9:.0f}" fill="{pal["soft"]}">Por anillo, conocidos/posibles (+nuevos): {escape(row)}</text>')
        y += lh
    return '\n'.join(out), y + lh * 0.3


def label_of(tree, sosa, n):
    parts, status = cell_info(tree, sosa[n])
    return parts[0]


def tsv_text(text):
    """A value that cannot break the row: tabs and line breaks become spaces."""
    return ' '.join(str(text).split())


def table(tree, sosa, new, names_from=NAMES_FROM):
    rows = ['sosa\tid\tnombre\tanos\testado']
    again = repeats(sosa)
    for n in sorted(sosa):
        parts, status = cell_info(tree, sosa[n], unlocked(tree, sosa, n, names_from))
        name = parts[0] if status != 'vivo' else ''
        yrs = parts[1] if len(parts) > 1 else ''
        rows.append(f'{n}\t{tsv_text(sosa[n])}\t{tsv_text(name)}\t{tsv_text(yrs)}\t' + ('nuevo' if n in new else f'repetido={again[n]}' if n in again else status))
    return '\n'.join(rows) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-fan', description='Fan chart of the direct ancestors of a person (SVG, offline).')
    ap.add_argument('--dump', required=True, help='a gwt-check dump (JSON, gzipped or not)')
    ap.add_argument('--root', required=True, help='tree id of the person in the centre')
    ap.add_argument('--out', required=True, help='SVG file to write')
    ap.add_argument('--generations', type=int, default=12, help=f'rings to draw, 1 to {MAX_GEN} (default 12)')
    ap.add_argument('--new', help='text file of tree ids or Sosa numbers to draw in amber')
    ap.add_argument('--theme', choices=('dark', 'light'), default='dark')
    layout = ap.add_mutually_exclusive_group()
    layout.add_argument('--compact', action='store_true', help='one full-width 1080 px fan, without splitting into quarters')
    layout.add_argument('--mobile', action='store_true', help='1080 px wide, large type; one image per grandparent line past 6 rings')
    ap.add_argument('--root-label', help='explicit centre label for an owner-approved private export; compact view only')
    ap.add_argument('--table', help='write every cell as TSV')
    ap.add_argument('--names-from', type=int, default=NAMES_FROM, help=f'ring from which a person with no events is named when a descendant on the line was born before 1900 (default {NAMES_FROM}; a number above --generations turns it off)')
    ap.add_argument('--outer-from', type=int, default=None, help='from this ring on draw colour only, no text (default: every ring that fits a label keeps it); the names stay in --table')
    ap.add_argument('--auto', action='store_true', help='read every known generation and draw one empty ring beyond the deepest one (replaces --generations)')
    args = ap.parse_args(argv)
    if args.root_label is not None:
        args.root_label = ' '.join(args.root_label.split())
        if not args.compact or not args.root_label or len(args.root_label) > 60:
            ap.error('--root-label needs --compact and a nonempty label of at most 60 characters')
    if not 1 <= args.generations <= MAX_GEN:
        print(f'gwt-fan: --generations must be between 1 and {MAX_GEN}', file=sys.stderr)
        return 2
    if args.names_from < 1:
        print('gwt-fan: --names-from must be 1 or more', file=sys.stderr)
        return 2
    if args.outer_from is not None and args.outer_from < 1:
        print('gwt-fan: --outer-from must be 1 or more', file=sys.stderr)
        return 2
    LOOK['outer_from'] = args.outer_from
    if args.auto:
        if any(a.startswith('--gen') for a in (sys.argv[1:] if argv is None else argv)):
            print('gwt-fan: warning: --auto replaces --generations, which is ignored', file=sys.stderr)
        args.generations = MAX_GEN
    stem, ext = os.path.splitext(args.out)
    outs = [args.out] + [f'{stem}-{i}{ext or ".svg"}' for i in (1, 2, 3, 4)] + ([args.table] if args.table else [])
    if args.table and os.path.realpath(args.table) == os.path.realpath(args.out):
        print('gwt-fan: --table must not be the same file as --out', file=sys.stderr)
        return 2
    if any(os.path.realpath(o) == os.path.realpath(args.dump) for o in outs):
        print('gwt-fan: --out and --table must not be the dump file', file=sys.stderr)
        return 2
    try:
        objs, dumped = load(args.dump)
    except (OSError, ValueError) as e:
        print(f'gwt-fan: cannot read the dump: {e}', file=sys.stderr)
        return 2
    tree = sib.Tree(objs)
    if args.root not in tree.people:
        print(f'gwt-fan: {args.root} is not in the dump', file=sys.stderr)
        return 2
    sosa = ancestors(tree, args.root, args.generations)
    try:
        new = read_new(args.new, tree, sosa) if args.new else set()
    except OSError as e:
        print(f'gwt-fan: cannot read --new: {e}', file=sys.stderr)
        return 2
    rings = max(n.bit_length() - 1 for n in sosa) if len(sosa) > 1 else 1
    rings = max(1, min(rings, args.generations))
    if args.auto and sosa:
        deep = max(n.bit_length() - 1 for n in sosa)
        empty = 0 if deep >= MAX_GEN else 2 * sum(1 for n in sosa if n.bit_length() - 1 == deep)
        print(f'gwt-fan: --auto read {deep} generations; the extra ring has {empty} empty cells', file=sys.stderr)
    if args.auto and len(sosa) > 1:
        rings = min(rings + 1, MAX_GEN)
    if args.compact and not args.auto:
        rings = args.generations
    label = cell_info(tree, args.root)[0][0]
    written, stats = [], {'cut': 0}
    if args.mobile and rings > MOBILE_RINGS:
        stem, ext = os.path.splitext(args.out)
        for b in (4, 5, 6, 7):
            if b not in sosa:
                continue
            path = f'{stem}-{b - 3}{ext or ".svg"}'
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(render(tree, sosa, new, label, rings, args.theme, dumped, True, b, stats, args.names_from))
            written.append(path)
    else:
        with open(args.out, 'w', encoding='utf-8') as fh:
            fh.write(render(tree, sosa, new, label, min(rings, MOBILE_RINGS) if args.mobile else rings, args.theme, dumped, args.mobile, None, stats, args.names_from, compact=args.compact, center_label=args.root_label))
        written.append(args.out)
    if args.table:
        with open(args.table, 'w', encoding='utf-8') as fh:
            fh.write(table(tree, sosa, new, args.names_from))
    if stats['cut']:
        print(f'gwt-fan: warning: {stats["cut"]} cells were not drawn (too many); use fewer --generations', file=sys.stderr)
    print(f'gwt-fan: {len(sosa) - 1} direct ancestors, {len(new)} new, {rings} rings -> ' + ', '.join(written))
    return 0


if __name__ == '__main__':
    sys.exit(main())
