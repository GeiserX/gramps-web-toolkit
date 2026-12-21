"""Synthetic locator examples, with no access to a site or family data."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from types import SimpleNamespace
import unittest

from gwt_fetch import murcia_cite as mc

URL = 'https://archivo.murcia.es/fondos/viewer.vm?id=1234567&view=archivo&lang=es'


class MurciaCite(unittest.TestCase):
    def test_cli_keeps_manual_page_separate_from_book_url(self):
        a = SimpleNamespace(visor=URL, cota='RD 123', pagina=12, total=15)
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(mc.run(a), 0)
        result = json.loads(out.getvalue())
        self.assertEqual((result['visor'], result['pagina_visor'], result['total_paginas_visor']), (URL, 12, 15))
        self.assertEqual((result['cota'], result['modo']), ('RD 123', 'cita_manual'))
        self.assertIs(result['metadatos_verificados'], False)
        self.assertIs(result['descarga_verificada'], False)
        self.assertNotIn('folio', result)

    def test_untrusted_or_ambiguous_viewer_urls_are_rejected(self):
        for url in (URL.replace('https:', 'http:'), URL.replace('archivo.murcia.es', 'archivo.murcia.es@evil.example'),
                    URL.replace('viewer.vm', 'pdf.raw'), URL+'#12', URL.replace('view=archivo', 'id=2222'),
                    URL.replace('lang=es', 'page=12'), URL.replace('1234567', '123'), '\t'+URL,
                    URL.replace('lang=es', 'lang=')):
            with self.subTest(url=url), self.assertRaises(ValueError):
                mc.citation(url, 'RD 123', 12, 15)

    def test_wrong_page_range_or_non_cota_is_rejected(self):
        for ref, page, total in (('RD 123', 16, 15), ('RD 123', 0, 15), ('RD 123', True, 15),
                                 ('RD 123', 1, 10001), ('folio 12v', 1, 15), ('RD 123\n', 1, 15)):
            with self.subTest(ref=ref, page=page, total=total), self.assertRaises(ValueError):
                mc.citation(URL, ref, page, total)

    def test_invalid_cli_emits_no_partial_record(self):
        a = SimpleNamespace(visor=URL, cota='RD 123', pagina=16, total=15)
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            self.assertEqual(mc.run(a), 2)
        self.assertEqual(out.getvalue(), '')
