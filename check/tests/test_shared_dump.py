"""gwt-check dump --max-age: one dump for several readers."""
import json
import time
from types import SimpleNamespace

import pytest

from gwt_check import shared_dump
from gwt_check.tree import TYPES, BadInput


def writer(calls):
    def write(args):
        calls.append(args.out)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump({"tree": "demo", "read_started": int(time.time()), "objects": {t: [] for t in TYPES}}, fh)
        return 0
    return write


def args(out, max_age=30):
    return SimpleNamespace(out=str(out), max_age=max_age)


def test_the_second_reader_reuses_a_young_dump(tmp_path, capsys):
    out, calls = tmp_path / "d.json", []
    assert shared_dump.shared(args(out), writer(calls), "demo") == 0
    assert shared_dump.shared(args(out), writer(calls), "demo") == 0
    assert len(calls) == 1 and "reusing" in capsys.readouterr().err
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]


def test_an_old_dump_or_another_tree_is_read_again(tmp_path):
    out, calls = tmp_path / "d.json", []
    shared_dump.shared(args(out), writer(calls), "demo")
    shared_dump.shared(args(out), writer(calls), "other")
    data = json.loads(out.read_text())
    data["read_started"] -= 3600
    out.write_text(json.dumps(data))
    shared_dump.shared(args(out), writer(calls), "demo")
    assert len(calls) == 3


def test_a_negative_age_is_refused(tmp_path):
    with pytest.raises(BadInput):
        shared_dump.shared(args(tmp_path / "d.json", -1), writer([]), None)
