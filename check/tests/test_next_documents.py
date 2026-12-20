import unittest

from gwt_check.next_documents import Act, Case, Receipt, Route, select
from gwt_check.tree import BadInput, Tree, TYPES

A = Act('archive-demo', 'volume', 'folio', 'entry-1', 'birth')
B = Act('archive-demo', 'volume', 'folio', 'entry-2', 'birth')
C = Act('archive-demo', 'volume', 'folio-next', 'entry-4', 'marriage')


def tree(*, reciprocal=True, adopt_first=True):
    data = {kind: [] for kind in TYPES}
    data['people'] = [dict(handle='h1', gramps_id='I-fixture-root',
                           parent_family_list=['adopt', 'birth'] if adopt_first else ['birth', 'adopt']),
                      dict(handle='h2', gramps_id='I-fixture-birth', family_list=['birth'] if reciprocal else []),
                      dict(handle='h3', gramps_id='I-fixture-adopt', family_list=['adopt'])]
    data['families'] = [dict(handle='birth', gramps_id='F-fixture-birth', father_handle='h2',
                             child_ref_list=[dict(ref='h1', frel='Birth')]),
                        dict(handle='adopt', gramps_id='F-fixture-adopt', father_handle='h3',
                             child_ref_list=[dict(ref='h1', frel='Adopted')])]
    return Tree(data)


def draft(key, *routes, kind='missing_parent', disposition='admitted', privacy=True,
          subject='I-fixture-root', bridge=None):
    return Case(key, subject, kind, disposition, privacy, tuple(routes), bridge)


def open_act(act, role='own_original'):
    return Route(act, role, 'open_verified')


def run(cases, receipts=(), cut=None):
    return select(cut or tree(), 'I-fixture-root', cases, receipts)


class QueueTest(unittest.TestCase):
    def test_own_before_sibling_and_keeps_each_question_separate(self):
        subject = draft('case-1', open_act(B, 'sibling_original'), open_act(A))
        second = draft('case-2', open_act(A), kind='no_support')
        distinct = draft('case-3', open_act(B), kind='incompatible_reviewed', subject='I-fixture-birth')
        active, parked = run((distinct, second, subject))
        self.assertFalse(parked)
        self.assertEqual(active, [('case-1', A, 'own_original'), ('case-2', A, 'own_original'),
                                  ('case-3', B, 'own_original')])

    def test_reciprocal_birth_must_be_confirmed_at_both_ends(self):
        c = draft('k', open_act(A), subject='I-fixture-birth')
        for adopt_first in (True, False):
            self.assertEqual(run((c,), cut=tree(adopt_first=adopt_first))[0], [('k', A, 'own_original')])
        self.assertEqual(run((c,), cut=tree(reciprocal=False)), ([], [('k', 'outside_unambiguous_birth_scope')]))

    def test_competing_birth_parent_only_withholds_its_own_side(self):
        cut = tree()
        people, families = cut.objs['people'], cut.objs['families']
        people['h1']['parent_family_list'].append('competing')
        people['h3']['family_list'].append('competing')
        people['h4'] = dict(handle='h4', gramps_id='I-fixture-mother', family_list=['birth'])
        families['birth']['mother_handle'] = 'h4'
        families['birth']['child_ref_list'][0]['mrel'] = 'Birth'
        families['competing'] = dict(handle='competing', father_handle='h3',
                                     child_ref_list=[dict(ref='h1', frel='Birth')])
        father = draft('p', open_act(A), subject='I-fixture-birth')
        mother = draft('m', open_act(B), subject='I-fixture-mother')
        self.assertEqual(run((father, mother), cut=cut),
                         ([('m', B, 'own_original')], [('p', 'outside_unambiguous_birth_scope')]))

    def test_hold_unproved_bridge_and_non_cleared_never_enter_ready_queue(self):
        a = draft('a', open_act(A), kind='reviewed_bridge', disposition='hold', bridge='specific_reviewed_target')
        b = draft('b', open_act(B), kind='reviewed_bridge', bridge='shared_evidence_only')
        c = draft('c', open_act(C), privacy=False)
        d = draft('d', open_act(B), kind='reviewed_bridge', bridge='specific_reviewed_target')
        active, parked = run((a,b,c,d))
        self.assertEqual(active, [('d', B, 'own_original')])
        self.assertEqual(parked, [('a', 'manual_hold'), ('b', 'bridge_needs_reviewed_target'), ('c','not_privacy_cleared')])
        self.assertNotIn('I-fixture', repr((active, parked)))

    def test_bridge_evidence_cannot_be_relabelled_as_another_kind(self):
        no_basis = draft('blank', open_act(A), kind='reviewed_bridge')
        self.assertEqual(run((no_basis,)), ([], [('blank', 'bridge_needs_reviewed_target')]))
        kinds = ('missing_parent', 'incompatible_reviewed', 'no_support', 'warning')
        for kind in kinds:
            with self.subTest(kind=kind):
                shared = draft('shared', open_act(A), kind=kind, bridge='shared_evidence_only')
                specific = draft('specific', open_act(B), kind=kind, bridge='specific_reviewed_target')
                ordinary = draft('ordinary', open_act(C), kind=kind)
                self.assertEqual(run((shared, specific, ordinary)),
                                 ([('ordinary', C, 'own_original')],
                                  [('shared', 'bridge_needs_reviewed_target'),
                                   ('specific', 'bridge_basis_kind_mismatch')]))

    def test_partial_not_its_absence_and_firm_negative_cannot_hide_other_questions(self):
        a = draft('a', open_act(A), open_act(C, 'sibling_original'))
        b = draft('b', open_act(A))
        reads = (Receipt('a', A, 'firm_negative'), Receipt('b', A, 'partial'), Receipt('a', B, 'found'))
        active, held = run((a, b), reads)
        self.assertEqual(active, [('b', A, 'own_original'), ('a', C, 'sibling_original')])
        self.assertFalse(held)
        self.assertEqual(run((a,), (Receipt('a', A, 'found'),))[1], [('a', 'review_existing_reading')])

    def test_conflicting_or_blocked_access_not_eligible_and_raw_none_rejected(self):
        a = draft('a', open_act(A), Route(A, 'sibling_original', 'blocked'))
        b = draft('b', Route(B, 'own_original', 'blocked'))
        self.assertEqual(run((a, b)), ([], [('a', 'no_verified_open_unread_document'),
                                          ('b', 'no_verified_open_unread_document')]))
        with self.assertRaises(BadInput):
            run((draft('m',open_act(Act('s','u','l','','birth'))),))
        with self.assertRaises(BadInput):
            run((a,), (Receipt('a', A, 'none'),))
