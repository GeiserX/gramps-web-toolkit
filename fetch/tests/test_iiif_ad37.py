"""Synthetic Presentation 3 and transport fixtures, with no live requests."""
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
from gwt_fetch import iiif_ad37 as ad37

ARK = '/ark:/37621/AB12CD34EF56'
URL = ad37.HOST + '/iiif' + ARK + '/manifest.json'
UID = '12345678-abcd-1234-abcd-123456789012'
BASE = ad37.HOST + '/iiif' + ARK + '/' + UID
CID = BASE + '/canvas/0'
PERMA = ad37.HOST + ARK + '/' + UID


def fixture():
    return {'@context': [ad37.CONTEXT[0]], 'id': URL, 'type': 'Manifest', 'items': [{
        'id': CID, 'type': 'Canvas', 'width': 17, 'height': 19, 'items': [{'type': 'AnnotationPage',
            'items': [{'type': 'Annotation', 'motivation': 'painting', 'target': CID, 'body': {
                'id': BASE + '/full/max/0/default.jpg', 'type': 'Image', 'format': 'image/jpeg', 'width': 17,
                'height': 19, 'service': [{'type': 'ImageService3', 'id': BASE}]}}]}]}]}


def raw(obj=None):
    return json.dumps(fixture() if obj is None else obj).encode()


class Response(BytesIO):
    def __init__(self, data, *, url=URL, mime='application/json', length=None):
        super().__init__(data)
        self.status = 200
        self.url = url
        self.headers = Message()
        self.headers['Content-Type'] = mime
        if length is not None:
            self.headers['Content-Length'] = str(length)

    def geturl(self):
        return self.url


class AD37(unittest.TestCase):
    def invoke(self, response, url=URL, number=1):
        gate, opener = Mock(), Mock()
        if isinstance(response, Exception):
            opener.open.side_effect = response
        else:
            opener.open.return_value = response
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            code = ad37.run(url, number, opener=opener, gate=gate)
        return code, out.getvalue(), opener.open.call_args_list, gate

    def test_only_manifest_metadata_and_canonical_view(self):
        code, out, calls, gate = self.invoke(Response(raw()))
        self.assertEqual((code, len(calls)), (0, 1))
        req = calls[0].args[0]
        self.assertEqual((req.full_url, req.get_method()), (URL, 'GET'))
        self.assertFalse(any(req.has_header(h) for h in ('Authorization', 'Cookie', 'Referer')))
        gate.wait.assert_called_once_with(ad37.LANE)
        outcome = json.loads(out)
        self.assertEqual((outcome['vista'], outcome['permalien'], outcome['dimensiones_anunciadas']), (1, PERMA, [17, 19]))
        self.assertEqual(outcome['modo'], 'solo_metadatos')
        self.assertIs(outcome['descarga_verificada'], False)
        self.assertNotIn('default.jpg', out)

    def test_bad_address_and_bad_view_stop_before_network(self):
        for url, n in ((URL+'?q=x', 1), (URL.replace('archives.', 'user@archives.'), 1), (URL, 0), (URL, 3001)):
            self.assertEqual(self.invoke(Response(raw()), url, n)[:3], (2, '', []))

    def test_cross_view_annotation_and_body_are_not_accepted(self):
        for path, field, changed in [([], 'id', CID.replace('/0', '/1')), (['items', 0, 'items', 0], 'target', CID+'x'),
                                    (['items', 0, 'items', 0, 'body'], 'id', 'https://other.example/one.jpg')]:
            m = fixture()
            node = m['items'][0]
            for key in path:
                node = node[key]
            node[field] = changed
            with self.subTest(field=field), self.assertRaises(ValueError):
                ad37.view(raw(m), URL, 1)

    def test_additional_annotation_and_duplicate_json_are_refused(self):
        m = fixture()
        rows = m['items'][0]['items'][0]['items']
        rows.append(rows[0])
        for dat in (raw(m), raw().replace(b'"type": "Manifest"', b'"type": "Bad", "type": "Manifest"', 1)):
            with self.assertRaises(ValueError):
                ad37.view(dat, URL, 1)

    def test_refusals_and_redirections_never_get_second_request(self):
        for code in (301, 401, 403, 429, 503):
            headers = Message()
            headers['Retry-After'] = '60'
            ret, out, calls, gate = self.invoke(HTTPError(URL, code, '', headers, BytesIO()))
            self.assertEqual((ret, out, len(calls)), (3, '', 1))
            if code == 429:
                self.assertEqual(gate.hit.call_args.kwargs['retry_after'], '60')
            if code == 403:
                gate.block.assert_called_once_with(24, 'AD37 HTTP 403')
        self.assertIsNone(ad37.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://other.example'))

    def test_fake_redirect_wrong_media_truncated_and_large_are_stopped(self):
        for resp in (Response(raw(), url=URL+'/other'), Response(raw(), mime='text/html'),
                     Response(raw(), length=len(raw())+1), Response(raw(), length=ad37.LIMIT+1)):
            code, out, calls, _ = self.invoke(resp)
            self.assertEqual((code, out, len(calls)), (3, '', 1))
