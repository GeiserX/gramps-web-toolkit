"""Spelling variants for the "nuevo" check, and a cache by cote.

It only serves to find CANDIDATES when crossing a name against the "ya consta" list. It never joins people
or surnames: the result is a lead ("posible variante"), not an identity. Lovar/Levar/Lobar stay as
different spellings unless the user declares them equivalent.

One rule of accents only, the same as `nuevo`: accents and capitals are ignored, but n with a tilde (eñe)
keeps its tilde."""
import json
import os
import re
import tempfile
import unicodedata

TILDE = "\u0303"  # la tilde combinada: tras una n es parte de la letra

# Equivalencias historicas de grafia dentro de un mismo nombre propio.
_NOMBRES = {
    "joseph": "jose", "josef": "jose", "josep": "jose", "jph": "jose",
    "pasqual": "pascual", "pasquala": "pascuala",
    "ysabel": "isabel", "ysavel": "isabel",
    "ynes": "ines",
    "thomas": "tomas", "theresa": "teresa", "tereza": "teresa",
    "xpoval": "cristobal", "christobal": "cristobal",
    "geronimo": "jeronimo",
}

_APELLIDOS = {
    "ximeno": "jimeno", "gimeno": "jimeno", "ximenez": "jimenez",
    "gimenez": "jimenez", "xemeno": "jimeno",
    "ernandez": "hernandez", "fernandes": "fernandez",
    "garzia": "garcia", "lopes": "lopez", "peres": "perez",
    "martines": "martinez", "gomes": "gomez", "ibanes": "ibanez",
}

# Nombres compuestos ("Maria Joseph"): cualquier palabra puede ser un nombre
# de pila o un apellido, asi que se prueban las dos tablas en cada palabra.
_TABLA = dict(_NOMBRES)
_TABLA.update(_APELLIDOS)


def quitar_acentos(texto):
    """The text with no accents and no cedillas; n with a tilde keeps its tilde.
"""
    salida = []
    for c in unicodedata.normalize("NFKD", texto):
        if unicodedata.combining(c) and not (c == TILDE and salida and salida[-1] in ("n", "N")):
            continue
        salida.append(c)
    return unicodedata.normalize("NFC", "".join(salida))


def _limpiar(token):
    return quitar_acentos(token).lower().strip(".,;:()[]\"'")


def _forma_base(token):
    t = _limpiar(token)
    if t in _TABLA:
        return _TABLA[t]
    # grafias antiguas sistematicas: ph>f, y inicial>i
    t = t.replace("ph", "f")
    if t.startswith("y") and len(t) > 2:
        t = "i" + t[1:]
    t = t.replace("bb", "b").replace("ff", "f")
    return t


def normalizar(nombre):
    """It returns the base form of a full name.

    Tokens that are particles ("de", "del", "la") are dropped."""
    particulas = {"de", "del", "la", "las", "los", "y", "e"}
    tokens = [t for t in re.split(r"\s+", nombre.strip()) if t]
    tokens = [t for t in tokens if _limpiar(t) not in particulas]
    return " ".join(_forma_base(t) for t in tokens)


def _plano(texto):
    return " ".join(quitar_acentos(texto).lower().split())


def es_variante(a, b):
    """True si a y b solo difieren en grafia (pista, no identidad)."""
    return normalizar(a) == normalizar(b) and _plano(a) != _plano(b)


def clasificar(nombre, ya_consta):
    """It crosses a name against the 'ya consta' list.

    It returns ('igual'|'variante'|'nuevo', match|None).
    'igual' ignores accents and capitals (like `nuevo`); 'variante' forces a
    manual review: it is never merged on its own."""
    base = normalizar(nombre)
    for existente in ya_consta:
        if _plano(nombre) == _plano(existente):
            return "igual", existente
    for existente in ya_consta:
        if normalizar(existente) == base:
            return "variante", existente
    return "nuevo", None


class CacheCota:
    """A disk cache of the readings by cote (ark, folio). It saves re-reading images.

    An unreadable file, or one that is not a JSON object, is treated as empty."""

    def __init__(self, ruta):
        self.ruta = ruta
        try:
            with open(ruta, encoding="utf-8") as f:
                datos = json.load(f)
        except (OSError, ValueError):
            datos = {}
        self.datos = datos if isinstance(datos, dict) else {}

    @staticmethod
    def clave(cota, folio=None):
        # lista JSON: 'a#1' (cota) y 'a' folio 1 no pueden chocar
        return json.dumps([cota.strip(), None if folio is None else str(folio).strip()])

    def obtener(self, cota, folio=None):
        return self.datos.get(self.clave(cota, folio))

    def guardar(self, cota, lectura, folio=None):
        # serializa antes de tocar la memoria: un valor que no cabe en JSON no envenena la cache
        nuevos = dict(self.datos)
        nuevos[self.clave(cota, folio)] = lectura
        texto = json.dumps(nuevos, ensure_ascii=False, indent=2, sort_keys=True)
        carpeta = os.path.dirname(os.path.abspath(self.ruta))
        fd, tmp = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(texto)
            os.replace(tmp, self.ruta)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        self.datos = nuevos

    def leer(self, cota, lector, folio=None):
        """It returns the cached reading, or calls lector(cote, folio) and stores it.

            A reader that returns None is stored too (null): it is not read again."""
        if self.clave(cota, folio) in self.datos:
            return self.datos[self.clave(cota, folio)]
        nueva = lector(cota, folio)
        self.guardar(cota, nueva, folio)
        return nueva
