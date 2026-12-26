import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gwt_geneanet import main, parse_results_line

TREE = 'https://gw.geneanet.org/arbol-sintetico?lang=es&n=almarzo&p=zorvalo'
ARCHIVE = 'https://es.geneanet.org/cercles/view/colficticio/42'


class CompareSpanish(unittest.TestCase):
    def test_spanish_tree_spouse_and_generic_date_without_inferring_an_event(self):
        row = parse_results_line(f'ALMARZO Zorvalo Cónyuge : BRINEDA Quirell Árbol de arbol-sintetico Fecha 1811 Villazul | {TREE}', 'uno')
        self.assertTrue(row['structured'])
        self.assertEqual((row['name'], row['spouse'], row['owner'], row['source']),
                         ('ALMARZO Zorvalo', 'BRINEDA Quirell', 'arbol-sintetico', 'family tree'))
        self.assertEqual((row['event'], row['year'], row['place']), ('Fecha', 1811, 'Villazul'))
        self.assertEqual(row['warnings'], [])

    def test_spanish_archive_collection_and_explicit_event_keep_their_levels(self):
        row = parse_results_line(f'ALMARZO Zorvalo Archivos : Partidas ficticias, 1750-1900 Matrimonio 1811 Villazul | {ARCHIVE}', 'uno')
        self.assertEqual((row['source'], row['collection']), ('archives', 'Partidas ficticias, 1750-1900'))
        self.assertEqual((row['event'], row['year'], row['place']), ('Matrimonio', 1811, 'Villazul'))

    def test_secondary_spanish_date_remains_generic(self):
        row = parse_results_line(f'ALMARZO Zorvalo Archivos : Partidas ficticias Nacimiento 1811 Villazul Fecha 1812 Almarzo | {ARCHIVE}', 'uno')
        self.assertEqual((row['event'], row['place']), ('Nacimiento', 'Villazul'))
        self.assertEqual(row['extra'], {'event': 'Fecha', 'year': 1812, 'place': 'Almarzo'})

    def test_compare_keeps_one_row_per_identical_url_and_each_label(self):
        with TemporaryDirectory() as tmp:
            paths = [Path(tmp, f'{label}.txt') for label in ('uno', 'dos', 'tres')]
            for path, name in zip(paths, ('Brineda', 'Quirell', 'Almarzo')):
                path.write_text(f'ALMARZO Zorvalo Cónyuge : {name} Árbol de arbol-sintetico | {TREE}\n', encoding='utf-8')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(['compare', *(str(path) for path in paths)])
        self.assertEqual(code, 0)
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['found_by'], ['uno', 'dos', 'tres'])
        self.assertTrue(rows[0]['structured'])
