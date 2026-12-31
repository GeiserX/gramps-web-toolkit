"""gwt-fan: the fan chart of the direct ancestors on an invented tree. Every name and number is invented."""
import json
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fan as F
import gwt_siblings as sib

# id, given, surname, birth, death, parent family. I5 has no events at all, so it counts as possibly living.
PEOPLE = [('I1', 'Ines', 'Zarmen', 1850, 1910, 'f0'), ('I2', 'Hugo', 'Gadro', 1820, 1890, 'f1'),
          ('I3', 'Clara', 'Nieto', 1825, 1895, 'f2'), ('I4', 'Tadeo', 'Fota', 1790, 1860, 'f3'),
          ('I5', 'Mara', 'Vinol', None, None, None), ('I6', 'Leon', 'Soler', 1795, 1860, None),
          ('I8', 'Aldo', 'Tolle', 1760, 1830, None)]
FAMILIES = [('f0', 'I2', 'I3'), ('f1', 'I4', 'I5'), ('f2', 'I6', None), ('f3', 'I8', None)]
EXPECTED = {1: 'I1', 2: 'I2', 3: 'I3', 4: 'I4', 5: 'I5', 6: 'I6', 8: 'I8'}


def build(people=PEOPLE, families=FAMILIES):
    objs_people, events = [], []
    for gid, given, sur, b, d, fam in people:
        refs = []
        for kind, year in (('Birth', b), ('Death', d)):
            if year:
                events.append({'handle': kind[0] + gid, 'type': kind, 'date': {'dateval': [0, 0, year, False]}})
                refs.append({'ref': kind[0] + gid})
        objs_people.append({'handle': gid, 'gramps_id': gid, 'primary_name': {'first_name': given, 'surname_list': [{'surname': sur}]},
                            'parent_family_list': [fam] if fam else [], 'family_list': [], 'event_ref_list': refs})
    fams = [{'handle': h, 'father_handle': f, 'mother_handle': m, 'child_ref_list': []} for h, f, m in families]
    return {'dumped_at': '2026-03-05T08:00:00+0000', 'objects': {'people': objs_people, 'events': events, 'families': fams, 'places': []}}


def chain(n):
    """A single line of fathers, n people deep: I1 is the child of I2, who is the child of I3, and so on."""
    people = [(f'I{i}', 'Hugo', 'Fota', 1900 - 30 * i, 1960 - 30 * i, f'f{i}' if i < n else None) for i in range(1, n + 1)]
    return build(people, [(f'f{i}', f'I{i + 1}', None) for i in range(1, n)])


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def path(self, name):
        return os.path.join(self.dir.name, name)

    def dump(self, data=None):
        with open(self.path('d.json'), 'w') as fh:
            json.dump(data or build(), fh)
        return self.path('d.json')

    def run_fan(self, *extra, data=None, out='fan.svg'):
        code = F.main(['--dump', self.dump(data), '--root', 'I1', '--out', self.path(out), *extra])
        return code

    def svg(self, name='fan.svg'):
        with open(self.path(name), encoding='utf-8') as fh:
            return fh.read()


class Ancestors(Base):
    def test_every_known_direct_ancestor_gets_its_sosa_number(self):
        tree = sib.Tree(build()['objects'])
        self.assertEqual(F.ancestors(tree, 'I1', 12), EXPECTED)

    def test_the_rings_limit_how_far_it_climbs(self):
        tree = sib.Tree(build()['objects'])
        self.assertEqual(F.ancestors(tree, 'I1', 1), {1: 'I1', 2: 'I2', 3: 'I3'})
        self.assertEqual(sorted(F.ancestors(tree, 'I1', 2)), [1, 2, 3, 4, 5, 6])

    def test_a_person_met_on_two_lines_keeps_a_place_on_each(self):
        data = build(PEOPLE, [('f0', 'I2', 'I3'), ('f1', 'I4', 'I5'), ('f2', 'I4', 'I6'), ('f3', 'I8', None)])
        tree = sib.Tree(data['objects'])
        found = F.ancestors(tree, 'I1', 12)
        self.assertEqual((found[4], found[6]), ('I4', 'I4'))
        self.assertEqual((found[8], found[12]), ('I8', 'I8'))
        self.assertEqual(found[7], 'I6')
        self.assertEqual(F.repeats(found), {6: 4, 12: 8})

    def test_a_person_who_would_be_their_own_ancestor_is_skipped(self):
        data = build(PEOPLE, [('f0', 'I2', 'I3'), ('f1', 'I4', 'I5'), ('f2', 'I6', None), ('f3', 'I1', None)])
        found = F.ancestors(sib.Tree(data['objects']), 'I1', 12)
        self.assertEqual(sorted(found), [1, 2, 3, 4, 5, 6])

    def test_a_loop_two_places_up_is_skipped_too(self):
        data = build(PEOPLE, [('f0', 'I2', 'I3'), ('f1', 'I4', 'I5'), ('f2', 'I6', None), ('f3', 'I2', None)])
        found = F.ancestors(sib.Tree(data['objects']), 'I1', 12)
        self.assertEqual(sorted(found), [1, 2, 3, 4, 5, 6])

    def test_a_repeated_ancestor_is_marked_listed_and_not_a_gap(self):
        data = build(PEOPLE, [('f0', 'I2', 'I3'), ('f1', 'I4', 'I5'), ('f2', 'I4', 'I6'), ('f3', 'I8', None)])
        self.assertEqual(self.run_fan('--table', self.path('t.tsv'), data=data), 0)
        text = self.svg()
        ET.fromstring(text)
        self.assertEqual(text.count('stroke-dasharray'), 2)
        self.assertIn('Sosa 6 (repetido: es el mismo que 4)', text)
        self.assertIn('Repetido (borde discontinuo): mismo antepasado por otra linea (2)', text)
        self.assertIn('Repetidos: 2.', text)
        self.assertNotIn('>6=4<', text)
        self.assertEqual(text.count('>I4<'), 2)
        with open(self.path('t.tsv'), encoding='utf-8') as fh:
            rows = {r.split('\t')[0]: r.rstrip('\n').split('\t') for r in fh}
        self.assertEqual(rows['6'][1], 'I4')
        self.assertEqual(rows['6'][4:6], ['consta', '4'])
        self.assertEqual(rows['4'][4], 'consta')

    def test_a_new_id_marks_every_place_of_the_person(self):
        data = build(PEOPLE, [('f0', 'I2', 'I3'), ('f1', 'I4', 'I5'), ('f2', 'I4', 'I6'), ('f3', 'I8', None)])
        tree = sib.Tree(data['objects'])
        with open(self.path('n.txt'), 'w') as fh:
            fh.write('I4')
        self.assertEqual(F.read_new(self.path('n.txt'), tree, F.ancestors(tree, 'I1', 12)), {4, 6})

    def test_no_repeat_no_mark(self):
        self.assertEqual(self.run_fan(), 0)
        text = self.svg()
        self.assertNotIn('stroke-dasharray', text)
        self.assertNotIn('Repetido', text)
        self.assertEqual(F.repeats(EXPECTED), {})

    def test_parents_of_a_person_without_parents(self):
        tree = sib.Tree(build()['objects'])
        self.assertEqual(F.parents_of(tree, 'I8'), (None, None))
        self.assertEqual(F.parents_of(tree, 'I6'), (None, None))
        self.assertEqual(F.parents_of(tree, 'I3'), ('I6', None))

    def test_the_first_family_with_a_parent_is_used(self):
        data = build()
        data['objects']['families'].insert(0, {'handle': 'fx', 'father_handle': None, 'mother_handle': None, 'child_ref_list': []})
        data['objects']['people'][0]['parent_family_list'] = ['fx', 'f0']
        self.assertEqual(F.parents_of(sib.Tree(data['objects']), 'I1'), ('I2', 'I3'))

    def test_branches_and_lines(self):
        self.assertEqual([F.branch_of(n) for n in (1, 2, 3, 4, 5, 6, 7, 8, 31)], [None, 0, 2, 0, 1, 2, 3, 0, 3])
        self.assertTrue(F.on_branch(36, 4) and F.on_branch(4, 4))
        self.assertFalse(F.on_branch(5, 4) or F.on_branch(2, 4) or F.on_branch(44, 4))


class Chart(Base):
    def test_cells_gaps_and_the_centre(self):
        self.assertEqual(self.run_fan(), 0)
        root = ET.fromstring(self.svg())
        ns = '{http://www.w3.org/2000/svg}'
        titles = [t.text for t in root.iter(ns + 'title')]
        self.assertEqual(len(titles), 12)           # 6 known ancestors and 6 gaps
        self.assertEqual(len(list(root.iter(ns + 'circle'))), 1)
        self.assertIn('Ines Zarmen', self.svg())
        self.assertIn('1850-1910', self.svg())

    def test_gaps_are_grey_known_are_coloured_new_are_amber(self):
        newfile = self.path('new.txt')
        with open(newfile, 'w') as fh:
            fh.write('I4, 99\nzzz 6')
        self.assertEqual(self.run_fan('--new', newfile), 0)
        text = self.svg()
        # dos casillas con relleno ámbar, sus dos bordes ámbar y la muestra de la leyenda
        self.assertEqual(text.count(F.AMBER), 5)
        self.assertEqual(text.count(F.GAP['dark']), 7)  # six gaps and the legend swatch
        self.assertIn('Nuevo (2)', text)
        self.assertIn('Hueco: no consta (6)', text)

    def test_a_new_ancestor_holding_two_cells_is_counted_as_one_person(self):
        """Un antepasado que entra por dos lineas (matrimonio entre primos) ocupa dos casillas y es una persona."""
        data = build(PEOPLE, [('f0', 'I2', 'I3'), ('f1', 'I4', 'I5'), ('f2', 'I4', 'I6'), ('f3', 'I8', None)])
        newfile = self.path('new.txt')
        with open(newfile, 'w') as fh:
            fh.write('I4\n')
        self.assertEqual(self.run_fan('--new', newfile, data=data), 0)
        text = self.svg()
        self.assertIn('Nuevo (1 persona, 2 casillas)', text)   # dos casillas, una persona
        self.assertIn('Nuevos: 1 (2 casillas).', text)
        self.assertIn('Repetidos: 2.', text)

    def test_one_cell_per_new_person_says_only_the_number(self):
        newfile = self.path('new.txt')
        with open(newfile, 'w') as fh:
            fh.write('I4\nI5\n')      # el arbol de siempre: cada uno ocupa una sola casilla
        self.assertEqual(self.run_fan('--new', newfile), 0)
        text = self.svg()
        self.assertIn('Nuevo (2)', text)                       # dos personas, dos casillas: no hace falta decirlo
        self.assertIn('Nuevos: 2.', text)

    def test_the_summary_counts(self):
        self.assertEqual(self.run_fan(), 0)
        text = self.svg()
        self.assertIn('Directos conocidos: 6. Nuevos: 0. Anillos: 3. Volcado: 2026-03-05.', text)
        self.assertIn('2:3/4', text)

    def test_a_possibly_living_person_is_only_an_id(self):
        self.assertEqual(self.run_fan('--table', self.path('t.tsv')), 0)
        with open(self.path('t.tsv')) as fh:
            rows = fh.read().splitlines()
        self.assertNotIn('Mara', self.svg() + '\n'.join(rows))
        self.assertIn('5\tI5\t\t\tvivo\t', rows)
        self.assertIn('4\tI4\tTadeo Fota\t1790-1860\tconsta\t', rows)
        self.assertTrue(rows[0].startswith('sosa\tid\tnombre\tanos\testado\trepetido\tmarca '))

    def test_the_table_marks_new_ones(self):
        with open(self.path('new.txt'), 'w') as fh:
            fh.write('6')
        self.assertEqual(self.run_fan('--new', self.path('new.txt'), '--table', self.path('t.tsv')), 0)
        with open(self.path('t.tsv')) as fh:
            self.assertIn('6\tI6\tLeon Soler\t1795-1860\tnuevo\t', fh.read().splitlines())

    def test_nothing_is_cut(self):
        data = chain(9)
        self.assertEqual(self.run_fan('--generations', '8', data=data), 0)
        root = ET.fromstring(self.svg())
        width, height = float(root.get('width')), float(root.get('height'))
        for d in re.findall(r'<path d="([^"]+)"', self.svg()):
            nums = [float(x) for x in re.findall(r'-?\d+\.\d', d)]
            xs, ys = nums[0::2], nums[1::2]
            self.assertTrue(min(xs) >= 0 and max(xs) <= width and min(ys) >= 0 and max(ys) <= height, d)

    def test_the_number_of_drawn_cells_is_capped(self):
        old = F.MAX_DRAWN
        F.MAX_DRAWN = 3
        try:
            self.assertEqual(self.run_fan(), 0)
        finally:
            F.MAX_DRAWN = old
        self.assertEqual(self.svg().count('<path'), 3)

    def test_a_cut_chart_says_so_in_the_legend_and_on_stderr(self):
        import contextlib
        import io
        old = F.MAX_DRAWN
        F.MAX_DRAWN = 3
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                self.assertEqual(self.run_fan(), 0)
        finally:
            F.MAX_DRAWN = old
        self.assertIn('Recortado: 9 casillas sin dibujar', self.svg())
        self.assertIn('9 cells were not drawn', err.getvalue())

    def test_a_whole_chart_has_no_cut_notice(self):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(self.run_fan(), 0)
        self.assertEqual(err.getvalue(), '')
        self.assertNotIn('Recortado', self.svg())

    def test_tabs_and_line_breaks_cannot_break_a_table_row(self):
        self.assertEqual(F.tsv_text('Ana\tMaria\nFota'), 'Ana Maria Fota')
        data = build()
        data['objects']['people'][1]['primary_name']['first_name'] = 'Hugo\tX\nY'
        self.assertEqual(self.run_fan('--table', self.path('t.tsv'), data=data), 0)
        with open(self.path('t.tsv'), encoding='utf-8') as fh:
            rows = fh.read().splitlines()
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r.count('\t') == 5 for r in rows[1:]))

    def test_every_label_reads_upright(self):
        self.assertEqual(self.run_fan(), 0)
        rots = [float(x) for x in re.findall(r'rotate\((-?[\d.]+)\)', self.svg())]
        self.assertTrue(rots)
        import math
        self.assertTrue(all(math.cos(math.radians(r)) > -1e-9 for r in rots), rots)

    def test_the_light_theme(self):
        self.assertEqual(self.run_fan('--theme', 'light'), 0)
        self.assertIn(F.THEME['light']['bg'], self.svg())
        self.assertNotIn(F.THEME['dark']['bg'], self.svg())
        self.assertIn(F.GAP['light'], self.svg())

    def test_the_legend_names_the_four_lines(self):
        data = chain(4)
        self.assertEqual(self.run_fan(data=data), 0)
        self.assertIn('Línea de Hugo Fota', self.svg())
        self.assertEqual(self.svg().count('Línea de '), 1)   # a single line of fathers has a single grandparent line

    def test_a_chain_of_unreadable_cells_is_still_drawn(self):
        self.assertEqual(self.run_fan('--generations', '20', data=chain(21)), 0)
        self.assertIn('Anillos: 20', self.svg())


class Mobile(Base):
    def test_a_small_chart_is_one_image_1080_wide(self):
        self.assertEqual(self.run_fan('--mobile'), 0)
        self.assertEqual(ET.fromstring(self.svg()).get('width'), '1080')
        self.assertNotIn('2:3/4', self.svg())       # the per-ring row is for the large chart

    def test_exactly_six_rings_stay_one_image(self):
        self.assertEqual(self.run_fan('--mobile', '--generations', '6', data=chain(7)), 0)
        self.assertTrue(os.path.exists(self.path('fan.svg')))
        self.assertFalse(os.path.exists(self.path('fan-1.svg')))

    def test_the_mobile_legend_is_short_and_wraps(self):
        self.assertEqual(self.run_fan('--mobile'), 0)
        text = self.svg()
        self.assertIn('Centro: la raíz. Cada anillo = una generación.', text)
        self.assertNotIn('1 padres, 2 abuelos', text)
        ys = set(re.findall(r'<rect x="[\d.]+" y="([\d.]+)" width="30"', text))
        self.assertGreaterEqual(len(ys), 2)

    def test_a_deep_chart_becomes_one_image_per_grandparent_line(self):
        data = chain(9)
        self.assertEqual(self.run_fan('--mobile', '--generations', '8', data=data), 0)
        self.assertFalse(os.path.exists(self.path('fan.svg')))
        self.assertEqual(ET.fromstring(self.svg('fan-1.svg')).get('width'), '1080')
        self.assertFalse(os.path.exists(self.path('fan-2.svg')))   # the chain has only one grandparent line
        titles = re.findall(r'<title>Sosa (\d+)</title>', self.svg('fan-1.svg'))
        self.assertTrue(titles and all(F.on_branch(int(n), 4) for n in titles))
        self.assertIn('Línea de Hugo Fota', self.svg('fan-1.svg'))
        self.assertNotIn('<circle', self.svg('fan-1.svg'))

    def test_the_type_stays_large_or_the_label_is_dropped(self):
        self.assertEqual(self.run_fan('--mobile', '--generations', '8', data=chain(9)), 0)
        sizes = [float(x) for x in re.findall(r'font-size="([\d.]+)"', self.svg('fan-1.svg'))]
        self.assertTrue(sizes and min(sizes) >= F.MOBILE_FONT * 0.9)

    def test_fit_keeps_the_name_when_there_is_room_and_drops_lines_when_not(self):
        lines, size = F.fit(['4', 'Tadeo Fota', '1790-1860'], 400, 200, 9)
        self.assertEqual(lines, ['4', 'Tadeo Fota', '1790-1860'])
        self.assertGreaterEqual(size, 9)
        lines, size = F.fit(['4', 'Tadeo Fota', '1790-1860'], 20, 200, 9)
        self.assertEqual(lines, ['4'])
        self.assertEqual(F.fit(['400'], 3, 5, 9), (None, 0))
        self.assertLessEqual(F.fit(['4'], 4000, 4000, 9)[1], 34)


class Errors(Base):
    def test_bad_input_exits_2(self):
        self.assertEqual(F.main(['--dump', self.dump(), '--root', 'I99', '--out', self.path('a.svg')]), 2)
        for gens in ('0', '21'):
            self.assertEqual(self.run_fan('--generations', gens), 2)
        self.assertEqual(F.main(['--dump', self.path('none.json'), '--root', 'I1', '--out', self.path('a.svg')]), 2)
        self.assertEqual(self.run_fan('--new', self.path('none.txt')), 2)
        self.assertFalse(os.path.exists(self.path('a.svg')))

    def test_an_output_cannot_overwrite_the_dump_or_each_other(self):
        d = self.dump()
        before = open(d, 'rb').read()
        self.assertEqual(F.main(['--dump', d, '--root', 'I1', '--out', d]), 2)
        self.assertEqual(F.main(['--dump', d, '--root', 'I1', '--out', self.path('a.svg'), '--table', d]), 2)
        self.assertEqual(F.main(['--dump', d, '--root', 'I1', '--out', self.path('a.svg'), '--table', self.path('a.svg')]), 2)
        self.assertEqual(open(d, 'rb').read(), before)
        self.assertFalse(os.path.exists(self.path('a.svg')))

    def test_one_ring_for_a_person_without_parents(self):
        data = build([('I1', 'Ines', 'Zarmen', 1850, 1910, None)], [])
        self.assertEqual(self.run_fan(data=data), 0)
        self.assertIn('Directos conocidos: 0.', self.svg())

    def test_geometry_fits_the_phone_width(self):
        for rings, quarter in ((3, False), (6, False), (8, True), (12, True)):
            w, core, outer, first = F.geometry(rings, True, quarter)
            width = outer + 2 * F.PAD if quarter else 2 * (outer + F.PAD)
            self.assertAlmostEqual(width, F.MOBILE_WIDTH, delta=1)
        w, core, outer, first = F.geometry(8, True, True)
        self.assertEqual(first, 2)
        self.assertAlmostEqual(w, (F.MOBILE_WIDTH - 2 * F.PAD) / 7.5, places=3)   # rings 2 to 8 are seven rings
        self.assertEqual(F.geometry(20, False, False)[0], 118.0)

    def test_text_colour_follows_the_fill(self):
        self.assertEqual(F.textcolour('#ffffff'), '#111827')
        self.assertEqual(F.textcolour('#000000'), '#ffffff')
        self.assertEqual(F.textcolour('#979797'), '#111827')
        self.assertEqual(F.textcolour('#959595'), '#ffffff')
        self.assertEqual(F.colour(None, 0, False, 'dark'), '#6b7280')
        self.assertNotEqual(F.colour(0, 2, False, 'dark'), F.colour(0, 3, False, 'dark'))
        self.assertNotEqual(F.colour(0, 3, False, 'dark'), F.colour(1, 3, False, 'dark'))


class LookTests(unittest.TestCase):
    def svg(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'd.json')
            json.dump(build(), open(path, 'w'))
            out = os.path.join(d, 'o.svg')
            F.main(['--dump', path, '--root', 'I1', '--out', out, '--generations', '4'])
            return open(out).read()

    def test_neighbours_on_a_ring_differ_in_shade(self):
        self.assertNotEqual(F.colour(0, 3, False, 'dark', alt=False), F.colour(0, 3, False, 'dark', alt=True))
        self.assertEqual(F.colour(0, 3, False, 'dark'), F.colour(0, 3, False, 'dark', alt=False))
        self.assertEqual(F.colour(None, 0, False, 'dark', alt=True), '#6b7280')
        self.assertEqual(F.colour(0, 3, True, 'dark', alt=True), F.AMBER)

    def test_labels_carry_an_outline_and_gaps_are_hatched(self):
        text = self.svg()
        self.assertIn('paint-order="stroke"', text)
        self.assertIn('id="gap-hatch"', text)
        self.assertIn('fill="url(#gap-hatch)"', text)

    def test_four_seams_between_the_grandparent_lines(self):
        self.assertEqual(self.svg().count('stroke-width="4"'), 4)

    def test_halo_is_opposite_to_the_letters(self):
        self.assertIn('#111827', F.halo('#101010', 10))
        self.assertIn('stroke="#ffffff"', F.halo('#f0f0f0', 10))

    def test_halo_width_has_a_floor(self):
        self.assertIn('stroke-width="0.40"', F.halo('#101010', 1))
        self.assertIn('stroke-width="1.00"', F.halo('#101010', 10))

    def test_two_cells_of_one_line_and_ring_have_different_fills(self):
        people = PEOPLE + [('I9', 'Rosa', 'Brenta', 1765, 1835, None)]
        families = [('f3', 'I8', 'I9') if f[0] == 'f3' else f for f in FAMILIES]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'd.json')
            json.dump(build(people, families), open(path, 'w'))
            out = os.path.join(d, 'o.svg')
            F.main(['--dump', path, '--root', 'I1', '--out', out, '--generations', '4'])
            text = open(out).read()
        fill = {int(n): f for f, n in re.findall(r'fill="(#[0-9a-f]{6})" stroke="[^"]*"[^>]*><title>Sosa (\d+)', text)}
        self.assertNotEqual(fill[8], fill[9])


if __name__ == '__main__':
    unittest.main()


class SingleSnapshotLoad(Base):
    def test_gzip_and_plain_dump_are_parsed_once_with_original_metadata(self):
        import gzip
        from unittest.mock import patch

        for compressed in (False, True):
            for metadata in ('2026-04-01T00:00:00+00:00', None, ''):
                with self.subTest(compressed=compressed, metadata=metadata):
                    data = build()
                    data['dumped_at'] = metadata
                    encoded = json.dumps(data).encode('utf-8')
                    path = self.path('dump.data')  # format follows the bytes, not the extension
                    with open(path, 'wb') as fh:
                        fh.write(gzip.compress(encoded) if compressed else encoded)
                    with patch('builtins.open', wraps=open) as reads, patch.object(json, 'loads', wraps=json.loads) as parse:
                        self.assertEqual(F.load(path), (data['objects'], metadata or ''))
                    self.assertEqual(reads.call_count, 1)
                    self.assertEqual(parse.call_count, 1)

    def test_class_keys_and_the_objects_only_loader_still_work(self):
        data = build()
        objects = data['objects']
        data['objects'] = dict(Person=objects['people'], Family=objects['families'], Event=objects['events'])
        path = self.dump(data)
        actual, dumped_at = F.load(path)
        self.assertEqual(actual, sib.load_dump(path))
        self.assertEqual(actual['people'], objects['people'])
        self.assertEqual(dumped_at, data['dumped_at'])


class ColourTest(Base):
    """The PNG that has lost the colour is not delivered: it is what happened on 28-XII with a rasteriser that dropped every fill."""

    def png(self, name, colour):
        from PIL import Image
        im = Image.new('RGB', (60, 60), (255, 255, 255) if colour else (24, 24, 24))
        if colour:  # un abanico de verdad trae cientos de colores: esto imita eso, no una imagen de tres tonos
            for x in range(60):
                for y in range(60):
                    im.putpixel((x, y), (x * 4 % 256, y * 4 % 256, (x + y) * 2 % 256))
        path = self.path(name)
        im.save(path)
        return path

    def test_a_colourless_png_is_refused_and_a_colourful_one_passes(self):
        with self.assertRaises(SystemExit) as refused:
            F.check_png(self.png('gris.png', False))
        self.assertIn('not delivering', str(refused.exception))
        share, colours = F.check_png(self.png('color.png', True))
        self.assertGreaterEqual(share, F.MIN_SATURATED)
        self.assertGreaterEqual(colours, F.MIN_COLOURS)

    def test_a_png_with_colour_but_almost_no_palette_is_refused_too(self):
        """El PNG malo del 28-XII pasaba el conteo de colores: los dos umbrales cuentan."""
        from PIL import Image
        im = Image.new('RGB', (40, 40), (245, 158, 11))
        for x in range(0, 40, 2):
            for y in range(40):
                im.putpixel((x, y), (59, 130, 246))
        path = self.path('dos-colores.png')
        im.save(path)
        with self.assertRaises(SystemExit) as refused:
            F.check_png(path)
        self.assertIn('distinct colours', str(refused.exception))

    def test_a_png_with_a_wide_palette_but_almost_no_colour_is_refused(self):
        """Almost all grey with a wide palette: only the share of colour catches it, not the count."""
        from PIL import Image
        im = Image.new('RGB', (200, 200))
        for x in range(200):
            for y in range(200):
                grey = (x + y * 200) % 256
                im.putpixel((x, y), (grey, grey, grey))
        for x in range(5):
            im.putpixel((x, 0), (245, 158, 11))
        path = self.path('gris-ancho.png')
        im.save(path)
        share, colours = F.png_colour_stats(path)
        self.assertGreaterEqual(colours, F.MIN_COLOURS)
        self.assertLess(share, F.MIN_SATURATED)
        with self.assertRaises(SystemExit) as refused:
            F.check_png(path)
        self.assertIn('carry colour', str(refused.exception))

    def test_a_rasteriser_that_drops_the_fills_leaves_no_file_behind(self):
        png = self.path('fan.png')
        def fake_run(*args, **kw):
            from PIL import Image
            Image.new('RGB', (40, 40), (20, 20, 20)).save(png)
        original = F.subprocess.run
        F.subprocess.run = fake_run
        try:
            with self.assertRaises(SystemExit):
                F.rasterise(self.path('fan.svg'), png)
        finally:
            F.subprocess.run = original
        self.assertFalse(os.path.exists(png))

    def test_a_missing_rasteriser_says_so_instead_of_writing_an_unchecked_png(self):
        def missing(*args, **kw):
            raise FileNotFoundError('magick')
        original = F.subprocess.run
        F.subprocess.run = missing
        try:
            with self.assertRaises(SystemExit) as error:
                F.rasterise(self.path('fan.svg'), self.path('fan.png'))
        finally:
            F.subprocess.run = original
        self.assertIn('no está instalado', str(error.exception))

    def test_the_mobile_split_cannot_ask_for_one_png(self):
        with self.assertRaises(SystemExit) as error:
            self.run_fan('--mobile', '--generations', '9', '--png', self.path('fan.png'))
        self.assertIn('a single output SVG', str(error.exception))

    def test_a_new_cell_carries_the_amber_border_as_well_as_the_fill(self):
        news = self.path('nuevos.txt')
        with open(news, 'w', encoding='utf-8') as fh:
            fh.write('I8\n')
        self.assertEqual(self.run_fan('--new', news, '--compact'), 0)
        svg = self.svg()
        self.assertIn(F.AMBER, svg)
        self.assertRegex(svg, r'stroke="#f59e0b" stroke-width="[0-9.]+" stroke-linejoin="round"')
        # el grosor sale del anillo y nunca baja del mínimo de 6, que es lo que se ve a tamaño real
        self.assertGreaterEqual(float(re.search(r'stroke="#f59e0b" stroke-width="([0-9.]+)"', svg).group(1)), 6.0)


if __name__ == '__main__':
    unittest.main()
