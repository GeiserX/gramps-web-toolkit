import gzip, io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_consulta import main

def person(pid, first, parents=(), families=(), events=True):
    return {'gramps_id': pid, 'handle': 'h' + pid, 'private': False,
            'primary_name': {'first_name': first, 'surname_list': [{'surname': 'Inventado', 'primary': True}]},
            'event_ref_list': [{'ref': 'eb', 'role': 'Primary'}, {'ref': 'ed', 'role': 'Primary'}] if events else [],
            'family_list': list(families), 'parent_family_list': list(parents)}

def family(fid, father, mother, children):
    return {'handle': fid, 'gramps_id': fid, 'father_handle': 'h' + father if father else None,
            'mother_handle': 'h' + mother if mother else None,
            'child_ref_list': [{'ref': 'h' + c} for c in children], 'event_ref_list': []}

# R is the root. Up: I0002/I0003 (F1), I0004/I0005 (F2), I0006/I0007 (F3). Side: uncle I0008 (F2), his child I0009 (F4).
# The mother I0003 has no events, so she counts as possibly living; her father I0015 is above her. Down: I0011 (F5). Apart: I0013. Possibly living: I0014 (no events).
DUMP = {'objects': {
    'people': [
        person('R0001', 'Raiz', parents=['F1'], families=['F5']),
        person('I0002', 'Padre', parents=['F2'], families=['F1']),
        person('I0003', 'Madre', parents=['F6'], families=['F1'], events=False),
        person('I0015', 'Abuelo materno', families=['F6']),
        person('I0004', 'Abuelo', parents=['F3'], families=['F2']),
        person('I0005', 'Abuela', families=['F2']),
        person('I0006', 'Bisabuelo', families=['F3']),
        person('I0007', 'Bisabuela', families=['F3']),
        person('I0008', 'Tio', parents=['F2'], families=['F4']),
        person('I0009', 'Prima', parents=['F4']),
        person('I0010', 'Esposa del tio', families=['F4']),
        person('I0011', 'Hijo', parents=['F5'], families=['F7']),
        person('I0012', 'Pareja', families=['F5']),
        person('I0016', 'Nieto', parents=['F7']),
        person('I0013', 'Ajeno'),
        person('I0014', 'Joven', parents=['F1'], events=False),
    ],
    'families': [
        family('F1', 'I0002', 'I0003', ['R0001', 'I0014']),
        family('F2', 'I0004', 'I0005', ['I0002', 'I0008']),
        family('F3', 'I0006', 'I0007', ['I0004']),
        family('F4', 'I0008', 'I0010', ['I0009']),
        family('F5', 'R0001', 'I0012', ['I0011']),
        family('F6', 'I0015', None, ['I0003']),
        family('F7', 'I0011', None, ['I0016']),
    ],
    'events': [
        {'handle': 'eb', 'type': 'Birth', 'date': {'year': 1750, 'dateval': [1, 1, 1750, False], 'text': '1750'}},
        {'handle': 'ed', 'type': 'Death', 'date': {'year': 1800, 'dateval': [1, 1, 1800, False], 'text': '1800'}},
    ],
    'places': [], 'citations': [], 'sources': [], 'media': [], 'notes': [], 'repositories': [], 'tags': [],
}}

def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Ancestro(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.NamedTemporaryFile(suffix='.json.gz', delete=False)
        cls.tmp.write(gzip.compress(json.dumps(DUMP).encode()))
        cls.tmp.close()
        cls.path = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        os.unlink(cls.path)

    def ask(self, pid, raiz='R0001'):
        return run(['--dump', self.path, '--ancestro', pid, '--raiz', raiz])

    def test_a_great_grandparent_is_direct_with_the_chain_of_families(self):
        code, out, _ = self.ask('I0006')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), 'I0006\tDIRECTO\tR0001 > F1 > I0002 > F2 > I0004 > F3 > I0006')

    def test_an_uncle_is_collateral_through_the_shared_ancestor(self):
        code, out, _ = self.ask('I0008')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), 'I0008\tCOLATERAL\tR0001 > F1 > I0002 > F2 > I0004 > F2 > I0008')

    def test_a_cousin_is_collateral_two_steps_below_the_shared_ancestor(self):
        code, out, _ = self.ask('I0009')
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('I0009\tCOLATERAL\t'), out)
        self.assertTrue(out.strip().endswith('I0004 > F2 > I0008 > F4 > I0009'), out)

    def test_a_child_is_a_descendant_with_the_full_chain(self):
        code, out, _ = self.ask('I0011')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), 'I0011\tDESCENDIENTE\tR0001 > F5 > I0011')

    def test_a_grandchild_is_a_descendant_with_each_family_in_place(self):
        code, out, _ = self.ask('I0016')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), 'I0016\tDESCENDIENTE\tR0001 > F5 > I0011 > F7 > I0016')

    def test_an_unrelated_person_has_no_connection_and_exits_1(self):
        code, out, _ = self.ask('I0013')
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), 'I0013\tSIN CONEXION')

    def test_the_root_is_the_root(self):
        code, out, _ = self.ask('R0001')
        self.assertEqual((code, out.strip().split('\t')[1]), (0, 'RAIZ'))

    def test_a_possibly_living_person_gets_only_the_mark(self):
        code, out, _ = self.ask('I0014')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), 'I0014 (posiblemente vivo)')

    def test_a_possibly_living_person_inside_a_chain_is_marked(self):
        code, out, _ = self.ask('I0015')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), 'I0015\tDIRECTO\tR0001 > F1 > I0003 (posiblemente vivo) > F6 > I0015')

    def test_an_unknown_id_exits_1(self):
        code, _, err = self.ask('I9999')
        self.assertEqual(code, 1)
        self.assertIn('I9999', err)

    def test_ancestor_query_requires_an_explicit_root(self):
        code, _, err = run(['--dump', self.path, '--ancestro', 'I0002'])
        self.assertEqual(code, 2)
        self.assertIn('--raiz', err)

if __name__ == '__main__':
    unittest.main()
