import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import gwt_report as R
import gwt_missing_acts as M
import gwt_pedigree_reports as P
import gwt_read_check as RC
from test_estimated_years import Tree
from test_missing_acts import tree


def line(generations):
    """Invented: one paternal line, person 0 (the root) up to `generations` fathers above."""
    t = Tree()
    t.ev('d', 'Death', 1900, True)
    for n in range(generations + 1):
        up = [f'f{n + 1}'] if n < generations else []
        t.person(f'p{n}', ['d'], families=[f'f{n}'] if n else [], parents=up)
        if n:
            t.family(f'f{n}', f'p{n}', None, [f'p{n - 1}'])
    t.cite()
    return t


def loaded(t):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d, 'd.json')
        path.write_text(json.dumps({'objects': {k: list(v.values()) for k, v in t.T.items()}}))
        return R.load(path)


def places(t):
    t.T['places']['pl'] = {'handle': 'pl', 'name': {'value': 'San Inventado, Villa Demo'}}
    t.T['events']['fb']['place'] = 'pl'
    return t


class Depth(unittest.TestCase):
    def test_the_walk_reaches_generation_15_and_refuses_16(self):
        t = line(15)
        slots, _ = P.ancestry(t.T, 'p0', 15)
        self.assertEqual(slots[2 ** 15], 'p15')
        with self.assertRaises(R.BadInput):
            P.ancestry(t.T, 'p0', 16)

    def test_help_names_the_handle_and_the_cap(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            R.main(['missing-acts', '--help'])
        text = ' '.join(out.getvalue().split())
        self.assertIn('Gramps id (I0001) or handle', text)
        self.assertIn('0 to 15 (default 12)', text)


class Zero(unittest.TestCase):
    def test_ancestors_hidden_as_private_people_are_said_not_to_have_been_looked_at(self):
        t = tree()
        for key in ('f', 'm', 'g', 'h'):
            t.T['people'][key]['event_ref_list'] = []
        result = M.report(t.T, 'r')
        self.assertEqual((result['ancestors_listed'], result['ancestors_not_listed']), (0, 4))
        self.assertIn('4 ancestor(s) reached are not listed', result['note'])

    def test_the_note_also_goes_to_stderr(self):
        t = tree()
        for key in ('f', 'm', 'g', 'h'):
            t.T['people'][key]['event_ref_list'] = []
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, 'd.json')
            path.write_text(json.dumps({'objects': {k: list(v.values()) for k, v in t.T.items()}}))
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                self.assertEqual(R.main(['missing-acts', str(path), '--root', 'R']), 0)
        self.assertIn('does not mean that no act is missing', err.getvalue())


class ReadCheck(unittest.TestCase):
    def status(self, *args, **kw):
        return RC.status(loaded(places(tree())), *args, **kw)[0]

    def test_a_cited_act_at_the_parish_is_read(self):
        self.assertEqual(self.status('F', 'baptism', 'san inventado'), 'leida')

    def test_another_parish_is_only_possible(self):
        self.assertEqual(self.status('F', 'birth', 'San Otro'), 'posible')

    def test_part_of_a_word_is_not_the_parish(self):
        self.assertEqual(self.status('F', 'birth', 'Invent'), 'posible')

    def test_an_uncited_act_is_missing(self):
        self.assertEqual(self.status('G', 'death', ''), 'falta')

    def test_a_cited_marriage_is_read(self):
        self.assertEqual(self.status('F', 'marriage', ''), 'leida')

    def test_private_and_living_people_are_not_answered(self):
        t = loaded(tree(private=True))
        self.assertEqual(RC.status(t, 'F', 'birth', '')[0], 'excluida')
        self.assertEqual(RC.status(t, 'R', 'birth', '')[0], 'excluida')
        self.assertEqual(RC.status(t, 'NOPE', 'birth', '')[0], 'sin-persona')

    def test_the_command_prints_one_row_each_and_refuses_an_unknown_type(self):
        t = tree()
        with tempfile.TemporaryDirectory() as d:
            dump, rows = Path(d, 'd.json'), Path(d, 'rows.tsv')
            dump.write_text(json.dumps({'objects': {k: list(v.values()) for k, v in t.T.items()}}))
            rows.write_text('person\ttype\tplace\nF\tbirth\t\nG\tdeath\t\n')
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                self.assertEqual(R.main(['read-check', str(dump), '--rows', str(rows)]), 0)
            self.assertEqual([r.split('\t')[3] for r in out.getvalue().splitlines()[1:]], ['leida', 'falta'])
            rows.write_text('person\ttype\nF\tcensus\n')
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(R.main(['read-check', str(dump), '--rows', str(rows)]), 2)


if __name__ == '__main__':
    unittest.main()
