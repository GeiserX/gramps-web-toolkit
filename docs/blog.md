---
title: "Check a genealogy post for private details: gwt-blog"
description: "Turn a find sheet and its image crops into a local Markdown draft, and check it for recent years and for the names of living people you list."
---

# gwt-blog

`gwt-blog` turns a find into a draft blog post. An agent fills a find sheet (a JSON file) saying what was looked for, what was read and what was found, with a cropped image for every reading it cites. The tool checks the sheet and the crops, applies the privacy filter and writes a local Markdown draft marked **BORRADOR**. Nothing is ever published: publishing is manual and needs Marco's OK, so the tool has no export at all. Offline, standard library only; it touches neither the tree nor the network.

```
gwt-blog borrador --ficha hallazgo.json --recortes dir/ --salida borrador.md [--vivos vivos.txt] [--umbral 1900]
gwt-blog revisar  --ficha hallazgo.json --recortes dir/ borrador.md [--vivos vivos.txt] [--umbral 1900]
```

`borrador` writes the draft; `revisar` re-checks a draft after a human edited it. Both exit `1` and list every problem when anything fails, `2` on bad input (a sheet that does not parse, a missing block, an unreadable file), `0` when all is well.

## The find sheet

One JSON object with four blocks:

- `titulo`: the draft title.
- `buscaba`: what was looked for, in a sentence.
- `leido`: the sources read, each with `signatura` (shelf mark), `libro`, `imagenes` (the image span read) and `ark`.
- `descubierto`: the readings. Each reading carries `id` (unique in the sheet), `texto`, `tipo` (baptism, marriage, burial...), `fecha`, `nivel` (the level of reading: `alta`, `media` or `baja`), the citation (`signatura`, `libro`, `imagen`, `ark`), `recorte` (the crop's file name in the crops directory), `leyenda` (the caption) and `personas`: the people it names, each with `nombre` and `fecha`.
- `indice` (optional): the index entry's crop, for the stories where the index and the act disagree. Same citation rules as a reading: `texto`, `leyenda`, `signatura`, `libro`, `imagen`, `ark`, `recorte`.

## The rules it enforces

- Every reading has its crop: the file named in `recorte` exists in the crops directory, and the citation carries ark, image and shelf mark. A caption that cites a reading without its crop stops the draft, by design.
- Privacy filter, the strictest of both: no date past the threshold (default `1900`, set with `--umbral`) anywhere — a named person, a reading's date, or the free text of any block (`buscaba`, `texto`, `leyenda`) — and nobody on the living list (`--vivos`, one name per line; accents and case do not matter). When the filter fires it says which reading and which date, and no draft is written.
- The draft starts with a **BORRADOR** banner: do not publish without Marco's OK.
- `revisar` checks the edited draft still carries every reading's crop and its `<!-- lectura:ID -->` marker, no marker the sheet does not know, and no date past the threshold added while editing, plus all the rules above.

## The draft

Markdown with the fixed sections ("Qué se buscaba", "Qué se leyó", "Qué se descubrió", and "El índice" when the sheet carries an index entry), each reading as a paragraph, its crop as an image with its caption, and a citation line with its level of reading, ending in the reading marker. Show it to Marco as a private Instinct page marked BORRADOR; the text around the findings is the agent's to write.

Examples in the tests use an invented register and invented people.
