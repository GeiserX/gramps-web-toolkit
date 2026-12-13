#!/usr/bin/env python3
"""gwt-calendario: liturgical feasts by calculation, offline, standard library only.

A Spanish or French act is often dated by a feast: "domingo de Ramos de 1783", "le dimanche de Pâques 1710".
This gives the Gregorian date of the movable feasts from a computed Easter, and of the fixed feasts, and
names the feast of a given day.

  gwt-calendario pascua 1783              -> 1783-04-20 (Easter Sunday)
  gwt-calendario movil "domingo de ramos" 1783
  gwt-calendario dia 1783-04-20           -> pascua de resurreccion

Easter is computed by the Gregorian computus for 1583 on. With --juliana the Julian computus is used instead,
for older registers: the date comes out in the Julian calendar, as the scribe wrote it. Exit 0 when a feast
matches, 1 when `dia` finds none, 2 on input it cannot read.
"""
import argparse, datetime, re, sys, unicodedata
from typing import NamedTuple

def fold(text):
    """Lower case, no accents, single spaces."""
    text = unicodedata.normalize('NFD', text.lower())
    return re.sub(r'\s+', ' ', ''.join(c for c in text if unicodedata.category(c) != 'Mn')).strip()

def easter_gregorian(year):
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return datetime.date(year, month, day + 1)

def easter_julian(year):
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month, day = divmod(d + e + 114, 31)
    return datetime.date(year, month, day + 1)

def first_advent(year):
    """The Sunday from November 27 to December 3: the fourth before Christmas."""
    day = datetime.date(year, 11, 27)
    return day + datetime.timedelta(days=(6 - day.weekday()) % 7)

# Days from Easter Sunday, with the Spanish and French names an act uses.
MOVABLE = (
    (-63, 'septuagesima', ('septuagesima', 'septuagesime')),
    (-56, 'sexagesima', ('sexagesima', 'sexagesime')),
    (-49, 'quinquagesima', ('quinquagesima', 'quinquagesime', 'domingo de carnaval', 'dimanche gras')),
    (-47, 'martes de carnaval', ('martes de carnaval', 'mardi gras')),
    (-46, 'miercoles de ceniza', ('miercoles de ceniza', 'ceniza', 'mercredi des cendres', 'cendres')),
    (-7, 'domingo de ramos', ('domingo de ramos', 'ramos', 'dimanche des rameaux', 'rameaux')),
    (-3, 'jueves santo', ('jueves santo', 'jeudi saint')),
    (-2, 'viernes santo', ('viernes santo', 'vendredi saint')),
    (0, 'pascua de resurreccion', ('pascua', 'pascua de resurreccion', 'domingo de pascua', 'paques', 'dimanche de paques')),
    (7, 'domingo de cuasimodo', ('cuasimodo', 'domingo de cuasimodo', 'quasimodo')),
    (39, 'ascension', ('ascension', 'la ascension')),
    (49, 'pentecostes', ('pentecostes', 'pentecote')),
    (56, 'trinidad', ('trinidad', 'domingo de la trinidad', 'trinite', 'sainte trinite')),
    (60, 'corpus christi', ('corpus christi', 'corpus', 'fete dieu', 'fete-dieu')),
)

FIXED = (
    ((1, 6), 'reyes', ('reyes', 'epifania', 'epiphanie')),
    ((2, 2), 'candelaria', ('candelaria', 'candelaria la', 'chandeleur')),
    ((3, 19), 'san jose', ('san jose', 'saint joseph')),
    ((6, 24), 'san juan bautista', ('san juan', 'san juan bautista', 'saint jean', 'saint jean baptiste')),
    ((6, 29), 'san pedro', ('san pedro', 'san pedro y san pablo', 'saint pierre')),
    ((7, 25), 'santiago', ('santiago', 'santiago apostol', 'saint jacques')),
    ((7, 26), 'santa ana', ('santa ana', 'sainte anne')),
    ((8, 15), 'asuncion', ('asuncion', 'la asuncion', 'assomption')),
    ((9, 29), 'san miguel', ('san miguel', 'saint michel')),
    ((11, 1), 'todos los santos', ('todos los santos', 'toussaint')),
    ((11, 11), 'san martin', ('san martin', 'san martin de tours', 'saint martin')),
    ((12, 8), 'inmaculada', ('inmaculada', 'inmaculada concepcion', 'immaculee conception')),
    ((12, 25), 'navidad', ('navidad', 'noel', 'natividad')),
)

MOVABLE_KEYS = {key for _, key, _ in MOVABLE}
BEFORE_1583 = 'las fiestas movibles antes de 1583 necesitan --juliana para el cómputo juliano'


class CalendarDay(NamedTuple):
    year: int
    month: int
    day: int

    def isoformat(self):
        return f'{self.year:04d}-{self.month:02d}-{self.day:02d}'


def offset_day(base, offset, julian):
    # All offsets stay within the same year. Use a leap-year surrogate for Julian leap
    # years so datetime can represent 29 February even in years such as 1400.
    leap = julian and base.year % 4 == 0
    day = (base.replace(year=2000) if leap else base) + datetime.timedelta(days=offset)
    return CalendarDay(base.year, day.month, day.day)


def movable_feasts(year, julian):
    base = (easter_julian if julian else easter_gregorian)(year)
    out = [(offset_day(base, off, julian), key) for off, key, _ in MOVABLE]
    if julian is False:
        out.append((offset_day(first_advent(year), 0, False), 'adviento'))
    return out

def feast_names(year, julian):
    """Folded name -> (date, key), movable and fixed, for one year."""
    names = {}
    base = (easter_julian if julian else easter_gregorian)(year)
    for off, key, aliases in MOVABLE:
        for alias in aliases:
            names[alias] = (offset_day(base, off, julian), key)
    if not julian:
        names['adviento'] = (first_advent(year), 'adviento')
        names['domingo de adviento'] = (first_advent(year), 'adviento')
        names["dimanche de l'avent"] = (first_advent(year), 'adviento')
    for (month, day), key, aliases in FIXED:
        for alias in aliases:
            names[alias] = (datetime.date(year, month, day), key)
    return names

def parse_year(text):
    try:
        year = int(text)
    except ValueError:
        return None
    return year if 1 <= year <= 9999 else None

def parse_day(text, julian=False):
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', text):
        return None
    year, month, day = map(int, text.split('-'))
    if not year:
        return None
    try:
        datetime.date(2000 if julian and year % 4 == 0 else year, month, day)
    except ValueError:
        return None
    return CalendarDay(year, month, day)

def cmd_pascua(args):
    year = parse_year(args.year)
    if year is None or (year < 1583 and not args.juliana):
        print('un año gregoriano desde 1583, o --juliana para el cómputo juliano', file=sys.stderr)
        return 2
    print((easter_julian if args.juliana else easter_gregorian)(year).isoformat())
    return 0

def cmd_movil(args):
    year = parse_year(args.year)
    names = feast_names(year, args.juliana) if year is not None else None
    hit = names.get(fold(args.fiesta)) if names else None
    if hit is None:
        print('fiesta o año que no sé leer', file=sys.stderr)
        return 2
    if year < 1583 and not args.juliana and hit[1] in MOVABLE_KEYS:
        # A movable feast needs Easter, and the Gregorian computus starts in 1583: `pascua` already
        # refuses such a year. A fixed feast needs no Easter, so it is still answered, and Advent
        # is computed from the weekday alone.
        print(BEFORE_1583, file=sys.stderr)
        return 2
    print(hit[0].isoformat())
    return 0

def cmd_dia(args):
    day = parse_day(args.fecha, args.juliana)
    if day is None:
        print('fecha AAAA-MM-DD', file=sys.stderr)
        return 2
    found = []
    if day.year >= 1583 or args.juliana:
        for date, key in movable_feasts(day.year, args.juliana):
            if date == day:
                found.append(key)
    elif offset_day(first_advent(day.year), 0, False) == day:
        found.append('adviento')
    for (month, dom), key, _ in FIXED:
        if (day.month, day.day) == (month, dom):
            found.append(key)
    if not found:
        return 1
    for key in found:
        print(key)
    return 0

def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-calendario', description=__doc__.splitlines()[0])
    parser.add_argument('--juliana', action='store_true', help='cómputo juliano, para registros anteriores a 1583')
    parser.add_argument('cmd', nargs='?', help='pascua, movil o dia')
    parser.add_argument('args', nargs='*')
    args = parser.parse_args(argv)
    if args.cmd is None:
        parser.print_help()
        return 0
    commands = {'pascua': cmd_pascua, 'movil': cmd_movil, 'dia': cmd_dia}
    key = fold(args.cmd)
    run = commands.get(key)
    if run is None:
        print('comando desconocido: pascua, movil o dia', file=sys.stderr)
        return 2
    if key == 'pascua' and len(args.args) == 1:
        args.year = args.args[0]
    elif key == 'movil' and len(args.args) == 2:
        args.fiesta, args.year = args.args
    elif key == 'dia' and len(args.args) == 1:
        args.fecha = args.args[0]
    else:
        print('uso: pascua AÑO | movil FIESTA AÑO | dia AAAA-MM-DD', file=sys.stderr)
        return 2
    return run(args)

if __name__ == '__main__':
    sys.exit(main())
