"""gwt-fan: qualified dates, private table, state summary, tips, dump mark. Every name is invented."""
import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout

import gwt_fan as F
import gwt_siblings as sib
from test_gwt_fan import Base, build

try:
    from PIL import Image
except ImportError:
    Image = None


def dated(modifier=0, quality=0, data=None):
    """The invented tree with I4's birth carrying a modifier and a quality."""
    data = data or build()
    for event in data['objects']['events']:
        if event['handle'] == 'BI4':
            event['date'].update(modifier=modifier, quality=quality)
    return data


class Batch(Base):
    def setUp(self):
        super().setUp()
        F.LOOK.update(no_ids=False, private=False, title=None, outer_from=None)
        self.addCleanup(F.LOOK.update, private=False)

    def quiet(self, *extra, data=None, out='fan.svg'):
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = self.run_fan(*extra, data=data, out=out)
        return code, err.getvalue()

    def rows(self, name):
        with open(self.path(name), encoding='utf-8') as fh:
            return {r.split('\t')[0]: r.split('\t') for r in fh.read().splitlines()}

    def states(self, text):
        with open(self.path('e.tsv'), 'w', encoding='utf-8') as fh:
            fh.write(text)
        return self.path('e.tsv')

    def test_a_modifier_or_quality_is_written_and_is_not_documented(self):
        for modifier, quality, text in ((1, 0, 'antes de 1790'), (2, 0, 'después de 1790'), (3, 0, 'hacia 1790'),
                                        (0, 1, 'est. 1790'), (3, 2, 'calc. hacia 1790')):
            self.quiet('--table', self.path('t.tsv'), data=dated(modifier, quality))
            self.assertEqual(self.rows('t.tsv')['4'][3:5], [text + '-1860', 'estimado'])
        self.quiet('--table', self.path('t.tsv'))
        self.assertEqual(self.rows('t.tsv')['4'][3:5], ['1790-1860', 'consta'])

    def test_the_table_follows_private(self):
        self.quiet('--table', self.path('t.tsv'), '--private')
        self.assertEqual(self.rows('t.tsv')['5'][2:5], ['Mara Vinol', '', 'vivo'])
        self.quiet('--table', self.path('t.tsv'))
        self.assertEqual(self.rows('t.tsv')['5'][2], '')

    def test_states_end_with_one_summary(self):
        path = self.states('sosa\testado\n9\tHIPOTESIS\n4\tGUARDADA\n8\tGUARDADA\n99\tPEDIDA\n\tPEDIDA\n')
        code, err = self.quiet('--states', path)
        self.assertEqual(code, 0)
        self.assertIn('--states: 2 painted, 3 not painted', err)   # Sosa 9 is the empty slot above a tip with one parent
        for line in ("Sosa 4: has parents", "Sosa 99: is not in the chart", "'': names no Sosa number"):
            self.assertIn(line, err)

    def test_a_dump_without_a_date_takes_the_file_date_or_the_given_one(self):
        data = build()
        del data['dumped_at']
        self.quiet(data=data)
        self.assertIn('(fecha del fichero)', self.svg())
        self.quiet('--dumped-at', '2026-01-02', data=data)
        self.assertIn('Volcado: 2026-01-02.', self.svg())
        self.assertEqual(self.quiet('--dumped-at', 'ayer')[0], 2)

    def test_the_mark_is_on_image_and_table_and_an_older_fan_is_warned_about(self):
        self.quiet('--table', self.path('t.tsv'))
        mark = F.marks_in(self.path('fan.svg'))
        self.assertEqual(len(mark), 1)
        self.assertEqual(F.marks_in(self.path('t.tsv')), mark)
        os.rename(self.path('fan.svg'), self.path('old.svg'))
        self.assertNotIn('other data', self.quiet('--against', self.path('old.svg'))[1])
        self.assertIn('other data', self.quiet('--against', self.path('old.svg'), data=dated(3))[1])

    def test_tips_cross_the_table_with_the_dump(self):
        path = self.states('sosa\testado\tpersona\n8\tGUARDADA\tAldo Tolle\n4\tPEDIDA\tLeon Soler\n')
        self.quiet('--states', path, '--tips', self.path('p.tsv'))
        rows = self.rows('p.tsv')
        self.assertEqual(rows['8'][3:7], ['ninguno', 'GUARDADA', 'Aldo Tolle', ''])
        self.assertEqual(rows['4'][3], 'falta la madre')
        self.assertIn('la persona no coincide', rows['4'][6])
        self.assertIn('Sosa 6', rows['4'][6])

    def test_a_partial_dump_is_refused(self):
        data = build()
        data['partial'] = {'only': ['I1']}
        code, err = self.quiet(data=data)
        self.assertEqual(code, 2)
        self.assertIn('partial dump', err)

    @unittest.skipUnless(Image, 'needs Pillow')
    def test_a_cropped_png_is_refused(self):
        with open(self.path('s.svg'), 'w') as fh:
            fh.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 396 515"/>')
        Image.new('RGB', (370, 390)).save(self.path('crop.png'))
        with self.assertRaises(SystemExit):
            F.check_size(self.path('s.svg'), self.path('crop.png'))
        Image.new('RGB', (792, 1030)).save(self.path('ok.png'))
        F.check_size(self.path('s.svg'), self.path('ok.png'))


if __name__ == '__main__':
    unittest.main()
