"""Variantes ortograficas para la comprobacion "nuevo" y cache por cota.

Solo sirve para encontrar CANDIDATOS al cruzar un nombre contra la lista
"ya consta". Nunca une personas ni apellidos: el resultado es una pista
("posible variante"), no una identidad. Lovar/Levar/Lobar se mantienen
como grafias distintas salvo que el usuario las declare equivalentes.

Una sola regla de acentos, la misma que `nuevo`: se ignoran los acentos y
las mayusculas, pero la n con tilde (enie) conserva su tilde.
"""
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
    """El texto sin acentos ni cedillas; la n con tilde conserva su tilde."""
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
    """Devuelve la forma base de un nombre completo.

    Los tokens que son particulas ("de", "del", "la") se descartan.
    """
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
    """Cruza un nombre contra la lista 'ya consta'.

    Devuelve ('igual'|'variante'|'nuevo', coincidencia|None).
    'igual' ignora acentos y mayusculas (como `nuevo`); 'variante' obliga a
    revisar a mano: nunca se funde sola.
    """
    base = normalizar(nombre)
    for existente in ya_consta:
        if _plano(nombre) == _plano(existente):
            return "igual", existente
    for existente in ya_consta:
        if normalizar(existente) == base:
            return "variante", existente
    return "nuevo", None


class CacheCota:
    """Cache en disco de lecturas por cota (ark, folio). Evita releer imagenes.

    Un archivo ilegible o que no es un objeto JSON se trata como vacio.
    """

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
        """Devuelve la lectura cacheada o llama a lector(cota, folio) y la guarda.

        Un lector que devuelve None tambien se guarda (null): no se relee.
        """
        if self.clave(cota, folio) in self.datos:
            return self.datos[self.clave(cota, folio)]
        nueva = lector(cota, folio)
        self.guardar(cota, nueva, folio)
        return nueva
