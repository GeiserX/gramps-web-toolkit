---
title: "Make an ancestor fan chart as an SVG file: gwt-fan"
description: "Draw a fan chart of one person's direct ancestors from a tree dump, with gaps and new ancestors marked and layouts made for a phone screen."
---

# gwt-fan

A fan chart of the direct ancestors of one person, as an SVG file. Offline and read-only, on a `gwt-check dump` file; standard library only.

```bash
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg --generations 14 --new new.txt --table fan.tsv
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg --mobile --generations 7
```

From a checkout, without installing: `python3 kinship/gwt_fan.py --help`.

## What the image shows

- The root is always in the centre. Ring 1 holds the parents, ring 2 the grandparents, ring 3 the great-grandparents, and so on. The parents drawn are parents by descent: a family whose link to the child is `Stepchild`, `Foster` or `Sponsored` is passed over, so the birth parents recorded after it are drawn. An adoptive family counts.
- Each cell is one place of the Sosa numbering (the father of n is 2n and the mother is 2n+1). The number is not written in the cell: hover over a cell for its Sosa number, or read it in `--table`. Rings 1 to 3 write the tree id first, then the name and the years; from ring 4 a cell writes the name and the years only, so the type can be larger. A cell that does not fit drops the years, then the name.
- The four lines of the grandparents have four colours, lighter ring by ring (the father in blue, the mother in violet at ring 1). The centre is grey.
- Amber: an ancestor named in `--new` (a text file of tree ids or Sosa numbers, one per line or separated by commas or spaces). A gap, a parent that is not in the tree while the child is, is dark grey with diagonal lines, so it is never read as a person.
- Two neighbouring cells of one line and ring differ a little in shade, a thin line separates the four grandparent lines, and every label has a faint outline in the opposite shade so small type stays readable.
- The top of the image carries its own legend: what a ring and a number are, the colour of each line named after its grandparent, the number of new ancestors and gaps, the direct ancestors known, a count per ring (known/possible, and +new), and the date of the dump.
- A person who is an ancestor along two lines (cousins who married) keeps one cell on each line, with the ascendants of both lines drawn. The second and later cells have a dashed border and name the same person again (the hover text says which number came first); they are not gaps. The legend counts them, and `--table` marks them `repetido=m` (m is the first number of the same person). A person who would be their own ancestor (a loop in the data) is left out of that line.
- Labels need room. Up to ring 9 a label is at least 9 px (24 px with `--mobile`); from ring 10 it may go down to 5 px in every layout, `--mobile` included (zoom the SVG to read it), and a cell too narrow even for that has no label. At 14 rings the cells of the last rings are only a few px wide, so use `--table` to read them. The outer margin is 2% of the chart radius (20 px at least), so the last ring is never cut at the edge.
- If the chart has more cells than the file limit (40000), the cells past the limit are not drawn, the legend says how many, and a warning goes to stderr. Use fewer `--generations`.
- The canvas is computed from the number of rings, so nothing is cut. Up to ring 9 a cell whose text would be smaller than 9 px (24 px with `--mobile`) is left blank; from ring 10 the limit is 5 px. Use `--table` or zoom the SVG for the full list.

For people who may be alive under the [gwt-siblings rules](siblings.md), the image and table show only the ID. One case is named: a person the tree calls possibly living only because the person has no events at all, in ring 4 or beyond (`--names-from`), when the nearest person below on the same line with a bounded birth date was born before 1900, even at the latest end of a date range. Nobody above that person can be alive. The cell is named, the table status is `sin fechas`, and there are no years to show. A person with any event, a private one included, keeps the rule of the tree, and so does everybody when no one below on the line has a birth year. A person marked private is never named this way.

## Options

| Option | Meaning |
|---|---|
| `--dump` | a `gwt-check dump` file, gzipped or not |
| `--root` | tree id of the person in the centre |
| `--out` | the SVG file to write (never the dump or the `--table` file) |
| `--generations N` | rings to draw, 1 to 20 (default 12) |
| `--auto` | read every known generation (up to 20) and draw one empty ring beyond the deepest known ancestor, so the next generation to search shows as a ring of empty cells; replaces `--generations` (an explicit `--generations` is ignored, with a warning on stderr); stderr also says how many generations were read and how many empty cells the extra ring has |
| `--new FILE` | ids or Sosa numbers to draw in amber |
| `--theme dark\|light` | dark (default) or light background |
| `--mobile` | a 1080 px wide image with type of at least 24 px up to ring 9; from ring 10 labels may be 5 px |
| `--names-from N` | ring from which that case is named (default 4; a number above `--generations` turns it off; 1 or more) |
| `--outer-from N` | from ring N on the cells are drawn in colour only, with no text (1 or more; default: off, every ring that fits a label keeps it). The names of those cells stay in `--table`. Useful past ring 10, where a cell is only a few px wide |
| `--table FILE` | every cell as TSV: sosa, id, name, years, status (`consta`, `sin fechas`, `vivo`, `nuevo` or `repetido=m`); tabs and line breaks in names become spaces |

## On a phone

With `--mobile` and up to 6 rings the chart is one image 1080 px wide. With more rings it writes one image per grandparent line (`fan-1.svg` to `fan-4.svg`, named after `--out`), each a quarter of the fan with the inner rings left out, so the cells stay large. Up to ring 9 names only appear where they fit at 24 px (from ring 10 at 5 px), so a quarter with 6 or 7 rings shows names for most cells and a deeper one leaves the farthest cells blank; the TSV from `--table` has the rest.

An SVG opens in any browser. To send a PNG, convert it with any SVG tool (for example `magick -density 100 fan.svg fan.png`).

Each generated image and the TSV need separate files. Before writing, the command checks all output paths, including mobile quarters, for collisions with each other, the dump and the `--new` list. It exits 0 on success and 2 for invalid input, conflicting paths or an output error.

### Full fan for a phone

`--compact` keeps every selected generation in one 1080 px wide image. It reduces the margin and replaces the long header with a short caption above the circle. If `--new` marks positions in one ring, the caption gives their count and generation, with the root counted as generation 1. When the selected depth exceeds the known ancestry, slim circles outline the empty outer rings without adding people. `--auto` still picks the depth from the tree. The branch colours and amber highlights stay the same. For a small batch (up to 12 new positions), amber dots keep narrow highlighted cells visible at phone size. Nearby positions share one numbered callout with a short line to the group; every selected cell remains amber. The long legend is still available in the default layout. For readable detail on deep lines, use `--mobile` instead or zoom into the SVG; `--table` still works with either layout.

Use `--root-label LABEL` with `--compact` only for a private export whose owner approved that label. It replaces the centre text and does not change or expose the root record. Without it, the normal rules about displaying the root apply.
