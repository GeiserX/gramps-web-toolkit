---
title: "Log which register images were already read: gwt-coverage"
description: "Keep one shared table of the book images already read, with the years, place and result, so parallel agents do not open the same pages twice."
---

# gwt-coverage

A shared log of which book images have been read, so parallel agents do not open the same pages twice. One TSV row per book and image range, written before the agent moves on.

Standard library only. `gwt-coverage seen --file LOG --book TEXT [--ark ID] [--images 60-80]` is read before opening a book and lists every row for that book whose image range overlaps; it exits `1` when none does. It also lists, and exits `0` for, rows whose image range is empty or not a number or range: such a row may or may not cover the images asked for. So exit `0` alone does not prove the pages were read; check the listed ranges. `gwt-coverage add --file LOG --branch B --book TEXT --ark ID --images 69 --years 1794 --place P --result finding --agent NAME` appends a row. `gwt-coverage convert` with a missing `--from-file` prints one line on stderr and exits `2`. A log that cannot be read (a folder, a file that is not UTF-8 text, a cell over the csv size limit) exits `2`, never `1`. `add` follows the same rule: it reads the log first to skip a row that is already there, so a log it cannot read exits `2` and gets no new row.

The columns are `rama`, `libro`, `ark_o_item`, `vue_imagen`, `años`, `comuna`, `hallazgo_o_vacio`, `fecha`, `agente`. `--result` takes `finding`, `empty`, `blocked` or `partial` (or the log's own `hallazgo`, `vacio`, `bloqueado`, `parcial`). Writers hold a file lock, a repeat is not written twice (same `libro`, case ignored, and the same `ark_o_item`, `vue_imagen` and `hallazgo_o_vacio`; another `rama`, `agente`, date, years or place does not make it a new row), and tabs and line breaks inside a field are replaced by spaces. `gwt-coverage convert --from-file OLD --to-file NEW` moves a log from the first column order (date and agent first, with a note column) to this one.

For ranges with several readers and double-reading rules, use [gwt-ledger](ledger.md) `scan`.
