"""Recognize observed municipal references, without requesting catalogues or media."""
import re

PAGES = {
    ('www.alicante.es', '/es/documentos/matricula-tabarquinos-relacion-1769'): ('alicante-municipal', 'ficha'),
    ('archivo.cartagena.es', '/pandora/index.html'): ('cartagena-hemeroteca', 'buscador_manual'),
    ('archivo.cartagena.es', '/pandora/cgi-bin/Pandora.exe'): ('cartagena-hemeroteca', 'buscador_manual'),
    ('archivo.cartagena.es', '/gestion/documentos/52379.pdf'): ('cartagena-archivo', 'referencia_pdf'),
    ('www.elche.es', '/archivo/documentacion-digitalizada-del-archivo-municipal/'): ('elche', 'catalogo'),
}
PROVINCE = 'archivo.diputacionalicante.es'
BOOKS = '(?:REDOVAN|DAYA_NUEVA|Comision_provincial)'
PROV_CATALOGUE = re.compile(rf'/fondos_dig_municipales/{BOOKS}\.asp\Z')
PROV_PDF = re.compile(rf'/fondos_digitalizados/{BOOKS}/[0-9]{{1,12}}_[0-9]{{1,4}}\.(?:PDF|pdf)\Z')


def reference(url):
    """Return a profile and mode, not access, permission, page count or coverage."""
    if url.netloc == 'archivomunicipal.cartagena.es' and url.path == '/oaipmh/oai-pmh':
        if url.query in ('verb=Identify', 'verb=ListMetadataFormats'):
            return 'cartagena-oai', 'metadatos_repositorio'
        return None
    if url.netloc == 'archivo.cartagena.es' and url.path == '/detalle_doc_mes.asp' and url.query == 'id=81':
        return 'cartagena-archivo', 'ficha'
    if url.query:
        return None
    if url.netloc == PROVINCE:
        if PROV_CATALOGUE.fullmatch(url.path):
            return 'alicante-diputacion', 'catalogo'
        if PROV_PDF.fullmatch(url.path):
            return 'alicante-diputacion', 'referencia_pdf'
    return PAGES.get((url.netloc, url.path))
