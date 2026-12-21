"""Two synthetic metadata profiles: no family data or live network."""
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'gate'))
from gwt_fetch import archive_route, public_iiif_meta as meta

GAL = meta.BNF + 'synthetic1/manifest.json'
CAT = meta.MDC + 'Ejemplo:1234/manifest.json'
CANVAS3 = meta.BNF + 'synthetic1/f9/canvas'
CANVAS2 = meta.CDM + 'Ejemplo:2345/canvas/c0'
EXT = 'https://other.example/iiif/123/manifest.json'


def fixture(url):
    if url == GAL:
        return {'@context': 'http://iiif.io/api/presentation/3/context.json', 'id': url, 'type': 'Manifest',
                'items': [{'id': CANVAS3, 'type': 'Canvas', 'width': 30, 'height': 40,
                           'items': [{'id': 'https://other.example/no-fetch'}]}]}
    return {'@context': 'http://iiif.io/api/presentation/2/context.json', '@type': 'sc:Manifest',
            '@id': meta.CDM+'Ejemplo:1234/manifest.json', 'sequences': [{'canvases': [
                {'@id': CANVAS2, '@type': 'sc:Canvas', 'width': 40, 'height': 50,
                 'images': [{'@id': 'https://other.example/no-fetch'}]}]}]}


def encoded(doc):
    return json.dumps(doc).encode()


class Response(BytesIO):
    def __init__(self, url, body, *, mime='application/json', length=None):
        super().__init__(body)
        self.url, self.status, self.headers = url, 200, Message()
        self.headers['Content-Type'] = mime
        if length is not None:
            self.headers['Content-Length'] = str(length)

    def geturl(self):
        return self.url


class PublicMetadata(unittest.TestCase):
    def invoke(self, url, response, ordinal=1):
        op, gate = Mock(), Mock()
        if isinstance(response, Exception):
            op.open.side_effect = response
        else:
            op.open.return_value = response
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            code = meta.run(url, ordinal, opener=op, gate=gate)
        return code, out.getvalue(), op, gate

    def test_one_manifest_and_no_image_requests(self):
        for url, name, ver, size in ((GAL, 'gallica', 3, [30, 40]), (CAT, 'mdc', 2, [40, 50])):
            with self.subTest(url=url):
                selected = archive_route.choose(url)
                self.assertEqual((selected['perfil'], selected['modo'], selected['comando']),
                                 (name, 'solo_metadatos', 'gwt-fetch archive-meta'))
                code, out, op, gate = self.invoke(url, Response(url, encoded(fixture(url))))
                self.assertEqual(code, 0)
                op.open.assert_called_once()
                req = op.open.call_args.args[0]
                self.assertEqual((req.full_url, req.get_method()), (url, 'GET'))
                self.assertFalse(any(req.has_header(h) for h in ('Authorization','Cookie','Referer')))
                gate.wait.assert_called_once_with(f'{name}-iiif-metadata')
                result = json.loads(out)
                self.assertEqual((result['presentation'], result['vista'], result['total_vistas'],
                                  result['dimensiones_anunciadas']), (ver, 1, 1, size))
                self.assertIs(result['descarga_verificada'], False)
                self.assertNotIn('other.example', out)

    def test_wrong_hosts_ordinals_or_parameters_are_rejected(self):
        for url, ordinal in ((EXT, 1), (GAL+'?key=dummy', 1), (CAT.replace(meta.MDC, meta.CDM), 1), (CAT, 0)):
            code, out, op, _ = self.invoke(url, Response(url, b'{}'), ordinal)
            self.assertEqual((code, out, op.open.call_count), (2, '', 0))

    def test_manifest_identity_and_canvas_scope_are_required(self):
        for url, field in ((GAL, 'id'), (CAT, '@id')):
            wrong_manifest = fixture(url); wrong_manifest[field] = EXT
            wrong_canvas = fixture(url)
            rows = wrong_canvas['items'] if url == GAL else wrong_canvas['sequences'][0]['canvases']
            rows[0][field] = EXT
            for obj in (wrong_manifest, wrong_canvas):
                with self.assertRaises(ValueError):
                    meta.view(encoded(obj), url, 1)

    def test_v2_multiple_sequences_and_duplicate_keys_are_refused(self):
        doc = fixture(CAT); doc['sequences'] += doc['sequences']
        for url, raw in ((CAT, encoded(doc)), (GAL, encoded(fixture(GAL)).replace(b'"type": "Manifest"',
                              b'"type": "Bad", "type": "Manifest"', 1))):
            with self.assertRaises(ValueError):
                meta.view(raw, url, 1)

    def test_redirect_refusal_media_and_truncation_stop(self):
        headers = Message(); headers['Retry-After'] = '60'
        for status in (301, 401, 403, 429, 503):
            code, out, op, gate = self.invoke(GAL, HTTPError(GAL, status, '', headers, BytesIO()))
            self.assertEqual((code, out, op.open.call_count), (3, '', 1))
            if status == 429:
                self.assertEqual(gate.hit.call_args.kwargs['retry_after'], '60')
            if status == 403:
                self.assertEqual(gate.block.call_args.args[0], 24)
        payload = encoded(fixture(GAL))
        for response in (Response(GAL, payload, mime='text/html'), Response(EXT, payload),
                         Response(GAL, payload, length=len(payload)+1)):
            code, out, op, _ = self.invoke(GAL, response)
            self.assertEqual((code, out, op.open.call_count), (3, '', 1))
        self.assertIsNone(meta.NoRedirect().redirect_request(None,None,302,'',{},EXT))
