"""Offline routing with invented viewer identifiers; no network or account data."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

from gwt_fetch import archive_route as route

AD41 = 'https://www.archives41.fr/ark:/57457/vta1234abcd/manifest'
AD37 = 'https://archives.touraine.fr/iiif/ark:/37621/AB12CD34EF56/manifest.json'
MURCIA = 'https://archivo.murcia.es/fondos/viewer.vm?id=1234567&view=archivo&lang=es'


class ArchiveRoute(unittest.TestCase):
    def invoke(self, url):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()), \
                patch('socket.create_connection', side_effect=AssertionError('must not connect')), \
                patch('socket.getaddrinfo', side_effect=AssertionError('must not resolve')):
            code = route.run(url)
        return code, json.loads(out.getvalue()) if out.getvalue() else None

    def test_supported_modes_only_suggest_their_own_commands(self):
        cases = ((AD41, 'ad41', 'lector_con_control_de_acceso', 'gwt ad41 view'),
                 (AD37, 'ad37', 'solo_metadatos', 'gwt-fetch ad37-iiif'),
                 (MURCIA, 'murcia', 'cita_manual', 'gwt-fetch murcia cite'))
        for url, profile, mode, command in cases:
            with self.subTest(profile=profile):
                code, result = self.invoke(url)
                self.assertEqual(code, 0)
                self.assertEqual(result, {'perfil': profile, 'modo': mode, 'comando': command,
                                          'acceso_verificado': False, 'fallback': False})

    def test_unknown_archive_or_unsupported_link_has_no_fallback(self):
        for url in ('https://archive.example/iiif/abc/manifest', AD41+'?q=1', AD37+'/image.jpg',
                    MURCIA.replace('viewer.vm', 'pdf.raw'), AD41.replace('www.', 'other.')):
            with self.subTest(url=url):
                code, result = self.invoke(url)
                self.assertEqual(code, 3)
                self.assertEqual(result, {'perfil': None, 'modo': 'sin_ruta', 'comando': None,
                                          'acceso_verificado': False, 'fallback': False})

    def test_invalid_url_or_ambiguous_murcia_id_has_no_route(self):
        for url in (AD41.replace('https', 'http'), AD41.replace('www.', 'name@www.'), AD41+'#',
                    AD37.replace('.fr/', '.fr:443/'), '\n'+AD37, '', 'https://[bad',
                    MURCIA.replace('view=archivo', 'id=8888')):
            with self.subTest(url=url):
                self.assertEqual(self.invoke(url), (2, None))
