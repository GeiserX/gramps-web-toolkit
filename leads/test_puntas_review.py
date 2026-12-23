"""Artificial family graph; no real people, IDs, dates or cited bodies."""
import contextlib
import copy
import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest

import gwt_leads as L


def tree():
    ids = {'root': 900, 'ancestor': 901, 'child': 902, 'grandchild': 903, 'great': 904,
           'outside': 905, 'unrelated': 906, 'secured': 907}
    people = {h: {'handle': h, 'gramps_id': f'I{n}', 'family_list': [], 'parent_family_list': [],
                  'event_ref_list': [{'ref': f'ev-{h}', 'role': 'Primary'}]} for h, n in ids.items()}
    events = {f'ev-{h}': {'handle': f'ev-{h}', 'type': 'Birth', 'date': {'year': 1800},
                           'citation_list': [f'synthetic-cite-{h}']} for h in ids}
    citations = {f'synthetic-cite-{h}': {'handle': f'synthetic-cite-{h}', 'gramps_id': f'C{n}',
                                           'source_handle': 'source-example'} for h, n in ids.items()}
    sources = {'source-example': {'handle': 'source-example', 'gramps_id': 'S900'}}
    T = {'people': people, 'families': {}, 'events': events, 'places': {}, 'citations': citations, 'sources': sources}
    family(T, 'f-root', 'root', father='ancestor')
    family(T, 'f-child', 'child', father='ancestor')
    family(T, 'f-grandchild', 'grandchild', mother='child')
    family(T, 'f-great', 'great', father='grandchild')
    family(T, 'f-outside', 'outside', mother='unrelated')
    family(T, 'f-secured', 'secured', mother='ancestor')
    return T


def family(T, fh, child, father=None, mother=None):
    f = {'handle': fh, 'father_handle': father, 'mother_handle': mother,
         'child_ref_list': [{'ref': child, 'frel': 'Birth', 'mrel': 'Birth'}]}
    T['families'][fh] = f
    T['people'][child]['parent_family_list'].append(fh)
    for h in (father, mother):
        if h:
            T['people'][h]['family_list'].append(fh)
    return f


def scope(*excluded):
    return {f'I{i}': 'reserved' if i in excluded else 'eligible' for i in range(900, 908)}


def report(T, entries=None):
    return L.puntas_review(T, 'I900', scope(907) if entries is None else entries, 1900)


def indexed(T, entries=None):
    return {row['person']: row for row in report(T, entries)['rows']}


class PuntasReview(unittest.TestCase):
    def test_two_generations_nearest_direct_first_and_no_side_tree(self):
        T = tree()
        before = copy.deepcopy(T)
        r = report(T)
        self.assertEqual(r['mode'], 'review-only')
        self.assertEqual([x['person'] for x in r['rows']], ['I902', 'I903'])
        self.assertEqual([x['distance'] for x in r['rows']], [1, 2])
        self.assertEqual([x['missing_slot'] for x in r['rows']], ['mother', 'father'])
        self.assertTrue(all(x['reason'] == 'single-recorded-birth-parent' for x in r['rows']))
        self.assertEqual(T, before)

    def test_reserved_protected_and_unlisted_do_not_leave_the_queue(self):
        self.assertEqual(indexed(tree(), {'I902': 'reserved', 'I903': 'protected'}), {})
        self.assertNotIn('I907', indexed(tree(), {'I902': 'eligible', 'I903': 'eligible'}))

    def test_one_sided_family_does_not_extend_the_direct_path(self):
        T = tree()
        T['families']['f-root']['child_ref_list'].clear()
        self.assertEqual(indexed(T), {})

    def test_one_sided_candidate_and_missing_parent_backlink_are_held(self):
        T = tree()
        T['people']['child']['parent_family_list'].clear()
        self.assertEqual(indexed(T), {})
        T = tree()
        T['people']['ancestor']['family_list'].remove('f-child')
        self.assertEqual(indexed(T), {})

    def test_no_second_parent_is_not_dangling_id_or_nonbirth_or_unknown_relation(self):
        for role in ('Unknown', 'Adopted', '', {'string': 'Foster'}):
            with self.subTest(role=role):
                T = tree()
                T['families']['f-child']['child_ref_list'][0]['frel'] = role
                self.assertEqual(indexed(T), {})
        T = tree()
        T['families']['f-child']['mother_handle'] = 'missing-parent-record'
        self.assertNotIn('I902', indexed(T))

    def test_second_family_or_two_parents_do_not_look_like_missing_one_slot(self):
        T = tree()
        family(T, 'competitor', 'child', mother='outside')
        self.assertNotIn('I902', indexed(T))
        T = tree()
        T['people']['unrelated']['family_list'].append('f-child')
        T['families']['f-child']['mother_handle'] = 'unrelated'
        self.assertNotIn('I902', indexed(T))

    def test_candidate_only_gets_visible_own_birth_or_baptism_link_as_a_cue(self):
        T = tree()
        self.assertEqual(indexed(T)['I902']['next'], 'review-own-cited-act')
        T['people']['child']['event_ref_list'][0]['role'] = 'Witness'
        T['events']['ev-child']['private'] = True
        T['people']['child']['event_ref_list'].append({'ref': 'ev-root', 'role': 'Witness'})
        self.assertNotIn('I902', indexed(T))
        T['people']['child']['event_ref_list'][0]['role'] = 'Primary'
        T['events']['ev-child']['private'] = False
        T['events']['ev-child']['citation_list'] = []
        self.assertEqual(indexed(T)['I902']['next'], 'own-citation-not-verified')

    def test_public_citation_cue_requires_visible_resolved_citation_and_source(self):
        for mode in ('private', 'malformed', 'dangling', 'duplicates', 'private-source', 'missing-source'):
            with self.subTest(mode=mode):
                T = tree()
                h = 'synthetic-cite-child'
                if mode == 'dangling':
                    T['citations'].pop(h)
                elif mode == 'duplicates':
                    T['citations']['duplicate'] = dict(T['citations'][h], handle='duplicate')
                elif mode == 'private':
                    T['citations'][h]['private'] = True
                elif mode == 'malformed':
                    T['citations'][h]['private'] = 0
                elif mode == 'private-source':
                    T['sources']['source-example']['private'] = True
                elif mode == 'missing-source':
                    T['sources'].clear()
                self.assertEqual(indexed(T)['I902']['next'], 'own-citation-not-verified')

    def test_citation_id_collisions_count_before_handle_filter_in_both_formats(self):
        snapshot_names = {v: k for k, v in L.SNAPSHOT_KEYS.items()}
        for bucket, gid, prefix in (('citations', 'C902', 'C'), ('sources', 'S900', 'S')):
            for shape in ('same-id', 'different-id', 'invalid-handle', 'clean-duplicate-handle-control'):
                for reversed_rows in (False, True):
                    for native in (False, True):
                        with self.subTest(bucket=bucket, shape=shape, reversed=reversed_rows, native=native):
                            dump = {k: list(v.values()) for k, v in tree().items()}
                            if shape == 'invalid-handle':
                                extra = [{'handle': [], 'gramps_id': gid}]
                            else:
                                first_id = prefix + '980' if shape == 'clean-duplicate-handle-control' else gid
                                second_id = first_id if shape == 'same-id' else prefix + '981'
                                extra = [{'handle': 'same-ambiguous-handle', 'gramps_id': new_id, 'private': True}
                                         for new_id in (first_id, second_id)]
                            dump[bucket].extend(extra)
                            if reversed_rows:
                                dump[bucket].reverse()
                            if native:
                                dump = {'format': L.SNAPSHOT_FORMAT,
                                        'objects': {snapshot_names[k]: v for k, v in dump.items()}}
                            with tempfile.TemporaryDirectory() as tmp:
                                path = Path(tmp, 'dump.json')
                                path.write_text(json.dumps(dump), encoding='utf-8')
                                rows = indexed(L.load(path, unique_handles=True))
                            expected = ('review-own-cited-act' if shape == 'clean-duplicate-handle-control'
                                        else 'own-citation-not-verified')
                            self.assertEqual(rows['I902']['next'], expected)

    def test_parent_reciprocal_membership_requires_a_list_with_one_matching_handle(self):
        for backlink in (None, False, 1, {'f-grandchild': True}, 'f-grandchild',
                         ['f-grandchild', 'f-grandchild'], ['f-grandchild', 1]):
            with self.subTest(backlink=backlink):
                T = tree()
                T['people']['child']['family_list'] = backlink
                rows = indexed(T)
                self.assertIn('I902', rows)
                self.assertNotIn('I903', rows)

    def test_private_candidate_family_or_related_anchor_do_not_leak(self):
        for target in ('person', 'family', 'anchor'):
            T = tree()
            if target == 'person':
                T['people']['child']['private'] = True
            elif target == 'family':
                T['families']['f-child']['private'] = True
            else:
                T['people']['ancestor']['private'] = True
            self.assertNotIn('I902', indexed(T))

    def test_private_root_is_structural_only_and_cli_never_echoes_its_identity(self):
        T = tree()
        T['people']['root'].update(private=True, primary_name={'first_name': 'SYNTHETIC-HIDDEN-ROOT'},
                                   note_list=['SYNTHETIC-HIDDEN-NOTE'], event_ref_list=['SYNTHETIC-HIDDEN-VITAL'])
        T['events']['ev-root'].update(private=True, description='SYNTHETIC-HIDDEN-BODY')
        names = {v: k for k, v in L.SNAPSHOT_KEYS.items()}
        with tempfile.TemporaryDirectory() as tmp:
            dump_path, scope_path = Path(tmp, 'input.json'), Path(tmp, 'scope.json')
            scope_path.write_text(json.dumps({'schema_version': 1, 'people': [
                {'person': gid, 'status': state} for gid, state in scope(907).items()]}), encoding='utf-8')
            for native in (False, True):
                with self.subTest(native=native):
                    dump = {k: list(v.values()) for k, v in T.items()}
                    if native:
                        dump = {'format': L.SNAPSHOT_FORMAT, 'objects': {names[k]: v for k, v in dump.items()}}
                    dump_path.write_text(json.dumps(dump), encoding='utf-8')
                    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                        rc = L.main(['puntas', str(dump_path), '--root', 'I900', '--scope', str(scope_path),
                                     '--living-after', '1900'])
                    self.assertEqual(rc, 0)
                    self.assertEqual(err.getvalue(), '')
                    self.assertNotIn('I900', out.getvalue())
                    self.assertNotIn('SYNTHETIC-HIDDEN-', out.getvalue())
                    self.assertEqual(json.loads(out.getvalue()), report(tree()))

    def test_private_intermediate_allows_public_ancestral_route_but_not_private_relationship_output(self):
        T = tree()
        family(T, 'bridge', 'ancestor', mother='unrelated')
        T['people']['outside-public'] = {'handle': 'outside-public', 'gramps_id': 'I908',
                                         'family_list': [], 'parent_family_list': [],
                                         'event_ref_list': [{'ref': 'ev-outside-public', 'role': 'Primary'}]}
        T['events']['ev-outside-public'] = {'handle': 'ev-outside-public', 'type': 'Birth', 'date': {'year': 1800}}
        family(T, 'public-tip', 'outside-public', mother='unrelated')
        T['people']['ancestor'].update(private=True, primary_name='SYNTHETIC-HIDDEN-INTERMEDIATE')
        T['events']['ev-ancestor'].update(private=True, description='SYNTHETIC-HIDDEN-ACT')
        rows = indexed(T, dict(scope(907), I908='eligible'))
        self.assertEqual(list(rows), ['I905', 'I908', 'I903'])
        self.assertEqual(rows['I908']['distance'], 1)
        self.assertNotIn('I901', json.dumps(rows))
        self.assertNotIn('SYNTHETIC-HIDDEN-', json.dumps(rows))
        for target in ('family', 'child_ref'):
            cut = copy.deepcopy(T)
            f = cut['families']['bridge']
            (f if target == 'family' else f['child_ref_list'][0])['private'] = True
            self.assertNotIn('I908', indexed(cut, dict(scope(907), I908='eligible')))

    def test_private_descendant_always_stays_out_even_when_eligible_and_ancestral_path_valid(self):
        T = tree()
        T['people']['child']['private'] = True
        T['people']['child']['event_ref_list'] = [{'ref': 'ev-child', 'role': 'Primary'}]
        rows = indexed(T)
        self.assertNotIn('I902', rows)
        self.assertNotIn('I903', rows)  # its row would describe a private person's parent role

    def test_nested_birth_privacy_controls_root_traversal_and_public_candidate_in_all_inputs(self):
        names = {v: k for k, v in L.SNAPSHOT_KEYS.items()}
        variants = [('plain', 'Birth', True), ('typed-omitted', {'string': 'Birth'}, True),
                    ('typed-public', {'string': 'Birth', 'private': False}, True),
                    ('typed-private', {'string': 'Birth', 'private': True}, False),
                    ('typed-zero', {'string': 'Birth', 'private': 0}, False),
                    ('typed-null', {'string': 'Birth', 'private': None}, False),
                    ('typed-adopted', {'string': 'Adopted', 'private': False}, False)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'synthetic.json.gz')
            for shape in ('bare', 'dump', 'native'):
                for fh, ch in (('f-root', 'root'), ('f-child', 'child')):
                    for slot, relation in (('father_handle', 'frel'), ('mother_handle', 'mrel')):
                        for label, value, accepted in variants:
                            with self.subTest(shape=shape, edge=fh, slot=slot, label=label):
                                T = tree()
                                T['people']['root']['private'] = True
                                f = T['families'][fh]
                                f['father_handle'] = f['mother_handle'] = None
                                f[slot] = 'ancestor'
                                f['child_ref_list'][0][relation] = value
                                dump = {k: list(v.values()) for k, v in T.items()}
                                if shape == 'dump':
                                    dump = {'tree': 'synthetic', 'objects': dump}
                                elif shape == 'native':
                                    dump = {'format': L.SNAPSHOT_FORMAT, 'objects': {names[k]: v for k, v in dump.items()}}
                                path.write_bytes(gzip.compress(json.dumps(dump).encode()))
                                rows = indexed(L.load(path, unique_handles=True))
                                self.assertEqual(list(rows), ['I902', 'I903'] if accepted else [])
                                if accepted and ch == 'child':
                                    self.assertEqual(rows['I902']['missing_slot'],
                                                     'mother' if slot == 'father_handle' else 'father')

    def test_nested_role_event_type_and_date_privacy_never_supply_vital_evidence(self):
        names = {v: k for k, v in L.SNAPSHOT_KEYS.items()}
        marks = (({}, True), ({'private': False}, True), ({'private': True}, False),
                 ({'private': 0}, False), ({'private': None}, False))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'synthetic.json.gz')
            for shape in ('bare', 'dump', 'native'):
                for subject in ('root', 'child'):
                    for field in ('role', 'type', 'date'):
                        for flags, expected in marks:
                            with self.subTest(shape=shape, subject=subject, field=field, flags=flags):
                                T = tree()
                                T['people']['root']['private'] = True
                                p = T['people'][subject]
                                p['birth_ref_index'] = 0
                                ev = T['events'][f'ev-{subject}']
                                holder = p['event_ref_list'][0] if field == 'role' else ev
                                value = holder[field]
                                holder[field] = dict(value, **flags) if isinstance(value, dict) else {
                                    'string': value, **flags}
                                dump = {k: list(v.values()) for k, v in T.items()}
                                if shape == 'dump':
                                    dump = {'tree': 'synthetic', 'objects': dump}
                                elif shape == 'native':
                                    dump = {'format': L.SNAPSHOT_FORMAT, 'objects': {names[k]: v for k, v in dump.items()}}
                                path.write_bytes(gzip.compress(json.dumps(dump).encode()))
                                rows = indexed(L.load(path, unique_handles=True))
                                self.assertNotIn('I900', rows)
                                self.assertEqual('I902' in rows, subject == 'root' or expected)
                                if subject == 'root' or expected:
                                    self.assertEqual(rows['I902']['next'], 'review-own-cited-act')

    def test_hidden_or_malformed_ancestor_identity_is_not_output_but_valid_id_collisions_hold(self):
        T = tree()
        T['people']['ancestor']['private'] = True
        T['people']['ancestor']['gramps_id'] = ['SYNTHETIC-HIDDEN-STRUCTURE-ID']
        rows = indexed(T)
        self.assertEqual(list(rows), ['I903'])
        self.assertNotIn('SYNTHETIC-HIDDEN-', json.dumps(rows))
        T['people']['ancestor']['gramps_id'] = 'I903'
        self.assertEqual(indexed(T), {})

    def test_shortest_distance_deduplicates_children_reached_from_two_directs(self):
        T = tree()
        family(T, 'f-parent', 'ancestor', mother='unrelated')
        T['families']['f-child']['mother_handle'] = 'unrelated'
        T['people']['unrelated']['family_list'].append('f-child')
        # Two recorded parents still exclude the child itself, but both routes reach its child.
        rows = indexed(T)
        self.assertEqual(list(rows), ['I905', 'I903'])
        self.assertEqual(rows['I903']['distance'], 2)
        self.assertEqual(rows['I905']['distance'], 1)

    def test_known_null_not_missing_key_and_identical_slots_are_not_two_parents(self):
        T = tree()
        del T['families']['f-child']['mother_handle']
        self.assertEqual(indexed(T), {})
        T = tree()
        T['families']['f-child']['mother_handle'] = 'ancestor'
        self.assertEqual(indexed(T), {})

    def test_candidate_may_be_living_and_duplicate_id_are_held(self):
        T = tree()
        T['events']['ev-child']['date']['year'] = 1901
        self.assertNotIn('I902', indexed(T))
        T['events']['ev-child']['date']['year'] = 1800
        T['people']['outside']['gramps_id'] = 'I902'
        self.assertNotIn('I902', indexed(T))

    def test_private_primary_event_reference_cannot_supply_age_or_cited_cue(self):
        T = tree()
        T['people']['child']['event_ref_list'][0]['private'] = True
        self.assertNotIn('I902', indexed(T))
        T['people']['child']['event_ref_list'].append({'ref': 'ev-root', 'role': 'Primary'})
        self.assertNotIn('I902', indexed(T))

    def test_private_child_family_ref_cannot_supply_candidate_or_anchor(self):
        for fh in ('f-child', 'f-root'):
            with self.subTest(family=fh):
                T = tree()
                T['families'][fh]['child_ref_list'][0]['private'] = True
                self.assertEqual(indexed(T), {})

    def test_pointed_birth_without_role_is_primary_and_cannot_hide_recent_vital(self):
        T = tree()
        T['people']['child']['birth_ref_index'] = 0
        T['people']['child']['event_ref_list'][0].pop('role')
        T['events']['ev-child']['date'] = {'year': 2020}
        T['events']['old'] = {'type': 'Baptism', 'date': {'year': 1800}}
        T['people']['child']['event_ref_list'].append({'ref': 'old', 'role': 'Primary'})
        self.assertNotIn('I902', indexed(T))
        T['events']['ev-child']['date'] = {'year': 1799}
        self.assertIn('I902', indexed(T))
        # Unselected missing roles are also primary on native snapshots.
        T['people']['child']['birth_ref_index'] = -1
        T['events']['ev-child']['date'] = {'year': 2020}
        self.assertNotIn('I902', indexed(T))

    def test_bad_named_vital_pointer_never_falls_back_to_other_old_evidence(self):
        for field, value in [('birth_ref_index', 5), ('birth_ref_index', True), ('death_ref_index', 0)]:
            with self.subTest(field=field, value=value):
                T = tree()
                T['people']['child'][field] = value
                self.assertNotIn('I902', indexed(T))
        T = tree()
        T['people']['child']['event_ref_list'].append({'ref': 'unverified', 'role': 'Witness'})
        T['people']['child']['death_ref_index'] = 1
        self.assertNotIn('I902', indexed(T))

    def test_malformed_privacy_is_not_public_at_links_or_objects(self):
        for v in ([], {}, None, 0, 'false', 1):
            for target in ('event_ref', 'candidate_ref', 'anchor_ref', 'event', 'person', 'root', 'parent', 'family'):
                with self.subTest(value=v, target=target):
                    T = tree()
                    p = T['people']['child']
                    subjects = {'event_ref': p['event_ref_list'][0], 'candidate_ref': T['families']['f-child']['child_ref_list'][0],
                                'anchor_ref': T['families']['f-root']['child_ref_list'][0], 'event': T['events']['ev-child'],
                                'person': p, 'root': T['people']['root'], 'parent': T['people']['ancestor'],
                                'family': T['families']['f-child']}
                    subjects[target]['private'] = v
                    self.assertNotIn('I902', indexed(T))

    def test_future_cutoff_argument_can_only_make_review_stricter(self):
        T = tree()
        T['events']['ev-child']['date'] = {'year': 2020}
        self.assertNotIn('I902', {r['person'] for r in L.puntas_review(T, 'I900', scope(), 2026)['rows']})
        self.assertEqual(L.puntas_review(tree(), 'I900', scope(), 1700)['rows'], [])

    def test_old_baptism_does_not_hide_recent_birth_even_if_death_is_present(self):
        T = tree()
        T['events']['ev-child']['date'] = {'year': 2020}
        T['events']['old-baptism'] = {'type': 'Baptism', 'date': {'year': 1800}}
        T['events']['recent-death'] = {'type': 'Death', 'date': {'year': 2022}}
        T['people']['child']['event_ref_list'].extend({'ref': h, 'role': 'Primary'}
                                                       for h in ('old-baptism', 'recent-death'))
        self.assertNotIn('I902', indexed(T))

    def test_recent_baptism_holds_even_with_an_older_birth_mark(self):
        T = tree()
        T['events']['recent-baptism'] = {'type': 'Baptism', 'date': {'year': 2020}}
        T['people']['child']['event_ref_list'].append({'ref': 'recent-baptism', 'role': 'Primary'})
        self.assertNotIn('I902', indexed(T))

    def test_impossible_vitals_before_cutoff_hold_same_year_and_conflicting_births(self):
        cases = [('Baptism', [1, 1, 1800, False]), ('Death', [1, 1, 1800, False]),
                 ('Birth', [2, 7, 1800, False])]
        for typ, date in cases:
            with self.subTest(kind=typ):
                T = tree()
                T['events']['ev-child']['date'] = {'dateval': [1, 7, 1800, False]}
                T['events']['other'] = {'type': typ, 'date': {'dateval': date}}
                T['people']['child']['event_ref_list'].append({'ref': 'other', 'role': 'Primary'})
                self.assertNotIn('I902', indexed(T))

    def test_partial_overlap_and_consistent_archival_dates_stay_reviewable(self):
        T = tree()
        T['events']['ev-child']['date'] = {'dateval': [0, 7, 1800, False]}
        for h, typ, value in (('other-birth', 'Birth', [12, 7, 1800, False]),
                              ('baptism', 'Baptism', [13, 7, 1800, False]),
                              ('death', 'Death', [0, 0, 1820, False])):
            T['events'][h] = {'type': typ, 'date': {'dateval': value}}
            T['people']['child']['event_ref_list'].append({'ref': h, 'role': 'Primary'})
        self.assertIn('I902', indexed(T))

    def test_private_or_unknown_vital_cannot_be_ignored_to_claim_old_age(self):
        for e in ({'type': 'Birth', 'private': True, 'date': {'year': 1800}},
                  {'type': 'Baptism', 'date': {'text': 'date not checked'}},
                  {'type': 'Birth', 'date': {'year': 1800, 'dateval': [0, 0, 2020, False]}},
                  {'type': 'Birth', 'date': {'year': 2020, 'dateval': [0, 0, 1800, False]}}):
            T = tree()
            T['events']['other'] = e
            T['people']['child']['event_ref_list'].append({'ref': 'other', 'role': 'Primary'})
            self.assertNotIn('I902', indexed(T))

    def test_missing_unsupported_and_impossible_dates_do_not_prove_age(self):
        bad = ({'dateval': [31, 2, 1800, False]}, {'dateval': [1, 0, 1800, False]},
               {'dateval': [0, 13, 1800, False]}, {'year': 1800, 'modifier': 2},
               {'year': 1800, 'calendar': 3}, {'dateval': [1, 1, 1800, True]},
               {'year': True}, {'year': 10000}, {'year': -1})
        for date in bad:
            with self.subTest(date=date):
                T = tree()
                T['events']['ev-child']['date'] = date
                self.assertNotIn('I902', indexed(T))
        T = tree()
        T['events']['future-death'] = {'type': 'Death', 'date': {'year': 9999}}
        T['people']['child']['event_ref_list'].append({'ref': 'future-death', 'role': 'Primary'})
        self.assertNotIn('I902', indexed(T))

    def test_cycle_on_direct_path_stops_report(self):
        T = tree()
        family(T, 'loop', 'ancestor', mother='root')
        with self.assertRaisesRegex(L.BadInput, 'cycle'):
            report(T)

    def test_scope_and_dump_validation_prevent_a_partial_or_duplicate_approval(self):
        T = tree()
        dump = {k: list(v.values()) for k, v in T.items()}
        with tempfile.TemporaryDirectory() as tmp:
            dump_path, scope_path = Path(tmp, 'dump.json'), Path(tmp, 'scope.json')
            cmd = ['puntas', str(dump_path), '--scope', str(scope_path), '--root', 'I900', '--living-after', '1900']
            dump_path.write_text(json.dumps(dump), encoding='utf-8')
            clean = {'schema_version': 1, 'people': [{'person': 'I902', 'status': 'eligible'}]}
            scope_path.write_text(json.dumps(clean), encoding='utf-8')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(L.main(cmd), 0)
            rows = json.loads(out.getvalue())['rows']
            self.assertEqual([x['person'] for x in rows], ['I902'])
            self.assertEqual(set(rows[0]), {'person', 'distance', 'missing_slot', 'reason', 'next'})
            self.assertNotIn('synthetic-cite', out.getvalue())
            self.assertNotIn('C902', out.getvalue())
            self.assertEqual(rows[0]['next'], 'review-own-cited-act')
            snapshot_names = {'people': 'Person', 'families': 'Family', 'events': 'Event', 'places': 'Place',
                              'citations': 'Citation', 'sources': 'Source'}
            native = {'format': L.SNAPSHOT_FORMAT, 'objects': {snapshot_names[k]: v for k, v in dump.items()}}
            dump_path.write_text(json.dumps(native), encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()) as native_out:
                self.assertEqual(L.main(cmd), 0)
            self.assertEqual(json.loads(native_out.getvalue())['rows'], rows)
            dump['events'][2]['date'] = {'year': 2020}
            dump_path.write_text(json.dumps(dump), encoding='utf-8')
            cmd[-1] = '2026'
            with contextlib.redirect_stdout(io.StringIO()) as never_broadened:
                self.assertEqual(L.main(cmd), 0)
            self.assertEqual(json.loads(never_broadened.getvalue())['rows'], [])
            for bad in (json.dumps({'schema_version': 1, 'people': clean['people'] * 2}),
                        '{"schema_version":1,"people":[{"person":"I902","status":"reserved","status":"eligible"}]}',
                        json.dumps({'schema_version': True, 'people': clean['people']}),
                        json.dumps({'schema_version': 1, 'people': [{'person': 'I902', 'status': 'unknown'}]})):
                scope_path.write_text(bad, encoding='utf-8')
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()) as rejected:
                    self.assertEqual(L.main(cmd), 2)
                self.assertEqual(rejected.getvalue(), '')
            scope_path.write_text(json.dumps(clean), encoding='utf-8')
            dump['people'].append(dump['people'][0])
            dump_path.write_text(json.dumps(dump), encoding='utf-8')
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(L.main(cmd), 2)


if __name__ == '__main__':
    unittest.main()
