"""The film to ark map: record it once, then build the viewer address from the film alone."""
import json
import os
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock, TestCase

import gwt_film as F

FILM = 'DEMO004444232'
ARK = '3:1:DEMO-AAAA'


def run(argv, tmp):
    said, wrote = StringIO(), StringIO()
    with mock.patch.dict(os.environ, {'GWT_STATE_DIR': str(tmp)}), redirect_stdout(said), redirect_stderr(wrote):
        try:
            code = F.main(argv)
        except SystemExit as exc:  # the tool refuses with SystemExit, as the rest of gwt-film does
            code = exc.code if isinstance(exc.code, int) else 1
            if isinstance(exc.code, str):
                wrote.write(exc.code)
    return code, said.getvalue(), wrote.getvalue()


class FilmArk(TestCase):
    def test_a_recorded_film_gives_its_ark_and_the_viewer_address_needs_no_ark(self):
        tmp = Path(tempfile.mkdtemp())
        code, out, _ = run(['ark', '--film', FILM, '--ark', ARK], tmp)
        self.assertEqual(code, 0)
        self.assertIn('added', out)
        code, out, _ = run(['ark', '--film', FILM], tmp)
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), ARK)
        code, out, _ = run(['fsview', '--film', FILM, '--image', '66'], tmp)
        self.assertIn(f'https://www.familysearch.org/ark:/61903/{ARK}?i=65', out)
        self.assertEqual(code, 1, 'sin arkmap que lo compruebe, fsview sale con 1, como antes')

    def test_the_same_pair_twice_is_not_written_twice(self):
        tmp = Path(tempfile.mkdtemp())
        run(['ark', '--film', FILM, '--ark', ARK, '--fecha', '2026-12-28'], tmp)
        code, out, _ = run(['ark', '--film', FILM, '--ark', ARK], tmp)
        self.assertEqual(code, 0)
        self.assertIn('already', out)
        rows = [l for l in (tmp / 'film-arks.tsv').read_text(encoding='utf-8').splitlines() if l.strip()]
        self.assertEqual(rows, ['film\tark\trecorded', f'{FILM}\t{ARK}\t2026-12-28'])

    def test_another_ark_for_the_same_film_is_a_conflict_and_writes_nothing(self):
        tmp = Path(tempfile.mkdtemp())
        run(['ark', '--film', FILM, '--ark', ARK, '--fecha', '2026-12-28'], tmp)
        before = (tmp / 'film-arks.tsv').read_text(encoding='utf-8')
        code, out, err = run(['ark', '--film', FILM, '--ark', '3:1:DEMO-BBBB'], tmp)
        self.assertEqual(code, 1)
        self.assertIn('already carries another ark', out + err)
        self.assertEqual((tmp / 'film-arks.tsv').read_text(encoding='utf-8'), before)

    def test_a_film_with_no_ark_is_named(self):
        tmp = Path(tempfile.mkdtemp())
        code, out, err = run(['ark', '--film', FILM], tmp)
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('has no ark recorded', out + err)

    def test_fsview_without_ark_or_film_says_what_it_needs(self):
        tmp = Path(tempfile.mkdtemp())
        code, out, err = run(['fsview', '--image', '66'], tmp)
        self.assertEqual(code, 1)
        self.assertIn('give --ark, or --film', out + err)

    def test_a_malformed_map_row_stops_the_read(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / 'film-arks.tsv').write_text('film\tark\trecorded\nDEMO004444232\t3:1:DEMO-AAAA\n', encoding='utf-8')
        code, out, err = run(['ark', '--film', FILM], tmp)
        self.assertEqual(code, 1)
        self.assertIn('not film, ark and date', out + err)

    def test_a_row_with_three_cells_but_a_bad_ark_or_film_stops_the_read(self):
        for bad in ('DEMO004444232\tno-es-un-ark\t2026-12-28', 'DGS 1\t3:1:DEMO-AAAA\t2026-12-28'):
            tmp = Path(tempfile.mkdtemp())
            (tmp / 'film-arks.tsv').write_text('film\tark\trecorded\n' + bad + '\n', encoding='utf-8')
            code, out, err = run(['ark', '--film', FILM], tmp)
            self.assertEqual(code, 1, bad)
            self.assertIn('not film, ark and date', out + err)

    def test_a_date_that_is_not_a_date_is_refused(self):
        tmp = Path(tempfile.mkdtemp())
        code, out, err = run(['ark', '--film', FILM, '--ark', ARK, '--fecha', '28/12/2026'], tmp)
        self.assertEqual(code, 1)
        self.assertIn('--fecha goes as', out + err)
        self.assertFalse((tmp / 'film-arks.tsv').exists())

    def test_the_json_carries_the_ark_and_the_file(self):
        tmp = Path(tempfile.mkdtemp())
        code, out, _ = run(['ark', '--film', FILM, '--ark', ARK, '--fecha', '2026-12-28', '--json'], tmp)
        self.assertEqual(code, 0)
        got = json.loads(out)
        self.assertEqual((got['film'], got['ark'], got['resultado']), (FILM, ARK, 'added'))
        self.assertTrue(got['fichero'].endswith('film-arks.tsv'))
