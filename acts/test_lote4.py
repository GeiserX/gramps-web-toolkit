import unittest

import gwt_acts as A


class LinePx(unittest.TestCase):
    def problems(self, floor, **card):
        return A.line_problems(lambda k: card.get(k, ''), floor)

    def test_off_by_default(self):
        self.assertEqual(self.problems(0, state='verificado-zoom'), [])

    def test_below_the_floor_or_unstated_is_rejected(self):
        self.assertIn('below', self.problems(30, state='verificado-zoom', line_px='12')[0])
        self.assertIn('needs line_px', self.problems(30, state='verificado-zoom')[0])

    def test_at_the_floor_or_doubtful_passes(self):
        self.assertEqual(self.problems(30, state='verificado-zoom', line_px='30'), [])
        self.assertEqual(self.problems(30, state='dudoso'), [])

    def test_check_applies_it(self):
        card = dict(card='1', state='verificado-zoom', zoom='z', line_px='12', cote='DEMO-1/1', ark='a', url='u',
                    filiation='f', date_iso='1800')
        rejected = lambda **kw: str(A.check([card], **kw))
        self.assertNotIn('line_px', rejected())
        self.assertIn('line_px', rejected(min_line_px=30))


if __name__ == '__main__':
    unittest.main()
