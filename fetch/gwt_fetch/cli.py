"""gwt-fetch: pull archive images and text without a browser."""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote, quote_plus

from . import boe, catalogo_fuentes, coverage, crop, digibib, enhance, europeana, folio, gazeta, geo, geo_fr, iiif, index_locator, leads, mosaic, murcia, names, notarial, ocr_screen, pxline, quality, refetch, replay, straighten, strip, touraine, unread, variants, viewmap


def _max_images(text: str) -> int:
    n = int(text)
    if not 1 <= n <= touraine.MAX_IMAGES:
        raise argparse.ArgumentTypeError(f"must be 1 to {touraine.MAX_IMAGES}")
    return n

from .net import Client
from .store import Store

def redact(text: str) -> str:
    """An error message without the Europeana key. The key travels in the request address (`wskey=`), and an HTTP or
    connection error names that address, so the value is cut out by its parameter and by its own text. A value
    shorter than six characters is no key, and replacing it would only garble the message."""
    text = re.sub(r"(?i)(wskey=)[^&\s'\")]+", r"\1***", str(text))
    key = os.environ.get("EUROPEANA_KEY", "").strip()
    if len(key) >= 6:
        for spelling in (key, quote(key, safe=""), quote_plus(key)):
            text = text.replace(spelling, "***")
    return text


RAWSTORE_HELP = "move each downloaded binary to the gwt-rawstore bucket once it confirms it, and delete the local copy"


AD41_NOTE = """AD41 (archives41.fr), checked: with this tool's own descriptive User-Agent and the viewer as
Referer the answer is 200; with curl's default User-Agent it is 403. gwt-fetch sends both by
itself, so run it as it is. A browser also gets in, but it is not used and the User-Agent is
never faked. To read one view use gwt-ad41. A 403 with this format means stop."""

SITE_NOTES = AD41_NOTE + """
AD37 (archives.touraine.fr): its IIIF images come from the Image API at /iiif/ark:/37621/<doc>/manifest.json
with this tool's own User-Agent, no browser needed; a 403 is a deliberate block. Do not retry or
change the User-Agent."""


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gwt-fetch", description=__doc__, epilog=SITE_NOTES,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--delay", type=float, default=1.0, help="seconds between requests to one host (default 1)")
    p.add_argument("--stop-on-refusal", action="store_true",
                   help="stop the batch without fallback or retry on HTTP 403 or 429 (IIIF only)")
    sub = p.add_subparsers(dest="cmd", required=True)

    def pick(sp, labels=True):
        sp.add_argument("--pages", help="1-based canvas positions, e.g. 1-5,9,12-")
        if labels:
            sp.add_argument("--labels", help="regular expression matched against canvas labels")
        sp.add_argument("--out", default=".", help="output folder; manifest.tsv is written there")
        sp.add_argument("--list", action="store_true", help="print what would be fetched, download nothing")
        sp.add_argument("--rawstore", action="store_true", help=RAWSTORE_HELP)

    s = sub.add_parser("ad41-registres", help="the parish and civil registers of one commune and a stretch of years",
                       allow_abbrev=False)
    s.add_argument("commune", help="the commune to ask for")
    s.add_argument("--first", help="first year of the stretch (default: none)")
    s.add_argument("--last", help="last year of the stretch (default: none)")
    s.add_argument("--registre", default="registre paroissial", help="the register kind the site filters by")
    s.add_argument("--page", metavar="FILE", help="parse a results page saved from your own browser; asks the archive for nothing")
    s.add_argument("--serie", help="only call numbers starting with this series, e.g. '4 E 018'")
    s.add_argument("--json", action="store_true", help="print the registers as JSON")
    s.add_argument("--filas", action="store_true", help="print rows for gwt-book-queue --filas")
    s.add_argument("--name", help="with --filas: the name to put in the nombre column")
    s = sub.add_parser("ad41-catalogue", help="search the AD41 catalogue by name and keep what came back",
                       allow_abbrev=False)
    s.add_argument("term", help="the name to search for in the catalogue")
    s.add_argument("--serie", help="only call numbers starting with this series, e.g. 'E-dépôt 209'")
    s.add_argument("--page", metavar="FILE", help="parse a results page saved from your own browser; asks the archive for nothing")
    s.add_argument("--save", metavar="FILE", help="the saved search to read first and update (JSON)")
    s.add_argument("--today", help="the day to stamp as the probe date (default: today)")
    s.add_argument("--filas", action="store_true", help="print rows for gwt-book-queue --filas, not a summary")
    s.add_argument("--json", action="store_true", help="print the saved record as JSON")
    s = sub.add_parser("archive-meta", help="read one Gallica or MDC IIIF manifest; no images", allow_abbrev=False)
    s.add_argument("manifest", help="exact official manifest URL")
    s.add_argument("--vista", type=int, required=True, help="one-based position in the manifest")

    s = sub.add_parser("archive-route", help="identify a supported archive route offline", allow_abbrev=False)
    s.add_argument("url", help="exact official viewer or manifest URL")

    s = sub.add_parser("ad37-iiif", help="identify one public AD37 IIIF view; no image download",
                       allow_abbrev=False)
    s.add_argument("manifest", help="exact manifest URL copied from the official viewer")
    s.add_argument("--vista", type=int, required=True, help="one-based position in the manifest")

    s = sub.add_parser("ad37-units", help="write the whole view list of an AD37 unit; no image download",
                       allow_abbrev=False)
    s.add_argument("ark", help="the 12 letters and digits of the unit's ark")
    s.add_argument("--out", required=True, help="folder for base.json and the range files gwt-ad37 units reads")
    s.add_argument("--cookie-file", help="cookies of the viewer session (Netscape file, or a line `Cookie: a=b; c=d`); the view list answers 403 without it")

    s = sub.add_parser("ad37-js", help="print the snippet that enumerates an AD37 unit inside the viewer page",
                       allow_abbrev=False)
    s.add_argument("ark", help="the 12 letters and digits of the unit's ark")
    s.add_argument("--out", help="write the snippet to this file instead of stdout")

    s = sub.add_parser("iiif", help="download canvases from a IIIF manifest or a known viewer URL",
                       epilog=AD41_NOTE, formatter_class=argparse.RawDescriptionHelpFormatter)
    s.add_argument("url", nargs="?", help="manifest URL or viewer URL (omit with --image-base)")
    s.add_argument("--image-base", metavar="URL",
                   help="a IIIF Image API base or its info.json, no manifest needed; {page} in it takes each --pages number, {page:04} or {page:04d} zero-pads it")
    s.add_argument("--pad", type=int, default=0, metavar="N",
                   help="zero-pad every plain {page} in --image-base to N digits; an explicit {page:04} wins")
    s.add_argument("--count", action="store_true",
                   help="with --image-base and {page}: how many views the unit has, in a few info.json requests; no images")
    s.add_argument("--probe", metavar="UNITS",
                   help="with --image-base and {unit}: which unit numbers exist (e.g. 1-40,99), with negative controls; no images")
    s.add_argument("--native", action="store_true",
                   help="fetch each canvas at the width its info.json gives, refusing a rescaled file")
    s.add_argument("--region", metavar="X,Y,W,H",
                   help="cut a region server-side (IIIF), e.g. pct:50,0,50,100 for the right half: "
                        "much less time and bandwidth for one column; a static image arrives whole")
    s.add_argument("--locators", action="store_true",
                   help="with --list, print JSON canvas IDs and archive permalinks observed in the manifest")
    pick(s)

    s = sub.add_parser("viewmap", help="map a downloaded folder: file sizes, ratio to median, suspect_blank flags (reads no network)")
    s.add_argument("--folder", default=".", help="folder with manifest.tsv and downloaded views")
    s.add_argument("--threshold", type=float, default=0.55, help="ratio to folder median below which a view is flagged suspect_blank (default 0.55)")
    s.add_argument("--write", action="store_true", help="also write viewmap.tsv into the folder")

    s = sub.add_parser("quality", help="measure a downloaded folder: sharpness, ink contrast, skew and pixels per line (reads no network)")
    s.add_argument("--folder", action="append",
                   help="folder with manifest.tsv and downloaded views; repeat it with --report, one row per folder")
    s.add_argument("--report", action="store_true",
                   help="one row per folder instead of one row per view, to compare folders before opening them")
    s.add_argument("--blur-threshold", type=float, default=quality.BLUR_THRESHOLD,
                   help=f"sharpness below which a view is called soft (default {quality.BLUR_THRESHOLD:g})")
    s.add_argument("--contrast-threshold", type=float, default=quality.CONTRAST_THRESHOLD,
                   help=f"paper-to-ink distance, 0..1, below which a view is called faint "
                        f"(default {quality.CONTRAST_THRESHOLD:g})")
    s.add_argument("--regions", action="store_true",
                   help="measure each quarter of the page too and name the one a reader should fetch again")
    s.add_argument("--out", help="write the TSV here instead of stdout")
    s.add_argument("--json", action="store_true", help="one JSON array on stdout")

    s = sub.add_parser("refetch", help="ask again for the views a source refused, with a cap, a wait and rounds")
    s.add_argument("--folder", default=".", help="folder with manifest.tsv and the downloaded views")
    s.add_argument("--max", type=int, default=20, help="how many views one round asks for (default 20)")
    s.add_argument("--wait", type=float, default=2.0, help="seconds between two requests to the same host (default 2)")
    s.add_argument("--rounds", type=int, default=2,
                   help="how many passes over the views that stay refused (default 2); --max applies to each")
    s.add_argument("--round-wait", type=float, default=30.0, help="seconds between two rounds (default 30)")
    s.add_argument("--apply", action="store_true", help="write what arrives; without it, a dry run")
    s.add_argument("--json", action="store_true", help="one JSON array on stdout")

    s = sub.add_parser("strips", help="ask again for the band of a page that came back soft, not for the whole page")
    s.add_argument("--folder", default=".", help="folder with manifest.tsv and the downloaded views")
    s.add_argument("--parts", type=int, default=strip.BANDS, help=f"how many bands a page is measured in (default {strip.BANDS})")
    s.add_argument("--share", type=float, default=strip.BAND_SHARE,
                   help=f"a band this far below the page's own median band is asked again for (default {strip.BAND_SHARE:g})")
    s.add_argument("--max", type=int, default=20, help="how many bands one run asks for (default 20)")
    s.add_argument("--wait", type=float, default=2.0, help="seconds between two requests to the same host (default 2)")
    s.add_argument("--out", help="where the copies go (default: a strips/ subfolder)")
    s.add_argument("--apply", action="store_true", help="write the copies; without it, a dry run")
    s.add_argument("--json", action="store_true", help="one JSON array on stdout")

    s = sub.add_parser("enhance", help="bring faded ink back, keeping a clean-up only when it measures better")
    s.add_argument("--folder", default=".", help="folder with manifest.tsv and downloaded views")
    s.add_argument("--mode", choices=enhance.MODES, default="normalise",
                   help="which clean-up to try; showthrough mirrors the view and brings out the ink of the other "
                        "face as a hint, stroke pushes a faint stroke away from the paper, and debleed takes the "
                        "marks that came through the sheet back to paper (default normalise)")
    s.add_argument("--preset", help="a JSON file of named presets (blur, k, margin, readable) for a series")
    s.add_argument("--preset-name", help="which preset of that file to use (default: the only one it holds)")
    s.add_argument("--out", help="where the copies go (default: an enhanced/ subfolder)")
    s.add_argument("--apply", action="store_true", help="write the copies that measure better; without it, a dry run")
    s.add_argument("--json", action="store_true", help="one JSON array on stdout")

    s = sub.add_parser("straighten", help="level a saved page, cut a scanner frame, split a double page at the fold")
    s.add_argument("--folder", default=".", help="folder with manifest.tsv and downloaded views")
    s.add_argument("--out", help="where the straightened copies go (default: a straight/ subfolder)")
    s.add_argument("--apply", action="store_true", help="write the copies; without it, a dry run")
    s.add_argument("--no-deskew", action="store_true", help="leave the page as it is, only frame and fold")
    s.add_argument("--no-frame", action="store_true", help="do not cut a scanner frame")
    s.add_argument("--dewarp", action="store_true",
                   help="take out the fold curvature of an open book: each column is moved back up to line its rows of ink up")
    s.add_argument("--no-split", action="store_true", help="do not look for a fold")
    s.add_argument("--json", action="store_true", help="one JSON array on stdout")

    s = sub.add_parser("ocr-screen", help="screen a page's OCR words: confidence per band, and what to discard")
    s.add_argument("--tsv", required=True, help="the word table tesseract writes (--psm 11 tsv), or - for stdin")
    s.add_argument("--bands", type=int, default=ocr_screen.BANDS,
                   help=f"horizontal bands to judge the page by (default {ocr_screen.BANDS})")
    s.add_argument("--min-conf", type=float, default=ocr_screen.MIN_CONF,
                   help=f"a word read below this is dropped (default {ocr_screen.MIN_CONF:g})")
    s.add_argument("--band-conf", type=float, default=ocr_screen.BAND_CONF,
                   help=f"a band whose kept words average below this is not trusted (default {ocr_screen.BAND_CONF:g})")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-vote", help="read one page with two engines and let them vote, word by word")
    s.add_argument("--first", required=True, help="the word table of the first engine")
    s.add_argument("--second", required=True, help="the word table of the second engine, in the same shape")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-expect", help="check the OCR against the act it claims to be: names, years, formulas")
    s.add_argument("--tsv", help="the word table tesseract writes")
    s.add_argument("--text", help="the text the pass produced instead of a word table")
    s.add_argument("--name", action="append", default=[], help="a name the act should hold; repeatable")
    s.add_argument("--year", action="append", type=int, default=[], help="a year the act should hold; repeatable")
    s.add_argument("--formula", action="append", default=[],
                   help="a formula the act should hold, e.g. 'hija de'; repeatable")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-nouns", help="the proper nouns an OCR pass read, linked with the surname table")
    s.add_argument("--tsv", help="the word table tesseract writes")
    s.add_argument("--text", help="the text the pass produced instead of a word table")
    s.add_argument("--variants", help="the surname table variants reads: surname to its spellings")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-formulas", help="the notarial formulas an OCR pass holds, and what follows each one")
    s.add_argument("--tsv", help="the word table tesseract writes")
    s.add_argument("--text", help="the text the pass produced instead of a word table")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-mark", help="record what an OCR screen made of a view, beside the views")
    s.add_argument("--folder", default=".", help="the download folder: it needs its manifest.tsv")
    s.add_argument("--view", required=True, help="the view the screen is of, as the manifest names it")
    s.add_argument("--tsv", required=True, help="the word table tesseract writes for that view")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-years", help="read the year in the band of a view, to put a series in order")
    s.add_argument("--image", required=True, help="the saved view")
    s.add_argument("--where", choices=("top", "bottom"), default="top", help="which band holds the year")
    s.add_argument("--share", type=float, default=0.15, help="the part of the page height the band takes (default 0.15)")
    s.add_argument("--lang", default="spa", help="the language tesseract reads the band in (default spa)")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-twice", help="compare two OCR passes over the same page, word by word")
    s.add_argument("--first", required=True, help="the text of the first pass")
    s.add_argument("--second", required=True, help="the text of the second pass over the same page")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-cost", help="what an OCR pass costs a page, and a run that stops on a budget")
    s.add_argument("--folder", default=".", help="the folder of saved views")
    s.add_argument("--max", type=int, help="read at most this many views")
    s.add_argument("--budget-seconds", type=float, default=0.0,
                   help="stop before starting a page past this many seconds (default: no budget)")
    s.add_argument("--lang", default="spa", help="the language tesseract reads in (default spa)")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("ocr-unsure", help="the few words of a pass worth a reader's turn, with their boxes")
    s.add_argument("--tsv", required=True, help="the word table tesseract writes")
    s.add_argument("--min-conf", type=float, default=70,
                   help="a word read below this is one the engine was not sure of (default 70)")
    s.add_argument("--json", action="store_true", help="one JSON object on stdout")
    s = sub.add_parser("pxline", help="how many pixels a line of writing gets, before anyone reads it")
    s.add_argument("--folder", default=".", help="folder with manifest.tsv and downloaded views")
    s.add_argument("--min-x", type=float, default=pxline.MIN_X,
                   help=f"height in pixels below which a line is too small to read with confidence "
                        f"(default {pxline.MIN_X:g})")
    s.add_argument("--json", action="store_true", help="one JSON array on stdout")

    s = sub.add_parser("digibib", help="download pages from a DIGIBIB viewer (BVPH, Defensa, ...)")
    s.add_argument("url", help=".../catalogo_imagenes/grupo.do?path=N")
    pick(s, labels=False)

    s = sub.add_parser("gazeta", help="search or fetch the historical Gaceta de Madrid (BOE Gazeta)")
    g = s.add_subparsers(dest="action", required=True)
    gs = g.add_parser("search", help="search; prints TSV")
    gs.add_argument("--text", help="words in the full text")
    gs.add_argument("--title", help="words in the title")
    gs.add_argument("--from", dest="date_from", help="YYYY-MM-DD")
    gs.add_argument("--to", dest="date_to", help="YYYY-MM-DD")
    gs.add_argument("--gazette", help="GAZ.ID of one title (7 = Gaceta de Madrid)")
    gs.add_argument("--limit", type=int, default=50)
    gf = g.add_parser("fetch", help="download the PDF and text of one or more references")
    gf.add_argument("refs", nargs="+", metavar="BOE-A-YYYY-N")
    gf.add_argument("--out", default=".")
    gf.add_argument("--rawstore", action="store_true", help=RAWSTORE_HELP)

    s = sub.add_parser("boe", help="search or fetch the modern BOE (1960 onwards)")
    b = s.add_subparsers(dest="action", required=True)
    bs = b.add_parser("search", help="search; prints TSV")
    bs.add_argument("--text", help="words in the full text")
    bs.add_argument("--title", help="words in the title")
    bs.add_argument("--from", dest="date_from", help="YYYY-MM-DD")
    bs.add_argument("--to", dest="date_to", help="YYYY-MM-DD")
    bs.add_argument("--limit", type=int, default=50)
    bf = b.add_parser("fetch", help="download the PDF and text of one or more references")
    bf.add_argument("refs", nargs="+", metavar="BOE-A-YYYY-N")
    bf.add_argument("--out", default=".")

    s = sub.add_parser("names", help="look people up by name in the Gaceta and the BOE, with the words around each hit")
    s.add_argument("person", nargs="+", metavar="Given/Surname1 Surname2")
    s.add_argument("--spell", action="append", default=[], help="another spelling of the first surname; repeatable")
    s.add_argument("--source", action="append", choices=["gazeta", "boe"], help="default: both")
    s.add_argument("--from", dest="date_from", help="YYYY-MM-DD")
    s.add_argument("--to", dest="date_to", help="YYYY-MM-DD")
    s.add_argument("--limit", type=int, default=50, help="hits per query and source")
    s.add_argument("--out", default=".", help="where the PDFs and text are saved")

    s = sub.add_parser("europeana", help="search Europeana (needs EUROPEANA_KEY); prints TSV with manifests")
    s.add_argument("query")
    s.add_argument("--provider", default="any", help='aggregator, e.g. Hispana for Spain; default any (no filter)')
    s.add_argument("--data-provider", help='institution, e.g. "Galiciana. Arquivo Dixital de Galicia"')
    s.add_argument("--country", help="e.g. spain")
    s.add_argument("--year-from")
    s.add_argument("--year-to")
    s.add_argument("--iiif-only", action="store_true", help="only records whose provider serves IIIF")
    s.add_argument("--rows", type=int, default=20)

    s = sub.add_parser("square", help="square a photo of a page to the rectangle the page is (needs Pillow)")
    s.add_argument("image", help="the photo, with the page somewhere inside it")
    s.add_argument("--corners", required=True,
                   help="x,y of the four corners of the page: top-left, top-right, bottom-right, bottom-left")
    s.add_argument("--width", type=int, help="width of the result in pixels (default: the size the corners give)")
    s.add_argument("--out", help="the PNG to write (default: <photo>_square.png beside it)")
    s = sub.add_parser("folio", help="which folio a view holds, from the corner the series writes it in")
    s.add_argument("--views", required=True, help="the views, e.g. 12-18 or 3-5,9")
    s.add_argument("--corner", required=True, choices=sorted(folio.CORNERS),
                   help="the corner the series writes the folio in: a right corner numbers a recto, a left one a verso")
    s.add_argument("--first-view", type=int, default=1, help="the view the series starts at (default 1)")
    s.add_argument("--first-folio", type=int, default=1, help="the folio of that first view (default 1)")
    s.add_argument("--leaves", type=int, default=1, choices=[1, 2],
                   help="views per leaf: 1 when each side was scanned, 2 when both sides share one view")

    s = sub.add_parser("mosaic", help="a region of a deep-zoom image from its image.xml and saved tiles, offline")
    s.add_argument("descriptor", help="the saved image.xml")
    s.add_argument("--region", required=True, help="x,y,w,h in pixels of the full image")
    s.add_argument("--level", type=int, help="zoom level (default: the native one the descriptor implies)")
    s.add_argument("--tiles", help="folder with LEVEL/COL_ROW.jpg files; without it, the tiles needed are listed")
    s.add_argument("--out", help="the PNG to write")
    s.add_argument("--tiles-budget", type=int, default=mosaic.MAX_TILES,
                   help=f"how many tiles one region may need (default {mosaic.MAX_TILES}, at most "
                        f"{mosaic.TILES_BUDGET}): a region, never a whole film")
    s.add_argument("--detect-overlap", action="store_true",
                   help="compare a pair of neighbouring tiles and use the overlap they really share")
    s.add_argument("--blend", action="store_true",
                   help="cross-fade the overlap strip instead of pasting it, when the seam shows (changes pixels)")
    s.add_argument("--dry-run", action="store_true", help="say what it would write and write nothing")
    s.add_argument("--no-meta", action="store_true",
                   help="do not write the record of the join (tiles, order, shas) beside the PNG")

    s = sub.add_parser("stitch", help="join two screenshots of one act, naming the file by its ARK (needs Pillow)")
    s.add_argument("first", help="the upper screenshot")
    s.add_argument("second", help="the lower screenshot")
    s.add_argument("--ark", required=True, help="the image's ARK, put in the file name")
    s.add_argument("--offset", type=int, help="row of the first where the second begins (default: found)")
    s.add_argument("--out", help="folder (default: beside the first)")
    s.add_argument("--dry-run", action="store_true", help="say what it would write and write nothing")
    s.add_argument("--no-meta", action="store_true",
                   help="do not write the record of the join (inputs, offset, shas) beside the PNG")

    s = sub.add_parser("spread", help="join the two halves of an open book into one double page at the fold "
                                      "(needs Pillow)")
    s.add_argument("left", help="the left half, cut at the fold")
    s.add_argument("right", help="the right half, cut at the fold")
    s.add_argument("--fold", type=int, help="columns the two halves share at the fold (default: found)")
    s.add_argument("--out", help="the PNG to write (default: beside the left half)")
    s.add_argument("--dry-run", action="store_true", help="say what it would write and write nothing")

    s = sub.add_parser("crop", help="cut a saved image into a box, a grid or a half (needs Pillow)")
    s.add_argument("images", nargs="+", metavar="IMG")
    how = s.add_mutually_exclusive_group(required=True)
    how.add_argument("--box", help="x,y,w,h in pixels")
    how.add_argument("--grid", help="columns x rows, e.g. 2x3")
    how.add_argument("--half", choices=["left", "right"])
    how.add_argument("--halves", action="store_true", help="both halves of every image given (a whole unit in one call)")
    how.add_argument("--frac", metavar="X,Y,W,H",
                     help="a box as fractions of the image (0 to 1), e.g. 0.1,0.4,0.5,0.2; no pixel coordinates to work out")
    s.add_argument("--of-half", choices=["left", "right"],
                   help="with --frac, measure the fractions on that half of the image (a two-page spread)")
    s.add_argument("--from-size", metavar="WxH",
                   help="the --box was measured on an image of this size (a preview); scale it to the real image")
    s.add_argument("--overlap", default="0%", help="with --grid, how far each tile reaches into its neighbours, e.g. 10%%")
    s.add_argument("--contrast", type=float, help="contrast factor, e.g. 1.5")
    s.add_argument("--flatten", type=float, help="blur radius in pixels to divide the paper out by (grey output)")
    s.add_argument("--levels", help="stretch these percentiles LOW,HIGH to black and white, e.g. 2,98")
    s.add_argument("--scale", type=float, help="enlarge each piece by this factor")
    s.add_argument("--rotate", type=int, choices=[0, 180], help="turn a page bound upside down before cutting")
    s.add_argument("--recipe", help="JSON with how this unit is read (the flags above); a flag given wins")
    s.add_argument("--save-recipe", help="write the processing used to a new JSON file, for the next reader")
    s.add_argument("--view-width", type=int, help="width in pixels the reader's viewer shows (default 1300)")
    s.add_argument("--min-zoom", type=float, help="refuse a piece that reaches less than this magnification")
    s.add_argument("--max", type=int, help="shrink each piece so its longest side is at most this many pixels")
    s.add_argument("--out", help="write pieces and their manifest.tsv rows here (default: beside each image)")
    s.add_argument("--dry-run", action="store_true", help="say what it would write and write nothing")

    s = sub.add_parser("fs-crop", help="cut only the document canvas out of a viewer screenshot (needs Pillow)")
    s.add_argument("shot", nargs="?", help="the screenshot, at device pixels")
    s.add_argument("--js", action="store_true", help="print the snippet that writes the layout JSON")
    s.add_argument("--layout", help="the JSON the snippet returned at the moment of the screenshot")
    s.add_argument("--out", help="a new PNG file")
    s.add_argument("--min-width", type=int, default=0, help="refuse a canvas narrower than this many pixels")
    s.add_argument("--dry-run", action="store_true", help="say what it would write and write nothing")

    s = sub.add_parser("locate", help="where a name or a year appears on a saved image (needs tesseract)",
                       description="Run Tesseract on an image or a box of it and print the coordinates of the words "
                                   "asked for, in pixels of the original. Made for print and clear hands: no hit "
                                   "never proves the word is absent. Exit 0 found, 1 not found, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--word", action="append", required=True, help="a name or a year; repeatable")
    s.add_argument("--box", help="x,y,w,h in pixels: look only there (needs Pillow)")
    s.add_argument("--lang", default="fra", help="Tesseract language (default fra)")

    s = sub.add_parser("geo", help="geocode Spanish places through CartoCiudad; prints TSV with INE codes")
    s.add_argument("places", nargs="+")
    s.add_argument("--types", default="Municipio,poblacion",
                   help="CartoCiudad types to keep (Municipio, poblacion, toponimo, callejero); empty for all")
    s.add_argument("--province")
    s.add_argument("--limit", type=int, default=3, help="rows per place")

    s = sub.add_parser("geo-fr", help="read-only French current commune candidates; never writes the tree")
    s.add_argument("places", nargs="+")
    s.add_argument("--department", help="exact department code, e.g. 37, 41, 49 or 2A")
    s.add_argument("--insee-code", help="exact current five-character commune code")
    s.add_argument("--limit", type=int, default=10, help="1..30 candidates; truncation is marked for review")

    s = sub.add_parser("touraine", help="search and read civil registers on archives.touraine.fr (Indre-et-Loire)")
    t = s.add_subparsers(dest="action", required=True)
    ts = t.add_parser("search", help="search registers; prints TSV with ark, title, dates and cote")
    ts.add_argument("query", help='e.g. "Commune 1793-1802"')
    ts.add_argument("--start", type=int, default=None, help="list mode: result offset for the next page (default 0)")
    ts.add_argument("--limit", type=int, default=None, help="list mode: most rows printed (default 80)")
    ts.add_argument("--table", action="store_true",
                    help="table mode sorted by cote: ark, cote, date, place, kind, media count, title")
    ts.add_argument("--page", type=int, default=None, help="with --table: the results page, from 1 (default 1)")
    ts.add_argument("--per-page", type=int, default=None, choices=touraine.TABLE_SIZES, help="with --table: rows per page (default 20)")
    tc = t.add_parser("catalogue", help="catalogue a place by year and cote; completeness UNKNOWN, gaps withheld",
                      description="Print TSV by year and cote with row provenance. Completeness is UNKNOWN: no captured "
                      "positive terminal layout and site-owned marker contract. All gaps withheld; exit 1.")
    tc.add_argument("query", metavar="place", help="place search value, sent unchanged (including a leading '=')")
    tc.add_argument("--per-page", type=int, default=20, choices=touraine.TABLE_SIZES,
                    help="rows requested per page (default 20)")
    tc.add_argument("--max-pages", type=int, default=100,
                    help="request ceiling, 1 to 100 including the terminal-page candidate (default 100); reaching it is incomplete")
    tu = t.add_parser("units", help="the registers of one parish: date, cote, medias, kind and ark",
                      description="Year to ark map of one parish from the table search (80 rows a page). "
                      "Exit 1 when nothing matches or the page ceiling is reached.")
    tu.add_argument("--parish", required=True, help="commune or parish as the site writes it in the Lieu column")
    tu.add_argument("--cote", help="keep one cote and what hangs under it, e.g. DEMO-9/999")
    tu.add_argument("--max-pages", type=int, default=20, help="request ceiling, 1 to 100 (default 20)")
    tp = t.add_parser("pages", help="list the pages of one register, or download a few")
    tp.add_argument("ark", help="the ark name from `search`")
    tp.add_argument("--pages", help="1-based page numbers, e.g. 1-5,9,12-")
    tp.add_argument("--max", type=_max_images, default=touraine.MAX_IMAGES,
                    help=f"most images one run downloads, 1 to {touraine.MAX_IMAGES} (default {touraine.MAX_IMAGES})")
    tp.add_argument("--out", default=".")
    tp.add_argument("--list", action="store_true", help="print page numbers and uuids, download nothing")

    s = sub.add_parser("murcia", help="page images of the Murcia city archive demographic registers (archivo.murcia.es)")
    m = s.add_subparsers(dest="action", required=True)
    mc = m.add_parser("cite", help="record the official book viewer and one page, offline", allow_abbrev=False)
    mc.add_argument("--visor", required=True, help="exact official viewer URL copied from the catalogue")
    mc.add_argument("--cota", required=True, help="call number displayed by the catalogue, e.g. RD 123")
    mc.add_argument("--pagina", type=int, required=True, help="one-based ordinal shown in the viewer")
    mc.add_argument("--total", type=int, required=True, help="total pages shown in the viewer")
    mp = m.add_parser("pages", help="download page images of one book")
    mp.add_argument("id", help="book id, e.g. 0001417464")
    mp.add_argument("--pages", required=True, help="1-based pages, e.g. 55-60,70")
    mp.add_argument("--out", default=".")
    mp.add_argument("--list", action="store_true", help="print page numbers and URLs, download nothing")
    mp.add_argument("--page-retries", type=int, default=2, metavar="N",
                    help="extra rounds over the failed pages (default 2; the archive answers 504 at random)")
    mp.add_argument("--retry-wait", type=float, default=10.0, metavar="S",
                    help="seconds to wait before each extra round (default 10)")
    ms = m.add_parser("sheet", help="contact sheet of the top of each page, to find where a letter starts")
    ms.add_argument("id", help="book id, e.g. 0001417464")
    ms.add_argument("--pages", required=True, help="1-based pages, e.g. 55-114")
    ms.add_argument("--out", required=True, help="the JPEG to write")
    ms.add_argument("--top", type=float, default=0.2, help="top fraction of each page kept (default 0.2)")
    ms.add_argument("--width", type=int, default=300, help="tile width in pixels (default 300)")
    ms.add_argument("--cols", type=int, default=6, help="tiles per row (default 6)")
    ms.add_argument("--threads", type=int, default=1, choices=range(1, 9),
                    help="parallel downloads, 1 to 8 (default 1; more is faster and less polite)")
    ml = m.add_parser("letter", help="where a letter starts in a book, from your own CSV table")
    ml.add_argument("table", help="CSV with libro_RD,id_pdf_raw,letra,pagina_inicio,paginas_indice_letra")
    ml.add_argument("book", help="book label as in the table, e.g. RD1031")
    ml.add_argument("letter", help="first letter of the first name")

    s = sub.add_parser(
        "variants", help="offline surname search suggestions",
        description="Offline search suggestions only; never identity or merge evidence. "
                    "Print unique sorted spellings, preserving the original (1-128 characters).")
    s.add_argument("--surname", required=True, help="literal surname, including apostrophes or regex punctuation")
    s.add_argument("--file", help="local JSON object mapping exact surnames to lists of spellings; no default file")
    s.add_argument("--rules", action="store_true",
                   help="single edits of the original only: s/z, c/s, ph/f, y/i, double ASCII consonants; no recursion")
    s.add_argument("--regex", action="store_true",
                   help="one escaped Python regex with case-insensitive (?i); fold input accents with "
                        "gwt_fetch.names.fold (NFKD, lowercase, remove combining marks) before matching")

    s = sub.add_parser("replay", help="cut a folder's pieces again from their sources and compare the bytes; offline",
                       description="Replay the crops a folder's manifest.tsv records: read the source, the box and the "
                                   "recipe from the row, cut the piece again, and say whether the same bytes come back. It "
                                   "also checks that the source still holds the pixels it held and that the piece on disk is "
                                   "the one the row recorded. A piece cut from another piece is not replayed. Exit 0 every "
                                   "piece the same, 1 anything else, 2 error.")
    s.add_argument("--dir", required=True, help="the folder the sweep wrote")

    s = sub.add_parser("coverage", help="which views of a register a sweep read and which it missed; offline")
    s.add_argument("total", type=int, help="number of views in the register")
    s.add_argument("--read", action="append", help="views read, e.g. 1-5,9,12-; may be repeated")
    s.add_argument("--dir", help="a download folder: files named NNNN_label count as that view")

    s = sub.add_parser("unread", help="what a sweep left unread and why, in four reasons; offline",
                       description="Count the views a sweep left unread apart by reason, and name them: refused (the "
                                   "server did not serve the view), absent (declared and not in the folder), blank "
                                   "(below the folder median) and not opened (a usable view the reading log never "
                                   "names). A refused view is never counted as blank. Exit 0 nothing unread, 1 views "
                                   "left unread, 2 error.")
    s.add_argument("--dir", required=True, help="the folder the sweep wrote")
    s.add_argument("--log", help="reading log TSV with a vista, view, imagen, image, file or fichero column")
    s.add_argument("--read", action="append", help="views read, e.g. 1-5,9,12-; may be repeated")
    s.add_argument("--total", type=int, help="views in the register, so a view declared and never downloaded counts")
    s.add_argument("--threshold", type=float, default=0.55,
                   help="ratio to folder median below which a view counts as blank (default 0.55, as viewmap)")
    s = sub.add_parser("notarial-plan", help="local notarial catalogue research candidates; offline",
                       description="Plan a candidate search chain from local JSON catalogue metadata. "
                                   "Years are inclusive; no contract or kinship is inferred. No network or file writes.")
    s.add_argument("catalogue", help="local JSON file (gwt-notarial-catalogue/1)")
    s.add_argument("--locality", required=True, help="whole locality name as supplied in the catalogue")
    s.add_argument("--from", dest="year_from", required=True, type=int, help="inclusive first year (1-9999)")
    s.add_argument("--to", dest="year_to", required=True, type=int, help="inclusive last year (1-9999)")
    s = sub.add_parser("index-locate", help="exact local index-to-image crosswalk; offline")
    s.add_argument("reference", help="local JSON: book, folio/face or page, source and checked date")
    s.add_argument("--mapping", help="optional exact local JSON mapping with explicit zero/one image base")
    s = sub.add_parser("reconcile", help="the views a source declares against the files a folder holds; offline",
                       description="Put the count a source declares (a number, or a saved answer that carries "
                                   "counts.media) beside the views a folder holds, and name the views in between. A "
                                   "file counts as a view when its name starts with four or more digits and an "
                                   "underscore; the downloader's .part files and empty files are not views. Exit 0 "
                                   "complete, 1 missing views, 2 error.")
    s.add_argument("count", help="the declared number of views, or a saved JSON that carries counts.media")
    s.add_argument("--dir", required=True, help="the folder the sweep wrote")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("band", help="the year, the parish and the folio of a view's header strip (needs tesseract)",
                       description="Run Tesseract on one strip of a saved view and pick the year, the parish and "
                                   "the folio out of the words it returned. A field the strip does not carry comes "
                                   "out empty with the reason in its note: this is a screen, never a certified "
                                   "reading. Exit 0 something read, 1 nothing read, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--band", help="x,y,w,h as fractions of the view (default 0,0,1,0.16 for the header, "
                                  "0,0.84,1,0.16 with --footer)")
    s.add_argument("--footer", action="store_true",
                   help="read the bottom strip (a marginal note or an amendment) instead of the header")
    s.add_argument("--min-conf", type=float, metavar="C",
                   help="with --footer: leave out a word Tesseract is less sure of than this (default 40)")
    s.add_argument("--tsv", metavar="FILE", help="read a saved Tesseract TSV instead of running it")
    s.add_argument("--lang", default="fra", help="Tesseract language (default fra)")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("folio-number", help="a handwritten folio number read by two models and voted (needs tesseract)",
                       description="Read one box of a view twice, with two page-segmentation modes, and vote: the "
                                   "two readings carry the number when they agree, or when one of them continues "
                                   "the previous folio; when nothing settles it, nothing is decided, because a "
                                   "folio number is not guessed. Exit 0 a number, 1 undecided or nothing, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--box", help="x,y,w,h in pixels: where the number stands on the view (needs Pillow)")
    s.add_argument("--previous", type=int, help="the folio number of the leaf before, the one tie-break there is")
    s.add_argument("--tsv-a", metavar="FILE", help="read a saved Tesseract TSV as the first model")
    s.add_argument("--tsv-b", metavar="FILE", help="read a saved Tesseract TSV as the second model")
    s.add_argument("--lang", default="fra", help="Tesseract language (default fra)")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("folio-cite", help="the citation of one leaf, with its side and the corner of its number",
                       description="Write the folio a note can cite: the leaf, the side, the corner the number "
                                   "stands in and whether the side was read on the leaf or counted from the other "
                                   "one. Nothing is added to the citation that the leaf does not say.")
    s.add_argument("--folio", type=int, required=True, metavar="N", help="the leaf number, 1 to 9999")
    s.add_argument("--side", default="r", choices=("r", "v"), help="r (recto) or v (verso); default r")
    s.add_argument("--corner", choices=("top-left", "top-right", "bottom-left", "bottom-right"),
                   help="where on the leaf the number stands")
    s.add_argument("--read-on", choices=("r", "v"), help="the side the number was actually seen on, when it was")
    s.add_argument("--book", help="the shelfmark the citation goes after, e.g. 'E-dépôt 209/3'")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("folio-run", help="the folios of a log, and the one that does not follow the one before",
                       description="Walk the folios of a reading log in order (one row per view, the folio in the "
                                   "last column: `vista<TAB>folio`) and report a repeated leaf, a leaf going back, "
                                   "a side out of order and a jump over leaves, naming the leaves a jump skips. A "
                                   "jump over a leaf declared with --allow is not reported. Exit 0 every folio "
                                   "follows, 1 some do not, 2 error.")
    s.add_argument("file", help="the log: one row per view, the folio in the last column")
    s.add_argument("--allow", action="append", metavar="N", help="a leaf known to be missing; repeatable")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("columns", help="the columns of a tabulated page, as boxes on the page (needs Pillow)",
                       description="Find the columns of a padrón, an index or a census as the stretches of ink "
                                   "between the vertical corridors where the page carries none, and print each "
                                   "one's box and its ink. Reads no letter: which datum sits in a column is the "
                                   "reader's to say. Exit 0 two or more columns, 1 one column, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--band", help="top,bottom as fractions of the height to look at (default the whole page)")
    s.add_argument("--gap", type=int, default=8, help="pixels a corridor needs to separate two columns (default 8)")
    s.add_argument("--order", action="store_true",
                   help="say how the page is read: row by row across, or one column down and then the next")
    s.add_argument("--direction", choices=("ltr", "rtl"), default="ltr",
                   help="the way the columns follow each other, which the reader says and the ink does not (default ltr)")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("page-map", help="the header, body, margin and stamp of a page, as boxes (needs Pillow)",
                       description="Say where the parts of a page are, so the header is cut for the year, the "
                                   "body for the act and the margin for the note, instead of guessing a fraction "
                                   "of the sheet for each one. A part the page does not carry comes back as none, "
                                   "and no letter is read. Exit 0 a body found, 1 no body, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("page-kind", help="whether a page is an index, a title page or an act (needs tesseract)",
                       description="Say which kind of page this is, so an index or a title page is skipped instead "
                                   "of read: an index is dotted leaders with numbers at the end of the rows, a title "
                                   "page is a few lines, an act is many lines of running text. Anything else is "
                                   "undecided, which is an answer. Exit 0 decided, 1 undecided, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--tsv", metavar="FILE", help="read a saved Tesseract TSV instead of running it")
    s.add_argument("--lang", default="fra", help="Tesseract language (default fra)")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("band-align", help="whether two consecutive views carry the same header (needs Pillow)",
                       description="Compare the header strip of two views, allowing for the few pixels a scanner "
                                   "drifts between them, and say whether it is the same header, so the year, the "
                                   "parish and the folio are read once and not on every view. Exit 0 the same, "
                                   "1 different, 2 error.")
    s.add_argument("first", metavar="IMG")
    s.add_argument("second", metavar="IMG")
    s.add_argument("--band", help="x,y,w,h as fractions of the view (default 0,0,1,0.16: the top sixth)")
    s.add_argument("--shift", type=int, default=12, metavar="N",
                   help="pixels of drift to allow between the two views (default 12)")
    s.add_argument("--threshold", type=float, metavar="D",
                   help="mean grey difference under which the headers are the same (default 0.06)")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("shelfmark", help="the shelfmark a cover or a spine carries (needs tesseract)",
                       description="Read a cover, a title page or a spine and take the series, the number, the "
                                   "piece and the roll out of the line that carries the shelfmark. A cover with no "
                                   "such line comes back empty with the reason. Exit 0 a shelfmark, 1 none, "
                                   "2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--tsv", metavar="FILE", help="read a saved Tesseract TSV instead of running it")
    s.add_argument("--lang", default="fra", help="Tesseract language (default fra)")
    s.add_argument("--psm", type=int, default=4, metavar="N",
                   help="Tesseract page-segmentation mode (default 4: a printed cover is one column of a few "
                        "lines, and mode 6 reads nothing on one)")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("view-order", help="the views a log gives out of order by their acts' dates",
                       description="Put the views of a log in the order of their acts and name the ones whose number "
                                   "disagrees: a register bound out of order runs one way in its numbers and the "
                                   "other in its dates, so a reader who follows the numbering reads it backwards. "
                                   "Exit 0 the numbering follows the acts, 1 it does not, 2 error.")
    s.add_argument("log", help="the log: one row per view, the act date in its last column")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("holes", help="the holes a folder has: the numbers it skips and the dates a log jumps",
                       description="Look for the holes a sweep left without a declared count: the view numbers a "
                                   "folder skips between the first and the last it holds, and the jumps between the "
                                   "act dates of a log. Nothing is claimed outside the range the folder or the log "
                                   "covers. Exit 0 no hole, 1 some hole, 2 error.")
    s.add_argument("--dir", help="the folder the sweep wrote, for the numbers it skips")
    s.add_argument("--dates", help="a log with the act date in its last column, for the jumps it makes")
    s.add_argument("--months", type=int, default=3, metavar="N",
                   help="a jump between two acts wider than this many months is a hole (default 3)")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("series", help="the years a series declares against the years its acts cover",
                       description="Put the years the acts of a log cover against the years the book declares, so the "
                                   "search that follows knows which years it still has to find. A year with no act is "
                                   "a year not read yet, not a lacuna: only the catalogue can declare a lacuna. "
                                   "Exit 0 every year covered, 1 some year empty, 2 error.")
    s.add_argument("--years", required=True, help="the series as the catalogue writes it, e.g. 1835-1844")
    s.add_argument("--dates", required=True, help="a log with the act date in its last column")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("duplicates", help="the views of a folder that repeat one already in it",
                       description="Find the views that are the same page twice, which is what a roll of film "
                                   "leaves when it photographs one leaf on two frames. A repeat is the same bytes "
                                   "(sha256): two files that only look alike are for the reader to judge. Offline, "
                                   "over a folder. Exit 0 no repeat, 1 some repeat, 2 error.")
    s.add_argument("--dir", required=True, help="the folder the sweep wrote")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("folder-report", help="a folder of views in five rows, before a reader reads it",
                       description="One line each for what a sweep left behind: how many views, how many files "
                                   "cannot be opened as an image, which view numbers the folder skips, how many "
                                   "pages it repeats and how many views are too soft or too faint to read. Offline. "
                                   "Exit 0 a clean folder, 1 something a reader would trip over, 2 error.")
    s.add_argument("--dir", required=True, help="the folder the sweep wrote")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("folder-diff", help="what changed between two sweeps of one register",
                       description="Compare two folders of views by the number their names start with: a view only "
                                   "one pass holds is added or removed, and a view both hold with different bytes is "
                                   "changed, which a comparison of names alone never shows. Offline. Exit 0 no "
                                   "change, 1 some change, 2 error.")
    s.add_argument("first", metavar="FOLDER")
    s.add_argument("second", metavar="FOLDER")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("catalogue-check", help="what the catalogue says a roll holds against the folder",
                       description="Read a catalogue of one roll (each unit's shelfmark and the views it occupies) and "
                                   "say, unit by unit, how many of its views are on disk, which ones are missing and "
                                   "how many files fall in no unit. Offline. Exit 0 complete, 1 something missing or "
                                   "outside, 2 error.")
    s.add_argument("--catalogue", required=True, help="the JSON catalogue: units of shelfmark and views range")
    s.add_argument("--dir", required=True, help="the folder the sweep wrote")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("intruders", help="the views of a folder that do not look like the rest of the book",
                       description="Compare every view with the folder's own median: sides, share of ink and number "
                                   "of lines of writing. A view far from all three is one to open before reading: a "
                                   "cover of another register, a leaf of another hand, a page bound in by mistake. "
                                   "It decides nothing, it points. Offline. Exit 0 all alike, 1 some apart, 2 error.")
    s.add_argument("--dir", required=True, help="the folder the sweep wrote")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("reading-log", help="which views were opened, which were not and why",
                       description="Read a log of one row per view (name, state, reason) against the folder and say, "
                                   "view by view, whether it was opened, whether it was not and why, and whether the "
                                   "log names it at all. A view that was not opened needs its reason and a view the "
                                   "log never names is a hole in the audit. Offline. Exit 0 every view settled, "
                                   "1 some view unsettled, 2 error.")
    s.add_argument("--dir", required=True, help="the folder the sweep wrote")
    s.add_argument("--log", required=True, help="the log: one row per view, the state and then the reason")
    s.add_argument("--json", action="store_true")
    leads.add_parser(sub)
    catalogo_fuentes.add_parser(sub)
    return p


def rawstore_module():
    """gwt_rawstore, installed beside gwt_fetch in the wheel, or the rawstore/ folder of a clone."""
    try:
        import gwt_rawstore
    except ModuleNotFoundError:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rawstore"))
        import gwt_rawstore
    return gwt_rawstore


def to_bucket(out, bucket, prefix="", log=print) -> int:
    """Upload the binaries gwt-fetch wrote in out (rows of its manifest.tsv still on disk) and delete each one
    only after the bucket confirms it; its rawstore.tsv row then tells the next run it is done. Text stays.
    Returns the number of files not stored."""
    rs = rawstore_module()
    folder = Path(out)
    files = [str(folder / f) for f in sorted(Store(folder).rows) if rs.is_binary_name(f) and (folder / f).is_file()]
    return rs.put(bucket, files, prefix=prefix, remove=True, log=log) if files else 0


def main(argv=None, bucket=None) -> int:
    p = parser()
    args = p.parse_args(argv)
    if args.stop_on_refusal and args.cmd != "iiif":
        p.error("--stop-on-refusal is only supported for iiif")
    if args.cmd == "archive-meta":
        from . import public_iiif_meta
        return public_iiif_meta.run(args.manifest, args.vista)
    if args.cmd == "ad41-registres":
        from . import ad41_registres
        return ad41_registres.run(args)
    if args.cmd == "ad41-catalogue":
        from . import ad41_catalogue
        return ad41_catalogue.run(args)
    if args.cmd == "archive-route":
        from . import archive_route
        return archive_route.run(args.url)
    if args.cmd == "ad37-iiif":
        from . import iiif_ad37
        return iiif_ad37.run(args.manifest, args.vista)
    if args.cmd == "ad37-units":
        from . import ad37_units
        return ad37_units.run(args.ark, args.out, cookie_file=args.cookie_file)
    if args.cmd == "ad37-js":
        from . import ad37_js
        return ad37_js.run(args.ark, args.out)
    if args.cmd == "murcia" and args.action == "cite":
        from . import murcia_cite
        return murcia_cite.run(args)
    if args.cmd == "archive-map":
        return catalogo_fuentes.run(args)
    if args.cmd == "fs-crop":
        from . import fs_crop
        return fs_crop.run(args)
    if args.cmd == "locate":
        from . import locate
        return locate.run(args)
    if args.cmd == "band":
        from . import bands
        return bands.run(args)
    if args.cmd == "folio-number":
        from . import folios
        return folios.run(args)
    if args.cmd == "folio-cite":
        from . import folios
        return folios.run_cite(args)
    if args.cmd == "folio-run":
        from . import folios
        return folios.run_sequence(args)
    if args.cmd == "reconcile":
        from . import gaps
        return gaps.run(args)
    if args.cmd == "replay":
        from . import replay
        return replay.run(args, None)
    if args.cmd == "columns":
        from . import page_map
        return page_map.run(args)
    if args.cmd == "page-map":
        from . import page_map
        return page_map.run_map(args)
    if args.cmd == "page-kind":
        from . import page_map
        return page_map.run_kind(args)
    if args.cmd == "band-align":
        from . import bands
        return bands.run_align(args)
    if args.cmd == "shelfmark":
        from . import bands
        return bands.run_shelfmark(args)
    if args.cmd == "holes":
        from . import gaps
        return gaps.run_holes(args)
    if args.cmd == "view-order":
        from . import gaps
        return gaps.run_order(args)
    if args.cmd == "holes":
        from . import gaps
        return gaps.run_holes(args)
    if args.cmd == "series":
        from . import gaps
        return gaps.run_series(args)
    if args.cmd == "reading-log":
        from . import audit
        return audit.run_reading_log(args)
    if args.cmd == "intruders":
        from . import audit
        return audit.run_intruders(args)
    if args.cmd == "catalogue-check":
        from . import audit
        return audit.run_catalogue(args)
    if args.cmd == "folder-diff":
        from . import audit
        return audit.run_diff(args)
    if args.cmd == "folder-report":
        from . import audit
        return audit.run_report(args)
    if args.cmd == "duplicates":
        from . import audit
        return audit.run(args)
    if args.cmd == "iiif" and (args.count or args.probe) and not args.image_base:
        p.error("--count and --probe need --image-base")
    if args.cmd == "iiif" and args.count and args.probe:
        p.error("--count and --probe are two different questions; give one")
    if args.cmd == "iiif" and args.locators and (not args.list or args.image_base):
        p.error("--locators requires --list with an IIIF Presentation manifest or viewer URL")
    if args.cmd == "leads":
        try:
            return leads.run(args, None)
        except (OSError, ValueError) as exc:
            print(f"gwt-fetch: {exc}", file=sys.stderr)
            return 2
    if args.cmd == "variants":
        return variants.run(args)
    if args.cmd == "ocr-screen":
        return ocr_screen.run(args, None)
    if args.cmd == "ocr-vote":
        from . import ocr_vote
        return ocr_vote.run(args, None)
    if args.cmd == "ocr-expect":
        from . import ocr_expect
        return ocr_expect.run(args, None)
    if args.cmd == "ocr-nouns":
        from . import ocr_nouns
        return ocr_nouns.run(args, None)
    if args.cmd == "ocr-formulas":
        from . import ocr_formulas
        return ocr_formulas.run(args, None)
    if args.cmd == "ocr-mark":
        from . import ocr_mark
        return ocr_mark.run(args, None)
    if args.cmd == "ocr-years":
        from . import ocr_years
        return ocr_years.run(args, None)
    if args.cmd == "ocr-twice":
        from . import ocr_twice
        return ocr_twice.run(args, None)
    if args.cmd == "ocr-cost":
        from . import ocr_cost
        return ocr_cost.run(args, None)
    if args.cmd == "ocr-unsure":
        from . import ocr_unsure
        return ocr_unsure.run(args, None)
    if args.cmd == "names" and not args.source:
        args.source = ["gazeta", "boe"]
    mod = {"iiif": iiif, "crop": crop, "digibib": digibib, "gazeta": gazeta, "boe": boe, "names": names, "europeana": europeana, "geo": geo, "geo-fr": geo_fr, "touraine": touraine, "murcia": murcia, "coverage": coverage, "notarial-plan": notarial, "index-locate": index_locator, "viewmap": viewmap, "quality": quality, "refetch": refetch, "enhance": enhance, "straighten": straighten, "mosaic": mosaic, "pxline": pxline, "strips": strip, "spread": mosaic, "square": straighten, "unread": unread, "stitch": mosaic, "folio": folio}[args.cmd]
    if args.cmd == "touraine" and args.action == "catalogue":
        from . import touraine_catalogue
        mod = touraine_catalogue
    rawstore = getattr(args, "rawstore", False) and not getattr(args, "list", False)
    if rawstore and bucket is None:  # a missing config stops the run before anything is downloaded
        rs = rawstore_module()
        cfg = rs.load_config()
        bucket, prefix = rs.store_from_config(cfg), cfg.get("GWT_RAWSTORE_PREFIX", "")
    else:
        prefix = ""
    try:
        if args.cmd == "square":
            return straighten.square(args)
        if args.cmd in ("viewmap", "quality", "enhance", "straighten", "pxline"):
            return mod.run(args, None)
        if args.cmd in ("refetch", "strips"):
            from .net import Client
            # the command spaces its own requests with --wait, so the client gets no delay of its own:
            # the same wait in both places is a wait applied twice between two requests
            return mod.run(args, Client(delay=0.0))
        if args.cmd in ("coverage", "unread", "notarial-plan", "index-locate"):
            return mod.run(args, None)
        from .net import Client
        client = Client(delay=args.delay, stop_on_refusal=True) if args.stop_on_refusal else Client(delay=args.delay)
        rc = mod.run(args, client)
        if rawstore and to_bucket(args.out, bucket, prefix, log=print):
            rc = max(rc, 1)
        return rc
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # network and parse errors: one line, non-zero exit, never the key in the address
        print(f"gwt-fetch: {e.__class__.__name__}: {redact(str(e))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
