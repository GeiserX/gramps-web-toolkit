"""The indexes gwt-apply looks its own planned and made objects up in: by Gramps ID, and the citations on one page of a
source. Each must give what a walk over every object gave, whatever the run wrote, merged, deleted or took back.
Every name and page is invented."""
import random

import pytest

from fake_api import FakeGrampsWeb
from gwt_apply import dupes
from gwt_apply.client import Client, Retryable, Writes
from gwt_apply.ops import Applier

R = "ruling-0001"
KEYS = ["source_handle", "page", "confidence", "date", "gramps_id"]
SOURCES = ["s0", "s1", "s2", "s3"]
PAGES = ["f. 1", "f. 2", ""]


def _client(fake, dry_run=True):
    return Client("https://gw.example", "u", "pw", session=fake, dry_run=dry_run)


def _walked_page(c, source, page):
    """The reference: every citation of the tree and of the run, filtered."""
    return [r for r in c.list_all("Citation", KEYS)
            if r.get("source_handle") == source and (r.get("page") or "").strip() == page]


def _walked_id(objs, cls, gramps_id):
    return next((h for (k, h), o in objs.items() if k == cls and o.get("gramps_id") == gramps_id), None)


def _cit(rnd, handle):
    return {"handle": handle, "gramps_id": rnd.choice(["", handle.upper(), "C0001"]), "source_handle": rnd.choice(SOURCES),
            "page": rnd.choice(["f. 1", " f. 1 ", "f. 2", "", None]), "confidence": rnd.randint(0, 4), "date": None}


def _assert_same(c):
    for source in SOURCES:
        for page in PAGES:
            assert c.citations_on_page(source, page, KEYS) == _walked_page(c, source, page)
    for gid in ("", "C0001", "C3", "S1", "none"):
        for cls in ("Citation", "Source"):
            planned = _walked_id(c.pending, cls, gid)
            assert c.pending.with_id(cls, gid) == planned
            if planned:
                assert c.handle_for_gramps_id(cls, gid) == planned


@pytest.mark.parametrize("seed", range(40))
def test_the_indexes_follow_every_write_merge_delete_and_rollback(seed):
    rnd, fake = random.Random(seed), FakeGrampsWeb()
    for i in range(12):
        fake.add("citations", _cit(rnd, f"c{i}"))
    c = _client(fake)
    saved = None
    for _ in range(40):
        step, handle = rnd.randrange(8), f"c{rnd.randrange(20)}"
        if step < 3:
            c.pending[("Citation", handle)] = _cit(rnd, handle)
        elif step == 3:
            c.written[("Citation", handle)] = _cit(rnd, handle)
        elif step == 4:
            c.written.pop(("Citation", handle), None)
            c.pending[("Source", handle)] = {"handle": handle, "gramps_id": rnd.choice(["", "S1", "C3"])}
        elif step == 5:
            rnd.choice([c.deleted.add, c.deleted.discard])(("Citation", handle))
        elif step == 6 and rnd.random() < 0.3:
            c.repointed[rnd.choice(SOURCES)] = rnd.choice(SOURCES)  # merges, chains of them, and even a circle
        elif step == 7:  # what a retried op does
            if saved is None:
                saved = (dict(c.pending), set(c.deleted))
            else:
                (c.pending, c.deleted), saved = (Writes(saved[0]), saved[1]), None
        _assert_same(c)


def test_a_list_read_again_is_indexed_again():
    fake = FakeGrampsWeb()
    fake.add("citations", {"handle": "c1", "source_handle": "s1", "page": "f. 1"})
    c = _client(fake)
    assert [r["handle"] for r in c.citations_on_page("s1", "f. 1", KEYS)] == ["c1"]
    fake.add("citations", {"handle": "c2", "source_handle": "s1", "page": "f. 1"})
    c._lists.clear()
    assert [r["handle"] for r in c.citations_on_page("s1", "f. 1", KEYS)] == ["c1", "c2"]


def test_the_search_for_a_page_still_counts_as_a_search_of_every_citation():
    c = _client(FakeGrampsWeb())
    c.citations_on_page("s1", "f. 1", KEYS)
    assert c.listed == {"Citation"}  # an apply from a snapshot then checks that no citation came or went


def _citations(n):
    return [{"op": "add_citation", "key": f"c{i}", "ruling": R, "source": "S0001", "page": f"f. {i % 7}", "confidence": 2,
             "attach": [{"person": "I0001"}]} for i in range(n)]


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    f.add("people", {"handle": "p1", "primary_name": {"first_name": "Ana", "surname_list": [{"surname": "Erbau"}]}})
    f.add("sources", {"handle": "s1", "title": "Register"})
    f.add("citations", {"handle": "c-old", "source_handle": "s1", "page": "f. 3", "confidence": 2})
    return f


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_page_the_list_repeats_is_one_citation(fake, dry_run):
    c = _client(fake, dry_run)
    res = Applier(c, retries=1, retry_wait=0).run(_citations(14))
    assert [r.status for r in res] == ["done"] * 7 + ["skip"] * 7
    made = c.pending if dry_run else c.written
    assert sum(1 for cls, _ in made if cls == "Citation") == 6  # f. 3 is in the tree already


def test_adding_citations_never_walks_the_tree_or_the_plan(fake, monkeypatch):
    real = Client._with_my_writes

    def walk(self, cls, keys, listed):
        assert cls != "Citation", "the whole citation list was walked for one page"
        return real(self, cls, keys, listed)

    monkeypatch.setattr(Client, "_with_my_writes", walk)
    c = _client(fake)
    c.pending.items = lambda: pytest.fail("every planned write was walked for one Gramps ID")
    assert {r.status for r in Applier(c, retries=1, retry_wait=0).run(_citations(20))} == {"done", "skip"}


def test_a_dry_run_retry_finds_the_ids_of_the_plan_it_goes_back_to(fake, monkeypatch):
    """After a retry the plan is put back with its index: the ID an earlier op planned is still taken."""
    c, tries = _client(fake), []
    real = Applier.add_note

    def note(self, op):
        tries.append(op["key"])
        real(self, op)
        if len(tries) == 1:
            raise Retryable("the server is busy")

    monkeypatch.setattr(Applier, "add_note", note)
    src = {"op": "add_source", "ruling": R, "gramps_id": "S0900"}
    res = Applier(c, retries=2, retry_wait=0).run([
        {**src, "key": "a", "title": "One"},
        {"op": "add_note", "key": "n", "ruling": R, "type": "Research", "text": "x", "attach": [{"person": "I0001"}]},
        {**src, "key": "b", "title": "Two"}])
    assert [r.status for r in res] == ["done", "done", "conflict"] and tries == ["n", "n"]


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_stored_page_that_is_a_number_does_not_stop_a_change_to_its_citation(fake, dry_run):
    """The run indexes what it wrote or planned. A page that is no text is on no page an op can name."""
    fake.add("citations", {"handle": "c-seven", "gramps_id": "C0700", "source_handle": "s1", "page": 7, "confidence": 2})
    c = _client(fake, dry_run)
    ops = [{"op": "update_citation", "key": "u", "ruling": R, "citation": "C0700", "set": {"confidence": 3}},
           *_citations(1)]
    res = Applier(c, retries=1, retry_wait=0).run(ops)
    assert [r.status for r in res] == ["done", "done"], [r.actions for r in res]
    made = (c.pending if dry_run else c.written)[("Citation", "c-seven")]
    assert (made["page"], made["confidence"]) == (7, 3)
    assert fake.store["citations"]["c-seven"]["confidence"] == (2 if dry_run else 3)
    assert c.citations_on_page("s1", "7", KEYS) == []


# --- couples ---------------------------------------------------------------------------------------------------------

def _couple(rnd, i):
    def who():
        return dupes.Who(f"I{rnd.randrange(8)}", rnd.choice(["Ana", "ÁNA", "Luz", "Blas", "Blas  Juan", ""]),
                         rnd.choice(["Erbau", "de Erbau Sola", "Sola", "de la Quil", ""]))
    return dupes.Couple(f"F{i}", who(), who(), (f"p{rnd.randrange(4)}", f"p{rnd.randrange(4)}"), f"f{i}")


@pytest.mark.parametrize("seed", range(20))
def test_the_couple_index_loses_no_couple_and_keeps_their_order(seed):
    rnd = random.Random(seed)
    couples = [_couple(rnd, i) for i in range(40)]
    index = dupes.CoupleIndex(couples[:20])
    for n, mine in enumerate(couples[20:], 20):
        want = [c.ref for c in couples[:n] if dupes._same_couple(mine, c)]
        assert [c.ref for c in index.near(mine) if dupes._same_couple(mine, c)] == want
        assert (mine.handles in index.handles) == any(c.handles == mine.handles for c in couples[:n])
        index.add(mine)


def test_a_new_couple_is_compared_only_with_couples_of_its_given_names(monkeypatch):
    fake, ops, calls = FakeGrampsWeb(), [], []
    for i in range(30):
        names = [("people", {"handle": f"{side}{i}", "primary_name": {"first_name": f"{side}{i}",
                                                                      "surname_list": [{"surname": "Erbau"}]}}) for side in "xy"]
        for ns, obj in names:
            fake.add(ns, obj)
        ops.append({"op": "add_family", "key": f"f{i}", "ruling": R, "father": f"I{2 * i + 1:04d}", "mother": f"I{2 * i + 2:04d}"})
    real = dupes._same_couple
    monkeypatch.setattr(dupes, "_same_couple", lambda a, b: calls.append(1) or real(a, b))
    assert dupes.preflight(ops, _client(fake)) == [] and calls == []  # every pair would be 30 x 29 / 2
