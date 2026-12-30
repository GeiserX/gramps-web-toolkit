#!/usr/bin/env python3
"""gwt-books: find a date in a register that has no index, with as few image openings as possible.

A parish register on a viewer (FamilySearch, an archive's own site) is a run of images in date order. You want
the page for one date. Each image you open tells you a date; this tool keeps those landmarks and says which image
to open next, like a binary search that uses the dates already seen. It is offline: it never fetches an image,
never talks to a site. A person opens the image, then types what it showed.

  gwt-books add  --book B --image N --date D [--note "..."] [--acts "..."] [--priest "..."]
                                                   record that image N of book B shows date D (and what acts
                                                   or officiant it holds: the per-view index)
  gwt-books next --book B --target D [--total N]               the image to open next (--total: images in the book)
  gwt-books show --book B [--target D]                         the landmarks and the window still to search
  gwt-books status --book B [--target D] [--total N]           how far the search is and the zone left
  gwt-books export --book B [--out FILE]                       the landmarks as CSV
  gwt-books order-volumes --seam JSON --from D --to D           suggest a first volume without excluding the other
  gwt-books review-views JSON                                   review a possible folio discontinuity
  gwt-books total --book B --total N                           record how many images the book has, once, so
                                                               next and status need no --total
  gwt-books books                                              every book in the log, one line each: how much
                                                               of it is indexed, to pick the next book to work
  gwt-books read-so-far --book B [--from D1] [--to D2] [--total N]  what one reader left for the next: the views in a
                                                               range, the last one read, the image to open next
  gwt-books merge A.tsv B.tsv [C.tsv ...] --out FILE          unite two or more logs into a third: one row per
                                                               book, image and date, the earliest seen, and a warning
                                                               when two rows of one view disagree

Dates are YYYY, YYYY-MM or YYYY-MM-DD. The log is a TSV: --log, else $GWT_BOOKS, else ./libros.tsv.
Standard library only.
"""
import argparse, calendar, csv, datetime, json, os, re, sys, tempfile, unicodedata
try:
    from gwt_core import usage
except ImportError:  # from a checkout: look for the sibling core, else note nothing
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
    try:
        from gwt_core import usage
    except ImportError:
        usage = None

COLUMNS = ('book', 'image', 'date', 'note', 'seen', 'acts', 'priest', 'reader')
# The names a reading lane already writes for the same columns: a log it keeps by hand is a log
# The header is folded first (accents and case), so a name with an accent is listed as it folds
LOG_ALIASES = {'libro': 'book', 'volumen': 'book', 'tomo': 'book', 'vista': 'image', 'imagen': 'image',
               'folio': 'image', 'anio': 'date', 'año': 'date', 'ano': 'date', 'fecha': 'date', 'notas': 'note', 'nota': 'note',
               'visto': 'seen', 'vistas': 'seen', 'actas': 'acts', 'sacerdote': 'priest', 'lector': 'reader'}
# What a table of acts has and a log of views does not: it says which file it was given
ACTS_COLUMNS = {'esposo', 'esposa', 'padres_esposo', 'padres_esposa', 'veredicto', 'novio', 'novia'}


DATE = re.compile(r'(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?')


def parse_date(text):
    """YYYY, YYYY-MM or YYYY-MM-DD as a date; a short form means its first day. Nothing else around it."""
    m = DATE.fullmatch(text or '')
    try:
        if not m:
            raise ValueError
        return datetime.date(int(m[1]), int(m[2] or 1), int(m[3] or 1))
    except ValueError:
        raise SystemExit(f'bad date {text!r}: use YYYY, YYYY-MM or YYYY-MM-DD')


def parse_end(text):
    """The last day of what a short date names: 1789 is 31 December 1789 and 1789-02 the last day of February, so a
    range written by year or by month does not stop on its first day. Anything else is refused by parse_date."""
    day = parse_date(text)
    if len(text) == 4:
        return datetime.date(day.year, 12, 31)
    if len(text) == 7:
        return datetime.date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])
    return day


def log_path(args):
    return args.log or os.environ.get('GWT_BOOKS') or 'libros.tsv'


def totals_path(log):
    """Where the size of each book is kept once, beside its log: book and the number of images in it."""
    return os.path.join(os.path.dirname(os.path.abspath(log)), 'totales.tsv')


def read_totals(log):
    """The book sizes recorded with `gwt-books total`: book, then the number of images in it."""
    path = totals_path(log)
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, encoding='utf-8') as fh:
        for number, line in enumerate(fh.read().splitlines(), 1):
            if not line.strip():
                continue
            cells = line.split('\t')
            size = cells[1].strip() if len(cells) > 1 else ''
            if len(cells) != 2 or not (size.isascii() and size.isdigit()) or int(size) < 1:
                raise SystemExit(f'{path}: line {number} needs a book and the number of images in it')
            out[cells[0]] = int(size)
    return out


def book_total(args, book):
    """The book's size: --total wins, else the number recorded once with `gwt-books total`."""
    return args.total if args.total is not None else read_totals(log_path(args)).get(book)


def read_log(path):
    """The log's rows. A file that is not a log of views is refused naming the file and the line, never with a
    traceback: pointing this tool at another tool's file (a FamilySearch search ledger, for example) is a mistake
    to read, not to crash on."""
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:
        lines = fh.read().splitlines()
    if not lines:
        return []
    head = lines[0].split('\t')
    folded = [fold_text(c).replace(' ', '_') for c in head]
    if ACTS_COLUMNS & set(folded):
        raise SystemExit(f'{path}: this is a table of acts, not a log of views: a log row says which image was '
                         f'read ({", ".join(COLUMNS[:4])}), and a table of acts says what one act contains. Write the '
                         'views with gwt-books add and keep the acts table for gwt-sheet check')
    head = [LOG_ALIASES.get(c, c) for c in folded]
    if not 4 <= len(head) <= len(COLUMNS) or head != list(COLUMNS[:len(head)]):  # an older log stops earlier
        raise SystemExit(f'{path}: not a gwt-books log: its first line has {len(head)} columns and a log of views '
                         f'starts with {", ".join(COLUMNS)} in that order (an older log may stop at {COLUMNS[3]} or '
                         f'{COLUMNS[4]}). Another tool\'s file is not a log: give the log this tool writes, or start '
                         'one with gwt-books add')
    rows = []
    for number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        cells = line.split('\t')
        if len(cells) > len(COLUMNS):
            raise SystemExit(f'{path}: line {number} has {len(cells)} columns, more than the {len(COLUMNS)} a log row has')
        cells += [''] * (len(COLUMNS) - len(cells))
        row = dict(zip(COLUMNS, cells))
        if not row['book'].strip():
            raise SystemExit(f'{path}: line {number} has no book')
        image = row['image'].strip()
        if not (image.isascii() and image.isdigit()):  # isdigit() alone takes a superscript 2
            raise SystemExit(f"{path}: line {number} has {row['image']!r} where the image goes, "
                             'and a view is a whole image number')
        rows.append(row)
    return rows


def landmarks(rows, book):
    """The latest reading of each image of one book, as (image, date, note), by image number."""
    seen = {}
    for r in rows:
        if r['book'] == book:
            seen[int(r['image'])] = (parse_date(r['date']), r['note'])
    return sorted((n, d, note) for n, (d, note) in seen.items())


def views(rows, book):
    """The latest reading of each image of one book, the whole row, by image number: the per-view index."""
    seen = {}
    for r in rows:
        if r['book'] == book:
            seen[int(r['image'])] = r
    return [seen[n] for n in sorted(seen)]


def window(marks, target, desc=False):
    """The tightest images around the target: (lo, hi) where lo is the last landmark dated on or before the
    target and hi the first dated on or after it; None for a side no landmark reaches. A landmark that
    equals the target is both sides."""
    lo = hi = None
    for n, d, _ in marks:
        before, after = (d >= target, d <= target) if desc else (d <= target, d >= target)
        if before:
            lo = (n, d)
        if after and hi is None:
            hi = (n, d)
    return lo, hi


def _between(lo, hi, target):
    if hi[0] - lo[0] <= 1:
        return None, f'images {lo[0]} and {hi[0]} are next to each other and bracket the target: review both'
    span = (hi[1] - lo[1]).days or 1
    guess = lo[0] + round((target - lo[1]).days / span * (hi[0] - lo[0]))
    guess = min(max(guess, lo[0] + 1), hi[0] - 1)
    return guess, f'between {lo[0]} ({lo[1]}) and {hi[0]} ({hi[1]})'


def _one_side(lo, hi, total, desc=False):
    """Landmarks on one side of the target only: move toward the unexplored end."""
    early, late = ('later', 'earlier') if desc else ('earlier', 'later')   # the dates of a descending register
    if lo:
        if not total:
            return None, (f'every landmark is {early} than the target and the log stops at image {lo[0]}: '
                          f'give --total with the number of images in the book, or mark an image later than {lo[0]}')
        if lo[0] >= total:
            return None, (f'every landmark is {early} than the target and image {lo[0]} is the last one of the '
                          f'book (--total {total})')
        return min(lo[0] + max((total - lo[0]) // 2, 1), total), f'all landmarks are {early} than the target: look further on'
    if hi[0] <= 1:
        return None, f'every landmark is {late} than the target and image 1 is already seen'
    return max(hi[0] - max(hi[0] // 2, 1), 1), f'all landmarks are {late} than the target: look further back'


def chronology_issues(marks, desc=False):
    """Every pair of dates, in image order, that goes against the book's direction."""
    return [(f'dates go {"forwards" if desc else "backwards"} from image {im1} ({date1}) to image {im2} ({date2}); '
             'review the landmarks or book sections before narrowing the search')
            for (im1, date1, _), (im2, date2, _) in zip(marks, marks[1:]) if (date2 > date1 if desc else date2 < date1)]


def chronology_issue(marks, desc=False):
    """The first such pair, or None when no conflict is known."""
    return next(iter(chronology_issues(marks, desc)), None)


def notes_path(log):
    """What is known about each book beside its landmarks: direction, letters, missing years, what was sought."""
    return os.path.join(os.path.dirname(os.path.abspath(log)), 'notas.tsv')


def read_notes(log, book, kind):
    """The values of one kind recorded for one book, oldest first."""
    path = notes_path(log)
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:
        cells = [line.split('\t') for line in fh.read().splitlines()]
    return [c[2] for c in cells if len(c) == 4 and c[0] == book and c[1] == kind]


def add_note(log, book, kind, value):
    path = notes_path(log)
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'a', encoding='utf-8') as fh:
        fh.write('\t'.join([book, kind, value, datetime.date.today().isoformat()]) + '\n')


def descending(log, book):
    return read_notes(log, book, 'direction')[-1:] == ['descending']


YEARS = re.compile(r'(\d{4})(?:-(\d{4}))?')


def year_ranges(text):
    """'1759,1762-1763' as [(1759, 1759), (1762, 1763)]."""
    out = []
    for part in text.replace(' ', '').split(','):
        m = YEARS.fullmatch(part)
        if not m or int(m[2] or m[1]) < int(m[1]):
            raise SystemExit(f'bad years {text!r}: use 1759 or 1759,1762-1763')
        out.append((int(m[1]), int(m[2] or m[1])))
    return out


def missing_years(log, book, first, last):
    """The declared missing ranges of the book that touch first..last."""
    return sorted({f'{a}' if a == b else f'{a}-{b}' for text in read_notes(log, book, 'missing')
                   for a, b in year_ranges(text) if a <= last and b >= first})


def missing_warning(log, book, gone):
    return f'{book} has no {", ".join(gone)} (declared missing): do not count those years as read'


def suggest(marks, target, total=None, desc=False):
    """(image, why): the next image to open, or an explanation when it cannot be inferred."""
    if navigation_warning := chronology_issue(marks, desc):
        return None, navigation_warning
    lo, hi = window(marks, target, desc)
    if lo and hi and lo[1] == target:
        return lo[0], f'image {lo[0]} already shows the target date'
    if lo and hi:
        return _between(lo, hi, target)
    if marks:
        return _one_side(lo, hi, total, desc)
    if not total:
        return None, 'no landmarks yet: pass --total (images in the book) to get a first image'
    return max(total // 2, 1), 'no landmarks yet: open the middle of the book'


def clean(text, what):
    """A book label or note lives in one TSV cell: no tab or line break."""
    if any(c in text for c in '\t\r\n'):
        raise SystemExit(f'{what} must not contain a tab or a line break')
    return text


def book_name(text):
    """The same label in every command: no tab or line break, no edge spaces, not empty."""
    name = clean(text, '--book').strip()
    if not name:
        raise argparse.ArgumentTypeError('--book must not be empty')
    return name


def positive(text):
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError(f'{text!r} is not a positive whole number')
    return n


# What a reading decides, and what a crop has to back: a civil status or a dated day are what a
# reader gets wrong when the note is written without looking at the crop again. The words are the ones the acts use,
# in the two languages the lanes read in.
DECIDING_WORDS = {
    # `fille` and `femme` are left out: `fille de Jean` and `femme de Pierre` are filiation, not a civil status, and
    # a gate that fires on every French baptism is a gate the reader learns to skip
    'estado civil': ('viuda', 'viudo', 'soltera', 'soltero', 'doncella', 'casada', 'casado', 'veufve',
                     'veuve', 'veuf', 'widow', 'widower', 'single', 'married'),
}
# the French months are written both ways in the same book: the accented form is the one in print and the
# unaccented one is the one a reader types, and a gate that only knows one of them lets the other half through
MONTHS = ('enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre'
          '|janvier|fevrier|février|mars|avril|mai|juin|juillet|aout|août|septembre|octobre|novembre'
          '|decembre|décembre')
# `11 de enero` and `6 avril 1676` are the same fact in two languages: the French act says the day and the month
# without a preposition, so the `de` is optional or half the acts of a French book go unflagged
# `1er janvier` and `1.º janvier` are how the first of the month is written in a French and a Spanish book
DAY_WORD = re.compile(rf'\b\d{{1,2}}\.?(?:er|e|\u00ba|\u00b0)?\s+(?:de\s+)?(?:{MONTHS})\b', re.IGNORECASE)
DAY_FULL = re.compile(r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b')
DAY_SHORT = re.compile(r'\b\d{1,2}[/-]\d{1,2}\b')
# what a number pair is when it is not a day: a range of views, which a log is full of
VIEW_WORDS = ('vue', 'vista', 'imagen', 'image', 'img', 'folio', 'f.', 'v.')


def day_assertion(text):
    """Whether the text gives a day and a month. `11 de enero`, `6 avril 1676` and `11/01/1711` do; a range of views
    (`vue 12-14`, `vues 33-44`, `imagen 12-14`) does not, because a log is full of those and a gate that fires on them
    is noise."""
    text = text or ''
    found = bool(DAY_WORD.search(text) or DAY_FULL.search(text))
    for match in [] if found else DAY_SHORT.finditer(text):
        before = text[max(0, match.start() - 14):match.start()].casefold()
        if not any(word in before for word in VIEW_WORDS):
            found = True
            break
    return found


def deciding_facts(text):
    """What a note or an `--acts` value decides on its own: a civil status and a day and month. A reading that says
    one of these without the crop behind it is the reading that goes wrong (`fille` for `femme veufve`, 11 for 5), so
    the list comes back for the caller to ask for the crop or for a deliberate `--sin-recorte`. A surname is not one
    of them on purpose: a note's words do not tell a surname from two given names ("hijo de Juan y Maria"), and a gate
    that fires on every note is a gate the reader learns to skip."""
    folded = ' '.join(unicodedata.normalize('NFD', (text or '').casefold())
                      .encode('ascii', 'ignore').decode('ascii').split())
    found = []
    for what, words in DECIDING_WORDS.items():
        hits = [w for w in words if re.search(rf'\b{re.escape(w)}\b', folded)]
        if hits:
            found.append(f'{what} ({hits[0]})')
    if day_assertion(text):
        found.append('a day and month')
    return found


def recortes_path(log):
    """Where the crops of a log are kept, beside it: book, image, path and the day the crop was recorded."""
    return os.path.join(os.path.dirname(os.path.abspath(log)), 'recortes.tsv')


def note_crop(log, book, image, path):
    """Record the crop of one view beside the log, so a reading that decides something can be checked later."""
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise SystemExit(f'--recorte {path}: there is no such file, or it is empty: a crop that is not there is '
                         'not a crop')
    target = recortes_path(log)
    new = not os.path.exists(target)
    with open(target, 'a', encoding='utf-8') as fh:
        if new:
            fh.write('book\timage\tpath\tdate\n')
        fh.write('\t'.join([book, str(image), os.path.abspath(path), datetime.date.today().isoformat()]) + '\n')


def cmd_add(args):
    parse_date(args.date)
    book = args.book
    note, acts, priest, reader = (clean(getattr(args, k) or '', f'--{k}') for k in ('note', 'acts', 'priest', 'reader'))
    path = log_path(args)
    facts = deciding_facts(' '.join([note, acts]))
    recorte = getattr(args, 'recorte', None)
    if facts and not recorte and getattr(args, 'sin_recorte', False) is not True:
        print(f'gwt-books: the note decides {", ".join(facts)} and no crop backs it. Record the crop with '
              f'--recorte PATH, or say --sin-recorte if the reading was made without one: a word read without the '
              f'crop again is the reading that goes wrong', file=sys.stderr)
        return 2
    if recorte:
        note_crop(path, book, args.image, recorte)
    elif facts:
        print(f'gwt-books: {book} image {args.image} decides {", ".join(facts)} with no crop recorded', file=sys.stderr)
    if os.path.exists(path):  # the same image read twice with two dates: one of the readings is wrong
        for row in read_log(path):
            if (row.get('book') == book and str(row.get('image')) == str(args.image)
                    and (row.get('date') or '') != args.date):
                print(f'gwt-books: {book} image {args.image} was recorded as {row["date"]}; this reading says '
                      f'{args.date}: one of the two is wrong, look at the image again', file=sys.stderr)
                break
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, 'a', encoding='utf-8') as fh:
        if new:
            fh.write('\t'.join(COLUMNS) + '\n')
        fh.write('\t'.join([book, str(args.image), args.date, note, datetime.date.today().isoformat(),
                             acts, priest, reader]) + '\n')
    print(f'noted: {book} image {args.image} = {args.date}')
    return 0


def zone(marks, target, total=None, desc=False):
    """The images still to review for the target, as (first, last, count). last is None when the book size is
    unknown; count 0 means nothing is left between the landmarks. None when no landmark is known yet or the
    target is already on an image or the order of dates is inconsistent."""
    if chronology_issue(marks, desc):
        return None
    lo, hi = window(marks, target, desc)
    if lo and hi:
        count = max(hi[0] - lo[0] - 1, 0)
        return None if lo[1] == target else (lo[0] + 1, hi[0] - 1, count)
    if lo:
        return (lo[0] + 1, total, max(total - lo[0], 0) if total else None)
    if hi:
        return (1, hi[0] - 1, hi[0] - 1)
    return None


def zone_line(z):
    first, last, count = z
    if count == 0:
        return 'remaining zone: none, no image is left to review between the landmarks'
    if last is None:  # the book's size is not known, so the zone is not bounded either
        return (f'remaining zone: image {first} onwards (how many images the book has is not known: '
                'give --total to bound it)')
    return f'remaining zone: image {first} to image {last}' + ('' if count is None else f' ({count} images)')


def check_total(marks, total):
    if total and marks and total < marks[-1][0]:
        raise SystemExit(f'--total {total} is below image {marks[-1][0]}, which is already marked')


def cmd_next(args):
    marks = landmarks(read_log(log_path(args)), args.book)
    total = book_total(args, args.book)
    check_total(marks, total)
    target = parse_date(args.target)
    if gone := missing_years(log_path(args), args.book, target.year, target.year):
        print(missing_warning(log_path(args), args.book, gone))
        return 1
    desc = descending(log_path(args), args.book)
    image, why = suggest(marks, target, total, desc)
    print(why if image is None else f'open image {image}: {why}')
    z = zone(marks, target, total, desc)
    if z:
        print(zone_line(z))
    return 1 if image is None else 0


def cmd_show(args):
    vrows = views(read_log(log_path(args)), args.book)
    for r in vrows:
        extra = '  '.join(x for x in (r['note'], f"acts: {r['acts']}" if r['acts'] else '',
                                      f"priest: {r['priest']}" if r['priest'] else '') if x)
        print(f"{int(r['image']):6d}  {parse_date(r['date'])}" + (f'  {extra}' if extra else ''))
    marks = [(int(r['image']), parse_date(r['date']), r['note']) for r in vrows]
    if args.target:
        target = parse_date(args.target)
        desc = descending(log_path(args), args.book)
        if gone := missing_years(log_path(args), args.book, target.year, target.year):
            print(missing_warning(log_path(args), args.book, gone))
        if bracket_warning := chronology_issue(marks, desc):
            print(bracket_warning)
            return 0  # the recorded landmarks were shown, but no reliable bracket can be calculated
        lo, hi = window(marks, target, desc)
        print(f"target {args.target}: from image {lo[0] if lo else '?'} to image {hi[0] if hi else '?'}")
    return 0


def cmd_status(args):
    marks = landmarks(read_log(log_path(args)), args.book)
    if not marks:
        print(f'{args.book}: no landmarks yet. Open an image, then: gwt-books add --book "{args.book}" --image N --date D')
        return 1
    total = book_total(args, args.book)
    check_total(marks, total)
    print(f'{args.book}: {len(marks)} landmarks, images {marks[0][0]} to {marks[-1][0]}, dates {marks[0][1]} to {marks[-1][1]}')
    if args.target:
        target = parse_date(args.target)
        if gone := missing_years(log_path(args), args.book, target.year, target.year):
            print(missing_warning(log_path(args), args.book, gone))
            return 1
        desc = descending(log_path(args), args.book)
        image, why = suggest(marks, target, total, desc)
        print(f'target {args.target}: ' + (f'next open image {image} ({why})' if image else why))
        z = zone(marks, target, total, desc)
        if z:
            print(zone_line(z))
    return 0


def same_file(a, b):
    """True if two paths are the same file: the same path, a symlink to it, or a hard link to it."""
    if os.path.realpath(a) == os.path.realpath(b):
        return True
    return os.path.exists(a) and os.path.exists(b) and os.path.samefile(a, b)


def cmd_books(args):
    """Every book in the log, one line: landmarks, the images and dates they span, and how many views
    have their acts or officiant recorded, so the next book to work is easy to pick."""
    rows = read_log(log_path(args))
    books = {}
    for r in rows:
        books.setdefault(r['book'], {})[int(r['image'])] = r
    if not books:
        print('no books yet: gwt-books add --book B --image N --date D')
        return 1
    gaps = book_gaps(getattr(args, 'books', None))
    print('book\tlandmarks\timages\tdates\tacts\tpriest' + ('\tgaps' if gaps else ''))
    for name in sorted(books):
        vs = [books[name][n] for n in sorted(books[name])]
        dates = [parse_date(r['date']) for r in vs]
        acts = sum(1 for r in vs if r['acts'])
        priest = sum(1 for r in vs if r['priest'])
        tail = f"\t{gaps[name]}" if gaps else ''
        print(f"{name}\t{len(vs)}\t{vs[0]['image']}..{vs[-1]['image']}\t{dates[0]}..{dates[-1]}\t{acts}\t{priest}{tail}")
    return 0


def read_so_far(vrows, lo=None, hi=None, desc=False, total=None):
    """What a second reader needs to resume: the views whose date falls in the range, the last of them read, the
    image to open next, and the warnings that keep the range from being read as finished when the log only covers
    part of it. A view is a landmark a person recorded after opening the image, so the last one is the furthest
    the first reader got, not the last date in the book."""
    inside = [r for r in vrows
              if (lo is None or parse_date(r['date']) >= lo) and (hi is None or parse_date(r['date']) <= hi)]
    warnings = []
    earliest = min(parse_date(r['date']) for r in vrows) if vrows else None
    if earliest is not None and lo is not None and lo < earliest:
        warnings.append(f'the range starts before the earliest view recorded ({earliest}): '
                        'views before it are not in the log')
    latest = max(parse_date(r['date']) for r in vrows) if vrows else None
    if latest is not None and hi is not None and hi > latest:
        warnings.append(f'the range ends after the latest view recorded ({latest}): '
                        'views after it are not in the log')
    if not inside:
        return dict(views=[], last_view=None, next_image=None, warnings=warnings)
    inside = sorted(inside, key=lambda r: int(r['image']))
    marks = [(int(r['image']), parse_date(r['date']), r['note']) for r in inside]
    if issue := chronology_issue(marks, desc):
        warnings.append(issue)
    stopped, nxt = handover_ends([n for n, _, _ in marks], desc, total)
    last = next(r for r in inside if int(r['image']) == stopped)
    return dict(views=inside, last_view=last, next_image=nxt, warnings=warnings)


def cmd_read_so_far(args):
    lo = parse_date(args.from_date) if args.from_date else None
    hi = parse_end(args.to_date) if args.to_date else None
    if lo and hi and lo > hi:
        raise SystemExit('--from is after --to')
    vrows = views(read_log(log_path(args)), args.book)
    if not vrows:
        print(f'{args.book}: no views recorded yet; there is nothing to hand over', file=sys.stderr)
        return 1
    got = read_so_far(vrows, lo, hi, descending(log_path(args), args.book),
                       book_total(args, args.book))
    if gone := missing_years(log_path(args), args.book, lo.year if lo else 0, hi.year if hi else 9999):
        got['warnings'].append(missing_warning(log_path(args), args.book, gone))
    if not got['views']:
        print(f"{args.book}: no view of the book shows a date inside {args.from_date or '-'}..{args.to_date or '-'}; "
              'the range cannot be resumed from this log', file=sys.stderr)
        for warning in got['warnings']:
            print(f'gwt-books: {warning}', file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(dict(book=args.book, range=dict(**{'from': args.from_date}, to=args.to_date),
                              views=[dict(image=int(r['image']), date=r['date'], acts=r['acts'],
                                          priest=r['priest'], note=r['note'], recorded=r['seen'])
                                     for r in got['views']],
                              last_view=dict(image=int(got['last_view']['image']),
                                             date=got['last_view']['date'], recorded=got['last_view']['seen']),
                              next_image=got['next_image'], warnings=got['warnings'],
                              resume_needs=RESUME_NEEDS), ensure_ascii=False, indent=1))
    else:
        print('image\tdate\tacts\tpriest\trecorded')
        for r in got['views']:
            print(f"{int(r['image'])}\t{r['date']}\t{r['acts']}\t{r['priest']}\t{r['seen']}")
        last = got['last_view']
        print(f"last view read: image {int(last['image'])} ({last['date']}, recorded {last['seen']})")
        if got['next_image'] is None:
            print('next view to open: none, the reading reached the end of the book in this direction')
        else:
            print(f"next view to open: image {got['next_image']} "
                  '(no landmark yet: open it and record what it shows)')
        print('resume needs: ' + '; '.join(RESUME_NEEDS))
    for warning in got['warnings']:
        print(f'gwt-books: {warning}', file=sys.stderr)
    return 0


RESUME_NEEDS = ('the date the image shows', 'the acts it holds, as read', 'the officiant named on it')


MERGE_FIELDS = ('note', 'acts', 'priest')


def note_rows(log):
    """Every note the sidecar beside a log holds, as (book, kind, value), in the order it was written."""
    path = notes_path(log)
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:
        cells = [line.split('\t') for line in fh.read().splitlines()]
    return [(c[0], c[1], c[2]) for c in cells if len(c) == 4 and c[0].strip()]


def merge_logs(paths):
    """Unite logs into one: one row per book, image and date, the row read earliest, and the disagreements between
    the rows of one view named. Returns (rows, warnings, counts)."""
    rows, warnings, read = {}, [], {'in': 0, 'kept': 0, 'twice': 0}
    for path in paths:
        # read_log is the one rule for what a log is: it refuses a foreign file naming the file and the line,
        # and it reads an older log that stops at note or seen, so merge takes the same logs the other commands do.
        for row in read_log(path):
            read['in'] += 1
            key = (row['book'], int(row['image']), parse_date(row['date']))
            have = rows.get(key)
            if have is None:
                rows[key] = row
                continue
            read['twice'] += 1
            if (row['seen'] or '9999') < (have['seen'] or '9999'):
                rows[key], have = row, rows[key]
            differ = [k for k in MERGE_FIELDS if row[k] != have[k]]
            if differ:
                warnings.append(f"{key[0]} image {key[1]} ({row['date']}): the two logs disagree on "
                                + ', '.join(differ) + f"; kept the row read earliest ({rows[key]['seen']})")
    read['kept'] = len(rows)
    out = [rows[k] for k in sorted(rows)]
    return out, warnings, read


def cmd_total(args):
    """Record the size of a book once, beside the log, so `next` and `status` stop asking for it every time."""
    log = log_path(args)
    check_total(landmarks(read_log(log), args.book), args.total)  # a size below an image already read is refused here
    path = totals_path(log)
    rows = read_totals(log)
    if args.book in rows and rows[args.book] != args.total:  # a book has one size: one of the two counts is wrong
        print(f'gwt-books: {args.book} was recorded as {rows[args.book]} images; this says {args.total}: one of the '
              'two is wrong, count the images again', file=sys.stderr)
    rows[args.book] = args.total
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        for name in sorted(rows):
            fh.write(f'{name}\t{rows[name]}\n')
    print(f'{args.book}: {args.total} images recorded in {path}')
    return 0


def cmd_direction(args):
    add_note(log_path(args), args.book, 'direction', args.way)
    print(f'{args.book}: dates run {args.way} with the image number')
    return 0


def cmd_missing(args):
    year_ranges(args.years)
    add_note(log_path(args), args.book, 'missing', args.years.replace(' ', ''))
    print(f'{args.book}: {args.years} declared missing')
    return 0


def cmd_sought(args):
    add_note(log_path(args), args.book, 'sought', clean(args.text, 'the text'))
    print(f'{args.book}: noted what is sought')
    return 0


def letters(log, book):
    """{letter: first image of its block}, the latest record of each letter."""
    return {value.split()[0]: int(value.split()[1]) for value in read_notes(log, book, 'letter')}


def cmd_letter(args):
    """A marriage index bound by the groom's given name: where the block of one initial starts."""
    letter = unicodedata.normalize('NFD', args.letter.strip())[:1].upper()
    if not letter.isalpha():
        raise SystemExit(f'--letter {args.letter!r}: give the initial of the given name')
    log = log_path(args)
    if args.image:
        known = letters(log, args.book)
        if letter in known and known[letter] != args.image:  # an index starts where it starts: one reading is wrong
            print(f'gwt-books: {args.book} letter {letter} was recorded at image {known[letter]}; this says '
                  f'{args.image}: one of the two is wrong, look at the index again', file=sys.stderr)
        add_note(log, args.book, 'letter', f'{letter} {args.image}')
        print(f'{args.book}: letter {letter} starts at image {args.image}')
        return 0
    known = letters(log, args.book)
    desc = descending(log, args.book)
    before = max((x for x in known if x < letter), default=None)
    after = min((x for x in known if x > letter), default=None)
    end = f'to image {known[after]} (where {after} starts)' if after else 'to the end of the index'
    if letter in known:
        print(f'letter {letter}: image {known[letter]} {end}')
        return 0
    start = f'from image {known[before]} (where {before} starts)' if before else 'from the first image'
    if desc and (before is not None or after is not None):
        # a book read downwards runs the other way: a later letter sits at a lower image, so a missing letter is
        # looked for going down the book, and its ends are the book's own ends, not its first images.
        if before is not None and after is not None:
            print(f'letter {letter} has no recorded start: look from image {known[before]} (where {before} starts) '
                  f'down to image {known[after]} (where {after} starts)')
        elif after is not None:  # no earlier letter known: in a downward index it sits past the last image
            print(f'letter {letter} has no recorded start: look from image {known[after]} (where {after} starts) '
                  'to the end of the book')
        else:  # no later letter known: it sits past the lowest image read
            print(f'letter {letter} has no recorded start: look from image {known[before]} (where {before} starts) '
                  'down to the first image')
        return 1
    print(f'letter {letter} has no recorded start: look {start} {end}')
    return 1


def unrecorded(seen, total):
    """The images from 1 to total with no landmark, as '3' and '7-9'."""
    out, previous = [], 0
    for n in sorted(x for x in seen if x <= total) + [total + 1]:
        if n > previous + 1:
            out.append(str(previous + 1) if n == previous + 2 else f'{previous + 1}-{n - 1}')
        previous = n
    return out


def view_states(rows, total=None):
    """Every vue of a book in one of three states: `leida` (there is an act), `no leida` (it was opened and
    there was no act: its note says what was read) and `sin abrir` (there is no record). The first two come with
    their date and their note, which is where the reader wrote down the faces read; the missing ones come counted
    and in stretches, so the page does not fill up."""
    states = {}
    for r in rows:
        try:
            image = int(r['image'])
        except (KeyError, TypeError, ValueError):
            continue
        act = (r.get('acts') or '').strip()
        states[image] = dict(image=image, state='leida' if act else 'no leida', date=r.get('date') or '-',
                             note=(r.get('note') or '').strip() or '-', acts=act or '-')
    out = [states[n] for n in sorted(states)]
    top = total or (max(states) if states else 0)
    out.append(dict(image=None, state='sin abrir', date='-', note='-', acts='-',
                    missing=[n for n in range(1, top + 1) if n not in states], total=top))
    return out


def handover_ends(marks, desc, total=None):
    """(the view the reading stopped at, the next image to open or None) for a book read up or down.

    `views()` sorts by image number, so the last row of the list is the highest image whatever the direction: in a
    book read downwards the reading stopped at the lowest image. The next image follows the direction, and it is
    None when it would fall outside the book: image 0 is not a view."""
    if not marks:
        return None, None
    last = min(marks) if desc else max(marks)
    nxt = last - 1 if desc else last + 1
    if nxt < 1 or (total and nxt > total):
        return last, None
    return last, nxt


def relevo_page(args, log, book, vrows):
    """The lines of one book's handover page: where the reading stopped, what is left, and what was sought."""
    lines = []
    marks = [(int(r['image']), parse_date(r['date']), r['note']) for r in vrows]
    total = read_totals(log).get(book) if getattr(args, 'total', None) is None else args.total
    check_total(marks, total)
    desc = descending(log, book)
    lines += [f'# Relevo: {book}', '', f'Direction: {"descending" if desc else "ascending"}']
    stopped, nxt = handover_ends([n for n, _, _ in marks], desc, total)
    if stopped is not None:
        last = next(r for r in vrows if int(r['image']) == stopped)
        lines.append(f'Last view: image {stopped} ({last["date"]}, recorded {last["seen"]}'
                     + (f', by {last["reader"]}' if last.get('reader') else '') + ')')
        if nxt is None:
            lines.append('Next view to open: none, the reading reached the end of the book in this direction')
        else:
            lines.append(f'Next view to open: image {nxt}')
    else:
        lines.append('Last view: none recorded')
    seen = [n for n, _, _ in marks]
    top = total or max(seen, default=0)
    gaps = ', '.join(unrecorded(seen, top)) or 'none'
    lines.append(f'Images with no landmark (1-{top}{"" if total else ", book size not recorded"}): {gaps}')
    if getattr(args, 'estados', False):
        lines += ['', '## Estado de las vistas', 'vista\testado\tfecha\tnota']
        for row in view_states(vrows, top):
            if row['state'] == 'sin abrir':
                falta = row['missing']
                lines.append(f"-\tsin abrir\t-\t{len(falta)} de {row['total']}: "
                             + (', '.join(f'{n}' for n in falta[:20]) + ('...' if len(falta) > 20 else '')
                                if falta else 'ninguna'))
                continue
            lines.append(f"{row['image']}\t{row['state']}\t{row['date']}\t{row['note']}")
    gaps_declared = book_gaps(getattr(args, 'books', None)).get(book, '')
    lines += index_links(getattr(args, 'books', None), book)
    for title, rows in (('Ranges the collection does not have', [gaps_declared] if gaps_declared else []),
                        ('Declared missing years', read_notes(log, book, 'missing')),
                        ('Date contradictions (or a second series)', chronology_issues(marks, desc)),
                        ('Letter blocks', [f'{k}: image {v}' for k, v in sorted(letters(log, book).items())]),
                        ('Sought', read_notes(log, book, 'sought'))):
        lines += ['', f'## {title}'] + ([f'- {x}' for x in rows] or ['- none recorded'])
    return lines


def reader_rows(rows, reader):
    """The rows one reader recorded: the reader column is free text, compared without case or space around."""
    if not reader:
        return rows
    want = fold_text(reader)
    return [r for r in rows if fold_text(r.get('reader') or '') == want]


def cmd_relevo(args):
    """One page per book for whoever picks it up, or one page for every book the log holds."""
    log = log_path(args)
    rows = reader_rows(read_log(log), getattr(args, 'reader', ''))
    books = sorted({r['book'] for r in rows}) if getattr(args, 'all', False) else [args.book]
    if not getattr(args, 'all', False) and not args.book:
        raise SystemExit('relevo wants --book BOOK, or --all for every book in the log')
    if getattr(args, 'all', False) and not books:
        print('relevo: the log holds no views' + (f' by {args.reader}' if getattr(args, 'reader', '') else ''),
              file=sys.stderr)
        return 1
    pages = []
    for book in books:
        vrows = views(rows, book)
        if not vrows and not getattr(args, 'all', False):
            print(f'{book}: no views recorded yet; there is nothing to hand over', file=sys.stderr)
            return 1
        pages.append((book, vrows))
    if getattr(args, 'all', False):
        print(f'# Relevo: {len(pages)} book(s)' + (f' read by {args.reader}' if getattr(args, 'reader', '') else ''))
        print('libro\tvistas\tultima_vista\tultima_fecha\tsiguiente\tbuscado')
        for book, vrows in pages:
            desc = descending(log, book)
            total = read_totals(log).get(book)
            stopped, nxt = handover_ends([int(r['image']) for r in vrows], desc, total)
            last = next((r for r in vrows if int(r['image']) == stopped), None)
            print('\t'.join([book, str(len(vrows)), str(stopped) if stopped is not None else '-',
                             last['date'] if last else '-', str(nxt) if nxt is not None else '-',
                             str(len(read_notes(log, book, 'sought')))]))
        print('')
    for book, vrows in pages:
        for line in relevo_page(args, log, book, vrows):
            print(line)
        print('')
    return 0


def index_links(path, book):
    """'Index X describes volume Y' lines for a book, from the sheet's optional `describes` column."""
    if not path:
        return []
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004 - the file the user named
        rows = list(csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE))
    return [f"Index {r['book']} describes volume {r['describes']}" for r in rows
            if r.get('book') and r.get('describes') and book in (r['book'], r['describes'])]


INDEX_COLUMNS = ('parish', 'tipo', 'first_year', 'last_year', 'estado', 'orden', 'ref', 'checked')


def load_indices(path):
    """The rows of the index map, a TSV kept outside this repository; any bad row stops the run with its line."""
    try:
        with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004 - the file the user named
            reader = csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE)
            columns, rows = tuple(reader.fieldnames or ()), list(reader)
    except OSError as e:
        raise SystemExit(f'{path}: {e.strerror}') from e
    if columns != INDEX_COLUMNS:
        raise SystemExit(f'{path}: the columns are {", ".join(INDEX_COLUMNS)}')
    for number, row in enumerate(rows, 2):
        first, last = row['first_year'] or '', row['last_year'] or ''
        if not (row['parish'] or '').strip() or row['estado'] not in ('index', 'no-index') or \
                not (first.isdecimal() and last.isdecimal()) or int(first) > int(last):
            raise SystemExit(f'{path}: line {number} needs a parish, estado index or no-index and two years in order')
    return rows


def cmd_indices(args):
    """What indices a parish has, by period, from a TSV the user keeps."""
    path = args.map or os.environ.get('GWT_INDICES')
    if not path:
        raise SystemExit('indices needs --map FILE or $GWT_INDICES')
    rows = load_indices(path)
    found = []
    for row in rows:
        if fold_text(row['parish']) == fold_text(args.parish) and (not args.tipo or row['tipo'] == args.tipo) and \
                (args.year is None or int(row['first_year']) <= args.year <= int(row['last_year'])):
            found.append(row)
    if not found:
        print('nothing recorded for that parish and period: unknown, not "no index"')
        return 1
    print('\t'.join(INDEX_COLUMNS))
    for row in found:
        print('\t'.join(row[c] or '' for c in INDEX_COLUMNS))
    return 0


def fold_text(text):
    plain = unicodedata.normalize('NFD', text.casefold())
    return ' '.join(''.join(c for c in plain if not unicodedata.combining(c)).split())


def carry_sidecars(paths, out, books):
    """Bring what the logs keep beside them into the merged log: each book's direction, its size, the years declared
    missing and what is sought. Without this a merge silently turns a book read downwards into one read upwards and
    forgets how big it is. What the output already said is read first, like another log of the merge, so merging twice
    neither repeats a note nor changes a criterion the output already had without saying so: the first one read is
    kept and a disagreement is named."""
    notes, seen, totals, warnings = [], {}, {}, []
    for position, path in enumerate([out, *paths]):
        keep_all = position == 0  # what the output already says is kept, also for books this merge does not touch
        current = {}  # inside one log the note that holds is the last one written: a reader corrects by adding
        for book, kind, value in note_rows(path):
            if book not in books and not keep_all:
                continue
            if kind in ('missing', 'sought'):  # declared, not corrected: every value of the log stands
                current[(book, kind, value)] = value
            elif kind == 'letter':  # one note per letter, and the last one for that letter holds
                current[(book, kind, value.split()[0] if value.split() else value)] = value
            else:
                current[(book, kind)] = value
        for key, value in current.items():
            book, kind = key[0], key[1]
            had = seen.get(key)
            if had is not None:
                if had != value:
                    warnings.append(f'{book}: the logs disagree on {kind} ({had} and {value}); keeping {had}')
                continue
            seen[key] = value
            notes.append((book, kind, value))
        for book, size in read_totals(path).items():
            if book not in books and not keep_all:
                continue
            if book in totals and totals[book] != size:
                warnings.append(f'{book}: the logs disagree on its size ({totals[book]} and {size}); keeping {totals[book]}')
                continue
            totals.setdefault(book, size)
    if notes:  # written from scratch: the sidecars of the output are the merged ones, not a growing pile
        path = notes_path(out)
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            for book, kind, value in notes:
                fh.write('\t'.join([book, kind, value, datetime.date.today().isoformat()]) + '\n')
    if totals:
        with open(totals_path(out), 'w', encoding='utf-8') as fh:
            for book, size in totals.items():
                fh.write(f'{book}\t{size}\n')
    return warnings


def cmd_merge(args):
    paths = args.logs
    if len(paths) < 2:
        raise SystemExit('merge needs at least two logs to unite')
    for path in paths:
        if not os.path.isfile(path):
            raise SystemExit(f'{path}: no such log')
    if any(same_file(args.out, p) for p in paths):
        raise SystemExit(f'{args.out}: refusing to write over one of the logs being merged; give another file')
    rows, warnings, read = merge_logs(paths)
    with open(args.out, 'w', encoding='utf-8') as fh:
        fh.write('\t'.join(COLUMNS) + '\n')
        for r in rows:
            fh.write('\t'.join(str(r[c]) for c in COLUMNS) + '\n')
    warnings += carry_sidecars(paths, args.out, {r['book'] for r in rows})
    for warning in warnings:
        print(f'gwt-books: {warning}', file=sys.stderr)
    print(f"merged {len(paths)} logs: {read['in']} rows read, {read['twice']} of them on a view another log "
          f"already had, {read['kept']} rows in {args.out}")
    return 0


def cmd_export(args):
    log = log_path(args)
    vrows = views(read_log(log), args.book)
    if args.out and same_file(args.out, log):
        raise SystemExit('--out is the log file itself: export would destroy the other books in it')
    if not args.out:
        write_csv(sys.stdout, args.book, vrows)
        return 0
    directory = os.path.dirname(os.path.abspath(args.out))
    fd, tmp = tempfile.mkstemp(prefix='.gwt-books-', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'w', newline='', encoding='utf-8') as fh:
            write_csv(fh, args.book, vrows)
        os.replace(tmp, args.out)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)
    return 0


def write_csv(out, book, vrows):
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(('book', 'image', 'date', 'note', 'acts', 'priest'))
    for r in vrows:
        writer.writerow((book, r['image'], parse_date(r['date']).isoformat(), r['note'], r['acts'], r['priest']))


def seam_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key in JSON file')
        result[key] = value
    return result


def date_extent(text):
    """A short date is an interval, unlike a single-book navigation landmark."""
    match = DATE.fullmatch(text) if isinstance(text, str) else None
    if not match:
        raise ValueError('expected YYYY, YYYY-MM or YYYY-MM-DD')
    year, month, day = (int(part) if part else None for part in match.groups())
    lower = datetime.date(year, month if month is not None else 1, day if day is not None else 1)
    if day is not None:
        return lower, lower
    if month is None:
        return lower, datetime.date(year, 12, 31)
    return lower, datetime.date(year, month, calendar.monthrange(year, month)[1])


def seam_boundary(record):
    if not isinstance(record, dict):
        raise ValueError('each boundary needs a record')
    scope = ('series', 'parish', 'kind')
    for field in ('book', *scope):
        label = record.get(field)
        if not isinstance(label, str) or not label.strip() or label.strip() != label or any(ord(c) < 32 for c in label):
            raise ValueError(f'invalid boundary {field}')
    if type(record.get('image')) is not int or record['image'] < 1:
        raise ValueError('invalid boundary image')
    if type(record.get('boundary_verified')) is not bool:
        raise ValueError('boundary_verified must be a boolean')
    if record.get('evidence') not in ('read-entry', 'heading', 'catalogue', 'unknown'):
        raise ValueError('invalid boundary evidence')
    return tuple(record[k] for k in scope), date_extent(record.get('date'))


def seam_priority(pair, lo, hi):
    if not isinstance(pair, dict) or type(pair.get('schema_version')) is not int or pair['schema_version'] != 1:
        raise ValueError('expected seam schema_version 1')
    if type(pair.get('adjacency_verified')) is not bool:
        raise ValueError('adjacency_verified must be a boolean')
    left, right = pair.get('left'), pair.get('right')
    left_scope, (last, last_high) = seam_boundary(left)
    right_scope, (first, first_high) = seam_boundary(right)
    order = [left['book'], right['book']]
    if order[0] == order[1]:
        raise ValueError('expected two distinct books')
    if not pair['adjacency_verified']:
        return order, 'adjacency-unverified'
    if left_scope != right_scope:
        return order, 'different-series'
    if any(not row['boundary_verified'] or row['evidence'] != 'read-entry' for row in (left, right)):
        return order, 'boundary-unverified'
    if last != last_high or first != first_high:
        return order, 'boundary-not-day-precise'
    if last >= first:
        return order, 'boundary-overlap'
    if not lo.year == hi.year == last.year == first.year:
        return order, 'different-year'
    if hi <= last:
        return order, 'before-boundary'
    if lo >= first:
        return order[::-1], 'after-boundary'
    return order, 'target-crosses-boundary'


def cmd_order_volumes(args):
    try:
        lo, _ = date_extent(args.from_date)
        _, hi = date_extent(args.to_date)
        if lo > hi:
            raise ValueError('--from must not be after --to')
        with open(args.seam, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            order, reason = seam_priority(json.load(fh, object_pairs_hook=seam_json_object), lo, hi)
    except (ValueError, OSError) as error:
        print(f'gwt-books order-volumes: {error}', file=sys.stderr)
        return 2
    preferred = reason in ('before-boundary', 'after-boundary')
    print(json.dumps(dict(schema_version=1, status='start-with' if preferred else 'review-both',
                          order=order, reason=reason, target=[lo.isoformat(), hi.isoformat()],
                          scope='reading order only; neither book excluded'), ensure_ascii=False))
    return 0 if preferred else 1


VIEW_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}')


def _review_view(row):
    if not isinstance(row, dict) or type(row.get('image')) is not int or row['image'] < 1:
        raise ValueError('expected a positive view ordinal')
    quality = row.get('legibility')
    if quality not in ('legible', 'partial', 'illegible', 'unknown') or type(row.get('whole_view_checked')) is not bool:
        raise ValueError('expected legibility and a whole-view attestation')
    surfaces = row.get('surfaces')
    if not isinstance(surfaces, list) or len(surfaces) > 2:
        raise ValueError('expected a list of up to two folio faces')
    faces = []
    for face in surfaces:
        if not isinstance(face, dict) or type(face.get('folio')) is not int or face['folio'] < 1 or face.get('side') not in ('r', 'v'):
            raise ValueError('expected a positive folio and a recto or verso side')
        # Same ordering as a two-page spread in gwt-film: n recto, n verso, then n+1 recto.
        faces.append(2 * face['folio'] + (face['side'] == 'v'))
    return (row['image'], quality, row['whole_view_checked'], faces)


def _folio_face(index):
    return dict(folio=index // 2, side='v' if index % 2 else 'r')


def review_views(raw):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected review-views schema_version 1')
    keys = ('book_id', 'edition_id', 'section_id')
    if any(not isinstance(raw.get(key), str) or not VIEW_ID.fullmatch(raw[key]) for key in keys):
        raise ValueError('expected opaque book, edition and section identifiers')
    if raw.get('pagination') not in ('verified-folio-sequence', 'unknown'):
        raise ValueError('invalid pagination attestation')
    views = raw.get('views')
    if not isinstance(views, list) or len(views) != 2:
        raise ValueError('expected exactly two views')
    first, last = (_review_view(row) for row in views)
    if first[0] >= last[0]:
        raise ValueError('views must be distinct and in image order')
    result = dict(schema_version=1, **{key: raw[key] for key in keys}, images=[first[0], last[0]],
                  scope='review cues only; not evidence of coverage or an absent leaf')
    copy = [image for image, quality, _, _ in (first, last) if quality in ('partial', 'illegible')]
    if copy:
        return dict(result, status='review-copy', copy_images=copy)
    if (last[0] != first[0] + 1 or raw['pagination'] != 'verified-folio-sequence'
            or any(quality != 'legible' or not whole or not faces for _, quality, whole, faces in (first, last))):
        return dict(result, status='insufficient')
    if any(len(faces) == 2 and faces[1] != faces[0] + 1 for faces in (first[3], last[3])) or first[3][-1] >= last[3][0]:
        return dict(result, status='ambiguous')
    low, high = first[3][-1] + 1, last[3][0] - 1
    if high - low + 1 > 2:
        return dict(result, status='ambiguous')
    if low <= high:
        return dict(result, status='review-folio-run', folio_run=[_folio_face(low), _folio_face(high)])
    return dict(result, status='no-discontinuity-detected')


def cmd_review_views(args):
    try:
        with open(args.manifest, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            result = review_views(json.load(fh, object_pairs_hook=seam_json_object))
    except (ValueError, OSError) as error:
        print(f'gwt-books review-views: {error}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


LOCATOR_SCOPE = ('book', 'edition', 'section', 'source')
LOCATOR_KEY = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}')
VISIBLE_CITE_KEY = re.compile(r'[A-Za-z]{1,4}[0-9]{4,}')
IMAGE_LOCATOR = re.compile(r'(?:imagen|vista) ([1-9][0-9]{0,8})', re.I)


def _locator_scope(raw):
    if not isinstance(raw, dict) or any(not isinstance(raw.get(key), str) or not LOCATOR_KEY.fullmatch(raw[key])
                                        for key in LOCATOR_SCOPE):
        raise ValueError('expected opaque book, edition, section and source keys')
    return tuple(raw[key] for key in LOCATOR_SCOPE)


def _locator_day(text):
    if not isinstance(text, str) or len(text) != 10:
        return None
    try:
        first, last = date_extent(text)
    except ValueError:
        return None
    return first if first == last else None


def review_locator(raw):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected review-locator schema_version 1')
    citation, target, log = (raw.get(key) for key in ('locator', 'target', 'log'))
    a, b = _locator_scope(target), _locator_scope(log)
    if (not isinstance(citation, dict) or any(not isinstance(citation.get(key), str) or not VISIBLE_CITE_KEY.fullmatch(citation[key])
                                             for key in ('id', 'source'))
            or type(target.get('date_verified')) is not bool or type(log.get('order_verified')) is not bool):
        raise ValueError('expected one visible locator row and explicit date/order attestations')
    result = dict(schema_version=1, status='insufficient', scope='citation review only; no relocation or new original verified')
    text_page = citation.get('page')
    exact_view = IMAGE_LOCATOR.fullmatch(text_page) if isinstance(text_page, str) else None
    target_day = _locator_day(target.get('date'))
    if a != b or citation['source'] != a[-1] or not target_day or not exact_view or not target['date_verified'] or not log['order_verified']:
        return result
    image = int(exact_view[1])
    raw_anchors = log.get('anchors')
    if not isinstance(raw_anchors, list) or len(raw_anchors) > 10000:
        raise ValueError('expected a list of view anchors')
    anchors = {}
    for row in raw_anchors:
        if not isinstance(row, dict) or type(row.get('image')) is not int or row['image'] <= 0 or type(row.get('verified')) is not bool:
            raise ValueError('expected positive anchor ordinal and explicit verification')
        if row['image'] in anchors:
            raise ValueError('duplicate anchor ordinal')
        anchors[row['image']] = _locator_day(row.get('date')) if row['verified'] else None
    earlier = max((n for n in anchors if n < image), default=None)
    later = min((n for n in anchors if n > image), default=None)
    if earlier is None or later is None or anchors[earlier] is None or anchors[later] is None:
        return result
    known = [d for _, d in sorted(anchors.items()) if d is not None]
    if any(left > right for left, right in zip(known, known[1:])):
        return result
    if anchors[earlier] <= target_day <= anchors[later]:
        return dict(result, status='compatible')
    return dict(result, status='review-view', image=image, lower_image=earlier, upper_image=later)


def cmd_review_locator(args):
    try:
        with open(args.manifest, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            result = review_locator(json.load(fh, object_pairs_hook=seam_json_object))
    except (OSError, ValueError) as exc:
        print(f'gwt-books review-locator: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True))
    return 0


_LETTERS = str.maketrans({'ø': 'o', 'ß': 'ss', 'æ': 'ae', 'œ': 'oe', 'đ': 'd', 'ð': 'd', 'ł': 'l', 'þ': 'th'})


def _folded(text):
    """Words as they compare: lower case, no accents, a letter NFKD does not decompose written out, punctuation to
    spaces."""
    flat = unicodedata.normalize('NFKD', str(text or '')).lower().translate(_LETTERS)
    flat = ''.join(c for c in flat if not unicodedata.combining(c)).lower()
    return ' '.join(re.sub(r'[^0-9a-z]+', ' ', flat).split())


DASHES = ('-', '\u2013', '\u2014')


def _said(value):
    """What a log cell says, or '' when it says nothing: a lone dash, short or long, is how the log writes "none",
    and counting it as a reading would say an entry was read when nobody opened it."""
    text = (value or '').strip()
    return '' if text in DASHES else text


def dup_acts(rows, places=None, portals=None):
    """The same entry seen in more than one book: one original, several copies. Two rows from different books on
    the same date are a candidate; when what was read on them folds to the same words, the candidate is strong.
    Two books the catalogue puts in different parishes are two different acts, never a copy: one date in two
    parishes is a coincidence of the calendar. A book the sheet leaves without a parish could be either, so it is
    still offered against every parish of that day. Without the sheet nothing changes.
    It never says they are the same act: that takes reading both, so the verdict only says where to look."""
    places = places or {}
    portals = portals or {}
    by_date = {}
    for row in rows:
        by_date.setdefault(row['date'], []).append(row)
    out = []
    for day in sorted(by_date):
        by_place, loose = {}, []
        for row in by_date[day]:
            place = (places.get(row['book']) or '').strip()
            if place:
                by_place.setdefault(_folded(place), [place, []])[1].append(row)
            else:
                loose.append(row)
        groups = ([(by_place[k][0], by_place[k][1] + loose) for k in sorted(by_place)]
                  if by_place else [('', by_date[day])])
        for place, group in groups:
            books = sorted({r['book'] for r in group})
            if len(books) < 2:
                continue
            words = {_folded(_said(r.get('acts')) + ' ' + _said(r.get('note'))) for r in group}
            one = len(words) == 1 and all(words)
            seen_in = sorted({portals[b] for b in books if portals.get(b)})
            by_portal = {}
            for r in group:
                portal = portals.get(r['book'])
                if portal:
                    by_portal.setdefault(portal, []).append(f"{r['book']}:{r['image']}")
            read = any(_said(r.get('acts')) or _said(r.get('note')) for r in group)
            out.append({'date': day, 'books': books, 'portals': seen_in or [],
                        'by_portal': by_portal, 'original_read': read,
                        'place': place or '-',
                        'views': [f"{r['book']}:{r['image']}" for r in group],
                        'acts': '; '.join(sorted({r['acts'] for r in group if r.get('acts')})),
                        'verdict': ('one original, several portals' if one and len(seen_in) > 1 else
                                    'one original, several copies' if one else 'review')})
    return out


def book_gaps(path):
    """The ranges each book does not have, from the catalogue sheet's `book` and `gaps` columns: what the collection
    lacks is written down instead of looked for again. A sheet without that column changes nothing."""
    if not path:
        return {}
    try:
        with open(path, encoding='utf-8-sig') as fh:
            head = [h.strip().lower() for h in fh.readline().rstrip('\n').split('\t')]
            if 'book' not in head or 'gaps' not in head:
                return {}
            ib, ig = head.index('book'), head.index('gaps')
            out = {}
            for line in fh:
                cells = line.rstrip('\n').split('\t')
                if len(cells) <= max(ib, ig):
                    continue
                book, gaps = cells[ib].strip(), cells[ig].strip()
                if book and gaps:
                    out[book] = gaps
            return out
    except OSError:
        return {}


def book_portals(path):
    """The portal each book comes from, from the catalogue sheet's `book` and `portal` columns: the same entry in
    two portals is one original seen twice, and that is worth saying apart from two images of the same book. A
    sheet that does not exist, or that has no such columns, changes nothing: the copies are then all of one portal."""
    if not path:
        return {}
    try:
        with open(path, encoding='utf-8-sig') as fh:
            head = [h.strip().lower() for h in fh.readline().rstrip('\n').split('\t')]
            if 'book' not in head or 'portal' not in head:
                return {}
            ib, ip = head.index('book'), head.index('portal')
            out = {}
            for line in fh:
                cells = line.rstrip('\n').split('\t')
                if len(cells) <= max(ib, ip):
                    continue
                book, portal = cells[ib].strip(), cells[ip].strip()
                if book and portal:
                    out[book] = portal
            return out
    except OSError:
        return {}


def book_places(path):
    """The parish of each book, from the catalogue sheet's `book` and `place` columns. A sheet that does not exist,
    or that has no such columns, is not an error here: `dup-acts` then groups by date alone, as it always did."""
    if not path:
        return {}
    try:
        with open(path, encoding='utf-8-sig') as fh:
            head = [h.strip().lower() for h in fh.readline().rstrip('\n').split('\t')]
            if 'book' not in head or 'place' not in head:
                return {}
            ib, ip = head.index('book'), head.index('place')
            out = {}
            for line in fh:
                cells = line.rstrip('\n').split('\t')
                if len(cells) <= max(ib, ip):
                    continue
                book, place = cells[ib].strip(), cells[ip].strip()
                if book and place:
                    out[book] = place
            return out
    except OSError:
        return {}


PORTAL_FIRST = ('familysearch', 'fs')


def print_table(found):
    """One row per entry, one column per portal, and whether the original has been read: two portals holding the
    same entry are one original seen twice, so certifying it twice is the mistake this table exists to stop. A
    portal with nothing on that entry prints a dash; `original_read` is `si` when at least one view of the entry
    carries what was read there (its acts, or a note), `no` when nobody has read it yet."""
    names = sorted({name for row in found for name in row['by_portal']},
                   key=lambda n: (0 if n.casefold() in PORTAL_FIRST else 1, n.casefold()))
    print('date\tplace\toriginal_read\t' + ''.join(f'{name}\t' for name in names) + 'verdict')
    for row in found:
        cells = [';'.join(row['by_portal'].get(name) or []) or '-' for name in names]
        print('\t'.join([row['date'], row['place'], 'si' if row['original_read'] else 'no', *cells, row['verdict']]))
    return 0


def cmd_dup_acts(args):
    rows = read_log(args.log or 'libros.tsv')
    found = dup_acts(rows, book_places(getattr(args, 'books', None)),
                     book_portals(getattr(args, 'books', None)))
    if args.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
        return 0
    if not found:
        print('no entry appears in more than one book')
        return 0
    if getattr(args, 'tabla', False):
        return print_table(found)
    print('date\tplace\tbooks\tportals\tviews\tacts\tverdict')
    for row in found:
        print('\t'.join([row['date'], row['place'], ','.join(row['books']), ','.join(row['portals']) or '-',
                         ','.join(row['views']), row['acts'] or '-', row['verdict']]))
    return 0


EPILOG = """examples:
  gwt-books add --book register-1 --image 120 --date 1905-03 --note baptisms
  gwt-books next --book register-1 --target 1926-05 --total 640
  gwt-books status --book register-1 --target 1926-05
  gwt-books books
  gwt-books export --book register-1 --out register-1.csv
"""


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-books', description=__doc__.split('\n\n')[0], epilog=EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--log')
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('add')
    a.add_argument('--book', type=book_name, required=True)
    a.add_argument('--image', type=positive, required=True)
    a.add_argument('--date', required=True)
    a.add_argument('--note', default='')
    a.add_argument('--acts', default='', help='what acts the image holds, as read (baptisms, marriages, ...)')
    a.add_argument('--priest', default='', help='the officiant named on the image, as read')
    a.add_argument('--reader', default='', help='who read the image: the relevo page groups by it')
    a.add_argument('--recorte', help='the crop of this view: a reading that decides a civil status or a day and a '
                                     'month is not saved without one')
    a.add_argument('--sin-recorte', action='store_true', dest='sin_recorte',
                   help='save the reading knowing it has no crop: it is then counted on stderr')
    n = sub.add_parser('next')
    n.add_argument('--book', type=book_name, required=True)
    n.add_argument('--target', required=True)
    n.add_argument('--total', type=positive)
    s = sub.add_parser('show')
    s.add_argument('--book', type=book_name, required=True)
    s.add_argument('--target')
    t = sub.add_parser('status', help='landmarks, dates covered and the zone left for a target')
    t.add_argument('--book', type=book_name, required=True)
    t.add_argument('--target')
    t.add_argument('--total', type=positive)
    b = sub.add_parser('books', help='every book in the log, one line each: how much of it is indexed')
    b.add_argument('--books', help='the catalogue sheet: its `gaps` column names the ranges the collection lacks')
    d = sub.add_parser('dup-acts', help='the same entry seen in more than one book: one original, several copies')
    d.add_argument('--log', default=argparse.SUPPRESS,
                   help='the gwt-books log (default ./libros.tsv); accepted here or before the command')
    d.add_argument('--json', action='store_true')
    d.add_argument('--books', help='the catalogue sheet: two books of different parishes are never the same act')
    d.add_argument('--tabla', action='store_true',
                   help='one row per entry and one column per portal, with original_read: two portals holding the '
                        'same entry are one original, so it is not certified twice')
    r = sub.add_parser('read-so-far', help='what one reader left for the next: views, last one read, next to open')
    r.add_argument('--book', type=book_name, required=True)
    r.add_argument('--from', dest='from_date', help='first date of the stretch, YYYY[-MM[-DD]]')
    r.add_argument('--to', dest='to_date', help='last date of the stretch, YYYY[-MM[-DD]]')
    r.add_argument('--total', type=positive, help="the book's size, when it is not recorded with `total`")
    r.add_argument('--json', action='store_true')
    tot = sub.add_parser('total', help='record how many images a book has, once, so next and status need no --total')
    tot.add_argument('--book', type=book_name, required=True)
    tot.add_argument('--total', type=positive, required=True)

    w = sub.add_parser('direction', help='record that a book runs backwards, so next and status follow it')
    w.add_argument('--book', type=book_name, required=True)
    w.add_argument('way', choices=('ascending', 'descending'))
    mi = sub.add_parser('missing', help='declare years the collection does not have: next, status and read-so-far warn')
    mi.add_argument('--book', type=book_name, required=True)
    mi.add_argument('--years', required=True, help='1759 or 1759,1762-1763')
    so = sub.add_parser('sought', help='note what is being looked for in a book, for the relevo page')
    so.add_argument('--book', type=book_name, required=True)
    so.add_argument('text')
    le = sub.add_parser('letter', help="marriage indices by the groom's given name: where each initial starts")
    le.add_argument('--book', type=book_name, required=True)
    le.add_argument('--letter', required=True)
    le.add_argument('--image', type=positive, help='record that the block of this letter starts here')
    rl = sub.add_parser('relevo', help='one handover page: last view, images without a landmark, missing years, '
                                       'date contradictions, letter blocks, what is sought')
    rl.add_argument('--book', type=book_name, help='one book; omit it with --all')
    rl.add_argument('--all', action='store_true',
                    help='one page per book in the log, with a summary table first: what a reader taking over a '
                         'lane needs, where each book stands')
    rl.add_argument('--reader', default='', help='only the views one reader recorded')
    rl.add_argument('--total', type=positive)
    rl.add_argument('--books', help='the catalogue sheet: its `gaps` column names the ranges the collection lacks')
    rl.add_argument('--estados', action='store_true',
                    help='the list of vues with their state: leida, no leida (with the note, where the faces are) and sin abrir')
    ix = sub.add_parser('indices', help='what indices a parish has, by period, from a versioned TSV')
    ix.add_argument('--parish', required=True)
    ix.add_argument('--year', type=int)
    ix.add_argument('--tipo')
    ix.add_argument('--map', help=f'TSV ({", ".join(INDEX_COLUMNS)}; estado index or no-index); default $GWT_INDICES')

    m = sub.add_parser('merge', help='unite two or more logs into a third, one row per book, image and date')
    m.add_argument('logs', nargs='+', metavar='TSV')
    m.add_argument('--out', required=True, help='the merged log to write (never one of the inputs)')

    e = sub.add_parser('export', help='the landmarks as CSV')
    e.add_argument('--book', type=book_name, required=True)
    e.add_argument('--out')
    v = sub.add_parser('order-volumes', help='suggest a first volume from two documented boundary entries')
    v.add_argument('--seam', required=True, help='local JSON file with checked boundaries for the two volumes')
    v.add_argument('--from', dest='from_date', required=True)
    v.add_argument('--to', dest='to_date', required=True)
    review = sub.add_parser('review-views', help='check two views for a possible folio discontinuity or an unreadable image')
    review.add_argument('manifest', metavar='JSON')
    check = sub.add_parser('review-locator', help='check a visible citation view against verified anchors')
    check.add_argument('manifest', metavar='JSON')
    for name, parser in sub.choices.items():  # --log before or after the command, and each help says so
        if name != 'dup-acts':
            parser.add_argument('--log', default=argparse.SUPPRESS,
                                 help='the gwt-books log (default ./libros.tsv); accepted here or before the command')
    args = ap.parse_args(argv)
    run = {'add': cmd_add, 'next': cmd_next, 'show': cmd_show, 'status': cmd_status,
           'books': cmd_books, 'total': cmd_total, 'export': cmd_export, 'order-volumes': cmd_order_volumes,
           'review-views': cmd_review_views, 'review-locator': cmd_review_locator,
           'read-so-far': cmd_read_so_far, 'direction': cmd_direction, 'missing': cmd_missing,
           'sought': cmd_sought, 'letter': cmd_letter, 'relevo': cmd_relevo, 'indices': cmd_indices, 'merge': cmd_merge, 'dup-acts': cmd_dup_acts}[args.cmd]
    if usage is None:  # run on its own, without the package: no notes, exactly as before
        return run(args)
    with usage.timed('gwt-books ' + args.cmd):
        return run(args)


if __name__ == '__main__':
    sys.exit(main())
