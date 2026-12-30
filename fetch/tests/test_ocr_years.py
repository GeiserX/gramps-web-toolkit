"""ocr-years: the band of a page is a share of its height, and a band with no year says it was not read."""
import json

from gwt_fetch import ocr_years

PIL = __import__("pytest").importorskip("PIL")


def _image(tmp_path, size=(400, 600), name="0012.jpg"):
    from PIL import Image

    path = tmp_path / name
    Image.new("L", size, 255).save(path)
    return path


def test_the_band_is_a_share_of_the_page_at_the_top_or_the_bottom():
    assert ocr_years.band_box((400, 600), "top", 0.15) == (0, 0, 400, 90)
    assert ocr_years.band_box((400, 600), "bottom", 0.15) == (0, 510, 400, 90)
    assert ocr_years.band_box((400, 600), "top", 0.01)[3] == 6  # never less than one pixel


def test_a_band_that_is_not_a_band_is_refused():
    for where, share in (("middle", 0.15), ("top", 0), ("top", 1.5)):
        try:
            ocr_years.band_box((400, 600), where, share)
        except ValueError:
            continue
        raise AssertionError(f"{where} {share} was accepted")


def test_the_years_of_a_band_are_counted_and_the_rest_is_not_a_year():
    found = ocr_years.years(["Ano", "1835", "de", "1835", "17", "17320", "1400", "1836."])
    assert [(row["year"], row["count"]) for row in found] == [("1835", 2), ("1836", 1)]
    assert found[1]["read"] == "1836."


def test_a_band_with_a_year_is_a_screen_and_a_band_without_one_exits_one(tmp_path, capsys, monkeypatch):
    image = _image(tmp_path)
    monkeypatch.setattr(ocr_years, "read_band", lambda path, box, lang: ["Ano", "1835"])
    args = type("A", (), {"image": str(image), "where": "top", "share": 0.15, "lang": "spa", "json": True})()
    assert ocr_years.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["years"][0]["year"] == "1835" and report["kind"] == "screen" and report["reading"] is False
    assert report["box"] == [0, 0, 400, 90]

    monkeypatch.setattr(ocr_years, "read_band", lambda path, box, lang: ["sin", "ano"])
    assert ocr_years.run(args, None) == 1
    out = capsys.readouterr()
    assert "not a view of another year" in out.err and ocr_years.CAUTION in out.err


def test_a_missing_image_is_refused(tmp_path, capsys):
    args = type("A", (), {"image": str(tmp_path / "nope.jpg"), "where": "top", "share": 0.15, "lang": "spa",
                          "json": False})()
    assert ocr_years.run(args, None) == 2
    assert "no such file" in capsys.readouterr().err
