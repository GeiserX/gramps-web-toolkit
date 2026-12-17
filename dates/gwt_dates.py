#!/usr/bin/env python3
"""gwt-dates: French Republican dates and old-style month names, converted offline and by calculation.

A French act from 1792 to 1805 is dated in the Republican calendar, and acts of the 1700s and 1800s write
September as "7bre" (the seventh month of the old Roman year). Both are easy to misread and to convert by hand.

  gwt-dates r2g "14 germinal an XIII"        -> 1805-04-04
  gwt-dates r2g "3 jour complementaire an II" --as-note
  gwt-dates g2r 1805-04-04                   -> 14 germinal an XIII
  gwt-dates parse "30 7bre 1812"             -> 1812-09-30
  gwt-dates header "auril 1683"              -> 1683-04   (a page header: month and year, or the year alone)
  gwt-dates marriage --first-child 1881      -> between 1878 and 1881   (the years to search for the wedding)
  gwt-dates search-windows JSON              -> supplemental windows, never dates of an event

Years 1 to 14 only (22 September 1792 to 31 December 1805). Years 3, 7 and 11 had a sixth complementary day,
as the calendar was applied. Output is one line; --as-note prints the "14 germinal an 13 = 04/04/1805" form
that `gwt-check republican` reads back. Exit 0 on success, 2 on a date it cannot read or that does not exist.
Standard library only.
"""
import argparse, calendar, datetime, json, re, sys, unicodedata

MONTHS = ('vendemiaire', 'brumaire', 'frimaire', 'nivose', 'pluviose', 'ventose', 'germinal', 'floreal',
          'prairial', 'messidor', 'thermidor', 'fructidor')
ROMAN = {'i': 1, 'ii': 2, 'iii': 3, 'iv': 4, 'v': 5, 'vi': 6, 'vii': 7, 'viii': 8, 'ix': 9, 'x': 10, 'xi': 11,
         'xii': 12, 'xiii': 13, 'xiv': 14}
NUMERALS = ('I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII', 'XIII', 'XIV')
SEXTILE = (3, 7, 11)
LAST_DAY = datetime.date(1805, 12, 31)  # 10 nivose an XIV, the last day of the calendar
OLD_STYLE = {'7bre': 9, '8bre': 10, '9bre': 11, '10bre': 12, 'xbre': 12}
GREGORIAN = ('janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet', 'aout', 'septembre', 'octobre',
             'novembre', 'decembre')


def fold(text):
    """Lower case, no accents, single spaces."""
    text = unicodedata.normalize('NFD', text.lower())
    return re.sub(r'\s+', ' ', ''.join(c for c in text if unicodedata.category(c) != 'Mn')).strip()


def year_length(year):
    return 366 if year in SEXTILE else 365


def year_start(year):
    """The Gregorian day of 1 vendemiaire of a Republican year (1 to 14)."""
    day = datetime.date(1792, 9, 22)
    for y in range(1, year):
        day += datetime.timedelta(days=year_length(y))
    return day


def to_gregorian(day, month, year):
    """A Republican date as a date. month is 1 to 12, or 13 for the complementary days."""
    if not 1 <= year <= 14:
        raise ValueError(f'year {year} is outside the calendar (an I to an XIV)')
    if month == 13:
        if not 1 <= day <= (6 if year in SEXTILE else 5):
            raise ValueError(f'an {year} has no complementary day {day}')
        offset = 360 + day - 1
    else:
        if not (1 <= month <= 12 and 1 <= day <= 30):
            raise ValueError('a Republican month has 30 days, numbered 1 to 30')
        offset = (month - 1) * 30 + day - 1
    out = year_start(year) + datetime.timedelta(days=offset)
    if out > LAST_DAY:
        raise ValueError('the calendar ended on 10 nivose an XIV (31 December 1805)')
    return out


def to_republican(date):
    """A date as (day, month, year); month 13 is a complementary day."""
    if not datetime.date(1792, 9, 22) <= date <= LAST_DAY:
        raise ValueError(f'{date} is outside the calendar (22 September 1792 to 31 December 1805)')
    year = 1
    while year < 14 and date >= year_start(year + 1):
        year += 1
    offset = (date - year_start(year)).days
    return offset % 30 + 1, offset // 30 + 1, year


def roman(n):
    return NUMERALS[n - 1]


def label(day, month, year):
    if month == 13:
        return f'{day} jour complementaire an {roman(year)}'
    return f'{day} {MONTHS[month - 1]} an {roman(year)}'


def note(date):
    """The form `gwt-check republican` reads: '14 germinal an 13 = 04/04/1805'."""
    d, m, y = to_republican(date)
    shown = f'{d} jour complementaire an {y}' if m == 13 else f'{d} {MONTHS[m - 1]} an {y}'
    return f'{shown} = {date:%d/%m/%Y}'


REPUBLICAN = re.compile(r'(\d{1,2})\s*(?:er|e|eme|ere)?\s+(?:(' + '|'.join(MONTHS) + r')|'
                        r'(?:jour|jours)\s+(?:complementaires?|sans-?culottides?)|sans-?culottides?)\s+an\s+(\d{1,2}|[ivx]+)')


def parse_republican(text):
    m = REPUBLICAN.fullmatch(fold(text))
    if not m:
        raise ValueError(f'cannot read {text!r} as "<day> <month> an <year>"')
    year = ROMAN.get(m[3]) or (int(m[3]) if m[3].isdigit() else 0)
    return to_gregorian(int(m[1]), MONTHS.index(m[2]) + 1 if m[2] else 13, year)


def parse_gregorian_text(text):
    """'30 7bre 1812', '3 mars 1805', '3 de marzo de 1805' as a date. The first day of the month
    is written '1er' (or '1e') in French acts, as in the Republican parser."""
    words = fold(text).replace(',', ' ').replace('.', ' ').split()
    words = [w for w in words if w not in ('de', 'du', 'd')]
    day = re.fullmatch(r'(\d{1,2})(?:er|e)?', words[0]) if words else None
    if len(words) != 3 or not day or not words[2].isdigit():
        raise ValueError(f'cannot read {text!r} as "<day> <month> <year>"')
    names = {n: i + 1 for i, n in enumerate(GREGORIAN)}
    names.update({'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6, 'julio': 7,
                  'agosto': 8, 'septiembre': 9, 'setiembre': 9, 'octubre': 10, 'noviembre': 11, 'diciembre': 12})
    names.update(OLD_STYLE)
    month = names.get(words[1])
    if not month:
        raise ValueError(f'unknown month {words[1]!r}')
    return datetime.date(int(words[2]), month, int(day[1]))


HEADER_SPELLINGS = {'auril': 4, 'may': 5}  # spellings seen in page headers of the 1600s; not in the general table


def parse_header(text):
    """The month and year a register writes at the top of a page: 'mars 1683' as 1683-03, 'auril 1683' as
    1683-04, '1681' (a year with no month) as 1681. One month word at most, then a year from 1000 to 2100. A folio or anything else around it is refused: read the header alone."""
    words = [w for w in fold(text).replace(',', ' ').replace('.', ' ').split() if w not in ('de', 'du', 'd')]
    if not words or len(words) > 2 or len(words[-1]) != 4 or not words[-1].isdigit() or not 1000 <= int(words[-1]) <= 2100:
        raise ValueError(f'cannot read {text!r} as a page header: "<month> <year>" or "<year>"')
    year = int(words[-1])
    if len(words) == 1:
        return f'{year:04d}'
    names = {n: i + 1 for i, n in enumerate(GREGORIAN)}
    names.update({**HEADER_SPELLINGS, **OLD_STYLE})
    month = names.get(words[0])
    if not month:
        raise ValueError(f'unknown month {words[0]!r} in a page header')
    return f'{year:04d}-{month:02d}'


def parse_lag(text):
    """'0-3' as (0, 3): the fewest and most years a first child came after the wedding."""
    lo, _, hi = (text or '').strip().partition('-')
    if not (lo.isdigit() and hi.isdigit()) or int(lo) > int(hi) or int(hi) > 20:
        raise ValueError(f'bad lag {text!r}: "A-B" years, A not above B, B at most 20')
    return int(lo), int(hi)


def marriage_window(first_child, lag='0-3'):
    """The years in which to look for a couple's wedding, from the year their first child was born or
    baptised: that year minus the lag. A range to search, never a date: a first child may be a second
    marriage's, a stillbirth may be missing, and a couple may have married elsewhere."""
    year = first_child.strip()[:4]
    if not year.isdigit() or len(year) != 4 or int(year) < 1000:
        raise ValueError(f'cannot read {first_child!r} as a year or YYYY-MM-DD')
    rest = first_child.strip()[4:]
    if rest:
        if not re.fullmatch(r'-[0-9]{2}-[0-9]{2}', rest):
            raise ValueError(f'cannot read {first_child!r} as a year or YYYY-MM-DD')
        try:
            datetime.date.fromisoformat(first_child.strip())
        except ValueError:
            raise ValueError(f'cannot read {first_child!r} as a year or YYYY-MM-DD') from None
    lo, hi = parse_lag(lag)
    return f'between {int(year) - hi} and {int(year) - lo}'


def read_any_date(text):
    """A date written as YYYY-MM-DD, as a Republican date or as a written Gregorian date."""
    text = text.strip()
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        pass
    try:
        return parse_republican(text)
    except ValueError:
        return parse_gregorian_text(text)


def before(text):
    """An issue date ("acte delivre le ...") is not the date of the event: the event is before it."""
    return f'bef {read_any_date(text).isoformat()}'


def minus_years(date, years):
    """The same day and month `years` earlier. A 29 February has no such day in a common year: refused."""
    if not 1 <= date.year - years <= 9999:
        raise ValueError(f'{date} minus {years} years is outside the years the calendar can hold')
    try:
        return date.replace(year=date.year - years)
    except ValueError:
        raise ValueError(f'{date} has no anniversary {years} years earlier (29 February): decide by hand') from None


def minus_months(date, months):
    """The same day `months` earlier; a day the month does not have (31 March minus one month) is refused."""
    total = date.year * 12 + date.month - 1 - months
    year, month = divmod(total, 12)
    if not 1 <= year <= 9999:
        raise ValueError(f'{date} minus {months} months is outside the years the calendar can hold')
    try:
        return date.replace(year=year, month=month + 1)
    except ValueError:
        raise ValueError(f'{date} minus {months} months is not a day of that month: decide by hand') from None


def birth_from_age(event, years, months=None, days=None):
    """Birth from an event date and the age the act gives. Years alone: the range the age allows, both ends
    included. Years with months and/or days: the one date, counted back in that order."""
    if min(years, months or 0, days or 0) < 0:
        raise ValueError('an age cannot be negative')
    if months is None and days is None:
        latest = minus_years(event, years)
        earliest = minus_years(event, years + 1) + datetime.timedelta(days=1)
        return f'between {earliest.isoformat()} and {latest.isoformat()}'
    out = minus_months(minus_years(event, years), months or 0)
    try:
        return (out - datetime.timedelta(days=days or 0)).isoformat()
    except OverflowError:
        raise ValueError(f'{out} minus {days} days is outside the years the calendar can hold') from None


def fits_age(start, end, years, months=None, days=None, baptism_lag=60, death_lag=3):
    """Does a baptism (or birth) on `start` fit an age stated in the act of `end` (a death or burial)?
    The birth fell up to `baptism_lag` days before `start`; a burial can follow the death by up to
    `death_lag` days, which lets the death be that much earlier. Returns (fits, text)."""
    if years < 0:
        raise ValueError('an age cannot be negative')
    if min(baptism_lag, death_lag) < 0:
        raise ValueError('a lag cannot be negative')
    try:
        death_from = end - datetime.timedelta(days=death_lag)
        born_from = start - datetime.timedelta(days=baptism_lag)
    except OverflowError as exc:
        raise ValueError('a lag takes the date outside the years the calendar can hold') from exc
    if months is None and days is None:
        latest = minus_years(end, years)
        earliest = minus_years(death_from, years + 1) + datetime.timedelta(days=1)
        matches_lo, matches_hi = max(earliest, born_from), min(latest, start)
    else:
        births, last_err = [], None
        for lag in range(death_lag, -1, -1):
            try:
                births.append(datetime.date.fromisoformat(birth_from_age(end - datetime.timedelta(days=lag), years, months, days)))
            except ValueError as exc:
                if 'outside the years' in str(exc) or 'cannot be negative' in str(exc):
                    raise
                last_err = exc
        if not births:
            raise last_err
        earliest, latest = births[0], births[-1]
        in_window = [b for b in births if born_from <= b <= start]
        if in_window:
            matches_lo, matches_hi = in_window[0], in_window[-1]
        elif latest >= born_from and earliest <= start:
            return False, (
                f'does not fit: no death within {death_lag} days of {end.isoformat()} puts the birth between '
                f'{born_from.isoformat()} and {start.isoformat()}'
            )
        else:
            matches_lo, matches_hi = max(earliest, born_from), min(latest, start)
    if latest < born_from:
        gap = (born_from - latest).days
        return False, f'does not fit: the stated age puts the birth by {latest.isoformat()}, {gap} days before the earliest birth the baptism allows ({born_from.isoformat()})'
    if earliest > start:
        gap = (earliest - start).days
        return False, f'does not fit: the stated age puts the birth from {earliest.isoformat()}, {gap} days after the baptism ({start.isoformat()})'
    return True, f'fits: the baptism on {start.isoformat()} and the stated age agree (birth between {matches_lo.isoformat()} and {matches_hi.isoformat()})'


WINDOW_ACTS = ('birth', 'baptism', 'death', 'burial', 'marriage')
WINDOW_ID = re.compile(r"[\w][\w.:+\-]{0,95}")
WINDOW_DATE = re.compile(r"([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?")


def window_id(key):
    if not isinstance(key, str) or not WINDOW_ID.fullmatch(key):
        raise ValueError('invalid opaque identifier')
    return key


def window_date(value):
    match = WINDOW_DATE.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError('expected an ISO year, month or day')
    year, month, day = (int(part) if part is not None else None for part in match.groups())
    low = datetime.date(year, month if month is not None else 1, day if day is not None else 1)
    if day is not None:
        return low, low
    if month is None:
        return low, datetime.date(year, 12, 31)
    return low, datetime.date(year, month, calendar.monthrange(year, month)[1])


def window_bounds(window, required, optional=()):
    if not isinstance(window, dict) or not {'from', 'to', *required} <= set(window) <= {'from', 'to', *required, *optional}:
        raise ValueError('invalid search window fields')
    low, _ = window_date(window['from'])
    _, high = window_date(window['to'])
    if low > high:
        raise ValueError('search window is backwards')
    for field in ('series_id', 'evidence_id'):
        if field in window:
            window_id(window[field])
    return low, high


def window_bool(obj, field):
    value = obj.get(field)
    if type(value) is not bool:
        raise ValueError(f'{field} must be a boolean')
    return value


def late_filing(signal, act, event, event_bounds):
    delayed = window_bool(signal, 'delay_attested')
    registration = signal.get('registration_window')
    limits = window_bounds(registration, ('series_id',)) if registration is not None else None
    if not delayed:
        return None, 'delay-not-attested'
    if limits is None:
        return None, 'registration-window-unknown'
    if event is None or event['act_kind'] != act:
        return None, 'event-window-not-for-target'
    if limits[0] <= event_bounds[1]:
        return None, 'registration-not-proven-later'
    return dict(registration, kind='registration'), None


def roster_transition(signal, act):
    fields = ('same_perimeter', 'coverage_complete', 'present_before', 'household_persists', 'continuity_expected')
    same, covered, present, persists, expected = (window_bool(signal, k) for k in fields)
    household = signal.get('household_identity')
    absent = signal.get('absence_scope')
    support = signal.get('corroboration')
    if household not in ('confirmed', 'unresolved') or absent not in ('person', 'whole-household', 'unknown'):
        raise ValueError('invalid household or absence state')
    if support not in ('widowhood-change', 'other-checked', 'none'):
        raise ValueError('invalid corroboration state')
    before, after = signal.get('observed_before'), signal.get('observed_after')
    first = window_date(before) if before is not None else None
    second = window_date(after) if after is not None else None
    if act not in ('death', 'burial'):
        return None, 'wrong-act-for-roster-priority'
    if not same or not covered or household != 'confirmed':
        return None, 'incomparable-rosters'
    if not present or not persists or absent != 'person':
        return None, 'no-person-transition'
    if not expected or support == 'none':
        return None, 'no-continuity-support'
    if first is None or second is None or first[1] >= second[0]:
        return None, 'roster-order-uncertain'
    return {'kind': 'search-priority', 'from': before, 'to': after}, None


def window_key(window):
    low, _ = window_date(window['from'])
    _, high = window_date(window['to'])
    return window['kind'], window.get('series_id'), low, high


def already_planned(window, planned):
    kind, series, low, high = window_key(window)
    cursor, end = low.toordinal(), high.toordinal()
    intervals = sorted((first, last) for k, s, first, last in planned if (kind, series) == (k, s))
    for first, last in intervals:
        if first.toordinal() > cursor:
            break
        cursor = max(cursor, last.toordinal() + 1)
        if cursor > end:
            return True
    return False


def roster_conflict(window, bounds):
    _, _, low, high = window_key(window)
    return high < bounds[0] or low > bounds[1]


def search_windows(raw):
    """Propose supplementary local search windows without asserting a date or disabling a route."""
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected search-windows schema_version 1')
    target, signals = raw.get('target'), raw.get('signals')
    if not isinstance(target, dict) or not isinstance(signals, list):
        raise ValueError('expected target and signals')
    key, act, direct = window_id(target.get('target_key')), target.get('act_kind'), target.get('direct_status')
    if act not in WINDOW_ACTS or direct not in ('confirmed', 'unresolved'):
        raise ValueError('invalid target act kind or direct status')
    event, prior = target.get('event_window'), target.get('prior_search_windows')
    event_bounds = None
    if event is not None:
        event_bounds = window_bounds(event, ('act_kind', 'evidence_id'))
        if event['act_kind'] not in WINDOW_ACTS:
            raise ValueError('invalid event window act kind')
    if not isinstance(prior, list):
        raise ValueError('expected a list of prior search windows')
    for window in prior:
        window_bounds(window, ('kind',), ('series_id', 'evidence_id'))
        if window['kind'] not in ('registration', 'search-priority'):
            raise ValueError('invalid prior search window kind')
    seen, proposed, held = {}, {}, []
    planned = {window_key(window) for window in prior}
    for signal in signals:
        if not isinstance(signal, dict):
            raise ValueError('expected a signal object')
        rule, evidence = signal.get('rule'), window_id(signal.get('evidence_id'))
        identity = signal.get('identity_status')
        linked = window_bool(signal, 'linked_to_target')
        if identity not in ('confirmed', 'unresolved'):
            raise ValueError('invalid identity status')
        if rule == 'late-filing':
            window, reason = late_filing(signal, act, event, event_bounds)
        elif rule == 'roster-transition':
            window, reason = roster_transition(signal, act)
        else:
            raise ValueError('unknown search-window rule')
        sig_id = (rule, evidence)
        detail = (identity, linked, window, reason)
        if sig_id in seen:
            if seen[sig_id] != detail:
                raise ValueError('conflicting search-window evidence')
            continue
        seen[sig_id] = detail
        if direct != 'confirmed':
            reason = 'direct-line-unresolved'
        elif identity != 'confirmed':
            reason = 'identity-unresolved'
        elif not linked:
            reason = 'not-linked-to-target'
        elif rule == 'roster-transition' and window is not None and event is not None and event['act_kind'] == act and roster_conflict(window, event_bounds):
            held.append(dict(evidence_id=evidence, reason='conflicts-with-event-window', window=window))
            continue
        elif window is not None and already_planned(window, planned):
            reason = 'already-planned'
        if reason:
            held.append(dict(evidence_id=evidence, reason=reason))
            continue
        row = proposed.setdefault(window_key(window), dict(window, evidence_ids=[]))
        if evidence not in row['evidence_ids']:
            row['evidence_ids'].append(evidence)
    return dict(schema_version=1, target_key=key, act_kind=act, event_window=event, prior_search_windows=prior,
                proposed=list(proposed.values()), held=held, scope='search windows only; no event date asserted')


def window_json_object(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError('duplicate key in search-windows JSON')
        obj[name] = value
    return obj


def print_search_windows(path):
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        report = search_windows(json.load(fh, object_pairs_hook=window_json_object))
    print(json.dumps(report, ensure_ascii=False))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-dates', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('r2g', help='Republican date to Gregorian')
    r.add_argument('text')
    r.add_argument('--as-note', action='store_true', help='print "14 germinal an 13 = 04/04/1805"')
    g = sub.add_parser('g2r', help='Gregorian date (YYYY-MM-DD) to Republican')
    g.add_argument('date')
    p = sub.add_parser('parse', help='a written Gregorian date ("30 7bre 1812") to YYYY-MM-DD')
    p.add_argument('text')
    h = sub.add_parser('header', help='the month and year written at the top of a page ("auril 1683") as YYYY-MM, or YYYY')
    h.add_argument('text')
    m = sub.add_parser('marriage', help='the years to search for a wedding, from the year of the first child')
    m.add_argument('--first-child', required=True, help='year (or YYYY-MM-DD) of the first child born or baptised')
    m.add_argument('--lag', default='0-3', help='years the first child came after the wedding, A-B (default 0-3)')
    b = sub.add_parser('bef', help='an issue date ("acte delivre le ...") as "bef YYYY-MM-DD"')
    b.add_argument('text')
    a = sub.add_parser('age', help='the birth date or range from an event date (YYYY-MM-DD) and the age in the act')
    a.add_argument('event')
    a.add_argument('--years', type=int, required=True)
    a.add_argument('--months', type=int)
    a.add_argument('--days', type=int)
    f = sub.add_parser('fits', help='does a baptism or birth date fit the age stated in a death or burial act? exit 1 when not')
    f.add_argument('start', help='baptism or birth date, YYYY-MM-DD')
    f.add_argument('end', help='death or burial date, YYYY-MM-DD')
    f.add_argument('--years', type=int, required=True)
    f.add_argument('--months', type=int)
    f.add_argument('--days', type=int)
    f.add_argument('--baptism-lag', type=int, default=60, help='most days a baptism followed the birth (default 60)')
    f.add_argument('--death-lag', type=int, default=3, help='most days a burial followed the death (default 3)')
    w = sub.add_parser('search-windows', help='suggest extra local search windows from documented signals')
    w.add_argument('manifest', metavar='JSON')
    args = ap.parse_args(argv)
    try:
        if args.cmd == 'search-windows':
            print_search_windows(args.manifest)
        elif args.cmd == 'r2g':
            d = parse_republican(args.text)
            print(note(d) if args.as_note else d.isoformat())
        elif args.cmd == 'g2r':
            print(label(*to_republican(datetime.date.fromisoformat(args.date))))
        elif args.cmd == 'marriage':
            print(marriage_window(args.first_child, args.lag))
        elif args.cmd == 'header':
            print(parse_header(args.text))
        elif args.cmd == 'bef':
            print(before(args.text))
        elif args.cmd == 'age':
            print(birth_from_age(datetime.date.fromisoformat(args.event), args.years, args.months, args.days))
        elif args.cmd == 'fits':
            ok, text = fits_age(datetime.date.fromisoformat(args.start), datetime.date.fromisoformat(args.end),
                                args.years, args.months, args.days, args.baptism_lag, args.death_lag)
            print(text)
            return 0 if ok else 1
        else:
            print(parse_gregorian_text(args.text).isoformat())
    except ValueError as e:
        print(f'gwt-dates: {e}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
