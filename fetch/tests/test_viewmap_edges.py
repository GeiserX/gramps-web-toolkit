"""gwt-fetch viewmap: names outside the folder, a median of zero, repeated names, tabs in file names (invented files)."""
from gwt_fetch import viewmap


def _manifest(folder, names):
    (folder / "manifest.tsv").write_text("file\tlabel\n" + "".join(f"{n}\tx\n" for n in names), encoding="utf-8")


def test_a_manifest_name_outside_the_folder_is_not_measured(tmp_path):
    folder = tmp_path / "reg"
    folder.mkdir()
    (folder / "0000_a.jpg").write_bytes(b"\0" * 1000)
    (tmp_path / "outside.jpg").write_bytes(b"\0" * 5)
    _manifest(folder, ["0000_a.jpg", "../outside.jpg", str(tmp_path / "outside.jpg"), "sub/x.jpg"])
    assert [r["file"] for r in viewmap.rows(folder, 0.55)] == ["0000_a.jpg"]


def test_a_manifest_name_of_a_single_dot_is_skipped(tmp_path):
    (tmp_path / "0000_a.jpg").write_bytes(b"\0" * 1000)
    _manifest(tmp_path, [".", "..", "0000_a.jpg"])
    assert [r["file"] for r in viewmap.rows(tmp_path, 0.55)] == ["0000_a.jpg"]


def test_a_median_of_zero_flags_only_the_empty_files(tmp_path):
    for i, n in enumerate([0, 0, 0, 800]):
        (tmp_path / f"{i:04}_v.jpg").write_bytes(b"\0" * n)
    rows = viewmap.rows(tmp_path, 0.55)
    assert [r["flag"] for r in rows] == ["suspect_blank"] * 3 + [""]
    assert [r["ratio_to_median"] for r in rows] == ["0.000"] * 3 + [""]


def test_a_name_repeated_in_the_manifest_is_measured_once(tmp_path):
    (tmp_path / "0000_a.jpg").write_bytes(b"\0" * 1000)
    (tmp_path / "0001_b.jpg").write_bytes(b"\0" * 100)
    _manifest(tmp_path, ["0000_a.jpg", "0001_b.jpg", "0000_a.jpg"])
    rows = viewmap.rows(tmp_path, 0.55)
    assert [r["file"] for r in rows] == ["0000_a.jpg", "0001_b.jpg"]
    assert rows[1]["ratio_to_median"] == "0.182"


def test_a_tab_in_a_file_name_does_not_break_the_row(tmp_path, capsys):
    import argparse, csv, io
    for name in ("0000_a\tb.jpg", "0001_c  d.jpg", "0002_c d.jpg"):
        (tmp_path / name).write_bytes(b"\0" * 1000)
    assert [r["file"] for r in viewmap.rows(tmp_path, 0.55)] == ["0000_a\tb.jpg", "0001_c  d.jpg", "0002_c d.jpg"]
    assert viewmap.run(argparse.Namespace(folder=str(tmp_path), threshold=0.55, write=False), None) == 0
    got = list(csv.DictReader(io.StringIO(capsys.readouterr().out), delimiter="\t"))
    assert [r["file"] for r in got] == ["0000_a\tb.jpg", "0001_c  d.jpg", "0002_c d.jpg"]  # read back unchanged
