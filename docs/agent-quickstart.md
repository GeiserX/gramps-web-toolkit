---
title: "Agent quickstart: is this person already in the tree?"
description: "A short guide for agents that read records: get the tools without installing them, ask a tree dump about a person, and pick the right command."
---

# Agent quickstart

Short guide for an agent that reads records and wants to know, before it writes anything down, whether a person is already in the tree. Everything on this page is offline and read-only except `gwt-read`, which reads one public site slowly and stops on any block. Nothing here writes to a tree: the person who runs the tree server is the only writer.

## 1. Get the tools without installing

```bash
git clone https://github.com/GeiserX/gramps-web-toolkit.git
cd gramps-web-toolkit
python3 acts/gwt_who.py --help          # Python 3.11 or newer, standard library only
python3 kinship/gwt_consulta.py --help
```

Each tool is one Python file that finds its neighbours by its own path, so it runs from the checkout. To get the `gwt-*` commands on your path instead, run `pipx install .` in the checkout (or `uv venv --python 3.11 && uv pip install .`). Update with `git pull` and install again.

## 2. Get a tree dump

Use a recent `gwt-check dump` file with private and possibly living people removed. Keep it outside the repository and any shared folder. The tools can print details from a raw dump. Check the date before using it to rule out a duplicate. `gwt-who` warns when the dump is over 24 hours old.

## 3. The question you ask most: is this person already there?

```bash
gwt-acts who --dump tree.json.gz --given "Isabel" --surname Zamora --year 1850 \
    --father "Hugo Zamora" --mother "Ines Gadro" --grandparents "Mateo Zamora; Clara Nieto"
```

The first lines are the verdict: `YA CONSTA`, `POSIBLE DUPLICADO`, `HOMONIMO` or `NUEVO`. Under it come the parents, partner, children and grandparents of each candidate, the families that have the declared parents, and whether each declared grandparent matches. Surnames match by sound and by variant (Corbelan, Corvelan and Corbela; Jorvel and Xorvel; Velmex and Belmex), and a given name matches when any of its words matches. Read the whole block, not only the first word: a `HOMONIMO` header can say another candidate is `YA CONSTA`. Details: [gwt-acts](acts.md#one-question-to-the-tree-gwt-who).

Run it from the checkout as `python3 acts/gwt_who.py --dump ...` if the command is not installed.

## 4. Other questions, one line each

| You want to know | Command | Page |
| --- | --- | --- |
| Is a person, a couple or a surname in the tree, with the acts cited | `gwt-consulta --dump D --persona "Name"` (also `--apellido`, `--pareja ID1 ID2`, `--ancestro ID --raiz ROOT_ID`) | [consulta](consulta.md) |
| Whether an act card is complete and who it is in the tree | `gwt-acts check CARDS --dump D` | [acts](acts.md) |
| Whether a marriage transcription sheet has gaps or repeats | `gwt-sheet check SHEET` | [acts](acts.md#checking-a-whole-marriage-sheet-gwt-sheet) |
| Which rows of a downloaded index are people already in the tree | `gwt-cross --dump D INDEX` | [cross](cross.md) |
| How well the rows of a record search fit a person in the tree | `gwt-rank FILES --given G --surname S` | [rank](rank.md) |
| The parents of a person whose baptism cannot be read, from the siblings' acts | `gwt-siblings --dump D --person ID --books BOOKS` | [siblings](siblings.md) |
| How two people, or the spouses of each family, are related | `gwt-couple couple D A B` or `gwt-couple couples D` | [couple](couple.md) |
| Which ancestors appear more than once | `gwt-collapse ancestors D ROOT` | [collapse](collapse.md) |
| Whether the Sosa numbers make sense | `gwt-sosa check D ROOT` | [sosa](sosa.md) |
| A fan chart of the direct ancestors | `gwt-fan --dump D --root I1 --out fan.svg` | [fan](fan.md) |
| How many independent acts stand behind a hypothesis | `gwt-independent --clues FILE` | [independent](independent.md) |
| A running register of clues, summed over every book | `gwt-clues add --file F ...` and `gwt-clues tally --file F` | [clues](clues.md) |
| How firm a "found nothing" is | `gwt-negative --negatives FILE` | [negative](negative.md) |
| Whether someone already ran this search | `gwt-ledger check --person P --source S --query Q` | [ledger](ledger.md) |
| What range of a book was read, and what is left | `gwt-ledger mark --ark ARK --image-from N --image-to M --reader LANE --result R --ref REF`; the gaps: `gwt-ledger query --ark ARK --total TOTAL` | [ledger](ledger.md#reading-marks-which-images-of-a-source-were-read) |
| Which gaps in the tree are worth searching next | `gwt-leads D` | [leads](leads.md) |
| A person's parents in an exported index | `gwt-fsindex INDEX --padre P --madre M` | [fsindex](fsindex.md) |
| Whether a date fits an age or a Republican date | `gwt-dates fits ...`, `gwt-dates r2g ...` | [dates](dates.md) |
| One search or one record on a public record site | `gwt-read SITE ...` | [read](read.md) |

Every command takes `--help`. The arguments above are the main ones, not all of them.

Example with an invented book identifier:

```sh
gwt-ledger --ledger reading-demo.tsv mark --ark ark:/fake/book-1 \
  --image-from 1 --image-to 12 --reader LaneA --result partial --ref index:invented-notes.txt
gwt-ledger --ledger reading-demo.tsv query --ark ark:/fake/book-1 --total 60
```

The ref prefix is a note, not a coverage filter. Check the individual `rows` and their refs before treating `covered` as proof that the full images were read. A reading for one name only still needs `--scope targeted:NAME`.

## 5. Rules that keep everyone safe

- Check first, search second: run `gwt-acts who` and, for a search another agent may have run, `gwt-ledger check`, before opening a site.
- Mark every reading when you close it: the book's own ARK, the exact inclusive image range and the result. The ARK still names the book when the site renumbers its views, so never log a view number in its place. Begin `--ref` with `index:` for an index, `margins:` for margins only, or `image:` for full images: one viewer can hold the index and the acts of the same book. Pages glimpsed only to locate a date are not a reading; never log the jumps as a read range. A margins-only reading also needs `--scope crop`: without it `mark` stores a full reading and `query` counts those images in `covered`.
- Read the dump only. Never write to the tree, never ask the tree server's API directly, never send a person's data to a site or a message.
- Keep the results private. Do not try to identify anyone who was redacted.
- `gwt-read` is slow on purpose and stops on a block (403, 429, a captcha, a cut connection). Stop with it, say so, and wait. Do not change address, profile or user agent to get round a block. On FamilySearch a block is never retried: stop and tell the person in charge.
- Put what you found in your own notes or in a card (`gwt-acts check`), not in the repository. Real names and real dumps never go into the repository or into a shared file.
