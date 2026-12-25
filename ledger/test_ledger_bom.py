"""A ledger that starts with a byte order mark (a spreadsheet saved it) is read as the same ledger. Every person
and source below is invented."""
import hashlib
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import gwt_ledger as L

BOM = '\ufeff'
ROW = 'xp-301\tXP\tarchivo-quarvan\tquarvan bautismo 1850\t2026-01-01\tnone\t\tlane-a\t\t'


class ByteOrderMarkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name).resolve() / 'buscado.tsv'

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = L.main(['--ledger', str(self.path), '--ledger-dir', '', *args])
        return code, out.getvalue(), err.getvalue()

    def add(self):
        return self.cli('add', '--person', 'xp-302', '--source', 'archivo-quarvan', '--query', 'Quarvan Delmor boda 1875',
                        '--result', 'hit', '--date', '2026-12-01', '--agent', 'lane-a', '--new-source')

    def write(self, header=L.COLUMNS, rows=(ROW,)):
        self.path.write_text(BOM + '\t'.join(header) + '\n' + ''.join(r + '\n' for r in rows), encoding='utf-8')

    def test_the_header_of_a_ledger_with_a_mark_is_not_a_data_row(self):
        self.write(rows=())
        self.assertEqual(L._raw_rows(str(self.path)), [])
        self.write()
        rows = L._raw_rows(str(self.path))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['person_key'], 'xp-301')

    def test_a_search_is_found_in_a_ledger_with_a_mark_and_nothing_is_warned(self):
        self.write()
        code, out, err = self.cli('check', '--person', 'xp-301', '--source', 'archivo-quarvan',
                                  '--query', 'quarvan bautismo 1850')
        plain = self.path.read_text(encoding='utf-8-sig')
        self.path.write_text(plain, encoding='utf-8')
        self.assertEqual((code, out, err), self.cli('check', '--person', 'xp-301', '--source', 'archivo-quarvan',
                                                    '--query', 'quarvan bautismo 1850'))
        self.assertEqual(err, '')

    def test_the_first_row_of_a_ledger_with_a_mark_and_no_header_keeps_its_id_and_its_void(self):
        line = BOM + ROW.replace('\tnone\t', '\thit\t')
        self.path.write_text(line + '\n', encoding='utf-8')
        row_id = hashlib.sha1((line + '\t1').encode('utf-8')).hexdigest()[:12]  # the id a void written earlier names
        lanes = self.path.parent / 'lanes'
        lanes.mkdir()
        (lanes / 'lane-a.tsv').write_text(
            '\t'.join(L.COLUMNS) + '\n' + 'xp-301\tXP\tarchivo-quarvan\tquarvan bautismo 1850\t2026-01-02\tvoid\tvoids '
            + row_id + '; misread\tlane-a\t\t\n', encoding='utf-8')
        err = io.StringIO()
        with redirect_stderr(err):
            rows = L.live([r for p in L.ledger_paths(str(self.path), str(lanes)) for r in L.read_rows(p)])
        self.assertEqual((rows, err.getvalue()), ([], ''))

    def test_an_add_keeps_one_header_and_every_row(self):
        self.write()
        code, _, err = self.add()
        self.assertEqual(code, 0, err)
        lines = self.path.read_text(encoding='utf-8-sig').splitlines()
        self.assertEqual(lines[0].split('\t'), list(L.COLUMNS))
        self.assertEqual([line.split('\t')[0] for line in lines[1:]], ['xp-301', 'xp-302'])
        self.assertEqual(sum(1 for line in lines if line.lstrip(BOM).startswith('person_key\t')), 1)

    def test_a_header_with_a_mark_that_the_tool_does_not_know_is_still_refused_on_a_write(self):
        self.write(header=L.COLUMNS + ('extra',))
        before = self.path.read_bytes()
        code, _, err = self.add()
        self.assertEqual(code, 2, err)
        self.assertIn('unsupported ledger header', err)
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_legacy_header_with_a_mark_is_upgraded_like_one_without(self):
        self.write(header=L.LEGACY_COLUMNS, rows=('xp-303\tXP\tarchivo-quarvan\told\t2026-01-01\tnone\t\tlane',))
        code, _, err = self.add()
        self.assertEqual(code, 0, err)
        lines = self.path.read_text(encoding='utf-8-sig').splitlines()
        self.assertEqual(lines[0].split('\t'), list(L.COLUMNS))
        self.assertEqual(len(lines), 3)


if __name__ == '__main__':
    unittest.main()
