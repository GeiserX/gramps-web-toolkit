---
title: "Check a transcription against its OCR text: gwt-fiel"
description: "Test each field you read, such as a name or a parent, against the words in the saved OCR window, and list which fields the text does not support."
---

# gwt-fiel: check a reading against its OCR window, field by field

A reading of an act (whoever made it) is a claim about a text. gwt-fiel is the gate that keeps the claim honest before it travels: every field passed with `--card` must be literally supported by the OCR window the reading came from, accents and case folded. A field that is a deduction (a date computed from "the day before", a surname carried from another act) is declared with `--deducido` and printed as `DEDUCIDO`, never mixed into the supported ones. One unsupported field fails the card, so a reading with invented data cannot pass unnoticed.

```bash
gwt-fiel --win window.txt \
    --card "nombre=Juliana Exemple Soler" --card "padre=Pablo" --card "madre=Martina" \
    --deducido "fecha=30 enero 1911 (dia del acta; fallecio el dia anterior)"
```

A field survives when its whole value appears in the window or, reordered, when every word of more than two letters does; a two-letter word alone is no support. Exit 0 when every `--card` field is supported, 1 when any is not, 2 on input it cannot use (a missing window file, or nothing to check).

```
SOPORTADO     nombre = Juliana Exemple Soler
SOPORTADO     padre = Pablo
NO-SOPORTADO  madre = Dolores Higuera
DEDUCIDO      fecha = 30 enero 1911 (dia del acta; fallecio el dia anterior)

3 campos contra OCR: 2 soportados, 1 sin soporte; 1 deducidos declarados
```

Run it on a reading before the reading reaches anyone who writes to the tree; the gate is only as good as the window, so keep the OCR window with the card. Offline: it reads the window file and nothing else, and writes nothing.
