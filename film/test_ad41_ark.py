"""The cote to ark map: record it once, then ask for the manifest address without opening the viewer."""
import json
import os
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock, TestCase

import gwt_ad41 as A

COTE = 'DEMO-900/6'
ARK = 'vtaDEMO1234'


def run(argv, tmp):
    said, wrote = StringIO(), StringIO()
    with mock.patch.dict(os.environ, {'GWT_STATE_DIR': str(tmp)}), redirect_stdout(said), redirect_stderr(wrote):
        code = A.main(argv)
    return code, said.getvalue(), wrote.getvalue()


class Arks(TestCase):
    def test_a_recorded_cote_gives_back_the_manifest_address(self):
        tmp = Path(tempfile.mkdtemp())
        code, out, _ = run(['ark', '--cote', COTE, '--ark', ARK], tmp)
        self.assertEqual(code, 0)
        self.assertIn('added', out)
        code, out, err = run(['ark', '--cote', COTE], tmp)
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), f'https://www.archives41.fr/ark:/57457/{ARK}/manifest')
        self.assertEqual(err, '')

    def test_the_same_pair_twice_is_not_written_twice(self):
        tmp = Path(tempfile.mkdtemp())
        run(['ark', '--cote', COTE, '--ark', ARK, '--fecha', '2026-12-28'], tmp)
        code, out, _ = run(['ark', '--cote', COTE, '--ark', ARK], tmp)
        self.assertEqual(code, 0)
        self.assertIn('already', out)
        rows = [l for l in (tmp / 'arks.tsv').read_text(encoding='utf-8').splitlines() if l.strip()]
        self.assertEqual(rows, ['cote\tark\trecorded', f'{COTE}\t{ARK}\t2026-12-28'])

    def test_another_ark_for_the_same_cote_is_a_conflict_and_writes_nothing(self):
        tmp = Path(tempfile.mkdtemp())
        run(['ark', '--cote', COTE, '--ark', ARK, '--fecha', '2026-12-28'], tmp)
        before = (tmp / 'arks.tsv').read_text(encoding='utf-8')
        code, out, err = run(['ark', '--cote', COTE, '--ark', 'vtaOTRO9999'], tmp)
        self.assertEqual(code, 1)
        self.assertIn('already carries another ark', err)
        self.assertEqual((tmp / 'arks.tsv').read_text(encoding='utf-8'), before)

    def test_a_cote_with_no_ark_is_named_and_is_not_a_manifest(self):
        tmp = Path(tempfile.mkdtemp())
        code, out, err = run(['ark', '--cote', COTE], tmp)
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('has no ark recorded', err)

    def test_an_ark_that_is_not_an_ark_is_refused_before_writing(self):
        tmp = Path(tempfile.mkdtemp())
        code, _, err = run(['ark', '--cote', COTE, '--ark', '57457/6'], tmp)
        self.assertEqual(code, 2)
        self.assertIn('--ark vta', err)
        self.assertFalse((tmp / 'arks.tsv').exists())

    def test_a_malformed_map_row_stops_the_read(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / 'arks.tsv').write_text('cote\tark\trecorded\nDEMO-900/6\tvtaDEMO1234\n', encoding='utf-8')
        code, _, err = run(['ark', '--cote', COTE], tmp)
        self.assertEqual(code, 2)
        self.assertIn('is not cote, ark and date', err)

    def test_a_row_with_three_cells_but_a_bad_ark_or_cote_stops_the_read(self):
        for bad in ('DEMO-900/6\tno-es-un-ark\t2026-12-28', '900\tvtaDEMO1234\t2026-12-28'):
            tmp = Path(tempfile.mkdtemp())
            (tmp / 'arks.tsv').write_text('cote\tark\trecorded\n' + bad + '\n', encoding='utf-8')
            code, out, err = run(['ark', '--cote', COTE], tmp)
            self.assertEqual(code, 2, bad)
            self.assertIn('is not cote, ark and date', err)

    def test_the_json_carries_the_manifest_and_the_file(self):
        tmp = Path(tempfile.mkdtemp())
        code, out, _ = run(['ark', '--cote', COTE, '--ark', ARK, '--fecha', '2026-12-28', '--json'], tmp)
        self.assertEqual(code, 0)
        got = json.loads(out)
        self.assertEqual(got['resultado'], 'added')
        self.assertEqual(got['manifiesto'], f'https://www.archives41.fr/ark:/57457/{ARK}/manifest')
        self.assertTrue(got['fichero'].endswith('arks.tsv'))

    def test_a_date_that_is_not_a_date_is_refused(self):
        tmp = Path(tempfile.mkdtemp())
        code, _, err = run(['ark', '--cote', COTE, '--ark', ARK, '--fecha', '28/12/2026'], tmp)
        self.assertEqual(code, 2)
        self.assertIn('--fecha', err)
