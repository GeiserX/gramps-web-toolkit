"""Cut only the document canvas out of a screenshot of an image viewer.

The snippet (`--js`) runs in the signed-in tab, only reads the page, and returns the canvas rectangle, the
device pixel ratio and whatever covers the canvas. With a panel, dialog or overlay open this refuses. The
cut is pixel for pixel: nothing is rescaled, so take the screenshot with the viewer zoomed to the size you
want to keep. Needs Pillow for the cut.
"""
from __future__ import annotations

import json
import os
import sys

JS = r"""(() => {
  const area = el => { const r = el.getBoundingClientRect(); return r.width * r.height; };
  const canvas = [...document.querySelectorAll('canvas')].sort((a, b) => area(b) - area(a))[0];
  if (!canvas) return JSON.stringify({ error: 'no canvas on this page' });
  const r = canvas.getBoundingClientRect();
  const covering = new Set();
  const name = el => el.tagName.toLowerCase() + (el.getAttribute('role') ? '[role=' + el.getAttribute('role') + ']' : '');
  for (let i = 0; i <= 20; i++) for (let j = 0; j <= 20; j++) {
    const top = document.elementFromPoint(r.left + 1 + i * (r.width - 2) / 20, r.top + 1 + j * (r.height - 2) / 20);
    if (top && top !== canvas && !top.contains(canvas) && !canvas.parentElement.contains(top)) covering.add(name(top));
  }
  for (const el of document.querySelectorAll('[role=dialog], [aria-modal=true]'))
    if (area(el)) covering.add(name(el));
  return JSON.stringify({ viewport: [innerWidth, innerHeight], dpr: devicePixelRatio,
    canvas: { x: r.left, y: r.top, width: r.width, height: r.height }, overlays: [...covering] });
})()"""


def box_of(layout, size):
    """The canvas in screenshot pixels, or ValueError saying why the cut would not be the document alone."""
    try:
        overlays = layout["overlays"]
        dpr = float(layout["dpr"])
        vw, vh = layout["viewport"]
        c = layout["canvas"]
        x, y, w, h = (float(c[k]) for k in ("x", "y", "width", "height"))
    except (KeyError, TypeError, ValueError):
        raise ValueError("the layout is not what the --js snippet returns") from None
    if overlays:
        raise ValueError("something covers the document, close it and take both again: " + ", ".join(map(str, overlays)))
    if abs(size[0] - vw * dpr) > 2 or abs(size[1] - vh * dpr) > 2:
        raise ValueError(f"the screenshot is {size[0]}x{size[1]}, the viewport {round(vw * dpr)}x{round(vh * dpr)} "
                         "device pixels: it was resized or is of another moment")
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > vw + 0.5 or y + h > vh + 0.5:
        raise ValueError("the canvas is not wholly inside the screenshot")
    return round(x * dpr), round(y * dpr), min(size[0], round((x + w) * dpr)), min(size[1], round((y + h) * dpr))


def run(args) -> int:
    if args.js:
        print(JS)
        return 0
    if not (args.shot and args.layout and args.out):
        print("gwt-fetch fs-crop: give SHOT, --layout and --out (or --js)", file=sys.stderr)
        return 2
    try:
        from PIL import Image
    except ImportError:
        print("gwt-fetch fs-crop needs Pillow: pip install Pillow", file=sys.stderr)
        return 2
    try:
        with open(args.layout, encoding="utf-8") as fh:
            layout = json.load(fh)
        if os.path.exists(args.out):
            raise ValueError("--out exists: " + args.out)
        with Image.open(args.shot) as shot:
            box = box_of(layout, shot.size)
            if box[2] - box[0] < args.min_width:
                raise ValueError(f"the canvas is {box[2] - box[0]} pixels wide, below --min-width")
            if getattr(args, "dry_run", False):
                print(f"would write {args.out}\t{box[2] - box[0]}x{box[3] - box[1]}")
                return 0
            shot.crop(box).save(args.out, "PNG")
    except (OSError, ValueError) as exc:
        print(f"gwt-fetch fs-crop: {exc}", file=sys.stderr)
        return 1
    print(f"{args.out}\t{box[2] - box[0]}x{box[3] - box[1]}")
    return 0
