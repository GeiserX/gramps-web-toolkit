import io
import gzip
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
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


def person_tree(name='zorvalo', birth=1800, death=1860, private=None, tag=None):
    """Invented person; tag puts a conflict tag on 'person', 'event' or 'ref'."""
    t = Tree()
    events = []
    for key, kind, year in (('b', 'Birth', birth), ('d', 'Death', death)):
        if year:
            t.ev(key, kind, year)
            events.append(key)
    t.person(name, events)
    p = t.T['people'][name]
    if private is not None:
        p['private'] = private
    if tag:
        t.T['tags']['t'] = {'handle': 't', 'name': 'Conflict'}
        {'person': p, 'event': t.T['events']['d'], 'ref': p['event_ref_list'][-1]}[tag]['tag_list'] = ['t']
    return t.T


BLOCKED = (dict(private=True), dict(private='no'), dict(private=0), dict(tag='person'),
           dict(tag='event'), dict(tag='ref'), dict(birth=1990, death=None), dict(birth=None, death=None))


class Eligibility(unittest.TestCase):
    def test_a_blocked_status_in_either_dump_hides_the_year_move(self):
        for blocked in BLOCKED:
            for old_side in (True, False):
                with self.subTest(blocked=blocked, old_side=old_side):
                    pair = [person_tree(), person_tree(death=1861)]
                    bad = 0 if old_side else 1
                    pair[bad] = person_tree(**dict(dict(death=1860 + bad), **blocked))
                    r = C.report(*pair)
                    self.assertEqual(r['year_moves'], [])
                    self.assertEqual(r['counts'], {k: C.counts(*pair, k) for k in R.CLASSES.values()})

    def test_a_recent_birth_then_a_death_is_not_listed(self):
        for pair in ((person_tree(birth=1990, death=None), person_tree(birth=1990, death=2020)),
                     (person_tree(birth=1990, death=2020), person_tree(birth=1990, death=None))):
            self.assertEqual(C.report(*pair)['year_moves'], [])

    def test_blocked_additions_and_removals_are_only_counted(self):
        empty = Tree().T
        for blocked in BLOCKED:
            with self.subTest(blocked=blocked):
                added = C.report(empty, person_tree(**blocked))
                self.assertEqual((added['people_added_deceased'], added['people_added_other']), ([], 1))
                removed = C.report(person_tree(**blocked), empty)
                self.assertEqual((removed['people_removed'], removed['people_removed_other']), ([], 1))

    def test_public_deceased_are_still_listed(self):
        public, empty = person_tree(private=False), Tree().T
        self.assertEqual(C.report(public, person_tree(death=1861, private=False))['year_moves'],
                         [dict(person='ZORVALO', field='Death', before=1860, after=1861)])
        self.assertEqual(C.report(empty, public)['people_added_deceased'], ['ZORVALO'])
        self.assertEqual(C.report(public, empty)['people_removed'], ['ZORVALO'])
        public['people']['zorvalo']['gramps_id'] = 'I-123'
        self.assertEqual(C.report(empty, public)['people_added_deceased'], ['I-123'])

    def test_private_vital_links_or_events_and_living_marks_hide_both_sides(self):
        public = person_tree(death=1861)
        for where, field, value in (
            ('event', 'private', True), ('ref', 'private', True),
            ('event', 'private', 'false'), ('ref', 'private', 0),
            ('person', 'living', True), ('person', 'living', 'false'),
            ('person', 'tag_list', None), ('person', 'tag_list', ['unknown-tag']),
        ):
            with self.subTest(where=where, field=field, value=value):
                marked = person_tree()
                p = marked['people']['zorvalo']
                {'person': p, 'ref': p['event_ref_list'][-1], 'event': marked['events']['d']}[where][field] = value
                for pair in ((public, marked), (marked, public)):
                    self.assertEqual(C.report(*pair)['year_moves'], [])
                self.assertEqual(C.report(Tree().T, marked)['people_added_deceased'], [])

    def test_conflicting_vital_years_hide_the_identifier(self):
        for marked in (person_tree(birth=1902, death=1860), person_tree()):
            if marked['events']['b']['date']['dateval'][2] == 1800:
                event = dict(marked['events']['d'], handle='second')
                event['date'] = dict(event['date'], dateval=[0, 0, 1863, False])
                marked['events']['second'] = event
                marked['people']['zorvalo']['event_ref_list'].append({'ref':'second','role':'Primary'})
            self.assertEqual(C.report(Tree().T, marked)['people_added_deceased'], [])

    def test_same_public_id_changed_handles_does_not_expose_the_private_side(self):
        old, new = person_tree(private=True), person_tree(name='quirell')
        new['people']['quirell']['gramps_id'] = 'ZORVALO'
        r = C.report(old, new)
        self.assertEqual((r['people_added_deceased'], r['people_added_other']), ([], 1))
        self.assertEqual((r['people_removed'], r['people_removed_other']), ([], 1))
        self.assertEqual(r['year_moves'], [])

    def test_neither_missing_id_nor_duplicate_id_falls_back_to_an_internal_handle(self):
        first = person_tree()
        first['people']['zorvalo'].pop('gramps_id')
        self.assertEqual(C.report(Tree().T, first)['people_added_deceased'], [])
        second = person_tree()
        second['people']['quirell'] = dict(second['people']['zorvalo'], handle='quirell')
        self.assertEqual(C.report(Tree().T, second)['people_added_deceased'], [])

    def test_the_command_leaks_nothing_about_a_person_turned_private(self):
        public, hidden = person_tree(), person_tree(death=1861, private=True)
        for pair in ((public, hidden), (hidden, public)):
            with tempfile.TemporaryDirectory() as d:
                paths = []
                for n, t in enumerate(pair):
                    p = Path(d) / f'{n}.json'
                    p.write_text(json.dumps({k: list(v.values()) for k, v in t.items()}))
                    paths.append(str(p))
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(R.main(['changes', *paths]), 0)
            text = (out.getvalue() + err.getvalue()).lower()
            for secret in ('zorvalo', 'invented', '1860', '1861', 'http'):
                self.assertNotIn(secret, text)
            self.assertEqual(json.loads(out.getvalue())['year_moves'], [])

    def cli_changes(self, old, new, snapshots=False):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i, rows in enumerate((old, new)):
                if snapshots:
                    shape = {k: rows[v] for k, v in R.CLASSES.items()}
                    payload = gzip.compress(json.dumps({'format': R.SNAPSHOT_FORMAT, 'objects': shape}).encode())
                else:
                    payload = json.dumps({'objects': rows}).encode()
                p = Path(d) / f'{i}.bin'
                p.write_bytes(payload)
                paths.append(str(p))
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = R.main(['changes', *paths])
            self.assertEqual(code, 0)
            self.assertEqual(err.getvalue(), '')
            return json.loads(out.getvalue()), out.getvalue()

    def test_duplicate_occupants_hide_all_ids_across_both_dump_orders_and_formats(self):
        old, new = person_tree(), person_tree(name='quirell', death=1861)
        old['people']['almarzo'] = dict(old['people']['zorvalo'], handle='almarzo', gramps_id='ALMARZO')
        new['people']['almarzo'] = dict(new['people']['quirell'], handle='almarzo', gramps_id='ALMARZO')
        new['people']['moved'] = dict(new['people']['quirell'], handle='moved', gramps_id='ZORVALO')
        # A third ID bound to the ambiguous handle in the other dump must also be held.
        new['people']['zorvalo'] = dict(new['people']['quirell'], handle='zorvalo', gramps_id='TREBINO')
        for snapshots in (False, True):
            for private_first in (False, True):
                a, b = ({k:list(v.values()) for k,v in tree.items()} for tree in (old,new))
                public = old['people']['zorvalo']
                private = dict(public, private=True, gramps_id='QUIRELL')
                previous = dict(public, handle='trebino-previous', gramps_id='TREBINO')
                a['people'] = [old['people']['almarzo'], previous] + ([private, public] if private_first else [public, private])
                for reverse in (False, True):
                    with self.subTest(snapshot=snapshots, private_first=private_first, reverse=reverse):
                        payload, text = self.cli_changes(*(b,a) if reverse else (a,b), snapshots=snapshots)
                        self.assertEqual(payload['schema_version'], 1)
                        self.assertEqual(payload['year_moves'], [dict(person='ALMARZO', field='Death',
                            before=1861 if reverse else 1860, after=1860 if reverse else 1861)])
                        self.assertEqual(payload['people_added_deceased'], [])
                        self.assertEqual(payload['people_removed'], [])
                        self.assertEqual((payload['people_added_other'], payload['people_removed_other']),
                                         (1, 2) if reverse else (2, 1))
                        self.assertNotIn('ZORVALO', text)
                        self.assertNotIn('QUIRELL', text)
                        self.assertNotIn('TREBINO', text)

    def test_duplicate_event_or_tag_cannot_unmask_a_person(self):
        for snapshots in (False, True):
            for kind in ('events', 'tags'):
                for hidden_first in (False, True):
                    with self.subTest(snapshot=snapshots, kind=kind, hidden_first=hidden_first):
                        old, new = person_tree(), person_tree(death=1861)
                        if kind == 'events':
                            clear = new['events']['d']
                            blocked = dict(clear, private=True)
                        else:
                            clear = {'handle':'t', 'name':'Verified'}
                            blocked = dict(clear, name='Conflict')
                            new['tags']['t'] = clear
                            new['people']['zorvalo']['tag_list'] = ['t']
                        a, b = ({k:list(v.values()) for k,v in tree.items()} for tree in (old,new))
                        b[kind] = [o for o in b[kind] if o['handle'] != clear['handle']]
                        b[kind] += [blocked, clear] if hidden_first else [clear, blocked]
                        for pair in ((a,b),(b,a)):
                            payload, text = self.cli_changes(*pair, snapshots=snapshots)
                            self.assertEqual(payload['year_moves'], [])
                            self.assertNotIn('ZORVALO', text)

    def test_private_handle_cannot_transfer_another_persons_public_id(self):
        for snapshots in (False, True):
            for reverse in (False, True):
                for old_id in ('QUIRELL', None):
                    with self.subTest(snapshot=snapshots, reverse=reverse, old_id=old_id):
                        old, new = person_tree(), person_tree(death=1861)
                        for view in (old,new):
                            public = view['people']['zorvalo']
                            view['people']['almarzo'] = dict(public, handle='almarzo', gramps_id='ALMARZO')
                        private_handle = dict(old['people']['zorvalo'], handle='quirell', gramps_id=old_id,
                                              private=True)
                        old['people']['quirell'] = private_handle
                        new['people']['quirell'] = dict(new['people'].pop('zorvalo'), handle='quirell')
                        # One wholly public, unrelated ID remains visible alongside the hidden conflict.
                        old['people']['brineda'] = dict(old['people']['almarzo'], handle='brineda', gramps_id='BRINEDA')
                        a, b = ({k:list(v.values()) for k,v in view.items()} for view in (old,new))
                        payload, text = self.cli_changes(*(b,a) if reverse else (a,b), snapshots=snapshots)
                        self.assertEqual(payload['year_moves'], [dict(person='ALMARZO',field='Death',
                            before=1861 if reverse else 1860, after=1860 if reverse else 1861)])
                        self.assertEqual(payload['people_added_deceased' if reverse else 'people_removed'], ['BRINEDA'])
                        self.assertEqual(payload['people_added_other' if reverse else 'people_removed_other'], 1)
                        self.assertNotIn('ZORVALO', text)
                        self.assertNotIn('QUIRELL', text)

    def test_links_through_several_changes_hold_the_entire_private_conflict(self):
        old, new = person_tree(), person_tree(death=1861)
        for view, entries in ((old,[('h1','QUIRELL',True),('h2','BRINEDA',False),('h3','ALMARZO',False)]),
                              (new,[('h1','BRINEDA',False),('h2','ALMARZO',False)])):
            for handle,key,private in entries:
                view['people'][handle] = dict(view['people']['zorvalo'],handle=handle,gramps_id=key,private=private)
        for snapshots in (False, True):
            for reverse in (False, True):
                with self.subTest(snapshots=snapshots, reverse=reverse):
                    a, b = ({k:list(v.values()) for k,v in view.items()} for view in (old,new))
                    payload, text = self.cli_changes(*(b,a) if reverse else (a,b), snapshots=snapshots)
                    self.assertEqual(payload['people_added_deceased' if reverse else 'people_removed'], [])
                    self.assertEqual(payload['people_added_other' if reverse else 'people_removed_other'], 1)
                    self.assertEqual([r['person'] for r in payload['year_moves']], ['ZORVALO'])
                    self.assertTrue(all(k not in text for k in ('QUIRELL','BRINEDA','ALMARZO')))

    def test_duplicate_json_keys_fail_without_echoing_data_or_path(self):
        payload = json.dumps({'objects': {k:list(v.values()) for k,v in person_tree(private=True).items()}})
        with tempfile.TemporaryDirectory() as d:
            good, bad = (Path(d) / name for name in ('good.json','bad-private.json'))
            good.write_text(payload)
            bad.write_text(payload.replace('"private": true', '"private": true, "private": false'))
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                self.assertEqual(R.main(['changes',str(good),str(bad)]), 2)
            self.assertEqual(out.getvalue(), '')
            self.assertNotIn('bad-private', err.getvalue())
            self.assertNotIn('ZORVALO', err.getvalue())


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
