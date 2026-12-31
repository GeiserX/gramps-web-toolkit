"""doubt: a crop gets a state, a reason and the numbers behind both, and the same crop gets the same answer."""
import json

import pytest

from gwt_fetch import cli, doubt

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402


def _page(tmp_path, name="crop.png", *, ink=20, paper=255, blur=0.0, angle=0.0, lines=14, blank=False):
    """An invented crop: bars of ink on paper, optionally soft, faint, turned, or with no ink at all."""
    im = Image.new("L", (400, 560), paper)
    if not blank:
        d = ImageDraw.Draw(im)
        for i in range(lines):
            y = 40 + i * 34
            d.rectangle([40, y, 360, y + 10], fill=ink)
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC, fillcolor=paper)
    path = tmp_path / name
    im.save(path)
    return path


def test_a_sharp_page_of_ink_is_legible(tmp_path):
    answer = doubt.judge(_page(tmp_path))
    assert answer["state"] == doubt.LEGIBLE
    assert answer["reasons"] == []
    assert answer["version"] == doubt.VERSION
    assert answer["measurements"]["px_per_line"] > 0


def test_a_crop_of_two_lines_is_not_called_faint(tmp_path):
    """Un recorte de un apellido tiene una o dos lineas: sin interlineado no hay motivo que dar, y el contraste manda."""
    answer = doubt.judge(_page(tmp_path, "surname.png", lines=1))
    assert answer["measurements"]["pitch_reason"] == "no_lines"
    assert "unmeasured" in answer["reasons"]
    assert "faint" not in answer["reasons"]
    assert "tilt" not in answer["reasons"]
    assert answer["state"] == doubt.LEGIBLE


def test_a_crop_that_is_mostly_ink_still_measures_its_contrast(tmp_path):
    """Un recorte pegado a la tinta es casi todo tinta: los percentiles de una pagina lo llamarian contraste cero."""
    im = Image.new("L", (400, 100), 20)
    ImageDraw.Draw(im).rectangle([0, 40, 400, 42], fill=250)
    path = tmp_path / "ink.png"
    im.save(path)
    assert doubt.measure(path)["ink_contrast"] > 0.5
    assert "faint" not in doubt.judge(path)["reasons"]


def test_a_crop_with_no_lines_and_low_contrast_is_faint(tmp_path):
    answer = doubt.judge(_page(tmp_path, "pale.png", ink=200, paper=235, lines=1))
    assert "faint" in answer["reasons"]
    assert answer["state"] != doubt.LEGIBLE


def test_a_soft_measurement_is_named_blur_and_not_faint():
    measured = {"px_per_line": 21.0, "ink_contrast": 0.9, "sharpness": 10.0, "skew": 0.0, "ink_share": 0.2}
    answer = doubt.verdict(measured, floor=18.0)
    assert answer["reasons"] == ["blur"]
    assert answer["state"] == doubt.DOUBTFUL


def test_faint_ink_is_named_faint_and_not_blur(tmp_path):
    answer = doubt.judge(_page(tmp_path, "faint.png", ink=200, paper=235))
    assert answer["state"] in (doubt.DOUBTFUL, doubt.ILLEGIBLE)
    assert "faint" in answer["reasons"]


def test_a_page_with_no_ink_is_empty_before_anything_else(tmp_path):
    """Una lamina sin tinta no es una pagina borrosa: no tiene trazo del que quejarse."""
    answer = doubt.judge(_page(tmp_path, "plate.png", blank=True))
    assert answer["state"] == doubt.ILLEGIBLE
    assert answer["reasons"] == ["empty"]


def test_a_turned_page_names_the_tilt_and_says_the_pitch_is_not_to_trust(tmp_path):
    answer = doubt.judge(_page(tmp_path, "turned.png", angle=2.0))
    assert "tilt" in answer["reasons"]
    assert answer["state"] != doubt.LEGIBLE


def test_the_floor_is_the_script_s(tmp_path):
    """La misma pagina no se juzga igual en una mano humanistica que en una procesal."""
    page = _page(tmp_path, "hand.png", lines=6)
    measured = doubt.measure(page)
    low = doubt.verdict(measured, script="humanistic", floor=measured["px_per_line"] - 1)
    high = doubt.verdict(measured, script="humanistic", floor=measured["px_per_line"] + 100)
    assert low["state"] == doubt.LEGIBLE
    assert high["state"] in (doubt.DOUBTFUL, doubt.ILLEGIBLE)
    assert doubt.SCRIPT_FLOORS["printed"] < doubt.SCRIPT_FLOORS["procesal"]


def test_a_crop_below_three_quarters_of_its_floor_is_illegible_not_doubtful():
    measured = {"px_per_line": 5.0, "ink_contrast": 0.9, "sharpness": 400.0, "skew": 0.0, "ink_share": 0.2}
    assert doubt.verdict(measured, floor=20.0)["state"] == doubt.ILLEGIBLE
    assert doubt.verdict(measured, floor=6.0)["state"] == doubt.DOUBTFUL
    assert doubt.verdict(measured, floor=4.0)["state"] == doubt.LEGIBLE


def test_a_declared_reading_says_it_was_declared():
    measured = {"px_per_line": 5.0, "ink_contrast": 0.9, "sharpness": 400.0, "skew": 0.0, "ink_share": 0.2}
    answer = doubt.verdict(measured, floor=20.0, declared=True)
    assert answer["declared"] is True


def test_a_box_cuts_the_crop_and_the_verdict_names_it(tmp_path):
    page = _page(tmp_path)
    answer = doubt.judge(page, box="40,40,200,200")
    assert answer["crop"]["box"] == "40,40,200,200"
    assert answer["crop"]["path"].endswith("_box-40-40-200-200.png")
    assert (tmp_path / answer["crop"]["path"].split("/")[-1]).is_file()


def test_a_box_that_does_not_fit_is_refused(tmp_path):
    page = _page(tmp_path)
    with pytest.raises(SystemExit) as refusal:
        doubt.judge(page, box="300,300,400,400")
    assert "does not fit" in str(refusal.value)


def test_something_that_is_not_an_image_is_refused(tmp_path):
    other = tmp_path / "nota.txt"
    other.write_text("no soy una imagen")
    with pytest.raises(SystemExit) as refusal:
        doubt.judge(other)
    assert "not an image" in str(refusal.value)


def test_a_missing_file_is_refused(tmp_path):
    with pytest.raises(SystemExit) as refusal:
        doubt.judge(tmp_path / "nada.png")
    assert "no such file" in str(refusal.value)


def test_the_command_answers_with_the_exit_code_of_the_verdict(tmp_path, capsys):
    assert cli.main(["doubt", str(_page(tmp_path)), "--json"]) == doubt.EXIT[doubt.LEGIBLE]
    answer = json.loads(capsys.readouterr().out)
    assert answer["state"] == doubt.LEGIBLE
    assert set(answer["measurements"]) == {"px_per_line", "ink_contrast", "sharpness", "skew", "ink_share",
                                           "pitch_reason"}


def test_a_plate_exits_with_its_own_code(tmp_path, capsys):
    assert cli.main(["doubt", str(_page(tmp_path, "plate.png", blank=True))]) == doubt.EXIT[doubt.ILLEGIBLE]
    assert "ILLEGIBLE" in capsys.readouterr().out
