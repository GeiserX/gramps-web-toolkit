---
title: "Convert French Republican and old dates: gwt-dates"
description: "Convert Republican dates to Gregorian and back, read old months such as 7bre, get a birth range from an age, and date an act by its church feast."
---

# gwt-dates

Dates in French acts from 1792 to 1805 are Republican ("14 germinal an XIII"), and older acts write September as "7bre". Both are easy to misread and to convert by hand, and a day or a month off then gets copied into the tree. `gwt-dates` converts them by calculation, offline.

Standard library only. Run it as `dates/gwt-dates` or `python3 dates/gwt_dates.py`, or install the package for `gwt-dates`.

```sh
gwt-dates r2g "14 germinal an XIII"              # 1805-04-04
gwt-dates r2g "14 germinal an 13" --as-note      # 14 germinal an 13 = 04/04/1805
gwt-dates r2g "3 jour complementaire an II"
gwt-dates g2r 1805-04-04                         # 14 germinal an XIII
gwt-dates parse "30 7bre 1812"                   # 1812-09-30
gwt-dates parse "3 de marzo de 1805"             # 1805-03-03
gwt-dates header "auril 1683"                    # 1683-04
gwt-dates marriage --first-child 1881            # between 1878 and 1881
gwt-dates bef "14 germinal an XIII"              # bef 1805-04-04
gwt-dates age 1850-06-10 --years 63              # between 1786-06-11 and 1787-06-10
gwt-dates age 1850-06-10 --years 63 --months 2 --days 5   # 1787-04-05
```

- **Republican to Gregorian** reads the day, a month name (accents and case ignored) or "jour complémentaire" / "sansculottide", and the year in digits or Roman numerals (an I to an XIV).
- **The calendar as applied.** An I began on 22 September 1792. Years III, VII and XI had a sixth complementary day. The last day is 10 nivôse an XIV (31 December 1805). A date outside that span, a day 31, or a sixth complementary day in a common year is refused with exit 2.
- **`--as-note`** prints the "14 germinal an 13 = 04/04/1805" form that [`gwt-check republican`](check.md) reads back, so a note written with it passes that check. The test suite runs the notes of every regular month through `gwt-check republican` and finds no difference. **Limit:** `gwt-check republican` does not read the complementary days (`jour complémentaire`, `sansculottide`): a note for one is ignored, not checked. `gwt-dates` does convert them.
- **Old-style months**: `7bre` is September, `8bre` October, `9bre` November, `Xbre` and `10bre` December. Reading `9bre` as September moves the date two months. French and Spanish month names are read too.
- **A year starts on 22, 23 or 24 September.** An XIII began on 23 September 1804. Always convert; do not count from memory.

- **`header`** reads what a register writes at the top of a page: a month and a year ("mars 1683") or the year alone ("1681"), and prints `YYYY-MM` or `YYYY`. It knows the old spellings seen in headers of the 1600s (`auril` for April, `may` for May) and `7bre` to `Xbre`. It reads the header alone: a folio, a day or any other word makes it refuse (exit 2), so a day that belongs to an act is never taken for a page month. A header with a year but no month is a year anchor, not a month anchor: feed it to `gwt-viewmap alta --ano` as a year.
- **`marriage`** gives the years in which to look for a couple's wedding from the year their first child was born or baptised (`--first-child 1881` or `1881-05-02`): that year minus a lag of 0 to 3 years by default (`--lag 1-3` to change it, at most 20 years). It prints a range, `between 1878 and 1881`, never one date. It is a search window: a first child can belong to an earlier marriage, an older child can be missing from the books, and the couple can have married in another parish. A wedding the window does not find is not proof there was none. Godparents and their ages do not give a year, so they are not used.
- **`bef`** reads a date in any of the forms above (or `YYYY-MM-DD`) and prints it as `bef YYYY-MM-DD`. Use it for an issue date ("acte délivré le ..."): the act was issued on that day, so the event is before it, and [`gwt-acts`](acts.md) rejects an issue date that is not marked so.
- **`age`** gives a birth from the date of the event (`YYYY-MM-DD`, Gregorian) and the age the act states. With years only it prints the range the age allows, both ends included: a man aged 63 on 10 June 1850 was born from 11 June 1786 to 10 June 1787. With `--months` and/or `--days` it prints one date, counting back years, then months, then days. It refuses a day that does not exist (29 February with a whole number of years back, 31 March minus a month) a negative age and an age that goes back before year 1 (exit 2, no date): decide those by hand. An age in an act is what the priest or the clerk wrote; it is often rounded, so treat the result as a lead, never as the birth date.

- **`fits`** says whether a baptism or birth date agrees with the age a death or burial act states: `gwt-dates fits 1751-01-25 1819-03-10 --years 68` prints `fits: ...` and exits 0, or `does not fit: ...` with the gap in days and exits 1. The birth may fall up to 60 days before a baptism (`--baptism-lag`), and a burial may follow the death by up to 3 days (`--death-lag`). `--months` and `--days` work as in `age`. A fit is a lead that the two acts may be one person, never a proof: many people share a surname and an age. A miss can be a rounded age, so read the death act again before you decide.

Exit 0 on success (for `fits`, 1 when the dates do not fit), 2 on a date it cannot read or that does not exist.

## gwt-calendario: liturgical feasts by calculation

An act dated "domingo de Ramos de 1783" or "le dimanche de Pâques" is dated by a feast. `gwt-calendario` computes the Gregorian Easter from 1583 on and gives the date of the movable feasts around it (Ramos, Jueves and Viernes Santo, Ascensión, Pentecostés, Trinidad, Corpus, Cuasimodo, the carnival Sundays, Advent), of the fixed feasts an act names (Candelaria, San José, San Juan, Santiago, Asunción, Todos los Santos, Navidad, ...), in Spanish and French names, and names the feast of a given day.

```
gwt-calendario pascua 1783     -> 1783-04-20
gwt-calendario movil "domingo de ramos" 1783
gwt-calendario dia 1783-04-20  -> pascua de resurreccion
```

`--juliana` switches to the Julian computus for registers before the Gregorian reform; the date then comes out in the Julian calendar, as the scribe wrote it. A Gregorian year before 1583 is refused. Offline, by calculation only.

## Check a landmark written with an old-style month

`gwt-dates review-landmark JSON` checks one saved book landmark against the checked literal of that same entry or header. It reuses the existing old-style date parser. It does not change the date, any reading order, or a negative search.

```json
{
  "schema_version": 1,
  "recorded": {"book":"DEMO-B","edition":"DEMO-E","section":"DEMO-S","anchor":"A-3","image":42,"role":"entry",
               "date":"1812-07-30"},
  "reading": {"book":"DEMO-B","edition":"DEMO-E","section":"DEMO-S","anchor":"A-3","image":42,"role":"entry",
               "literal":"30 7bre 1812","calendar":"gregorian","whole_date_checked":true}
}
```

The example returns `review-date` and the read month `1812-09`. The tool only returns this cue for a discrepancy confined to the month. Give both records the same opaque book, edition, section, view and anchor identifiers. Enter just the complete date read, not an act transcription. `entry` needs a precise saved day and a complete day/month/year literal; `header` treats a month and year as exactly that, never as a claimed day. A compatible reading returns `compatible`. Another entry or calendar, partial reading, additional dates, uncertain text, or a precision mismatch returns `insufficient`, without suggesting a resolved date. The literal is not echoed. A valid manifest always returns JSON and exits 0; malformed input exits 2 with no JSON.


## Compare two calendars written in the same act

`gwt-dates dual-date JSON` compares the two independently read, complete dates that an act gives for one fact. It uses the existing Republican and Gregorian converters and keeps both sides of the comparison. It does not choose a date, change a landmark or infer chronology from one date alone.

```json
{
  "schema_version":1, "same_act_verified":true,
  "republican":{"role":"marriage","literal":"14 germinal an XIII","exact":true},
  "gregorian":{"role":"marriage","literal":"4 avril 1805","exact":true}
}
```

The result is `agree` because both indicate 1805-04-04. A difference is `review-disagreement`, with both interpreted Gregorian days and no preference. Check that the two clauses describe the same fact, not a birth and a baptism or a death and a burial. Roles are `birth`, `baptism`, `marriage`, `death`, `burial` and `registration`. If the pairing is not verified, the roles differ, one date is incomplete or doubtful, or one literal does not parse, the result is `insufficient` and supplies no interpreted date. The command does not echo the literals. Valid input returns JSON and exits 0; malformed input exits 2 with no JSON.

## Check a written double year against a local March 25 convention

`gwt-dates dual-year JSON` checks notations like `1731/32` only against a documented convention supplied by the reader. It does not assume a place followed this rule, change the Julian or Gregorian calendar, or write a date.

```json
{
  "schema_version":1,
  "reading":{"book":"DEMO-B","edition":"DEMO-E","calendar":"julian","literal_year":"1731/32",
             "month":2,"day":18,"exact":true},
  "convention":{"book":"DEMO-B","edition":"DEMO-E","calendar":"julian","new_year":"march-25",
                "effective_from":"1700-01-01","effective_to":"1749-12-31","evidence_verified":true}
}
```

The effective bounds use the **new-year numbering in the stated calendar**, so their year and the read year's comparison use the same convention. An exact consecutive pair within the attested interval is compatible only before March 25. The example returns both interpretations (`1731`, `1732`) and leaves the calendar Julian; it does not produce a Gregorian date. A nonconsecutive pair or a date from March 25 onward in that attested scope returns `review-disagreement`. Unknown or differing scope, a doubtful literal, an invalid day for that calendar or an uncovered interval returns `insufficient`, with no guessed year. Valid input returns JSON and exits 0; malformed input exits 2 with no JSON.

## Supplemental search windows

`gwt-dates search-windows JSON` reads a local manifest. It keeps the event window and earlier search windows from the input and supplies only supplemental research priorities. It never writes a record, a queue entry or a reading mark. It emits no source text and treats a late filing or roster absence as evidence to look in a series, not proof of an act or a date of death.

The manifest has `schema_version: 1`, a `target` object and a `signals` list. The target contains `target_key`, `act_kind` (`birth`, `baptism`, `marriage`, `death`, `burial`), `direct_status` (`confirmed`/`unresolved`), `event_window` (`null` or `act_kind`, `from`, `to`, `evidence_id`) and `prior_search_windows` (list of objects with `kind`, `from`, `to`, optional `series_id` and `evidence_id`). IDs are opaque exact identifiers, not names, paths or URLs. Dates retain the supplied Gregorian `YYYY`, `YYYY-MM` or `YYYY-MM-DD` precision.

All signals specify `rule`, `evidence_id`, `identity_status` (`confirmed`/`unresolved`) and boolean `linked_to_target`. The signal-specific fields are:

- `late-filing`: boolean `delay_attested` and `registration_window` (`null` or `from`, `to`, `series_id`). An attested registration starting after the latest possible date of the same event adds a `registration` window. An uncertain filing date, overlapping ranges, a missing documentary cue or a birth window under a death target does not.
- `roster-transition`: `observed_before` and `observed_after` (dated observations or `null`); booleans `same_perimeter`, `coverage_complete`, `present_before`, `household_persists`, `continuity_expected`; `household_identity` (`confirmed`/`unresolved`), `absence_scope` (`person`, `whole-household`, `unknown`) and `corroboration` (`widowhood-change`, `other-checked`, `none`). A targeted disappearance while a confirmed household persists, with comparable rosters and supporting context, adds `search-priority` for a death or burial. A move, missing pages, a change of perimeter or the absence of an adult with no corroboration does not.

The returned arrays `proposed` and `held` distinguish suggested windows and reasons for abstaining. A window covered by the union of overlapping or contiguous planned windows of the same kind and series is held as `already-planned`, not called negative or complete. A real gap still needs review. A roster window wholly outside the existing range for the same act is returned under `held` with both its proposed window and the conflict reason; the event window stays unchanged. Earlier routes remain in the result. Invalid JSON, invalid dates or conflicting evidence IDs exit 2, without a partial report. This tool consumes reader attestations, not independent proof that those attestations are correct.
