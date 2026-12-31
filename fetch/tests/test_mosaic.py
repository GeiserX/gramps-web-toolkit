"""gwt-fetch mosaic and stitch: invented tiles and screenshots, offline."""
import re

import pytest

from gwt_fetch import cli, mosaic

Image = pytest.importorskip("PIL.Image")

XML = '<Image TileSize="100" Overlap="1" Format="png"><Size Width="300" Height="200"/></Image>'


def run(*argv):
    return cli.main([*map(str, argv)])


@pytest.fixture
def deep(tmp_path):
    """A 300x200 noise image, its descriptor and its level 9 tiles with 1 px overlap."""
    full = Image.effect_noise((300, 200), 60).convert("RGB")
    (tmp_path / "image.xml").write_text(XML)
    (tmp_path / "t" / "9").mkdir(parents=True)
    for c in range(3):
        for r in range(2):
            box = (max(0, c * 100 - 1), max(0, r * 100 - 1), min(300, c * 100 + 101), min(200, r * 100 + 101))
            full.crop(box).save(tmp_path / "t" / "9" / f"{c}_{r}.png")
    return tmp_path, full


def test_the_native_level_comes_from_the_descriptor(deep, capsys):
    d, _ = deep
    assert run("mosaic", d / "image.xml", "--region", "150,50,100,100") == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["native level 9; level 9: 4 tiles", "9/1_0.png", "9/2_0.png", "9/1_1.png", "9/2_1.png"]
    with pytest.raises(SystemExit, match="there is no level 10"):
        run("mosaic", d / "image.xml", "--region", "0,0,10,10", "--level", "10")


def test_the_mosaic_is_the_region_pixel_for_pixel(deep):
    d, full = deep
    assert run("mosaic", d / "image.xml", "--region", "50,60,200,120", "--tiles", d / "t", "--out", d / "m.png") == 0
    with Image.open(d / "m.png") as got:
        assert got.tobytes() == full.crop((50, 60, 250, 180)).tobytes()


def test_a_missing_tile_is_named(deep):
    d, _ = deep
    (d / "t" / "9" / "1_0.png").unlink()
    with pytest.raises(SystemExit, match="9/1_0.png"):
        run("mosaic", d / "image.xml", "--region", "150,50,10,10", "--tiles", d / "t", "--out", d / "m.png")


def test_stitch_finds_the_offset_and_names_the_file_by_ark(tmp_path):
    page = Image.effect_noise((200, 500), 60).convert("RGB")
    page.crop((0, 0, 200, 300)).save(tmp_path / "a.png")
    page.crop((0, 180, 200, 480)).save(tmp_path / "b.png")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "ark:/61903/3:1:DEMO-AB1") == 0
    with Image.open(tmp_path / "stitch_3-1-DEMO-AB1.png") as got:
        assert got.tobytes() == page.crop((0, 0, 200, 480)).tobytes()


def test_screenshots_that_do_not_overlap_are_not_joined(tmp_path):
    for name in ("a.png", "b.png"):
        Image.effect_noise((200, 300), 60).save(tmp_path / name)
    with pytest.raises(SystemExit, match="give --offset"):
        run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO", "--offset", "300") == 0
    with Image.open(tmp_path / "stitch_DEMO.png") as got:
        assert got.size == (200, 600)


def test_blank_paper_is_not_an_overlap():
    blank = Image.new("L", (100, 200), 255)
    with pytest.raises(SystemExit):
        mosaic.find_offset(blank, blank)


def test_a_blank_margin_does_not_mislead_the_offset():
    page = Image.effect_noise((200, 500), 60).convert("L")
    page.paste(255, (0, 180, 200, 210))
    page.paste(255, (0, 270, 200, 300))
    assert mosaic.find_offset(page.crop((0, 0, 200, 300)), page.crop((0, 180, 200, 480))) == 180


def _tiles(tmp_path, *, width=100, height=60, tile=40, overlap=8, dull_second=False):
    """Invented tiles in the convention the paste already uses: tile (c, r) shows source starting at c*tile-overlap."""
    from PIL import Image, ImageDraw
    src = Image.new("RGB", (width, height), (250, 250, 250))
    d = ImageDraw.Draw(src)
    for i in range(0, width, 6):
        d.line([(i, 0), (i, height)], fill=(20, 20, 20), width=1)
    folder = tmp_path / "tiles" / "7"
    folder.mkdir(parents=True)
    for r in range(0, (height + tile - 1) // tile):
        for c in range(0, (width + tile - 1) // tile):
            left, top = c * tile - overlap, r * tile - overlap
            body = Image.new("RGB", (tile, tile), (250, 250, 250))
            piece = src.crop((max(0, left), max(0, top), max(0, left) + tile, max(0, top) + tile))
            body.paste(piece, (0, 0))
            if dull_second and c == 1:
                body = body.point(lambda v: int(v * 0.75))  # el servidor devuelve la segunda copia mas oscura
            body.save(folder / f"{c}_{r}.jpg", quality=95)
    (tmp_path / "image.xml").write_text(
        f'<IMAGE Width="{width}" Height="{height}" TileSize="{tile}" Overlap="{overlap}" Format="jpg"/>',
        encoding="utf-8")
    return tmp_path


def _run_mosaic(base, out, **flags):
    from gwt_fetch import mosaic
    args = type("A", (), {"descriptor": str(base / "image.xml"), "region": f"0,0,100,60", "level": 7,
                          "tiles": str(base / "tiles"), "out": str(base / out), "tiles_budget": 1200,
                          "detect_overlap": False, "blend": False, **flags})()
    assert mosaic.mosaic(args) == 0
    from PIL import Image
    return Image.open(base / out).convert("RGB")


def test_a_page_comes_back_whole_from_its_tiles(tmp_path):
    base = _tiles(tmp_path)
    made = _run_mosaic(base, "page.png")
    assert made.size == (100, 60)
    # sin costura: la columna de la union es papel, no una linea negra
    assert made.getpixel((39, 30))[0] > 200 and made.getpixel((40, 30))[0] > 200


def test_blend_spreads_the_step_a_duller_second_copy_leaves(tmp_path):
    """Papel liso: la unica diferencia entre las dos copias es el tono, asi que el escalon de la costura se mide solo."""
    from PIL import Image
    from gwt_fetch import mosaic
    folder = tmp_path / "tiles" / "7"
    folder.mkdir(parents=True)
    Image.new("RGB", (40, 40), (250, 250, 250)).save(folder / "0_0.jpg", quality=100)
    Image.new("RGB", (40, 40), (185, 185, 185)).save(folder / "1_0.jpg", quality=100)  # la segunda copia, mas oscura
    (tmp_path / "image.xml").write_text(
        '<IMAGE Width="72" Height="40" TileSize="40" Overlap="8" Format="jpg"/>', encoding="utf-8")

    def run(blend, out):
        args = type("A", (), {"descriptor": str(tmp_path / "image.xml"), "region": "0,0,72,40", "level": 7,
                              "tiles": str(tmp_path / "tiles"), "out": str(tmp_path / out), "tiles_budget": 1200,
                              "detect_overlap": False, "blend": blend})()
        assert mosaic.mosaic(args) == 0
        return Image.open(tmp_path / out).convert("RGB")

    def biggest_jump(image, x_from=26, x_to=52):
        level = [sum(image.getpixel((x, y))[0] for y in range(image.height)) / image.height for x in range(x_from, x_to)]
        return max(abs(level[i] - level[i - 1]) for i in range(1, len(level)))

    pasted = run(False, "pasted.png")
    blended = run(True, "blended.png")
    assert biggest_jump(pasted) > 40    # el corte deja el escalon entero en el borde de la tesela
    assert biggest_jump(blended) < 20   # la rampa lo reparte por toda la banda de solape


def test_detect_overlap_finds_the_shift_the_descriptor_does_not_know():
    from PIL import Image, ImageDraw
    from gwt_fetch import mosaic
    src = Image.new("RGB", (200, 40), "white")
    d = ImageDraw.Draw(src)
    for i in range(0, 200, 5):
        d.line([(i, 0), (i, 40)], fill=(0, 0, 0), width=2)
    left = src.crop((0, 0, 40, 40))
    assert mosaic.detect_overlap(left, src.crop((34, 0, 74, 40)), 8) == 6   # el solape real
    assert mosaic.detect_overlap(left, src.crop((32, 0, 72, 40)), 8) == 8   # el declarado, cuando cuadra


def test_a_region_over_the_budget_is_refused_naming_the_flag():
    from gwt_fetch import mosaic
    d = {"width": 4000, "height": 4000, "tile": 40, "overlap": 0, "format": "jpg", "level": 12}
    with pytest.raises(SystemExit) as exc:
        mosaic.plan(d, "0,0,4000,4000", 12, 400)
    assert "tiles-budget" in str(exc.value)
    assert mosaic.plan(d, "0,0,400,400", 12, 400)


def test_the_cli_keeps_the_400_tile_cap_unless_the_flag_raises_it(tmp_path):
    """El tope de seguridad es 400 por defecto; --tiles-budget lo sube, y nunca por encima de 1200."""
    from gwt_fetch import cli
    (tmp_path / "image.xml").write_text(
        '<IMAGE Width="4000" Height="400" TileSize="40" Overlap="0" Format="jpg"/>', encoding="utf-8")
    big = "0,0,4000,200"  # 100 columnas x 5 filas: 500 teselas
    with pytest.raises(SystemExit) as exc:
        cli.main(["mosaic", str(tmp_path / "image.xml"), "--region", big])
    assert "tiles-budget" in str(exc.value)
    assert cli.main(["mosaic", str(tmp_path / "image.xml"), "--region", big, "--tiles-budget", "1200"]) == 0


def test_a_join_that_does_not_fit_says_why_it_does_not(tmp_path):
    """Tres negativas con su numero: la banda no cuadra, no hay filas bastantes, o hay dos bandas que cuadran igual."""
    from PIL import Image
    from gwt_fetch import mosaic
    one = Image.effect_noise((200, 300), 60).convert("RGB")
    two = Image.effect_noise((200, 300), 60).convert("RGB")
    with pytest.raises(SystemExit, match=r"differs by \d+\.\d grey levels, over the 4\.0"):
        mosaic.find_offset(one, two)
    with pytest.raises(SystemExit, match="the screenshots are 300 and 12 rows tall, and a join needs 20 shared rows"):
        mosaic.find_offset(one, Image.effect_noise((200, 12), 60).convert("RGB"))
    block = Image.effect_noise((200, 100), 60).convert("RGB")
    repeating = Image.new("RGB", (200, 300))
    for top in (0, 100, 200):
        repeating.paste(block, (0, top))
    with pytest.raises(SystemExit, match=r"two bands match about as well \(0\.0 at row 0, 0\.0 at row 100\)"):
        mosaic.find_offset(repeating, repeating)


def test_blank_paper_says_it_is_blank_paper():
    from PIL import Image
    from gwt_fetch import mosaic
    blank = Image.new("RGB", (100, 200), "white")
    with pytest.raises(SystemExit, match="every band the two screenshots can share is blank paper"):
        mosaic.find_offset(blank, blank)


def test_a_mosaic_leaves_the_record_of_what_it_joined(tmp_path):
    """El registro de la union: nivel, caja, y las teselas en su orden con su sha; el sha del PNG es el del fichero."""
    import hashlib, json
    from PIL import Image
    base = _tiles(tmp_path)
    made = _run_mosaic(base, "page.png")
    meta = json.loads((base / "page.json").read_text())
    assert meta["tool"] == "gwt-fetch mosaic"
    assert meta["level"] == 7 and meta["box"] == [0, 0, 100, 60] and meta["tile_size"] == 40 and meta["overlap"] == 8
    assert [(t["col"], t["row"]) for t in meta["tiles"]] == [(0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1)]
    assert meta["tiles"][0]["file"] == "7/0_0.jpg"
    assert meta["tiles"][0]["sha256"] == hashlib.sha256((base / "tiles" / "7" / "0_0.jpg").read_bytes()).hexdigest()
    assert meta["output"]["sha256"] == hashlib.sha256((base / "page.png").read_bytes()).hexdigest()
    assert (meta["output"]["width"], meta["output"]["height"]) == made.size


def test_a_stitch_leaves_its_offset_and_both_shas(tmp_path):
    import hashlib, json
    from PIL import Image
    page = Image.effect_noise((200, 500), 60).convert("RGB")
    page.crop((0, 0, 200, 300)).save(tmp_path / "a.png")
    page.crop((0, 180, 200, 480)).save(tmp_path / "b.png")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO") == 0
    meta = json.loads((tmp_path / "stitch_DEMO.json").read_text())
    assert meta["offset"] == 180
    assert [i["file"] for i in meta["inputs"]] == ["a.png", "b.png"]
    assert meta["inputs"][0]["sha256"] == hashlib.sha256((tmp_path / "a.png").read_bytes()).hexdigest()
    assert meta["output"]["sha256"] == hashlib.sha256((tmp_path / "stitch_DEMO.png").read_bytes()).hexdigest()


def test_no_meta_writes_no_record(tmp_path):
    from PIL import Image
    page = Image.effect_noise((200, 500), 60).convert("RGB")
    page.crop((0, 0, 200, 300)).save(tmp_path / "a.png")
    page.crop((0, 180, 200, 480)).save(tmp_path / "b.png")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO", "--no-meta") == 0
    assert not (tmp_path / "stitch_DEMO.json").exists()



def _halves(tmp_path, page, left_box, right_box):
    from PIL import Image
    page.crop(left_box).save(tmp_path / "left.png")
    page.crop(right_box).save(tmp_path / "right.png")


def test_a_double_page_comes_back_from_its_two_halves(tmp_path):
    """Las dos mitades de una apertura, cortadas con el pliegue dentro de las dos: la banda compartida se mezcla."""
    from PIL import Image
    page = Image.effect_noise((300, 200), 60).convert("RGB")
    _halves(tmp_path, page, (0, 0, 160, 200), (140, 0, 300, 200))
    assert run("spread", tmp_path / "left.png", tmp_path / "right.png", "--out", tmp_path / "s.png") == 0
    with Image.open(tmp_path / "s.png") as got:
        assert got.size == (300, 200)
        assert got.convert("RGB").tobytes() == page.tobytes()


def test_halves_cut_clean_at_the_fold_butt_together(tmp_path):
    """Dos mitades sin banda compartida no se recortan: se pegan, y el pliegue es cero."""
    from PIL import Image
    page = Image.effect_noise((300, 200), 60).convert("RGB")
    _halves(tmp_path, page, (0, 0, 150, 200), (150, 0, 300, 200))
    assert run("spread", tmp_path / "left.png", tmp_path / "right.png", "--out", tmp_path / "s.png") == 0
    with Image.open(tmp_path / "s.png") as got:
        assert got.size == (300, 200)
        assert got.convert("RGB").tobytes() == page.tobytes()


def test_halves_of_two_heights_and_a_fold_wider_than_them_are_refused(tmp_path):
    from PIL import Image
    page = Image.effect_noise((300, 200), 60).convert("RGB")
    _halves(tmp_path, page, (0, 0, 160, 200), (140, 0, 300, 190))
    with pytest.raises(SystemExit, match="200 and 190 px tall"):
        run("spread", tmp_path / "left.png", tmp_path / "right.png", "--out", tmp_path / "s.png")
    page.crop((140, 0, 300, 200)).save(tmp_path / "right.png")
    with pytest.raises(SystemExit, match="--fold is from 0 to 159"):
        run("spread", tmp_path / "left.png", tmp_path / "right.png", "--fold", "400", "--out", tmp_path / "s.png")


def test_two_screenshots_at_different_zooms_are_joined(tmp_path, capsys):
    """Dos capturas hechas a distinto zoom: la segunda se lleva al ancho de la primera y la union sale igual."""
    from PIL import Image, ImageDraw
    page = Image.new("RGB", (200, 500), "white")
    d = ImageDraw.Draw(page)
    import random
    random.seed(11)
    y = 6
    while y < 494:  # lineas de largo y de hueco irregular: una pagina de verdad aguanta el remuestreo
        d.line([(8, y), (8 + random.randint(40, 180), y)], fill=(20, 20, 20), width=2)
        y += random.randint(7, 15)
    page.crop((0, 0, 200, 300)).save(tmp_path / "a.png")
    page.crop((0, 180, 200, 480)).resize((150, 225), Image.LANCZOS).save(tmp_path / "b.png")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO") == 0
    assert "rescaled to 200x300" in capsys.readouterr().err
    with Image.open(tmp_path / "stitch_DEMO.png") as got:
        assert got.size == (200, 480)


def test_two_screenshots_far_from_one_zoom_are_refused(tmp_path):
    from PIL import Image
    page = Image.effect_noise((200, 500), 60).convert("RGB")
    page.crop((0, 0, 200, 300)).save(tmp_path / "a.png")
    page.crop((0, 180, 200, 480)).resize((60, 90), Image.LANCZOS).save(tmp_path / "b.png")
    with pytest.raises(SystemExit, match="more than 2 times apart"):
        run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO")


def test_the_mosaic_says_what_it_cost(deep, capsys):
    """El coste de la union: las piezas que leyo, los bytes que ocupan y los segundos, en la ultima linea."""
    d, _ = deep
    assert run("mosaic", d / "image.xml", "--region", "150,50,100,100", "--tiles", d / "t", "--out", d / "m.png") == 0
    last = capsys.readouterr().out.splitlines()[-1]
    pieces = [d / "t" / "9" / name for name in ("1_0.png", "2_0.png", "1_1.png", "2_1.png")]
    held = sum(path.stat().st_size for path in pieces)
    assert last.startswith(f"cost: {len(pieces)} piece(s), {held / 1e6:.1f} MB, ")
    assert re.fullmatch(r"cost: 4 piece\(s\), [\d.]+ MB, [\d.]+ s", last)


def test_the_stitch_says_what_it_cost(tmp_path, capsys):
    """Las dos capturas y sus bytes, no los de la pagina que salio de ellas."""
    page = Image.effect_noise((200, 500), 60).convert("RGB")
    page.crop((0, 0, 200, 300)).save(tmp_path / "a.png")
    page.crop((0, 180, 200, 480)).save(tmp_path / "b.png")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO") == 0
    last = capsys.readouterr().out.splitlines()[-1]
    held = (tmp_path / "a.png").stat().st_size + (tmp_path / "b.png").stat().st_size
    assert last.startswith(f"cost: 2 piece(s), {held / 1e6:.1f} MB, ")
    assert re.fullmatch(r"cost: 2 piece\(s\), [\d.]+ MB, [\d.]+ s", last)
