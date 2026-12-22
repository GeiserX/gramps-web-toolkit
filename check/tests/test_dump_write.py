"""`tree.save` writes what json.dump wrote, byte for byte, with the fast encoder. All data is invented."""

import gzip
import io
import json

import pytest
from gwt_check import tree

DATA = {"tree": "tree-1", "read_started": 1_767_268_800, "objects": {
    **{t: [] for t in tree.TYPES},
    "notes": [{"handle": "n0", "change": 1, "text": {"string": 'Peña "la Vieja"\n\t\\ 日本 \u2028 €'}}],
    "places": [{"handle": "p0", "lat": 40.5, "private": False, "title": None}]}}


@pytest.mark.parametrize("name", ["dump.json", "dump.json.gz"])
def test_a_dump_is_byte_for_byte_what_json_dump_wrote(tmp_path, monkeypatch, name):
    want = io.StringIO()
    json.dump(DATA, want, ensure_ascii=False)
    monkeypatch.setattr(json, "dump", lambda *a, **kw: pytest.fail("json.dump encodes in Python"))
    path = tmp_path / name
    path.write_text("an older dump, longer than nothing")  # a dump replaces the file
    tree.save(DATA, str(path))
    raw = path.read_bytes()
    assert (raw[:2] == b"\x1f\x8b") == name.endswith(".gz")
    raw = gzip.decompress(raw) if name.endswith(".gz") else raw
    assert raw == want.getvalue().encode("utf-8")
    assert tree.load(str(path)).objs["notes"]["n0"] == DATA["objects"]["notes"][0]


def test_a_dump_that_cannot_be_encoded_leaves_the_old_file_alone(tmp_path):
    path = tmp_path / "dump.json"
    path.write_text("the last good dump")
    with pytest.raises(TypeError):
        tree.save({"objects": {1, 2}}, str(path))
    assert path.read_text() == "the last good dump"
