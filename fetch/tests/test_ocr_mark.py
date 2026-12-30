"""ocr-mark: a screen is recorded beside the views, and the download manifest is never touched."""
import json

from gwt_fetch import ocr_mark

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
MANIFEST = "file\tlabel\timage_url\tmanifest_url\tsha256\tfetched_at\n0012.jpg\t12\thttps://x/12.jpg\t\t\tabc\t\n"


def _folder(tmp_path):
    folder = tmp_path / "reg"
    folder.mkdir()
    (folder / "manifest.tsv").write_text(MANIFEST, encoding="utf-8")
    return folder


def _tsv(tmp_path, words, name="page.tsv"):
    rows = ["\t".join(map(str, [1, 1, 0, 0, 0, 0, 0, 0, 1200, 1600, -1, ""]))]
    for number, (text, conf) in enumerate(words, 1):
        rows.append("\t".join(map(str, [5, 1, 1, 1, 1, number, 100 + number * 40, 100, 60, 24, conf, text])))
    path = tmp_path / name
    path.write_text(HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def _args(folder, tsv, view="12", json_out=False):
    return type("A", (), {"folder": str(folder), "tsv": str(tsv), "view": view, "json": json_out})()


def test_a_screen_is_recorded_beside_the_views_and_the_manifest_is_left_alone(tmp_path, capsys):
    folder = _folder(tmp_path)
    tsv = _tsv(tmp_path, [("Juan", 92), ("Perez", 88), ("borroso", 21)])
    assert ocr_mark.run(_args(folder, tsv), None) == 0
    assert (folder / "manifest.tsv").read_text(encoding="utf-8") == MANIFEST
    rows = (folder / "screen.tsv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "\t".join(ocr_mark.COLUMNS)
    fields = rows[1].split("\t")
    assert fields[:5] == ["12", "page.tsv", "3", "2", "90.0"] and fields[5] == "read"
    assert "screen" in capsys.readouterr().err


def test_a_view_screened_twice_keeps_the_last_screen_and_other_views_stay(tmp_path):
    folder = _folder(tmp_path)
    assert ocr_mark.run(_args(folder, _tsv(tmp_path, [("Juan", 92)]), "12"), None) == 0
    assert ocr_mark.run(_args(folder, _tsv(tmp_path, [("Juan", 30)], "13"), "13"), None) == 0
    assert ocr_mark.run(_args(folder, _tsv(tmp_path, [("Juan", 30)], "b.tsv"), "12"), None) == 0
    rows = [row for row in (folder / "screen.tsv").read_text(encoding="utf-8").splitlines()[1:]]
    assert len(rows) == 2  # one row per view, not one per run
    assert rows[0].split("\t")[:6] == ["12", "b.tsv", "1", "0", "0.0", "doubt"]
    assert rows[1].split("\t")[0] == "13"


def test_a_folder_that_is_not_a_download_folder_is_refused(tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert ocr_mark.run(_args(empty, _tsv(tmp_path, [("Juan", 90)])), None) == 2
    assert "no manifest.tsv" in capsys.readouterr().err
    assert not (empty / "screen.tsv").exists()


def test_a_table_that_is_not_a_word_table_writes_nothing(tmp_path, capsys):
    folder = _folder(tmp_path)
    bad = tmp_path / "bad.tsv"
    bad.write_text("text\tconf\nJuan\tnueve\n", encoding="utf-8")
    assert ocr_mark.run(_args(folder, bad), None) == 2
    assert "not a Tesseract word table" in capsys.readouterr().err
    assert not (folder / "screen.tsv").exists()


def test_the_json_row_is_the_one_written_and_says_screen(tmp_path, capsys):
    folder = _folder(tmp_path)
    assert ocr_mark.run(_args(folder, _tsv(tmp_path, [("Juan", 40)]), json_out=True), None) == 0
    row = json.loads(capsys.readouterr().out)
    assert (row["view"], row["verdict"], row["kept"]) == ("12", "doubt", 0)
    assert "screened_at" in row and row["screened_at"].endswith("Z")
    assert ocr_mark.CAUTION not in json.dumps(row)
