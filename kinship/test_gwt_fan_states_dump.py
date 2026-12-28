"""gwt-fan --states-from-dump: the states read from the private notes of the tree and from the own-act citations.

Every person, id, place and reason here is invented.
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fan as F
import gwt_siblings as sib
from test_gwt_fan import build

NOTE = ('Estado: {estado} | Ámbito: bautismo 1780, libro de Zorvalo | Fuentes y años: Zorvalo 1770-1790 | '
        'Fecha de cierre: {fecha} | Motivo: {motivo}')


def with_notes(rows, citations=None):
    """The invented tree with private state notes on the people named in rows, and citations on their own acts."""
    data = build()
    objs = data['objects']
    notes = []
    people = {p['gramps_id']: p for p in objs['people']}
    for gid, estado, fecha in rows:
        handle = 'n' + gid
        notes.append({'handle': handle, 'gramps_id': 'N' + gid, 'private': True,
                      'text': {'string': NOTE.format(estado=estado, fecha=fecha, motivo='inventado')}})
        people[gid].setdefault('note_list', []).append({'ref': handle})
    objs['notes'] = notes
    for gid, source in (citations or {}).items():
        for event in objs['events']:
            if event['handle'] == 'B' + gid:
                event['citation_list'] = [{'ref': 'c' + gid, 'source_handle': source}]
    objs['citations'] = [{'handle': 'c' + gid, 'source_handle': source} for gid, source in (citations or {}).items()]
    return data


class NotesTest(unittest.TestCase):
    def test_a_private_note_gives_the_state_of_that_person(self):
        data = with_notes([('I6', 'BLOQUEADA', '03/12/2026')])
        noted, warnings = F.states_from_notes(data['objects'], sib.Tree(data['objects']))
        self.assertEqual(warnings, [])
        self.assertEqual(noted['I6'][0], 'bloqueada')

    def test_the_latest_closure_wins(self):
        data = with_notes([('I6', 'PEDIDA', '01/12/2026'), ('I6', 'CERRADA POR ACCESO', '05/12/2026')])
        noted, _ = F.states_from_notes(data['objects'], sib.Tree(data['objects']))
        self.assertEqual(noted['I6'][0], 'cerrada')

    def test_a_reopening_supersedes_the_note_it_names(self):
        data = with_notes([('I4', 'BLOQUEADA', '01/12/2026')])
        objs = data['objects']
        person = [p for p in objs['people'] if p['gramps_id'] == 'I6'][0]
        objs['notes'].append({'handle': 'n2', 'gramps_id': 'N2', 'private': True, 'text': {'string':
            'Reapertura: 06/12/2026 | Ámbito: bautismo 1780, libro de Zorvalo | Cierre previo: NI4 | Motivo: nuevo localizador'}})
        person.setdefault('note_list', []).append({'ref': 'n2'})
        noted, _ = F.states_from_notes(objs, sib.Tree(objs))
        self.assertNotIn('I6', noted)          # the closure is gone: the tip falls back to its own act

    def test_an_unknown_state_stops_instead_of_painting_something_doubtful(self):
        data = with_notes([('I4', 'MAS O MENOS', '01/12/2026')])
        with self.assertRaises(SystemExit):
            F.note_state('Estado: MAS O MENOS | Fecha de cierre: 01/12/2026')

    def test_a_note_without_a_state_is_ignored(self):
        self.assertIsNone(F.note_state('Nota cualquiera sobre esta persona'))


class OwnActTest(unittest.TestCase):
    def setUp(self):
        self.data = with_notes([])
        self.tree = sib.Tree(self.data['objects'])
        self.people = {p['gramps_id']: p for p in self.data['objects']['people']}

    def test_a_tip_with_its_own_act_cited_and_sourced_is_read(self):
        self.data['objects']['events'][0]['citation_list'] = [{'ref': 'c1', 'source_handle': 's1'}]
        self.assertEqual(F.own_act_state(self.tree, self.people['I1']), 'conacta')

    def test_a_tip_with_a_citation_and_no_source_is_not_evaluated(self):
        self.data['objects']['events'][0]['citation_list'] = [{'ref': 'c1'}]
        self.assertEqual(F.own_act_state(self.tree, self.people['I1']), 'sinrevisar')

    def test_a_tip_with_no_citation_at_all_is_missing_its_own_act(self):
        self.assertEqual(F.own_act_state(self.tree, self.people['I1']), 'sinacta')

    def test_the_own_death_or_burial_act_counts_as_the_tips_own_act(self):
        self.data['objects']['events'].append({'handle': 'BurI1', 'type': 'Burial', 'date': {'dateval': [0, 0, 1910, False]},
                                               'citation_list': [{'ref': 'c9', 'source_handle': 's9'}]})
        self.people['I1']['event_ref_list'].append({'ref': 'BurI1'})
        self.tree = sib.Tree(self.data['objects'])
        self.assertEqual(F.own_act_state(self.tree, self.people['I1']), 'conacta')

    def test_the_tips_own_marriage_counts_as_its_own_act(self):
        self.data['objects']['families'].append({'handle': 'fm', 'father_handle': 'I1', 'mother_handle': None,
                                                 'event_ref_list': [{'ref': 'M1'}]})
        self.data['objects']['events'].append({'handle': 'M1', 'type': 'Marriage',
                                               'citation_list': [{'ref': 'c9', 'source_handle': 's9'}]})
        self.people['I1']['family_list'] = ['fm']
        self.tree = sib.Tree(self.data['objects'])
        self.assertEqual(F.own_act_state(self.tree, self.people['I1']), 'conacta')

    def test_a_citation_on_another_event_does_not_make_the_tip_read(self):
        self.data['objects']['events'].append({'handle': 'R1', 'type': 'Residence',
                                               'citation_list': [{'ref': 'c9', 'source_handle': 's9'}]})
        self.people['I1']['event_ref_list'].append({'ref': 'R1'})
        self.tree = sib.Tree(self.data['objects'])
        self.assertEqual(F.own_act_state(self.tree, self.people['I1']), 'sinacta')

    def test_a_tip_with_no_events_is_not_evaluated(self):
        self.assertEqual(F.own_act_state(self.tree, self.people['I5']), 'sinrevisar')


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        F.LOOK['no_ids'] = False
        F.LOOK['private'] = False
        F.LOOK['title'] = None

    def run_fan(self, data, *extra):
        path = os.path.join(self.dir.name, 'd.json')
        with open(path, 'w') as fh:
            json.dump(data, fh)
        out = os.path.join(self.dir.name, 'fan.svg')
        err = io.StringIO()
        with redirect_stderr(err):
            code = F.main(['--dump', path, '--root', 'I1', '--out', out, '--generations', '4', *extra])
        return code, err.getvalue(), out

    def test_one_command_paints_the_states_of_the_dump(self):
        data = with_notes([('I6', 'BLOQUEADA', '03/12/2026')], citations={'I8': 's1'})
        code, err, out = self.run_fan(data, '--states-from-dump')
        self.assertEqual(code, 0, err)
        svg = open(out, encoding='utf-8').read()
        self.assertIn(F.STATE_FILL['bloqueada'], svg)       # the note of I6
        self.assertIn(F.STATE_FILL['conacta'], svg)          # the own act of I8
        self.assertIn(F.STATE_FILL['sinrevisar'], svg)     # a tip with no event at all

    def test_the_legend_names_the_unevaluated_tips_too(self):
        data = with_notes([], citations={})
        code, err, out = self.run_fan(data, '--states-from-dump')
        self.assertEqual(code, 0, err)
        svg = open(out, encoding='utf-8').read()
        self.assertIn(F.STATE_FILL['sinrevisar'], svg)
        self.assertIn('Sin revisar', svg)

    def test_a_tip_missing_one_parent_paints_the_empty_slot_above_it(self):
        data = with_notes([], citations={'I4': 's1'})     # I4 has a father and no mother: Sosa 9 is the empty slot
        code, err, out = self.run_fan(data, '--states-from-dump')
        self.assertEqual(code, 0, err)
        svg = open(out, encoding='utf-8').read()
        self.assertIn('Sosa 9: Tiene acta; padres sin enlazar', svg)
        self.assertIn('painted, 0 not painted', err)

    def test_the_note_can_close_a_branch_by_the_act_itself(self):
        data = with_notes([('I6', 'CERRADA POR EL ACTA', '03/12/2026')])
        code, err, out = self.run_fan(data, '--states-from-dump')
        self.assertEqual(code, 0, err)
        svg = open(out, encoding='utf-8').read()
        self.assertIn(F.STATE_FILL['actacierra'], svg)
        self.assertIn('Cerrada por el acta', svg)

    def test_the_tips_table_says_what_the_dump_decided_and_where_from(self):
        data = with_notes([('I6', 'BLOQUEADA', '03/12/2026')], citations={'I8': 's1'})
        path = os.path.join(self.dir.name, 'd.json')
        with open(path, 'w') as fh:
            json.dump(data, fh)
        tips = os.path.join(self.dir.name, 'tips.tsv')
        out = os.path.join(self.dir.name, 'fan.svg')
        with redirect_stderr(io.StringIO()):
            code = F.main(['--dump', path, '--root', 'I1', '--out', out, '--generations', '4',
                           '--states-from-dump', '--tips', tips])
        self.assertEqual(code, 0)
        rows = [line.split('\t') for line in open(tips, encoding='utf-8').read().splitlines()]
        head = rows[0]
        self.assertIn('derivado', head)
        self.assertIn('de_donde', head)
        by_sosa = {r[0]: r for r in rows[1:]}
        blocked = by_sosa['6']
        self.assertEqual(blocked[head.index('derivado')], F.STATE_LABEL['bloqueada'])
        self.assertIn('marca privada', blocked[head.index('de_donde')])

    def test_the_dump_mark_survives_the_derived_states(self):
        data = with_notes([('I6', 'BLOQUEADA', '03/12/2026')])
        code, err, out = self.run_fan(data, '--states-from-dump')
        self.assertEqual(code, 0, err)
        svg = open(out, encoding='utf-8').read()
        mark = F.dump_mark(data['objects'])
        self.assertIn(f'data-dump-mark="{mark}"', svg)   # the private note must not stand in for the dump mark
        self.assertIn(f'marca {mark}', svg)

    def test_an_explicit_states_row_wins_over_the_dump(self):
        data = with_notes([('I6', 'BLOQUEADA', '03/12/2026')])
        path = os.path.join(self.dir.name, 'e.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('sosa\testado\n6\tHIPOTESIS\n')
        code, err, out = self.run_fan(data, '--states-from-dump', '--states', path)
        self.assertEqual(code, 0, err)
        svg = open(out, encoding='utf-8').read()
        self.assertIn(F.STATE_FILL['hipotesis'], svg)


if __name__ == '__main__':
    unittest.main()
