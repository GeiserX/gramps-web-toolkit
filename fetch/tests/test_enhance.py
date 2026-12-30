"""enhance: a faded page measures better after the clean-up, and a good page is left alone."""
import json

import pytest

from gwt_fetch import cli, enhance

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402


def _page(tmp_path, name="0001.png", *, ink=90, paper=150, size=(300, 420)):
    im = Image.new("L", size, paper)
    d = ImageDraw.Draw(im)
    for i in range(10):
        y = 30 + i * 36
        d.rectangle([30, y, size[0] - 30, y + 8], fill=ink)
    path = tmp_path / name
    im.save(path)
    return path


def _grainy_page(tmp_path, name="0001.png", *, ink=40, paper=200, size=(300, 420), specks=8):
    """Una pagina con un trazo de un pixel y ocho motas sueltas: el grano de un microfilm."""
    im = Image.new("L", size, paper)
    d = ImageDraw.Draw(im)
    d.line([(20, 200), (size[0] - 20, 200)], fill=ink)
    for i in range(specks):
        d.point((40 + i * 30, 100), fill=ink)
    path = tmp_path / name
    im.save(path)
    return path


def test_a_faded_page_measures_better_and_a_clean_one_is_left_alone(tmp_path):
    faded = _page(tmp_path, "faded.png", ink=120, paper=150)
    clean = _page(tmp_path, "clean.png", ink=10, paper=250)
    with Image.open(faded) as im:
        before = enhance.contrast(im.convert("L"))
        after = enhance.contrast(enhance.stretch(im.convert("L")))
    assert after > before
    with Image.open(clean) as im:
        good = im.convert("L")
        gain = enhance.contrast(enhance.stretch(good)) - enhance.contrast(good)
    assert gain < enhance.MARGIN or enhance.contrast(good) >= enhance.READABLE  # ya se leia: no se toca


def test_the_three_modes_all_return_an_image_of_the_same_size(tmp_path):
    path = _page(tmp_path)
    with Image.open(path) as im:
        page = im.convert("L")
    for mode in enhance.MODES:
        out = enhance.clean(page, mode)
        assert out.size == page.size and out.mode == "L"


def test_a_dry_run_writes_nothing_and_apply_writes_only_what_improved(tmp_path, capsys):
    _page(tmp_path, "0001.png", ink=120, paper=150)
    _page(tmp_path, "0002.png", ink=5, paper=250)
    args = type("A", (), {"folder": str(tmp_path), "mode": "stretch", "out": None, "apply": False, "json": False})()
    assert enhance.run(args, None) == 0
    assert not (tmp_path / "enhanced").exists()
    assert "dry run" in capsys.readouterr().err
    args.apply = True
    assert enhance.run(args, None) == 0
    made = sorted(p.name for p in (tmp_path / "enhanced").iterdir())
    assert made == ["0001_stretch.png"]  # la que ya se leía bien no se toca
    capsys.readouterr()


def test_out_pointing_at_the_folder_itself_is_refused(tmp_path, capsys):
    _page(tmp_path)
    args = type("A", (), {"folder": str(tmp_path), "mode": "stretch", "out": str(tmp_path), "apply": True,
                          "json": False})()
    assert enhance.run(args, None) == 1
    assert "land on the originals" in capsys.readouterr().err


def test_the_json_rows_carry_before_and_after(tmp_path, capsys):
    _page(tmp_path, ink=120, paper=150)
    args = type("A", (), {"folder": str(tmp_path), "mode": "threshold", "out": None, "apply": False, "json": True})()
    assert enhance.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["before"] and rows[0]["after"] and rows[0]["kept"] in ("yes", "no")


def test_despeckle_takes_the_grain_and_leaves_a_one_pixel_stroke(tmp_path):
    """Una mota suelta es un pixel de tinta sin vecinos de tinta; un trazo de un pixel tiene dos, y sus extremos
    tocan el resto del trazo, asi que ninguno de los dos se toma por grano."""
    path = _grainy_page(tmp_path)
    with Image.open(path) as im:
        page = im.convert("L")
    out = enhance.despeckle(page)
    for i in range(8):
        assert out.getpixel((40 + i * 30, 100)) == 200  # el grano se fue y deja el papel de la pagina, no blanco
    for x in range(20, 281):  # el trazo entero sigue, extremos incluidos
        assert out.getpixel((x, 200)) <= 45


def test_despeckle_is_kept_only_when_the_page_has_grain(tmp_path, capsys):
    _grainy_page(tmp_path, "0001.png")
    _page(tmp_path, "0002.png", ink=10, paper=250)  # sin grano: no hay nada que rascar
    args = type("A", (), {"folder": str(tmp_path), "mode": "despeckle", "out": None, "apply": True,
                          "json": True})()
    assert enhance.run(args, None) == 0
    rows = {row["file"]: row for row in json.loads(capsys.readouterr().out)}
    assert rows["0001.png"]["kept"] == "yes" and rows["0001.png"]["measure"] == "grain"
    assert rows["0002.png"]["kept"] == "no" and rows["0002.png"]["out"] == ""
    assert sorted(p.name for p in (tmp_path / "enhanced").iterdir()) == ["0001_despeckle.png"]


def test_a_page_with_no_ink_has_no_grain(tmp_path):
    blank = tmp_path / "blank.png"
    Image.new("L", (120, 160), 200).save(blank)
    with Image.open(blank) as im:
        page = im.convert("L")
    assert enhance.grain(page) == 0.0
    assert enhance.despeckle(page).size == page.size


def test_enhance_reads_no_network(tmp_path, monkeypatch):
    from gwt_fetch import net

    monkeypatch.setattr(net, "Client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network")))
    _page(tmp_path)
    assert cli.main(["enhance", "--folder", str(tmp_path)]) == 0


def test_the_copy_written_keeps_every_pixel_of_the_page(tmp_path, capsys):
    """The measure may be taken on a smaller copy, but a "cleaner" copy at 900 px would read worse than the page."""
    big = _page(tmp_path, "0001.png", ink=120, paper=150, size=(2000, 1400))
    args = type("A", (), {"folder": str(tmp_path), "mode": "stretch", "out": None, "apply": True, "json": False})()
    assert enhance.run(args, None) == 0
    made = tmp_path / "enhanced" / "0001_stretch.png"
    assert made.exists()
    with Image.open(big) as original, Image.open(made) as copy:
        assert copy.size == original.size == (2000, 1400)
        assert enhance._measure_copy(original.convert("L")).size == (900, 630)  # solo la medida se reduce
    capsys.readouterr()


def _preset_file(tmp_path, data, name="presets.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")
    return path


def test_a_preset_changes_the_clean_up_it_names(tmp_path):
    """Un preset es dato, no código: el mismo comando con otro número da otra página."""
    with Image.open(_page(tmp_path, ink=120, paper=150)) as im:
        page = im.convert("L")
    plain = enhance.clean(page, "normalise")
    wide = enhance.clean(page, "normalise", {"blur": 31})
    assert enhance.contrast(wide) != enhance.contrast(plain)


def test_a_preset_that_names_a_number_it_cannot_set_is_refused(tmp_path, capsys):
    _page(tmp_path)
    preset = _preset_file(tmp_path, {"microfilm": {"blurr": 9}})
    args = type("A", (), {"folder": str(tmp_path), "mode": "normalise", "out": None, "apply": False,
                          "json": False, "preset": str(preset), "preset_name": None})()
    assert enhance.run(args, None) == 2
    err = capsys.readouterr().err
    assert "blurr" in err and "blur" in err


def test_a_preset_out_of_range_is_refused(tmp_path, capsys):
    _page(tmp_path)
    preset = _preset_file(tmp_path, {"microfilm": {"k": 2.0}})
    args = type("A", (), {"folder": str(tmp_path), "mode": "threshold", "out": None, "apply": False,
                          "json": False, "preset": str(preset), "preset_name": None})()
    assert enhance.run(args, None) == 2
    assert "between" in capsys.readouterr().err


def test_two_presets_need_a_name_and_a_name_that_is_not_there_is_refused(tmp_path, capsys):
    _page(tmp_path)
    preset = _preset_file(tmp_path, {"microfilm": {"blur": 9}, "flatbed": {"blur": 5}})
    base = {"folder": str(tmp_path), "mode": "normalise", "out": None, "apply": False, "json": False,
            "preset": str(preset)}
    assert enhance.run(type("A", (), {**base, "preset_name": None})(), None) == 2
    assert "microfilm" in capsys.readouterr().err
    assert enhance.run(type("A", (), {**base, "preset_name": "sin-ese-nombre"})(), None) == 2
    assert "sin-ese-nombre" in capsys.readouterr().err
    assert enhance.run(type("A", (), {**base, "preset_name": "flatbed"})(), None) == 0
    capsys.readouterr()


def test_a_preset_file_that_is_not_json_is_refused(tmp_path, capsys):
    _page(tmp_path)
    preset = _preset_file(tmp_path, "{no es json")
    args = type("A", (), {"folder": str(tmp_path), "mode": "normalise", "out": None, "apply": False,
                          "json": False, "preset": str(preset), "preset_name": None})()
    assert enhance.run(args, None) == 2
    assert "not JSON" in capsys.readouterr().err


def test_a_preset_can_clean_a_page_the_defaults_would_leave_alone(tmp_path, capsys):
    """El umbral de 'ya se lee' es del preset: una serie que quiere su copia limpia siempre lo pide ahí."""
    _page(tmp_path, ink=5, paper=250)
    preset = _preset_file(tmp_path, {"always": {"readable": 1.0, "margin": 0.0}})
    args = type("A", (), {"folder": str(tmp_path), "mode": "stretch", "out": None, "apply": True, "json": True,
                          "preset": str(preset), "preset_name": None})()
    assert enhance.run(args, None) == 0
    assert json.loads(capsys.readouterr().out)[0]["kept"] == "yes"
    assert (tmp_path / "enhanced" / "0001_stretch.png").exists()


def _page_with_bleed(tmp_path, name="0001.png"):
    """Una pagina con su propia escritura a la izquierda y el sangrado del reverso, flojo, a la derecha."""
    im = Image.new("L", (300, 200), 230)
    d = ImageDraw.Draw(im)
    d.rectangle([20, 30, 120, 45], fill=25)     # la cara que se fotografio
    d.rectangle([250, 100, 280, 110], fill=205)  # lo que se ve a traves del papel
    path = tmp_path / name
    im.save(path)
    return path


def _page_with_bleed_and_faint_act(tmp_path, name="0001.png"):
    """Una pagina con su mano oscura, el sangrado del reverso y un acta floja: las tres capas, separadas."""
    im = Image.new("L", (300, 200), 230)
    d = ImageDraw.Draw(im)
    d.rectangle([20, 30, 120, 45], fill=40)     # la mano que escribio la pagina
    d.rectangle([150, 100, 200, 110], fill=215)  # lo que se ve a traves del papel
    d.rectangle([20, 150, 120, 165], fill=195)   # un acta floja, pero de una mano
    path = tmp_path / name
    im.save(path)
    return path


def _page_with_a_spent_hand(tmp_path, name="0001.png"):
    """Una mano agotada: un trazo tenue de un pixel, grano suelto y una firma que si se lee."""
    im = Image.new("L", (200, 120), 230)
    d = ImageDraw.Draw(im)
    d.line([(20, 60), (180, 60)], fill=205)       # trazo tenue, de un pixel
    d.point((100, 20), fill=205)                   # grano suelto, sin vecinos
    d.rectangle([20, 90, 180, 96], fill=60)        # tinta que ya se lee oscura
    path = tmp_path / name
    im.save(path)
    return path


def _darkest(im, box):
    return min(im.crop(box).tobytes())


def test_showthrough_mirrors_the_page_so_the_other_face_reads_the_right_way_round(tmp_path):
    """El sangrado llega volteado; voltear la vista lo pone derecho y deja la tinta que atraveso el papel."""
    with Image.open(_page_with_bleed(tmp_path)) as im:
        page = im.convert("L")
    out = enhance.showthrough(page)
    assert out.size == page.size
    assert _darkest(out, (19, 100, 49, 110)) < 215  # la marca, ya en su sitio
    assert _darkest(out, (250, 100, 280, 110)) >= 250  # y ya no donde se veia
    assert _darkest(out, (179, 30, 279, 45)) < 60  # la escritura propia va con ella, volteada
    assert _darkest(out, (20, 30, 120, 45)) >= 250


def test_showthrough_is_written_as_one_copy_and_named(tmp_path, capsys):
    _page_with_bleed(tmp_path)
    args = type("A", (), {"folder": str(tmp_path), "mode": "showthrough", "out": None, "apply": True,
                          "json": True})()
    assert enhance.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["out"] == "0001_showthrough.png"
    assert (tmp_path / "enhanced" / "0001_showthrough.png").exists()


def _page_that_is_only_showthrough(tmp_path, name="0001.png"):
    """Una pagina sin mano propia: lo unico que hay es la tinta del reverso, floja."""
    im = Image.new("L", (300, 200), 230)
    ImageDraw.Draw(im).rectangle([250, 100, 280, 110], fill=215)
    path = tmp_path / name
    im.save(path)
    return path


def test_a_page_that_is_only_showthrough_is_written(tmp_path, capsys):
    """El caso para el que existe el modo: sin mano propia, la copia se guarda porque la banda floja se abre."""
    _page_that_is_only_showthrough(tmp_path)
    with Image.open(tmp_path / "0001.png") as im:
        page = im.convert("L")
    assert enhance.faint_depth(page) > 0
    assert enhance.faint_depth(enhance.showthrough(page)) >= enhance.faint_depth(page) + enhance.FAINT_GAIN
    args = type("A", (), {"folder": str(tmp_path), "mode": "showthrough", "out": None, "apply": True, "json": True})()
    assert enhance.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["kept"] == "yes" and rows[0]["out"] == "0001_showthrough.png"
    assert (tmp_path / "enhanced" / "0001_showthrough.png").exists()


def test_a_page_with_nothing_showing_through_is_left_alone(tmp_path, capsys):
    """Sin tinta floja no hay nada que abrir: la medida no puede inventarse una ganancia."""
    _page(tmp_path, "0001.png", ink=40, paper=230)  # solo una mano oscura, sin sangrado
    with Image.open(tmp_path / "0001.png") as im:
        assert enhance.faint_depth(im.convert("L")) == 0.0
    args = type("A", (), {"folder": str(tmp_path), "mode": "showthrough", "out": None, "apply": True, "json": True})()
    assert enhance.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["kept"] == "no" and rows[0]["out"] == ""
    assert not (tmp_path / "enhanced").exists()


def test_the_measure_is_taken_at_the_saved_size_not_on_the_small_copy(tmp_path, capsys):
    """Una linea de un pixel, muy floja, en una pagina grande: en la copia de 900 px desaparece, y es justo el
    caso para el que existe el modo, asi que la medida se toma en la pagina tal como se guardo."""
    im = Image.new("L", (3000, 2000), 230)
    ImageDraw.Draw(im).line([(100, 1000), (2900, 1000)], fill=224)
    im.save(tmp_path / "0001.png")
    with Image.open(tmp_path / "0001.png") as opened:
        page = opened.convert("L")
    measured = enhance._measure_copy(page)
    assert enhance.faint_depth(measured) == 0.0  # en la copia reducida la tinta floja se ha ido
    assert enhance.faint_depth(page) > 0
    args = type("A", (), {"folder": str(tmp_path), "mode": "showthrough", "out": None, "apply": False,
                          "json": True})()
    assert enhance.run(args, None) == 0
    assert json.loads(capsys.readouterr().out)[0]["kept"] == "yes"


def test_stroke_darkens_the_faint_stroke_and_leaves_dark_ink_and_grain(tmp_path):
    with Image.open(_page_with_a_spent_hand(tmp_path)) as im:
        page = im.convert("L")
    out = enhance.stroke(page)
    assert out.getpixel((100, 60)) < 195          # el trazo tenue se separa del papel
    assert out.getpixel((100, 93)) == 60          # la tinta que ya se leia no se quema
    assert out.getpixel((100, 20)) == 205         # el grano, sin vecinos, se queda como estaba
    assert enhance.faint_level(out) < enhance.faint_level(page) - 10


def test_stroke_is_kept_only_when_it_darkens_faint_ink(tmp_path, capsys):
    _page_with_a_spent_hand(tmp_path, "0001.png")
    _page(tmp_path, "0002.png", ink=40, paper=230)  # sin tinta tenue: no hay nada que realzar
    args = type("A", (), {"folder": str(tmp_path), "mode": "stroke", "out": None, "apply": True, "json": True})()
    assert enhance.run(args, None) == 0
    rows = {row["file"]: row for row in json.loads(capsys.readouterr().out)}
    assert rows["0001.png"]["kept"] == "yes" and rows["0001.png"]["out"] == "0001_stroke.png"
    assert rows["0002.png"]["kept"] == "no"
    assert sorted(p.name for p in (tmp_path / "enhanced").iterdir()) == ["0001_stroke.png"]


def test_stroke_reads_a_colour_page_as_grey(tmp_path):
    """En color las capas no cuadran («images do not match»): se pasa a gris dentro de la funcion."""
    rgb = Image.new("RGB", (200, 120), (230, 230, 230))
    d = ImageDraw.Draw(rgb)
    d.line([(20, 60), (180, 60)], fill=(205, 205, 205))
    out = enhance.stroke(rgb)
    assert out.mode == "L"
    assert list(out.tobytes()) == list(enhance.stroke(rgb.convert("L")).tobytes())
    assert out.getpixel((100, 60)) < 195


def test_the_cli_offers_every_mode_the_module_has(tmp_path, capsys):
    """El CLI listaba los modos a mano: un modo nuevo era "invalid choice" desde la linea de ordenes."""
    _page_with_a_spent_hand(tmp_path)
    for mode in enhance.MODES:
        assert cli.main(["enhance", "--folder", str(tmp_path), "--mode", mode]) == 0
    capsys.readouterr()


def test_debleed_takes_the_other_face_and_leaves_the_hand(tmp_path):
    with Image.open(_page_with_bleed_and_faint_act(tmp_path)) as im:
        page = im.convert("L")
    out = enhance.debleed(page)
    assert out.getpixel((160, 105)) == 230  # el sangrado es papel otra vez
    assert out.getpixel((30, 35)) == 40     # la mano oscura sigue
    assert out.getpixel((30, 155)) == 195   # y el acta floja no se borra


def test_debleed_is_written_as_one_copy_and_named(tmp_path, capsys):
    _page_with_bleed_and_faint_act(tmp_path)
    args = type("A", (), {"folder": str(tmp_path), "mode": "debleed", "out": None, "apply": True, "json": True})()
    assert enhance.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["out"] == "0001_debleed.png"
    assert (tmp_path / "enhanced" / "0001_debleed.png").exists()


def test_debleed_reads_a_colour_page_as_grey(tmp_path):
    """Una imagen en color no tiene un nivel de papel: se pasa a gris y se corta ahi, o no haria nada."""
    rgb = Image.new("RGB", (200, 120), (230, 230, 230))
    ImageDraw.Draw(rgb).rectangle([150, 60, 180, 70], fill=(215, 215, 215))
    out = enhance.debleed(rgb)
    assert out.mode == "L"
    assert list(out.tobytes()) == list(enhance.debleed(rgb.convert("L")).tobytes())
    assert out.getpixel((160, 65)) == 230  # el sangrado es papel


def test_the_cli_offers_every_mode_the_module_has(tmp_path, capsys):
    """El CLI listaba los modos a mano: un modo nuevo era "invalid choice" desde la linea de ordenes."""
    _page_with_bleed_and_faint_act(tmp_path)
    for mode in enhance.MODES:
        assert cli.main(["enhance", "--folder", str(tmp_path), "--mode", mode]) == 0
    capsys.readouterr()


def test_a_file_that_is_not_an_image_is_refused_and_the_folder_goes_on(tmp_path, capsys):
    """Un fichero vacio o de otro tipo no tumba la carpeta: se niega por su nombre y se sigue."""
    good = _page(tmp_path, "0001.png")
    (tmp_path / "empty.png").write_bytes(b"")
    (tmp_path / "notes.png").write_text("esto no es una imagen", encoding="utf8")
    code = cli.main(["enhance", "--folder", str(tmp_path), "--mode", "normalise"])
    out, err = capsys.readouterr()
    assert code == 0
    assert "2 unreadable, left out: empty.png, notes.png" in err
    assert "0001.png" in out  # la pagina buena se mide


def _page_under_a_shadow(tmp_path, name="0001.png"):
    """Una pagina de texto con ruido y la mitad de abajo en sombra: el caso de la foto o del microfilm."""
    import random
    random.seed(7)
    im = Image.new("L", (600, 800), 240)
    d = ImageDraw.Draw(im)
    for i in range(20):
        y = 30 + i * 38
        for x in range(40, 560, 7):
            d.line([(x, y), (x, y + 14)], fill=40)
    im = im.filter(ImageFilter.GaussianBlur(0.8))
    px = im.load()
    for _ in range(20000):
        x, y = random.randrange(600), random.randrange(800)
        px[x, y] = max(0, min(255, px[x, y] + random.randint(-12, 12)))
    dark = im.point(lambda v: int(v * 0.45))
    im.paste(dark.crop((0, 400, 600, 800)), (0, 400))
    path = tmp_path / name
    im.save(path)
    return path


def _page_in_shadow(tmp_path, name="0001.png", shadow=0.75):
    """Una pagina con la luz cayendo de arriba abajo: la mitad de abajo, papel y tinta los dos oscurecidos."""
    im = Image.new("L", (400, 560), 240)
    d = ImageDraw.Draw(im)
    for i in range(14):
        d.rectangle([40, 30 + i * 36, 360, 38 + i * 36], fill=80)
    px = im.load()
    for y in range(im.height):
        factor = 1.0 - shadow * (y / im.height)
        for x in range(im.width):
            px[x, y] = int(px[x, y] * factor)
    path = tmp_path / name
    im.save(path)
    return path


def test_clahe_brings_up_the_shadowed_part_of_a_page(tmp_path):
    """Cada tesela se estira con sus propios niveles: la mitad en sombra sube y la que ya se leia no se estropea."""
    path = _page_under_a_shadow(tmp_path)
    with Image.open(path) as im:
        page = im.convert("L")
    out = enhance.clahe(page)
    assert out.size == page.size and out.mode == "L"
    assert enhance.tile_contrast(out) >= enhance.tile_contrast(page) + enhance.CLAHE_MARGIN
    shadow_before = enhance.contrast(page.crop((0, 400, 600, 800)))
    shadow_after = enhance.contrast(out.crop((0, 400, 600, 800)))
    assert shadow_after >= shadow_before + 0.03


def test_clahe_leaves_a_page_that_is_already_even_alone(tmp_path, capsys):
    _page(tmp_path, "0001.png", ink=10, paper=250)  # sin sombra: nada que igualar
    args = type("A", (), {"folder": str(tmp_path), "mode": "clahe", "out": None, "apply": True, "json": True})()
    assert enhance.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["kept"] == "no"


def test_clahe_can_be_asked_for_through_the_parser(tmp_path, capsys):
    """El modo tiene que estar en MODES: una prueba que construye el Namespace a mano no ve el parser."""
    _page(tmp_path, "0001.png", ink=10, paper=250)
    assert "clahe" in enhance.MODES
    assert cli.main(["enhance", "--folder", str(tmp_path), "--mode", "clahe", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["measure"] == "tile contrast"


def test_the_lut_of_a_tile_is_monotone_and_spans_the_range():
    """Un nivel mas oscuro no puede salir mas claro, y el extremo bajo sigue siendo el extremo bajo."""
    lut = enhance._clahe_lut([0] * 100 + [900] * 40 + [0] * 116, enhance.CLAHE_CLIP)
    assert len(lut) == 256
    assert all(lut[i] <= lut[i + 1] for i in range(255))
    assert lut[0] <= 2 and lut[255] >= 250


def test_an_enlargement_needs_the_catalogue_to_have_nothing_bigger(tmp_path, capsys):
    """Ampliar una pagina que existe mas grande inventa detalle: se niega y dice por que."""
    folder = _page(tmp_path, ink=30, paper=240).parent
    assert cli.main(["enhance", "--folder", str(folder), "--upscale"]) == 2
    err = capsys.readouterr().err
    assert "--nothing-bigger" in err and "no larger copy" in err
    assert not (folder / "enhanced").exists()


def test_the_enlargement_says_it_is_interpolation_and_doubles_the_page(tmp_path, capsys):
    folder = _page(tmp_path, ink=30, paper=240).parent
    assert cli.main(["enhance", "--folder", str(folder), "--upscale", "--nothing-bigger", "--json"]) == 0
    row = json.loads(capsys.readouterr().out)[0]
    assert row["factor"] == "2" and "interpolated 2x" in row["why"] and row["out"] == ""
    assert cli.main(["enhance", "--folder", str(folder), "--upscale", "--nothing-bigger", "--apply"]) == 0
    out = folder / "enhanced" / row["file"].replace(".png", "_upscaled2x.png")
    assert out.is_file()
    with Image.open(folder / row["file"]) as before, Image.open(out) as after:
        assert (after.width, after.height) == (before.width * 2, before.height * 2)


def test_the_enlargement_keeps_the_strokes_where_they_were():
    page = Image.new("L", (60, 80), 240)
    ImageDraw.Draw(page).rectangle([10, 10, 50, 20], fill=30)
    big = enhance.upscaled(page)
    assert big.size == (120, 160)
    assert big.getpixel((60, 40)) < 120 and big.getpixel((5, 5)) > 200


def test_the_local_cut_keeps_the_strokes_a_global_cut_loses(tmp_path, capsys):
    """El corte local conserva los trazos de la mitad en sombra, donde un unico corte global la deja en negro."""
    folder = _page_in_shadow(tmp_path).parent
    with Image.open(folder / "0001.png") as page:
        measured = page.convert("L")
    assert enhance.stroke_quarters(enhance.otsu(measured)) < 1.0
    assert enhance.stroke_quarters(enhance.sauvola(measured)) == 1.0
    assert cli.main(["enhance", "--folder", str(folder), "--mode", "sauvola", "--json"]) == 0
    row = json.loads(capsys.readouterr().out)[0]
    assert row["measure"] == "strokes" and row["kept"] == "yes"
    assert float(row["after"]) > float(row["before"])
    assert cli.main(["enhance", "--folder", str(folder), "--mode", "sauvola", "--apply"]) == 0
    assert (folder / "enhanced" / "0001_sauvola.png").is_file()


def test_an_even_page_is_left_alone_by_the_local_cut(tmp_path, capsys):
    folder = _page(tmp_path, ink=80, paper=240).parent
    assert cli.main(["enhance", "--folder", str(folder), "--mode", "sauvola", "--json"]) == 0
    row = json.loads(capsys.readouterr().out)[0]
    assert row["kept"] == "no" and float(row["before"]) == float(row["after"]) == 1.0


def test_the_global_cut_sits_between_the_ink_and_the_paper():
    page = Image.new("L", (60, 60), 240)
    ImageDraw.Draw(page).rectangle([0, 0, 29, 59], fill=40)
    cut = enhance.otsu_cut(page)
    assert 40 <= cut < 240
    assert page.point(lambda v: 0 if v <= cut else 255).getpixel((5, 5)) == 0
    assert page.point(lambda v: 0 if v <= cut else 255).getpixel((50, 5)) == 255


def test_two_clean_ups_are_compared_and_the_one_with_more_contrast_is_kept(tmp_path, capsys):
    """Se prueban dos limpiezas y se guarda la que da mas contraste, con una sola copia escrita."""
    folder = _page(tmp_path, ink=160, paper=210).parent
    assert cli.main(["enhance", "--folder", str(folder), "--mode", "normalise",
                     "--compare", "stretch", "--json"]) == 0
    row = json.loads(capsys.readouterr().out)[0]
    assert row["chosen"] == "stretch" and row["out"] == "0001_stretch.png"
    assert float(row["after"]) > float(row["before"])
    assert cli.main(["enhance", "--folder", str(folder), "--mode", "normalise",
                     "--compare", "stretch", "--apply"]) == 0
    assert sorted(p.name for p in (folder / "enhanced").iterdir()) == ["0001_stretch.png"]


def test_the_chosen_clean_up_is_a_column_of_its_own(tmp_path, capsys):
    folder = _page(tmp_path, ink=160, paper=210).parent
    assert cli.main(["enhance", "--folder", str(folder), "--mode", "normalise", "--compare", "stretch"]) == 0
    out = capsys.readouterr()
    assert out.out.splitlines()[0].endswith("chosen") and "the better of normalise and stretch" in out.err


def test_a_clean_up_that_burns_the_strokes_is_not_chosen(tmp_path, monkeypatch):
    """Una limpieza que deja medio folio en negro mide el contraste mas alto y aun asi pierde frente a una mas suave."""
    page = Image.open(_page(tmp_path, ink=160, paper=210)).convert("L")
    burned = Image.new("L", page.size, 255)
    ImageDraw.Draw(burned).rectangle([0, 0, page.width, page.height // 2], fill=0)  # contraste 1.00, tinta fuera de rango
    gentle = Image.new("L", page.size, 200)
    for i in range(10):
        ImageDraw.Draw(gentle).rectangle([30, 30 + i * 36, 270, 38 + i * 36], fill=80)  # contraste 0.47, trazos
    real = enhance.clean
    def fake(im, mode, preset=None):
        return burned if mode == "normalise" else gentle

    monkeypatch.setattr(enhance, "clean", fake)
    assert enhance.contrast(burned) > enhance.contrast(gentle)
    chosen, before, after = enhance.better_of(page, "normalise", "stretch")
    assert chosen == "stretch" and after == enhance.contrast(gentle)
    assert not enhance.ink_kept(page, burned)
    assert enhance.ink_kept(page, gentle) and enhance.ink_kept(page, real(page, "stretch"))
    assert not enhance.ink_kept(page, Image.new("L", page.size, 255))  # los trazos borrados tampoco valen
