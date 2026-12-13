"""Death-date incoherences for gwt-warn: death before birth, a birth after a parent died, a life too long.

A Gramps date has a modifier: 0 exact, 1 before, 2 after, 3 about, 4 range, 5 span, and a quality: 0 regular, 1
estimated, 2 calculated. "After 1778" is only a lower bound and "before 1778" only an upper bound, so each date is
read as Gregorian year bounds (lowest year, highest year, fuzzy). Julian and French Republican dates are converted to
Gregorian bounds; unsupported calendars return unknown bounds. A finding built on a fuzzy date (about, range, span,
estimated or calculated) is a warning, never an error.
"""

BEFORE, AFTER, ABOUT, RANGE, SPAN = 1, 2, 3, 4, 5
ESTIMATED, CALCULATED = 1, 2
GREGORIAN, JULIAN, FRENCH = 0, 1, 3


def _sdn_year(sdn):
    """Gregorian year of a serial day number."""
    l = sdn + 68569
    n = (4 * l) // 146097
    l -= (146097 * n + 3) // 4
    i = (4000 * (l + 1)) // 1461001
    l -= (1461 * i) // 4 - 31
    j = (80 * l) // 2447
    return 100 * (n - 49) + i + (j // 11)


def _french_sdn(year, month, day):
    return (year * 1461) // 4 + (month - 1) * 30 + day + 2375474


def _julian_sdn(year, month, day):
    year += 4801 if year < 0 else 4800
    if month > 2:
        month -= 3
    else:
        month += 9
        year -= 1
    return (year * 1461) // 4 + (month * 153 + 2) // 5 + day - 32083


def _cal_year_bounds(day, month, year, calendar):
    """(low_year, high_year) in Gregorian for a Julian or French Republican (d, m, y), or (None, None)."""
    if not year or calendar not in (JULIAN, FRENCH):
        return None, None
    if calendar == FRENCH:
        if year < 1 or not 0 <= month <= 13 or not 0 <= day <= 30:
            return None, None
        m_lo, m_hi = (month, month) if month else (1, 13)
        d_lo = day or 1
        d_hi = day or (30 if m_hi < 13 else (6 if (year + 1) % 4 == 0 else 5))
        return _sdn_year(_french_sdn(year, m_lo, d_lo)), _sdn_year(_french_sdn(year, m_hi, d_hi))
    if not 0 <= month <= 12 or not 0 <= day <= 31:
        return None, None
    m_lo, m_hi = (month, month) if month else (1, 12)
    d_lo = day or 1
    if day:
        d_hi = day
    else:
        leap = year % 4 == 0
        d_hi = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[m_hi - 1]
    return _sdn_year(_julian_sdn(year, m_lo, d_lo)), _sdn_year(_julian_sdn(year, m_hi, d_hi))


def span_end(value, year):
    """The end year of a range or span, or the start year when it is missing."""
    return value[6] if len(value) > 6 and value[6] else year


def modified(year, mode, value):
    """The bounds of a date with a year, given its modifier."""
    if mode == BEFORE:
        return None, year, False
    if mode == AFTER:
        return year, None, False
    if mode in (RANGE, SPAN):
        end = span_end(value, year)
        return min(year, end), max(year, end), True
    return year, year, mode == ABOUT


def bounds(date):
    """(lowest year, highest year, fuzzy) of a Gramps date; None for a bound that is not known."""
    date = date or {}
    value = date.get('dateval') or [0, 0, 0, False]
    year = value[2] if len(value) > 2 else 0
    if not year:
        return None, None, False
    mode = date.get('modifier', 0)
    qual_fuzzy = date.get('quality', 0) in (ESTIMATED, CALCULATED)
    calendar = date.get('calendar', GREGORIAN) or GREGORIAN
    if calendar == GREGORIAN:
        low, high, fuzzy = modified(year, mode, value)
        return low, high, fuzzy or qual_fuzzy
    lo, hi = _cal_year_bounds(value[0], value[1], year, calendar)
    if lo is None:
        return None, None, False
    if mode in (BEFORE, AFTER):
        return (None, hi, qual_fuzzy) if mode == BEFORE else (lo, None, qual_fuzzy)
    if mode == RANGE or mode == SPAN:
        end_year = span_end(value, year)
        if len(value) > 6 and value[6]:
            e_lo, e_hi = _cal_year_bounds(value[4], value[5], end_year, calendar)
        else:
            e_lo, e_hi = lo, hi
        if e_lo is None:
            return None, None, False
        return min(lo, e_lo), max(hi, e_hi), True
    return lo, hi, mode == ABOUT or qual_fuzzy


def event_bounds(person, events, field):
    """The bounds of the event a person's `birth_ref_index` or `death_ref_index` points at."""
    index = person.get(field, -1)
    refs = person.get('event_ref_list', [])
    if index is None or not 0 <= index < len(refs):
        return None, None, False
    return bounds(events.get(refs[index]['ref'], {}).get('date'))


def life_bounds(objects):
    """{gramps id: {'birth': bounds, 'death': bounds}} for every person."""
    events = {e['handle']: e for e in objects.get('events', [])}
    return {p['gramps_id']: {'birth': event_bounds(p, events, 'birth_ref_index'),
                             'death': event_bounds(p, events, 'death_ref_index')} for p in objects['people']}


def severity(*dates):
    return 'warn' if any(d[2] for d in dates) else 'error'


def text(date):
    low, high = date[0], date[1]
    return str(low) if low == high else f'{low or "?"}-{high or "?"}'


def own_life(gid, people, lives, max_age, make):
    birth, death = lives[gid]['birth'], lives[gid]['death']
    if death[1] is not None and birth[0] is not None and death[1] < birth[0]:
        return [make(severity(birth, death), 'death-before-birth', gid, people,
                     f'born {text(birth)}, died {text(death)}')]
    if death[0] is not None and birth[1] is not None and death[0] - birth[1] > max_age:
        return [make('warn', 'life-too-long', gid, people,
                     f'born {text(birth)}, died {text(death)}: over {max_age} years')]
    return []


def after_parent_death(gid, parents, people, lives, make):
    """A child born after the mother died, or more than a year after the father died."""
    birth = lives[gid]['birth']
    father, mother = parents.get(gid, (None, None))
    out = []
    for parent, role, grace in ((father, 'father', 1), (mother, 'mother', 0)):
        death = lives[parent]['death'] if parent else (None, None, False)
        if birth[0] is not None and death[1] is not None and birth[0] > death[1] + grace:
            out.append(make(severity(birth, death), 'born-after-parent-death', gid, people,
                            f'born {text(birth)}, {role} {parent} died {text(death)}'))
    return out


def check_deaths(people, parents, lives, max_age, make):
    """The findings, built with `make(severity, code, id, people, detail)`."""
    out = []
    for gid in sorted(people):
        out.extend(own_life(gid, people, lives, max_age, make))
        out.extend(after_parent_death(gid, parents, people, lives, make))
    return out


def years_between(later, earlier):
    """The years between two year bounds, or None when either side is unknown."""
    return later - earlier if later is not None and earlier is not None else None


def born_before_parent(gid, parent, role, people, lives, make):
    """A child born before a parent was born."""
    child, mother_or_father = lives[gid]['birth'], lives[parent]['birth']
    if child[1] is not None and mother_or_father[0] is not None and child[1] < mother_or_father[0]:
        return [make(severity(child, mother_or_father), 'born-before-parent', gid, people,
                     f'born {text(child)}, {role} {parent} born {text(mother_or_father)}')]
    return []


def parent_age_warnings(gid, parent, role, people, lives, limits, make):
    """A parent too young or too old at the birth, from the widest bounds of both birth years."""
    child, mother_or_father = lives[gid]['birth'], lives[parent]['birth']
    low, high = limits[role]
    youngest = years_between(child[1], mother_or_father[0])
    if youngest is not None and youngest < low:
        return [make('warn', 'parent-too-young', gid, people, f'{role} {parent} was {youngest} at the birth')]
    oldest = years_between(child[0], mother_or_father[1])
    if oldest is not None and oldest > high:
        return [make('warn', 'parent-too-old', gid, people, f'{role} {parent} was {oldest} at the birth')]
    return []


def parent_age(gid, parent, role, people, lives, limits, make):
    """Born before a parent, parent too young or too old, from the bounds of both birth years."""
    found = born_before_parent(gid, parent, role, people, lives, make)
    return found if found else parent_age_warnings(gid, parent, role, people, lives, limits, make)


def check_ages(people, parents, lives, limits, make):
    out = []
    for gid, (father, mother) in sorted(parents.items()):
        for parent, role in ((father, 'father'), (mother, 'mother')):
            if parent and parent in people:
                out.extend(parent_age(gid, parent, role, people, lives, limits, make))
    return out
