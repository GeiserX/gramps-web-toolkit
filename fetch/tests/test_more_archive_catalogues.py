"""The extension only recognizes catalogue forms, never account, media or request URLs."""
import unittest
from unittest.mock import patch

from gwt_fetch import archive_route as route


class MoreCatalogues(unittest.TestCase):
    def test_exact_catalogues_are_advisory_offline(self):
        cases = (
            ('https://pares.mcu.es/ParesBusquedas20/catalogo/description/12345678', 'pares'),
            ('https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/12345678', 'pares'),
            ('https://archivodiocesano.com/servicios-de-documentacion/archivo-digital/', 'orihuela'),
            ('https://arxiudigital.maioricasacra.org/', 'mallorca'),
            ('https://www.archivonacional.gob.cl/servicios/consulta-nuestros-catalogos-en-linea', 'archivo-nacional-chile'),
            ('https://archives.meuse.fr/ark:/52669/3f8mgv2xcjd5', 'ad55'),
            ('https://archives.landes.fr/faire-une-recherche/archives-numerisees/etat-civil', 'ad40'),
        )
        with patch('socket.create_connection', side_effect=AssertionError), patch('socket.getaddrinfo', side_effect=AssertionError):
            for url, profile in cases:
                with self.subTest(url=url):
                    self.assertEqual(route.choose(url), {'perfil': profile, 'modo': 'catalogo', 'comando': None,
                                                          'acceso_verificado': False, 'fallback': False})

    def test_unsupported_partner_account_or_media_link_never_routes(self):
        urls = (
            'https://pares.mcu.es/ParesBusquedas20/catalogo/description/12345678?token=dummy',
            'https://pares.mcu.es/ParesBusquedas20/ViewImage.do?accion=42',
            'https://pares.cultura.gob.es/ParesBusquedas20/catalogo/show/12345678',
            'https://pares.cultura.gob.es/ParesBusquedas20/catalogo/description/12345678?token=dummy',
            'https://pares.cultura.gob.es.example/ParesBusquedas20/catalogo/description/12345678',
            'https://pares.mcu.es.example/ParesBusquedas20/catalogo/description/12345678',
            'https://arxiudigital.maioricasacra.org/login',
            'https://archivodiocesano.com/servicios-de-documentacion/archivo-digital/payment',
            'https://archives.meuse.fr/ark:/52669/3f8mgv2xcjd5/other',
        )
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(route.choose(url)['modo'], 'sin_ruta')
