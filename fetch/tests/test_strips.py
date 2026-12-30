"""strips: only the band that came back soft is asked for again, and the page is not re-downloaded whole."""
import json

import pytest

from gwt_fetch import cli, strip

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402

IIIF = "https://archive.example/iiif/2/ark:1/full/max/0/default.jpg"


class Answer:
    def __init__(self, body):
        self.content = body


class Source:
    """A source that answers every URL with what the test tells it, and keeps what it was asked for."""

    def __init__(self, body_for):
        self.body_for = body_for
        self.asked = []

    def get(self, url):
        self.asked.append(url)
        return Answer(self.body_for(url))


def _bars(size, *, pitch=30):
    im = Image.new("L", size, 255)
    d = ImageDraw.Draw(im)
    for y in range(10, size[1] - 10, pitch):
        d.rectangle([20, y, size[0] - 20, y + 10], fill=0)
    return im


def _folder(tmp_path, files, urls):
    folder = tmp_path / "reg"
    folder.mkdir()
    rows = ["label\tfile\timage_url"]
    for name in files:
        rows.append(f"{name}\t{name}\t{urls.get(name, '')}")
    (folder / "manifest.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return folder


def _page(folder, name="0001_view.png", *, size=(600, 900), blur_bands=()):
    """An invented page of text, with the bands the test names blurred as a scanner that lost focus would."""
    im = _bars(size)
    parts = strip.BANDS
    for index in blur_bands:
        top = round(index * size[1] / parts)
        bottom = round((index + 1) * size[1] / parts)
        band = im.crop((0, top, size[0], bottom)).filter(ImageFilter.GaussianBlur(4.0))
        im.paste(band, (0, top))
    path = folder / name
    im.save(path)
    return path


def _sharp_band(size):
    import io
    buffer = io.BytesIO()
    _bars(size).save(buffer, format="PNG")
    return buffer.getvalue()


def _band_size(url, page_size=(600, 900)):
    region = url.split("/")[-4]
    assert region.startswith("pct:")
    _x, y, _w, h = (float(value) for value in region[4:].split(","))
    return (page_size[0], max(1, round(page_size[1] * h / 100)))


def test_only_the_soft_band_is_asked_for_and_the_cut_is_pasted(tmp_path):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = _page(folder, blur_bands=(3,))
    source = Source(lambda url: _sharp_band(_band_size(url)))
    rows = strip.strips(folder, source, apply=True)
    assert len(source.asked) == 1  # una franja, una peticion: la pagina entera no se vuelve a pedir
    asked = source.asked[0]
    assert asked.startswith("https://archive.example/iiif/2/ark:1/pct:")
    assert "/full/0/default.jpg" in asked and "/max/" not in asked
    assert rows[0]["band"] == "4" and rows[0]["outcome"].startswith("pasted into 0001_view_strips.png")
    copy = Image.open(folder / "strips" / "0001_view_strips.png").convert("L")
    assert strip.band_sharpness(copy, strip.BANDS)[3] > strip.band_sharpness(Image.open(page).convert("L"),
                                                                            strip.BANDS)[3] * 2


def test_a_page_with_no_soft_band_asks_nothing(tmp_path):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = _page(folder)
    source = Source(lambda url: _sharp_band(_band_size(url)))
    rows = strip.strips(folder, source, apply=True)
    assert source.asked == []
    assert rows[0]["outcome"].startswith("nothing to repeat")


def test_a_blank_band_is_paper_and_not_a_soft_band(tmp_path):
    # la mitad de abajo en blanco: sin tinta no hay borde, y pedir esa franja seria gastar bytes por nada
    im = _bars((600, 900))
    ImageDraw.Draw(im).rectangle([0, 460, 600, 900], fill=255)
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = folder / "0001_view.png"
    im.save(page)
    source = Source(lambda url: _sharp_band(_band_size(url)))
    rows = strip.strips(folder, source, apply=True)
    assert source.asked == []
    assert rows[0]["outcome"].startswith("nothing to repeat")


def test_a_url_that_is_not_a_iiif_image_asks_nothing(tmp_path):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": "https://archive.example/files/0001.jpg"})
    page = _page(folder, blur_bands=(3,))
    source = Source(lambda url: _sharp_band(_band_size(url)))
    rows = strip.strips(folder, source, apply=True)
    assert source.asked == []
    assert "not a IIIF image" in rows[0]["outcome"]


def test_a_refusal_is_not_pasted(tmp_path):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = _page(folder, blur_bands=(3,))
    source = Source(lambda url: b"<html>429 Too Many Requests</html>")
    rows = strip.strips(folder, source, apply=True)
    assert "still refused" in rows[0]["outcome"]
    assert not (folder / "strips").exists()


def test_a_cut_smaller_than_the_band_is_not_pasted(tmp_path):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = _page(folder, blur_bands=(3,))
    source = Source(lambda url: _sharp_band((400, 400)))  # un recorte reescalado, no la franja a su tamano
    rows = strip.strips(folder, source, apply=True)
    assert "smaller than the band" in rows[0]["outcome"]
    assert not (folder / "strips").exists()


def test_a_dry_run_asks_and_writes_nothing(tmp_path):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = _page(folder, blur_bands=(3,))
    source = Source(lambda url: _sharp_band(_band_size(url)))
    rows = strip.strips(folder, source, apply=False)
    assert len(source.asked) == 1
    assert rows[0]["outcome"] == "would paste (dry run)"
    assert not (folder / "strips").exists()


def test_the_copy_is_never_overwritten(tmp_path):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = _page(folder, blur_bands=(3,))
    out = folder / "strips"
    out.mkdir()
    (out / "0001_view_strips.png").write_bytes(b"lo que ya estaba")
    source = Source(lambda url: _sharp_band(_band_size(url)))
    rows = strip.strips(folder, source, apply=True)
    assert (out / "0001_view_strips.png").read_bytes() == b"lo que ya estaba"
    assert any("not overwritten" in row["outcome"] for row in rows)


def test_the_cap_stops_the_run(tmp_path):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = _page(folder, blur_bands=(2, 3, 4))
    source = Source(lambda url: _sharp_band(_band_size(url)))
    rows = strip.strips(folder, source, apply=True, max_bands=1)
    assert len(source.asked) == 1
    assert sum(1 for row in rows if row["outcome"].startswith("left for the next run")) == 2


def test_region_url_rewrites_a_full_request(tmp_path):
    assert strip.region_url(IIIF, (0, 450, 600, 600), 600, 900) == (
        "https://archive.example/iiif/2/ark:1/pct:0.000,50.000,100.000,16.667/full/0/default.jpg")
    assert strip.region_url("https://archive.example/files/0001.jpg", (0, 0, 10, 10), 100, 100) is None
    assert strip.region_url("https://archive.example/iiif/2/ark:1/full/max/0/default.jpg?v=2",
                            (0, 0, 100, 100), 100, 100) is not None  # una query no cambia la peticion


def test_the_region_is_a_valid_region(tmp_path):
    from gwt_fetch.iiif import check_region
    region = strip.region_url(IIIF, (0, 750, 600, 900), 600, 900).split("/")[-4]
    assert check_region(region) == region  # el servidor la acepta: es un rectangulo de verdad


def test_the_command_reports_the_bytes_it_saved(tmp_path, capsys):
    folder = _folder(tmp_path, ["0001_view.png"], {"0001_view.png": IIIF})
    page = _page(folder, blur_bands=(3,))
    source = Source(lambda url: _sharp_band(_band_size(url)))
    args = type("A", (), {"folder": str(folder), "parts": strip.BANDS, "share": strip.BAND_SHARE,
                          "max": 20, "out": None, "apply": True, "json": True, "wait": 0.0})()
    assert strip.run(args, source) == 0
    said = capsys.readouterr()
    data = json.loads(said.out)
    assert data[0]["band"] == "4" and data[0]["bytes"]
    assert "bytes of band against" in said.err


def test_a_folder_without_a_manifest_is_refused(tmp_path, capsys):
    folder = tmp_path / "empty"
    folder.mkdir()
    args = type("A", (), {"folder": str(folder), "parts": strip.BANDS, "share": strip.BAND_SHARE,
                          "max": 20, "out": None, "apply": False, "json": False, "wait": 0.0})()
    assert strip.run(args, None) == 2
    assert "manifest.tsv" in capsys.readouterr().err
