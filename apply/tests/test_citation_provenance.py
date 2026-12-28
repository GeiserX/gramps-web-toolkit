"""A citation key stands for one source and page: a key that already made a citation of another act is a conflict, never
that act's citation hung on this one. Every name is invented."""

import json

import pytest

from fake_api import FakeGrampsWeb
from gwt_apply.cli import main
from gwt_apply.client import Client
from gwt_apply.ops import Applier, stable_handle

CITE = {"op": "add_citation", "key": "c", "ruling": "r", "source": "S0001", "page": "leaf 2", "attach": [{"event": "E0001"}]}


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    for n in (1, 2, 3):
        f.add("sources", {"handle": f"src{n}", "title": f"Invented register {n}"})  # S0001-S0003
    for n in (1, 2):
        f.add("events", {"handle": f"ev{n}", "type": "Baptism"})  # E0001, E0002
    return f


def run(fake, ops, landed=()):
    client = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    client.login()
    return Applier(client, retries=1, retry_wait=0, landed=frozenset(landed)).run(ops)


def statuses(results):
    return [r.status for r in results]


def update(key="u", citation="key:c", **fields):
    return {"op": "update_citation", "key": key, "ruling": "r", "citation": citation, **fields}


@pytest.mark.parametrize("change, said", [
    ({"page": "leaf 4"}, ["page 'leaf 2' in the tree, 'leaf 4' in this op"]),
    ({"source": "S0002"}, ["source 'S0001' in the tree, 'S0002' in this op"]),
    ({"source": "S0002", "page": ""}, ["source 'S0001' in the tree", "page 'leaf 2' in the tree, '' in this op"]),
])
def test_a_key_that_made_a_citation_of_another_act_stops_before_it_attaches_it(fake, change, said):
    assert statuses(run(fake, [CITE])) == ["done"]
    writes = len(fake.writes())
    later = {**CITE, **change, "attach": [{"event": "E0002"}]}
    note = {"op": "add_note", "key": "n", "ruling": "r", "text": "Evidence.", "attach": [{"citation": "key:c"}]}
    results = run(fake, [later, note])
    assert statuses(results) == ["conflict"]
    line = results[0].actions[-1]
    assert "key collision: 'c' already made Citation" in line and "give it a new key" in line
    assert all(text in line for text in said), line
    assert len(fake.writes()) == writes and not fake.store["events"]["ev2"].get("citation_list")


def test_the_same_source_and_page_are_still_a_skip_and_still_attach(fake):
    assert statuses(run(fake, [CITE])) == ["done"]
    assert statuses(run(fake, [CITE])) == ["skip"]
    assert statuses(run(fake, [{**CITE, "page": " leaf 2 "}])) == ["skip"]
    assert statuses(run(fake, [{**CITE, "attach": [{"event": "E0002"}]}])) == ["done"]
    assert fake.store["events"]["ev2"]["citation_list"] == [stable_handle("c")]
    assert list(fake.store["citations"]) == [stable_handle("c")]


UPDATED = {
    "page by key": [CITE, update(set={"page": "leaf 3"}, expect="leaf 2")],
    "source by key": [CITE, update(set={"source": "S0002"}, expect_source="S0001")],
    "page by Gramps ID": [{**CITE, "gramps_id": "C0900"},
                          update(citation="C0900", set={"page": "leaf 3"}, expect="leaf 2")],
    # the source is made between the citation and its update: a rerun meets the citation first
    "source made further down": [CITE, {"op": "add_source", "key": "s", "ruling": "r", "title": "Invented register 9"},
                                 update(set={"source": "key:s"}, expect_source="S0001")],
    # the same, when the add_source finds a source of the tree and makes none
    "source found further down": [CITE, {"op": "add_source", "key": "s", "ruling": "r", "title": "Invented register 2"},
                                  update(set={"source": "key:s"}, expect_source="S0001")],
}


@pytest.mark.parametrize("name", list(UPDATED))
def test_a_citation_the_same_list_updates_is_a_skip_on_a_rerun_and_verifies(fake, name, tmp_path, monkeypatch):
    ops = UPDATED[name]
    assert set(statuses(run(fake, ops))) <= {"done", "skip"}
    writes = len(fake.writes())
    first = run(fake, ops)[0]
    assert first.status == "skip", first.actions
    assert len([c for c in fake.writes()[writes:] if c[0] == "POST"]) == 0
    import gwt_apply.client as client_mod
    monkeypatch.setattr(client_mod.requests, "Session", lambda: fake)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    changes = tmp_path / "list.jsonl"
    changes.write_text("".join(json.dumps(op) + "\n" for op in ops))
    assert main([str(changes), "--verify"]) == 0


def test_every_page_a_chain_of_updates_sets_is_a_skip_on_a_rerun(fake):
    """A run can stop after any of them, so the citation can hold either page when the list runs again."""
    ops = [CITE, update(set={"page": "leaf 3"}, expect="leaf 2"), update("u2", set={"page": "leaf 5"}, expect="leaf 3")]
    for done, page in ((2, "leaf 3"), (3, "leaf 5")):
        run(fake, ops[:done])
        assert fake.store["citations"][stable_handle("c")]["page"] == page
        assert run(fake, ops)[0].status == "skip"


def test_an_update_of_the_same_list_excuses_only_what_it_sets(fake):
    """The list changes leaf 8 to leaf 9 of register 2; the key holds leaf 2 of register 1, which is another act."""
    assert statuses(run(fake, [CITE])) == ["done"]
    writes = len(fake.writes())
    page = [{**CITE, "page": "leaf 8"}, update(set={"page": "leaf 9"}, expect="leaf 8")]
    source = [{**CITE, "source": "S0002"}, update(set={"source": "S0003"}, expect_source="S0002")]
    other = [{**CITE, "source": "S0002"}, update(set={"page": "leaf 9"}, expect="leaf 2")]
    stranger = [{**CITE, "page": "leaf 8"}, update(citation="key:other", set={"page": "leaf 2"}, expect="leaf 1")]
    for ops in (page, source, other, stranger):
        results = run(fake, ops)
        assert statuses(results) == ["conflict"] and "key collision" in results[0].actions[-1]
    assert len(fake.writes()) == writes


def test_a_list_that_landed_skips_after_a_later_correction_by_hand(fake):
    assert statuses(run(fake, [CITE])) == ["done"]
    fake.store["citations"][stable_handle("c")]["page"] = "leaf 2 verso"
    assert statuses(run(fake, [CITE])) == ["conflict"]  # no log says this list made it
    assert statuses(run(fake, [CITE], landed={"c"})) == ["skip"]


def test_update_citation_by_gramps_id_covers_all_matching_add_keys_and_checks_target_id(fake):
    ops = [
        {**CITE, "key": "cit-first", "gramps_id": "C0900", "page": "leaf 2"},
        update("upd-c", citation="C0900", set={"page": "leaf 3"}, expect="leaf 2"),
        {**CITE, "key": "cit-second", "gramps_id": "C0900", "page": "leaf 3"},
    ]
    assert statuses(run(fake, ops)) == ["done", "done", "skip"]
    # Replaying without landed must skip all ops, not report a collision on cit-first
    assert statuses(run(fake, ops)) == ["skip", "skip", "skip"]
    # A citation found by key whose gramps_id does NOT match C0900 must NOT be excused by update_citation C0900
    fake.store["citations"][stable_handle("cit-first")]["gramps_id"] = "C0999"
    res = run(fake, ops[:2])
    assert res[0].status == "conflict" and any("key collision" in a for a in res[0].actions)


def test_update_citation_source_resolves_through_merge_winner_when_loser_id_reused():
    from test_apply import MergingFake
    fake = MergingFake()
    for n in (1, 2, 3):
        fake.add("sources", {"handle": f"src{n}", "title": f"Invented register {n}"})  # S0001-S0003
    fake.add("events", {"handle": "ev1", "type": "Baptism"})  # E0001
    ops = [
        {**CITE, "key": "cit-m", "source": "S0001", "page": "f. 1"},
        update("upd-m", citation="key:cit-m", set={"source": "S0002"}, expect_source="S0001"),
        {"op": "merge_source", "key": "mrg-s", "winner": "S0003", "loser": "S0002", "ruling": "r", "reason": "duplicate register"},
    ]
    assert statuses(run(fake, ops)) == ["done", "done", "done"]
    # Another writer later reuses S0002 for an unrelated source
    fake.add("sources", {"handle": "src_other", "gramps_id": "S0002", "title": "Unrelated later source"})
    # Verify mode resolves S0002 through its merge winner S0003 and sees the citation landed cleanly
    client = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=True, session=fake)
    client.login()
    res = Applier(client, retries=1, retry_wait=0, verify=True).run(ops)
    assert statuses(res) == ["skip", "skip", "skip"], [(r.status, r.actions) for r in res]


def test_update_citation_by_server_assigned_gramps_id_replays_when_add_omits_id(fake):
    # First run creates citation without gramps_id; server assigns a Gramps ID
    add_op = {**CITE, "key": "cit-auto", "page": "leaf 2"}
    assert statuses(run(fake, [add_op])) == ["done"]
    assigned = fake.store["citations"][stable_handle("cit-auto")]["gramps_id"]
    assert assigned
    ops = [add_op, update("upd-auto", citation=assigned, set={"page": "leaf 3"}, expect="leaf 2")]
    assert statuses(run(fake, ops)) == ["skip", "done"]
    assert statuses(run(fake, ops)) == ["skip", "skip"]
