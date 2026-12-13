import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import variantes as v


class TestNormalizar(unittest.TestCase):
    def test_nombre_antiguo(self):
        self.assertEqual(v.normalizar("Joseph Marin"), v.normalizar("Jose Marin"))

    def test_apellido_x_g(self):
        self.assertEqual(v.normalizar("Ana Ximeno"), v.normalizar("Ana Gimeno"))

    def test_acentos_y_particulas(self):
        self.assertEqual(v.normalizar("Luisa de la Fota"), v.normalizar("Luisa Fota"))

    def test_y_inicial(self):
        self.assertEqual(v.normalizar("Ysabel Fota"), v.normalizar("Isabel Fota"))

    def test_y_inicial_regla_general(self):
        # Ygnacio no esta en la tabla: lo resuelve la regla y > i
        self.assertEqual(v.normalizar("Ygnacio Fota"), v.normalizar("Ignacio Fota"))

    def test_apellidos_distintos_no_se_unen(self):
        # Lovar/Levar/Lobar no se declaran equivalentes
        self.assertNotEqual(v.normalizar("Luis Lovar"), v.normalizar("Luis Levar"))
        self.assertNotEqual(v.normalizar("Luis Levar"), v.normalizar("Luis Lobar"))


class TestClasificar(unittest.TestCase):
    LISTA = ["Anselmo Ximeno", "Rosa Prado"]

    def test_igual(self):
        self.assertEqual(v.clasificar("rosa prado", self.LISTA), ("igual", "Rosa Prado"))

    def test_variante_obliga_a_revisar(self):
        self.assertEqual(v.clasificar("Anselmo Gimeno", self.LISTA), ("variante", "Anselmo Ximeno"))

    def test_nuevo(self):
        self.assertEqual(v.clasificar("Carlos Vega", self.LISTA), ("nuevo", None))

    def test_es_variante_misma_cadena_no(self):
        self.assertFalse(v.es_variante("Rosa Prado", "rosa prado"))


class TestLimites(unittest.TestCase):
    def test_vacio(self):
        self.assertEqual(v.normalizar(""), "")
        self.assertEqual(v.clasificar("", []), ("nuevo", None))

    def test_solo_particulas(self):
        self.assertEqual(v.normalizar("de la"), "")

    def test_espacios_multiples(self):
        self.assertEqual(v.normalizar("  Ana    Fota "), "ana fota")

    def test_mayusculas_y_acentos_son_igual(self):
        self.assertEqual(v.clasificar("JOS\u00c9 FOTA", ["Jose Fota"])[0], "igual")

    def test_nombre_compuesto(self):
        self.assertEqual(v.clasificar("Maria Joseph Garcia", ["Maria Jose Garcia"])[0], "variante")
        self.assertEqual(v.clasificar("Maria Josep Garcia", ["Maria Jose Garcia"])[0], "variante")
        self.assertEqual(v.clasificar("Ana Maria Ximeno", ["Ana Maria Gimeno"])[0], "variante")

    def test_enie_se_conserva(self):
        self.assertEqual(v.clasificar("Pe\u00f1a Fota", ["Pena Fota"]), ("nuevo", None))
        self.assertEqual(v.clasificar("Pe\u00f1a Fota", ["PE\u00d1A FOTA"])[0], "igual")
        self.assertEqual(v.clasificar("Pe\u00f1a", ["Pen\u0303a"])[0], "igual")

    def test_acento_es_igual_no_variante(self):
        self.assertEqual(v.clasificar("Jos\u00e9 Fota", ["Jose Fota"]), ("igual", "Jose Fota"))
        self.assertFalse(v.es_variante("Jos\u00e9 Fota", "Jose Fota"))

    def test_lista_vacia(self):
        self.assertEqual(v.clasificar("Ana Fota", []), ("nuevo", None))

    def test_igual_gana_a_variante(self):
        lista = ["Jose Fota", "Joseph Fota"]
        self.assertEqual(v.clasificar("Joseph Fota", lista), ("igual", "Joseph Fota"))


class TestCache(unittest.TestCase):
    def test_lee_una_vez(self):
        llamadas = []

        def lector(cota, folio):
            llamadas.append((cota, folio))
            return {"texto": "acta inventada", "folio": folio}

        with tempfile.TemporaryDirectory() as d:
            c = v.CacheCota(os.path.join(d, "cache.json"))
            a = c.leer("3:1:AAAA-BBBB-CC", lector, folio=12)
            b = c.leer("3:1:AAAA-BBBB-CC", lector, folio=12)
            self.assertEqual(a, b)
            self.assertEqual(len(llamadas), 1)
            # persiste entre instancias
            c2 = v.CacheCota(os.path.join(d, "cache.json"))
            self.assertEqual(c2.obtener("3:1:AAAA-BBBB-CC", 12), a)
            # otro folio, otra lectura
            c2.leer("3:1:AAAA-BBBB-CC", lector, folio=13)
            self.assertEqual(len(llamadas), 2)

    def test_archivo_corrupto(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "c.json")
            with open(ruta, "w") as f:
                f.write("{no json")
            self.assertEqual(v.CacheCota(ruta).datos, {})

    def test_json_que_no_es_objeto(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "c.json")
            with open(ruta, "w") as f:
                f.write("[1, 2]")
            c = v.CacheCota(ruta)
            self.assertEqual(c.datos, {})
            c.guardar("A", {"x": 1}, 1)
            self.assertEqual(c.obtener("A", 1), {"x": 1})

    def test_lector_devuelve_none_no_se_relee(self):
        llamadas = []

        def lector(cota, folio):
            llamadas.append(1)

        with tempfile.TemporaryDirectory() as d:
            c = v.CacheCota(os.path.join(d, "c.json"))
            self.assertIsNone(c.leer("A", lector, 1))
            self.assertIsNone(c.leer("A", lector, 1))
            self.assertEqual(len(llamadas), 1)
            self.assertIsNone(v.CacheCota(os.path.join(d, "c.json")).leer("A", lector, 1))
            self.assertEqual(len(llamadas), 1)

    def test_no_serializable_no_envenena(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "c.json")
            c = v.CacheCota(ruta)
            c.guardar("A", "bien", 1)
            with self.assertRaises(TypeError):
                c.guardar("B", {1, 2}, 1)
            self.assertIsNone(c.obtener("B", 1))
            self.assertEqual(c.obtener("A", 1), "bien")
            c.guardar("C", "otra", 1)
            self.assertEqual(v.CacheCota(ruta).obtener("C", 1), "otra")
            self.assertEqual(os.listdir(d), ["c.json"])

    def test_escritura_atomica(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "c.json")
            c = v.CacheCota(ruta)
            c.guardar("A", "uno", 1)
            with patch("variantes.os.replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    c.guardar("B", "dos", 1)
            # el archivo y la memoria siguen enteros y sin restos temporales
            self.assertEqual(v.CacheCota(ruta).datos, c.datos)
            self.assertIsNone(c.obtener("B", 1))
            self.assertEqual(c.obtener("A", 1), "uno")
            self.assertEqual(os.listdir(d), ["c.json"])
            # un reintento posterior funciona
            c.guardar("B", "dos", 1)
            self.assertEqual(c.obtener("B", 1), "dos")
            self.assertEqual(v.CacheCota(ruta).obtener("B", 1), "dos")

    def test_clave_no_choca(self):
        with tempfile.TemporaryDirectory() as d:
            c = v.CacheCota(os.path.join(d, "c.json"))
            c.guardar("a#1", "cota", None)
            c.guardar("a", "folio", 1)
            self.assertEqual(c.obtener("a#1"), "cota")
            self.assertEqual(c.obtener("a", 1), "folio")


if __name__ == "__main__":
    unittest.main()
