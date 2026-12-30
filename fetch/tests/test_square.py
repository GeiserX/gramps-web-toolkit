"""gwt-fetch square: a photo of a page squared back to the page, on invented images, offline."""
import pytest

from gwt_fetch import cli, straighten

Image = pytest.importorskip("PIL.Image")


def page(size=(200, 300)):
    from PIL import ImageDraw
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for y in range(12, size[1] - 8, 24):
        d.line([(10, y), (size[0] - 10, y)], fill=(20, 20, 20), width=3)
    d.rectangle([6, 6, size[0] - 7, size[1] - 7], outline=(90, 90, 90), width=2)
    return im


def homography(source, target):
    """Los ocho coeficientes que llevan cada esquina de `source` a su esquina de `target`."""
    rows, values = [], []
    for (x, y), (u, v) in zip(source, target):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); values.append(u)
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y]); values.append(v)
    size = 8
    for col in range(size):  # Gauss, sin pivote: la matriz de una homografia de cuatro puntos no es singular
        pivot = max(range(col, size), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        values[col], values[pivot] = values[pivot], values[col]
        for r in range(size):
            if r == col:
                continue
            factor = rows[r][col] / rows[col][col]
            rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col])]
            values[r] -= factor * values[col]
    return [values[i] / rows[i][i] for i in range(size)]


def photo_of(im, size, corners):
    """La pagina fotografiada de lado: cada esquina de la pagina cae en su esquina del encuadre."""
    # PERSPECTIVE lleva cada pixel del encuadre a su sitio en la pagina, asi que la homografia va al reves
    page_corners = [(0, 0), (im.width, 0), (im.width, im.height), (0, im.height)]
    coeffs = homography(corners, page_corners)
    return im.transform(size, Image.PERSPECTIVE, coeffs, Image.BICUBIC)


def difference(a, b):
    from PIL import ImageChops, ImageStat
    return ImageStat.Stat(ImageChops.difference(a.convert("L"), b.convert("L"))).mean[0]


def test_a_photo_of_a_page_comes_back_as_the_page(tmp_path):
    flat = page()
    corners = [(40, 30), (300, 60), (280, 400), (20, 380)]
    photo = photo_of(flat, (320, 430), corners)
    photo.save(tmp_path / "foto.png")
    assert cli.main(["square", str(tmp_path / "foto.png"), "--corners",
                     ",".join(f"{x},{y}" for x, y in corners), "--out", str(tmp_path / "pag.png")]) == 0
    with Image.open(tmp_path / "pag.png") as got:
        # la foto es mas grande que la pagina, asi que el rectangulo tambien: lo que importa es que la pagina vuelva
        assert got.width > 240 and got.height > 320
        assert difference(got.resize(flat.size, Image.LANCZOS), flat) < 25


def test_the_corners_are_checked_before_anything_is_written(tmp_path):
    page().save(tmp_path / "foto.png")
    with pytest.raises(SystemExit, match="wants x,y four times"):
        cli.main(["square", str(tmp_path / "foto.png"), "--corners", "1,2,3", "--out", str(tmp_path / "p.png")])
    with pytest.raises(SystemExit, match="outside the 200x300 photo"):
        cli.main(["square", str(tmp_path / "foto.png"), "--corners", "0,0,400,0,400,300,0,300",
                  "--out", str(tmp_path / "p.png")])
    with pytest.raises(SystemExit, match="do not go round the page in one direction"):
        cli.main(["square", str(tmp_path / "foto.png"), "--corners", "10,10,190,10,10,290,190,290",
                  "--out", str(tmp_path / "p.png")])
    assert not (tmp_path / "p.png").exists()


def test_an_existing_file_is_not_overwritten(tmp_path):
    page().save(tmp_path / "foto.png")
    (tmp_path / "p.png").write_bytes(b"aqui estaba")
    with pytest.raises(SystemExit, match="exists; not overwritten"):
        cli.main(["square", str(tmp_path / "foto.png"), "--corners", "5,5,195,5,195,295,5,295",
                  "--out", str(tmp_path / "p.png")])


def test_the_rectangle_is_as_big_as_the_corners_are_apart():
    assert straighten.quad_size([(0, 0), (100, 0), (100, 200), (0, 200)]) == (100, 200)
    # la media de los lados opuestos: 120 y 100 de ancho, 200 y 201 de alto
    assert straighten.quad_size([(0, 0), (120, 0), (100, 200), (0, 200)]) == (110, 200)
