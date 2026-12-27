---
title: "Check a genealogy post for private details: gwt-blog"
description: "Turn a find sheet and its image crops into a local Markdown draft, and check it for recent years and for the names of living people you list."
---

# gwt-blog

`gwt-blog` checks a JSON find sheet and its image crops, then writes a local Markdown draft marked **BORRADOR**. It runs offline using the Python standard library. It has no publishing command and makes no changes to the tree.

```sh
gwt-blog borrador --ficha hallazgo.json --recortes dir/ --salida borrador.md [--vivos vivos.txt] [--umbral 1900]
gwt-blog revisar  --ficha hallazgo.json --recortes dir/ borrador.md [--vivos vivos.txt] [--umbral 1900]
```

Run `revisar` after editing the draft. Use the same sheet, crops, living list and year threshold for both commands. Both exit `0` when checks pass, `1` for validation problems and `2` for input or output errors such as an unreadable file or missing required block. A failed validation leaves any existing draft in place.

## The find sheet

Supply one JSON object with unique field names. It needs four blocks and accepts an optional index entry.

- `titulo` holds the title.
- `buscaba` describes what you looked for.
- `leido` lists at least one source. Each source needs `signatura` (shelf mark), `libro`, `imagenes` (image span) and `ark`.
- `descubierto` lists at least one reading. Each needs a unique `id` made of letters, digits, underscores, dots or hyphens. Reserve `indice` for the index. Supply `texto`, `tipo` (such as baptism or burial), `fecha`, `nivel` (`alta`, `media` or `baja`), `signatura`, `libro`, `imagen`, `ark`, `recorte` (crop file name), `leyenda` (caption) and `personas`. List each person with `nombre` and `fecha`, or use an empty list when nobody is named.
- Optional `indice` documents an index entry, for example when it disagrees with the act. Supply `texto`, `leyenda`, `signatura`, `libro`, `imagen`, `ark` and `recorte`.

## Reviewing the draft

The draft contains “Qué se buscaba”, “Qué se leyó”, “Qué se descubrió” and, when supplied, “El índice”. Each reading has a crop, caption, citation, reading level and closing `<!-- lectura:ID -->` marker. Each crop must be a regular file directly in the crops directory. Subdirectories and symbolic links are rejected. Image paths are relative to the draft.

Keep the **BORRADOR** warning line intact. Keep each crop on its own Markdown image line before its matching marker. Review rejects missing, repeated or unknown reading markers and crops moved to another reading.

Both commands check for four-digit years later than `--umbral` (default `1900`) and for names supplied in `--vivos`, one per line. The checks cover the sheet fields used for the post, named people and draft text, including edits. Name matching ignores case, accents and punctuation between words. Diagnostics identify reading numbers without repeating listed names.

Review the images, citations and wording privately before sharing. The tool cannot read text inside crops, recognize every date format or identify living people missing from your list. A passing check gives no permission to publish.
