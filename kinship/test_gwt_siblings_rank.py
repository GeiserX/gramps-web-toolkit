"""gwt-siblings --rank on an invented tree: the points of a row, the order and the score column."""
import collections, contextlib, io, json, os, tempfile, unittest
import gwt_siblings as S
import test_gwt_siblings as T
import test_gwt_siblings_blocked as B


class Fake:
    def __init__(self, names):
        self.people = {f'I{i}': {'primary_name': {'surname_list': [{'surname': n}]} if n else {}} for i, n in names.items()}


def row(kind='imagen', need='matrimonios', width=30, sibling='I2'):
    return dict(sibling=sibling, need=need, subject=sibling, window=[1800, 1800 + width], book='B', kind=kind, acceso='open', width=width)


class Points(unittest.TestCase):
    tree = Fake({2: 'Quarvan', 3: ''})

    def points(self, counts, **kw):
        return S.row_score(row(**kw), self.tree, collections.Counter(counts))

    def test_a_wedding_in_an_image_with_a_30_year_window_and_a_unique_surname(self):
        self.assertEqual(self.points({'quarvan': 1}), 20 + 30 + 20 + 20)

    def test_kind_points(self):
        base = self.points({'quarvan': 50}, kind='indice')
        self.assertEqual(self.points({'quarvan': 50}, kind='imagen') - base, 10)
        self.assertEqual(self.points({'quarvan': 50}, kind='transcripcion') - base, 20)
        self.assertEqual(self.points({'quarvan': 50}, kind='otro'), base - 10)

    def test_need_points(self):
        base = self.points({'quarvan': 50}, need='defunciones')
        self.assertEqual(self.points({'quarvan': 50}, need='bautismos') - base, 10)
        self.assertEqual(self.points({'quarvan': 50}, need='matrimonios') - base, 20)

    def test_a_narrower_window_scores_more_and_the_bonus_stops_at_zero(self):
        self.assertEqual(self.points({'quarvan': 50}, width=3) - self.points({'quarvan': 50}, width=30), 9)
        self.assertEqual(self.points({'quarvan': 50}, width=90), self.points({'quarvan': 50}, width=300))
        self.assertEqual(self.points({'quarvan': 50}, width=90) + 30, self.points({'quarvan': 50}, width=0))

    def test_a_rare_surname_scores_more(self):
        self.assertEqual(self.points({'quarvan': 2}) - self.points({'quarvan': 3}), 10)
        self.assertEqual(self.points({'quarvan': 10}) - self.points({'quarvan': 11}), 10)
        self.assertEqual(self.points({'quarvan': 11}) - self.points({'quarvan': 50}), 0)

    def test_no_surname_adds_nothing(self):
        self.assertEqual(S.row_score(row(sibling='I3'), self.tree, collections.Counter({'': 1})), 20 + 30 + 20)

    def test_surnames_are_folded(self):
        self.assertEqual(S.surname_of({'primary_name': {'surname_list': [{'surname': 'QUARVAN'}, {'surname': 'Ostrel'}]}}), 'quarvan ostrel')
        self.assertEqual(S.surname_of({}), '')


class Cli(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        data = T.tree()
        names = {'I1': 'Delmor', 'I2': 'Delmor', 'I3': 'Brenta'}
        for p in data['objects']['people']:
            if p['gramps_id'] in names:
                p['primary_name'] = {'surname_list': [{'surname': names[p['gramps_id']]}]}
        self.dump = self.write('d.json', json.dumps(data))
        self.books = self.write('b.tsv', T.BOOKS)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def run_cli(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = S.main(['--dump', self.dump, '--books', self.books, '--person', 'I1', *extra])
        return code, out.getvalue()

    def test_without_rank_nothing_changes(self):
        code, out = self.run_cli()
        self.assertEqual(out.splitlines()[0], 'sibling\tneed\tsubject\tyears\tbook\tkind\taccess')
        self.assertNotIn('score', out)

    def test_rank_adds_a_score_column_and_orders_by_it(self):
        code, out = self.run_cli('--rank')
        lines = [l for l in out.splitlines() if not l.startswith('#')]
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], 'sibling\tneed\tsubject\tyears\tbook\tkind\taccess\tscore')
        scores = [int(l.split('\t')[-1]) for l in lines[1:]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(len(scores) >= 2)

    def test_rank_keeps_the_same_rows(self):
        _, plain = self.run_cli()
        _, ranked = self.run_cli('--rank')
        self.assertEqual(sorted(l for l in plain.splitlines() if not l.startswith('#') and not l.startswith('sibling')),
                         sorted(l.rsplit('\t', 1)[0] for l in ranked.splitlines() if not l.startswith('#') and not l.startswith('sibling')))

    def test_rank_in_json_carries_the_score(self):
        _, out = self.run_cli('--rank', '--json')
        self.assertTrue(all('score' in r for r in json.loads(out)['queue']))


class Order(unittest.TestCase):
    def test_points_can_reorder_what_row_key_would_put_first(self):
        tree = Fake({2: 'Quarvan'})
        wedding = row(kind='indice', need='matrimonios', width=90)
        death = row(kind='transcripcion', need='defunciones', width=3)
        self.assertEqual(sorted([death, wedding], key=S.row_key)[0]['need'], 'matrimonios')
        out = S.ranked(tree, [wedding, death])
        self.assertEqual([r['need'] for r in out], ['defunciones', 'matrimonios'])
        self.assertTrue(out[0]['score'] > out[1]['score'])

    def test_ties_keep_the_usual_order(self):
        tree = Fake({2: 'Quarvan', 3: 'Quarvan'})
        a, b = row(sibling='I3'), row(sibling='I2')
        self.assertEqual([r['sibling'] for r in S.ranked(tree, [a, b])], ['I2', 'I3'])

    def test_the_input_rows_are_not_changed(self):
        tree = Fake({2: 'Quarvan'})
        r = row()
        S.ranked(tree, [r])
        self.assertNotIn('score', r)


class BlockedRank(unittest.TestCase):
    def test_blocked_rows_are_ranked_per_ancestor_with_a_score_column(self):
        d = tempfile.mkdtemp()
        dump, books = os.path.join(d, 'd.json'), os.path.join(d, 'b.tsv')
        json.dump(B.tree(), open(dump, 'w'))
        open(books, 'w').write('book\tfirst_year\tlast_year\ttipo\tplace\tkind\tacceso\n'
                               'M1\t1700\t1850\tmatrimonios\t\tindice\tabierto\n'
                               'M2\t1750\t1790\tmatrimonios\t\ttranscripcion\tabierto\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = S.main(['--dump', dump, '--books', books, '--blocked', '--root', 'ROOT', '--rank'])
        lines = [l for l in out.getvalue().splitlines() if not l.startswith('#')]
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], 'person\tgen\tsibling\tneed\tsubject\tyears\tbook\tkind\taccess\tscore')
        rows = [l.split('\t') for l in lines[1:]]
        self.assertEqual([r[6] for r in rows], ['M2', 'M1'])
        self.assertEqual([int(r[-1]) for r in rows], sorted((int(r[-1]) for r in rows), reverse=True))


if __name__ == '__main__':
    unittest.main()
