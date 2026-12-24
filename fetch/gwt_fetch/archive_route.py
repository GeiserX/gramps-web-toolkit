"""Choose a documented route from a URL, without contacting the archive."""
import json
import re
import sys
from urllib.parse import parse_qsl, urlsplit

from . import iiif_ad37, murcia_cite, municipal_refs, public_iiif_meta

# Routing is advisory. AD41 independently checks the manifest and each individual image.
AD41_MANIFEST = re.compile(r'https://www\.archives41\.fr/ark:/57457/vta[A-Za-z0-9]{4,80}/manifest\Z')


AD44 = ('archives-numerisees.loire-atlantique.fr', '/chercher/etat-civil-et-registres-paroissiaux')
AD49 = ('archives.maine-et-loire.fr', '/recherche-et-consulter/archives-numerisees')
AD72 = ('archives.sarthe.fr', '/archives-en-ligne/registres-paroissiaux-etat-civil')
AD72_MOTEUR = r'arko_default_[0-9a-f]{13}'
AD72_VISIONNEUSE = re.compile(
    rf'visionneuse-manual\|/_recherche-api/visionneuse-infos/({AD72_MOTEUR})/'
    rf'arko_fiche_[0-9a-f]{{13}}/{AD72_MOTEUR}/image/[1-9][0-9]{{0,11}}/'
    r'[0-9]{1,8}\|[0-9]{1,8}\|[0-9]{1,8}'
)
CARMESI = ('www.regmurcia.com', '/servlet/s.Sl')
SINAR_CENSUS_1907 = 'https://sinarchile.archivonacional.gob.cl/index.php/censo-de-poblacion-4'
# Public catalogue entry points, not provider-wide permissions.
CATALOGUE_PAGES = {
    ('archivodiocesano.com', '/servicios-de-documentacion/archivo-digital/'): 'orihuela',
    ('arxiudigital.maioricasacra.org', '/'): 'mallorca',
    ('www.archivonacional.gob.cl', '/servicios/consulta-nuestros-catalogos-en-linea'): 'archivo-nacional-chile',
    ('archives.meuse.fr', '/ark:/52669/3f8mgv2xcjd5'): 'ad55',
    ('archives.landes.fr', '/faire-une-recherche/archives-numerisees/etat-civil'): 'ad40',
}

# Exact public references only. A catalogue describes the original medium;
# a third-party transcription or index is not the original register.
CHILE_SOUTH_REFERENCES = {
    'https://sinarchile.archivonacional.gob.cl/index.php/notarios-de-ancud': (
        'archivo-nacional-chile', 'catalogo', 'fondo_notarial', 'CL ARNAD AD-08-FNANC', '1859–1934'),
    'https://www.obispadodeancud.cl/parroquias/': (
        'obispado-ancud', 'directorio', 'directorio_parroquial', None, None),
    'https://sinarchile.archivonacional.gob.cl/index.php/escrituras-publicas-de-magallanes-9': (
        'archivo-nacional-chile', 'catalogo', 'unidad_notarial', 'CL ARNAD AD-08-FNMAG-S59-V000016', '1887'),
    'https://sinarchile.archivonacional.gob.cl/index.php/documentos-protocolizados-y-documentos-de-minas-de-magallanes-2': (
        'archivo-nacional-chile', 'catalogo', 'unidad_notarial_minas', 'CL ARNAD AD-08-FNMAG-S59-V000106', '1908'),
    'https://www.patbrit.org/eng/pastj/mar/main.htm': (
        'patbrit-st-james', 'indice', 'indice_de_terceros', None, None),
    'https://www.patbrit.org/bil/pastj/bap/regv1s1.htm': (
        'patbrit-st-james', 'transcripcion', 'transcripcion_de_terceros', None, None),
}

# Public FamilySearch locators attested on 2026-12-21. A cover checked with an
# ordinary account does not establish anonymous access or access to an entry.
CHILE_CIVIL_UNITS = {
    'https://www.familysearch.org/ark:/61903/3:1:939K-GG99-L7?wc=MLKF-4WP%3A125168501%2C125340301%2C125176701%26cc%3D1630787&cc=1630787&lang=en&i=0&groupId=1630787': ('referencia_cubierta', {
        'localidad_rotulada': 'Ancud',
        'unidad_rotulada': 'Matrimonios 1885–1886',
        'coleccion': '1630787',
        'imagenes_anunciadas': 54,
        'observacion': 'cubierta_en_sesion_ordinaria',
        'acceso_anonimo': 'no_verificado',
        'texto_completo': 'no_habilitado',
        'asientos_comprobados': False,
    }),
    'https://www.familysearch.org/ark:/61903/3:1:939K-K698-QH?wc=MLVL-L23%3A125168501%2C125930501%2C125323701%26cc%3D1630787&cc=1630787&lang=en&i=0&groupId=1630787': ('referencia_cubierta', {
        'localidad_rotulada': 'Chacao',
        'unidad_rotulada': 'Nacimientos, Matrimonios, Defunciones 1885–1894',
        'coleccion': '1630787',
        'film': '004697159',
        'imagenes_anunciadas': 413,
        'observacion': 'cubierta_en_sesion_ordinaria',
        'acceso_anonimo': 'no_verificado',
        'texto_completo': 'no_habilitado',
        'asientos_comprobados': False,
    }),
    'https://www.familysearch.org/en/search/image/index?owc=MLKN-166%3A125168401%2C125168402%2C125204401%3Fcc%3D1630787&cc=MLKQ-HZQ:125168401,125168402?cc=1630787': ('catalogo', {
        'localidad_rotulada': 'Magallanes',
        'zona_de_busqueda': 'Punta Arenas / Magallanes',
        'unidad_rotulada': 'Defunciones 1901–1903',
        'coleccion': '1630787',
        'waypoint': 'MLKN-166',
        'observacion': 'catalogo_publico_visor_pide_iniciar_sesion',
        'acceso_con_cuenta': 'no_verificado',
        'circunscripcion_en_cubierta': 'no_verificada',
        'asientos_comprobados': False,
    }),
}


def _catalogue(u):
    key = (u.netloc, u.path)
    if not u.query:
        if key in CATALOGUE_PAGES:
            return CATALOGUE_PAGES[key], 'catalogo'
        if (u.netloc in {'pares.mcu.es', 'pares.cultura.gob.es'} and
                re.fullmatch(r'/ParesBusquedas20/catalogo/description/[1-9][0-9]{0,11}', u.path)):
            return 'pares', 'catalogo'
    if u.netloc == 'genae.org' and not u.query and (u.path in ('/', '', '/buscar', '/cobertura') or
            re.fullmatch(r'/registro/matrimonio/[1-9][0-9]{0,11}', u.path)):
        return 'genae', 'indice'
    if key == AD49 and not u.query:
        return 'ad49', 'catalogo'
    if key not in (CARMESI, AD44):
        return None
    if key == AD44 and not u.query:
        return 'ad44', 'catalogo'
    try:
        pairs = parse_qsl(u.query, keep_blank_values=True, strict_parsing=True, max_num_fields=5)
    except ValueError:
        return None
    q = dict(pairs)
    if len(q) != len(pairs):
        return None
    if key == AD44:
        mode = 'arko_default_6a6b4ac0309a5--modeRestit'
        if (q.keys() == {mode, 'detail'} and q[mode] == 'arko_default_6a6b4d95b8dc8'
                and re.fullmatch(r'[1-9][0-9]{0,11}', q['detail'])):
            return 'ad44', 'catalogo'
    elif (q.get('sit') == 'c,373,m,139,serv,Carmesi' and not q.keys() - {'sit', 'METHOD', 'id', 'v'}
            and q.get('v', '') == ''):
        method = q.get('METHOD')
        if (method in (None, 'VOLVERSENCILLO') and 'id' not in q) or (
                method == 'LSTMENUS' and re.fullmatch(r'[1-9][0-9]{0,9}', q.get('id', ''))):
            return 'carmesi', 'catalogo'
    return None


def _ad72_viewer(u):
    # The fragment is navigation state for the official browser page, not a
    # fetch target. Never dispatch its API path or infer the viewed folio.
    if (u.netloc, u.path) != AD72:
        return False
    if not (fragment := AD72_VISIONNEUSE.fullmatch(u.fragment)):
        return False
    query = u.query.split('&')
    mode = fragment[1] + '--modeRestit'
    return len(query) == 2 and any(
        re.fullmatch(r'detail=[1-9][0-9]{0,11}', part) and
        re.fullmatch(rf'{mode}={AD72_MOTEUR}', query[1 - i])
        for i, part in enumerate(query)
    )


def choose(url):
    if not url or len(url) > 1024 or not url.isascii() or any(not 33 <= ord(c) <= 126 for c in url):
        raise ValueError('expected one unmodified official HTTPS URL')
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username is not None or u.password is not None or u.port is not None:
        raise ValueError('expected one official HTTPS URL without credentials or port')
    result = {'perfil': None, 'modo': 'sin_ruta', 'comando': None,
              'acceso_verificado': False, 'fallback': False}
    if '#' in url:
        if not _ad72_viewer(u):
            raise ValueError('expected one unmodified official HTTPS URL')
        result.update(perfil='ad72', modo='navegador', url_visor=url)
        return result
    if url == SINAR_CENSUS_1907:
        result.update(perfil='archivo-nacional-chile', modo='catalogo', descripcion_catalogada={
            'tipo': 'unidad_censal_catalogada', 'custodio': 'Archivo Nacional Histórico de Chile',
            'signatura': 'CL ANH AD-04-FGLVCT-S27-V000196', 'anio_catalogado': 1907,
            'soporte': 'papel', 'indice_nominal': False,
        })
    elif (civil := CHILE_CIVIL_UNITS.get(url)) is not None:
        mode, unit = civil
        result.update(perfil='familysearch-chile-civil', modo=mode, unidad_civil=dict(unit))
    elif (reference := CHILE_SOUTH_REFERENCES.get(url)) is not None:
        profile, mode, kind, mark, dates = reference
        result.update(perfil=profile, modo=mode, tipo_referencia=kind)
        if mark is not None:
            result['descripcion_catalogada'] = {
                'custodio': 'Archivo Nacional de la Administración de Chile', 'signatura': mark,
                'fechas_extremas': dates, 'soporte': 'papel',
            }
    elif AD41_MANIFEST.fullmatch(url):
        result.update(perfil='ad41', modo='lector_con_control_de_acceso', comando='gwt ad41 view')
    elif iiif_ad37.MANIFEST.fullmatch(url):
        result.update(perfil='ad37', modo='solo_metadatos', comando='gwt-fetch ad37-iiif')
    elif (profile := public_iiif_meta.profile(url)[0]) is not None:
        result.update(perfil=profile, modo='solo_metadatos', comando='gwt-fetch archive-meta')
    elif u.netloc == murcia_cite.HOST and u.path == murcia_cite.VIEWER:
        murcia_cite.check_viewer_url(url)
        result.update(perfil='murcia', modo='cita_manual', comando='gwt-fetch murcia cite')
    else:
        target = _catalogue(u) or municipal_refs.reference(u)
        if target is not None:
            result.update(perfil=target[0], modo=target[1])
    return result


def run(url):
    try:
        result = choose(url)
    except ValueError as exc:
        print(f'gwt-fetch archive-route: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 3 if result['modo'] == 'sin_ruta' else 0
