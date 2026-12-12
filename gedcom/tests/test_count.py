"""gwt-import-gedcom count: the counts of a file and the comparison of two. Every name is invented."""

import json

from gwt_gedcom import counts as counts_mod
from gwt_gedcom.cli import main
from gwt_gedcom.parse import read

TEXT = """0 HEAD
0 @I1@ INDI
1 NAME Luis /Zorvalo/
1 BIRT
2 DATE 1800
1 DEAT
2 DATE 1860
1 FAMS @F1@
0 @I2@ INDI
1 NAME Eva /Lenoir/
1 BIRT
2 DATE 1805
1 DEAT
2 DATE 1870
1 FAMS @F1@
0 @I3@ INDI
1 NAME Ana /Zorvalo/
1 BIRT
2 DATE 1930
1 FAMC @F1@
0 @I4@ INDI
1 NAME Living /Zorvalo/
1 FAMC @F1@
0 @I5@ INDI
1 NAME Pedro /Balmora/
1 BIRT
2 DATE 1700
1 DEAT
2 DATE 1760
0 @F1@ FAM
1 HUSB @I1@
1 WIFE @I2@
1 CHIL @I3@
1 CHIL @I4@
0 @F2@ FAM
1 HUSB @I5@
0 TRLR
"""


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text.strip() + "\n", encoding="utf-8")
    return str(p)


def test_a_file_is_counted_by_people_families_privacy_and_birth_year(tmp_path):
    c = counts_mod.count(read(write(tmp_path, "a.ged", TEXT)), 1922, 2026)
    assert c == {"people": 5, "families": 2, "families_with_both_spouses": 1, "families_with_children": 1,
                 "masked": 2, "placeholders": 0, "born_after": 1}


def test_a_person_written_as_living_is_a_placeholder_but_a_surname_alone_is_not(tmp_path):
    text = TEXT.replace("NAME Living /Zorvalo/", "NAME Living").replace("NAME Ana /Zorvalo/", "NAME Private //")
    c = counts_mod.count(read(write(tmp_path, "a.ged", text)), 1922, 2026)
    assert c["placeholders"] == 2


def test_the_birth_year_limit_is_exclusive(tmp_path):
    f = read(write(tmp_path, "a.ged", TEXT))
    assert counts_mod.count(f, 1930, 2026)["born_after"] == 0
    assert counts_mod.count(f, 1929, 2026)["born_after"] == 1


def test_a_person_with_no_death_born_long_ago_is_not_masked_but_an_undated_one_is(tmp_path):
    text = TEXT.replace("0 @I5@ INDI\n1 NAME Pedro /Balmora/\n1 BIRT\n2 DATE 1700\n1 DEAT\n2 DATE 1760\n",
                        "0 @I5@ INDI\n1 NAME Pedro /Balmora/\n1 BIRT\n2 DATE 1700\n")
    assert counts_mod.count(read(write(tmp_path, "a.ged", text)), 1922, 2026)["masked"] == 2
    undated = TEXT.replace("1 BIRT\n2 DATE 1700\n1 DEAT\n2 DATE 1760\n", "")
    assert counts_mod.count(read(write(tmp_path, "b.ged", undated)), 1922, 2026)["masked"] == 3


def test_count_prints_the_numbers_and_exits_0(tmp_path, capsys):
    assert main(["count", write(tmp_path, "a.ged", TEXT), "--this-year", "2026"]) == 0
    out = capsys.readouterr().out
    assert "5  people (INDI)" in out and "2  families (FAM)" in out and "people born after 1922" in out


def test_count_json_is_the_counts(tmp_path, capsys):
    assert main(["count", write(tmp_path, "a.ged", TEXT), "--json", "--this-year", "2026"]) == 0
    assert json.loads(capsys.readouterr().out)["people"] == 5


def test_compare_shows_both_sides_and_exits_1_when_people_or_families_differ(tmp_path, capsys):
    a = write(tmp_path, "a.ged", TEXT)
    b = write(tmp_path, "b.ged", TEXT.replace("0 @I3@ INDI\n1 NAME Ana /Zorvalo/\n1 BIRT\n2 DATE 1930\n1 FAMC @F1@\n", "")
              .replace("1 CHIL @I3@\n", ""))
    assert main(["count", a, "--compare", b, "--this-year", "2026"]) == 1
    out = capsys.readouterr().out
    assert out.splitlines()[0].split() == ["before", "after", "change", "count"]
    assert "5       4      -1  people (INDI)" in out


def test_compare_of_equal_counts_exits_0_and_a_change_elsewhere_alone_does_not_fail(tmp_path):
    a = write(tmp_path, "a.ged", TEXT)
    assert main(["count", a, "--compare", a, "--this-year", "2026"]) == 0
    rows = counts_mod.compare(counts_mod.count(read(a), 1922, 2026), dict(counts_mod.count(read(a), 1922, 2026), masked=9))
    assert not counts_mod.differs(rows)


def test_a_missing_file_is_one_line_and_exit_code_2(tmp_path, capsys):
    assert main(["count", str(tmp_path / "none.ged")]) == 2
    cap = capsys.readouterr()
    assert cap.out == "" and cap.err.startswith("gwt-import-gedcom: ")
    assert main(["count", write(tmp_path, "a.ged", TEXT), "--compare", str(tmp_path / "none.ged")]) == 2


def test_masked_uses_the_inclusive_cutoff_and_latest_possible_birth(tmp_path):
    for value, expected in (("1915", 1), ("1916", 2), ("BET 1800 AND 1990", 2), ("AFT 1800", 2)):
        ged = read(write(tmp_path, "range.ged", TEXT.replace("DATE 1930", "DATE " + value)))
        assert counts_mod.count(ged, this_year=2026)["masked"] == expected, value


def test_repeated_parent_pointer_is_one_spouse(tmp_path):
    ged = read(write(tmp_path, "repeat.ged", TEXT.replace("1 HUSB @I5@", "1 HUSB @I5@\n1 HUSB @I5@")))
    assert counts_mod.count(ged)["families_with_both_spouses"] == 1


def test_a_baptism_written_as_bapt_by_export_counts_like_bapm(tmp_path):
    # export writes a Baptism as BAPT; a file counted after that round trip must still find the birth
    only_baptism = "0 @I5@ INDI\n1 NAME Pedro /Balmora/\n1 {tag}\n2 DATE 1700\n"
    old = "0 @I5@ INDI\n1 NAME Pedro /Balmora/\n1 BIRT\n2 DATE 1700\n1 DEAT\n2 DATE 1760\n"
    for tag in ("BAPM", "BAPT"):
        ged = read(write(tmp_path, f"{tag}.ged", TEXT.replace(old, only_baptism.format(tag=tag))))
        c = counts_mod.count(ged, 1690, 2026)
        assert (c["masked"], c["born_after"]) == (2, 4), tag


def test_a_julian_date_past_9999_is_an_unknown_bound_not_a_failed_count(tmp_path, capsys):
    text = TEXT.replace("1 BIRT\n2 DATE 1930\n", "1 BIRT\n2 DATE @#DJULIAN@ 31 DEC 9999\n")
    assert main(["count", write(tmp_path, "far.ged", text), "--json", "--this-year", "2026"]) == 0
    c = json.loads(capsys.readouterr().out)
    assert c["people"] == 5 and c["masked"] == 2
