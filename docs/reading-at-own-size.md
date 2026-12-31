---
title: "Read a word at its own size: the crop is the reading unit"
description: "Why a whole register page comes back unreadable, how to cut the one box that decides, how to check the magnification before trusting a piece, and how to hand the pieces over a few at a time."
---

# Read a word at its own size

A page shown whole is a map, not a reading. Any viewer, and the reader an agent looks at an image with, shows a picture about 1300 px wide. A view of 3553 px arrives at a third of its size, and a word 30 px tall becomes 11 px. Measured rather than assumed: a 3553x2400 view came back 1304x881, a 5000x3000 view came back 1384x830, and a piece cut at 600x300 came back 600x300, the letters at their real size.

So the unit of reading is the crop, not the page. The toolkit already cuts it; this page is the loop around it, and says where each step is written down.

## The loop

1. **Measure the folder before opening anything.** `gwt-fetch viewmap --folder /tmp/reg` lists every saved view with its size and its ratio to the folder's median, and flags two different things. `suspect_blank` marks the views that look blank, and it is a hint and not a verdict: a short year bookend or a lightly written page is small too, so anything skipped on that flag is confirmed before a range is reported as read. `refused` is not about size at all: the server answered with an HTML error or an anti-bot challenge image instead of the view, so the view was never seen. Those are fetched again and never recorded as empty, because recording one writes a false negative: the act was there and the notebook says it was not.
2. **Find the box on the preview you are looking at, in fractions.** `--frac 0.10,0.62,0.45,0.08` is a box a tenth from the left, two thirds down, less than half the page wide. No pixel arithmetic, and nothing to get wrong when the preview and the file are different sizes. On a double page, `--of-half right` measures the fractions on that half.
3. **Cut it.** `gwt-fetch crop /tmp/reg/0012_f12.jpg --frac 0.10,0.62,0.45,0.08 --out /tmp/lect` writes the piece and its manifest row. A box measured on a preview is scaled with `--from-size 1300x880`.
4. **Read the magnification the run prints.** `aumento 2.9x (recorte de 450 px a 1300)` means the piece arrives wider than the source's own pixels, so the word is at its size or better. Below 1x the reader is shrinking the piece, which is what the crop was for: cut a smaller box, or let `--min-zoom 2` refuse before anything is written.
5. **Hand the pieces over a few at a time.** Five or so, and check each one came back before going on to the next batch: a batch that loses one piece silently costs the whole sweep, and the sweep is what the reading was for.
6. **Keep the manifest row.** It names the box in the source's pixels, the source's sha256 and the processing, which is what turns a look into a citation: [from a URL to a cited crop](chain.md).

## What you are looking at, and what to run

| What you see | What to run |
| --- | --- |
| the whole page, unreadable | one box with `crop --frac`, or `crop --grid 2x3 --overlap 10%` for the page in tiles |
| a double page, one side doubtful | `crop --half left`, or `--frac ... --of-half right` |
| a box measured on a preview | `crop --box ... --from-size 1300x880` |
| a marginal column of names | the column as one tall box with `crop --frac`, or `--grid 1x6` |
| a page bound upside down | `crop --rotate 180` |
| a band that came back soft from the site | `gwt-fetch strips` asks the site again for the band, not for the page |
| a deep-zoom page seen in tiles | `gwt-fetch mosaic --region x,y,w,h` builds the region offline from the saved tiles |
| a screenshot of a viewer | `gwt-fetch fs-crop` cuts only the document, not the viewer's frame |
| a piece too big to hand over | `--max 1600`; a shrunk piece loses what it was cut for, so two smaller boxes beat one big one |
| the site serves one size only (a level 0 image) | save `full/max` and cut from that saved file: a region request to the server is refused |
| a surname that is nearly the one you want | cut the box at the source's pixels; if the letters do not resolve, mark it illegible, never the likeliest surname |
| nothing written yet, and you want the sizes | `--dry-run` says what it would write and writes nothing |

## The source sets the ceiling

Some archives serve a level 0 image: one size only, `full/max`, and a request for a region comes back refused. Nothing in the toolkit can get past that, so the rule is to save the biggest size the site will give and cut from it:

- **Cut from the source, not from a preview.** A box measured on a preview is fine, because `--from-size` scales it to the real pixels. A box cut from a saved preview is not: the pixels it holds are all it will ever hold.
- **`--max`, `--min-zoom` and `--scale` resample, they do not recover resolution.** `--max` shrinks a piece and throws pixels away, `--scale` enlarges it and invents pixels between the ones that exist, and `--min-zoom` only refuses a cut that reaches less than the magnification asked for. A piece that reaches 3x from a source that never had the detail is a bigger picture of the same blur.
- **The magnification you can trust is the source's own.** Once a piece is at the source's pixels, more magnification adds nothing. The check is whether the strokes resolve, not how large the file is.

### What that means for a signature

An act's signature, or a name read off a marginal note, is evidence, so the resolution decides what may be said about it:

- **A positive never comes from an enlargement.** A name read off a piece that was enlarged beyond the source's pixels is not read: it is guessed.
- **A negative only when the strokes resolve.** "This act does not name him" is worth something only from a piece where the writing is legible; from a piece that is merely bigger, the honest answer is that the page cannot be read.
- **Otherwise, illegible.** Mark it illegible and say what would settle it: another copy, another film, or the same page from a service that serves a bigger size.

### A surname that is nearly the one you want

A page read at a legible size offers a surname that is almost the one being looked for, and the reader fills the
missing letters in from what it expects to find. This is not hypothetical: it happens, and more than once in a night.
It is the most expensive mistake in this work, because the guess is written down as a reading and every later reader
trusts it.

- **Name it only from a piece at the source's own resolution.** If the letters do not resolve there, the answer is
  illegible, not the likeliest surname. A name that is nearly right is worse than a name that is not there.
- **A near miss is a doubt, not a reading.** "It reads X or Y" is worth writing down with the two candidates and the
  box that shows why; picking the expected one is not.
- **Say which piece the reading comes from.** The box in the source's pixels, so the next reader can cut the same box
  and reach the same letters, or fail to.

## Before calling a page blurry, measure it

"Blurry" is a claim about the file, not about the screen, and the two are easy to confuse:

- **A viewer enlarges past the source.** A browser showing a 2000 px image in a 3000 px window makes a sharp file look
  soft. The file's own pixels are the ceiling: `gwt-fetch viewmap --folder` lists the size of every saved view, and
  every `crop` prints the magnification of each piece.
- **On a deep-zoom viewer the ceiling is the deepest real level.** The descriptor's `Width` and `Height` give it,
  `ceil(log2(max(Width, Height)))`, and levels above it do not exist: the tiles come back broken or interpolated
  ([the FamilySearch viewer](familysearch-viewer.md) has the details). A page that looks soft past that level is at the
  end of what the site will ever serve.
- **Then choose:** cut a smaller box at the source's pixels, ask the archive for a bigger size, or write illegible. What
  is not allowed is calling the page blurry, or the name expected, without having measured the file first.

## The magnification is the check

`--view-width` is the width the reader shows, 1300 px by default, and the magnification of a piece is that width over the piece's width in source pixels. Every cut prints it on stderr, so the check comes with the work rather than after it. `--min-zoom 8` refuses a cut that does not reach eight times the source pixels, before writing anything from that image.

Two consequences worth knowing before cutting:

- A piece cut small enough is the only way to read a word that is small in the source. `--scale 2` enlarges it, but the pixels it enlarges are the ones the photo caught: the check is the magnification, not the file size.
- A piece wider than the reader shows will be shrunk, so `--max` should stay above the reader's width if the point is legibility. Use `--max` to keep a piece under a ceiling the reader refuses, and cut two boxes when the ceiling would eat the letters.

## Where the rest is written down

- The flags, the piece names, the manifest row and the recipe: [gwt-fetch](fetch.md).
- The whole chain from a public URL to a citation anyone can cut again: [from a URL to a cited crop](chain.md).
- The ceiling a deep-zoom viewer will serve, and what past it is: [the FamilySearch viewer](familysearch-viewer.md).
- The shortest version of every tool, for an agent starting out: [agent quickstart](agent-quickstart.md).
