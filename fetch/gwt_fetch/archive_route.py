"""Choose a documented route from a URL, without contacting the archive."""
import json
import re
import sys
from urllib.parse import urlsplit

from . import iiif_ad37, murcia_cite

# Routing is advisory. AD41 independently checks the manifest and each individual image.
AD41_MANIFEST = re.compile(r'https://www\.archives41\.fr/ark:/57457/vta[A-Za-z0-9]{4,80}/manifest\Z')


def choose(url):
    if not url or len(url) > 1024 or not url.isascii() or any(ord(c) < 33 for c in url) or '#' in url:
        raise ValueError('expected one unmodified official HTTPS URL')
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username is not None or u.password is not None or u.port is not None:
        raise ValueError('expected one official HTTPS URL without credentials or port')
    result = {'perfil': None, 'modo': 'sin_ruta', 'comando': None,
              'acceso_verificado': False, 'fallback': False}
    if AD41_MANIFEST.fullmatch(url):
        result.update(perfil='ad41', modo='lector_con_control_de_acceso', comando='gwt ad41 view')
    elif iiif_ad37.MANIFEST.fullmatch(url):
        result.update(perfil='ad37', modo='solo_metadatos', comando='gwt-fetch ad37-iiif')
    elif u.netloc == murcia_cite.HOST and u.path == murcia_cite.VIEWER:
        murcia_cite.check_viewer_url(url)
        result.update(perfil='murcia', modo='cita_manual', comando='gwt-fetch murcia cite')
    return result


def run(url):
    try:
        result = choose(url)
    except ValueError as exc:
        print(f'gwt-fetch archive-route: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 3 if result['modo'] == 'sin_ruta' else 0
