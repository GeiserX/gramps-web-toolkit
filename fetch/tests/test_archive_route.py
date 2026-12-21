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

    def test_index_and_catalogues_never_offer_a_reader_or_download(self):
        cases = (
            ('https://genae.org/cobertura', 'genae', 'indice'),
            ('https://genae.org/registro/matrimonio/123456', 'genae', 'indice'),
            ('https://www.regmurcia.com/servlet/s.Sl?METHOD=LSTMENUS&id=123&sit=c%2C373%2Cm%2C139%2Cserv%2CCarmesi&v=',
             'carmesi', 'catalogo'),
            ('https://archives-numerisees.loire-atlantique.fr/chercher/etat-civil-et-registres-paroissiaux',
             'ad44', 'catalogo'),
            ('https://archives-numerisees.loire-atlantique.fr/chercher/etat-civil-et-registres-paroissiaux?arko_default_6a6b4ac0309a5--modeRestit=arko_default_6a6b4d95b8dc8&detail=123456',
             'ad44', 'catalogo'),
            ('https://archives.maine-et-loire.fr/recherche-et-consulter/archives-numerisees', 'ad49', 'catalogo'),
        )
        for url, profile, mode in cases:
            with self.subTest(profile=profile):
                code, result = self.invoke(url)
                self.assertEqual(code, 0)
                self.assertEqual(result, {'perfil': profile, 'modo': mode, 'comando': None,
                                          'acceso_verificado': False, 'fallback': False})

    def test_sinar_census_is_one_catalogued_unit_not_an_index(self):
        url = 'https://sinarchile.archivonacional.gob.cl/index.php/censo-de-poblacion-4'
        code, result = self.invoke(url)
        self.assertEqual(code, 0)
        self.assertEqual(result, {
            'perfil': 'archivo-nacional-chile', 'modo': 'catalogo', 'comando': None,
            'acceso_verificado': False, 'fallback': False,
            'descripcion_catalogada': {
                'tipo': 'unidad_censal_catalogada', 'custodio': 'Archivo Nacional Histórico de Chile',
                'signatura': 'CL ANH AD-04-FGLVCT-S27-V000196', 'anio_catalogado': 1907,
                'soporte': 'papel', 'indice_nominal': False,
            },
        })
        for other in (url + '?', url + '?q=Example', url.replace('-4', '-5'),
                      url.replace('.gob.cl', '.gob.cl.example'), url + '/'):
            with self.subTest(other=other):
                code, result = self.invoke(other)
                self.assertEqual((code, result['modo'], result['comando']), (3, 'sin_ruta', None))
                self.assertNotIn('descripcion_catalogada', result)

    def test_chiloe_magallanes_catalogues_and_transcriptions_stay_distinct(self):
        cases = (
            ('https://sinarchile.archivonacional.gob.cl/index.php/notarios-de-ancud',
             'archivo-nacional-chile', 'catalogo', 'fondo_notarial', 'CL ARNAD AD-08-FNANC', '1859–1934'),
            ('https://www.obispadodeancud.cl/parroquias/',
             'obispado-ancud', 'directorio', 'directorio_parroquial', None, None),
            ('https://sinarchile.archivonacional.gob.cl/index.php/escrituras-publicas-de-magallanes-9',
             'archivo-nacional-chile', 'catalogo', 'unidad_notarial', 'CL ARNAD AD-08-FNMAG-S59-V000016', '1887'),
            ('https://sinarchile.archivonacional.gob.cl/index.php/documentos-protocolizados-y-documentos-de-minas-de-magallanes-2',
             'archivo-nacional-chile', 'catalogo', 'unidad_notarial_minas', 'CL ARNAD AD-08-FNMAG-S59-V000106', '1908'),
            ('https://www.patbrit.org/eng/pastj/mar/main.htm',
             'patbrit-st-james', 'indice', 'indice_de_terceros', None, None),
            ('https://www.patbrit.org/bil/pastj/bap/regv1s1.htm',
             'patbrit-st-james', 'transcripcion', 'transcripcion_de_terceros', None, None),
        )
        for url, profile, mode, kind, mark, dates in cases:
            with self.subTest(url=url):
                expected = {'perfil': profile, 'modo': mode, 'tipo_referencia': kind,
                            'comando': None, 'acceso_verificado': False, 'fallback': False}
                if mark is not None:
                    expected['descripcion_catalogada'] = {
                        'custodio': 'Archivo Nacional de la Administración de Chile', 'signatura': mark,
                        'fechas_extremas': dates, 'soporte': 'papel',
                    }
                self.assertEqual(self.invoke(url), (0, expected))
                for variant in (url + '?', url + '?name=Invented', url + '/inventado',
                                url.replace('https://', 'https://other.', 1)):
                    with self.subTest(variant=variant):
                        code, result = self.invoke(variant)
                        self.assertEqual((code, result['modo'], result['comando']), (3, 'sin_ruta', None))
                        self.assertNotIn('tipo_referencia', result)

    def test_catalogue_shape_is_not_extended_to_host_lookalikes_or_ambiguous_links(self):
        urls = (
            'https://genae.org/registro/matrimonio/123?token=dummy',
            'https://genae.org.example/buscar',
            'https://www.regmurcia.com/servlet/s.Sl?METHOD=LSTMENUS&id=123&id=124&sit=c,373,m,139,serv,Carmesi',
            'https://www.regmurcia.com/servlet/s.Sl?METHOD=LSTMENUS&id=123&sit=other',
            'https://archives.maine-et-loire.fr/arbitrary',
            'https://archives-numerisees.loire-atlantique.fr/chercher/etat-civil-et-registres-paroissiaux?detail=123',
            'https://archives-numerisees.loire-atlantique.fr/chercher/etat-civil-et-registres-paroissiaux?arko_default_6a6b4ac0309a5--modeRestit=arko_default_6a6b4d95b8dc8&detail=123&token=dummy',
        )
        for url in urls:
            with self.subTest(url=url):
                code, result = self.invoke(url)
                self.assertEqual((code, result['modo'], result['comando']), (3, 'sin_ruta', None))
