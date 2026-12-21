"""Ligeo reuse terms (AD41 and others) in `gwt-fetch iiif`. Offline; the manifest shape follows #327's fixture."""
from copy import deepcopy
import json

import pytest

from gwt_fetch import iiif
from test_fetch import FakeClient, Resp, ns, rows

HOST = "https://archive.example.invalid"
BASE = HOST + "/ark:/57457/vtaSyntheticOnly"
MANIFEST = BASE + "/manifest"


def view(n, restricted=False, unitid="Exemple 7/3"):
    image = f"{HOST}/iiif/FAKE_REGISTER/SYNTHETIC_{n:04d}.JPG"
    c = {"@id": f"{BASE}/canvas/0/{n}", "@type": "sc:Canvas", "label": f"Vue {n}",
         "ligeoPermalink": f"{BASE}/img:SYNTHETIC_{n:04d}",
         "ligeoClasseur": {"ark": BASE.removeprefix(HOST), "unitid": unitid, "strImageBase": f"SYNTHETIC_{n:04d}"},
         "images": [{"on": f"{BASE}/canvas/0/{n}", "motivation": "sc:painting",
                     "resource": {"@id": image, "@type": "dctypes:Image", "format": "image/jpeg",
                                  "service": {"@id": image, "@context": "http://iiif.io/api/image/2/context.json"}}}]}
    if restricted is not None:
        c["ligeoRestrictedAccess"] = restricted
    return c


def manifest(*views, downloadable=True):
    m = {"@id": MANIFEST, "@type": "sc:Manifest", "@context": "http://iiif.io/api/presentation/2/context.json",
         "label": "Montoire 1702", "sequences": [{"canvases": list(views)}]}
    if downloadable is not None:
        m["ligeoReUseProfil"] = {"manifestDownloadable": downloadable}
    return m


def image(n):
    return f"{HOST}/iiif/FAKE_REGISTER/SYNTHETIC_{n:04d}.JPG"


def client_for(doc):
    return FakeClient({MANIFEST: Resp(json.dumps(doc).encode(), "application/json"),
                       f"{HOST}/iiif/*": Resp(b"\xff\xd8jpeg\xff\xd9", "image/jpeg")})


def test_only_views_marked_public_are_requested(tmp_path, capsys):
    client = client_for(manifest(view(1), view(2, restricted=True), view(3, restricted=None), view(4, restricted=0)))
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path)), client) == 1
    urls = [c[0] for c in client.calls]
    assert urls[0] == MANIFEST
    assert all(u.startswith(image(1)) for u in urls[1:]) and len(urls) == 2
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_vue-1.jpg"]
    err = capsys.readouterr().err
    for n in (2, 3, 4):
        assert f"canvas {n} (Vue {n}) not fetched: the archive marks this view restricted" in err
    assert "canvas 1 " not in err


@pytest.mark.parametrize("downloadable", [False, None, 1, "true"])
def test_a_manifest_not_marked_downloadable_gets_no_image_request(tmp_path, capsys, downloadable):
    client = client_for(manifest(view(1), view(2), downloadable=downloadable))
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path)), client) == 1
    assert [c[0] for c in client.calls] == [MANIFEST]
    assert capsys.readouterr().err.count("does not mark this manifest downloadable") == 2
    assert not (tmp_path / "manifest.tsv").exists()


def test_a_reuse_profile_that_is_not_an_object_is_no_permission(tmp_path):
    doc = manifest(view(1))
    doc["ligeoReUseProfil"] = True
    client = client_for(doc)
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path)), client) == 1
    assert [c[0] for c in client.calls] == [MANIFEST]


@pytest.mark.parametrize("flags", [dict(native=True), dict(region="0,0,10,10"), dict(native=True, region="pct:0,0,50,50")])
def test_a_restricted_view_gets_no_cut_or_info_request(tmp_path, flags):
    client = client_for(manifest(view(1, restricted=True)))
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path), **flags), client) == 1
    assert [c[0] for c in client.calls] == [MANIFEST]


def test_ligeo_fields_on_views_alone_still_need_the_reuse_profile(tmp_path):
    client = client_for(manifest(view(1), downloadable=None))
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path)), client) == 1
    assert [c[0] for c in client.calls] == [MANIFEST]


def test_ligeo_terms_apply_to_a_presentation_3_manifest(tmp_path):
    def item(n, restricted):
        return {"id": f"{BASE}/canvas/0/{n}", "label": {"none": [f"Vue {n}"]}, "ligeoRestrictedAccess": restricted,
                "items": [{"items": [{"body": {"id": image(n) + "/full/full/0/default.jpg", "type": "Image"}}]}]}
    doc = {"items": [item(1, False), item(2, True)], "ligeoReUseProfil": {"manifestDownloadable": True}}
    client = client_for(doc)
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path)), client) == 1
    assert [c[0] for c in client.calls] == [MANIFEST, image(1) + "/full/full/0/default.jpg"]


def test_a_manifest_without_ligeo_fields_is_unchanged(tmp_path):
    doc = manifest(view(1), downloadable=None)
    for c in doc["sequences"][0]["canvases"]:
        for key in [k for k in c if k.startswith("ligeo")]:
            del c[key]
    client = client_for(doc)
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path)), client) == 0
    assert len(client.calls) == 2


def test_list_still_shows_every_view_and_requests_nothing_else(capsys):
    client = client_for(manifest(view(1), view(2, restricted=True)))
    assert iiif.run(ns(url=MANIFEST, list=True, locators=True), client) == 0
    got = json.loads(capsys.readouterr().out)
    assert [(r["index"], r["permalink"], r["call_number"]) for r in got] == [
        (1, BASE + "/img:SYNTHETIC_0001", "Exemple 7/3"), (2, BASE + "/img:SYNTHETIC_0002", "Exemple 7/3")]
    assert [c[0] for c in client.calls] == [MANIFEST]


@pytest.mark.parametrize("unitid,want", [
    ("  3 E 149/12 ", "3 E 149/12"), ("x" * 120, "x" * 120), ("x" * 121, ""), ("", ""), ("   ", ""),
    ("3 E\n149", ""), ("3 E\x00149", ""), (7, ""), (None, ""), (["3 E 149"], ""),
])
def test_call_number_is_kept_only_when_short_and_printable(capsys, unitid, want):
    doc = manifest(view(1, unitid=unitid))
    assert iiif.run(ns(url=MANIFEST, list=True, locators=True), client_for(doc)) == 0
    assert json.loads(capsys.readouterr().out)[0]["call_number"] == want


def test_call_number_needs_a_classeur_object(capsys):
    doc = manifest(view(1))
    doc["sequences"][0]["canvases"][0]["ligeoClasseur"] = "3 E 149"
    assert iiif.run(ns(url=MANIFEST, list=True, locators=True), client_for(deepcopy(doc))) == 0
    assert json.loads(capsys.readouterr().out)[0]["call_number"] == ""


def test_a_reuse_profile_alone_marks_a_ligeo_manifest(tmp_path):
    doc = manifest(view(1), downloadable=False)
    for key in [k for k in doc["sequences"][0]["canvases"][0] if k.startswith("ligeo")]:
        del doc["sequences"][0]["canvases"][0][key]
    client = client_for(doc)
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path)), client) == 1
    assert [c[0] for c in client.calls] == [MANIFEST]


def test_a_ligeo_view_in_a_later_sequence_marks_the_manifest(tmp_path):
    plain = manifest(view(1), downloadable=None)
    for key in [k for k in plain["sequences"][0]["canvases"][0] if k.startswith("ligeo")]:
        del plain["sequences"][0]["canvases"][0][key]
    plain["sequences"].append({"canvases": [view(2, restricted=True)]})
    client = client_for(plain)
    assert iiif.run(ns(url=MANIFEST, out=str(tmp_path)), client) == 1
    assert [c[0] for c in client.calls] == [MANIFEST]


def test_a_null_sequences_list_gives_no_views():
    assert iiif.canvases({"sequences": None}) == []
