"""gwt-import-gedcom: a file the reader cannot place names the file, and a report that cannot
be written is a clean exit 2, never a traceback. Every name is invented."""

import json
import os

import pytest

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


def command(tmp_path, action, out, report):
    snapshot = tree(tmp_path)
    if action == 'import':
        source = write(tmp_path, 'incoming.ged', TEXT)
        args = ['import', source, '--tree', snapshot, '--batch', 'demo']
    else:
        args = ['export', snapshot]
    return args + ['--out', str(out), '--report', str(report)]


@pytest.mark.parametrize('action', ['import', 'export'])
@pytest.mark.parametrize('existing_output', [False, True])
def test_report_directory_is_rejected_before_writing_main_output(tmp_path, capsys, action, existing_output):
    report = tmp_path / 'report.json'
    report.mkdir()
    output = tmp_path / 'out'
    if existing_output:
        output.write_bytes(b'prior local output')
    args = command(tmp_path, action, output, report)
    assert main(args + ['--force']) == 2
    err = capsys.readouterr().err
    assert 'cannot write' in err and report.name in err and 'Traceback' not in err
    if existing_output:
        assert output.read_bytes() == b'prior local output'
    else:
        assert not output.exists()
    assert not list(report.iterdir())


@pytest.mark.parametrize('action', ['import', 'export'])
def test_report_file_and_main_output_are_written_when_destinations_are_valid(tmp_path, action):
    output, report = tmp_path / 'out', tmp_path / 'report.json'
    args = command(tmp_path, action, output, report)
    assert main(args) == 0
    contents = output.read_text(encoding='utf-8')
    if action == 'import':
        assert all(isinstance(json.loads(line), dict) for line in contents.splitlines()) and contents.strip()
    else:
        assert contents.startswith('0 HEAD\n') and contents.endswith('0 TRLR\n')
    assert isinstance(json.loads(report.read_text(encoding='utf-8')), dict)
