import sys

import pytest

from gwt_fetch import viewmap


def _folder(tmp_path, sizes):
    for i, n in enumerate(sizes):
        (tmp_path / f"{i:04}_view.jpg").write_bytes(b"\0" * n)
    return tmp_path


def test_flags_small_file_against_median(tmp_path):
    folder = _folder(tmp_path, [1_000_000] * 9 + [300_000])
    rows = viewmap.rows(folder, 0.55)
    assert len(rows) == 10
    flagged = [r for r in rows if r["flag"] == "suspect_blank"]
    assert [r["file"] for r in flagged] == ["0009_view.jpg"]
    assert flagged[0]["ratio_to_median"] == "0.300"


def test_empty_folder_gives_no_rows(tmp_path):
    assert viewmap.rows(tmp_path, 0.55) == []


def test_manifest_listing_is_used(tmp_path):
    folder = _folder(tmp_path, [1_000_000, 900_000])
    (tmp_path / "manifest.tsv").write_text(
        "file\tlabel\timage_url\tmanifest_url\tsha256\tfetched_at\n"
        "0000_view.jpg\tx\ty\tz\th\tt\n", encoding="utf-8")
    rows = viewmap.rows(folder, 0.55)
    assert [r["file"] for r in rows] == ["0000_view.jpg"]


def _args(folder, threshold=0.55, write=False):
    import argparse
    return argparse.Namespace(folder=str(folder), threshold=threshold, write=write)


def test_ratio_equal_to_threshold_is_not_flagged(tmp_path):
    folder = _folder(tmp_path, [1000, 1000, 1000, 550])
    rows = viewmap.rows(folder, 0.55)
    assert rows[-1]["ratio_to_median"] == "0.550"
    assert rows[-1]["flag"] == ""
    assert viewmap.rows(folder, 0.56)[-1]["flag"] == "suspect_blank"


def test_median_of_an_even_count_is_the_mean_of_the_middle_two(tmp_path):
    folder = _folder(tmp_path, [200, 400, 600, 800])
    got = [r["ratio_to_median"] for r in viewmap.rows(folder, 0.55)]
    assert got == ["0.400", "0.800", "1.200", "1.600"]


def test_median_of_an_odd_count_is_the_middle_one(tmp_path):
    folder = _folder(tmp_path, [100, 400, 900])
    got = [r["ratio_to_median"] for r in viewmap.rows(folder, 0.55)]
    assert got == ["0.250", "1.000", "2.250"]


def test_zero_byte_files_do_not_divide_by_zero(tmp_path):
    folder = _folder(tmp_path, [0, 0])
    rows = viewmap.rows(folder, 0.55)
    assert [r["ratio_to_median"] for r in rows] == ["0.000", "0.000"]
    assert all(r["flag"] == "suspect_blank" for r in rows)


def test_only_image_files_count_and_the_extension_ignores_case(tmp_path):
    (tmp_path / "0000_view.JPG").write_bytes(b"\0" * 10)
    (tmp_path / "0001_view.jpg").write_bytes(b"\0" * 10)
    (tmp_path / "notes.txt").write_bytes(b"\0" * 10)
    (tmp_path / "manifest.tsv.bak").write_bytes(b"\0" * 10)
    assert [r["file"] for r in viewmap.rows(tmp_path, 0.55)] == ["0000_view.JPG", "0001_view.jpg"]


def test_manifest_names_that_are_not_images_or_missing_are_skipped(tmp_path):
    (tmp_path / "0000_view.jpg").write_bytes(b"\0" * 10)
    (tmp_path / "readme.txt").write_bytes(b"\0" * 10)
    (tmp_path / "manifest.tsv").write_text(
        "file\tlabel\n0000_view.jpg\tx\nreadme.txt\tx\n0005_gone.jpg\tx\n\ty\n", encoding="utf-8")
    assert [r["file"] for r in viewmap.rows(tmp_path, 0.55)] == ["0000_view.jpg"]


def test_a_manifest_without_names_falls_back_to_the_folder(tmp_path):
    (tmp_path / "0000_view.jpg").write_bytes(b"\0" * 10)
    (tmp_path / "manifest.tsv").write_text("file\tlabel\n", encoding="utf-8")
    assert [r["file"] for r in viewmap.rows(tmp_path, 0.55)] == ["0000_view.jpg"]


def test_rows_come_out_sorted_by_file_name(tmp_path):
    folder = _folder(tmp_path, [10, 10, 10])
    (tmp_path / "manifest.tsv").write_text(
        "file\tlabel\n0002_view.jpg\tx\n0000_view.jpg\tx\n0001_view.jpg\tx\n", encoding="utf-8")
    assert [r["file"] for r in viewmap.rows(folder, 0.55)] == ["0000_view.jpg", "0001_view.jpg", "0002_view.jpg"]


def test_run_prints_the_table_and_a_count_and_writes_only_on_request(tmp_path, capsys):
    folder = _folder(tmp_path, [1000, 1000, 1000, 100])
    assert viewmap.run(_args(folder), None) == 0
    out = capsys.readouterr()
    assert out.out.splitlines()[0] == "file\tbytes\tratio_to_median\tflag"
    assert out.out.splitlines()[-1] == "0003_view.jpg\t100\t0.100\tsuspect_blank"
    assert "4 views, 1 below 0.55x median" in out.err
    assert not (folder / "viewmap.tsv").exists()
    assert viewmap.run(_args(folder, write=True), None) == 0
    assert (folder / "viewmap.tsv").read_text(encoding="utf-8") == out.out


def test_run_on_a_missing_folder_exits_2_and_names_it(tmp_path, capsys):
    assert viewmap.run(_args(tmp_path / "nope"), None) == 2
    assert "no such folder" in capsys.readouterr().err


def test_cli_wires_the_viewmap_command(tmp_path, capsys):
    from gwt_fetch import cli
    folder = _folder(tmp_path, [1000, 1000, 1000, 100])
    assert cli.main(["viewmap", "--folder", str(folder), "--threshold", "0.05"]) == 0
    assert "4 views, 0 below 0.05x median" in capsys.readouterr().err


def test_a_manifest_without_a_file_column_falls_back_to_the_folder(tmp_path):
    (tmp_path / "0000_view.jpg").write_bytes(b"\0" * 10)
    (tmp_path / "manifest.tsv").write_text("label\tsha256\nx\th\n", encoding="utf-8")
    assert [r["file"] for r in viewmap.rows(tmp_path, 0.55)] == ["0000_view.jpg"]


def test_viewmap_never_builds_a_network_client(tmp_path, monkeypatch):
    from gwt_fetch import cli, net

    def boom(*a, **k):
        raise AssertionError("viewmap must not create a network client")

    monkeypatch.setattr(net, "Client", boom)
    folder = _folder(tmp_path, [1000, 1000, 1000, 100])
    assert cli.main(["viewmap", "--folder", str(folder)]) == 0


@pytest.mark.parametrize("body", [
    b"  <!DOCTYPE html><html>403 Forbidden</html>",
    b"<html>403 Forbidden</html>\xff",
    "Acceso denegado.\nInténtelo más tarde.".encode(),
    b"Forbidden" + b"\x00",  # exactly 90% printable
    b"X" * 256 + b"\xff",
    b"X" * 255 + "é".encode(),
    b"Error\n\t\r\n\x00",
])
def test_refused_even_when_the_file_is_the_median(tmp_path, body):
    (tmp_path / "view.jpg").write_bytes(body)
    assert viewmap.rows(tmp_path, 0.55)[0]["flag"] == "refused"


@pytest.mark.parametrize("body", [b"", b"\xff\xd8\xff\xd9", b"12345678\0\0"])
def test_blank_or_binary_file_is_not_text(tmp_path, body):
    _folder(tmp_path, [1000, 1000])
    (tmp_path / "view.jpg").write_bytes(body)
    assert viewmap.rows(tmp_path, 0.55)[-1]["flag"] == "suspect_blank"


@pytest.mark.parametrize("size, nbytes, flag", [
    ((100, 100), 1000, "refused"),
    ((320, 288), 64_000, "refused"),
    ((320, 287), 1000, "suspect_blank"),
    ((100, 240), 1000, "suspect_blank"),
    ((321, 321), 1000, "suspect_blank"),
    ((100, 100), 64_001, "suspect_blank"),
])
def test_challenge_image_limits(tmp_path, size, nbytes, flag):
    image = pytest.importorskip("PIL.Image")
    _folder(tmp_path, [200_000, 200_000])
    path = tmp_path / "view.png"
    image.new("L", size).save(path)
    with path.open("ab") as f:
        f.write(bytes(nbytes - path.stat().st_size))
    assert viewmap.rows(tmp_path, 0.55)[-1]["flag"] == flag


def test_text_detection_still_works_without_pillow(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "PIL", None)
    path = tmp_path / "view.jpg"
    path.write_bytes(b"\xff\xd8\xff\xd9")
    assert not viewmap._is_challenge_image(path)
    path.write_bytes(b"403 Forbidden")
    assert viewmap.refusal(path) == "refused"


def test_refusal_survives_a_zero_median(tmp_path):
    _folder(tmp_path, [0, 0])
    (tmp_path / "view.jpg").write_bytes(b"403 Forbidden")
    rows = viewmap.rows(tmp_path, 0.55)
    assert [r["flag"] for r in rows] == ["suspect_blank", "suspect_blank", "refused"]
    assert rows[-1]["ratio_to_median"] == ""


def test_run_counts_refused_and_blank_views_separately(tmp_path, capsys):
    _folder(tmp_path, [1000, 1000, 1000, 1000, 10])
    (tmp_path / "a.jpg").write_bytes(b"<html>403 Forbidden</html>")
    (tmp_path / "b.jpg").write_bytes(b"Access denied")
    assert viewmap.run(_args(tmp_path), None) == 0
    out = capsys.readouterr()
    assert out.out.count("\trefused\n") == 2
    assert out.err.splitlines() == [
        "gwt-fetch viewmap: 7 views, 1 below 0.55x median",
        "gwt-fetch viewmap: 2 refused views",
    ]


def test_valid_ascii_header_pdf_is_not_refused_while_html_as_pdf_is(tmp_path):
    pdf_bytes = b"%PDF-1.4\n% created by test PDF writer\n" + (b"1 0 obj << /Type /Catalog >> endobj\n" * 12) + b"\x00\xff" * 4000
    (tmp_path / "001.pdf").write_bytes(pdf_bytes)
    (tmp_path / "002.pdf").write_bytes(pdf_bytes)
    (tmp_path / "003.pdf").write_bytes(b"<html><body>403 Forbidden</body></html>")
    (tmp_path / "004.pdf").write_bytes(b"Request forbidden by administrative rules")
    by_file = {row["file"]: row for row in viewmap.rows(tmp_path, 0.55)}
    assert by_file["001.pdf"]["flag"] == ""
    assert by_file["002.pdf"]["flag"] == ""
    assert by_file["003.pdf"]["flag"] == "refused"
    assert by_file["004.pdf"]["flag"] == "refused"
