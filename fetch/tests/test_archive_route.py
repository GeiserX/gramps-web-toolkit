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

AD72 = ('https://archives.sarthe.fr/archives-en-ligne/registres-paroissiaux-etat-civil'
        '?detail=12345&arko_default_aaaaaaaaaaaaa--modeRestit=arko_default_bbbbbbbbbbbbb'
        '#visionneuse-manual|/_recherche-api/visionneuse-infos/arko_default_aaaaaaaaaaaaa/'
        'arko_fiche_ccccccccccccc/arko_default_ddddddddddddd/image/45678/12|0|13')

ANCUD_MARRIAGES = 'https://www.familysearch.org/ark:/61903/3:1:939K-GG99-L7?wc=MLKF-4WP%3A125168501%2C125340301%2C125176701%26cc%3D1630787&cc=1630787&lang=en&i=0&groupId=1630787'
CHACAO_CIVIL = 'https://www.familysearch.org/ark:/61903/3:1:939K-K698-QH?wc=MLVL-L23%3A125168501%2C125930501%2C125323701%26cc%3D1630787&cc=1630787&lang=en&i=0&groupId=1630787'
MAGALLANES_DEATHS = 'https://www.familysearch.org/en/search/image/index?owc=MLKN-166%3A125168401%2C125168402%2C125204401%3Fcc%3D1630787&cc=MLKQ-HZQ:125168401,125168402?cc=1630787'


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

    def test_ad72_exact_view_is_advisory_and_preserved_unchanged(self):
        reordered = AD72.replace('?detail=12345&arko_default_aaaaaaaaaaaaa--modeRestit=arko_default_bbbbbbbbbbbbb',
                                 '?arko_default_aaaaaaaaaaaaa--modeRestit=arko_default_bbbbbbbbbbbbb&detail=12345')
        for url in (AD72, reordered):
            with self.subTest(url=url):
                self.assertEqual(self.invoke(url), (0, {
                    'perfil': 'ad72', 'modo': 'navegador', 'comando': None,
                    'acceso_verificado': False, 'fallback': False, 'url_visor': url,
                }))

    def test_ad72_rejects_unverified_shapes_without_echoing_them(self):
        for url in (AD72.replace('sarthe.fr/', 'sarthe.fr.example/'),
                    AD72.replace('sarthe.fr/', 'sarthe.fr:443/'),
                    AD72.replace('sarthe.fr/', 'sarthe.fr@other.test/'),
                    AD72.replace('registres-paroissiaux-etat-civil', 'other'),
                    AD72.replace('detail=12345&', ''), AD72.replace('detail=12345&', 'detail=12345&detail=12&'),
                    AD72.replace('detail=12345&', 'detail=12345&name=Example&'),
                    AD72.replace('detail=12345', 'detail=%31'),
                    AD72.replace('--modeRestit=arko_default_b', '--modeRestit=arko_fiche_b'),
                    AD72.replace('infos/arko_default_a', 'infos/arko_default_0'),
                    AD72.replace('/image/', '/document/'), AD72.replace('/45678/', '/0/'),
                    AD72.replace('|0|13', '|0|13|x'), AD72.replace('|0|13', '|0|13?name=Example'),
                    AD72.replace('https:', 'http:'), AD72 + '#other'):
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

    def test_chile_civil_units_preserve_exact_access_observations(self):
        for url, town, label, count in ((ANCUD_MARRIAGES, 'Ancud', 'Matrimonios 1885–1886', 54),
                                        (CHACAO_CIVIL, 'Chacao', 'Nacimientos, Matrimonios, Defunciones 1885–1894', 413)):
            with self.subTest(town=town):
                code, result = self.invoke(url)
                self.assertEqual((code, result['modo'], result['perfil']), (0, 'referencia_cubierta', 'familysearch-chile-civil'))
                unit = result['unidad_civil']
                self.assertEqual((unit['localidad_rotulada'], unit['unidad_rotulada'], unit['imagenes_anunciadas']),
                                 (town, label, count))
                self.assertEqual((unit['observacion'], unit['acceso_anonimo'], unit['texto_completo']),
                                 ('cubierta_en_sesion_ordinaria', 'no_verificado', 'no_habilitado'))
                self.assertIs(unit['asientos_comprobados'], False)
                self.assertIsNone(result['comando'])
                self.assertIs(result['acceso_verificado'], False)
                self.assertIs(result['fallback'], False)
        self.assertEqual(self.invoke(CHACAO_CIVIL)[1]['unidad_civil']['film'], '004697159')
        self.assertNotIn('film', self.invoke(ANCUD_MARRIAGES)[1]['unidad_civil'])

    def test_magallanes_deaths_is_catalogue_only_and_needs_a_separate_access_check(self):
        code, result = self.invoke(MAGALLANES_DEATHS)
        self.assertEqual((code, result['modo'], result['comando']), (0, 'catalogo', None))
        self.assertIs(result['acceso_verificado'], False)
        self.assertIs(result['fallback'], False)
        self.assertEqual(result['unidad_civil'], {
            'localidad_rotulada': 'Magallanes', 'zona_de_busqueda': 'Punta Arenas / Magallanes',
            'unidad_rotulada': 'Defunciones 1901–1903', 'coleccion': '1630787', 'waypoint': 'MLKN-166',
            'observacion': 'catalogo_publico_visor_pide_iniciar_sesion', 'acceso_con_cuenta': 'no_verificado',
            'circunscripcion_en_cubierta': 'no_verificada', 'asientos_comprobados': False,
        })

    def test_chile_civil_profiles_do_not_expand_to_other_pages_or_queries(self):
        for exact in (ANCUD_MARRIAGES, CHACAO_CIVIL, MAGALLANES_DEATHS):
            for changed in (exact + '&token=Inventado', exact + '?', exact.split('?')[0],
                            exact.replace('www.', 'other.', 1), exact.replace('1630787', '1630788')):
                with self.subTest(changed=changed):
                    code, result = self.invoke(changed)
                    self.assertEqual((code, result['modo'], result['comando']), (3, 'sin_ruta', None))
                    self.assertNotIn('unidad_civil', result)

    def test_chile_civil_observation_is_not_mutable_through_a_result(self):
        result = route.choose(CHACAO_CIVIL)
        result['unidad_civil']['film'] = 'alterado'
        self.assertEqual(route.choose(CHACAO_CIVIL)['unidad_civil']['film'], '004697159')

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
