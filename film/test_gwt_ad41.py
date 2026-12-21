from contextlib import redirect_stderr, redirect_stdout
import errno
import http.client
from email.message import Message
from importlib.util import find_spec
from io import BytesIO, StringIO
import json
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from urllib.error import HTTPError

# CI runs this package from film/ without installing the wheel.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'gate'))

import gwt_ad41 as a

BASE = a.HOST + '/ark:/57457/vtaSyntheticOnly'
MANIFEST = BASE + '/manifest'
IMAGE = a.HOST + '/iiif/FAKE_REGISTER/SYNTHETIC_0001.JPG'
MEDIA = '/data/files/ad41.diffusion/images/FAKE_REGISTER/SYNTHETIC_0001.JPG'
RENDER = a.HOST+'/archive/download?'+urlencode({'file':a.HOST+MEDIA})


def synthetic():
    c = {'@id': BASE+'/canvas/0/1', '@type':'sc:Canvas', 'width':20, 'height':25,
         'ligeoRestrictedAccess': False, 'ligeoPermalink':BASE+'/img:SYNTHETIC_0001',
         'ligeoClasseur':{'ark':BASE.removeprefix(a.HOST),'unitid':'Exemple 7/3','strImageBase':'SYNTHETIC_0001'},
         'ligeoMediaPath':MEDIA, 'rendering':[{'@id':RENDER,'format':'image/JPG'}],
         'images':[{'on':BASE+'/canvas/0/1','motivation':'sc:painting',
                    'resource':{'@type':'dctypes:Image','format':'image/jpeg','height':1900,'width':2700,
                                'service':{'@id':IMAGE,'@context':a.IMAGE_CONTEXT[0],'profile':a.LEVELS[0]}}}]}
    return {'@id':MANIFEST,'@type':'sc:Manifest','@context':a.PRESENTATION[0],
            'ligeoReUseProfil':{'manifestDownloadable':True},'sequences':[{'canvases':[c]}]}


def jpeg(w, h):
    """A valid baseline grayscale JPEG of zero DCT blocks (all pixels are gray)."""
    def part(marker, body):
        return bytes((255, marker)) + (len(body)+2).to_bytes(2,'big') + body
    quant = part(0xdb,b'\0'+b'\1'*64)
    frame = part(0xc0,b'\10'+h.to_bytes(2,'big')+w.to_bytes(2,'big')+b'\1\1\x11\0')
    one_code = b'\1' + b'\0'*15 + b'\0'
    tables = part(0xc4,b'\0'+one_code+b'\x10'+one_code)
    scan = part(0xda,b'\1\1\0\0\x3f\0')
    bits = 2*((w+7)//8)*((h+7)//8)
    payload = b'\0'*(bits//8)
    if bits % 8:
        payload += bytes(((1 << (8-(bits % 8)))-1,))
    return b'\xff\xd8'+quant+frame+tables+scan+payload+b'\xff\xd9'


def shape_double(data):
    """Transport tests only; the Pillow cases below test genuine JPEG decoding."""
    offset = data.find(b'\xff\xc0')
    if offset < 0:
        raise a.Unavailable('not a synthetic image')
    return (int.from_bytes(data[offset+7:offset+9], 'big'), int.from_bytes(data[offset+5:offset+7], 'big'))


class Reply(BytesIO):
    def __init__(self, body, url, content_type='application/json', headers=None, status=200):
        super().__init__(body)
        self.url, self.status = url, status
        self.headers = Message()
        self.headers['Content-Type'] = content_type
        for k, v in (headers or {}).items():
            self.headers[k] = v

    def geturl(self):
        return self.url


class Opener:
    def __init__(self, entries):
        self.entries = list(entries)
        self.calls = []

    def open(self, req, timeout):
        self.calls.append(req)
        assert req.get_method() == 'GET' and 'Cookie' not in req.headers and 'Authorization' not in req.headers
        reply = self.entries.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class Gate:
    def __init__(self):
        self.waited, self.hits, self.blocks = [], [], []

    def wait(self, lane):
        self.waited.append(lane)

    def hit(self, *args, **kw):
        self.hits.append((args, kw))

    def block(self, *args):
        self.blocks.append(args)


def cli(argv, entries, *, actual_decoder=False):
    opener, gate = Opener(entries), Gate()
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        if actual_decoder:
            code = a.main(argv, opener=opener, gate=gate)
        else:
            with patch.object(a, '_decoder', return_value=shape_double):
                code = a.main(argv, opener=opener, gate=gate)
    return code, json.loads(out.getvalue()) if out.getvalue() else None, err.getvalue(), opener.calls, gate


def payload(doc=None):
    return Reply(json.dumps(synthetic() if doc is None else doc).encode(), MANIFEST)


class ArchiveTest(unittest.TestCase):
    def test_manifest_and_view_never_download_images(self):
        for mode, flags in [('manifest', []), ('view', ['--view','1'])]:
            code, out, err, calls, g = cli([mode,MANIFEST,*flags], [payload()])
            self.assertEqual(code,0, err)
            self.assertEqual(len(calls),1)
            self.assertEqual(out['total_views'],1)
            if mode == 'view':
                self.assertEqual((out['call_number'], out['view'], out['permalink']), ('Exemple 7/3',1,BASE+'/img:SYNTHETIC_0001'))
                self.assertEqual(out['image_size'], [2700,1900])

    def test_exact_crop_and_new_file_only(self):
        with TemporaryDirectory() as root:
            p = Path(root)/'sample.jpg'
            expected = IMAGE+'/17,19,32,48/full/0/default.jpg'
            body = jpeg(32,48)
            argv = ['image',MANIFEST,'--view','1','--out',str(p),'--crop','17,19,32,48']
            code,out,err,calls,g = cli(argv,[payload(), Reply(body,expected,'image/jpeg')])
            self.assertEqual(code,0,err)
            self.assertEqual(calls[1].full_url, expected)
            self.assertEqual(out['call_number'], 'Exemple 7/3')
            self.assertEqual(out['bytes'], len(body))
            self.assertEqual(p.read_bytes(), body)
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            code,_,_,calls,_ = cli(argv,[])
            self.assertEqual((code,len(calls),p.read_bytes()), (2,0,body))

    def test_manifest_must_be_public_exact_https_and_duplicates_are_invalid(self):
        for invalid in (MANIFEST+'?token=z',MANIFEST+'#v',MANIFEST.replace('https:','http:'),
                        MANIFEST.replace('//','//u@'),MANIFEST.replace('www.archives41.fr','archives41.example'),
                        MANIFEST.replace('/manifest','/../manifest')):
            code,_,_,calls,_ = cli(['manifest',invalid],[])
            self.assertEqual((code,len(calls)),(2,0))
        doc = synthetic()
        doc['ligeoReUseProfil']['manifestDownloadable'] = 1
        self.assertEqual(cli(['manifest',MANIFEST],[payload(doc)])[0],2)
        raw = json.dumps(synthetic()).replace('"ligeoRestrictedAccess": false','"ligeoRestrictedAccess": true, "ligeoRestrictedAccess": false')
        self.assertEqual(cli(['manifest',MANIFEST],[Reply(raw.encode(),MANIFEST)])[0],2)

    def test_restricted_malformed_missing_permission_and_no_render_stay_closed(self):
        for flag in (True,1,0,None,'false',[]):
            doc = synthetic(); c = doc['sequences'][0]['canvases'][0]; c['ligeoRestrictedAccess'] = flag
            self.assertEqual(cli(['view',MANIFEST,'--view','1'],[payload(doc)])[0],3)
        del c['ligeoRestrictedAccess']
        self.assertEqual(cli(['view',MANIFEST,'--view','1'],[payload(doc)])[0],3)
        c['ligeoRestrictedAccess'] = False
        c.pop('rendering')
        with TemporaryDirectory() as root:
            argv = ['image',MANIFEST,'--view','1','--out',str(Path(root)/'x.jpg')]
            code,_,_,calls,_ = cli(argv,[payload(doc)])
            self.assertEqual((code,len(calls)),(3,1))

    def test_untrusted_service_or_reference_never_fetches(self):
        for mutate in (
            lambda c: c['images'][0]['resource']['service'].update({'@id':'https://fixture.invalid/iiif/X.JPG'}),
            lambda c: c['images'][0]['resource']['service'].update({'@id':IMAGE+'?session=x'}),
            lambda c: c['images'][0]['resource']['service'].update({'service': {'auth':'no'}}),
            lambda c: c['images'][0].update(on=BASE+'/canvas/0/2'),
            lambda c: c.update(ligeoPermalink=BASE+'/img:SYNTHETIC_0002'),
        ):
            doc=synthetic(); mutate(doc['sequences'][0]['canvases'][0])
            code,_,_,calls,_=cli(['view',MANIFEST,'--view','1'],[payload(doc)])
            self.assertEqual((code,len(calls)),(2,1))

    def test_bad_crop_wrong_jpeg_and_over_limit_save_nothing(self):
        with TemporaryDirectory() as root:
            p = Path(root)/'sample.jpg'
            args=['image',MANIFEST,'--view','1','--out',str(p),'--crop']
            for region in ('2699,1,2,8','9,9,0,8','0,0,2700,1900','1,1,2%,1'):
                code,_,_,calls,_=cli(args+[region],[payload(), Reply(b'not an image', MANIFEST, 'image/jpeg')])
                self.assertEqual((code,len(calls),p.exists()),(2,1,False))
            expected=IMAGE+'/0,0,32,48/full/0/default.jpg'
            for body,headers in [(jpeg(48,32), {}),(b'bad',{}),(jpeg(32,48),{'Content-Length':str(a.IMAGE_LIMIT+1)})]:
                code,_,_,calls,_=cli(args+['0,0,32,48'],[payload(),Reply(body,expected,'image/jpeg',headers)])
                self.assertEqual((code,len(calls),p.exists()),(3,2,False))

    def test_rate_refusal_redirect_and_wall_do_not_retry_or_switch_route(self):
        for status in (302,401,403,429,503):
            headers=Message();headers['Retry-After']='9000';headers['Location']='https://fixture.invalid/'
            code,out,_,calls,g=cli(['view',MANIFEST,'--view','1'],[HTTPError(MANIFEST,status,'test',headers,BytesIO())])
            self.assertEqual((code,out,len(calls)),(3,None,1))
            if status in (429,503):
                self.assertEqual(g.hits[0][1]['retry_after'],'9000')
            elif status in (401,403):
                self.assertEqual(g.blocks[0][0],24)
        reply=Reply(b'<title>just a moment...</title>',MANIFEST,'text/html')
        code,_,_,calls,g=cli(['view',MANIFEST,'--view','1'],[reply])
        self.assertEqual((code,len(calls)),(3,1))
        self.assertTrue(g.hits)
        self.assertIsNone(a.NoRedirect().redirect_request(None,None,302,'',{},MANIFEST))

    def test_preview_dimensions_are_bounded_using_service_not_canvas(self):
        route,pixels=a.image_request(IMAGE,(2700,1900),None)
        self.assertEqual(route,IMAGE+'/full/1600,/0/default.jpg')
        self.assertLessEqual(pixels[0]*pixels[1],a.PIXEL_LIMIT)

    def test_render_must_advertise_the_exact_original_even_on_same_host(self):
        with TemporaryDirectory() as root:
            argv = ['image',MANIFEST,'--view','1','--out',str(Path(root)/'proof.jpg')]
            other = a.HOST+'/archive/download?'+urlencode({'file':a.HOST+MEDIA.replace('0001','0002')})
            for wrong in (other, RENDER+'&file=x', RENDER+'#different', a.HOST+'/archive/download'):
                doc = synthetic(); canvas = doc['sequences'][0]['canvases'][0]
                canvas['rendering'][0]['@id'] = wrong
                code,_,_,calls,_ = cli(argv,[payload(doc), Reply(b'ignored',MANIFEST)])
                self.assertEqual((code,len(calls)),(3,1))

    def test_anubis_pauses_the_gate_without_retry_at_200_and_503(self):
        html = b'<title>Access verification</title><script id="anubis_challenge">{}</script>'
        headers = Message(); headers['Content-Type']='text/html'
        for response in (Reply(html,MANIFEST,'text/html'), HTTPError(MANIFEST,503,'test',headers,BytesIO(html))):
            code,_,_,calls,g = cli(['manifest',MANIFEST],[response])
            self.assertEqual((code,len(calls),len(g.hits)),(3,1,1))

    def test_missing_decoder_stops_before_manifest(self):
        with TemporaryDirectory() as root, patch.object(a, '_decoder', side_effect=a.Unavailable('extra crop')):
            code,_,err,calls,_=cli(['image',MANIFEST,'--view','1','--out',str(Path(root)/'out.jpg')],[],actual_decoder=True)
            self.assertEqual((code,len(calls)),(3,0))
            self.assertIn('extra crop',err)

    @unittest.skipUnless(find_spec('PIL') is not None, 'requires the Toolkit crop extra to test real decoding')
    def test_valid_jpeg_is_decoded_and_marker_bearing_truncation_is_not_saved(self):
        with TemporaryDirectory() as root:
            p = Path(root)/'proof.jpg'
            target = IMAGE+'/0,0,32,48/full/0/default.jpg'
            args = ['image',MANIFEST,'--view','1','--out',str(p),'--crop','0,0,32,48']
            real = jpeg(32,48)
            self.assertEqual(a._decoder()(real), (32,48))
            missing_scan = real[:real.index(b'\xff\xda')] + b'\xff\xd9'
            self.assertTrue(missing_scan.startswith(b'\xff\xd8') and missing_scan.endswith(b'\xff\xd9'))
            code,_,_,calls,_ = cli(args,[payload(), Reply(missing_scan,target,'image/jpeg')],actual_decoder=True)
            self.assertEqual((code,len(calls),p.exists()),(3,2,False))
            code,_,err,calls,_ = cli(args,[payload(), Reply(real,target,'image/jpeg')],actual_decoder=True)
            self.assertEqual((code,len(calls)),(0,2),err)
            self.assertEqual(p.read_bytes(),real)


class Broken(Reply):
    """A reply whose body read fails the way a cut or reset connection does."""
    def __init__(self, exc):
        super().__init__(b'', MANIFEST)
        self.exc = exc

    def read(self, *args):
        raise self.exc


class PausedGate(Gate):
    def wait(self, lane):
        raise a.Paused(3600, 'AD41 HTTP 403')


class HouseFitTest(unittest.TestCase):
    def test_a_refusal_names_its_reason(self):
        code,_,err,calls,_ = cli(['view',MANIFEST,'--view','2'],[payload()])
        self.assertEqual((code,len(calls)),(2,1))
        self.assertIn('out of range', err)
        code,_,err,_,_ = cli(['view',MANIFEST,'--view','1'],[Reply(b'{',MANIFEST)])
        self.assertEqual(code,2)
        self.assertIn('not readable JSON', err)

    def test_a_cut_or_reset_body_is_an_archive_failure_not_a_local_one(self):
        for exc in (http.client.IncompleteRead(b'abc', 9), ConnectionResetError(errno.ECONNRESET, 'reset')):
            code,_,err,calls,_ = cli(['manifest',MANIFEST],[Broken(exc)])
            self.assertEqual((code,len(calls)),(3,1), err)
            self.assertIn('did not answer in full', err)

    def test_view_cites_without_a_download_announcement_but_image_refuses(self):
        doc = synthetic(); doc['sequences'][0]['canvases'][0].pop('rendering')
        code,out,err,calls,_ = cli(['view',MANIFEST,'--view','1'],[payload(doc)])
        self.assertEqual((code,len(calls)),(0,1), err)
        self.assertEqual((out['call_number'], out['download_announced']), ('Exemple 7/3', False))
        self.assertTrue(cli(['view',MANIFEST,'--view','1'],[payload()])[1]['download_announced'])

    def test_a_missing_output_folder_spends_no_request(self):
        with TemporaryDirectory() as root:
            argv = ['image',MANIFEST,'--view','1','--out',str(Path(root)/'missing'/'x.jpg')]
            code,_,err,calls,_ = cli(argv,[payload()])
            self.assertEqual((code,len(calls)),(2,0))
            self.assertIn('not a writable folder', err)

    def test_preview_stays_in_the_pixel_limit_when_the_server_rounds_the_height_up(self):
        for size in ((1500,2784),(1000,2000),(2700,1900)):
            route,(width,height) = a.image_request(IMAGE,size,None)
            self.assertLessEqual(width*math.ceil(height), a.PIXEL_LIMIT, size)
        with self.assertRaises(a.Invalid):
            a.image_request(IMAGE,(30000,1),None)

    def test_a_filesystem_without_hard_links_still_saves_a_new_private_file(self):
        for code in (errno.ENOTSUP, errno.EPERM, errno.EXDEV):
            unsupported = OSError(code, 'no hard links here')
            with TemporaryDirectory() as root, patch.object(a.os, 'link', side_effect=unsupported):
                p = Path(root)/'x.jpg'
                a._save_new(p, b'data')
                self.assertEqual((p.read_bytes(), p.stat().st_mode & 0o777), (b'data', 0o600), code)
                with self.assertRaises(FileExistsError):
                    a._save_new(p, b'other')
                self.assertEqual(p.read_bytes(), b'data')
                self.assertEqual([x.name for x in Path(root).iterdir()], ['x.jpg'])

    def test_a_failed_fallback_write_leaves_no_partial_file(self):
        class Full:
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def write(self, data):
                raise OSError(errno.ENOSPC, 'No space left on device')
        unsupported = OSError(errno.ENOTSUP, 'no hard links here')
        with TemporaryDirectory() as root, patch.object(a.os, 'link', side_effect=unsupported), \
                patch.object(a.os, 'fdopen', return_value=Full()):
            p = Path(root)/'x.jpg'
            with self.assertRaises(OSError):
                a._save_new(p, b'data')
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_out_must_be_a_jpeg_name_before_any_request(self):
        with TemporaryDirectory() as root:
            code,_,err,calls,_ = cli(['image',MANIFEST,'--view','1','--out',str(Path(root)/'x.png')],[payload()])
            self.assertEqual((code,len(calls)),(2,0))
            self.assertIn('must end in .jpg', err)

    def test_a_local_write_failure_is_exit_4_and_names_it(self):
        refused = OSError(errno.EACCES, 'Permission denied')
        with TemporaryDirectory() as root, patch.object(a.os, 'link', side_effect=refused):
            p = Path(root)/'x.jpg'
            argv = ['image',MANIFEST,'--view','1','--out',str(p),'--crop','17,19,32,48']
            reply = Reply(jpeg(32,48),IMAGE+'/17,19,32,48/full/0/default.jpg','image/jpeg')
            code,out,err,calls,_ = cli(argv,[payload(), reply])
            self.assertEqual((code,out,len(calls)),(4,None,2))
            self.assertIn('could not write the local file: Permission denied', err)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_a_pause_says_why_and_how_to_clear_it(self):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = a.main(['manifest',MANIFEST,'--gate-dir','/fixture/gate'], opener=Opener([]), gate=PausedGate())
        self.assertEqual(code,3)
        self.assertIn('AD41 HTTP 403', err.getvalue())
        self.assertIn('gwt-gate --dir /fixture/gate clear', err.getvalue())

    def test_the_gate_lives_in_its_own_dir_and_can_be_moved(self):
        for flags, expected in (([], a.GATE_DIR), (['--gate-dir','/fixture/gate'], '/fixture/gate')):
            with patch.object(a, 'Gate') as made, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                a.main(['manifest',MANIFEST,*flags], opener=Opener([payload()]))
            self.assertEqual(made.call_args.args[0], expected)
        self.assertEqual(a.GATE_DIR, '~/.cache/gwt-gate-ad41')
