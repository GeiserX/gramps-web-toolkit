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


def test_html_refusal_is_not_reported_as_blank(tmp_path):
    """A 403 body served where a view should be is a refusal, never a blank page."""
    (tmp_path / "0000_view.jpg").write_bytes(b"<html><body><h1>403 Forbidden</h1></body></html>")
    (tmp_path / "0001_view.jpg").write_bytes(b"\0" * 500_000)
    (tmp_path / "0002_view.jpg").write_bytes(b"\0" * 500_000)
    rows = viewmap.rows(tmp_path, 0.55)
    assert rows[0]["flag"] == "refused"


def test_anti_bot_challenge_image_is_a_refusal(tmp_path):
    """The archives answer a burst with a small square challenge: not a view, not blank."""
    from PIL import Image
    Image.new("1", (256, 256)).save(tmp_path / "0000_view.jpg")
    (tmp_path / "0001_view.jpg").write_bytes(b"\0" * 500_000)
    rows = viewmap.rows(tmp_path, 0.55)
    assert rows[0]["flag"] == "refused"


def test_refusal_wins_over_suspect_blank(tmp_path):
    """A refusal that is also tiny must never be filed as a blank view."""
    (tmp_path / "0000_view.jpg").write_bytes(b"403 Forbidden")
    (tmp_path / "0001_view.jpg").write_bytes(b"\0" * 500_000)
    rows = viewmap.rows(tmp_path, 0.55)
    assert rows[0]["flag"] == "refused"
    assert rows[0]["ratio_to_median"] != ""

def test_a_small_real_view_is_not_a_refusal(tmp_path):
    """A small, non-square page is a view, not the challenge: size alone proves nothing."""
    from PIL import Image
    Image.new("1", (300, 200)).save(tmp_path / "0000_view.jpg")
    (tmp_path / "0001_view.jpg").write_bytes(b"\0" * 500_000)
    rows = viewmap.rows(tmp_path, 0.55)
    assert rows[0]["flag"] == "suspect_blank"


def test_a_heavy_square_image_is_not_a_challenge(tmp_path):
    """A square page too heavy to be a challenge is a view, however small its pixels."""
    from PIL import Image
    import os
    Image.frombytes("RGB", (320, 320), os.urandom(320 * 320 * 3)).save(tmp_path / "0000_view.jpg", quality=95)
    (tmp_path / "0001_view.jpg").write_bytes(b"\0" * 500_000)
    rows = viewmap.rows(tmp_path, 0.55)
    assert rows[0]["flag"] != "refused"
