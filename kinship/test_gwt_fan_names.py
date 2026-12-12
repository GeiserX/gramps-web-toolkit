"""gwt-fan: what a cell writes (id in the first rings, name from ring 4, no Sosa number) on an invented tree."""
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fan as F

SURNAMES = ['Quarvan', 'Delmor', 'Ostrel', 'Brenta', 'Fiveo', 'Lumara', 'Tenvik', 'Harlo']


def line(n, born_first=1950, step=30, events=None, private=()):
    """A single line of fathers, n people deep: I1 is the child of I2, who is the child of I3, and so on.
    `events` maps an index to False to give that person no events at all."""
    objs, evs, fams = [], [], []
    for i in range(1, n + 1):
        b = born_first - step * (i - 1)
        refs = []
        if not events or events.get(i, True):
            evs += [{'handle': f'B{i}', 'type': 'Birth', 'date': {'dateval': [0, 0, b, False]}},
                    {'handle': f'D{i}', 'type': 'Death', 'date': {'dateval': [0, 0, b + 60, False]}}]
            refs = [{'ref': f'B{i}'}, {'ref': f'D{i}'}]
        person = {'handle': f'I{i}', 'gramps_id': f'I{i}', 'primary_name': {'first_name': f'Pol{i}', 'surname_list': [{'surname': SURNAMES[i % 8]}]},
                  'parent_family_list': [f'f{i}'] if i < n else [], 'family_list': [], 'event_ref_list': refs}
        if i in private:
            person['private'] = True
        objs.append(person)
        if i < n:
            fams.append({'handle': f'f{i}', 'father_handle': f'I{i + 1}', 'mother_handle': None, 'child_ref_list': []})
    return {'dumped_at': '2026-03-05T08:00:00+0000', 'objects': {'people': objs, 'events': evs, 'families': fams, 'places': []}}


class Names(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def run_fan(self, data, *extra):
        dump = os.path.join(self.dir.name, 'd.json')
        with open(dump, 'w') as fh:
            json.dump(data, fh)
        out = os.path.join(self.dir.name, 'fan.svg')
        code = F.main(['--dump', dump, '--root', 'I1', '--out', out, '--table', os.path.join(self.dir.name, 't.tsv'), *extra])
        with open(out, encoding='utf-8') as fh:
            svg = fh.read() if code == 0 else ''
        with open(os.path.join(self.dir.name, 't.tsv'), encoding='utf-8') as fh:
            rows = {r.split('\t')[0]: r.rstrip('\n').split('\t') for r in fh} if code == 0 else {}
        return code, svg, rows

    def labels(self, svg):
        return [re.findall(r'<tspan[^>]*>([^<]*)</tspan>', t) for t in re.findall(r'<text transform[^>]*>(.*?)</text>', svg)]

    def test_no_cell_carries_a_sosa_number(self):
        code, svg, _ = self.run_fan(line(6, 1850))
        self.assertEqual(code, 0)
        for parts in self.labels(svg):
            self.assertNotIn(parts[0], {str(n) for n in range(1, 200)})
        self.assertIn('<title>Sosa 4</title>', svg)

    def test_the_first_three_rings_show_the_id_and_the_outer_ones_only_the_name(self):
        _, svg, _ = self.run_fan(line(6, 1850))
        shown = [parts for parts in self.labels(svg) if parts]
        with_id = [p for p in shown if re.fullmatch(r'I\d+', p[0])]
        self.assertEqual(sorted(p[0] for p in with_id if len(p) > 1), ['I2', 'I3', 'I4'])
        self.assertTrue(all(len(p) == 2 and not re.fullmatch(r'I\d+', p[0]) for p in shown if p not in with_id))
        self.assertEqual(len(shown), 5)

    def test_the_centre_shows_the_root_id_then_the_name(self):
        _, svg, _ = self.run_fan(line(3, 1850))
        centre = [p for p in re.findall(r'<text text-anchor[^>]*>(.*?)</text>', svg)][0]
        self.assertEqual(re.findall(r'<tspan[^>]*>([^<]*)</tspan>', centre)[:2], ['I1', 'Pol1 ' + SURNAMES[1]])

    def test_a_person_with_no_events_is_named_from_ring_4_when_the_line_below_was_born_before_1900(self):
        data = line(7, 1850, events={6: False})
        code, svg, rows = self.run_fan(data)
        self.assertEqual(code, 0)
        self.assertEqual(rows['32'][2:], ['Pol6 ' + SURNAMES[6], '', 'sin fechas'])
        self.assertEqual(rows['64'][4], 'consta')
        _, svg, rows = self.run_fan(data, '--names-from', '5')
        self.assertEqual(rows['32'][2:], ['Pol6 ' + SURNAMES[6], '', 'sin fechas'])
        _, svg, rows = self.run_fan(data, '--names-from', '6')
        self.assertEqual(rows['32'][2:], ['', '', 'vivo'])

    def test_a_person_with_no_events_stays_an_id_in_the_rings_before_names_from(self):
        _, _, rows = self.run_fan(line(7, 1850, events={3: False}))
        self.assertEqual(rows['4'][2:], ['', '', 'vivo'])
        _, _, rows = self.run_fan(line(7, 1850, events={3: False}), '--names-from', '2')
        self.assertEqual(rows['4'][4], 'sin fechas')

    def test_nobody_is_named_when_the_line_below_has_no_birth_before_1900(self):
        data = line(7, 1950, step=10, events={5: False})
        _, svg, rows = self.run_fan(data)
        self.assertEqual(rows['16'][2:], ['', '', 'vivo'])
        self.assertIn('>I5<', svg)
        data = line(7, 1950, step=10, events={4: False, 5: False})
        _, _, rows = self.run_fan(data)
        self.assertEqual(rows['16'][4], 'vivo')
        self.assertEqual(rows['8'][4], 'vivo')

    def test_a_born_1900_boundary_decides_with_the_line_below(self):
        _, _, rows = self.run_fan(line(7, 1900 + 30 * 3, events={5: False}))
        self.assertEqual(rows['16'][4], 'vivo')
        _, _, rows = self.run_fan(line(7, 1899 + 30 * 3, events={5: False}))
        self.assertEqual(rows['16'][4], 'sin fechas')

    def test_a_birth_range_reaching_1900_does_not_unlock_a_name(self):
        data = line(7, 1850, events={5: False})
        birth = next(e for e in data['objects']['events'] if e['handle'] == 'B4')
        birth['date'] = {'modifier': 4, 'dateval': [0, 0, 1890, False, 0, 0, 1900, False]}
        _, svg, rows = self.run_fan(data)
        self.assertNotIn('Pol5', svg)
        self.assertEqual(rows['16'][4], 'vivo')

    def test_the_nearest_dated_person_below_decides_even_across_undated_ones(self):
        _, _, rows = self.run_fan(line(8, 1850, events={5: False, 6: False}))
        self.assertEqual(rows['16'][4], 'sin fechas')
        self.assertEqual(rows['32'][4], 'sin fechas')

    def test_a_person_with_events_keeps_the_rule_of_the_tree(self):
        _, _, rows = self.run_fan(line(7, 1850, private=(5,)))
        self.assertEqual(rows['16'][4], 'consta')
        data = line(7, 1850)
        data['objects']['events'] = [e for e in data['objects']['events'] if e['handle'] not in ('D5', 'B5')]
        data['objects']['people'][4]['private'] = True
        data['objects']['people'][4]['event_ref_list'] = [{'ref': 'Dgone'}]
        _, _, rows = self.run_fan(data)
        self.assertEqual(rows['16'][4], 'vivo')

    def test_a_private_person_with_no_events_is_never_named(self):
        data = line(7, 1850, events={5: False}, private=(5,))
        code, svg, rows = self.run_fan(data)
        self.assertEqual(rows['16'][4], 'vivo')
        self.assertEqual(rows['16'][2:4], ['', ''])
        self.assertNotIn('Pol5', svg)
        _, _, rows = self.run_fan(line(7, 1850, events={5: False}, private=(4,)))
        self.assertEqual(rows['16'][4], 'sin fechas')

    def test_ring_4_is_named_by_default_and_a_living_cell_shows_its_id_once(self):
        code, svg, rows = self.run_fan(line(7, 1850, events={5: False}))
        self.assertEqual(rows['16'][4], 'sin fechas')
        _, svg, rows = self.run_fan(line(7, 1850, events={3: False}))
        self.assertEqual(svg.count('>I3<'), 1)
        self.assertEqual(rows['4'][2:], ['', '', 'vivo'])

    def test_only_the_root_dated_still_names_the_rings_above(self):
        _, _, rows = self.run_fan(line(7, 1850, events={2: False, 3: False, 4: False, 5: False}))
        self.assertEqual(rows['16'][4], 'sin fechas')

    def test_nobody_dated_on_the_line_names_nobody(self):
        _, svg, rows = self.run_fan(line(7, 1850, events={i: False for i in range(1, 6)}))
        self.assertEqual(rows['16'][4], 'vivo')
        self.assertEqual(svg.count('>I1<'), 1)

    def test_the_image_follows_names_from_and_so_does_a_phone_quarter(self):
        data = line(8, 1850, events={6: False})
        for extra, named in (((), True), (('--names-from', '99'), False)):
            _, svg, _ = self.run_fan(data, *extra)
            self.assertEqual('Pol6 ' in svg, named)
            self.run_fan(data, '--mobile', '--generations', '8', *extra)
            with open(os.path.join(self.dir.name, 'fan-1.svg'), encoding='utf-8') as fh:
                self.assertEqual('Pol6 ' in fh.read(), named)

    def test_the_legend_no_longer_explains_sosa_numbers(self):
        _, svg, _ = self.run_fan(line(3, 1850))
        self.assertIn('Hasta la generacion 3', svg)
        self.assertNotIn('numero Sosa', svg)

    def test_names_from_1_is_accepted(self):
        self.assertEqual(self.run_fan(line(3, 1850), '--names-from', '1')[0], 0)

    def test_a_bad_names_from_is_refused(self):
        dump = os.path.join(self.dir.name, 'd.json')
        with open(dump, 'w') as fh:
            json.dump(line(3), fh)
        out = os.path.join(self.dir.name, 'fan.svg')
        self.assertEqual(F.main(['--dump', dump, '--root', 'I1', '--out', out, '--names-from', '0']), 2)
        self.assertFalse(os.path.exists(out))


if __name__ == '__main__':
    unittest.main()
