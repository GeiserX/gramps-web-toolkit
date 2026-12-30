"""gwt-fetch sheet: a contact sheet of invented views, offline."""
import pytest

from gwt_fetch import cli, sheet

Image = pytest.importorskip("PIL.Image")


def views(folder, count=20, size=(100, 150)):
    """One invented view per index, each a colour of its own, so a cell of the sheet can be checked by its pixel."""
    out = []
    for index in range(count):
        image = Image.new("RGB", size, (index * 10, 40, 200 - index * 5))
        path = folder / f"{index + 1:04d}_view.png"
        image.save(path)
        out.append(path)
    return out


def run(*argv):
    return cli.main([*map(str, argv)])


def test_twenty_views_land_on_one_sheet_in_the_order_given(tmp_path):
    paths = views(tmp_path)
    got, rows = sheet.grid(paths, cols=6, width=30, gap=2)
    assert rows == 4
    assert got.size == (6 * 30 + 7 * 2, 4 * 45 + 5 * 2)
    for index in range(20):
        column, row = index % 6, index // 6
        x, y = 2 + column * 32, 2 + row * 47
        assert got.getpixel((x, y)) == (index * 10, 40, 200 - index * 5)
    assert got.getpixel((33, 5)) == (255, 255, 255)  # the gap between the first two views stays white


def test_the_rows_say_which_view_is_where(tmp_path):
    paths = views(tmp_path, count=7)
    assert sheet.names_rows(paths, cols=3) == [
        "row 1: 0001_view.png 0002_view.png 0003_view.png",
        "row 2: 0004_view.png 0005_view.png 0006_view.png",
        "row 3: 0007_view.png",
    ]


def test_only_the_top_of_a_view_can_be_kept_when_the_header_is_what_tells_them_apart(tmp_path):
    page = Image.new("RGB", (100, 200), "white")
    page.paste("black", (0, 0, 100, 20))
    path = tmp_path / "page.png"
    page.save(path)
    got, _ = sheet.grid([path], cols=1, width=50, gap=0, top=0.1)
    assert got.size == (50, 10)
    assert got.getpixel((25, 2)) == (0, 0, 0)


def test_a_folder_of_views_makes_one_sheet_and_prints_its_rows(tmp_path, capsys):
    views(tmp_path, count=20)
    assert run("sheet", tmp_path, "--out", tmp_path / "sheet.png", "--cols", 6, "--width", 40) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("row 1: 0001_view.png")
    assert len([line for line in out if line.startswith("row ")]) == 4
    assert out[-2] == f"20 view(s), 4 row(s) of 6; {6 * 40 + 7 * 6}x{4 * 60 + 5 * 6} px"
    with Image.open(tmp_path / "sheet.png") as got:
        assert got.size == (6 * 40 + 7 * 6, 4 * 60 + 5 * 6)


def test_a_sheet_is_never_written_over_another(tmp_path):
    folder = tmp_path / "views"
    folder.mkdir()
    views(folder, count=2)
    (folder / "sheet.png").write_bytes(b"not mine")
    with pytest.raises(SystemExit, match="exists"):
        run("sheet", folder, "--out", folder / "sheet.png")
    assert (folder / "sheet.png").read_bytes() == b"not mine"


def test_a_sheet_needs_a_view():
    with pytest.raises(ValueError, match="at least one"):
        sheet.grid([])
