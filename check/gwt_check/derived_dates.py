"""Dates written in another calendar or as a range of years, read as the days they may mean.

Every result is derived: the caller must mark it so and never show it as the date written on the act.
"""
from calendar import monthrange
from datetime import date, timedelta
import re

# First day of each French Republican year (1 vendémiaire). Year 1 = 22 September 1792 ... year 14 ended 31 December 1805.
_YEAR_START = {1: (1792, 9, 22), 2: (1793, 9, 22), 3: (1794, 9, 22), 4: (1795, 9, 23), 5: (1796, 9, 22),
               6: (1797, 9, 22), 7: (1798, 9, 22), 8: (1799, 9, 23), 9: (1800, 9, 23), 10: (1801, 9, 23),
               11: (1802, 9, 23), 12: (1803, 9, 24), 13: (1804, 9, 23), 14: (1805, 9, 23)}
_YEAR_END_14 = date(1805, 12, 31)
_MONTHS = ('vendemiaire', 'brumaire', 'frimaire', 'nivose', 'pluviose', 'ventose', 'germinal', 'floreal',
           'prairial', 'messidor', 'thermidor', 'fructidor', 'complementaire')
_REP = re.compile(r'rep:([0-9]{1,2})(?::([a-z]+)(?::([0-9]{1,2}))?)?')
_RANGE = re.compile(r'([0-9]{4})/([0-9]{4})')
# A year of the calendar may start a day either side of the table, so every republican day is widened by one.
TOLERANCE = timedelta(days=1)


def _start(year):
    if year not in _YEAR_START:
        raise ValueError('año republicano fuera de 1 a 14')
    return date(*_YEAR_START[year])


def republican(value):
    """'rep:AN', 'rep:AN:mes' or 'rep:AN:mes:DD' -> (first, last) Gregorian days, widened by one day each side."""
    m = _REP.fullmatch(value)
    if not m:
        raise ValueError('formato republicano')
    year, month, day = int(m.group(1)), m.group(2), m.group(3)
    start = _start(year)
    end = (_start(year + 1) - timedelta(days=1)) if year < 14 else _YEAR_END_14
    if month is None:
        first, last = start, end
    else:
        if month not in _MONTHS:
            raise ValueError('mes republicano')
        index = _MONTHS.index(month)
        size = 30 if index < 12 else (6 if (year in (3, 7, 11)) else 5)
        first_day = start + timedelta(days=30 * index)
        if day is None:
            first, last = first_day, first_day + timedelta(days=size - 1)
        else:
            d = int(day)
            if not 1 <= d <= size:
                raise ValueError('día republicano')
            first = last = first_day + timedelta(days=d - 1)
    if year == 14:
        # The calendar was abolished after 10 nivôse XIV (31 December 1805): what lies wholly beyond is refused and a
        # part month is cut there, both before the tolerance is added.
        if first > _YEAR_END_14:
            raise ValueError('fuera de vigencia')
        last = min(last, _YEAR_END_14)
    return first - TOLERANCE, last + TOLERANCE


def year_range(value):
    """'AAAA/AAAA' (an act dated between two years) -> first day of the first, last day of the second."""
    m = _RANGE.fullmatch(value)
    if not m:
        raise ValueError('formato de años')
    a, b = int(m.group(1)), int(m.group(2))
    if not (0 < b - a <= 1):
        raise ValueError('los años deben ser consecutivos')
    return date(a, 1, 1), date(b, 12, 31)


def derived(value):
    """The days a derived date allows, or None when the text is not a derived form."""
    if not isinstance(value, str):
        return None
    if value.startswith('rep:'):
        return republican(value)
    if '/' in value:
        return year_range(value)
    return None
