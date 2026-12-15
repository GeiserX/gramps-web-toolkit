"""References to another person's acts do not establish whose age or death it was."""
import unittest

import gwt_ventanas as V
from test_gwt_ventanas import dump


class PrimaryEventTest(unittest.TestCase):
    def test_witness_role_cannot_supply_a_death_age(self):
        data = dump()['objects']
        father = next(person for person in data['people'] if person['gramps_id'] == 'I10')
        next(ref for ref in father['event_ref_list'] if ref['ref'] == 'd10')['role'] = {'string': 'Witness'}
        result = V.windows_for(V.Tree(data), 'I10')
        self.assertFalse(any(mention['acto'] == 'Death' for mention in result))

    def test_only_a_witness_event_does_not_prove_deceased(self):
        data = dump()['objects']
        father = next(person for person in data['people'] if person['gramps_id'] == 'I10')
        father['event_ref_list'] = [{'ref': 'd10', 'role': 'Witness'}]
        tree = V.Tree(data)
        self.assertTrue(tree.living(father))
        self.assertFalse(any(row['person'] == 'I10' for row in V.rows_for(tree, 'ROOT', 30)))

    def test_primary_wrapped_role_is_read_but_not_a_family_role(self):
        person = {'event_ref_list': [{'ref': 'one', 'role': {'string': 'Primary'}},
                                     {'ref': 'two', 'role': 'Family'}, {'ref': 'legacy'}]}
        self.assertEqual([ref['ref'] for ref in V.own_refs(person)], ['one', 'legacy'])
