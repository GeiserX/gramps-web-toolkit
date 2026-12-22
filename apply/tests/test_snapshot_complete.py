"""A snapshot holds the whole tree even when someone writes to it during the read, and `refresh` finds the writes
whose `change` stamp says nothing moved. All data is invented."""

import gzip
import io
import json
import time

import pytest
from fake_api import FakeGrampsWeb
from gwt_apply import snapshot
from gwt_apply.client import ApiError, Client


class LiveTree(FakeGrampsWeb):
    """Runs `writer` once, right after the server answered the first GET that `when(namespace, params)` accepts."""

    def __init__(self):
        super().__init__()
        self.clock = int(time.time()) - 100_000  # stamps from long before the read, unless a test says otherwise
        self.when = self.writer = None
        self.reads: list[tuple[str, dict]] = []

    def request(self, method, url, headers=None, params=None, **kw):
        resp = super().request(method, url, headers=headers, params=params, **kw)
        if method == "GET":
            ns = url.rstrip("/").rsplit("/", 1)[-1]
            self.reads.append((ns, dict(params or {})))
            if self.writer and self.when(ns, params or {}):
                writer, self.writer = self.writer, None
                writer()
        return resp

    def write_after(self, when, writer):
        self.when, self.writer = when, writer

    def note(self, handle, text="old", **kw):
        return self.add("notes", {"handle": handle, "text": {"string": text}, **kw})


@pytest.fixture
def tree(monkeypatch):
    monkeypatch.setattr(snapshot, "PAGE", 2)
    return LiveTree()


@pytest.fixture
def client(tree):
    c = Client("https://gw.example", "u", "pw", tree="tree-test", session=tree)
    c.login()
    return c


def page(ns, n):
    return lambda got, params: got == ns and params.get("page") == n


def stamps(ns):
    return lambda got, params: got == ns and "keys" in params


def saved(client, path):
    snapshot.save(client, str(path))
    return held(path)


def held(path):
    return {cls: {o["handle"]: o for o in rows} for cls, rows in snapshot.load(str(path))["objects"].items()}


def refreshed(client, old, path):
    counts = snapshot.refresh(client, old, str(path))
    return held(path), counts


def live(tree):
    return {cls: tree.store[ns] for cls, ns in snapshot.NAMESPACE.items()}


def family_tree(tree):
    """Bruno and Clara with their child Dario; Elena belongs to no family."""
    for h in ("bruno", "clara", "dario", "elena"):
        tree.add("people", {"handle": h, "primary_name": {"first_name": h.title()}})
    tree.add("families", {"handle": "fam", "father_handle": "bruno", "mother_handle": "clara",
                          "child_ref_list": [{"ref": "dario"}]})


def swap_child(tree):
    """Elena takes Dario's place in the family; the server edits both people and their stamps do not move."""
    tree.store["families"]["fam"].update(child_ref_list=[{"ref": "elena"}], change=int(time.time()))
    tree.store["people"]["dario"]["parent_family_list"] = []
    tree.store["people"]["elena"]["parent_family_list"] = ["fam"]


# -- save ------------------------------------------------------------------------------------------------------


def test_a_delete_between_two_pages_loses_no_live_object(tree, client, tmp_path):
    for i in range(6):
        tree.note(f"n{i}")
    tree.write_after(page("notes", 1), lambda: tree.store["notes"].pop("n0"))  # n2 slides back into page 1
    got = saved(client, tmp_path / "s.json.gz")
    assert "n2" in got["Note"], "a live note is missing from the snapshot"
    assert "n0" not in got["Note"]
    assert got == live(tree)


def test_an_object_read_and_then_deleted_or_edited_during_the_read_is_put_right(tree, client, tmp_path):
    for i in range(3):
        tree.note(f"n{i}")

    def write():
        del tree.store["notes"]["n2"]
        tree.store["notes"]["n0"].update(text={"string": "new"}, change=tree.tick())
        tree.note("n9")

    tree.write_after(page("tags", 1), write)  # the notes were all paged by then
    assert saved(client, tmp_path / "s.json.gz") == live(tree)


def test_a_second_write_in_the_same_second_during_the_read_is_seen(tree, client, tmp_path):
    tree.note("n0")["change"] = int(time.time())  # written in the second it is read
    tree.write_after(page("notes", 1), lambda: tree.store["notes"]["n0"].update(text={"string": "new"}))
    assert saved(client, tmp_path / "s.json.gz")["Note"]["n0"]["text"]["string"] == "new"


def test_a_write_after_the_stamps_were_listed_is_caught_by_the_next_pass(tree, client, tmp_path):
    tree.note("n0")

    def delete_then_edit():  # the first pass finds a citation gone, and by then the notes are being written
        del tree.store["citations"]["c0"]
        tree.write_after(stamps("notes"), lambda: tree.store["notes"]["n0"].update(
            text={"string": "new"}, change=int(time.time())))

    tree.add("citations", {"handle": "c0", "page": "1"})
    tree.write_after(page("tags", 1), delete_then_edit)
    assert saved(client, tmp_path / "s.json.gz") == live(tree)


def test_an_object_deleted_between_the_stamps_and_its_read_is_left_out(tree, client, tmp_path):
    old = snapshot_of(client, tmp_path)
    tree.note("n0")
    tree.note("n1")
    tree.write_after(stamps("notes"), lambda: tree.store["notes"].pop("n0"))
    got, _ = refreshed(client, old, tmp_path / "new.json.gz")
    assert set(got["Note"]) == {"n1"}


@pytest.mark.parametrize("gone", [False, True])
def test_a_family_written_after_its_people_were_paged_brings_them_up_to_date(tree, client, tmp_path, gone):
    family_tree(tree)

    def delete():
        del tree.store["families"]["fam"]
        for h in ("bruno", "clara"):
            tree.store["people"][h]["family_list"] = []
        tree.store["people"]["dario"]["parent_family_list"] = []

    tree.write_after(page("people", 3), delete if gone else lambda: swap_child(tree))
    assert saved(client, tmp_path / "s.json.gz") == live(tree)


def test_a_tree_that_never_stops_changing_writes_no_snapshot(tree, client, tmp_path):
    tree.note("n0")

    def edit():
        tree.store["notes"]["n0"]["change"] = tree.tick()
        tree.write_after(stamps("tags"), edit)  # after the notes were compared, in every pass

    tree.write_after(stamps("people"), edit)
    with pytest.raises(ApiError, match=r"kept changing: 1 object\(s\) still moving after 10 passes"):
        snapshot.save(client, str(tmp_path / "s.json.gz"))
    assert not (tmp_path / "s.json.gz").exists()


# -- refresh ---------------------------------------------------------------------------------------------------


def snapshot_of(client, tmp_path):
    snapshot.save(client, str(tmp_path / "old.json.gz"))
    return snapshot.load(str(tmp_path / "old.json.gz"))


@pytest.mark.parametrize("before_read", [0, 1])
def test_refresh_reads_again_what_was_written_in_the_second_the_old_read_began(tree, client, tmp_path, before_read):
    note = tree.note("n0")
    old = snapshot_of(client, tmp_path)
    for o in (note, old["objects"]["Note"][0]):
        o["change"] = old["read_started"] - before_read
    tree.store["notes"]["n0"]["text"] = {"string": "new"}  # the same second: the stamp stays
    got, counts = refreshed(client, old, tmp_path / "new.json.gz")
    assert got["Note"]["n0"]["text"]["string"] == "new"
    assert counts["Note"] == (1, 1, 0)


@pytest.mark.parametrize("taken, age", [("2026-01-01T12:00:00+00:00", 3000), ("unknown", 90_000)])
def test_refresh_of_a_snapshot_that_does_not_say_when_its_read_began(tree, client, tmp_path, taken, age):
    note = tree.note("n0")
    old = snapshot_of(client, tmp_path)
    del old["read_started"]
    old["taken"] = taken
    for o in (note, old["objects"]["Note"][0]):
        o["change"] = 1_767_268_800 - age  # 2026-01-01T12:00:00Z, less the age
    note["text"] = {"string": "new"}
    got, _ = refreshed(client, old, tmp_path / "new.json.gz")
    assert got["Note"]["n0"]["text"]["string"] == "new"


def test_refresh_from_a_gwt_check_dump_uses_its_read_started(tree, client, tmp_path):
    note = tree.note("n0")
    began = note["change"]
    tree.note("n1")["change"] = began - 1800  # half an hour before the dump's read: nothing to look at again
    dump = {"tree": "tree-test", "read_started": began, "dumped_at": "2099-01-01T00:00:00+0000",
            "objects": json.loads(json.dumps({ns: list(rows.values()) for ns, rows in tree.store.items()}))}
    (tmp_path / "dump.json").write_text(json.dumps(dump))
    note["text"] = {"string": "new"}
    got, counts = refreshed(client, snapshot.load(str(tmp_path / "dump.json")), tmp_path / "new.json.gz")
    assert got["Note"]["n0"]["text"]["string"] == "new"
    assert counts["Note"] == (2, 1, 0)


def test_refresh_reads_the_members_of_a_changed_family_before_and_after(tree, client, tmp_path):
    family_tree(tree)
    old = snapshot_of(client, tmp_path)
    swap_child(tree)
    got, _ = refreshed(client, old, tmp_path / "new.json.gz")
    assert got["Person"]["elena"]["parent_family_list"] == ["fam"]  # named by the family as it is now
    assert got["Person"]["dario"]["parent_family_list"] == []  # named only by the family as it was
    assert got == live(tree)


def test_refresh_reads_the_old_members_even_when_they_did_not_name_the_family(tree, client, tmp_path):
    family_tree(tree)
    tree.store["people"]["dario"]["parent_family_list"] = []  # a one-sided link, which the family write repairs
    old = snapshot_of(client, tmp_path)
    tree.store["families"]["fam"]["change"] = tree.tick()
    tree.store["people"]["dario"]["parent_family_list"] = ["fam"]
    got, _ = refreshed(client, old, tmp_path / "new.json.gz")
    assert got["Person"]["dario"]["parent_family_list"] == ["fam"]


def test_refresh_reads_a_parent_the_family_no_longer_names(tree, client, tmp_path):
    family_tree(tree)
    tree.store["people"]["clara"]["family_list"] = []  # one-sided, so only the family as it was names Clara
    old = snapshot_of(client, tmp_path)
    tree.store["families"]["fam"].update(mother_handle="elena", change=tree.tick())
    tree.store["people"]["elena"]["family_list"] = ["fam"]
    tree.store["people"]["clara"]["gender"] = 0
    got, _ = refreshed(client, old, tmp_path / "new.json.gz")
    assert got == live(tree)


def test_refresh_of_a_quiet_tree_reads_only_the_stamps(tree, client, tmp_path):
    family_tree(tree)
    for i in range(5):
        tree.note(f"n{i}")
    old = snapshot_of(client, tmp_path)
    tree.reads.clear()
    got, counts = refreshed(client, old, tmp_path / "new.json.gz")
    assert got == live(tree)
    assert tree.reads == [(ns, {"keys": "handle,change"}) for ns in snapshot.NAMESPACE.values()]
    assert counts["Note"] == (5, 0, 0) and counts["Person"] == (4, 0, 0)


def test_refresh_counts_what_it_read_and_what_went_away(tree, client, tmp_path):
    for i in range(4):
        tree.note(f"n{i}")
    old = snapshot_of(client, tmp_path)
    del tree.store["notes"]["n0"]
    tree.store["notes"]["n1"]["change"] = tree.tick()
    tree.note("n4")
    _, counts = refreshed(client, old, tmp_path / "new.json.gz")
    assert counts["Note"] == (4, 2, 1)


# -- writing ---------------------------------------------------------------------------------------------------


def test_the_file_is_byte_for_byte_what_json_dump_wrote_and_uses_the_fast_encoder(tree, client, tmp_path, monkeypatch):
    tree.note("n0", 'Peña "la Vieja"\n\t\\ 日本 \u2028 €')
    slow = json.dump
    monkeypatch.setattr(json, "dump", lambda *a, **kw: pytest.fail("json.dump encodes in Python"))
    path = tmp_path / "s.json.gz"
    snapshot.save(client, str(path))
    raw = gzip.decompress(path.read_bytes())
    want = io.StringIO()
    slow(json.loads(raw), want, ensure_ascii=False)
    assert raw == want.getvalue().encode("utf-8")
    assert "Peña".encode() in raw
    assert held(path) == live(tree)


def test_a_snapshot_is_never_written_over_another(tree, client, tmp_path):
    path = tmp_path / "s.json.gz"
    path.write_bytes(b"keep me")
    with pytest.raises(FileExistsError):
        snapshot.save(client, str(path))
    assert path.read_bytes() == b"keep me"
