# gwt-fan

A fan chart of the direct ancestors of one person, as an SVG file. Offline and read-only, on a `gwt-check dump` file; standard library only.

```bash
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg --generations 14 --new new.txt --table fan.tsv
gwt-fan --dump tree.json.gz --root I0001 --out fan.svg --mobile --generations 7
```

From a checkout, without installing: `python3 kinship/gwt_fan.py --help`.

## What the image shows

- The root is always in the centre. Ring 1 holds the parents, ring 2 the grandparents, ring 3 the great-grandparents, and so on.
- Each cell is one Sosa number: the father of n is 2n and the mother is 2n+1. The number is written in the cell, with the name and the years where they fit.
- The four lines of the grandparents have four colours, lighter ring by ring (the father in blue, the mother in violet at ring 1). The centre is grey.
- Amber: an ancestor named in `--new` (a text file of tree ids or Sosa numbers, one per line or separated by commas or spaces). Dark grey: a gap, a parent that is not in the tree while the child is.
- The top of the image carries its own legend: what a ring and a number are, the colour of each line named after its grandparent, the number of new ancestors and gaps, the direct ancestors known, a count per ring (known/possible, and +new), and the date of the dump.
- A person who is an ancestor along two lines (cousins who married) keeps one cell on each line, with the ascendants of both lines drawn. The second and later cells have a dashed border and show `n=m` (their own number and the first number of the same person); they are not gaps. The legend counts them, and `--table` marks them `repetido=m`. A person who would be their own ancestor (a loop in the data) is left out of that line.
- If the chart has more cells than the file limit (40000), the cells past the limit are not drawn, the legend says how many, and a warning goes to stderr. Use fewer `--generations`.
- The canvas is computed from the number of rings, so nothing is cut. A cell whose text would be smaller than 9 px keeps its Sosa number only if that fits, and is left blank otherwise: use `--table` for the full list.

Possibly living people are never named: their cell shows only the id, in the image and in the table.

## Options

| Option | Meaning |
|---|---|
| `--dump` | a `gwt-check dump` file, gzipped or not |
| `--root` | tree id of the person in the centre |
| `--out` | the SVG file to write (never the dump or the `--table` file) |
| `--generations N` | rings to draw, 1 to 20 (default 12) |
| `--new FILE` | ids or Sosa numbers to draw in amber |
| `--theme dark\|light` | dark (default) or light background |
| `--mobile` | a 1080 px wide image with type of at least 24 px |
| `--table FILE` | every cell as TSV: sosa, id, name, years, status (`consta`, `vivo`, `nuevo` or `repetido=m`); tabs and line breaks in names become spaces |

## On a phone

With `--mobile` and up to 6 rings the chart is one image 1080 px wide. With more rings it writes one image per grandparent line (`fan-1.svg` to `fan-4.svg`, named after `--out`), each a quarter of the fan with the inner rings left out, so the cells stay large. Names only appear where they fit at 24 px, so a quarter with 6 or 7 rings shows names for most cells and a deeper one shows only the Sosa numbers; the TSV from `--table` has the rest.

An SVG opens in any browser. To send a PNG, convert it with any SVG tool (for example `magick -density 100 fan.svg fan.png`).

Exit code 0 when the image is written, 2 for a bad dump, an unknown root, a bad number of rings or an unreadable `--new` file.
