"""Every view of an AD37 unit: the whole-list answer is cut at fifteen, so the ranges complete it (invented data)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_ad37 as A

ARK = 'abc123xyz456'


def uuid(n):
    return f'00000000-0000-4000-8000-{n:012d}'


def whole(count, shown=15):
    """The answer to the call without start or end: the true count, and the array the API cuts at fifteen."""
    return {'counts': {'media': count}, 'media': [{'uuid': uuid(n)} for n in range(1, min(shown, count) + 1)]}


def ranges(first, last):
    """A range answer: a flat object keyed by the index of each view."""
    return {str(n): {'uuid': uuid(n), 'url': f'https://archives.touraine.fr/iiif/{uuid(n)}/full/full/0/default.jpg'}
            for n in range(first, last + 1)}


class Units(unittest.TestCase):
    def run_units(self, base, *rest):
        folder = tempfile.mkdtemp()
        paths = []
        for name, doc in [('base.json', base)] + [(f'r{i}.json', doc) for i, doc in enumerate(rest, 1)]:
            path = os.path.join(folder, name)
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh)
            paths.append(path)
        argv = ['units', '--base', paths[0]]
        for path in paths[1:]:
            argv += ['--rest', path]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = A.main(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_the_whole_list_answer_alone_is_short_and_says_so(self):
        code, out, err = self.run_units(whole(29))
        self.assertEqual(code, 1)
        self.assertEqual(len(out.strip().splitlines()), 15)
        self.assertIn('14 view(s) missing', err)
        self.assertIn('15 of 29', err)

    def test_the_ranges_complete_the_unit_in_index_order(self):
        code, out, err = self.run_units(whole(29), ranges(16, 29))
        self.assertEqual(code, 0, err)
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 29)
        self.assertEqual([line.split('\t')[0] for line in lines], [str(n) for n in range(1, 30)])
        self.assertEqual(lines[-1].split('\t')[1], uuid(29))

    def test_every_view_carries_the_native_image_address(self):
        code, out, _ = self.run_units(whole(2))
        self.assertEqual(code, 0)
        self.assertEqual(out.strip().splitlines()[0].split('\t')[2],
                         f'https://archives.touraine.fr/images/{uuid(1)}.jpg')

    def test_a_view_repeated_between_the_answers_is_listed_once_and_the_count_stays_honest(self):
        code, out, err = self.run_units(whole(16), ranges(15, 16))  # the range repeats view 15
        self.assertEqual(code, 0, err)
        self.assertEqual(len(out.strip().splitlines()), 16)

    def test_a_range_answer_that_is_not_keyed_by_index_is_refused(self):
        code, _, err = self.run_units(whole(29), {'media': []})
        self.assertEqual(code, 2)
        self.assertIn('no indexed views', err)

    def test_an_answer_without_counts_media_is_refused(self):
        code, _, err = self.run_units({'media': [{'uuid': uuid(1)}]})
        self.assertEqual(code, 2)
        self.assertIn('counts.media', err)

    def test_the_whole_list_address_is_the_one_without_a_range(self):
        self.assertEqual(A.list_url(ARK), 'https://archives.touraine.fr/visualizer/api?arkName=abc123xyz456&group=0')
        self.assertEqual(A.list_url(ARK, 400),
                         'https://archives.touraine.fr/visualizer/api?arkName=abc123xyz456&start=0&end=400&group=0')
        self.assertEqual(A.range_url(ARK, 15, 28),
                         'https://archives.touraine.fr/visualizer/api?arkName=abc123xyz456&start=15&end=28&group=0')
        with self.assertRaises(ValueError):
            A.range_url(ARK, 5, 4)


if __name__ == '__main__':
    unittest.main()
