"""Assemble reading montages: several page strips in one grid image, so one vision read
covers several register pages.

The assembly math (which image goes in which cell, at what size) is Pillow-free and
unit-tested; the pixel work imports Pillow lazily, like gwt-fetch crop.

The default two-by-two grid fits four strips on a 2600 by 2500 pixel sheet.
"""
from __future__ import annotations

from pathlib import Path

DEFAULT_CELL = (1300, 1250)  # 2x2 gives ~2600x2500


def grid_cells(count: int, cols: int, rows: int) -> list[list[int]]:
    """Split `count` images into grids of cols x rows cells, in order; the last grid runs short.

    Each grid is the indexes of its images, row by row from the top left: nine strips at
    2x2 read as pages 1-4, 5-8, then 9 alone.
    """
    if cols < 1 or rows < 1:
        raise ValueError("cols and rows must be at least 1")
    if count < 1:
        raise ValueError("at least one image")
    per = cols * rows
    return [list(range(start, min(start + per, count))) for start in range(0, count, per)]


def fit_cell(src_w: int, src_h: int, cell_w: int, cell_h: int) -> tuple[int, int]:
    """The largest size that fits the cell and keeps the aspect; never upscales past 2x."""
    if min(src_w, src_h, cell_w, cell_h) < 1:
        raise ValueError("source size must be positive")
    scale = min(cell_w / src_w, cell_h / src_h, 2.0)
    return (max(1, round(src_w * scale)), max(1, round(src_h * scale)))


def montage(images: list, out_stem: str, cols: int = 2, rows: int = 2,
            cell: tuple[int, int] = DEFAULT_CELL, autocontrast: bool = True) -> list[Path]:
    """Write <out_stem>-1.png, -2.png, ... with the images gridded, never over an existing file.

    `images` is a list of paths or PIL Images, in reading order. Each cell is contrast-
    stretched on its own (a faint margin darkens its neighbours' stretch otherwise) and
    centred in its cell; empty cells of a short last grid stay white.
    """
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise SystemExit("gwt-vueread montage needs Pillow: pip install Pillow")
    imgs = list(images)
    grids = grid_cells(len(imgs), cols, rows)
    if min(cell) < 1:
        raise ValueError("cell dimensions must be positive")
    outputs = [Path(f"{out_stem}-{n}.png") for n in range(1, len(grids) + 1)]
    for out in outputs:
        if out.exists():
            raise FileExistsError(f"{out} exists; not overwriting")
    for out, group in zip(outputs, grids):
        opened = []
        try:
            sheet = Image.new("RGB", (cols * cell[0], rows * cell[1]), "white")
            for pos, idx in enumerate(group):
                image = imgs[idx]
                if not hasattr(image, "convert"):
                    image = Image.open(image)
                    opened.append(image)
                piece = image.convert("L")
                if autocontrast:
                    piece = ImageOps.autocontrast(piece)
                w, h = fit_cell(piece.width, piece.height, *cell)
                piece = piece.resize((w, h))
                x = (pos % cols) * cell[0] + (cell[0] - w) // 2
                y = (pos // cols) * cell[1] + (cell[1] - h) // 2
                sheet.paste(piece, (x, y))
            with out.open("xb") as fh:
                sheet.save(fh, format="PNG")
        finally:
            for im in opened:
                im.close()
    return outputs
