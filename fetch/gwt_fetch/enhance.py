"""enhance: bring faded ink back without inventing it, and say when there is nothing to bring back.

A page can be hard to read for reasons that are not the hand: paper that has yellowed, a photograph taken through a
guard, ink that has gone grey. Three clean-ups answer that, and each one is measured before it is kept:

- `normalise` divides the page by a blurred copy of itself, which takes the paper's tone out and leaves the strokes.
- `stretch` spreads the grey levels between the page's own ink and paper, which is what a faded entry needs.
- `threshold` keeps only the ink, with a local mean as the cut, so a shadow across the page does not swallow half
  of it.
- `despeckle` takes the grain and the specks of a microfilm without eating a stroke one pixel wide.

The measure is the same one `quality` uses: paper minus ink over the full grey range, taken on a copy no larger
than `quality`'s own `MAX_SIDE`, so the numbers compare with a `quality` run. A clean-up is kept only when it raises
that number by a margin, on a page that was not readable to begin with, and when it does not the page is left as it
was and the run says "nothing to bring back": a filter that changes a page without making it more readable is a
page that has to be read again. `despeckle` is judged on its own measure, the share of the ink that is grain,
because taking a speck out does not move a percentile and the contrast would say nothing about it.

The copy that is written is the page at the size it was saved in: the measure may be taken on a smaller copy, but the
clean-up is applied to all the pixels there are. A "cleaner" copy at 900 px would lose 77% of a 2000x1400 scan's
pixels and could read worse than the page it replaced.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

COLUMNS = ["file", "measure", "before", "after", "kept", "out"]
CONTRAST_MODES = ("normalise", "stretch", "threshold", "showthrough", "stroke", "debleed")
UPSCALE = 2  # the factor a page is enlarged by when the catalogue has nothing bigger to give
UPSCALE_COLUMNS = ["file", "from", "to", "factor", "out", "why"]
MODES = CONTRAST_MODES + ("despeckle", "sauvola", "clahe")  # every mode the CLI offers, from this one list
BLUR = 9  # the radius of the copy a page is divided by: wider than a stroke, narrower than a shadow
K = 0.2  # how far below the local mean a pixel has to be to count as ink
MARGIN = 0.05  # how much the contrast has to gain before a clean-up is kept: less than this is noise, not reading
READABLE = 0.55  # a page above this paper-to-ink distance is read as it is: cleaning it changes pixels for nothing
CLAHE_TILES = 4  # the page is cut into this many tiles across and down, and each one gets its own levels
CLAHE_CLIP = 2.0  # how far one tile's histogram may stand above its flat share before it is cut back
CLAHE_MARGIN = 0.02  # how much the median tile contrast has to gain before a local stretch is kept
TWO_INK = 60  # the 3x3 mean (255/9 per pixel of ink) below which a pixel has fewer than two ink neighbours
GRAIN = 0.02  # share of the ink that has to be grain before a despeckle has anything to take
GRAIN_LEFT = 0.5  # a despeckle is kept when at most this share of that grain is left
COMPARE_COLUMNS = ["chosen"]  # what `--compare` adds to a row: which of the two clean-ups was kept
INK_KEPT = (0.5, 2.0)  # the share of ink a clean-up may take the page to, against the page's own share
PARAMETERS = {  # what a preset may set: the numbers a series learns from the pages that read well there
    "blur": (1, 51), "k": (0.01, 1.0), "margin": (0.0, 1.0), "readable": (0.0, 1.0)}


def read_presets(path: Path) -> dict:
    """The named presets a data file holds, checked before a single page is measured.

    A preset is data, not code: a series that reads well with a wider blur or a gentler cut repeats it by naming
    the file and the preset instead of editing the tool. Everything a preset cannot set is refused by name, so a
    typo is a refusal and not a silent default."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"no such preset file: {path}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not JSON: {exc}")
    if not isinstance(data, dict) or not data:
        raise ValueError(f"{path} holds no presets: want an object of name to parameters")
    out = {}
    for name, params in data.items():
        if not isinstance(params, dict):
            raise ValueError(f"{path}: preset {name!r} is not an object of parameters")
        unknown = sorted(set(params) - set(PARAMETERS))
        if unknown:
            raise ValueError(f"{path}: preset {name!r} sets {', '.join(unknown)}; "
                             f"a preset may set {', '.join(sorted(PARAMETERS))}")
        for key, value in params.items():
            low, high = PARAMETERS[key]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not low <= value <= high:
                raise ValueError(f"{path}: preset {name!r} sets {key} to {value!r}; want a number between "
                                 f"{low:g} and {high:g}")
        out[name] = dict(params)
    return out


def choose_preset(presets: dict, name: str | None) -> dict:
    """The preset asked for by name, or the only one there is: an ambiguous file is refused, not guessed."""
    if name is None:
        if len(presets) == 1:
            return next(iter(presets.values()))
        raise ValueError(f"the preset file holds {len(presets)} presets ({', '.join(sorted(presets))}): "
                         f"name one with --preset-name")
    if name not in presets:
        raise ValueError(f"no preset named {name!r}: the file holds {', '.join(sorted(presets))}")
    return presets[name]
FAINT_MIN = 4  # grey levels below the paper a mark needs to count as ink at all
FAINT_LIMIT = 60  # the faint band: ink lighter than this is what a show-through copy is about
FAINT_GAIN = 8  # grey levels the faint band has to deepen before a show-through copy is kept
STROKE_GAIN = 2.0  # how far a faint stroke is pushed away from the paper when its neighbours run with it
STROKE_MIN = 4  # grey levels below the paper a mark needs to count as ink at all
STROKE_LIMIT = 60  # only ink this faint is pushed: a stroke that already reads dark is left alone
BLEED = 25  # grey levels below the paper that a mark has to pass to be a hand and not the other face
BLEED_SHARE = 0.005  # share of the page that has to be bleed before there is anything to take away


def median(values: list[float]) -> float:
    """The middle value, or the mean of the two middle ones."""
    ordered = sorted(values)
    if not ordered:
        return 0.0
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def _load(p: Path):
    """The page in grey, at the size it was saved in: the clean-up is applied to all of it."""
    from PIL import Image
    with Image.open(p) as im:
        return im.convert("L").copy()


def _measure_copy(im):
    """A copy no larger than `quality` reads, so a page's number does not depend on how big the scan is."""
    from .quality import MAX_SIDE
    if max(im.size) <= MAX_SIDE:
        return im
    out = im.copy()
    out.thumbnail((MAX_SIDE, MAX_SIDE))
    return out


def normalise(im, blur: int = BLUR):
    """The page divided by a blurred copy of itself: the paper's tone goes, the strokes stay."""
    from PIL import ImageChops, ImageFilter
    background = im.filter(ImageFilter.BoxBlur(blur))
    # 255 where the page is as bright as its background, less where the ink is darker
    return ImageChops.difference(im, background).point(lambda v: 255 - min(255, v * 3))


def _percentile(im, share: float) -> int:
    """The grey level below which this share of the page sits, taken from the page's own histogram."""
    hist = im.histogram()
    total = sum(hist) or 1
    target, seen = share * total, 0
    for level, count in enumerate(hist):
        seen += count
        if seen >= target:
            return level
    return 255


def ink_cut(im) -> int:
    """The grey level that separates ink from paper: halfway between the page's own 5th and 95th percentile.

    One black speck or one white scratch does not decide it, and a page photographed through a guard keeps its
    own paper level instead of a fixed cut."""
    return (_percentile(im, 0.05) + _percentile(im, 0.95)) // 2


def _speck_masks(im):
    """The page's ink, and the pixels of it that are grain.

    A pixel of ink with fewer than two ink neighbours is grain, unless it touches the rest of a stroke: that is
    how a stroke ends, and a one-pixel stroke is made of nothing else."""
    from PIL import Image, ImageChops, ImageFilter
    cut = ink_cut(im)
    ink = im.point(lambda v: 255 if v < cut else 0)
    if not ink.histogram()[255]:
        return ink, Image.new("L", im.size, 0)
    neighbours = ink.filter(ImageFilter.BoxBlur(1))  # 255/9 per pixel of ink in the 3x3 window
    thin = ImageChops.multiply(ink, neighbours.point(lambda v: 255 if v < TWO_INK else 0))
    solid = ImageChops.subtract(ink, thin)  # the part of the ink that has neighbours of its own
    near_solid = solid.filter(ImageFilter.BoxBlur(1)).point(lambda v: 255 if v else 0)
    return ink, ImageChops.multiply(thin, ImageChops.invert(near_solid))


def grain(im) -> float:
    """The share of the page's ink that is grain, 0..1: what a despeckle has to take."""
    ink, remove = _speck_masks(im)
    total = ink.histogram()[255]
    if not total:
        return 0.0
    return round(remove.histogram()[255] / total, 4)


def despeckle(im):
    """Grain and specks go and a one-pixel stroke stays, its ends included."""
    from PIL import Image
    _ink, remove = _speck_masks(im)
    if not remove.histogram()[255]:
        return im
    level = _percentile(im, 0.95)  # the page's own paper, not white: a clean page does not gain bright dots
    return Image.composite(im.point(lambda _v: level), im, remove)


def stretch(im):
    """The grey levels spread between the page's own ink and paper."""
    low, high = _percentile(im, 0.02), _percentile(im, 0.98)
    if high <= low:
        return im
    scale = 255 / (high - low)
    return im.point(lambda v: max(0, min(255, int((v - low) * scale))))


def faint_depth(im) -> float:
    """How far the page's faint ink sits below its paper, in grey levels.

    Only the faint band is looked at, between FAINT_MIN and FAINT_LIMIT grey levels below the paper, and the answer
    is the depth of the deepest tenth of it: a page whose own hand is dark has almost nothing in that band, so its
    copy is not kept for widening something it does not have, and a page that is nothing but show-through widens
    exactly there. A page with no faint ink at all answers 0.0."""
    paper = _percentile(im, 0.95)
    low, high = max(0, paper - FAINT_LIMIT), min(255, paper - FAINT_MIN)
    hist = im.histogram()
    total = sum(hist[low:high + 1])
    if not total:
        return 0.0
    target, seen = max(1, total // 10), 0
    for level in range(low, high + 1):
        seen += hist[level]
        if seen >= target:
            return round(paper - level, 1)
    return 0.0


def showthrough(im):
    """The page seen from the other side: mirrored, then the paper's tone divided out.

    Ink on the back of a sheet shows through the front as a faint mirror image of itself, so mirroring the view
    puts that writing back the right way round, and dividing out the paper leaves the strokes that came through.
    The copy is a hint of what the other face may say, never an act read: the front's own writing is mirrored with
    it, and a stroke that came through is thinner and greyer than the hand that wrote it."""
    from PIL import Image
    return normalise(im.transpose(Image.FLIP_LEFT_RIGHT))


def _clahe_lut(hist: list[int], clip: float) -> list[int]:
    """One tile's grey levels spread over the full range, with the tallest bins cut back first.

    A tile of plain paper has one huge bin, and mapping it straight would turn the whole tile white. The clip
    limit caps each bin at a small multiple of its flat share and hands the surplus back to every level, which is
    what keeps a shadow from being burned away instead of read."""
    total = sum(hist)
    if not total:
        return list(range(256))
    limit = max(1, int(clip * total / 256))
    surplus = sum(max(0, count - limit) for count in hist)
    share = surplus / 256
    out, running = [], 0.0
    for count in hist:
        running += min(count, limit) + share
        out.append(max(0, min(255, int(round(running * 255 / total)))))
    return out


def clahe(im, tiles: int = CLAHE_TILES, clip: float = CLAHE_CLIP):
    """Local contrast: each tile of the page gets its own levels, and neighbouring tiles are blended.

    A page photographed through a shadow, or a register whose ink fades from one edge to the other, has one part
    that reads and one that does not; stretching the page as a whole cannot fix that, because it moves both parts
    together. Each tile is spread over its own levels instead, and the sixteen results are combined with bilinear
    weights, which is what makes the seams disappear: at any pixel the weights add up to one."""
    from PIL import Image, ImageChops
    if im.mode != "L":
        im = im.convert("L")
    width, height = im.size
    out = Image.new("L", im.size, 0)
    for row in range(tiles):
        for column in range(tiles):
            box = (column * width // tiles, row * height // tiles,
                   (column + 1) * width // tiles, (row + 1) * height // tiles)
            lut = _clahe_lut(im.crop(box).histogram(), clip)
            weight = Image.new("L", (tiles, tiles), 0)
            weight.putpixel((column, row), 255)
            weight = weight.resize(im.size, Image.BILINEAR)  # the bilinear bump of this tile, full size
            out = ImageChops.add(out, ImageChops.multiply(im.point(lut), weight))
    return out


def tile_contrast(im, tiles: int = CLAHE_TILES) -> float:
    """The median ink contrast of the page's tiles: what a local stretch is judged on.

    A page photographed through a shadow reads badly in one part and well in another, and its whole-page percentiles
    hardly move when that part comes up. The tiles are the ones the mode works on, so the number follows it."""
    from .quality import contrast_of
    width, height = im.size
    values = []
    for row in range(tiles):
        for column in range(tiles):
            box = (column * width // tiles, row * height // tiles,
                   (column + 1) * width // tiles, (row + 1) * height // tiles)
            values.append(contrast_of(im.crop(box)))
    return round(median(values), 3)
SAUVOLA_WINDOW = 15  # the side of the square a pixel's mean and spread are taken over: wider than a stroke
SAUVOLA_K = 0.2  # how far below its own local mean a pixel has to sit, in units of the local spread
SAUVOLA_R = 128.0  # the spread of a grey page, which makes the spread term a share of the whole range
STROKE_QUARTER = (0.002, 0.45)  # ink share a quarter of a page carries when its strokes are still strokes


def _local_spread(im):
    """The local mean of the page and the local spread around it, both as 8-bit images.

    The spread is `sqrt(E[v^2] - E[v]^2)` taken over the same square as the mean. Squaring in 8 bits loses the top of
    the range, so the squares are kept divided by 255 and the root is taken back at the end: the arithmetic stays
    inside the range a grey image can hold and no pixel saturates."""
    from PIL import ImageChops, ImageFilter
    from math import sqrt
    radius = max(1, SAUVOLA_WINDOW // 2)
    mean = im.filter(ImageFilter.BoxBlur(radius))
    squared = im.point(lambda v: (v * v) // 255).filter(ImageFilter.BoxBlur(radius))
    variance = ImageChops.subtract(squared, mean.point(lambda v: (v * v) // 255))
    spread = variance.point(lambda v: min(255, int(16 * sqrt(v))))
    return mean, spread


def sauvola(im, k: float = SAUVOLA_K):
    """Keep the ink with a threshold that follows the page, so a shadow does not swallow half of it.

    One cut for the whole page fails on a page lit from one side: in the bright half the cut sits above the strokes,
    in the shadowed half below the paper, and that half comes out solid. Sauvola's cut is local, `mean * (1 + k *
    (spread / R - 1))`: on paper the spread is small and the cut sits just under the mean, and on a shadowed page the
    spread is large and the cut follows the tone down with it. So a quarter that a global cut turned into a black
    rectangle keeps its strokes."""
    from PIL import ImageChops
    im = im.convert("L")
    mean, spread = _local_spread(im)
    product = ImageChops.multiply(mean, spread)  # mean * spread, kept divided by 255
    cut = ImageChops.add(mean.point(lambda v: int(v * (1.0 - k))),
                         product.point(lambda v: min(255, int(v * 255.0 * k / SAUVOLA_R))))
    darker = ImageChops.subtract(cut, im)  # positive where the pixel sits below its own cut
    return darker.point(lambda v: 0 if v > 0 else 255)


def otsu_cut(im) -> int:
    """The one grey level that splits the page into ink and paper, chosen the way Otsu chooses it.

    Between every pair of neighbouring levels the cut is scored by how much of the page's spread it separates, and the
    level with the best score wins. It is the cut a reader makes by eye on a page lit evenly, and it is the cut that
    fails on a page lit from one side, which is what the local cut is for."""
    histogram = im.convert("L").histogram()
    total = sum(histogram)
    if not total:
        return 128
    sum_all = sum(level * count for level, count in enumerate(histogram))
    weight_back = 0
    sum_back = 0.0
    best, best_level = -1.0, 128
    for level, count in enumerate(histogram):
        weight_back += count
        if not weight_back:
            continue
        weight_front = total - weight_back
        if not weight_front:
            break
        sum_back += level * count
        mean_back = sum_back / weight_back
        mean_front = (sum_all - sum_back) / weight_front
        between = weight_back * weight_front * (mean_back - mean_front) ** 2
        if between > best:
            best, best_level = between, level
    return best_level


def otsu(im):
    """The page cut at one level for the whole of it: paper stays white, everything below the cut goes to ink."""
    cut = otsu_cut(im)
    return im.convert("L").point(lambda v: 0 if v <= cut else 255)


def stroke_quarters(im) -> float:
    """The share of a page's four quarters that still carry strokes, rather than paper or a solid block.

    A cut that loses a shadowed half does not lose contrast: the lost half goes black, which measures as the darkest
    ink there is. What it loses is the strokes, so a quarter counts only while its ink sits in the range a page of
    writing occupies."""
    width, height = im.size
    boxes = ((0, 0, width // 2, height // 2), (width // 2, 0, width, height // 2),
             (0, height // 2, width // 2, height), (width // 2, height // 2, width, height))
    from .quality import ink_share_of  # the same reading of "ink" a quality run uses, so the two agree
    shares = [ink_share_of(im.crop(box)) for box in boxes]
    return sum(1 for share in shares if STROKE_QUARTER[0] <= share <= STROKE_QUARTER[1]) / len(shares)


def threshold(im, blur: int = BLUR, k: float = K):
    """Only the ink, cut against a local mean so a shadow does not swallow half the page."""
    from PIL import ImageChops, ImageFilter
    cut = im.filter(ImageFilter.BoxBlur(blur)).point(lambda v: int(v * (1 - k)))
    ink = ImageChops.subtract(cut, im).point(lambda v: 255 if v else 0)
    return ImageChops.invert(ink)


def debleed(im):
    """The marks that came through the sheet are paper again, and the hand that wrote the page stays.

    Ink on the back shows through as a layer only a few grey levels below the paper, far lighter than any hand
    that wrote on the front. So everything within `BLEED` grey levels of the page's own paper is flattened to that
    paper and the rest is left exactly as it is: the paper is the page's, not white, and a faint act, which is
    darker than the bleed, survives the cut."""
    from PIL import Image
    if im.mode != "L":  # el corte de papel se hace en gris
        im = im.convert("L")  # una imagen en color no tiene un nivel de papel: se mide y se corta en gris
    paper = _percentile(im, 0.95)
    cut = paper - BLEED
    return im.point(lambda v: paper if v > cut else v)


def bleed_share(im) -> float:
    """The share of the page that sits between the paper and the cut: what came through the sheet, 0..1."""
    paper = _percentile(im, 0.95)
    cut = paper - BLEED
    marks = im.point(lambda v: 255 if cut < v < paper else 0)
    total = im.width * im.height
    return round(marks.histogram()[255] / total, 4) if total else 0.0


def _shift(im, dx: int, dy: int):
    """The page moved by a pixel or two, with the paper filling what comes in: no wrap-around from the far edge."""
    from PIL import Image
    out = Image.new("L", im.size, 255)
    out.paste(im, (dx, dy))
    return out


def stroke(im):
    """A faint stroke is pushed away from the paper, and a speck that has no stroke around it is left as it was.

    A hand that is running out leaves strokes a few grey levels above the paper, and they are hard to tell from
    grain. What separates them is direction: a stroke has neighbours in a line, grain has none. So each pixel is
    compared with its two neighbours along four directions, and only where one of those pairs is ink as well is the
    pixel's own distance to the paper doubled. Everything else, paper and grain included, is left exactly as it is."""
    from PIL import Image, ImageChops
    if im.mode != "L":  # el realce se mide en gris
        im = im.convert("L")  # una imagen en color no tiene un nivel de papel: se mide y se realza en gris
    paper = _percentile(im, 0.95)
    pairs = ((_shift(im, -1, 0), _shift(im, 1, 0)), (_shift(im, 0, -1), _shift(im, 0, 1)),
             (_shift(im, -1, -1), _shift(im, 1, 1)), (_shift(im, -1, 1), _shift(im, 1, -1)))
    run = ImageChops.darker(pairs[0][0], pairs[0][1])
    for first, second in pairs[1:]:
        run = ImageChops.darker(run, ImageChops.darker(first, second))
    inked = run.point(lambda v: 255 if v < paper - STROKE_MIN else 0)
    # solo la tinta tenue: lo que ya se lee oscuro no se toca, para no quemar los medios tonos
    faint = im.point(lambda v: 255 if paper - STROKE_LIMIT < v < paper - STROKE_MIN else 0)
    mask = ImageChops.multiply(inked, faint)
    strengthened = im.point(lambda v: max(0, int(paper - (paper - v) * STROKE_GAIN)))
    return Image.composite(strengthened, im, mask)


def faint_level(im) -> float:
    """The middle grey of the page's faint ink, 0..255: what a stroke enhancement is judged on.

    A page with no faint ink at all answers the paper level, so there is nothing to strengthen and the measure
    cannot claim a gain out of nothing."""
    paper = _percentile(im, 0.95)
    hist = im.histogram()
    low, high = paper - STROKE_LIMIT, paper - STROKE_MIN
    seen = total = 0
    for level in range(max(0, low), min(255, high) + 1):
        seen += hist[level] * level
        total += hist[level]
    return round(seen / total, 1) if total else float(paper)


def contrast(im) -> float:
    """Paper minus ink over the full grey range, from the page's own percentiles."""
    from .quality import contrast_of
    return contrast_of(im)


def clean(im, mode: str, preset: dict | None = None):
    """The clean-up of that name, with the numbers the run's preset gives it where it has them."""
    preset = preset or {}
    blur = int(preset.get("blur", BLUR))
    if mode == "normalise":
        return normalise(im, blur)
    if mode == "threshold":
        return threshold(im, blur, float(preset.get("k", K)))
    if mode == "stretch":
        return stretch(im)
    if mode == "showthrough":
        return showthrough(im)
    if mode == "stroke":
        return stroke(im)
    if mode == "debleed":
        return debleed(im)
    if mode == "sauvola":
        return sauvola(im, float(preset.get("k", SAUVOLA_K)))
    return despeckle(im)


def ink_kept(page, cleaned) -> bool:
    """Whether a clean-up left the page with a plausible amount of ink.

    A stretch that takes the top of the range turns a thin stroke into a solid bar, and one that takes the bottom
    turns the strokes to paper: both can raise the paper-to-ink distance while the page reads worse or stops reading.
    The share of the page that is ink says which happened, so the cleaned page is held to the page's own share
    within a factor of two either way."""
    from .quality import ink_share_of
    original = ink_share_of(page)
    if original <= 0:
        return True
    return INK_KEPT[0] * original <= ink_share_of(cleaned) <= INK_KEPT[1] * original


def better_of(page, first: str, second: str, preset: dict | None = None):
    """Which of two clean-ups to keep, with the contrast of the page before and after it.

    Two clean-ups can both raise the paper-to-ink distance and one of them can raise it by burning the strokes: a
    stretch that takes the top of the range turns a thin stroke into a solid bar, and its number goes up while the
    page reads worse. So the one with more contrast is kept only while it keeps at least as many of the page's
    quarters carrying strokes; when it does not, the other one is kept instead. A tie keeps the mode that was asked
    for first."""
    before = contrast(page)
    scores = {}
    for mode in (first, second):
        cleaned = clean(page, mode, preset)
        scores[mode] = (contrast(cleaned), ink_kept(page, cleaned))
    (contrast_one, kept_one), (contrast_two, kept_two) = scores[first], scores[second]
    chosen = first
    if kept_two and not kept_one:
        chosen = second
    elif kept_one and not kept_two:
        chosen = first
    elif contrast_two > contrast_one:
        chosen = second
    return chosen, before, scores[chosen][0]


def measure(im, mode: str) -> float:
    """What the mode is judged on: contrast for the three ink clean-ups, the share of grain for a despeckle."""
    return grain(im) if mode == "despeckle" else contrast(im)


def worth_writing(before: float, after: float, mode: str, margin: float = MARGIN,
                  readable: float = READABLE) -> bool:
    """Whether the clean-up is written: it has to measure better, by the mode's own measure."""
    if mode == "despeckle":
        return before >= GRAIN and after <= before * GRAIN_LEFT
    return before < readable and after >= before + margin


def upscaled(im, factor: int = UPSCALE):
    """The page enlarged, and nothing else: the pixels between the ones that were there are made up by the filter.

    This is worth doing only when the catalogue has no larger copy of the view, because an enlargement cannot add a
    stroke the download did not carry: it makes the existing strokes easier to look at and the page easier to read on
    a screen, and that is all. A page that exists larger is fetched larger instead."""
    from PIL import Image
    return im.resize((im.width * factor, im.height * factor), Image.LANCZOS)


def _out_of(args, folder: Path):
    """Where the copies go, or None when that would be the folder itself: a copy must never land on its original."""
    out_dir = Path(args.out) if args.out else folder / "enhanced"
    if out_dir.resolve() == folder.resolve():
        print("gwt-fetch enhance: --out is the folder itself: the copies would land on the originals",
              file=sys.stderr)
        return None
    return out_dir


def _run_upscale(args, folder: Path) -> int:
    """Enlarge the views of a folder, refusing to do it unless the caller says there is nothing bigger to fetch."""
    if not getattr(args, "nothing_bigger", False):
        print("gwt-fetch enhance: --upscale is for a view with nothing bigger to fetch: pass --nothing-bigger "
              "when the catalogue has no larger copy. Enlarging a page that exists larger invents detail a real "
              "download would have given.", file=sys.stderr)
        return 2
    from .viewmap import _files
    out_dir = _out_of(args, folder)
    if out_dir is None:
        return 1
    factor = int(getattr(args, "factor", UPSCALE))
    rows = []
    for p in _files(folder):
        page = _load(p)
        name = f"{p.stem}_upscaled{factor}x.png"
        rows.append({"file": p.name, "from": f"{page.width}x{page.height}",
                     "to": f"{page.width * factor}x{page.height * factor}", "factor": str(factor),
                     "out": name if args.apply else "",
                     "why": f"interpolated {factor}x: the catalogue has no larger copy, so the pixels between the "
                            f"ones saved here are the enlargement and not detail"})
        if args.apply:
            target = out_dir / name
            if target.exists():
                print(f"gwt-fetch enhance: {target} exists; nothing was written over it", file=sys.stderr)
                return 1
            out_dir.mkdir(parents=True, exist_ok=True)
            upscaled(page, factor).save(target)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    else:
        print("\t".join(UPSCALE_COLUMNS))
        for row in rows:
            print("\t".join(row[c] for c in UPSCALE_COLUMNS))
    print(f"gwt-fetch enhance: {len(rows)} views enlarged {factor}x by interpolation, nothing bigger exists; "
          f"{str(out_dir) if args.apply else 'dry run, nothing written'}", file=sys.stderr)
    return 0


def run(args, _client) -> int:
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"gwt-fetch enhance: not a folder: {folder}", file=sys.stderr)
        return 2
    preset = {}
    if getattr(args, "preset", None):
        try:
            preset = choose_preset(read_presets(Path(args.preset)), getattr(args, "preset_name", None))
        except ValueError as exc:
            print(f"gwt-fetch enhance: {exc}", file=sys.stderr)
            return 2
    margin = float(preset.get("margin", MARGIN))
    readable = float(preset.get("readable", READABLE))
    out_dir = _out_of(args, folder)
    if out_dir is None:
        return 1
    if getattr(args, "upscale", False):
        return _run_upscale(args, folder)
    from .viewmap import _files
    rows = []
    refused = []
    for p in _files(folder):
        try:
            page = _load(p)
        except OSError:  # un fichero que no es una imagen: se niega, no tumba la carpeta
            refused.append(p.name)
            continue
        measured = _measure_copy(page)
        chosen = args.mode
        compare = getattr(args, "compare", None)
        if compare and compare != args.mode:  # dos limpiezas, y se queda la que da mas contraste sin perder trazos
            chosen, before, after = better_of(measured, args.mode, compare, preset)
            keep = worth_writing(before, after, chosen, margin, readable)
        elif args.mode == "showthrough":
            # la medida se toma al tamano guardado: en una copia reducida la tinta tenue desaparece y el modo
            # no se guardaria justo en el caso para el que existe
            before = faint_depth(page)
            after = faint_depth(showthrough(page))
            keep = before > 0 and after >= before + FAINT_GAIN
        elif args.mode == "stroke":  # se juzga por lo que oscurece la tinta tenue, que el contraste no ve
            before = faint_level(measured)
            after = faint_level(stroke(measured))
            keep = before < _percentile(measured, 0.95) and after <= before - 4
        elif args.mode == "clahe":  # se juzga por el contraste por tesela: el de la pagina entera no se mueve
            before = tile_contrast(measured)
            after = tile_contrast(clahe(measured))
            keep = after >= before + CLAHE_MARGIN
        elif args.mode == "sauvola":  # se juzga por los cuartos que conservan trazos frente a un unico corte global
            before = stroke_quarters(otsu(measured))
            after = stroke_quarters(sauvola(measured))
            keep = after > before
        elif args.mode == "debleed":  # se juzga por lo que quita, no por el contraste: la pagina ya se leia
            before = bleed_share(measured)
            after = bleed_share(debleed(measured))
            keep = before >= BLEED_SHARE and after <= before / 2
        else:
            before = measure(measured, args.mode)
            after = measure(clean(measured, args.mode, preset), args.mode)
            keep = worth_writing(before, after, args.mode, margin, readable)
        name = f"{p.stem}_{chosen}.png"
        digits = (4 if chosen in ("despeckle", "debleed")
                  else 2 if chosen == "sauvola"
                  else 1 if chosen in ("showthrough", "stroke") else 3)
        rows.append({"file": p.name,
                     "measure": {"despeckle": "grain", "showthrough": "faint", "stroke": "faint",
                                 "debleed": "bleed", "clahe": "tile contrast",
                                 "sauvola": "strokes"}.get(chosen, "contrast"),
                     "before": f"{before:.{digits}f}", "after": f"{after:.{digits}f}",
                     "kept": "yes" if keep else "no", "out": name if keep else ""})
        if compare:
            rows[-1]["chosen"] = chosen
        if args.apply and keep:
            target = out_dir / name
            if target.exists():
                print(f"gwt-fetch enhance: {target} exists; nothing was written over it", file=sys.stderr)
                return 1
            out_dir.mkdir(parents=True, exist_ok=True)
            clean(page, chosen, preset).save(target)  # every pixel of the page, not the smaller copy it was measured on
    columns = COLUMNS + (COMPARE_COLUMNS if getattr(args, "compare", None) else [])
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    else:
        print("\t".join(columns))
        for row in rows:
            print("\t".join(row[c] for c in columns))
    written = sum(1 for row in rows if row["kept"] == "yes")
    by = (f"the better of {args.mode} and {getattr(args, 'compare', None)}"
          if getattr(args, "compare", None) else args.mode)
    print(f"gwt-fetch enhance: {len(rows)} views, {written} improved by {by}, "
          f"{len(rows) - written} left as they were (nothing to bring back); "
          f"{str(out_dir) if args.apply else 'dry run, nothing written'}", file=sys.stderr)
    if refused:
        print(f"gwt-fetch enhance: {len(refused)} unreadable, left out: {', '.join(refused)}", file=sys.stderr)
    return 0
