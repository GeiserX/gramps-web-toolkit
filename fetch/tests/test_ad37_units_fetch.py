"""The AD37 view list, in the two calls the API needs, written where gwt-ad37 units reads it (invented data)."""
import json
import tempfile
import unittest
from pathlib import Path

from gwt_fetch import ad37_units as U

ARK = 'abc123xyz456'


def uuid(n):
    return f'00000000-0000-4000-8000-{n:012d}'


class Api:
    """The two shapes the archive answers, and a note of every address asked for."""

    def __init__(self, total):
        self.total, self.asked = total, []

    def __call__(self, url):
        self.asked.append(url)
        if 'start=' not in url:
            return {'counts': {'media': self.total},
                    'media': [{'uuid': uuid(n)} for n in range(min(15, self.total))]}
        start, end = (int(part.split('=')[1]) for part in url.split('?')[1].split('&') if part.startswith(('start=', 'end=')))
        return {str(n): {'uuid': uuid(n)} for n in range(start, end + 1)}


class Units(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.out = Path(self.dir.name) / 'unit'

    def test_a_unit_of_fifteen_views_is_one_call_and_one_file(self):
        api = Api(15)
        written, total = U.collect(ARK, api, self.out)
        self.assertEqual((written, total), (15, 15))
        self.assertEqual(len(api.asked), 1)
        self.assertEqual([p.name for p in sorted(self.out.iterdir())], ['base.json'])

    def test_a_longer_unit_is_completed_by_ranges_that_never_pass_the_last_view(self):
        api = Api(29)
        written, total = U.collect(ARK, api, self.out)
        self.assertEqual((written, total), (29, 29))
        self.assertEqual(api.asked[1], U.range_url(ARK, 15, 28))
        self.assertEqual([p.name for p in sorted(self.out.iterdir())], ['base.json', 'range-15-28.json'])

    def test_the_files_it_writes_are_the_ones_the_reader_reads(self):
        U.collect(ARK, Api(29), self.out)
        base = json.loads((self.out / 'base.json').read_text(encoding='utf-8'))
        rest = json.loads((self.out / 'range-15-28.json').read_text(encoding='utf-8'))
        self.assertEqual(U.total_of(base), 29)
        self.assertEqual(U.views_in(base) + U.views_in(rest), 29)

    def test_a_unit_shorter_than_the_cut_is_not_asked_for_a_range(self):
        api = Api(12)
        written, total = U.collect(ARK, api, self.out)
        self.assertEqual((written, total, len(api.asked)), (12, 12, 1))

    def test_a_count_that_is_not_a_positive_number_is_refused(self):
        for counts in ({'media': 0}, {'media': True}, {'media': '29'}, {}):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                U.total_of({'counts': counts})

    def test_a_range_that_answers_another_number_of_views_stops_the_run(self):
        class Short(Api):
            def __call__(self, url):
                answer = super().__call__(url)
                return answer if 'start=' not in url else dict(list(answer.items())[:2])
        with self.assertRaises(ValueError):
            U.collect(ARK, Short(29), self.out)

    def test_an_answer_without_counts_media_is_refused(self):
        with self.assertRaises(ValueError):
            U.collect(ARK, lambda url: {'media': []}, self.out)

    def test_a_bad_ark_is_refused_before_any_request(self):
        with self.assertRaises(ValueError):
            U.base_url('abc')
        with self.assertRaises(ValueError):
            U.range_url(ARK, 5, 4)

    def test_the_addresses_are_the_two_the_archive_answers(self):
        self.assertEqual(U.base_url(ARK), 'https://archives.touraine.fr/visualizer/api?arkName=abc123xyz456&group=0')
        self.assertEqual(U.range_url(ARK, 15, 28),
                         'https://archives.touraine.fr/visualizer/api?arkName=abc123xyz456&start=15&end=28&group=0')


if __name__ == '__main__':
    unittest.main()
