"""ocr-screen: read a page's OCR word by word, and say which bands of it not to trust.

An OCR pass over a register is a screen: it says where to look, never what the ink says. Two numbers decide
what a screen is worth. Each word comes back with its own confidence, and the words under the threshold are
dropped instead of being joined into a text that reads as if every word had been seen. The page is then cut
into horizontal bands and each band is judged on the words it kept, so a page half in shadow says which half
it is: a band whose mean confidence sits below the band threshold is reported as one not to be trusted.

The input is the word table Tesseract writes (`--psm 11 tsv`, the one `locate` runs): one row per word with its
box, its confidence from 0 to 100 and its text, and rows of the engine's own page, block and line numbering
that carry no word at all. Nothing here touches the network, and nothing here is a reading.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

MIN_CONF = 60  # a word read below this is dropped from the screen
BAND_CONF = 70  # a band whose kept words average below this is not to be trusted
BANDS = 4  # how many horizontal bands a page is judged by
MAX_BANDS = 40
CAUTION = ("a screen, never a reading: the ink is what counts, and a word the OCR missed is not a word that "
           "is not on the page")
COLUMNS = ["band", "words", "kept", "mean", "verdict"]


def rows(tsv: str) -> list[dict]:
    """The word rows of a Tesseract table, in the order the engine read them.

    The engine writes its page, block, paragraph and line numbering as rows of their own: they hold no text, so
    they are not words and are left out, or a page would be counted as read with a confidence of -1 in every
    band."""
    out = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if text:  # the engine's own page, block and line rows hold no word at all
            out.append(_word(row, text))
    return out


def _word(row: dict, text: str) -> dict:
    try:
        return {"text": text, "conf": float(row.get("conf") or -1), "left": int(row["left"]),
                "top": int(row["top"]), "width": int(row["width"]), "height": int(row["height"])}
    except (KeyError, TypeError, ValueError):
        raise ValueError("not a Tesseract word table: a row has no box, confidence or text") from None


def page(tsv: str) -> tuple[int, int] | None:
    """The page the engine declares in its own first row, as (width, height), or None when the table has no such
    row. A band is a stretch of the page, so the page's height is what divides it."""
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            if str(row.get("level", "")).strip() != "1":
                continue
            width, height = int(row["width"]), int(row["height"])
        except (KeyError, TypeError, ValueError):
            continue
        if width > 0 and height > 0:
            return (width, height)
    return None


def bands(words: list[dict], count: int = BANDS, size: tuple[int, int] | None = None) -> list[list[dict]]:
    """The words of each horizontal band, top to bottom.

    The bands divide the page's own height when the table declares it, and the stretch the words occupy when it
    does not, so a page whose writing fills the bottom half is still judged by its writing. Inside a band the
    words are ordered the way a reader walks them: by line, then left to right."""
    if not 1 <= count <= MAX_BANDS:
        raise ValueError(f"bands must be 1 to {MAX_BANDS}")
    cut = [[] for _ in range(count)]
    if not words:
        return cut
    height = size[1] if size and size[1] > 0 else (max(w["top"] + w["height"] for w in words) or 1)
    for word in words:
        middle = word["top"] + word["height"] / 2
        cut[min(count - 1, max(0, int(middle * count / height)))].append(word)
    for band in cut:
        band.sort(key=lambda w: (w["top"], w["left"]))
    return cut


def lines(words: list[dict]) -> list[str]:
    """The kept words of a band as lines of text: a word whose top is more than half a line away from the line
    being read starts the next one, so two columns are not run together into one sentence."""
    out, current, top, height = [], [], None, 0
    for word in words:
        if top is None or abs(word["top"] - top) > max(1, height) / 2:
            if current:
                out.append(" ".join(current))
            current, top, height = [], word["top"], word["height"]
        current.append(word["text"])
        height = max(height, word["height"])
    if current:
        out.append(" ".join(current))
    return out


def screen(words: list[dict], min_conf: float = MIN_CONF, band_conf: float = BAND_CONF,
           count: int = BANDS, size: tuple[int, int] | None = None) -> dict:
    """What a page's OCR is worth, band by band: the words kept, the words dropped, and the verdict.

    A verdict is `read` when the band kept words that average at least the band threshold, `doubt` when they do
    not (a band with every word under the word threshold has nothing kept and is a doubt too), and `empty` when
    the band holds no word at all. `reading` is always false: a screen is a place to look, not a reading."""
    report = {"kind": "screen", "reading": False, "words": len(words), "kept": 0, "dropped": 0, "bands": []}
    for number, band in enumerate(bands(words, count, size), 1):
        kept = [w for w in band if w["conf"] >= min_conf]
        dropped = [w for w in band if w["conf"] < min_conf]
        mean = sum(w["conf"] for w in kept) / len(kept) if kept else 0.0
        if not band:
            verdict = "empty"
        elif kept and mean >= band_conf:
            verdict = "read"
        else:
            verdict = "doubt"
        report["bands"].append({"band": number, "words": len(band), "kept": len(kept), "mean": round(mean, 1),
                                "verdict": verdict, "lines": lines(kept),
                                "dropped": [{"text": w["text"], "conf": w["conf"]} for w in dropped]})
        report["kept"] += len(kept)
        report["dropped"] += len(dropped)
    return report


def run(args, _client) -> int:
    try:
        if args.tsv == "-":
            tsv = sys.stdin.read()
        else:
            tsv = Path(args.tsv).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"gwt-fetch ocr-screen: {exc}", file=sys.stderr)
        return 2
    try:
        for name, value in (("--min-conf", args.min_conf), ("--band-conf", args.band_conf)):
            if not 0 <= value <= 100:
                raise ValueError(f"{name} must be 0 to 100")
        report = screen(rows(tsv), args.min_conf, args.band_conf, args.bands, page(tsv))
    except ValueError as exc:
        print(f"gwt-fetch ocr-screen: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for band in report["bands"]:
            print("\t".join(str(band[column]) for column in COLUMNS))
        for band in report["bands"]:
            if not band["lines"]:
                continue
            print()
            print(f"# band {band['band']}: {band['verdict']}, mean {band['mean']:.1f}")
            for line in band["lines"]:
                print(line)
        if report["dropped"]:
            print()
            print(f"# dropped, under {args.min_conf:g}: " + ", ".join(
                f"{word['text']} {word['conf']:g}" for band in report["bands"] for word in band["dropped"]))
    verdicts = [band["verdict"] for band in report["bands"]]
    print(f"gwt-fetch ocr-screen: {report['words']} words, {report['kept']} kept, {report['dropped']} dropped "
          f"under {args.min_conf:g}; {verdicts.count('read')} bands read, {verdicts.count('doubt')} to doubt, "
          f"{verdicts.count('empty')} empty", file=sys.stderr)
    print(f"gwt-fetch ocr-screen: {CAUTION}", file=sys.stderr)
    return 0
