---
title: "Check a transcription against its OCR text: gwt-fiel"
description: "Test each field you read, such as a name or a parent, against the words in the saved OCR window, and list which fields the text does not support."
---

# gwt-fiel: check a reading against its OCR window, field by field

Use `--card` for words you read in the OCR window. The checker ignores accents, case and word order. Each field needs at least one word longer than two characters, and every such word must appear as a whole word in the window. For example, `Ana` does not match `Juliana`. A match tells you that the words occur in the window. You still need to check which person they describe.

Declare deductions such as a date computed from “the day before” with `--deducido`. The checker lists them separately as `DEDUCIDO` and skips the word check for those fields.

```bash
gwt-fiel --win window.txt \
    --card "nombre=Juliana Exemple Quarnel" --card "padre=Pablo" --card "madre=Dolores Xigrel" \
    --deducido "fecha=30 enero 1911 (dia del acta; fallecio el dia anterior)"
```

Exit 0 when every `--card` field is supported, 1 when any field lacks support and 2 for unreadable input, no fields or a field missing its name or value.

```
SOPORTADO     nombre = Juliana Exemple Quarnel
SOPORTADO     padre = Pablo
NO-SOPORTADO  madre = Dolores Xigrel
DEDUCIDO      fecha = 30 enero 1911 (dia del acta; fallecio el dia anterior)

3 campos contra OCR: 2 soportados, 1 sin soporte; 1 deducidos declarados
```

Run it on a reading before the reading reaches anyone who writes to the tree; the gate is only as good as the window, so keep the OCR window with the card. Offline: it reads the window file and nothing else, and writes nothing.
