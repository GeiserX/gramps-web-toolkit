"""Bad input is exit 2 with a line that says why, never a traceback.

A traceback ends in exit 1, and in most tools exit 1 already means something else: findings, or nothing due. Each row
runs one real command on one invented bad file."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import re
import subprocess

import pytest

import toolrun

TRACEBACK = "Traceback (most recent call last)"
FILES = {
    "null.json": b"null", "list.json": b"[]", "object.json": b"{}", "ops-number.json": b'{"ops": 5}',
    "people-text.json": b'{"objects": {"people": "x"}}', "objects-list.json": b'{"objects": []}',
    "not-utf8.txt": b"\xff\xfe\x00bad\xff\n", "not-sqlite.db": b"this is not sqlite\n" * 20,
    "long-field.tsv": b"child\tfather\tmother\tdate\tbook\timage\n" + b"x" * 140000 + b"\tb\tc\t1800\tL1\t3\n",
    "record.jsonl": b'{"a": 1}\n', "file.txt": b"a file\n",
}

# id: (tool, arguments). {name} is a path in the row's own folder; folder/ is a directory, and missing.* do not exist.
ROWS = {
    "check-people-text": ("gwt-check", "check {people-text.json}"),
    "check-objects-list": ("gwt-check", "check {objects-list.json}"),
    "check-cut-gzip": ("gwt-check", "check {cut.gz}"),
    "check-config-missing": ("gwt-check", "check --config {missing.conf}"),
    "check-mark-known-null": ("gwt-check", "mark-known {null.json} --check x --key k --reason r --out {out.json}"),
    "collapse-list": ("gwt-collapse", "ancestors {list.json} I1"),
    "collapse-cut-gzip": ("gwt-collapse", "ancestors {cut.gz} I1"),
    "sosa-list": ("gwt-sosa", "check {list.json} I1"),
    "warn-list": ("gwt-warn", "check {list.json}"),
    "couple-list": ("gwt-couple", "couples {list.json}"),
    "queue-claim-folder": ("gwt-queue", "--queue {folder} claim --lane a"),
    "queue-claim-not-utf8": ("gwt-queue", "--queue {not-utf8.txt} claim --lane a"),
    "queue-add-not-utf8": ("gwt-queue", "--queue {queue.tsv} add --jsonl {not-utf8.txt}"),
    "apply-null": ("gwt-apply", "{null.json}"),
    "apply-ops-number": ("gwt-apply", "{ops-number.json}"),
    "apply-config-missing": ("gwt-apply", "{list.json} --config {missing.conf}"),
    "apply-config-not-utf8": ("gwt-apply", "{list.json} --config {not-utf8.txt}"),
    "run-config-not-utf8": ("gwt-run", "{list.json} --config {not-utf8.txt}"),
    "deaths-long-field": ("gwt-deaths", "--rows {long-field.tsv}"),
    "vocab-long-field": ("gwt-vocab", "--rows {long-field.tsv}"),
    "dispensas-long-field": ("gwt-dispensas", "--rows {long-field.tsv}"),
    "batch-long-field": ("gwt-batch", "--queue {queue.tsv} --templates {long-field.tsv}"),
    "geneanet-cut-gzip": ("gwt-geneanet", "match --records {record.jsonl} --dump {cut.gz}"),
    "geneanet-verdicts-object": ("gwt-geneanet", "export --records {record.jsonl} --verdicts {object.json}"),
    "clues-folder": ("gwt-clues", "tally --file {folder}"),
    "clues-not-utf8": ("gwt-clues", "tally --file {not-utf8.txt}"),
    "coverage-folder": ("gwt-coverage", "seen --file {folder} --book x"),
    "books-not-utf8": ("gwt-books", "--log {not-utf8.txt} next --book b --target 1800"),
    "book-queue-missing": ("gwt-book-queue", "--missing {missing.json} --books {missing.tsv}"),
    "corpus-not-sqlite": ("gwt-corpus", "search --db {not-sqlite.db} ana"),
    "gate-folder-is-a-file": ("gwt-gate", "--dir {file.txt} status"),
    "fscache-folder-is-a-file": ("gwt-fscache", "--dir {file.txt} stats"),
    "check-missing": ("gwt-check", "check {missing.json}"),
    "check-null": ("gwt-check", "check {null.json}"),
    "queue-add-folder": ("gwt-queue", "--queue {queue.tsv} add --jsonl {folder}"),
}

# Rows that still end in a traceback, with the exception nobody catches. Fix the tool, then delete its row here.
KNOWN = {
    "check-people-text": "TypeError",
    "check-objects-list": "AttributeError",
    "check-cut-gzip": "EOFError",
    "check-config-missing": "FileNotFoundError",
    "check-mark-known-null": "AttributeError",
    "collapse-list": "AttributeError",
    "collapse-cut-gzip": "EOFError",
    "sosa-list": "AttributeError",
    "warn-list": "AttributeError",
    "couple-list": "AttributeError",
    "queue-claim-folder": "IsADirectoryError",
    "queue-claim-not-utf8": "UnicodeDecodeError",
    "queue-add-not-utf8": "UnicodeDecodeError",
    "apply-null": "TypeError",
    "apply-ops-number": "TypeError",
    "apply-config-missing": "FileNotFoundError",
    "apply-config-not-utf8": "UnicodeDecodeError",
    "run-config-not-utf8": "UnicodeDecodeError",
    "deaths-long-field": "_csv.Error",
    "vocab-long-field": "_csv.Error",
    "dispensas-long-field": "_csv.Error",
    "batch-long-field": "_csv.Error",
    "geneanet-cut-gzip": "EOFError",
    "geneanet-verdicts-object": "KeyError",
    "clues-folder": "IsADirectoryError",
    "clues-not-utf8": "UnicodeDecodeError",
    "coverage-folder": "IsADirectoryError",
    "books-not-utf8": "UnicodeDecodeError",
    "book-queue-missing": "FileNotFoundError",
    "corpus-not-sqlite": "sqlite3.DatabaseError",
    "gate-folder-is-a-file": "FileExistsError",
    "fscache-folder-is-a-file": "FileExistsError",
}


def run(row, base):
    home = base / row
    (home / "folder").mkdir(parents=True)
    for name, data in FILES.items():
        (home / name).write_bytes(data)
    whole = gzip.compress(json.dumps({"objects": {"people": []}}).encode() * 50)
    (home / "cut.gz").write_bytes(whole[:len(whole) // 2])
    tool, args = ROWS[row]
    return toolrun.run(tool, [re.sub(r"\{(.+)\}", lambda m: str(home / m[1]), a) for a in args.split()], home)


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    base = tmp_path_factory.mktemp("bad")
    with ThreadPoolExecutor(8) as pool:
        return dict(zip(ROWS, pool.map(lambda row: run(row, base), ROWS)))


def refused(done):
    # Both streams: a tool that catches an error and prints its traceback on stdout has not refused anything either.
    return done.returncode == 2 and bool(done.stderr.strip()) and TRACEBACK not in done.stdout + done.stderr


@pytest.mark.parametrize("row", ROWS)
def test_bad_input_is_exit_2_without_a_traceback(row, results):
    done = results[row]
    if row in KNOWN:
        assert not refused(done), f"{row} is fixed: remove it from KNOWN"
        assert TRACEBACK in done.stderr and done.stderr.strip().splitlines()[-1].startswith(KNOWN[row]), done.stderr[-400:]
    else:
        assert refused(done), (done.returncode, done.stdout[-400:], done.stderr[-400:])


@pytest.mark.parametrize("code, out, err, ok", [
    (2, "", "gwt-x: bad file", True), (1, "", "gwt-x: bad file", False), (2, "", "", False), (2, "bad file", "", False),
    (2, "", TRACEBACK, False), (2, TRACEBACK, "gwt-x: bad file", False)])
def test_what_counts_as_refused(code, out, err, ok):
    assert refused(subprocess.CompletedProcess([], code, out, err)) is ok


def test_the_known_rows_exist():
    assert set(KNOWN) <= set(ROWS)
