---
title: "Agent quickstart: is this person already in the tree?"
description: "A short guide for agents that read records: get the tools without installing them, ask a tree dump about a person, and pick the right command."
---

# Agent quickstart

Short guide for an agent that reads records and wants to know, before it writes anything down, whether a person is already in the tree. `gwt-ledger add` and `mark` write only to a local ledger. `gwt-read` reads one public site slowly and stops on any block; the other commands work offline. Nothing here writes to a tree: the person who runs the tree server is the only writer.

## 1. Get the tools without installing

```bash
git clone https://github.com/HALCONDEORO/gramps-web-toolkit.git
cd gramps-web-toolkit
python3 acts/gwt_who.py --help          # Python 3.11 or newer, standard library only
python3 kinship/gwt_consulta.py --help
```

Each tool is one Python file that finds its neighbours by its own path, so it runs from the checkout. To get the `gwt-*` commands on your path instead, run `pipx install .` in the checkout (or `uv venv --python 3.11 && uv pip install .`). Update with `git pull` and install again.

### Tools for images: do not rebuild them

Before cutting tiles by hand or with ImageMagick, use these (same checkout, or `gwt-*` once installed): `gwt-film` (image numbers from verified anchors), `gwt-fulltext` (FamilySearch full-text addresses and transcript checks), `gwt-ad37` and `gwt-ad41` (archive addresses), `gwt-fetch crop` (boxes, grids, halves) and `gwt-fetch locate` (where a word is). A page looked at whole comes back shrunk to about 1300 px wide, so the reading unit is a crop: cut the box, check the magnification it prints, and hand the pieces over a few at a time ([read a word at its own size](reading-at-own-size.md)). Evidence crops for an act are not assembled by hand either: `gwt-act-packet acts.tsv --root evidence/` ([act-packet](act-packet.md)) resolves each image and crop and writes the review table. `gwt-install-doctor` checks an install.

## 2. Get a tree dump

Every question below reads a `gwt-check dump` file (JSON, gzipped or not). Ask for the dump without living people (`tree-sin-vivos`, living people hidden). The tree server makes it in batches, not on a fixed schedule. Any other dump may contain living people: the tools do not describe them, so do not use such a dump to look them up. A dump goes stale in hours: `gwt-who` prints its date and warns when it is more than 24 hours old. Ask for a new one rather than working from an old copy. Do not copy a dump into a repository or a shared place.

## 3. The question you ask most: is this person already there?

```bash
gwt-acts who --dump tree.json.gz --given "Isabel" --surname Zamora --year 1850 \
    --father "Hugo Zamora" --mother "Ines Gadro" --grandparents "Mateo Zamora; Clara Nieto"
```

The first lines are the verdict: `YA CONSTA`, `POSIBLE DUPLICADO`, `HOMONIMO` or `NUEVO`. Under it come the parents, partner, children and grandparents of each candidate, the families that have the declared parents, and whether each declared grandparent matches. Surnames match by sound and by variant (Corbelan, Corvelan and Corbela; Jara and Xara; Vidal and Bidal), and a given name matches when any of its words matches. Read the whole block, not only the first word: a `HOMONIMO` header can say another candidate is `YA CONSTA`. Details: [gwt-acts](acts.md#one-question-to-the-tree-gwt-who).

Run it from the checkout as `python3 acts/gwt_who.py --dump ...` if the command is not installed.

## 4. Other questions, one line each

| You want to know | Command | Page |
| --- | --- | --- |
| Is a person, a couple or a surname in the tree, with the acts cited | `gwt-consulta --dump D --persona "Name"` (also `--apellido`, `--pareja ID1 ID2`, `--ancestro ID`, `--homonimos`) | [consulta](consulta.md) |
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
| What range of a book was read, and what is left | `gwt-ledger query --ark ARK --total TOTAL --resume` | [ledger](ledger.md#shared-reading-index-offline) |
| Which gaps in the tree are worth searching next | `gwt-leads D` | [leads](leads.md) |
| A person's parents in an exported index | `gwt-fsindex INDEX --padre P --madre M` | [fsindex](fsindex.md) |
| Whether a date fits an age or a Republican date | `gwt-dates fits ...`, `gwt-dates r2g ...` | [dates](dates.md) |
| One search or one record on a public record site | `gwt-read SITE ...` | [read](read.md) |

Every command takes `--help`. The arguments above are the main ones, not all of them.

Example with an invented book and person. A name-index hit gives a lead, not a reading of any image.
Log the index search with `add`. Log a text-only pass over specific images with `--scope transcription`.
Use `--scope full` only after reading each original image in its entirety.

```bash
gwt-ledger --ledger reading-demo.tsv add --person "Nelia Example" --source familysearch \
  --query "Nelia Example baptism in Demo Parish" --result hit --evidence invented-index-note.txt
gwt-ledger --ledger reading-demo.tsv mark --ark ark:/fake/book-1 \
  --image-from 1 --image-to 12 --reader LaneA --result partial --scope transcription --ref text:invented-notes.txt
gwt-ledger --ledger reading-demo.tsv mark --ark ark:/fake/book-1 \
  --image-from 1 --image-to 8 --reader LaneB --result partial --scope full --ref image:invented-notes.txt
gwt-ledger --ledger reading-demo.tsv query --ark ark:/fake/book-1 --total 60 --resume
```

`covered` is 1–8. In `resume`, `pending_visual_after_transcription` is 9–12 and
`no_full_read_or_transcription` is 13–60. The index hit does not change these ranges. `--result partial`
describes the outcome, not the scope. The `--ref` prefix is a note; leaving out `--scope` defaults to
`full`. Use `--scope crop` for a crop or `--scope targeted:NAME` for a search of the image for one name
only. Check the logged scope and references before skipping any image.

## 5. Rules that keep everyone safe

- Check first, search second: run `gwt-acts who` and, for a search another agent may have run, `gwt-ledger check`, before opening a site.
- Mark every reading when you close it: the book's own ARK, the exact inclusive image range and the result. The ARK still names the book when the site renumbers its views, so never log a view number in its place. Log name-index searches separately; for image marks, set `--scope` for what you actually read, even if the same viewer holds the index and the acts. Pages glimpsed only to locate a date are not a reading; never log the jumps as a read range.
- Read the dump only. Never write to the tree, never ask the tree server's API directly, never send a person's data to a site or a message.
- Possibly living people appear only as an id. Do not try to work out who they are.
- `gwt-read` is slow on purpose and stops on a block (403, 429, a captcha, a cut connection). Stop with it, say so, and wait. Do not change address, profile or user agent to get round a block. On FamilySearch a block is never retried: stop and tell the person in charge.
- Put what you found in your own notes or in a card (`gwt-acts check`), not in the repository. Real names and real dumps never go into the repository or into a shared file.
