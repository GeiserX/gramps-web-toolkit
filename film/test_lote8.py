import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError

for sibling in ('gate', 'fetch'):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / sibling))

import gwt_ad41 as a
import gwt_film as F

INFO = a.HOST + '/iiif/DEMO/DEMO_0001.jpg/info.json'


class Response(io.BytesIO):
    status = 200

    def __init__(self, url, body):
        super().__init__(body)
        self.url, self.headers = url, Message()
        self.headers['Content-Type'] = 'application/json'

    def geturl(self):
        return self.url


class Site:
    """An invented unit of `views` views; a missing one answers 404."""

    def __init__(self, views):
        self.views, self.asked = views, []

    def open(self, request, timeout):
        url = request.full_url
        view = int(url.split('/')[-2].split('_')[-1].split('.')[0])
        self.asked.append(view)
        if view > self.views:
            raise HTTPError(url, 404, 'no', Message(), io.BytesIO())
        return Response(url, json.dumps({'width': 2600, 'height': 1700}).encode())


class Open:
    def wait(self, lane):
        pass


def run(site, *argv, gate=None):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = a.main(list(argv), opener=site, gate=gate or Open())
    return code, out.getvalue(), err.getvalue()


class Probe(unittest.TestCase):
    def test_the_views_are_counted_without_a_manifest(self):
        for views in (1, 63, 64, 138, 300):
            site = Site(views)
            code, out, _ = run(site, 'count', INFO)
            self.assertEqual((code, json.loads(out)['total_vistas']), (0, views))
            self.assertLess(len(site.asked), 20)

    def test_an_interrupted_count_says_where_to_go_on(self):
        class Stops(Open):
            left = 3

            def wait(self, lane):
                self.left -= 1
                if self.left < 0:
                    raise a.Paused(60, 'x')

        code, out, err = run(Site(138), 'count', INFO, gate=Stops())
        self.assertEqual((code, out), (3, ''))
        self.assertIn('--desde 128 --hasta', err.replace('--desde 128\n', '--desde 128 --hasta'))
        code, out, _ = run(Site(138), 'count', INFO, '--desde', '128', '--hasta', '256')
        self.assertEqual(json.loads(out)['total_vistas'], 138)

    def test_info_gives_size_and_pixels_per_cm(self):
        code, out, _ = run(Site(5), 'info', INFO, '--ancho-cm', '40')
        self.assertEqual(json.loads(out)['pixeles_por_cm'], 65.0)

    def test_the_error_picture_is_not_a_view(self):
        self.assertIsNone(a.info_size(b'{"width": 256, "height": 256}'))

    def test_only_the_archives_info_json_is_asked(self):
        site = Site(5)
        self.assertEqual(run(site, 'info', 'https://example.org/x_0001.jpg/info.json')[0], 2)
        self.assertEqual(site.asked, [])


class Images(unittest.TestCase):
    PIXEL = {'images': {'1': 'data:image/png;base64,QUJD'}, 'stopped': None}

    def test_a_result_wrapped_by_a_background_job_is_unwrapped(self):
        for wrapped in ({'content': json.dumps(self.PIXEL), 'structured': {}},
                        {'content': [{'type': 'text', 'text': json.dumps(self.PIXEL)}]}):
            self.assertEqual(F.images_result(wrapped), self.PIXEL)
        self.assertIsNone(F.images_result({'content': 'nothing'}))

    def test_region_goes_into_the_address(self):
        with tempfile.TemporaryDirectory() as d:
            arkmap = Path(d, 'm.tsv')
            arkmap.write_text('image\tref\n1\tDEMO\n')
            args = ['images-js', '--film', 'DEMO', '--map', str(arkmap), '--image', '1', '--region', '10,20,30,40']
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(F.main(args + ['--url-template', 'https://h.invalid/{ref}/{region}/full/0.jpg']), 0)
            self.assertIn('/DEMO/10,20,30,40/full/0.jpg', out.getvalue())
            with redirect_stderr(io.StringIO()):
                self.assertEqual(F.main(args + ['--url-template', 'https://h.invalid/{ref}.jpg']), 2)


if __name__ == '__main__':
    unittest.main()
