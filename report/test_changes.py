import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from test_estimated_years import Tree
import gwt_report as R
import gwt_changes as C


def tree(birth=1800, extra=False):
    """Invented: person a, deceased by a Death event, with a Birth in the given year; optional new person b."""
    t = Tree()
    t.ev('b1', 'Birth', birth, True)
    t.ev('d1', 'Death', 1860, True)
    t.person('a', ['b1', 'd1'])
    if extra:
        t.ev('d2', 'Death', 1870, True)
        t.person('n', ['d2'])
        t.person('l', [])
    return t.T


class Changes(unittest.TestCase):
    def test_a_moved_birth_year_is_listed_with_before_and_after(self):
        r = C.report(tree(1800), tree(1802))
        self.assertEqual(r['year_moves'], [dict(person='A', field='Birth', before=1800, after=1802)])
        self.assertEqual(r['counts']['events'], dict(added=0, removed=0, changed=1))

    def test_a_moved_death_year_is_listed_too(self):
        new = tree()
        new['events']['d1']['date']['dateval'][2] = 1861
        self.assertEqual(C.report(tree(), new)['year_moves'], [dict(person='A', field='Death', before=1860, after=1861)])

    def test_nothing_changed_gives_empty_lists_and_zero_counts(self):
        r = C.report(tree(), tree())
        self.assertEqual((r['year_moves'], r['people_added_deceased'], r['people_removed']), ([], [], []))
        self.assertEqual(r['counts']['people'], dict(added=0, removed=0, changed=0))

    def test_new_deceased_are_listed_and_other_new_people_only_counted(self):
        r = C.report(tree(), tree(extra=True))
        self.assertEqual((r['people_added_deceased'], r['people_added_other']), (['N'], 1))
        self.assertEqual(r['counts']['people']['added'], 2)

    def test_removed_deceased_are_listed_and_other_removed_people_only_counted(self):
        r = C.report(tree(extra=True), tree())
        self.assertEqual((r['people_removed'], r['people_removed_other'], r['counts']['people']['removed']), (['N'], 1, 2))

    def test_a_living_person_never_appears_in_the_year_moves(self):
        old, new = tree(extra=True), tree(extra=True)
        old['people']['l']['event_ref_list'] = new['people']['l']['event_ref_list'] = [{'ref': 'lb', 'role': 'Primary'}]
        old['events']['lb'] = {'handle': 'lb', 'type': 'Birth', 'date': {'calendar': 0, 'modifier': 0, 'dateval': [1, 1, 1990, False]}}
        new['events']['lb'] = {'handle': 'lb', 'type': 'Birth', 'date': {'calendar': 0, 'modifier': 0, 'dateval': [1, 1, 1991, False]}}
        self.assertEqual(C.report(old, new)['year_moves'], [])

    def test_the_command_prints_json_and_never_a_name(self):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for n, t in enumerate((tree(1800), tree(1802, True))):
                p = Path(d) / f'{n}.json'
                p.write_text(json.dumps({k: list(v.values()) for k, v in t.items() if not k.startswith('_')}))
                paths.append(str(p))
            out = io.StringIO()
            with redirect_stdout(out):
                code = R.main(['changes', *paths])
            self.assertEqual(code, 0)
            self.assertNotIn('Invented', out.getvalue())
            self.assertEqual(json.loads(out.getvalue())['people_added_deceased'], ['N'])


if __name__ == '__main__':
    unittest.main()
