"""ocr-twice: two passes over one page, the words they read differently, and the share they share."""
import json

from gwt_fetch import ocr_twice


def _pass(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_two_passes_that_read_the_same_words_agree_and_exit_zero(tmp_path, capsys):
    first = _pass(tmp_path, "a.txt", "Juan Corbela hijo de Pedro\n")
    second = _pass(tmp_path, "b.txt", "Juan Corbela hijo de Pedro\n")
    args = type("A", (), {"first": str(first), "second": str(second), "json": True})()
    assert ocr_twice.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["rows"] == [] and report["agree"] == 1.0 and report["kind"] == "screen"
    assert report["reading"] is False


def test_one_word_read_for_another_is_listed_with_both(tmp_path, capsys):
    first = _pass(tmp_path, "a.txt", "Juan Corbela hijo de Pedro")
    second = _pass(tmp_path, "b.txt", "Juan Corvela hijo de Pedro")
    args = type("A", (), {"first": str(first), "second": str(second), "json": True})()
    assert ocr_twice.run(args, None) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["rows"] == [{"kind": "replace", "first": "Corbela", "second": "Corvela"}]
    assert 0 < report["agree"] < 1


def test_a_word_one_pass_did_not_read_is_listed_as_such(tmp_path, capsys):
    first = _pass(tmp_path, "a.txt", "Juan Corbela hijo de Pedro")
    second = _pass(tmp_path, "b.txt", "Juan hijo de Pedro")
    args = type("A", (), {"first": str(first), "second": str(second), "json": True})()
    assert ocr_twice.run(args, None) == 1
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert rows == [{"kind": "delete", "first": "Corbela", "second": ""}]


def test_an_accent_or_a_capital_is_not_a_difference(tmp_path, capsys):
    first = _pass(tmp_path, "a.txt", "Pérez, Juan")
    second = _pass(tmp_path, "b.txt", "PEREZ Juan")
    args = type("A", (), {"first": str(first), "second": str(second), "json": False})()
    assert ocr_twice.run(args, None) == 0
    out = capsys.readouterr()
    assert "0 places" in out.err and ocr_twice.CAUTION in out.err


def test_an_empty_pass_is_refused(tmp_path, capsys):
    empty = _pass(tmp_path, "a.txt", "")
    full = _pass(tmp_path, "b.txt", "Juan")
    args = type("A", (), {"first": str(empty), "second": str(full), "json": False})()
    assert ocr_twice.run(args, None) == 2
    assert "nothing to compare" in capsys.readouterr().err
