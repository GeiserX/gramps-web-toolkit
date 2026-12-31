import contextlib
import io
import os
import xml.etree.ElementTree as ET

from test_gwt_fan import Base, chain


class CompactFan(Base):
    def test_the_caption_counts_people_when_a_person_holds_two_cells(self):
        head, _ = self.caption({2: 'h1', 3: 'h2', 4: 'h3', 5: 'h3'}, {2, 4, 5})
        self.assertIn('2 nuevos (3 casillas) · 2 generaciones', head)

    def test_the_caption_keeps_the_short_form_when_every_cell_is_a_person(self):
        head, _ = self.caption({2: 'h1', 3: 'h2'}, {2, 3})
        self.assertIn('2 nuevos · generación 2', head)

    def caption(self, sosa, new):
        import gwt_fan as F
        return F.compact_legend(sosa, new, 3, 'dark', 1080, 0)

    def test_compact_keeps_20_rings_one_image_and_escapes_owner_supplied_label(self):
        path = self.path('new.txt')
        with open(path, 'w') as stream:
            stream.write('I13\n')
        self.assertEqual(self.run_fan('--compact', '--generations', '20', '--new', path,
                                      '--root-label', 'Root <&> Label', data=chain(21)), 0)
        svg = self.svg()
        xml = ET.fromstring(svg)
        self.assertEqual(xml.get('viewBox'), '0 0 1080 1170')
        self.assertFalse(os.path.exists(self.path('fan-1.svg')))
        self.assertIn('Sosa 1048576', svg)
        self.assertIn('Root &lt;&amp;&gt;', svg)
        self.assertIn('1 nuevo · generación 13', svg)
        self.assertIn('fill="#f59e0b"', svg)

    def test_private_root_does_not_gain_a_name_implicitly(self):
        from test_gwt_fan import build
        d = build()
        root = d['objects']['people'][0]
        root.update(private=True, event_ref_list=[])
        self.assertEqual(self.run_fan('--compact', data=d), 0)
        self.assertNotIn('Ines', self.svg())

    def test_cannot_combine_layouts_or_apply_label_to_legacy_layout(self):
        for options in (('--compact', '--mobile'),):
            with self.assertRaises(SystemExit) as outcome, contextlib.redirect_stderr(io.StringIO()):
                self.run_fan(*options)
            self.assertEqual(outcome.exception.code, 2)

    def test_nearby_markers_share_a_number_and_keep_separate_zones(self):
        from gwt_fan import compact_markers
        points = [(100, 100), (102, 102), (105, 102), (400, 400), (415, 415), (720, 720)]
        marks = compact_markers(points, 540, 540, '#14171f')
        self.assertEqual(len(marks), 3)
        self.assertIn('data-count="3"', marks[0])
        self.assertIn('data-count="2"', marks[1])
        self.assertIn('<path', marks[0])
        self.assertNotIn('new-callout', marks[2])

    def test_requested_empty_outer_rings_and_grouped_mark_are_kept(self):
        d = chain(15)
        people = d['objects']['people']
        families = d['objects']['families']
        # At depth 11 the four adjacent positions 2048..2051 are real entries.
        family = next(row for row in families if row['handle'] == 'f10')
        family['mother_handle'] = 'PX1'
        family = next(row for row in families if row['handle'] == 'f11')
        family['mother_handle'] = 'PX2'
        people.extend({'handle': pid, 'gramps_id': pid, 'parent_family_list': parents}
                      for pid, parents in [('PX1', ['fx']), ('PX2', []), ('PX3', []), ('PX4', [])])
        families.append({'handle': 'fx', 'father_handle': 'PX3', 'mother_handle': 'PX4'})
        new = self.path('new.txt')
        with open(new, 'w') as stream:
            stream.write('2048\n2049\n2050\n2051\n')
        self.assertEqual(self.run_fan('--compact', '--generations', '20', '--new', new, data=d), 0)
        svg = self.svg()
        ns = '{http://www.w3.org/2000/svg}'
        xml = ET.fromstring(svg)
        self.assertEqual(xml.get('viewBox'), '0 0 1080 1199')
        guides = xml.findall(f'.//{ns}circle[@class="empty-ring"]')
        self.assertEqual(len(guides), 6)
        self.assertEqual(guides[-1].get('r'), '528.00')
        self.assertNotIn('Sosa 65536', svg)
        self.assertIn('6 anillos sin datos', svg)
        self.assertIn('4 nuevos · generación 12', svg)
        self.assertEqual(svg.count('data-count="4"'), 1)
        titles = {path.findtext(f'{ns}title'): path.get('fill') for path in xml.iter(f'{ns}path')}
        for n in range(2048, 2052):
            self.assertEqual(titles[f'Sosa {n}'], '#f59e0b')

    def test_explicit_label_rejects_blank_and_long_but_permits_exact_bound(self):
        for text in (' \t ', 'Z' * 61):
            with self.assertRaises(SystemExit) as outcome, contextlib.redirect_stderr(io.StringIO()):
                self.run_fan('--compact', '--root-label', text)
            self.assertEqual(outcome.exception.code, 2)
        self.assertEqual(self.run_fan('--compact', '--root-label', 'Z' * 60), 0)
        self.assertIn('Z' * 60, self.svg())

    def test_compact_only_thins_borders_of_narrow_cells(self):
        ns = '{http://www.w3.org/2000/svg}'
        for compact in (True, False):
            opts = ('--compact',) if compact else ()
            self.assertEqual(self.run_fan(*opts, '--generations', '17', data=chain(18)), 0)
            svg = ET.fromstring(self.svg())
            paths = {p.findtext(ns + 'title'): p for p in svg.iter(ns + 'path')}
            self.assertEqual(paths['Sosa 2'].get('stroke-width'), '1.5')
            narrow = paths['Sosa 131072']
            self.assertEqual(narrow.get('stroke-width'), None if compact else '1.5')
            if compact:
                self.assertEqual(narrow.get('stroke'), 'none')

    def test_compact_auto_does_not_force_maximum_rings_on_short_tree(self):
        ns = '{http://www.w3.org/2000/svg}'
        self.assertEqual(self.run_fan('--compact', '--auto', data=chain(3)), 0)
        svg = ET.fromstring(self.svg())
        self.assertEqual(len(svg.findall(f'.//{ns}circle[@class="empty-ring"]')), 1)
