"""straighten --dewarp: the curvature of an open book, on invented pages, offline."""
import random

import pytest

from gwt_fetch import straighten

Image = pytest.importorskip("PIL.Image")


def page(size=(240, 300), seed=3):
    """Una pagina de lineas irregulares: como las lineas no se repiten cada tantos pixeles, un desplazamiento
    no se puede confundir con un periodo entero."""
    from PIL import ImageDraw
    random.seed(seed)
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    y = 8
    while y < size[1] - 8:
        x = 8
        while x < size[0] - 8:
            width = random.randint(6, 22)
            if random.random() > 0.2:
                d.line([(x, y), (min(size[0] - 8, x + width), y)], fill=(20, 20, 20), width=2)
            x += width + random.randint(3, 8)
        y += random.randint(11, 17)
    return im


def curve(im, depth=14):
    """La pagina como la enseña un libro abierto: cada columna hundida hacia el pliegue, en parabola."""
    out = Image.new("RGB", im.size, "white")
    middle = im.width / 2
    for x in range(im.width):
        sunk = round(depth * (1 - ((x - middle) / middle) ** 2))
        out.paste(im.crop((x, 0, x + 1, im.height)), (x, sunk))
    return out


def crispness(im):
    """Cuanto se recortan las lineas: la diferencia entre la fila con mas tinta y la media. Una pagina curvada
    reparte cada linea entre varias filas y la cifra baja."""
    grey = im.convert("L")
    data = grey.load()
    rows = [sum(255 - data[x, y] for x in range(0, grey.width, 2)) for y in range(grey.height)]
    return max(rows) - sum(rows) / len(rows)


def test_a_straight_page_is_left_alone():
    im = page()
    assert straighten.column_shifts(im.convert("L")) == [0] * im.width
    out, shifts = straighten.dewarp(im)
    assert shifts == [0] * im.width
    assert out is im  # no se copia ni se remuestrea: una pagina recta es la misma pagina


def test_the_fold_curvature_is_measured_and_taken_out():
    curved = curve(page())
    shifts = straighten.column_shifts(curved.convert("L"))
    assert max(abs(s) for s in shifts) >= 4  # el centro se hundio de verdad
    assert abs(shifts[0]) <= 6 and abs(shifts[-1]) <= 6  # los bordes, mucho menos que el centro
    out, _ = straighten.dewarp(curved)
    assert out.size == curved.size
    assert crispness(out) > crispness(curved) * 1.8


def test_the_run_says_which_views_had_a_curved_fold(tmp_path, capsys):
    import json
    from gwt_fetch import cli
    curve(page()).save(tmp_path / "0001.jpg")
    page(seed=5).save(tmp_path / "0002.jpg")
    assert cli.main(["straighten", "--folder", str(tmp_path), "--dewarp", "--no-deskew", "--json"]) == 0
    seen = capsys.readouterr()
    rows = json.loads(seen.out)
    assert int(rows[0]["dewarp"]) >= 4
    assert rows[1]["dewarp"] == "0"
    assert "1 with a curved fold" in seen.err


def test_the_curve_is_chosen_smooth_even_when_the_rows_repeat():
    """Con lineas cada 12 px un salto de un periodo puntua casi igual que ninguno: el pliegue se elige entero, no a saltos."""
    from PIL import ImageDraw
    im = Image.new("RGB", (240, 300), "white")
    d = ImageDraw.Draw(im)
    for y in range(8, 292, 12):
        d.line([(10, y), (230, y)], fill=(20, 20, 20), width=2)
    shifts = straighten.column_shifts(curve(im).convert("L"))
    middle = shifts[120]
    assert middle >= 4
    assert all(abs(s) <= middle + 6 for s in shifts)  # ningun banda salta un periodo entero
