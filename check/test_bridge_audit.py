import copy
import unittest
from gwt_check import components
from gwt_check.tree import BadInput, Tree, TYPES


def fixture():
    data = {name: [] for name in TYPES}
    def p(num, **fields):
        return dict(handle=f'p{num}', gramps_id=f'I{num}', **fields)
    data['people'] = [p(1, parent_family_list=['f1']), p(2, family_list=['f1'], citation_list=['c1']),
                      p(3, family_list=['f1']), p(4, family_list=['f2']), p(5, family_list=['f2']),
                      p(6, citation_list=['c1']), p(7), p(8, citation_list=['c1'])]
    data['families'] = [dict(handle='f1', gramps_id='F1', father_handle='p2', mother_handle='p3',
                             child_ref_list=[dict(ref='p1', frel={'string':'Birth'}, mrel='Adopted')]),
                        dict(handle='f2', gramps_id='F2', father_handle='p4', mother_handle='p5')]
    data['citations'] = [dict(handle=f'c{i}', gramps_id=f'C{i}') for i in (1,2,3)]
    return data


def row(id, outside, inside, finding='bridge_to_verify', access='available', target='next-act', cite='C2'):
    return dict(id=id, outside_person=outside, inside_person=inside, finding=finding, citation=cite,
                next_document=target, access=access, reviewer='custodian-exemple')


class BridgeAuditTest(unittest.TestCase):
    def setup_tree(self, source=None):
        tree=Tree(fixture() if source is None else source)
        return tree, components.review(tree, 'I1', bridge_inventory=True)

    def manifest(self, rep, *rows):
        return dict(format='gwt-bridge-reviews/1',tree_sha256=rep['tree_sha256'],root='I1',reviews=list(rows))

    def test_all_components_and_no_shared_evidence_promoted(self):
        tree, rep = self.setup_tree()
        out = components.audit_bridges(tree, rep)
        c=out['counts']
        self.assertEqual((c['people'],c['families'],c['components']), (8,2,5))
        self.assertEqual(c['root_structural_people'], 3)
        self.assertEqual(c['root_explicit_birth_reachable_people'], 2)
        self.assertEqual(c['shared_evidence_leads_only'], 1)
        self.assertEqual(c['component_statuses']['no_reviewed_proof'],4)
        self.assertEqual(out['queue'],[])
        self.assertTrue(out['advisory_only'])

    def test_literal_is_not_path_and_only_actionable_reviews_enter_queue(self):
        tree, rep = self.setup_tree()
        m = self.manifest(rep, row('letter','I4','I3',finding='literal_relationship',access='not_needed',target=None),
                           row('z-direct','I6','I2'), row('a-action','I7','I3',target='burial-3'),
                           row('blocked','I8','I1',access='blocked'))
        original = copy.deepcopy(tree.objs)
        out = components.audit_bridges(tree, rep, m)
        self.assertEqual(out['queue'],['z-direct','a-action'])
        self.assertEqual(out['counts']['component_statuses'],
                         dict(structurally_connected=1,literal_relationship=1,bridge_to_verify=3,no_reviewed_proof=0))
        self.assertEqual(tree.objs,original)
        by_id={x['id']:x for x in out['reviewed_items']}
        self.assertIsNone(by_id['letter']['root_birth_distance'])
        self.assertEqual(by_id['blocked']['next_step'],'record_review_only')

    def test_bad_or_stale_review_not_used(self):
        tree, rep = self.setup_tree()
        for rows in ([row('bad','I4','I1',target=None)], [row('bad','I6','I7')], [row('bad','I4','I1',cite='C99')],
                     [row('same','I4','I1'),row('same','I5','I2')]):
            with self.subTest(rows=rows),self.assertRaises(BadInput):
                components.audit_bridges(tree,rep,self.manifest(rep,*rows))
        bad=self.manifest(rep); bad['tree_sha256']='stale'
        with self.assertRaises(BadInput):
            components.audit_bridges(tree,rep,bad)

    def test_ambiguous_or_unilateral_birth_not_prioritised(self):
        for edit in (lambda d:d['people'][0].update(parent_family_list=[]),
                     lambda d:d['people'][1].update(family_list=[])):
            d=fixture(); edit(d); tree,rep=self.setup_tree(d)
            out=components.audit_bridges(tree,rep,self.manifest(rep,row('needs','I6','I2')))
            self.assertIsNone(out['reviewed_items'][0]['root_birth_distance'])

    def test_hold_on_either_side_requires_explicit_manual_review(self):
        for held, queued in (('I5', ['other']), ('I1', [])):
            tree, before = self.setup_tree()
            holds = dict(format='gwt-component-holds/1', tree_sha256=before['tree_sha256'],
                         holds=[dict(person=held, evidence_refs=['hold-ref-example'])])
            rep = components.review(tree, 'I1', holds, bridge_inventory=True)
            out = components.audit_bridges(tree, rep, self.manifest(rep, row('held','I4','I2'),
                                                                  row('other','I6','I1')))
            self.assertEqual(out['queue'], queued)
            self.assertEqual(out['manual_hold_reviews'], ['held'] if queued else ['held','other'])
            self.assertEqual(out['counts']['held_components'], 1)
            self.assertEqual(out['counts']['manual_hold_reviews'], 1 if queued else 2)
            self.assertEqual(out['reviewed_items'][0]['next_step'], 'manual_hold_review'
                             if out['reviewed_items'][0]['id'] in out['manual_hold_reviews'] else 'review_document')
            by_id = {i['id']: i for i in out['reviewed_items']}
            self.assertTrue(by_id['held']['review_hold'])
            self.assertEqual(by_id['held']['next_step'], 'manual_hold_review')
            self.assertEqual(by_id['held']['access'], 'available')
            mark = 'p4' if held == 'I5' else 'p1'
            self.assertTrue(next(c for c in out['components'] if c['component']==mark)['review_hold'])
            self.assertNotIn('hold-ref-example', repr(out))

    def test_families_without_a_resolved_member_remain_listed_as_anomalies(self):
        data = fixture()
        data['families'] += [dict(handle='f3', gramps_id='F3'),
                             dict(handle='f4', gramps_id='F4', father_handle='missing'),
                             dict(handle='f5', gramps_id='F5')]
        data['people'][0]['family_list'] = ['f5']  # unilateral, still a resolved link
        tree, rep = self.setup_tree(data)
        base = components.review(tree, 'I1')
        self.assertNotIn('families_without_resolved_people', base)
        out = components.audit_bridges(tree, rep)
        self.assertEqual(out['counts']['families'], 5)
        self.assertEqual(out['counts']['families_without_resolved_people'], 2)
        self.assertEqual(out['families_without_resolved_people'], ['F3','F4'])
        self.assertEqual(out['counts']['components'], base['counts']['components'])
        self.assertEqual(out['counts']['dangling_refs'], 1)
        self.assertEqual(out['counts']['unilateral_family_refs'], 1)

    def test_birth_and_unknown_adoption_or_duplicates_are_separate(self):
        for relation in ('Adopted','Unknown'):
            data=fixture()
            data['people'][0]['parent_family_list'] += ['f1','f3']
            data['people'][5]['family_list'] = ['f3']
            data['families'].append(dict(handle='f3',gramps_id='F3',father_handle='p6',
                                         child_ref_list=[dict(ref='p1',frel=relation)]))
            data['families'][0]['child_ref_list'] *= 2
            tree,rep=self.setup_tree(data)
            out=components.audit_bridges(tree,rep)
            self.assertEqual(out['counts']['root_explicit_birth_reachable_people'],2)
            self.assertEqual(out['counts']['root_conservative_birth_reachable_people'],2)
            self.assertEqual(out['counts']['people_with_multiple_birth_families'],0)
            self.assertEqual(out['competing_birth_sides'],[])

    def test_competing_fathers_do_not_prevent_unique_mother_priority(self):
        data=fixture()
        data['people'][0]['parent_family_list'] += ['f3']
        data['people'][5]['family_list'] = ['f3']
        data['families'][0]['child_ref_list'][0]['mrel'] = 'Birth'
        data['families'].append(dict(handle='f3',gramps_id='F3',father_handle='p6',
                                     child_ref_list=[dict(ref='p1',frel='Birth')]))
        tree,rep=self.setup_tree(data)
        out=components.audit_bridges(tree,rep,self.manifest(rep,row('held-father','I4','I2'),row('unique-mother','I7','I3')))
        self.assertEqual(out['counts']['root_explicit_birth_reachable_people'],4)
        self.assertEqual(out['counts']['root_conservative_birth_reachable_people'],2)
        self.assertEqual(out['counts']['people_with_multiple_birth_families'],1)
        self.assertEqual(out['counts']['people_with_competing_birth_sides'],1)
        self.assertEqual(out['competing_birth_sides'],[dict(person='I1',sides=['father'],historical_root_reachable=True)])
        self.assertEqual(out['queue'],['unique-mother','held-father'])
