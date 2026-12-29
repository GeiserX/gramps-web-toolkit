"""Antenati's Referer, Canadiana viewer URLs, and Image API bases fetched at native width. Offline."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest

from gwt_fetch import iiif, net
from test_fetch import V2, FakeClient, Resp, ns, rows

FIX = Path(__file__).parent / "fixtures" / "iiif"
ANTENATI = "https://antenati.cultura.gov.it/"
MANIFEST = "https://dam-antenati.cultura.gov.it/antenati/containers/Ex4mple/manifest"


def jpeg(width: int, height: int = 100) -> bytes:
    """The header of a baseline JPEG of this size: enough for a width check, no pixels."""
    app0 = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = b"\xff\xc0\x00\x0b\x08" + height.to_bytes(2, "big") + width.to_bytes(2, "big") + b"\x01\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof0 + b"\xff\xd9"


def waf(body: Resp):
    """Antenati's WAF: 403 unless the Referer is the portal itself."""
    def answer(url, params, referer):
        return body if referer == ANTENATI else Resp(b"<html>403 Forbidden</html>", "text/html", 403)
    return answer


class RefererClient(FakeClient):
    """A FakeClient whose routes also see the Referer, so a route can play a WAF."""

    def get(self, url, referer=None, stream=False, params=None, **kw):
        self.calls.append((url, referer, params))
        for key, val in self.routes.items():
            if url == key or (key.endswith("*") and url.startswith(key[:-1])):
                r = val(url, params, referer) if callable(val) else val
                r.url = r.url or url
                return r
        return Resp(b"not found", status=404, url=url)


def antenati_routes():
    return {
        MANIFEST: waf(Resp((FIX / "antenati_manifest.json").read_bytes(), "application/json")),
        "https://iiif-antenati.cultura.gov.it/iiif/2/aAaa111/info.json": waf(Resp(
            json.dumps({"@id": "https://iiif-antenati.cultura.gov.it/iiif/2/aAaa111", "width": 4929,
                        "height": 3781, "protocol": "http://iiif.io/api/image"}), "application/json")),
        "https://iiif-antenati.cultura.gov.it/iiif/2/aAaa111/full/max/0/default.jpg":
            waf(Resp(jpeg(3610), "image/jpeg")),
        "https://iiif-antenati.cultura.gov.it/iiif/2/aAaa111/full/4929,/0/default.jpg":
            waf(Resp(jpeg(4929), "image/jpeg")),
    }


def test_antenati_manifest_url_gets_the_portal_referer():
    assert iiif.resolve(MANIFEST, None) == (MANIFEST, ANTENATI)
    image = "https://iiif-antenati.cultura.gov.it/iiif/2/aAaa111/info.json"
    assert iiif.resolve(image, None) == (image, ANTENATI)
    viewer = "https://viewer.example/m?manifest=" + MANIFEST
    assert iiif.resolve(viewer, None) == (MANIFEST, ANTENATI)
    # every other host keeps the Referer it had: the URL itself
    assert iiif.resolve("https://m.example/2.json", None) == ("https://m.example/2.json",) * 2
    assert iiif.resolve("https://v.example/x?manifest=https%3A%2F%2Fm%2F1.json", None) == \
        ("https://m/1.json", "https://v.example/x?manifest=https%3A%2F%2Fm%2F1.json")


@pytest.mark.parametrize("portal, prefix", [(iiif.AD37, "https://"), (iiif.AD41, "https://www.")])
@pytest.mark.parametrize("www", [False, True])
def test_archive_manifest_and_image_headers(portal, prefix, www, tmp_path, monkeypatch):
    domain = portal.removeprefix("https://").removeprefix("www.")
    assert portal == prefix + domain
    root = "https://" + ("www." if www else "") + domain
    manifest = root + "example/manifest"
    image = root + "iiif/example/full/full/0/default.jpg"
    assert iiif.portal_referer(manifest) == portal
    assert iiif.portal_referer(image) == portal
    client = net.Client(delay=0)
    sent = []

    def send(request, **kwargs):
        sent.append(request.url)
        assert request.headers["Referer"] == portal
        agent = request.headers["User-Agent"]
        assert agent == net.USER_AGENT and "gwt-fetch/" in agent and "gramps-web-toolkit" in agent
        if request.url == manifest:
            canvas = {"images": [{"resource": {"@id": image}}]}
            return Resp(json.dumps({"sequences": [{"canvases": [canvas]}]}), "application/json")
        assert request.url == image
        return Resp(jpeg(1000), "image/jpeg")

    monkeypatch.setattr(client.session, "send", send)
    assert iiif.run(ns(url=manifest, out=str(tmp_path)), client) == 0
    assert sent == [manifest, image]


def test_antenati_manifest_fetches_through_the_waf(tmp_path):
    c = RefererClient(antenati_routes())
    rc = iiif.run(ns(url=MANIFEST, out=str(tmp_path), pages="1"), c)
    assert rc == 0
    assert all(ref == ANTENATI for _, ref, _ in c.calls), c.calls
    got = rows(tmp_path / "manifest.tsv")
    assert [(r["file"], r["manifest_url"]) for r in got] == [("0001_pag-1.jpg", MANIFEST)]


def test_positive_control_the_old_referer_gets_403(tmp_path, monkeypatch):
    """The fake WAF can say no: with the old mapping (the manifest URL as Referer) the run gets 403."""
    monkeypatch.setattr(iiif, "portal_referer", lambda url: None)
    c = RefererClient(antenati_routes())
    with pytest.raises(RuntimeError, match="HTTP 403"):
        iiif.run(ns(url=MANIFEST, out=str(tmp_path), pages="1"), c)
    assert c.calls == [(MANIFEST, MANIFEST, None)]


def test_native_flag_fetches_info_width_not_max(tmp_path):
    c = RefererClient(antenati_routes())
    rc = iiif.run(ns(url=MANIFEST, out=str(tmp_path), pages="1", native=True), c)
    assert rc == 0
    got = rows(tmp_path / "manifest.tsv")
    assert got[0]["image_url"] == "https://iiif-antenati.cultura.gov.it/iiif/2/aAaa111/full/4929,/0/default.jpg"
    assert iiif.pixel_width((tmp_path / "0001_pag-1.jpg").read_bytes()) == 4929


def test_native_after_a_capped_run_adds_the_native_file(tmp_path):
    """Re-running a full/max download with --native in the same folder gets the native width beside it."""
    c = RefererClient(antenati_routes())
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path), pages="1"), c) == 0
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path), pages="1", native=True), c) == 0
    assert iiif.pixel_width((tmp_path / "0001_pag-1.jpg").read_bytes()) == 3610       # kept
    assert iiif.pixel_width((tmp_path / "0001_pag-1_native.jpg").read_bytes()) == 4929
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_pag-1.jpg", "0001_pag-1_native.jpg"]


def test_native_resume_sends_only_the_manifest_request(tmp_path):
    c = RefererClient(antenati_routes())
    iiif.run(ns(url=MANIFEST, out=str(tmp_path), pages="1", native=True), c)
    n = len(c.calls)
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path), pages="1", native=True), c) == 0
    assert [u for u, _, _ in c.calls[n:]] == [MANIFEST]


def test_native_list_prints_the_info_json(capsys):
    c = RefererClient(antenati_routes())
    assert iiif.run(ns(url=MANIFEST, pages="1", native=True, list=True), c) == 0
    assert capsys.readouterr().out.strip().endswith("/iiif/2/aAaa111/info.json")


def test_canadiana_viewer_becomes_its_manifest():
    assert iiif.resolve("https://heritage.canadiana.ca/view/oocihm.lac_reel_x0000/5", None)[0] == \
        "https://heritage.canadiana.ca/iiif/oocihm.lac_reel_x0000/manifest"
    assert iiif.resolve("https://heritage.canadiana.ca/view/oocihm.lac_reel_x0000", None)[0] == \
        "https://heritage.canadiana.ca/iiif/oocihm.lac_reel_x0000/manifest"
    m = "https://heritage.canadiana.ca/iiif/oocihm.lac_reel_x0000/manifest"
    assert iiif.resolve(m, None) == (m, m)


def test_lookalike_hosts_are_not_rewritten():
    for url in ("https://evilcanadiana.ca/view/x", "https://canadiana.ca.example/view/x"):
        assert iiif.resolve(url, None) == (url, url)
    port = "https://DAM-ANTENATI.cultura.gov.it:443/antenati/containers/Ex4mple/manifest"
    assert iiif.resolve(port, None) == (port, ANTENATI)


def test_canadiana_run_waits_ten_seconds_between_requests(tmp_path, capsys):
    """Its robots.txt asks for a 10 s crawl delay; the default 1 s is raised, a longer one kept."""
    m = "https://heritage.canadiana.ca/iiif/oocihm.lac_reel_x0000/manifest"
    for given, want in ((1.0, 10.0), (15.0, 15.0)):
        c = FakeClient({m: Resp(json.dumps({"items": []}), "application/json")})
        c.delay = given
        iiif.run(ns(url="https://heritage.canadiana.ca/view/oocihm.lac_reel_x0000", out=str(tmp_path)), c)
        assert c.delay == want
    assert "10 s" in capsys.readouterr().err


# ---------------------------------------------------------------- --image-base

AD = "https://archives.example.fr/iiif/ark:/00000/exemple"


def ad_routes(served_width):
    info = (FIX / "ad_info.json").read_bytes()
    return {
        f"{AD}/f12/info.json": Resp(info, "application/json"),
        f"{AD}/f12/full/3904,/0/default.jpg": Resp(jpeg(served_width), "image/jpeg"),
        f"{AD}/f12/full/max/0/default.jpg": Resp(b"", "text/html", 302),
    }


def test_image_base_fetches_native_width_with_a_row(tmp_path):
    c = FakeClient(ad_routes(3904))
    rc = iiif.run(ns(url=None, image_base=f"{AD}/f12/info.json", out=str(tmp_path)), c)
    assert rc == 0
    got = rows(tmp_path / "manifest.tsv")
    assert [(r["file"], r["image_url"], r["manifest_url"]) for r in got] == [
        ("0001_f12.jpg", f"{AD}/f12/full/3904,/0/default.jpg", f"{AD}/f12/info.json")]
    assert len(got[0]["sha256"]) == 64


def test_image_base_refuses_an_upscaled_file(tmp_path, capsys):
    c = FakeClient(ad_routes(4400))
    rc = iiif.run(ns(url=None, image_base=f"{AD}/f12", out=str(tmp_path)), c)
    assert rc == 1
    assert "4400 px wide, info.json says 3904" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.jpg")) and not (tmp_path / "manifest.tsv").exists()


def test_image_base_refuses_a_downscaled_file(tmp_path):
    rc = iiif.run(ns(url=None, image_base=f"{AD}/f12", out=str(tmp_path)), FakeClient(ad_routes(1600)))
    assert rc == 1 and not list(tmp_path.glob("*.jpg"))


def test_image_base_page_placeholder_and_missing_page(tmp_path):
    c = FakeClient(ad_routes(3904))
    rc = iiif.run(ns(url=None, image_base=AD + "/f{page}/info.json", pages="11-12", out=str(tmp_path)), c)
    assert rc == 1  # f11 has no info.json; f12 is still fetched
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0012_f12.jpg"]
    with pytest.raises(SystemExit, match="needs --pages"):
        iiif.image_bases(AD + "/f{page}", None)
    with pytest.raises(SystemExit, match="give an end"):
        iiif.image_bases(AD + "/f{page}", "3-")


def test_image_base_pages_are_checked():
    with pytest.raises(SystemExit, match="selects no page"):
        iiif.image_bases(AD + "/f{page}", "5-3")
    with pytest.raises(SystemExit, match="no \\{page\\}"):
        iiif.image_bases(AD + "/f12", "1-9")
    with pytest.raises(SystemExit, match="--pages wants"):
        iiif.image_bases(AD + "/f{page}", "a-b")
    assert iiif.image_bases(AD + "/f_{page:04}/info.json", "7,9-10") == [
        (7, AD + "/f_0007"), (9, AD + "/f_0009"), (10, AD + "/f_0010")]
    # the trailing d of a format-like spec is accepted too
    assert iiif.image_bases(AD + "/f_{page:04d}", "81") == [(81, AD + "/f_0081")]
    assert iiif.image_bases(AD + "/f_{page:4}", "81") == [(81, AD + "/f_0081")]
    # --pad zero-pads a plain {page}; an explicit width in the URL wins over --pad
    assert iiif.image_bases(AD + "/f_{page}", "81", pad=4) == [(81, AD + "/f_0081")]
    assert iiif.image_bases(AD + "/f_{page:03}", "81", pad=5) == [(81, AD + "/f_081")]
    # a manifest's open-ended range still runs to the last canvas
    assert iiif.parse_pages("2,4-", 5) == [2, 4, 5]


def test_image_base_refuses_labels(tmp_path):
    with pytest.raises(SystemExit, match="--labels"):
        iiif.run(ns(url=None, image_base=f"{AD}/f12", labels="x", out=str(tmp_path)), FakeClient({}))


def test_image_base_resume_sends_no_request(tmp_path):
    c = FakeClient(ad_routes(3904))
    iiif.run(ns(url=None, image_base=f"{AD}/f12", out=str(tmp_path)), c)
    n = len(c.calls)
    assert iiif.run(ns(url=None, image_base=f"{AD}/f12", out=str(tmp_path)), c) == 0
    assert c.calls[n:] == []


def test_image_base_file_on_disk_without_a_row_gets_its_row_back(tmp_path):
    c = FakeClient(ad_routes(3904))
    iiif.run(ns(url=None, image_base=f"{AD}/f12", out=str(tmp_path)), c)
    (tmp_path / "manifest.tsv").unlink()
    n = len(c.calls)
    assert iiif.run(ns(url=None, image_base=f"{AD}/f12", out=str(tmp_path)), c) == 0
    assert [u for u, *_ in c.calls[n:]] == [f"{AD}/f12/info.json"]  # the image is not fetched again
    assert [r["image_url"] for r in rows(tmp_path / "manifest.tsv")] == [f"{AD}/f12/full/3904,/0/default.jpg"]


def test_info_json_given_as_manifest_points_at_image_base():
    c = FakeClient({f"{AD}/f12/info.json": Resp((FIX / "ad_info.json").read_bytes(), "application/json")})
    with pytest.raises(SystemExit, match="--image-base"):
        iiif.run(ns(url=f"{AD}/f12/info.json"), c)


def test_pixel_width_reads_jpeg_and_png_headers():
    assert iiif.pixel_width(jpeg(3904, 2900)) == 3904
    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (1234).to_bytes(4, "big") + (99).to_bytes(4, "big")
    assert iiif.pixel_width(png) == 1234
    assert iiif.pixel_width(b"<html>") is None
    # fill bytes (0xFF) may pad the space before any marker
    assert iiif.pixel_width(b"\xff\xd8\xff" + jpeg(3904)[2:]) == 3904
    # a file that is not a JPEG is not read as one, even when a marker-like byte follows
    assert iiif.pixel_width(b"GI" + jpeg(3904)[20:]) is None
    PIL = pytest.importorskip("PIL.Image")
    import io
    for kw in ({}, {"progressive": True}):
        buf = io.BytesIO()
        PIL.new("RGB", (777, 55)).save(buf, "JPEG", **kw)
        assert iiif.pixel_width(buf.getvalue()) == 777


def test_iiif_without_a_url_or_image_base_stops_with_a_message():
    with pytest.raises(SystemExit, match="give a manifest or viewer URL"):
        iiif.run(ns(url=None), FakeClient({}))


def test_image_base_on_antenati_sends_the_portal_referer(tmp_path):
    base = "https://iiif-antenati.cultura.gov.it/iiif/2/aAaa111"
    rc = iiif.run(ns(url=None, image_base=f"{base}/info.json", out=str(tmp_path)), RefererClient(antenati_routes()))
    assert rc == 0
    assert [r["image_url"] for r in rows(tmp_path / "manifest.tsv")] == [f"{base}/full/4929,/0/default.jpg"]


def test_image_base_names_an_html_answer_and_saves_nothing(tmp_path, capsys):
    routes = ad_routes(3904)
    routes[f"{AD}/f12/full/3904,/0/default.jpg"] = Resp(b"<html>viewer</html>", "text/html", 200)
    assert iiif.run(ns(url=None, image_base=f"{AD}/f12", out=str(tmp_path)), FakeClient(routes)) == 1
    assert "200 text/html" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.jpg"))


def test_a_manifest_with_an_image_context_is_not_taken_for_info_json():
    v3 = {"@context": ["http://iiif.io/api/image/3/context.json", "http://iiif.io/api/presentation/3/context.json"],
          "type": "Manifest", "items": []}
    assert not iiif._is_image_info(v3)
    assert iiif._is_image_info(json.loads((FIX / "ad_info.json").read_text()))


def test_pages_named_twice_are_fetched_once():
    assert iiif.parse_pages("3,1-3", 5) == [3, 1, 2]


# ---------------------------------------------------------------- --region: cut server-side

REGION = "pct:50,0,50,100"
REGION_URL = "pct:50,0,50,100/max/0/default.jpg"


def test_check_region_accepts_pixel_and_pct_and_strips_space():
    assert iiif.check_region(None) is None
    assert iiif.check_region("100,200,800,600") == "100,200,800,600"
    assert iiif.check_region(" pct:50,0,50,100 ") == "pct:50,0,50,100"
    assert iiif.check_region("pct:12.5,0,37.5,100") == "pct:12.5,0,37.5,100"


def test_check_region_refuses_a_typo_before_any_request():
    for bad in ("50,0,50", "pct:50", "half", "50,0,50,100,3", "pct:50,0,50,", "pct:50,0,50,100 " + "x"):
        with pytest.raises(SystemExit, match="--region wants"):
            iiif.check_region(bad)


def test_region_widths_pct_rounding_and_pixel_clipping():
    assert iiif.region_widths("pct:0,0,50,100", 3904) == {1952}
    assert iiif.region_widths("pct:0,0,33.3,100", 3904) == {1300, 1301}  # the server's rounding decides
    assert iiif.region_widths("3700,0,800,100", 3904) == {204}          # clipped at the right edge


def test_candidates_with_a_region_cut_it_server_side():
    cs = iiif.canvases(V2)
    assert iiif.candidates(cs[0], REGION) == [f"https://img/iiif/2/A/{REGION_URL}",
                                              "https://img/iiif/2/A/pct:50,0,50,100/full/0/default.jpg"]
    assert iiif.candidates(cs[2], REGION) == ["https://img/static/C.jpg"]  # a static image arrives whole


def test_region_run_fetches_the_cut_and_resumes(tmp_path):
    routes = {
        "https://m/manifest": Resp(json.dumps(V2), "application/json"),
        f"https://img/iiif/2/A/{REGION_URL}": Resp(jpeg(1952), "image/jpeg"),
        f"https://img/iiif/2/B/{REGION_URL}": Resp(jpeg(1952), "image/jpeg"),
        "https://img/static/C.jpg": Resp(jpeg(3904), "image/jpeg"),
    }
    c = FakeClient(routes)
    rc = iiif.run(ns(url="https://m/manifest", region=REGION, out=str(tmp_path)), c)
    assert rc == 0
    got = rows(tmp_path / "manifest.tsv")
    assert [(r["file"], r["image_url"]) for r in got] == [
        ("0001_pag-1_pct-50-0-50-100.jpg", f"https://img/iiif/2/A/{REGION_URL}"),
        ("0002_pag-2_pct-50-0-50-100.jpg", f"https://img/iiif/2/B/{REGION_URL}"),
        ("0003_copertina.jpg", "https://img/static/C.jpg")]
    n = len(c.calls)
    assert iiif.run(ns(url="https://m/manifest", region=REGION, out=str(tmp_path)), c) == 0
    assert len(c.calls) == n + 1  # only the manifest again; the cuts are already there


def test_a_region_cut_goes_beside_the_whole_page_not_over_it(tmp_path):
    c = FakeClient({
        "https://m/manifest": Resp(json.dumps(V2), "application/json"),
        "https://img/iiif/2/A/full/max/0/default.jpg": Resp(jpeg(3904), "image/jpeg"),
        f"https://img/iiif/2/A/{REGION_URL}": Resp(jpeg(1952), "image/jpeg"),
    })
    assert iiif.run(ns(url="https://m/manifest", pages="1", out=str(tmp_path)), c) == 0
    assert iiif.run(ns(url="https://m/manifest", pages="1", region=REGION, out=str(tmp_path)), c) == 0
    assert sorted(p.name for p in tmp_path.glob("*.jpg")) == [
        "0001_pag-1.jpg", "0001_pag-1_pct-50-0-50-100.jpg"]
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == [
        "0001_pag-1.jpg", "0001_pag-1_pct-50-0-50-100.jpg"]


def test_region_list_prints_the_cut_urls(capsys):
    c = FakeClient({"https://m/manifest": Resp(json.dumps(V2), "application/json")})
    assert iiif.run(ns(url="https://m/manifest", pages="1", region=REGION, list=True), c) == 0
    assert f"https://img/iiif/2/A/{REGION_URL}" in capsys.readouterr().out


def _region_native_routes(served_width):
    return {
        f"{AD}/f12/info.json": Resp(json.dumps({"protocol": "http://iiif.io/api/image",
                                                "width": 3904, "height": 2900}), "application/json"),
        f"{AD}/f12/pct:50,0,50,100/1952,/0/default.jpg": Resp(jpeg(served_width), "image/jpeg"),
    }


def test_region_native_fetches_the_cut_at_full_scale(tmp_path):
    c = FakeClient(_region_native_routes(1952))
    rc = iiif.run(ns(url=None, image_base=f"{AD}/f12", region=REGION, out=str(tmp_path)), c)
    assert rc == 0
    got = rows(tmp_path / "manifest.tsv")
    assert [(r["file"], r["image_url"]) for r in got] == [
        ("0001_f12_pct-50-0-50-100.jpg", f"{AD}/f12/pct:50,0,50,100/1952,/0/default.jpg")]
    assert iiif.pixel_width((tmp_path / got[0]["file"]).read_bytes()) == 1952


def test_region_native_refuses_a_rescaled_cut(tmp_path, capsys):
    c = FakeClient(_region_native_routes(976))  # half of the half: the server rescaled the cut
    rc = iiif.run(ns(url=None, image_base=f"{AD}/f12", region=REGION, out=str(tmp_path)), c)
    assert rc == 1
    assert "the pct:50,0,50,100 cut of 3904 px is 1952 px" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.jpg")) and not (tmp_path / "manifest.tsv").exists()


def test_region_native_accepts_the_servers_own_rounding(tmp_path):
    c = FakeClient({
        f"{AD}/f12/info.json": Resp(json.dumps({"protocol": "http://iiif.io/api/image",
                                                "width": 3904, "height": 2900}), "application/json"),
        # the smaller of the two widths: a server whose cut is 1300 px would have to enlarge it to give 1301
        f"{AD}/f12/pct:0,0,33.3,100/1300,/0/default.jpg": Resp(jpeg(1300), "image/jpeg"),
    })
    rc = iiif.run(ns(url=None, image_base=f"{AD}/f12", region="pct:0,0,33.3,100", out=str(tmp_path)), c)
    assert rc == 0 and iiif.pixel_width((tmp_path / "0001_f12_pct-0-0-33p3-100.jpg").read_bytes()) == 1300


def test_two_regions_that_differ_only_in_the_decimal_point_get_their_own_files(tmp_path):
    routes = {f"{AD}/f12/info.json": Resp(json.dumps({"width": 3904, "height": 2900}), "application/json")}
    for region, width in (("pct:1.2,3,4,5", 156), ("pct:1,2.3,4,5", 156)):
        routes[f"{AD}/f12/{region}/{width},/0/default.jpg"] = Resp(jpeg(width), "image/jpeg")
    c = FakeClient(routes)
    for region in ("pct:1.2,3,4,5", "pct:1,2.3,4,5"):
        assert iiif.run(ns(url=None, image_base=f"{AD}/f12", region=region, out=str(tmp_path)), c) == 0
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == [
        "0001_f12_pct-1p2-3-4-5.jpg", "0001_f12_pct-1-2p3-4-5.jpg"]
    assert iiif.region_tag("pct:50,0,50,100") == "pct-50-0-50-100"  # whole numbers keep their old names


def test_native_applies_maxwidth_to_the_height_when_maxheight_is_absent(tmp_path):
    url = f"{AD}/f12/info.json"
    c = FakeClient({url: Resp(json.dumps({"width": 2000, "height": 4000, "maxWidth": 2000}), "application/json")})
    assert iiif.run(ns(url=None, image_base=url, region="0,0,1000,2500", out=tmp_path), c) == 1
    assert [call[0] for call in c.calls] == [url]  # refused before any pixel request
    assert not list(tmp_path.glob("*.jpg"))


def test_pixel_width_skips_segments_that_are_not_a_frame():
    sof = jpeg(3904)[2 + 18:]
    # a Huffman table (0xC4) before the frame is not read as one, though its code sits in the SOF range
    dht = b"\xff\xc4\x00\x0b" + b"\x00\x01\x01\x01\x01\x00\x00\x00\x00"
    assert iiif.pixel_width(b"\xff\xd8" + dht + sof) == 3904
    # a restart marker has no length to skip
    assert iiif.pixel_width(b"\xff\xd8\xff\xd0" + sof) == 3904
    # a byte that is not a marker ends the read, even when a frame-like marker code follows
    assert iiif.pixel_width(b"\xff\xd8\x00" + sof[1:]) is None


@pytest.mark.parametrize("limit", [{"maxWidth": 3903}, {"maxHeight": 2899}, {"maxArea": 10_000_000},
                                   {"profile": ["level1", {"maxArea": 10_000_000}]}])
def test_native_respects_service_limits_before_requesting_pixels(tmp_path, limit):
    url = f"{AD}/f12/info.json"
    info = {"width": 3904, "height": 2900, **limit}
    c = FakeClient({url: Resp(json.dumps(info), "application/json")})
    assert iiif.run(ns(url=None, image_base=url, out=tmp_path), c) == 1
    assert [call[0] for call in c.calls] == [url]
    assert not list(tmp_path.iterdir())


def test_native_region_resumes_without_info_request_and_respects_cut_size(tmp_path):
    routes = _region_native_routes(1952)
    info = {"width": 3904, "height": 2900, "maxArea": 1952 * 2900}
    routes[f"{AD}/f12/info.json"] = Resp(json.dumps(info), "application/json")
    client = FakeClient(routes)
    args = ns(url=None, image_base=f"{AD}/f12", region=REGION, out=tmp_path)
    assert iiif.run(args, client) == 0
    assert len(client.calls) == 2
    assert iiif.run(args, client) == 0
    assert len(client.calls) == 2


@pytest.mark.parametrize("bad", ["0,0,0,10", "0,0,10,0", "0.5,1,2,3", "pct:50,0,51,100", "０,0,1,1"])
def test_region_is_checked_before_manifest_request(bad):
    client = FakeClient({})
    with pytest.raises(SystemExit, match="--region"):
        iiif.run(ns(url="https://m/manifest", region=bad), client)
    assert not client.calls


def test_failed_cut_does_not_download_static_full_image():
    canvas = iiif.Canvas(1, "A", "https://example.org/service", True, "https://example.org/static")
    assert iiif.candidates(canvas, REGION) == [f"https://example.org/service/{REGION_URL}"]


def test_canadiana_image_base_uses_the_same_delay(tmp_path):
    c = FakeClient({})
    c.delay = 1
    assert iiif.run(ns(url=None, image_base="https://heritage.canadiana.ca/iiif/a", out=tmp_path), c) == 1
    assert c.delay == 10


@pytest.mark.parametrize('bad', ['0,0,0,2', '0,0,2,0', '0.5,0,2,2', '０,0,2,2',
                                 'pct:50,50,51,50', 'pct:1,99,2,2',
                                 'pct:99.9999999999999999999,0,0.0000000000000000002,5'])
@pytest.mark.parametrize('image_base', [False, True])
def test_invalid_region_is_refused_before_any_iiif_request(bad, image_base):
    client = FakeClient({})
    args = ns(url='https://viewer.invalid/manifest', region=bad,
              image_base='https://viewer.invalid/iiif/info.json' if image_base else None)
    with pytest.raises(SystemExit, match='--region wants') as failure:
        iiif.run(args, client)
    assert bad not in str(failure.value)
    assert not client.calls


def test_exact_percent_boundary_is_accepted():
    spec = 'pct:99.9999999999999999999,0,0.0000000000000000001,5'
    assert iiif.check_region(spec) == spec



def test_equivalent_long_percentage_keeps_its_original_spelling():
    spec = 'pct:0.' + '0' * 51 + ',0,50,50'
    assert len(spec) > 60
    assert iiif.check_region(spec) == spec
    assert iiif.region_widths(spec, 3904) == iiif.region_widths('pct:0,0,50,50', 3904)
    longer = 'pct:1.23456789012345,2.34567890123456,3.45678901234567,4.56789012345678'
    assert len(longer) > 60 and iiif.check_region(longer) == longer
    padded = '0' * 65 + '1,0,2,2'
    assert iiif.check_region(padded) == padded


def test_region_input_budget_is_distinct_from_geometry_errors():
    base = 'pct:0.,0,50,50'
    limit = iiif.MAX_REGION_CHARS
    at_limit = 'pct:0.' + '0' * (limit - len(base)) + ',0,50,50'
    assert len(at_limit) == limit and iiif.check_region(at_limit) == at_limit
    too_long = at_limit.replace('0.', '0.0', 1)
    with pytest.raises(SystemExit, match='input limit') as error:
        iiif.check_region(too_long)
    assert too_long not in str(error.value)


FALLBACK_MANIFEST = 'https://viewer.invalid/manifest'
FALLBACK_SERVICE = 'https://images.invalid/iiif/2/example'
FALLBACK_STATIC = 'https://static.invalid/originals/example.jpg'


def _distinct_fallback_client():
    doc = deepcopy(V2)
    resource = doc['sequences'][0]['canvases'][0]['images'][0]['resource']
    resource['@id'] = FALLBACK_STATIC
    resource['service']['@id'] = FALLBACK_SERVICE
    full_bytes = jpeg(3904)
    return FakeClient({FALLBACK_MANIFEST: Resp(json.dumps(doc), 'application/json'),
                       FALLBACK_STATIC: Resp(full_bytes, 'image/jpeg')}), full_bytes


def test_requested_crop_does_not_save_full_image_when_crop_is_missing(tmp_path, capsys):
    client, _ = _distinct_fallback_client()
    args = ns(url=FALLBACK_MANIFEST, pages='1', region=REGION, out=str(tmp_path))
    assert iiif.run(args, client) == 1
    assert [url for url, *_ in client.calls] == [
        FALLBACK_MANIFEST, f'{FALLBACK_SERVICE}/{REGION_URL}',
        f'{FALLBACK_SERVICE}/{REGION}/full/0/default.jpg']
    assert not list(tmp_path.iterdir())
    assert 'canvas 1' in capsys.readouterr().err


def test_full_canvas_still_falls_back_to_manifest_image(tmp_path):
    client, full_bytes = _distinct_fallback_client()
    assert iiif.run(ns(url=FALLBACK_MANIFEST, pages='1', out=str(tmp_path)), client) == 0
    assert [url for url, *_ in client.calls] == [
        FALLBACK_MANIFEST, f'{FALLBACK_SERVICE}/full/max/0/default.jpg',
        f'{FALLBACK_SERVICE}/full/full/0/default.jpg', FALLBACK_STATIC]
    [row] = rows(tmp_path / 'manifest.tsv')
    assert row['file'] == '0001_pag-1.jpg'
    assert row['image_url'] == FALLBACK_STATIC and row['manifest_url'] == FALLBACK_MANIFEST
    assert row['sha256'] == sha256(full_bytes).hexdigest()
    assert (tmp_path / row['file']).read_bytes() == full_bytes


def test_long_valid_region_saves_with_bounded_tag_and_preserves_request_url(tmp_path):
    long_a = '0' * 300 + '1,0,2,2'
    long_b = '0' * 300 + '2,0,2,2'
    routes = {
        'https://m/manifest': Resp(json.dumps(V2), 'application/json'),
        f'https://img/iiif/2/A/{long_a}/max/0/default.jpg': Resp(jpeg(2), 'image/jpeg'),
        f'https://img/iiif/2/A/{long_b}/max/0/default.jpg': Resp(jpeg(2), 'image/jpeg'),
    }
    c = FakeClient(routes)
    assert iiif.run(ns(url='https://m/manifest', pages='1', region=long_a, out=str(tmp_path)), c) == 0
    assert iiif.run(ns(url='https://m/manifest', pages='1', region=long_b, out=str(tmp_path)), c) == 0
    got = rows(tmp_path / 'manifest.tsv')
    assert [r['image_url'] for r in got] == [
        f'https://img/iiif/2/A/{long_a}/max/0/default.jpg',
        f'https://img/iiif/2/A/{long_b}/max/0/default.jpg',
    ]
    assert len({r['file'] for r in got}) == 2
    assert all(len(r['file']) <= 120 and (tmp_path / r['file']).is_file() for r in got)


def test_hashed_region_tag_never_equals_a_readable_tag():
    # a long region whose digest is all digits once hashed to the same name as this short region
    hashed = '0,0,' + '0' * 42 + '10,' + '0' * 300 + '1071'
    readable = '0,0,' + '0' * 42 + '1,0632496173622444'
    assert iiif.check_region(hashed) == hashed and iiif.check_region(readable) == readable
    assert iiif.region_tag(readable) == readable.replace(',', '-')  # a short region keeps its readable name
    tag = iiif.region_tag(hashed)
    assert tag != iiif.region_tag(readable)
    assert len(tag) == iiif.MAX_REGION_TAG and tag[-18:-16] == '-h'


# ---------------------------------------------------------------- --image-base page padding bounds

@pytest.mark.parametrize(('template', 'pad'), [('{page}', -1), ('{page}', 33), ('{page:33}', 0),
                                                ('{page:00033d}', 1), ('{page:' + '9' * 80 + '}', 0)])
@pytest.mark.parametrize('listing', [True, False])
def test_image_base_rejects_oversized_padding_before_formatting(template, pad, listing, tmp_path, capsys):
    client = FakeClient({})
    dest = tmp_path / 'unused'
    args = ns(url=None, image_base=f'https://images.invalid/{template}', pages='1',
              pad=pad, list=listing, out=str(dest))
    with pytest.raises(SystemExit, match='padding must be 0 to 32'):
        iiif.run(args, client)
    assert client.calls == [] and not dest.exists() and not capsys.readouterr().out


def test_image_base_padding_boundary_and_precedence():
    site = 'https://images.invalid/'
    assert iiif.image_bases(site + 'f_{page}', '9', pad=0) == [(9, site + 'f_9')]
    assert iiif.image_bases(site + 'f_{page}', '9', pad=32) == [(9, site + 'f_' + '0' * 31 + '9')]
    assert iiif.image_bases(site + 'f_{page:0032d}', '9', pad=33) == [(9, site + 'f_' + '0' * 31 + '9')]
    assert iiif.image_bases(site + 'f9', None, pad=33) == [(1, site + 'f9')]


def test_image_base_padding_past_the_int_digit_limit_is_a_padding_error():
    with pytest.raises(SystemExit, match='padding must be 0 to 32'):
        iiif.image_bases('https://images.invalid/{page:' + '9' * 5000 + '}', '1')


@pytest.mark.parametrize('template', ['{page:-1}', '{page:04}/{page:-1d}', '{page:-000d}/{page:04}'])
@pytest.mark.parametrize('listing', [True, False])
def test_image_base_rejects_explicit_negative_padding_even_with_a_valid_marker(template, listing, tmp_path, capsys):
    client = FakeClient({})
    dest = tmp_path / 'unused'
    args = ns(url=None, image_base=f'https://images.invalid/{template}', pages='1',
              pad=4, list=listing, out=str(dest))
    with pytest.raises(SystemExit, match='padding must be 0 to 32') as exc:
        iiif.run(args, client)
    assert template not in str(exc.value)
    assert client.calls == [] and not dest.exists()
    assert capsys.readouterr().out == ''


# ---------------------------------------------------------------- --list --locators
def test_list_locators_reuses_selected_manifest_without_requests_or_output_files(tmp_path, capsys):
    from gwt_fetch.cli import parser

    url = 'https://archive.example.invalid/book/manifest'
    manifest = deepcopy(V2)
    c = manifest['sequences'][0]['canvases'][0]
    c['@id'] = 'https://archive.example.invalid/canvas/1'
    c['ligeoPermalink'] = 'https://archive.example.invalid/view/1'
    client = FakeClient({url: Resp(json.dumps(manifest).encode(), 'application/json')})
    out = tmp_path / 'missing'
    argv = ['iiif', url, '--pages', '1', '--out', str(out), '--list']
    assert iiif.run(parser().parse_args(argv), client) == 0
    ordinary = capsys.readouterr().out
    assert ordinary.count('\t') == 2 and c['ligeoPermalink'] not in ordinary
    client.calls.clear()
    assert iiif.run(parser().parse_args(argv + ['--locators']), client) == 0
    got = json.loads(capsys.readouterr().out)
    assert got == [{'index': 1, 'label': ordinary.split('\t')[1], 'canvas_id': c['@id'],
                    'permalink': c['ligeoPermalink'], 'call_number': ''}]
    assert [x[0] for x in client.calls] == [url]
    assert not out.exists()


def test_list_locators_v3_omits_absent_or_non_http_permalink(capsys):
    url = 'https://archive.example.invalid/book/manifest'
    ids = ['https://archive.example.invalid/canvas/1', 'https://archive.example.invalid/canvas/2',
           'https://archive.example.invalid/canvas/3']
    manifest = {'items': [{'id': ids[0], 'label': {'en': ['View one']}, 'ligeoPermalink': 'javascript:void(0)'},
                          {'id': ids[1], 'label': 'View two'},
                          {'id': ids[2], 'label': 'View three', 'ligeoPermalink': {'id': 'https://example.invalid'}}]}
    client = FakeClient({url: Resp(json.dumps(manifest).encode(), 'application/json')})
    assert iiif.run(ns(url=url, list=True, locators=True, pages='3,1,2'), client) == 0
    got = json.loads(capsys.readouterr().out)
    assert [(r['index'], r['label'], r['canvas_id'], r['permalink']) for r in got] == [
        (1, 'View one', ids[0], ''), (2, 'View two', ids[1], ''), (3, 'View three', ids[2], '')]
    assert [x[0] for x in client.calls] == [url]


def test_locators_requires_manifest_list_mode_before_network():
    for overrides in ({'list': False}, {'list': True, 'image_base': 'https://archive.example.invalid/info.json'}):
        client = FakeClient({})
        with pytest.raises(SystemExit, match='--locators requires'):
            iiif.run(ns(url='https://archive.example.invalid/manifest', locators=True, **overrides), client)
        assert not client.calls


def test_invalid_locator_output_does_not_enter_rawstore(monkeypatch, capsys):
    from gwt_fetch import cli

    monkeypatch.setattr(cli, 'rawstore_module', lambda: pytest.fail('must not load rawstore'))
    with pytest.raises(SystemExit) as error:
        cli.main(['iiif', 'https://archive.example.invalid/manifest', '--rawstore', '--locators'])
    assert error.value.code == 2
    assert '--locators requires' in capsys.readouterr().err


@pytest.mark.parametrize('bad', ['https://user:secret@example.invalid/path', 'https://:secret@example.invalid/p', 'ftp://example.invalid/view/1', 'https://[invalid',
                                  'https://example.invalid/path\nmore', '/relative',
                                  'https://user:TOKEN@example.invalid/view/1', 'javascript:alert(1)'])
@pytest.mark.parametrize('version', ['v2', 'v3'])
def test_neither_locator_field_leaks_credentials(capsys, bad, version):
    identifier = bad
    canvas = {'ligeoPermalink': bad}
    if version == 'v2':
        canvas['@id'] = identifier
        canvas['images'] = [{'resource': {'@id': f'https://archive.example.invalid/img/{bad}'}}]
        manifest = {'sequences': [{'canvases': [canvas]}]}
    else:
        canvas['id'] = identifier
        canvas['items'] = [{'items': [{'body': {'id': f'https://archive.example.invalid/img/{bad}'}}]}]
        manifest = {'items': [canvas]}
    url = 'https://archive.example.invalid/manifest'
    client = FakeClient({url: Resp(json.dumps(manifest).encode(), 'application/json')})
    assert iiif.run(ns(url=url, list=True, locators=True), client) == 0
    out = capsys.readouterr()
    assert bad not in out.out + out.err
    got = json.loads(out.out)
    assert got == [{'index': 1, 'label': '', 'canvas_id': '', 'permalink': '', 'call_number': ''}]
    assert [x[0] for x in client.calls] == [url]


def test_opaque_non_url_identifiers_are_preserved():
    for identifier in ('canvas-a', 'libro.7', 'id_12', ''):
        assert iiif._locator_fields({'id': identifier}, 'id') == (identifier, '')
        assert iiif._locator_fields({'@id': identifier}, '@id') == (identifier, '')


def test_nonstring_locator_values_become_empty_and_other_rows_continue(capsys):
    url = 'https://archive.example.invalid/manifest'
    label = {'en': ['View one']}
    v2 = {'sequences': [{'canvases': [{'@id': 123, 'label': 'View one', 'ligeoPermalink': 123,
                                         'images': [{'resource': {'@id': 'https://archive.example.invalid/img1'}}]},
                                        {'@id': {'@id': 'opaque-v2'}, 'label': label,
                                         'ligeoPermalink': [1], 'images': [
                                             {'resource': {'@id': 'https://archive.example.invalid/img2'}}]}]}]}
    v3 = {'items': [{'id': 123, 'label': 'View one', 'ligeoPermalink': 123},
                    {'id': {'id': 'opaque-v3'}, 'label': label, 'ligeoPermalink': [1]}]}
    for manifest in (v2, v3):
        client = FakeClient({url: Resp(json.dumps(manifest).encode(), 'application/json')})
        assert iiif.run(ns(url=url, list=True, locators=True), client) == 0
        assert json.loads(capsys.readouterr().out) == [
            {'index': 1, 'label': 'View one', 'canvas_id': '', 'permalink': '', 'call_number': ''},
            {'index': 2, 'label': 'View one', 'canvas_id': '', 'permalink': '', 'call_number': ''}]
        assert [x[0] for x in client.calls] == [url]


def test_ordinary_list_still_prints_all_rows_after_invalid_locator_values(capsys):
    url = 'https://archive.example.invalid/manifest'
    manifest = {'items': [{'id': 123, 'label': 'View one', 'ligeoPermalink': 123},
                          {'id': {'id': 'opaque-v3'}, 'label': 'View two', 'ligeoPermalink': [1]}]}
    client = FakeClient({url: Resp(json.dumps(manifest).encode(), 'application/json')})
    assert iiif.run(ns(url=url, list=True), client) == 0
    assert capsys.readouterr().out.splitlines() == ['1\tView one\t', '2\tView two\t']


def test_locator_identifiers_with_controls_do_not_stop_valid_rows(capsys):
    url = 'https://archive.example.invalid/manifest'
    manifest = {'items': [{'id': 'opaque\x00v3', 'label': 'View one', 'ligeoPermalink': 'id\x00x'},
                          {'id': 'canvas-b', 'label': 'View two', 'ligeoPermalink': 'https://archive.example.invalid/view/2'}]}
    client = FakeClient({url: Resp(json.dumps(manifest).encode(), 'application/json')})
    assert iiif.run(ns(url=url, list=True, locators=True), client) == 0
    got = json.loads(capsys.readouterr().out)
    assert got == [{'index': 1, 'label': 'View one', 'canvas_id': '', 'permalink': '', 'call_number': ''},
                   {'index': 2, 'label': 'View two', 'canvas_id': 'canvas-b',
                    'permalink': 'https://archive.example.invalid/view/2', 'call_number': ''}]
    assert [x[0] for x in client.calls] == [url]


def test_v3_locators_do_not_change_the_existing_first_annotation_page_policy(tmp_path, capsys):
    url = 'https://archive.example.invalid/manifest'
    image = 'https://archive.example.invalid/image/2.jpg'
    manifest = {'items': [{'id': 'canvas-a', 'label': 'View one', 'items': [
        {'items': []}, {'items': [{'body': {'id': image}}]}]}]}
    client = FakeClient({url: Resp(json.dumps(manifest), 'application/json'), image: Resp(b'fixture', 'image/jpeg')})
    out = tmp_path / 'out'
    assert iiif.run(ns(url=url, list=True, locators=True), client) == 0
    assert json.loads(capsys.readouterr().out)[0]['canvas_id'] == 'canvas-a'
    assert iiif.run(ns(url=url, list=True), client) == 0
    assert capsys.readouterr().out == '1\tView one\t\n'
    assert iiif.run(ns(url=url, out=str(out)), client) == 1
    assert [call[0] for call in client.calls] == [url, url, url]
    assert not list(out.glob('*'))
