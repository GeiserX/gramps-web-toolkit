---
title: "From a URL to a cited crop: the whole chain"
description: "Route a public URL, save the views, measure the folder, cut the piece and read the citation out of its manifest row, then cut the same box again and compare checksums."
---

# From a URL to a cited crop

A citation that says "the act is on view 7" costs the next reader the whole search again. This page walks the chain the toolkit makes instead: one public URL becomes a saved view, the saved view becomes a piece, and the piece leaves a row that names its box, its source, the processing and two checksums. Anyone can then cut the same box again and hold the same bytes.

Every step is a command, every command is offline unless it says otherwise, and each one leaves its record in a `manifest.tsv` beside the files. The example is invented: the image, the URL and the names are made up, so the commands can be run as they stand.

## 1. Which command reads this URL

Routing is advisory and contacts nothing: it says which documented command reads a URL, not that the archive will serve it.

```
$ gwt-fetch archive-route https://www.archives41.fr/ark:/57457/vta1234abcd/manifest
{"perfil": "ad41", "modo": "lector_con_control_de_acceso", "comando": "gwt ad41 view", "acceso_verificado": false, "fallback": false}
```

`acceso_verificado: false` is the point: the route is a plan, and `ad41` checks the manifest and each image itself before anything is written.

## 2. Save the views

This is the one step that needs the network, so the invented URL above will not serve anything. With a real manifest the download writes one file per canvas and a row for each, and `--list` first is free:

```
$ gwt-fetch iiif https://www.example-archive.test/ark:/00000/demo0001/manifest --list
1  Vue 1  f1
2  Vue 2  f2
$ gwt-fetch iiif https://www.example-archive.test/ark:/00000/demo0001/manifest --out /tmp/demo/reg --max 2000
```

A refused answer is never written over a view: what arrives is checked, and an HTML body or a challenge image under an image name is refused, not saved as a blank page.

## 3. Measure the folder before reading it

```
$ gwt-fetch viewmap --folder /tmp/demo/reg
file	bytes	ratio_to_median	flag
0007_vue.jpg	18224	1.000	
```

The ratio is to the folder's own median, so a page that is a tenth of the others is flagged `suspect_blank` and a refusal is flagged `refused`, which is a different thing: nothing was served, so the view is unread.

## 4. Cut the piece, with the processing written down

A box as fractions of the page needs no pixel arithmetic, and the processing travels in the piece's name so a processed piece never passes for the plain cut.

```
$ gwt-fetch crop /tmp/demo/reg/0007_vue.jpg --frac 0.05,0.15,0.9,0.25 --contrast 1.5 --max 1600
/tmp/demo/reg/0007_vue_frac-050-150-900-250_c1.5.jpg
```

## 5. The row is the citation

```
$ cat /tmp/demo/reg/manifest.tsv
file	label	image_url	manifest_url	sha256	fetched_at
0007_vue_frac-050-150-900-250_c1.5.jpg	crop 60,120,1080,200 of 0007_vue.jpg sha256:993eb169c2754d38df252fb969847e1402d0fb9051a109ef101f4c75183e2e9a _c1.5	0007_vue.jpg#xywh=60,120,1080,200		a4e2ae419110e93c946fb6ab0aafcd67da242b89e78c834b98e4f16583034e4d	2026-12-30T16:55:18Z
```

Read the row as five facts:

- `image_url` names the view and the box in that view's pixels: `#xywh=60,120,1080,200`. Cut from a piece again, the box is still expressed in the original's pixels, so one fragment always points at the same place.
- `label` names the source and the source's own checksum, so a piece says which file it came from and that file's bytes.
- `label` ends with the processing: `_c1.5` is the contrast. A plain cut has no tag.
- `sha256` is the piece's own checksum: the citation can be checked against the file, not only against the picture.
- `fetched_at` is when it was made.

## 6. Prove it again

The chain is worth nothing if a second reader gets another picture. Run the same cut into another folder and compare:

```
$ gwt-fetch crop /tmp/demo/reg/0007_vue.jpg --frac 0.05,0.15,0.9,0.25 --contrast 1.5 --max 1600 --out /tmp/demo/again
/tmp/demo/again/0007_vue_frac-050-150-900-250_c1.5.jpg
$ sha256sum /tmp/demo/reg/0007_vue_frac-050-150-900-250_c1.5.jpg /tmp/demo/again/0007_vue_frac-050-150-900-250_c1.5.jpg
a4e2ae419110e93c946fb6ab0aafcd67da242b89e78c834b98e4f16583034e4d  /tmp/demo/reg/0007_vue_frac-050-150-900-250_c1.5.jpg
a4e2ae419110e93c946fb6ab0aafcd67da242b89e78c834b98e4f16583034e4d  /tmp/demo/again/0007_vue_frac-050-150-900-250_c1.5.jpg
```

Two runs, one checksum. A different checksum from the same arguments means the source changed or the toolkit did, and that is exactly what a reader needs to know before trusting the citation.

## Run the whole local half yourself

Offline, with Pillow installed and nothing of anyone's tree involved:

```bash
mkdir -p /tmp/demo/reg
python3 - <<'PY'
from PIL import Image
im = Image.new("L", (1200, 800), 208)
im.paste(30, (120, 150, 1080, 210))
im.paste(60, (120, 260, 900, 300))
im.save("/tmp/demo/reg/0007_vue.jpg", quality=92)
PY
gwt-fetch viewmap --folder /tmp/demo/reg
gwt-fetch crop /tmp/demo/reg/0007_vue.jpg --frac 0.05,0.15,0.9,0.25 --contrast 1.5 --max 1600
cat /tmp/demo/reg/manifest.tsv
```

The checksums are the same on every machine that runs it, because the same box and the same recipe write the same bytes.

## What the chain does not claim

- A route is a plan, not access: `acceso_verificado: false` until a reader has actually been let in.
- A small view is a hint, not a blank page: confirm it before reporting a range as read.
- A refused view is unread, never empty.
- The row records what was done, not what the act says: the transcription and its reading belong in the tree, with this row as the way back to the image.
