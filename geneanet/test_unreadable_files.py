"""A dump cut short and a verdicts file of another shape are bad input: one line on stderr, exit code 2, no
traceback. Invented data."""
import contextlib, gzip, io, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_geneanet as g
from test_gwt_geneanet import FAMS, FX, PEOPLE


def talk(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = g.main(argv)
    return code, out.getvalue(), err.getvalue()


class UnreadableFiles(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            g.main(['parse', os.path.join(FX, 'marriage_en.html')])
        self.records = os.path.join(self.dir, 'r.jsonl')
        with open(self.records, 'w', encoding='utf-8') as f:
            f.write(out.getvalue())
        self.whole = gzip.compress(json.dumps({'tree': 't', 'objects': {'people': PEOPLE, 'families': FAMS,
                                                                        'citations': []}}).encode())

    def write(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, 'wb') as f:
            f.write(data)
        return path

    def refused(self, argv, *words):
        code, out, err = talk(argv)
        self.assertEqual((code, out), (2, ''), err)
        self.assertEqual(len(err.splitlines()), 1, err)
        self.assertTrue(err.startswith('gwt-geneanet: '), err)
        for word in words:
            self.assertIn(word, err)

    def test_a_whole_gzip_dump_is_read(self):
        code, out, err = talk(['match', '--dump', self.write('d.json.gz', self.whole), '--records', self.records])
        self.assertEqual(code, 0, err)
        self.assertIn('results', json.loads(out))

    def test_a_gzip_dump_cut_short_is_one_line_and_exit_code_2(self):
        for cut in (len(self.whole) // 2, len(self.whole) - 4, 12):
            with self.subTest(cut=cut):
                dump = self.write('d.json.gz', self.whole[:cut])
                self.refused(['match', '--dump', dump, '--records', self.records], 'cut short or damaged')
                self.refused(['gaps', '--dump', dump, '--surnames', 'Ormond'], 'cut short or damaged')

    def test_a_gzip_dump_damaged_inside_is_one_line_and_exit_code_2(self):
        damaged = bytearray(self.whole)
        for at in range(12, 40):
            damaged[at] ^= 0xFF
        self.refused(['match', '--dump', self.write('d.json.gz', bytes(damaged)), '--records', self.records])

    def test_a_verdicts_file_of_another_shape_is_one_line_and_exit_code_2(self):
        for text in ('{}', 'null', '[]', '{"results": {}}', '{"results": null}', '7'):
            with self.subTest(text=text):
                verdicts = self.write('v.json', text.encode())
                self.refused(['export', '--records', self.records, '--verdicts', verdicts], 'v.json', 'not a verdicts file')

    def test_a_result_that_is_not_an_object_is_one_line_and_no_half_table(self):
        for text in ('{"results": [null]}', '{"results": [7]}', '{"results": [{"record_id": "x"}, "y"]}',
                     '{"results": [[]]}'):
            with self.subTest(text=text):
                verdicts = self.write('v.json', text.encode())
                self.refused(['export', '--records', self.records, '--verdicts', verdicts], 'v.json',
                             'a result is not an object')

    def test_records_or_verdicts_of_another_shape_are_one_line_and_no_half_table(self):
        with open(self.records, encoding='utf-8') as f:
            record = json.loads(f.readline())
        good = self.write('good.json', b'{"results": []}')
        cut = {k: v for k, v in record.items() if k != 'record_id'}
        for name, lines, verdicts in (
                ('null.jsonl', [record, None], good), ('number.jsonl', [7], good), ('cut.jsonl', [cut], good),
                ('list-id.jsonl', [dict(record, record_id=['a'])], good),
                ('r.jsonl', [record], self.write('list-id.json', b'{"results": [{"record_id": ["a"]}]}'))):
            with self.subTest(records=name, verdicts=os.path.basename(verdicts)):
                path = self.write(name, '\n'.join(json.dumps(line) for line in lines).encode())
                self.refused(['export', '--records', path, '--verdicts', verdicts], name, os.path.basename(verdicts),
                             'are not the records')

    def test_a_good_export_still_writes_the_header_and_its_rows(self):
        with open(self.records, encoding='utf-8') as f:
            record = json.loads(f.readline())
        verdicts = self.write('v.json', json.dumps({'results': [{'record_id': record['record_id'], 'verdict': 'new',
                                                                 'why': 'not in the tree'}]}).encode())
        code, out, err = talk(['export', '--records', self.records, '--verdicts', verdicts])
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertEqual(lines[0], ','.join(g.COLUMNS))
        self.assertEqual(len(lines), 2)
        self.assertIn('new,not in the tree', lines[1])

    def test_a_verdicts_file_with_no_verdict_still_exports_the_header(self):
        verdicts = self.write('v.json', b'{"results": []}')
        code, out, err = talk(['export', '--records', self.records, '--verdicts', verdicts])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines()[0], ','.join(g.COLUMNS))


if __name__ == '__main__':
    unittest.main()
