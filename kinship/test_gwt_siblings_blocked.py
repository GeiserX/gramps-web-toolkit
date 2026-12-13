import contextlib, io, json, os, tempfile, unittest
import gwt_siblings as S


def ev(handle, kind, year):
    return {'handle': handle, 'type': kind, 'date': {'year': year, 'dateval': [1, 1, year, False]}}


def person(n, birth, death=True, parents=(), families=()):
    refs = [{'ref': f'b{n}'}] + ([{'ref': f'd{n}'}] if death else [])
    return {'gramps_id': n, 'handle': f'h{n}', 'event_ref_list': refs, 'parent_family_list': list(parents),
            'family_list': list(families), 'primary_name': {'first_name': 'X', 'surname_list': [{'surname': 'Invented'}]}}


def fam(handle, father, mother, kids):
    return {'handle': handle, 'father_handle': f'h{father}' if father else None, 'mother_handle': f'h{mother}' if mother else None,
            'child_ref_list': [{'ref': f'h{k}'} for k in kids], 'event_ref_list': []}


def tree(root_parents=True, root_dead=False):
    # ROOT <- I10 (father), I11 (mother). I10 <- I20, I21 (I21 has a sibling I22, in a family with no parent).
    # I11 <- I30, I06 (born 1950, living). I30 <- I20 (again, one line further up), I05.
    people = [
        person('ROOT', 1990, death=root_dead, parents=['fr'] if root_parents else []),
        person('I10', 1760, parents=['f10']), person('I11', 1762, parents=['f11']),
        person('I20', 1730), person('I21', 1735, parents=['f21']), person('I22', 1738),
        person('I30', 1735, parents=['f30']), person('I06', 1950, death=False), person('I05', 1710),
    ]
    births = {'ROOT': 1990, 'I10': 1760, 'I11': 1762, 'I20': 1730, 'I21': 1735, 'I22': 1738, 'I30': 1735, 'I06': 1950, 'I05': 1710}
    events = []
    for p in people:
        n = p['gramps_id']
        events.append(ev(f'b{n}', 'Birth', births[n]))
        events.append(ev(f'd{n}', 'Death', births[n] + 60))
    families = [fam('fr', 'I10', 'I11', ['ROOT']), fam('f10', 'I20', 'I21', ['I10']), fam('f11', 'I30', 'I06', ['I11']),
                fam('f21', None, None, ['I21', 'I22']), fam('f30', 'I20', 'I05', ['I30'])]
    return {'objects': {'people': people, 'families': families, 'events': events}}


BOOKS = ('book\tfirst_year\tlast_year\ttipo\tplace\tkind\tacceso\n'
         'M1\t1700\t1850\tmatrimonios\t\timagen\tabierto\n'
         'D1\t1700\t1900\tdefunciones\t\tindice\tabierto\n')


class Blocked(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.dump = self.write('dump.json', json.dumps(tree()))
        self.books = self.write('books.tsv', BOOKS)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def test_blocked_requires_an_explicit_root(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = S.main(['--dump', self.dump, '--books', self.books, '--blocked'])
        self.assertEqual(code, 2)
        self.assertIn('--root', err.getvalue())

    def run_cli(self, *extra, dump=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = S.main(['--dump', dump or self.dump, '--books', self.books, '--root', 'ROOT', *extra])
        return code, out.getvalue(), err.getvalue()

    def test_every_blocked_direct_comes_in_one_table_nearest_generation_first(self):
        code, out, err = self.run_cli('--blocked')
        lines = out.splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(lines[0], 'person\tgen\tsibling\tneed\tsubject\tyears\tbook\tkind\taccess')
        owners = [(l.split('\t')[0], l.split('\t')[1]) for l in lines[1:] if not l.startswith('#')]
        self.assertEqual(sorted(set(owners)), [('I21', '2')])
        self.assertIn('# I20 (gen 2): 0 sibling(s), no open book to read', lines)
        self.assertEqual(lines.index('# I20 (gen 2): 0 sibling(s), no open book to read') < lines.index('# I05 (gen 3): 0 sibling(s), no open book to read'), True)
        self.assertFalse([l for l in lines if l.startswith('# I21')])
        self.assertIn('3 direct ancestor(s) with no known parent', err)

    def test_restricted_books_are_printed_as_comments_with_the_ancestor_and_generation(self):
        self.books = self.write('books.tsv', BOOKS + 'MR\t1700\t1850\tmatrimonios\t\timagen\trestringido\n'
                                'MU\t1700\t1850\tmatrimonios\t\timagen\t\n')
        code, out, _ = self.run_cli('--blocked')
        self.assertEqual(code, 0)
        self.assertIn('# I21 (gen 2) cannot be read: I22\tmatrimonios\tI22\t1754-1783\tMR\timagen\trestricted', out)
        self.assertIn('# I21 (gen 2) not proven open: I22\tmatrimonios\tI22\t1754-1783\tMU\timagen\tunknown', out)
        # with only a restricted book the ancestor still has nothing open to read: exit 1
        self.books = self.write('books.tsv', 'book\tfirst_year\tlast_year\ttipo\tplace\tkind\tacceso\n'
                                'MR\t1700\t1850\tmatrimonios\t\timagen\trestringido\n')
        code, out, _ = self.run_cli('--blocked')
        self.assertEqual(code, 1)
        self.assertIn('# I21 (gen 2) cannot be read: I22\tmatrimonios\tI22\t1754-1783\tMR\timagen\trestricted', out)

    def test_the_sibling_of_a_parentless_family_is_found(self):
        _, out, _ = self.run_cli('--blocked')
        self.assertIn('I21\t2\tI22\tmatrimonios\tI22', out)

    def test_an_ancestor_met_on_two_lines_keeps_the_nearest_generation(self):
        _, out, _ = self.run_cli('--blocked')
        self.assertIn('# I20 (gen 2)', out)
        self.assertNotIn('# I20 (gen 3)', out)

    def test_a_possibly_living_ancestor_is_skipped(self):
        _, out, _ = self.run_cli('--blocked')
        self.assertNotIn('I06', out)

    def test_the_root_is_not_listed_when_it_has_no_parent(self):
        path = self.write('alone.json', json.dumps(tree(root_parents=False, root_dead=True)))
        code, out, err = self.run_cli('--blocked', dump=path)
        self.assertEqual((code, out.splitlines()[1:]), (1, []))
        self.assertIn('0 direct ancestor(s)', err)

    def test_max_gen_stops_the_walk(self):
        code, out, err = self.run_cli('--blocked', '--max-gen', '1')
        self.assertEqual((code, out.count('\n')), (1, 1))
        self.assertIn('0 direct ancestor(s)', err)

    def test_json(self):
        code, out, _ = self.run_cli('--blocked', '--json')
        data = json.loads(out)
        self.assertEqual([d['person'] for d in data], ['I20', 'I21', 'I05'])
        self.assertEqual({d['person']: d['generation'] for d in data}, {'I20': 2, 'I21': 2, 'I05': 3})

    def test_person_or_blocked_but_not_both_nor_neither(self):
        self.assertEqual(self.run_cli('--blocked', '--person', 'I10')[0], 2)
        self.assertEqual(self.run_cli()[0], 2)

    def test_the_root_must_be_in_the_dump(self):
        code, _, err = self.run_cli('--blocked', '--root', 'P999999')
        self.assertEqual(code, 2)
        self.assertIn('P999999 is not in the dump', err)

    def test_person_still_works(self):
        code, out, _ = self.run_cli('--person', 'I21')
        self.assertEqual(code, 0)
        self.assertIn('I22', out)


if __name__ == '__main__':
    unittest.main()
