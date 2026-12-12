# gwt-coverage

A shared log of which book images have been read, so parallel agents do not open the same pages twice. One TSV row per book and image range, written before the agent moves on.

Standard library only. `gwt-coverage seen --file LOG --book TEXT [--ark ID] [--images 60-80]` is read before opening a book and lists every row for that book whose image range overlaps; it exits `1` when none does. `gwt-coverage add --file LOG --branch B --book TEXT --ark ID --images 69 --years 1794 --place P --result finding --agent NAME` appends a row. `gwt-coverage convert` with a missing `--from-file` prints one line on stderr and exits `2`.

The columns are `rama`, `libro`, `ark_o_item`, `vue_imagen`, `años`, `comuna`, `hallazgo_o_vacio`, `fecha`, `agente`. `--result` takes `finding`, `empty`, `blocked` or `partial` (or the log's own `hallazgo`, `vacio`, `bloqueado`, `parcial`). Writers hold a file lock, an exact repeat is not written twice, and tabs and line breaks inside a field are replaced by spaces. `gwt-coverage convert --from-file OLD --to-file NEW` moves a log from the first column order (date and agent first, with a note column) to this one.

For ranges with several readers and double-reading rules, use [gwt-ledger](ledger.md) `scan`.
