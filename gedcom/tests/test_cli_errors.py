"""gwt-import-gedcom: a file the reader cannot place names the file, and a report that cannot
be written is a clean exit 2, never a traceback. Every name is invented."""

import json
import os

from gwt_gedcom.cli import main

TEXT = """0 HEAD
0 @I1@ INDI
1 NAME Luis /Zorvalo/
1 BIRT
2 DATE 1800
1 DEAT
2 DATE 1860
0 TRLR
"""

BROKEN = """ESTA LINEA NO ES GEDCOM
ni esta tampoco
"""


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def tree(tmp_path):
    p = tmp_path / "tree.json"
    p.write_text(json.dumps({"tree": "T1", "objects": {"people": [{"handle": "h1", "gramps_id": "I0001", "primary_name": {"first_name": "Ana", "surname_list": [{"surname": "Quirell"}]}}], "families": [], "events": [], "places": [], "sources": [],
                                         "citations": [], "notes": [], "repositories": [], "media": []}}),
                 encoding="utf-8")
    return str(p)


def test_a_broken_file_names_the_file_in_the_error(tmp_path, capsys):
    bad = write(tmp_path, "roto.ged", BROKEN)
    assert main(["import", bad, "--tree", tree(tmp_path), "--batch", "t", "--out", str(tmp_path / "o.jsonl")]) == 2
    err = capsys.readouterr().err
    assert "roto.ged" in err and "Traceback" not in err


def test_count_and_audit_name_the_file_too(tmp_path, capsys):
    bad = write(tmp_path, "roto2.ged", BROKEN)
    assert main(["count", bad]) == 2
    assert "roto2.ged" in capsys.readouterr().err
    assert main(["audit", bad]) == 2
    assert "roto2.ged" in capsys.readouterr().err


def test_an_unwritable_out_is_a_clean_exit_2(tmp_path, capsys):
    good = write(tmp_path, "bien.ged", TEXT)
    code = main(["import", good, "--tree", tree(tmp_path), "--batch", "t", "--out", str(tmp_path), "--force"])  # --out apunta a un directorio: no se puede abrir para escribir
    assert code == 2
    err = capsys.readouterr().err
    assert "cannot write" in err and "Traceback" not in err


def test_an_unwritable_decisions_file_is_a_clean_exit_2(tmp_path, capsys):
    good = write(tmp_path, "bien2.ged", TEXT)
    code = main(["import", good, "--tree", tree(tmp_path), "--batch", "t", "--out", str(tmp_path / "o.jsonl"),
                 "--write-decisions", str(tmp_path), "--force"])  # igual: el destino es un directorio
    assert code == 2
    assert "cannot write" in capsys.readouterr().err


def test_unwritable_export_report_exits_cleanly(tmp_path, capsys):
    code = main(["export", tree(tmp_path), "--out", str(tmp_path / "share.ged"),
                 "--report", str(tmp_path), "--force"])
    assert code == 2
    assert "cannot write" in capsys.readouterr().err
