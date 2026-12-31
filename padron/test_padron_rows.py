"""Census rows that are damaged, undated, impossible or in disagreement. Every name, place and date is invented."""
import json, os, tempfile, unittest

import gwt_padron as P
from test_gwt_padron import run

SIMPLE = 'hogar\tnombre\trol\tedad\n'
MURCIA = 'paraje\tnum_familia\trol\tnombre\tapellido1\tapellido2\tfecha_dia\tfecha_mes\tfecha_anio\tedad\n'
CARDS = 'card\ttype\tgiven\tsurname\tdate_iso\tfather\tmother\n'


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def file(self, text, name='p.tsv'):
        with open(os.path.join(self.dir, name), 'wb') as f:
            f.write(text if isinstance(text, bytes) else text.encode())
        return f.name

    def text(self, body, *args, anio='1750'):
        code, out, err = run([self.file(body), '--anio', anio, *args])
        self.assertEqual((code, err), (0, ''))
        return out

    def homes(self, body, *args, anio='1750'):
        return json.loads(self.text(body, '--json', *args, anio=anio))['hogares']

    def seguir(self, body, nombre, esperado, *args, anio='1750'):
        return run(['seguir', self.file(body), '--anio', anio, '--nombre', nombre, '--nacido-esperado', esperado, *args])


class Tables(Base):
    def test_a_line_that_does_not_fit_the_header_is_named_and_nothing_is_printed(self):
        good = '1\tAlda Uno\tcabeza\t40\n'
        for body, line, why in (
                ('# note\n' + SIMPLE + good + '1\tEva\tUno\thija\t10\n', 4, 'more cells than the header'),
                (SIMPLE + good + '1\t"Bruno Uno\thijo\t10\n1\tDina Dos"\thija\t8\n', 3, 'runs into the next cell or line'),
                (SIMPLE + good + '1\t"Bruno\tUno"\thijo\t10\n', 3, 'runs into the next cell or line'),
                (SIMPLE + good + '1\t"Bruno Uno\thijo\t10\n' + good, 3, 'does not close it'),
                (SIMPLE + good + '1\t"Bruno" Uno\thijo\t10\n', 3, 'does not close it'),
                (SIMPLE.strip() + '\t\t \n' + good + '1\tEva\tUno\thija\t10\n', 3, 'more cells than the header'),
                ('hogar\tnombre\trol\tedad\tedad\n1\tAna\tcabeza\t40\t20\n', 1, 'repeated column(s): edad')):
            for extra in ((), ('--json',)):
                code, out, err = run([self.file(body), '--anio', '1750', *extra])
                self.assertEqual((code, out), (2, ''), body)
                self.assertIn(f'line {line}: ', err, body)
                self.assertIn(why, err, body)

    def test_the_crossed_files_are_read_the_same_way(self):
        cards = self.file(CARDS + '1\tbautismo\tAna\tUno\t1740\tP\tM\tstray\n', 'c.tsv')
        code, out, err = run([self.file(SIMPLE + '1\tAna Uno\thija\t10\n'), '--anio', '1750', '--cards', cards])
        self.assertEqual((code, out), (2, ''))
        self.assertIn('c.tsv: line 2: ', err)

    def test_text_that_is_not_utf8_is_refused(self):
        code, out, err = run([self.file((SIMPLE + '1\tBegoña\tcabeza\t40\n').encode('latin-1')), '--anio', '1750'])
        self.assertEqual((code, out), (2, ''))
        self.assertIn('not readable as UTF-8', err)

    def test_what_a_spreadsheet_writes_still_reads(self):
        body = ('\ufeff' + SIMPLE.strip() + '\t\t\n# note\n1\tAlda "la Roja"\tcabeza\t40\t\t\t\n\n\t\t\t\n'
                '1\t"Bruno ""el Zurdo"""\thijo\n').replace('\n', '\r\n')
        homes = self.homes(body)
        self.assertEqual([(m['nombre'], m['edad']) for m in homes[0]['miembros']], [('Alda "la Roja"', '40'), ('Bruno "el Zurdo"', '')])
        self.assertEqual(len(homes), 1)


class Households(Base):
    def test_rows_with_no_household_number_stay_apart(self):
        homes = self.homes(SIMPLE + '\tAlda Uno\tcabeza\t40\n7\tOto Siete\tcabeza\t50\n\tCora Dos\tesposa\t38\n7\tIda Siete\thija\t9\n'
                           ' \tBruno Tres\thijo\t10\n')
        self.assertEqual([(h['hogar'], len(h['miembros']), h.get('sin_numero')) for h in homes],
                         [('', 1, True), ('7', 2, None), ('', 1, True), ('', 1, True)])
        self.assertFalse(any('matrimonio' in h for h in homes))

    def test_a_murcia_row_with_no_family_number_keeps_its_hamlet(self):
        body = MURCIA + ''.join(f'Paraje X\t{n}\t{r}\t{g}\tUno\t\t\t\t\t{a}\n' for n, r, g, a in (
            ('', 'cabeza', 'Alda', 40), ('', 'esposa', 'Cora', 38), ('1', 'cabeza', 'Oto', 50), ('1', 'hijo', 'Ivo', 9)))
        self.assertEqual([len(h['miembros']) for h in self.homes(body)], [1, 1, 2])
        self.assertEqual(self.text(body).count('hogar Paraje X (sin número)\n'), 2)
        self.assertIn('hogar Paraje X (sin número)\tAlda Uno', self.seguir(body, 'Alda', '1710')[1])

    def test_a_wedding_needs_one_named_head_and_one_named_wife(self):
        def wed(*rows):
            return 'matrimonio' in self.homes(SIMPLE + ''.join(f'1\t{n}\t{r}\t{a}\n' for n, r, a in rows))[0]
        child, head, wife = ('Ivo Uno', 'hijo', 10), ('Oto Uno', 'cabeza', 40), ('Cora Dos', 'esposa', 38)
        self.assertTrue(wed(head, wife, child))
        self.assertFalse(wed(wife, child))
        self.assertFalse(wed(('', 'cabeza', 40), wife, child))
        self.assertFalse(wed(('¿?', 'cabeza', 40), wife, child))
        self.assertFalse(wed(head, ('—', 'esposa', 38), child))
        for nobody in ('sin nombre', 'ídem fila anterior', '(id.)', 'No consta', 'N. N.', 'descoñecida'):
            self.assertFalse(wed((nobody, 'cabeza', 40), wife, child), nobody)
            self.assertFalse(wed(head, (nobody, 'esposa', 38), child), nobody)
        self.assertTrue(wed(('María?', 'cabeza', 40), wife, child))
        self.assertFalse(wed(head, wife, ('Eva Tres', 'esposa', 30), child))
        self.assertFalse(wed(head, ('Luis Tres', 'marido', 30), wife, child))


class Ages(Base):
    def test_windows_of_written_ages(self):
        for age, want in (('10', (1739, 1741)), ('0', (1749, 1751)), ('130', (1619, 1621)), ('45 años', (1704, 1706)), ('6 meses', (1749, 1750)),
                          ('15 días', (1749, 1750)), ('3 semanas', (1749, 1750)), ('1 mes', (1749, 1750)), ('18 meses', (1748, 1749)),
                          ('12 meses', (1748, 1749)), ('1 año y 6 meses', (1748, 1749)), ('2 a. 3 m.', (1747, 1748)), ('400 días', (1748, 1749)),
                          ('6 meses y 30 semanas', (1748, 1749)), ('11 meses y 40 días', (1748, 1749)), ('11 meses y 20 días', (1749, 1750)),
                          ('52 semanas', (1749, 1750)), ('365 días', (1748, 1749)), ('24 meses', (1747, 1748))):
            self.assertEqual(P.birth_window(1750, age), (want, None), age)

    def test_ages_that_give_no_window_say_why(self):
        for age, why in (('131', 'edad fuera de rango'), ('-1', 'edad fuera de rango'), ('450 años', 'edad fuera de rango'), ('1600 meses', 'edad fuera de rango'),
                         ('9' * 4301, 'edad fuera de rango'), ('-' + '9' * 4301, 'edad fuera de rango'), ('9' * 4301 + ' meses', 'edad fuera de rango'),
                         ('adulta', 'edad no leída'), ('6 lunas', 'edad no leída'), ('4?', 'edad no leída'), ('1 1/2 años', 'edad no leída'), ('', None), (None, None)):
            self.assertEqual(P.birth_window(1750, age), (None, why), age)

    def test_an_infant_gets_a_window_to_search_and_no_date(self):
        out = self.text(SIMPLE + '1\tAna Uno\thija\t6 meses\n')
        self.assertIn('Ana Uno (hijo, 6 meses) -> nac. 1749-1750 | buscar\n', out)
        self.assertNotIn('fecha', out)

    def test_an_impossible_age_does_not_lose_the_written_date(self):
        out = self.text(MURCIA + 'X\t1\tcabeza\tAna\tUno\tDos\t12\tmarzo\t1850\t450\n', anio='1901')
        self.assertIn('Ana Uno Dos (cabeza, 450) -> nac. 1849-1851 | fecha escrita 12 marzo 1850 | edad fuera de rango | buscar\n', out)
        self.assertIn('Eva Uno (otro, adulta) -> sin ventana | edad no leída\n', self.text(SIMPLE + '1\tEva Uno\tprima\tadulta\n'))


class WrittenDates(Base):
    ROW = 'X\t1\t%s\t%s\tUno\tDos\t29\tfebrero\t%s\t%s\n'

    def test_the_written_date_stands_beside_an_age_that_agrees(self):
        m = self.homes(MURCIA + self.ROW % ('hija', 'Ana', 1872, 14), anio='1886')[0]['miembros'][0]
        self.assertEqual((m['nacimiento'], m['fecha_escrita']), ([1871, 1873], '29 febrero 1872'))
        self.assertFalse({'nacimiento_edad', 'aviso'} & set(m))

    def test_a_date_and_an_age_that_disagree_are_both_shown_and_searched(self):
        body = MURCIA + self.ROW % ('hija', 'Ana', 1872, 10)
        self.assertIn('Ana Uno Dos (hijo, 10) -> nac. 1871-1873 | fecha escrita 29 febrero 1872 | por edad 1875-1877 | '
                      'fecha y edad no coinciden | buscar\n', self.text(body, anio='1886'))
        for year, want in (('1872', 0), ('1876', 0), ('1874', 1)):
            self.assertEqual(self.seguir(body, 'Ana', year, anio='1886')[0], want, year)
        cards = self.file(CARDS + ''.join(f'{y}\tbautismo\tAna\tUno\t{y}\tP\tM\n' for y in (1872, 1874, 1876)), 'c.tsv')
        found = self.homes(body, '--cards', cards, anio='1886')[0]['miembros'][0]['candidatos']
        self.assertEqual([c['card'] for c in found], ['1872', '1876'])

    def test_a_date_with_no_readable_year_is_kept_as_text(self):
        for year in ('18??', '187', ''):
            m = self.homes(MURCIA + self.ROW % ('hija', 'Ana', year, 10), anio='1886')[0]['miembros'][0]
            self.assertEqual((m['nacimiento'], m['fecha_escrita']), ([1875, 1877], f'29 febrero {year}'.strip()))

    def test_the_marriage_is_searched_on_both_readings(self):
        body = MURCIA + self.ROW % ('cabeza', 'Oto', 1840, 46) + self.ROW % ('esposa', 'Cora', 1842, 44) + self.ROW % ('hija', 'Ana', 1862, 14)
        hojas = self.file('acta\tfecha\tnovio\n1\t1857\tOto\n2\t1868\tOto\n3\t1862\tOto\n', 'h.tsv')
        wed = self.homes(body, '--hojas', hojas, anio='1886')[0]['matrimonio']
        self.assertEqual((wed['ventana'], wed['ventana_edad'], [c['acta'] for c in wed['candidatos']]), ([1855, 1860], [1865, 1870], ['1', '2']))
        self.assertIn('ventana 1855-1860 | por edad 1865-1870 | buscar\n', self.text(body, anio='1886'))


class Seguir(Base):
    def test_a_namesake_with_no_date_is_counted_and_not_named(self):
        body = SIMPLE + '1\tBruno Uno\thijo\t\n2\tBruno Dos\thijo\tadulto\n3\tBruno Tres\thijo\t10\n4\tEva Tres\thija\t\n'
        for year, code in (('1740', 0), ('1700', 1)):
            got, out, err = self.seguir(body, 'Bruno', year)
            self.assertEqual((got, out.count('\n')), (code, 1 - code))
            self.assertIn('2 row(s) that match have no age or birth year', err)
            self.assertNotIn('Uno', err)
        self.assertEqual(self.seguir(SIMPLE + '3\tBruno Tres\thijo\t10\n', 'Bruno', '1740')[2], '')


class PlacesAndSurnames(Base):
    def places(self, *cells):
        body = 'hogar\tnombre\trol\tedad\tresidencia\n' + ''.join(f'1\tAna\totro\t40\t{c}\n' for c in cells)
        h = self.homes(body)[0]
        return h.get('residencia'), h.get('conflictos')

    def test_members_who_state_two_places_show_both(self):
        self.assertEqual(self.places('Casa Áurea', 'Casa  aurea', 'Casa B', 'casa b'), ('Casa Áurea', {'residencia': ['Casa Áurea', 'Casa B']}))
        self.assertEqual(self.places('Casa A', '', 'CASA A'), ('Casa A', None))

    def test_a_ditto_mark_is_not_a_place(self):
        for mark in ('""""', "''", '—', '-', 'id.', 'Ídem', 'id. id.', '»'):
            self.assertEqual(self.places(mark, 'Casa A', mark), ('Casa A', None), mark)
            self.assertEqual(self.places(mark), (None, None), mark)
        self.assertEqual(self.places('Idiáquez 4'), ('Idiáquez 4', None))

    def candidate(self, own, theirs):
        cards = self.file(CARDS + f'1\tbautismo\tBruno\t{theirs}\t1740\tP\tM\n', 'c.tsv')
        body = f'hogar\tnombre\trol\tedad\tapellidos\n1\tBruno\thijo\t10\t{own}\n'
        found = self.homes(body, '--cards', cards)[0]['miembros'][0]['candidatos']
        self.assertEqual(len(found), 1)
        self.assertEqual('| apellido distinto\n' in self.text(body, '--cards', cards), 'apellido_distinto' in found[0])
        return 'apellido_distinto' in found[0]

    def test_a_card_of_another_surname_is_offered_and_flagged(self):
        for own, theirs, want in (('Zorvalo Miral', 'Vinol', True), ('Zorvalo Miral', 'Miral', False), ('Zórvalo', 'zorvalo Vinol', False),
                                  ('de la Torrija', 'de la Vinol', True), ('id.', 'Vinol', False), ('—', 'Vinol', False),
                                  ('', 'Vinol', False), ('Zorvalo', '', False), ('ídem fila anterior', 'Vinol', False),
                                  ('Zorvalo', 'sin apellido', False), ('no consta', 'Vinol', False), ('Zorvalo id.', 'Vinol id.', True),
                                  ('Ditto', 'Smith', True), ('sin nombre', 'Smith', False), ('N. N.', 'Smith', False),
                                  ('unknown', 'Smith', False), ('unnamed', 'Smith', False), ('ídem', 'Smith', False)):
            self.assertEqual(self.candidate(own, theirs), want, (own, theirs))

    def test_a_placeholder_in_one_murcia_surname_does_not_hide_the_other(self):
        cards = self.file(CARDS + '1\tbautismo\tBruno\tVinol\t1740\tP\tM\n', 'c.tsv')
        for one, two, want in (('sin apellido', 'Miral', True), ('Miral', 'ídem fila anterior', True), ('sin apellido', 'Vinol', False),
                               ('ídem fila anterior', 'id.', False)):
            found = self.homes(MURCIA + f'Era\t1\thijo\tBruno\t{one}\t{two}\t\t\t\t10\n', '--cards', cards)[0]['miembros'][0]
            self.assertEqual(found['nombre'], f'Bruno {one} {two}')
            self.assertEqual(['apellido_distinto' in c for c in found['candidatos']], [want], (one, two))

    def test_two_people_nobody_named_are_not_namesakes(self):
        cards = self.file(CARDS + '1\tbautismo\tSin nombre\t\t1740\tP\tM\n', 'c.tsv')
        body = SIMPLE + '1\tsin nombre\thijo\t10\n1\t\thijo\t10\n'
        self.assertEqual([m['candidatos'] for m in self.homes(body, '--cards', cards)[0]['miembros']], [[], []])
        code, out, err = self.seguir(body, 'sin nombre', '1740')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('--nombre', err)

    def test_a_file_with_no_surname_column_flags_nothing(self):
        cards = self.file(CARDS + '1\tbautismo\tBruno\tVinol\t1740\tP\tM\n', 'c.tsv')
        found = self.homes(SIMPLE + '1\tBruno Zorvalo\thijo\t10\n', '--cards', cards)[0]['miembros'][0]['candidatos']
        self.assertEqual(found, [{'card': '1', 'fecha': '1740', 'padres': 'P y M'}])


if __name__ == '__main__':
    unittest.main()
