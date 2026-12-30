"""ocr-cost: the cost of a page, and a run that stops on a budget and says what it did not do."""
import json

from gwt_fetch import ocr_cost


def _folder(tmp_path, count=5):
    folder = tmp_path / "reg"
    folder.mkdir()
    for number in range(1, count + 1):
        (folder / f"{number:04d}.jpg").write_bytes(b"invented bytes")
    return folder


def _clock(monkeypatch, seconds=3.0, fail=()):
    state = {"t": 0.0}

    def fake_now():
        return state["t"]

    def fake_read(path, lang):
        state["t"] += seconds
        if path.name in fail:
            from gwt_fetch.locate import Unreadable

            raise Unreadable("tesseract is not installed")
        return "texto inventado"

    monkeypatch.setattr(ocr_cost, "now", fake_now)
    monkeypatch.setattr(ocr_cost, "read_page", fake_read)
    return state


def _args(folder, json_out=False, budget=0.0, max_pages=None):
    return type("A", (), {"folder": str(folder), "lang": "spa", "json": json_out,
                          "budget_seconds": budget, "max": max_pages})()


def test_a_budget_stops_the_run_before_a_page_that_would_start_past_it(tmp_path, capsys, monkeypatch):
    _clock(monkeypatch, seconds=3.0)
    assert ocr_cost.run(_args(_folder(tmp_path), budget=7.0), None) == 0
    out = capsys.readouterr()
    assert "3 pages, 9.0 s" in out.err
    assert "cut at --budget-seconds 7 with 2 view(s) left" in out.err
    assert ocr_cost.CAUTION in out.err


def test_without_a_budget_every_view_is_read_and_none_is_left(tmp_path, capsys, monkeypatch):
    _clock(monkeypatch)
    args = _args(_folder(tmp_path), json_out=True)
    assert ocr_cost.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["pages"], report["left"], report["seconds"], report["mean"]) == (5, 0, 15.0, 3.0)
    assert report["kind"] == "screen" and report["reading"] is False


def test_max_stops_at_that_many_views(tmp_path, capsys, monkeypatch):
    _clock(monkeypatch)
    assert ocr_cost.run(_args(_folder(tmp_path), max_pages=2), None) == 0
    assert "2 pages" in capsys.readouterr().err


def test_a_view_that_cannot_be_read_is_named_and_the_run_goes_on(tmp_path, capsys, monkeypatch):
    _clock(monkeypatch, fail=("0002.jpg",))
    args = _args(_folder(tmp_path), json_out=True)
    assert ocr_cost.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["errors"] == 1 and report["pages"] == 5
    assert report["rows"][1]["note"].startswith("error: ")


def test_a_folder_that_is_not_a_folder_is_refused(tmp_path, capsys):
    args = type("A", (), {"folder": str(tmp_path / "nope"), "lang": "spa", "json": False,
                          "budget_seconds": 0.0, "max": None})()
    assert ocr_cost.run(args, None) == 2
    assert "not a folder" in capsys.readouterr().err
