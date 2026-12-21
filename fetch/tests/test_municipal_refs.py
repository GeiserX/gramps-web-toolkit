"""Reference classification is not automatic access to a catalogue or original."""
from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

from gwt_fetch import archive_route

PROVINCE = 'https://archivo.diputacionalicante.es'
CARTAGENA = 'https://archivo.cartagena.es'
OAI = 'https://archivomunicipal.cartagena.es/oaipmh/oai-pmh'


class MunicipalReferences(unittest.TestCase):
    def invoke(self, url):
        with redirect_stdout(StringIO()) as out, patch('socket.create_connection', side_effect=AssertionError), \
                patch('socket.getaddrinfo', side_effect=AssertionError):
            code = archive_route.run(url)
        return code, json.loads(out.getvalue())

    def test_ficha_manual_search_metadata_and_link_have_distinct_modes(self):
        for url, profile, mode in (
                ('https://www.alicante.es/es/documentos/matricula-tabarquinos-relacion-1769', 'alicante-municipal', 'ficha'),
                (CARTAGENA+'/pandora/cgi-bin/Pandora.exe', 'cartagena-hemeroteca', 'buscador_manual'),
                (OAI+'?verb=Identify', 'cartagena-oai', 'metadatos_repositorio'),
                (OAI+'?verb=ListMetadataFormats', 'cartagena-oai', 'metadatos_repositorio'),
                (CARTAGENA+'/detalle_doc_mes.asp?id=81', 'cartagena-archivo', 'ficha'),
                (CARTAGENA+'/gestion/documentos/52379.pdf', 'cartagena-archivo', 'referencia_pdf'),
                ('https://www.elche.es/archivo/documentacion-digitalizada-del-archivo-municipal/', 'elche', 'catalogo'),
                (PROVINCE+'/fondos_dig_municipales/REDOVAN.asp', 'alicante-diputacion', 'catalogo'),
                (PROVINCE+'/fondos_digitalizados/REDOVAN/123_1.PDF', 'alicante-diputacion', 'referencia_pdf'),
                (PROVINCE+'/fondos_digitalizados/DAYA_NUEVA/123_2.PDF', 'alicante-diputacion', 'referencia_pdf'),
                (PROVINCE+'/fondos_digitalizados/Comision_provincial/12345_1.pdf', 'alicante-diputacion', 'referencia_pdf')):
            with self.subTest(url=url):
                code, data = self.invoke(url)
                self.assertEqual(code, 0)
                self.assertEqual(data, {'perfil': profile, 'modo': mode, 'comando': None,
                                        'acceso_verificado': False, 'fallback': False})

    def test_unverified_files_queries_and_harvest_actions_have_no_route(self):
        for url in (
                OAI+'?verb=ListRecords', OAI+'?verb=GetRecord&identifier=synthetic',
                OAI+'?verb=Identify&resumptionToken=synthetic', CARTAGENA+'/pandora/cgi-bin/Pandora.exe?q=synthetic',
                CARTAGENA+'/detalle_doc_mes.asp?id=81&id=82', CARTAGENA+'/gestion/documentos/123.pdf',
                'https://www.elche.es/wp-content/uploads/archivo/d/example.pdf',
                PROVINCE+'/fondos_digitalizados/OTHER/123_1.PDF',
                PROVINCE+'/fondos_digitalizados/REDOVAN/123_1.PDF?token=synthetic'):
            with self.subTest(url=url):
                code, data = self.invoke(url)
                self.assertEqual((code, data['modo'], data['comando']), (3, 'sin_ruta', None))
