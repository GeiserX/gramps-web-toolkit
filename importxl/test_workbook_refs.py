"""Contradictory worksheets, phonetic guides, open birth dates and the two output files. All data invented."""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest, zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_import_excel as X
from test_gwt_import_excel import HEAD, MAP, make_xlsx, of, row, run

MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def cell(ref, text):
    return '<c%s t="inlineStr"><is><t>%s</t></is></c>' % (' r="%s"' % ref if ref else '', text)


class Refs(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def read(self, body, **parts):
        """The rows of a workbook whose sheet holds `body`; parts replaces a whole part of the file."""
        path = os.path.join(self.dir, 'b.xlsx')
        make_xlsx(path, {'People': [], 'Notes': []})
        with zipfile.ZipFile(path) as z:
            members = {n: z.read(n).decode() for n in z.namelist()}
        members['xl/worksheets/sheet1.xml'] = '<worksheet %s><sheetData>%s</sheetData></worksheet>' % (MAIN, body)
        for name, (old, new) in parts.items():
            name = {'workbook': 'xl/workbook.xml', 'rels': 'xl/_rels/workbook.xml.rels', 'shared': 'xl/sharedStrings.xml'}[name]
            self.assertIn(old, members[name])
            members[name] = members[name].replace(old, new)
        with zipfile.ZipFile(path, 'w') as z:
            for name, text in members.items():
                z.writestr(name, text)
        return X.read_workbook(path)

    def refused(self, why, body='', **parts):
        with self.assertRaises(X.MappingError) as e:
            self.read(body, **parts)
        self.assertIn(why, str(e.exception))

    def test_a_row_or_cell_that_appears_twice_is_refused(self):
        self.refused('two rows numbered 2', '<row r="2">%s</row><row r="2">%s</row>' % (cell('A2', 'Ana'), cell('B2', 'Zorvalo')))
        self.refused('two rows numbered 2', '<row r="2"/><row r="1"/><row/>')   # the unnumbered row is also row 2
        self.refused('column 1 twice', '<row r="2">%s%s</row>' % (cell('A2', 'Ana'), cell('A2', 'Eva')))
        self.refused('column 1 twice', '<row r="2">%s%s%s</row>' % (cell('B2', 'x'), cell('A2', 'Ana'), cell('A2', '')))

    def test_a_cell_of_another_row_is_refused(self):
        self.refused('row 2 holds the cell A3', '<row r="2">%s</row>' % cell('A3', 'Ana'))
        self.refused('row 1 holds the cell A7', '<row>%s</row>' % cell('A7', 'Ana'))

    def test_two_sheets_with_one_name_part_or_id_are_refused(self):
        self.refused("two sheets named 'PEOPLE'", workbook=('name="Notes"', 'name="PEOPLE"'))
        self.refused('are the same file', rels=('worksheets/sheet2.xml', '/xl/worksheets/sheet1.xml'))
        self.refused("points 'rId1' at two files", rels=('Id="rId2"', 'Id="rId1"'))

    def test_rows_and_cells_out_of_order_still_read(self):
        got = self.read('<row r="3">%s%s</row><row r="1">%s</row>' % (cell('B3', 'Zorvalo'), cell('A3', 'Ana'), cell(None, 'Given')))
        self.assertEqual(sorted(got), ['Notes', 'People'])

    def test_the_phonetic_guide_is_not_part_of_the_text(self):
        node = X.ET.fromstring('<si %s><r><t>Ana</t></r><rPh sb="0" eb="1"><t>guide</t></rPh><r><t> Maria</t></r></si>' % MAIN)
        self.assertEqual(X.visible_text(node), 'Ana Maria')
        for inline in (True, False):
            text = 'Ana</t><rPh sb="0" eb="1"><t>guide</t></rPh><phoneticPr fontId="1"/><t>'
            if inline:
                got = self.read('<row r="1">%s</row>' % cell('A1', text))
            else:
                got = self.read('<row r="1"><c r="A1" t="s"><v>0</v></c></row>', shared=('</sst>', '<si><t>%s</t></si></sst>' % text))
            self.assertIn('Ana', repr(got))
            self.assertNotIn('guide', repr(got), inline)


class MaybeLiving(unittest.TestCase):
    def held(self, born):
        return len(run([row('Ana', 'Zorvalo', born=born)])[1]['living_held'])

    def test_born_after_a_year_has_no_last_year(self):
        self.assertEqual([self.held(b) for b in ('aft 1850', 'después de 1850', 'bef 1850', 'abt 1850', '1850')], [1, 1, 0, 0, 0])

    def test_a_dated_baptism_still_says_the_person_is_historic(self):
        m = json.loads(json.dumps(MAP))
        m['sheets'][0]['columns']['baptism_date'] = 'Birth place'
        del m['sheets'][0]['columns']['birth_place']
        self.assertEqual(run([row('Ana', 'Zorvalo', born='aft 1850', bplace='1851')], mapping=m)[1]['living_held'], [])
        for born, baptised, want in (('aft 1950', '1851', 1), ('aft 1852', '1851', 1), ('aft 1851', '1851', 0), ('aft 1950', '1951', 1)):
            got = run([row('Ana', 'Zorvalo', born=born, bplace=baptised)], mapping=m)[1]['living_held']
            self.assertEqual(len(got), want, (born, baptised))
        held = run([row('Ana', 'Zorvalo', born='1950', bplace='1951')], mapping=m)[1]['living_held']
        self.assertEqual(held[0]['born'], '1950')   # the report shows the birth, not the baptism


class Output(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(self.enterContext(tempfile.TemporaryDirectory()))
        self.book, self.map = self.at('b.xlsx'), self.at('map.json')
        make_xlsx(self.book, {'People': [HEAD, row('Ana', 'Zorvalo', born='1801')]})
        with open(self.map, 'w', encoding='utf-8') as f:
            json.dump(MAP, f)

    def at(self, name):
        return os.path.join(self.dir, name)

    def cli(self, out, report, *more):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = X.main([self.book, '--mapping', self.map, '--batch', 'b', '--out', out, '--report', report, *more])
        return code, err.getvalue()

    def text(self, name):
        with open(self.at(name), encoding='utf-8') as f:
            return f.read()

    def old(self, *names):
        for n in names:
            with open(self.at(n), 'w', encoding='utf-8') as f:
                f.write('old')

    def test_out_and_report_must_be_two_files(self):
        self.old('x')
        os.symlink(self.at('x'), self.at('link'))
        os.link(self.at('x'), self.at('hard'))
        for a, b in (('new', 'new'), ('new', './new'), ('x', 'link'), ('x', 'hard')):
            code, err = self.cli(self.at(a), os.path.join(self.dir, b), '--force')
            self.assertEqual(code, 2, (a, b))
            self.assertIn('are the same file', err)
        self.assertEqual(self.text('x'), 'old')
        self.assertFalse(os.path.exists(self.at('new')))

    def test_both_files_are_written_through_a_link_with_nothing_left_behind(self):
        self.old('x')
        os.symlink(self.at('x'), self.at('link'))
        before = set(os.listdir(self.dir))
        self.assertEqual(self.cli(self.at('link'), self.at('r.json'), '--force')[0], 0)
        self.assertTrue(os.path.islink(self.at('link')))
        self.assertEqual(json.loads(self.text('x').splitlines()[0])['op'], 'add_person')
        self.assertEqual(json.loads(self.text('r.json'))['people'], 1)
        self.assertEqual(set(os.listdir(self.dir)) - before, {'r.json'})
        self.assertEqual(os.stat(self.at('r.json')).st_mode & 0o777, 0o666 & ~self.umask())
        os.chmod(self.at('r.json'), 0o600)
        self.assertEqual(self.cli(self.at('link'), self.at('r.json'), '--force')[0], 0)
        self.assertEqual(os.stat(self.at('r.json')).st_mode & 0o777, 0o600)

    @staticmethod
    def umask():
        mask = os.umask(0)
        os.umask(mask)
        return mask

    def test_an_error_while_writing_keeps_the_old_files(self):
        self.old('o', 'r')
        before = set(os.listdir(self.dir))
        code, err = self.cli(self.at('o'), os.path.join(self.dir, 'no-folder', 'r'), '--force')
        self.assertEqual(code, 2)
        self.assertIn('cannot write', err)

        with self.staging(fail_at=2):
            self.assertEqual(self.cli(self.at('o'), self.at('r'), '--force')[0], 2)
        run = subprocess.run([sys.executable, X.__file__, self.book, '--mapping', self.map, '--batch', 'b', '--force', '--out', '/dev/stdout',
                              '--report', os.path.join(self.dir, 'no-folder', 'r')], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout), (2, ''))   # the report could not be staged, so stdout got nothing
        self.assertEqual((self.text('o'), self.text('r')), ('old', 'old'))
        self.assertEqual(set(os.listdir(self.dir)), before)

    @contextlib.contextmanager
    def staging(self, fail_at=None):
        """Record the mode of each staged file while it is written, and fail on the fail_at-th."""
        real, self.modes = os.fdopen, []

        def fdopen(fd, *a, **k):
            self.modes.append(os.fstat(fd).st_mode & 0o777)
            f = real(fd, *a, **k)
            if len(self.modes) == fail_at:
                f.write = mock.Mock(side_effect=OSError('No space left on device'))
            return f
        with mock.patch.object(X.os, 'fdopen', fdopen):
            yield

    def main(self, out, report, *more):
        with contextlib.redirect_stderr(io.StringIO()):
            return X.main([self.book, '--mapping', self.map, '--batch', 'b', '--out', out, '--report', report, *more])

    def test_a_staged_file_is_private_until_it_takes_its_name(self):
        self.old('private')
        os.chmod(self.at('private'), 0o600)
        mask = os.umask(0o022)
        try:
            with self.staging():
                self.assertEqual(self.cli(self.at('private'), self.at('new'), '--force')[0], 0)
        finally:
            os.umask(mask)
        self.assertEqual(self.modes, [0o600, 0o600])
        self.assertEqual([os.stat(self.at(n)).st_mode & 0o777 for n in ('private', 'new')], [0o600, 0o644])
        os.chmod(self.at('private'), 0o640)
        self.assertEqual(self.cli(self.at('private'), self.at('new'), '--force')[0], 0)
        self.assertEqual(os.stat(self.at('private')).st_mode & 0o777, 0o640)

    def redirected(self, *args, mode='w'):
        """(what a run left in the file its stdout goes to, its stderr)."""
        with open(self.at('redirected'), mode, encoding='utf-8') as f:
            r = subprocess.run([sys.executable, X.__file__, self.book, '--mapping', self.map, '--batch', 'b', '--force', *args],
                               stdout=f, stderr=subprocess.PIPE, text=True, check=True, env={**os.environ, 'PYTHONIOENCODING': 'latin-1'})
        return self.text('redirected'), r.stderr

    def test_stdout_holds_the_json_and_nothing_else(self):
        make_xlsx(self.book, {'People': [HEAD, row('Ana', 'Zorvalo Łem', born='1801')]})
        self.assertEqual(self.cli(self.at('ops'), self.at('rep'))[0], 0)
        open(self.at('redirected'), 'w', encoding='utf-8').close()
        os.link(self.at('redirected'), self.at('redirected-link'))
        for args, want in ((('--out', '/dev/stdout'), 'ops'), (('--out', self.at('ops2'), '--report', '/dev/stdout'), 'rep'),
                           (('--out', self.at('redirected')), 'ops'), (('--out', self.at('redirected-link')), 'ops')):
            got, err = self.redirected(*args)
            self.assertEqual(got, self.text(want), args)
            self.assertIn('rows 1 | people 1', err)
        with open(self.at('redirected'), 'w', encoding='utf-8') as f:
            both = subprocess.run([sys.executable, X.__file__, self.book, '--mapping', self.map, '--batch', 'b', '--force',
                                   '--out', '/dev/stdout', '--report', self.at('redirected')], stdout=f, stderr=subprocess.PIPE, text=True)
        self.assertEqual((both.returncode, self.text('redirected')), (2, ''))
        self.assertIn('are the same file', both.stderr)
        self.old('redirected')
        self.assertEqual(self.redirected('--out', '/dev/stdout', mode='a')[0], 'old' + self.text('ops'))
        piped = subprocess.run([sys.executable, X.__file__, self.book, '--mapping', self.map, '--batch', 'b', '--force', '--out', '/dev/stdout'],
                               capture_output=True, check=True)
        self.assertEqual(piped.stdout.decode(), self.text('ops'))

    def test_the_counts_stay_on_stdout_for_ordinary_files(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.main(self.at('o'), self.at('r')), 0)
        self.assertIn('rows 1 | people 1', out.getvalue())

    def test_a_device_is_written_and_not_replaced(self):
        self.assertEqual(self.cli('/dev/null', self.at('r.json'), '--force')[0], 0)
        self.assertFalse(os.path.isfile('/dev/null'))
        self.assertEqual(json.loads(self.text('r.json'))['people'], 1)


if __name__ == '__main__':
    unittest.main()
