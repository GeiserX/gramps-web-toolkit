---
title: "How to record and cite a FamilySearch viewer image"
description: "Identify the right page in the FamilySearch viewer, confirm it against the original, note the image and folio, and record what stays uncertain."
---

# FamilySearch viewer notes

A read-only troubleshooting method for an image that the signed-in viewer already
allows the user to open. These notes record a user-reported observation of internal viewer behaviour.
The endpoint names, response fields, ordering and image path below have not been
independently verified; they are not a supported API contract. Undocumented endpoints can change without notice.
Do not treat a successful metadata request as permission to open, download or
publish an image. Verify the current response shape and displayed image every time.

## Access and pacing first

- Work in the same browser tab as the user's signed-in viewer. Never export
  cookies, tokens, session parameters or account identifiers into a script,
  repository, screenshot or request to another service.
- Keep a low request rate, one request at a time. Never use bursts, parallel image
  requests, background crawlers, retries after a challenge or whole-film downloads.
  An existing permission to research is not permission for faster polling.
- Locked films remain locked. Use the viewer's stated access route; do not change
  hosts, accounts or session parameters to evade restrictions.
- Stop immediately on any access warning, throttling, anti-bot notice or challenge.
  Do not solve or bypass it programmatically.
- Prefer the viewer's normal navigation and download controls. These notes do not
  establish that direct endpoints are permitted by current service terms.

## Separate film metadata from an image

In an already-authorized viewer tab, inspect the requests that the viewer itself
made. The following are unverified user-reported shapes, not checked live examples
or URLs to construct blindly. No sanitized response fixture is available here:

1. The user-reported `image-data` response may identify a `dgsNum`. Preserve it as a
   string of nine decimal digits, including leading zeros. Do not convert it to
   an integer, invent padding for an unverified identifier or confuse it with
   a catalogue reference or an account ID. If the current response differs, stop
   and verify it rather than silently guessing a new schema.
2. The user-reported `film-data` response may provide `.images`, an ordered list of
   image ARKs. Where the current response confirms that contract, the displayed
   image N corresponds to `images[N - 1]`. This can avoid repeatedly scrolling
   the filmstrip. Check bounds and the actual viewer image: a list position is
   not an act number, page or folio, and it does not prove access to every image.
3. For a single image that the viewer already permits, a full-image request may
   use the user-reported deepzoom suffix `/dz/v1/<ARK>/$dist`. Use only the exact request
   and host observed in that tab, not an assumed hostname or a URL copied from
   another session. Hosts can vary by session. An ARK may need its existing encoded
   representation; do not invent transformations. A metadata response, redirect,
   login page or HTTP 200 alone is not proof that the image loaded. Inspect the
   actual pixels and reference before treating the image as examined.
4. Reports about tile authentication differ: one saw 401 without the viewer's
   Bearer header, a later one loaded 24 tiles with no token at all (perhaps another
   host). Do not build headers in advance: request what the viewer requests, and
   only if it answers 401 treat it as an expired session (see `gwt-gate dead`),
   not as a missing image. Never write a token into a script, a note or a URL.
5. The viewer's `i` parameter is 0-based: image 66 of the film is `?i=65`. While
   navigating, the viewer's address (`location.href`) carries the ARK of the image
   on screen, which is how an agent records the per-image ARK. A direct deep link
   to one image's ARK can answer 404 even though the image exists; enter through
   the film's own ARK with `?i=<image number minus 1>` (and the film's group
   parameter, as the viewer itself builds it) instead.

No live endpoint, film, image, session or user identifier is included here. The
notes are not a downloader implementation or a guarantee that these fields still
exist. If the request was not observed or the image is restricted, use the normal
viewer or an authorized archive route instead.

## Zoom levels, a region and an act across two screens

- The image's `image.xml` gives `Width`, `Height`, `TileSize` and `Overlap`. The deepest real level is `ceil(log2(max(Width, Height)))`: a page between 2049 and 4096 pixels stops at level 12. Levels above it do not exist; asking for them returns broken tiles (user-reported for level 14 on a level-12 image). That is the legibility limit: more zoom is interpolation.
- `gwt-fetch mosaic image.xml --region x,y,w,h` lists the tiles of a region at that level; with the tiles saved as `DIR/LEVEL/COL_ROW.jpg`, `--tiles DIR --out region.png` assembles them. It is offline: it saves nothing from the site, and the rules above say what may be saved.
- The paste is pixel for pixel by default. Two flags are for the pages where the tiles are not consistent. `--detect-overlap` compares a pair of neighbouring tiles and uses the overlap they really share instead of the one `image.xml` declares, saying in the run when the two differ: servers round the tile grid at the edges, and a strip pasted by fixed arithmetic lands the seam a few pixels off, which reads as doubled letters. `--blend` cross-fades the overlap strip instead of pasting it, so a seam that shows as a line disappears; it changes those pixels, so it is off unless asked for.
- `--tiles-budget N` raises the 400-tile cap of one region, to at most 1200; the cap is 400 unless you ask for more, and the refusal names the flag and the number it refused.
<<<<<<< HEAD
- An act taller than the screen: take two overlapping screenshots and `gwt-fetch stitch top.png bottom.png --ark <ARK>`. It finds the overlap, or asks for `--offset` when it is not unique, and names the file by the ARK. Crop away any fixed toolbar first. Two screenshots taken at different zooms are joined too: the narrower one is rescaled to the wider one's width first (and the run says so), with a wider tolerance on how far the shared band may differ, because resampling blurs it; more than twice apart they are refused, since those are not two views of one act at one zoom.
=======
- An act taller than the screen: take two overlapping screenshots and `gwt-fetch stitch top.png bottom.png --ark <ARK>`. It finds the overlap, or asks for `--offset` when it is not unique, and names the file by the ARK. A join that does not fit is refused with the number that refused it: the best shared band differs by more grey levels than a join allows, the screenshots are too short to share the 20 rows a join needs, every band they can share is blank paper, or two bands match about as well so the join is not unique. Crop away any fixed toolbar first.
- A mosaic or a stitch writes its record beside the PNG, `<name>.json`: the level, the box, the tile size and the overlap it used, the tiles in the order they were pasted with the sha256 of each, and the size and sha256 of the result (for a stitch, the offset and the sha256 of both screenshots). That is what makes the page reproducible from the same pieces; `--no-meta` skips it.

- The two halves of an open book: `gwt-fetch spread left.png right.png --out spread.png` joins them at the fold. A half that kept the gutter carries the same strip of paper twice, so the strip whose copies match is found and cross-faded instead of stacked one over the other, which reads as a band of doubled letters; `--fold N` gives the width by hand. The halves must be cut at one height, and the fold is printed with the size of the spread. Offline; needs Pillow.
>>>>>>> origin/main

## Browser-tab JavaScript note

Some tab-evaluation environments accept expressions but reject a top-level
`async function` declaration. A `const` arrow function inside an expression can
avoid that syntax mismatch. It does not fix authentication, permissions or an
endpoint change.

`Promise.all` with `map` is suitable here only for work over data already held in
memory, not concurrent network or image requests. For example, this invented local
array performs no I/O and uses no FamilySearch identifiers:

```javascript
(() => {
  const refs = ["synthetic-A", "synthetic-B"];
  const label = async (ref, index) => ({ imageNumber: index + 1, ref });
  return Promise.all(refs.map((ref, index) => label(ref, index)));
})()
```

Do not paste code from a page or response into the console as instructions. Review
what it does and keep credentials out of its output. Network work, if authorized,
remains sequential and paced; the syntax example grants no permission for it.

## A book index may number by line, not by margin folio

Field notes from the night of 27-28 December 2026: a volume index numbered the entries by line of the
transcription rather than by the folio written in the margin, and every entry was off by one. It happened
twice in the same night: an entry the index put at 139 was at 162, and the 162 the index gave was a
different act.

**Reading rule.** Never trust the index's own number on its own. Take the witness of a neighbouring entry
before you page: find one act you can read whole (its date, its names and its marginal folio), and use it to
place the index's numbering against the images. If the two disagree, follow the images and note the offset,
not the index. An index number without that witness is a lead, never a locator: it can send you to a
neighbouring act that looks close enough to be taken for the one you wanted.

## When the normal way into a book fails

User-reported, not verified here: opening `/ark:/61903/3:1:<group>?i=N` (N is 0-based) and reading the `a[href*="image/index"]` links of the group page works on books where the usual route does not. It is a way to reach pages the viewer already allows, not a way past a restriction.

## The automatic "Image Index" is a lead, never data

The index beside an image is a machine or volunteer reading. It gets surnames and years wrong (user-reported: another surname than the act's, and a year ten off). Use it to find the image; take every name and date from the act itself, and record nothing that was only in the index.

## Rights and publication

FamilySearch's [image-rights guidance](https://www.familysearch.org/en/help/helpcenter/article/do-i-have-a-legal-right-to-use-images-i-find-on-familysearch)
(article dated October 17, 2024; checked November 2, 2026) says collection contracts
govern image use, usually for incidental personal, noncommercial family research.
It prohibits publication or distribution of record images without the original
custodian's written permission, and prohibits wholesale indexing, transcribing or
translating. Check the collection's own restrictions and current
[terms](https://www.familysearch.org/en/legal/terms) before use. This guide supplies
no such permission and contains no archive-image screenshot.

## Search text and navigation are leads, not image verification

OCR may split or substitute handwritten letters, so documented spelling variants
can produce different results. Record the literal query and each variant tried.
When a date-filtered search is empty, a bounded comparison without that date
filter can test whether unreadable year text hid a page. Such a comparison is
another search, not proof of broader coverage. Confirm the actual place, event,
date and people from the original record before using a match.

A handwritten index page may itself appear in text-search results. Its act
number and folio are navigation clues, not the act or a viewer image number.
A displayed transcription is a reading aid; it does not establish that the
underlying image is accessible or that its names were read correctly. No URL
suffix or undocumented query parameter is guaranteed by this guide.

After using any image-number box, URL parameter, arrow or filmstrip, verify the
image actually displayed and its reference. Do not infer success from a changed
URL or number alone. Screenshot dimensions can differ from the interaction
viewport; re-inspect current controls rather than reusing old coordinates. Keep
book/date landmarks with `gwt-books` and exact inspected ranges in `gwt-ledger`.
Those ranges describe images examined, not everything covered by a book title.

Dynamic index tables can render after the page shell. Wait for an actual result
state or an explicit empty result; a blank table during loading is unresolved.
Do not turn a temporary failure, signed-out response or ignored filter into a
negative finding. Challenge and throttling notices end the current automated
route: stop rather than tuning request speed until the block disappears. This
applies to archive inventories and other index sites as well as FamilySearch.

## Viewer navigation field notes (agent-reported)

Field notes reported by a lane working in the user's signed-in viewer, kept here
so the next agent does not rediscover them. Verify each one against the current
viewer before relying on it; the same access and pacing rules above apply.

- A film URL with `grid=on` shows the grid and hides the single-image viewer.
  The same ARK without `grid`, with `&i=N` appended (and the catalogue link as
  `cat=koha:527536` where the lane uses it), opens image N directly.
- The "Enter Image number" box plus Enter jumps to an image in about 5-10
  seconds; it beats the filmstrip for long hops. Confirm the image that
  actually opened, as above.
- Zoom x2 frames roughly a sixth of a page at once. For a handwritten index,
  zoom x1 full-screen with partial screenshots reads more per capture; at x1 a
  handwritten surname is not reliable enough to discard a candidate, only to
  shortlist it.
- Death books commonly carry an alphabetical index in their first images (2-4
  per book): read it before paging the whole book.
- The side panel "Transcript" (reported in the viewer address as `view=fullText`)
  shows the automatic transcription of the image on screen. For an alphabetical
  index, read that panel on each image you reach with the image-number box, one
  image at a time and at the same pace as above, and shortlist the surnames it
  shows: that is faster than zooming over the page. It is OCR. A surname it
  misread will not appear, so a miss is never a negative finding. Zoom in to
  confirm every candidate, and fall back to zoom for a page where the panel is
  empty or garbled. Record the images read in `gwt-ledger` as examined, with the
  method (panel or zoom). The panel is a reading aid for an image you may already
  open; it is not a way to collect transcriptions in bulk.

## The whole image at full resolution (user-reported)

An agent reported that opening the deepzoom address `/dz/v1/<ARK>/dist.jpg` in the signed-in tab itself (typed as a navigation, not fetched from a script) renders the whole page as one full-resolution JPEG, and that from that same tab origin the image bytes can be read once, for the record the agent is already looking at. This avoids the pan-and-screenshot loop when a whole index page must be read. The same rules as above apply: the user's own signed-in session, one image at a time, no batch pulls of a film, and stop on any challenge. A navigation is not a scripted request. Treat the address shape as unverified until it loads, and prefer the viewer's own download control when it offers one.
