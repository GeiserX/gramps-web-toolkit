import contextlib, io, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_leads as L
import test_gwt_leads as G
from test_gwt_leads import event, tree

TABLE = 'match\tarchive\tseries\tyears\turl\nVillaejemplo\tInvented archive\tDEMO-1\t1800-1900\t' \
        'https://archives.example.org/?p={place}&y={year}\n\tNameless\t\t\t\n'


def placed():
    T = tree()
    T['places'] = {'pl': {'handle': 'pl', 'name': {'value': 'Villaejemplo'}}}
    return T


def make(T, table=None, root='I1'):
    rows = L.leads(T, root, L.DEFAULT_KINDS, 1925)[0]
    return L.fichas(T, rows, table)


class FichaTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)

    def table(self, text=TABLE):
        path = os.path.join(self.td.name, 'a.tsv')
        with open(path, 'w') as f:
            f.write(text)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return L.load_ficha_archives(path), err.getvalue()

    def test_one_ficha_per_act_with_collection_and_stable_key(self):
        table, err = self.table()
        self.assertIn('lines 3', err)
        out = make(placed(), table)
        self.assertEqual(len({r['key'] for r in out}), len(out))
        father = next(r for r in out if r['persons'] == 'I2' and r['act'] == 'baptism')
        self.assertEqual(father['key'], 'I2:baptism:villaejemplo')
        self.assertEqual((father['window_from'], father['window_to']), (1859, 1861))
        self.assertEqual(sorted(father['gaps']), ['birth-uncited', 'branch-end'])
        self.assertEqual((father['series'], father['source']), ('DEMO-1', 'table'))
        self.assertEqual(out, make(placed(), table))

    def test_marriage_names_the_couple_and_bounds_it_by_the_first_child(self):
        T = placed()
        T['families']['f1']['child_ref_list'].append({'ref': 'lo'})
        T['events']['eb9'] = event('eb9', 'Birth', 1880)  # an older child
        r = next(r for r in make(T) if r['persons'] == 'I2+I3')
        self.assertEqual((r['act'], r['window_to'], r['parish_from']), ('marriage', 1880, 'child'))
        self.assertEqual((r['source'], r['archive']), (L.NO_SOURCE, ''))

    def test_window_from_the_children_when_the_person_has_no_year(self):
        T = placed()
        T['events']['eb2'] = event('eb2', 'Birth', None)
        self.assertEqual(L.reading_window(T, T['people']['fa'], 'baptism'), (1835, 1875))
        T['people']['r']['private'] = True
        self.assertEqual(L.reading_window(T, T['people']['fa'], 'baptism'), (None, None))

    def test_missing_file_is_a_warning(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(L.load_ficha_archives(os.path.join(self.td.name, 'none')), {})
        self.assertIn('no such', err.getvalue())

    def test_builtin_catalogue_and_cli(self):
        t = G.LeadsTest('test_id_order_breaks_a_tie_with_the_id')
        t.setUp()
        self.addCleanup(t.tearDown)
        path = t.dump(placed())
        for spec in ('builtin:all', os.path.join(self.td.name, 'none')):
            code, out, err = t.cli('--format', 'ficha', '--archives', spec, '--limit', '2', path)
            self.assertEqual(code, 0, err)
            self.assertEqual(out.splitlines()[0].split('\t'), list(L.FICHA_COLUMNS))
            self.assertEqual(len(out.splitlines()), 3)


if __name__ == '__main__':
    unittest.main()
