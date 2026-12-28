import json
from urllib.parse import urlparse

import pytest
import requests

from fake_api import FakeGrampsWeb, Resp
from gwt_apply.client import ApiError, Client
from gwt_apply.dates import DateError, date_key, parse_date
from gwt_apply.ops import Applier, stable_handle, validate
from gwt_apply.cli import main

R = "ruling-0001"


def run(fake, ops, *, dry_run=False, tree="tree-test", tmp_path=None):
    log = str(tmp_path / "log.jsonl") if tmp_path else None
    client = Client("https://gw.example", "u", "s3cret-pw", tree=tree, dry_run=dry_run, log_path=log, session=fake)
    client.login()
    return Applier(client, retries=3, retry_wait=0).run(ops)


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    f.add("places", {"handle": "plc1", "name": {"value": "Springfield"}})  # P0001
    f.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})  # I0001
    f.add("sources", {"handle": "src1", "title": "Parish register of Springfield, book 3"})  # S0001
    return f


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    """Where a real run's default log goes: never the user's own ~/.local/state."""
    d = tmp_path / "state"
    monkeypatch.setenv("XDG_STATE_HOME", str(d))
    return d


@pytest.fixture
def scan(tmp_path):
    p = tmp_path / "baptism-1890.jpg"
    p.write_bytes(b"\xff\xd8 not really a jpeg")
    return p


def full_list(scan):
    return [
        {"op": "add_person", "key": "p-john", "ruling": R, "first_name": "John", "surname": "Example", "gender": "M"},
        {"op": "add_event", "key": "e-john-birth", "ruling": R, "person": "key:p-john", "type": "Birth", "date": "1890-03-14", "place": "P0001"},
        {"op": "add_family", "key": "f-anna", "ruling": R, "mother": "I0001", "children": ["key:p-john"]},
        {"op": "add_citation", "key": "c-bapt", "ruling": R, "source": "S0001", "page": "folio 12v, no. 40", "confidence": 3,
         "attach": [{"event": "key:e-john-birth"}, {"person": "key:p-john"}]},
        {"op": "add_media", "key": "m-bapt", "ruling": R, "file": str(scan), "path": "sources/baptism-1890.jpg",
         "desc": "Baptism entry", "attach": [{"citation": "key:c-bapt"}]},
        {"op": "add_note", "key": "n-john", "ruling": R, "type": "Research", "text": "Godparents named in the entry.",
         "attach": [{"person": "key:p-john"}]},
        {"op": "set_attribute", "key": "a-john-occ", "ruling": R, "target": {"person": "key:p-john"}, "type": "Occupation", "value": "miller"},
        {"op": "update_person", "key": "u-anna", "ruling": R, "person": "I0001", "set": {"first_name": "Anna Maria"}},
    ]


def test_validate_refuses_bad_change_lists(scan):
    errors = validate([
        {"op": "add_person", "key": "a", "first_name": "X", "surname": "Y"},
        {"op": "add_event", "key": "a", "ruling": R, "type": "Birth", "person": "0123b4e9269542049080d7a4c798"},
        {"op": "add_event", "key": "b", "ruling": R, "type": "Birth", "person": "I1", "date": "14 March 1890"},
        {"op": "add_note", "key": "c", "ruling": R, "text": "x", "attach": [{"person": "I1"}], "colour": "red"},
        {"op": "delete_person", "key": "d", "ruling": R},
    ])
    text = "\n".join(errors)
    assert "no ruling" in text
    assert "key used twice" in text
    assert "never a handle" in text
    assert "unreadable date" in text
    assert "unknown fields ['colour']" in text
    assert "unknown op 'delete_person'" in text
    assert validate(full_list(scan)) == []


def test_full_apply_then_rerun_writes_nothing(fake, scan, tmp_path):
    results = run(fake, full_list(scan), tmp_path=tmp_path)
    assert [r.status for r in results] == ["done"] * 8, [r.actions for r in results]

    john = fake.store["people"][stable_handle("p-john")]
    birth = fake.store["events"][stable_handle("e-john-birth")]
    assert birth["place"] == "plc1"  # the Gramps ID P0001 became a handle
    assert birth["date"]["dateval"] == [14, 3, 1890, False]
    assert john["event_ref_list"] == [{"ref": birth["handle"], "role": "Primary"}]
    assert john["birth_ref_index"] == 0
    fam = fake.store["families"][stable_handle("f-anna")]
    assert fam["mother_handle"] == "anna" and fam["child_ref_list"][0]["ref"] == john["handle"]
    cit = stable_handle("c-bapt")
    assert cit in birth["citation_list"] and cit in john["citation_list"]
    media = fake.store["media"][stable_handle("m-bapt")]
    assert media["checksum"] == __import__("hashlib").md5(scan.read_bytes()).hexdigest()
    assert fake.files[media["handle"]] == scan.read_bytes()
    assert fake.store["citations"][cit]["media_list"] == [{"ref": media["handle"]}]
    assert john["attribute_list"] == [{"type": "Occupation", "value": "miller"}]
    assert fake.store["people"]["anna"]["primary_name"]["first_name"] == "Anna Maria"
    # media went in through /api/objects/ and the upload-missing file route, never POST /api/media/
    assert ("POST", "/api/media/") not in fake.calls
    # every write is in the log with its ruling
    log = [json.loads(l) for l in (tmp_path / "log.jsonl").read_text().splitlines()]
    writes = [l for l in log if l.get("method") in ("POST", "PUT") and l["path"] != "/token/"]
    assert writes and all(l["ruling"] == R for l in writes)
    assert "s3cret-pw" not in (tmp_path / "log.jsonl").read_text()

    before = len(fake.writes())
    again = run(fake, full_list(scan))
    assert [r.status for r in again] == ["skip"] * 8, [r.actions for r in again]
    # the only call with a write verb is the file probe, which the server answers 409 (already stored)
    assert [w for w in fake.writes()[before:] if not w[1].endswith("/file")] == []
    assert "file: file already on server" in again[4].actions


def test_dry_run_writes_nothing_and_follows_keys(fake, scan):
    results = run(fake, full_list(scan), dry_run=True)
    assert [r.status for r in results] == ["done"] * 8, [r.actions for r in results]
    assert fake.writes() == []
    plan = "\n".join(a for r in results for a in r.actions)
    assert "create Event" in plan and '"place": "plc1"' in plan
    assert '"first_name": "Anna"' in plan and '"Anna Maria"' in plan  # the diff shows old -> new


def test_same_birth_is_skipped_other_date_is_a_conflict(fake):
    ev = fake.add("events", {"handle": "b1", "type": "Birth", "date": parse_date("1890-03-14")})
    fake.store["people"]["anna"]["event_ref_list"] = [{"ref": ev["handle"], "role": "Primary"}]
    same = [{"op": "add_event", "key": "e1", "ruling": R, "person": "I0001", "type": "Birth", "date": "1890-03-14"}]
    res = run(fake, same)
    assert res[0].status == "skip" and fake.writes() == []

    other = [{"op": "add_event", "key": "e2", "ruling": R, "person": "I0001", "type": "Birth", "date": "1891"},
             {"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}]
    res = run(fake, other)
    assert res[0].status == "conflict" and "already has a Birth" in res[0].actions[-1]
    assert len(res) == 1  # stops at the first conflict
    assert fake.writes() == []


def test_existing_citation_page_and_media_checksum_are_reused(fake, scan):
    fake.add("citations", {"handle": "cit0", "source_handle": "src1", "page": "folio 12v, no. 40"})
    import hashlib
    fake.add("media", {"handle": "med0", "path": "old/scan.jpg", "checksum": hashlib.md5(scan.read_bytes()).hexdigest()})
    ops = [
        {"op": "add_citation", "key": "c", "ruling": R, "source": "S0001", "page": "folio 12v, no. 40 ", "attach": [{"person": "I0001"}]},
        {"op": "add_media", "key": "m", "ruling": R, "file": str(scan), "path": "new/scan.jpg", "attach": [{"citation": "key:c"}]},
    ]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done", "done"]
    assert len(fake.store["citations"]) == 1 and len(fake.store["media"]) == 1
    assert fake.store["people"]["anna"]["citation_list"] == ["cit0"]
    assert fake.store["citations"]["cit0"]["media_list"][0]["ref"] == "med0"
    assert ("POST", "/api/objects/") not in fake.calls


def test_crash_between_create_and_link_is_finished_by_a_rerun(fake):
    ops = [{"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Death", "date": "abt 1950"}]
    # the answer to the create is lost, but the server made the event: the op starts over and only links it
    fake.drop_after = ("POST", "/api/objects/")
    res = run(fake, ops)
    assert res[0].status == "done", res[0].actions
    assert len(fake.store["events"]) == 1
    assert fake.store["people"]["anna"]["event_ref_list"][0]["ref"] == stable_handle("e")
    assert fake.store["people"]["anna"]["death_ref_index"] == 0
    # the same after a real crash: a new run finds the event and links it
    fake.store["people"]["anna"].update(event_ref_list=[], death_ref_index=-1)
    assert run(fake, ops)[0].status == "done"
    assert len(fake.store["events"]) == 1 and fake.store["people"]["anna"]["death_ref_index"] == 0


def test_busy_server_is_retried_from_fresh_reads(fake):
    fake.busy = 2
    ops = [{"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}]
    res = run(fake, ops)
    assert res[0].status == "done"
    assert len(fake.store["notes"]) == 1 and fake.store["people"]["anna"]["note_list"] == [stable_handle("n")]


def test_login_into_the_wrong_tree_is_refused(fake):
    with pytest.raises(ApiError, match="expected"):
        run(fake, [], tree="another-tree")


def test_unknown_gramps_id_is_a_conflict_before_any_write(fake):
    res = run(fake, [{"op": "link_child", "key": "l", "ruling": R, "family": "F0099", "child": "I0001"}])
    assert res[0].status == "conflict" and fake.writes() == []


def test_dates():
    assert parse_date("1798-11-20")["sortval"] == 2378090  # value Gramps stored for this date
    d = parse_date("est bet 1890 and 1895-06")
    assert (d["quality"], d["modifier"], d["dateval"]) == (1, 4, [0, 0, 1890, False, 0, 6, 1895, False])
    assert parse_date("bef 1900")["modifier"] == 1
    assert parse_date("")["dateval"] == [0, 0, 0, False]
    for bad in ("March 1890", "1890-13", "abt", "1890-00-05"):
        with pytest.raises(DateError):
            parse_date(bad)


def test_republican_dates_keep_their_own_calendar_and_serial_day():
    d = parse_date("fr 0005-03-26")  # 26 frimaire an V
    assert (d["calendar"], d["dateval"]) == (3, [26, 3, 5, False])
    assert d["sortval"] == parse_date("1796-12-16")["sortval"]
    assert parse_date("fr 0013-07-14")["sortval"] == parse_date("1805-04-04")["sortval"]
    d = parse_date("fr bef 0011-04")
    assert (d["calendar"], d["modifier"], d["dateval"]) == (3, 1, [0, 4, 11, False])
    assert date_key(parse_date("fr 0005-03-26")) != date_key(parse_date("1796-12-16"))
    assert parse_date("1796-12-16")["calendar"] == 0
    assert parse_date("republican 0015-01-01") == parse_date("french 0015-01-01")
    for bad in ("fr 0005-13-06", "fr 0005-14-01", "fr 0005-01-31", "fr 0000-01-01"):
        with pytest.raises(DateError):
            parse_date(bad)
    assert parse_date("fr 0003-13-06")["dateval"] == [6, 13, 3, False]


def test_cli_validation_stops_before_any_network(tmp_path, capsys):
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_person", "key": "k", "first_name": "A", "surname": "B"}) + "\n")
    assert main([str(p)]) == 2
    assert "no ruling" in capsys.readouterr().err


def test_add_place_dedupes_on_name_type_parent_and_feeds_event_places(fake):
    fake.add("places", {"handle": "town", "name": {"value": "Oakford"}, "place_type": "Town", "placeref_list": [{"ref": "plc1"}]})
    ops = [
        {"op": "add_place", "key": "pl-oakford", "ruling": R, "name": "Oakford", "type": "Town", "enclosed_by": "P0001"},
        {"op": "add_place", "key": "pl-st-mary", "ruling": R, "name": "St Mary", "type": "Parish", "enclosed_by": "key:pl-oakford", "lat": 51.5, "long": -1.25},
        {"op": "add_place", "key": "pl-oakford-2", "ruling": R, "name": "Oakford", "type": "Town"},  # no parent: another place
        {"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Baptism", "date": "1890", "place": "key:pl-st-mary"},
    ]
    res = run(fake, ops)
    assert [r.status for r in res] == ["skip", "done", "done", "done"], [r.actions for r in res]
    parish = fake.store["places"][stable_handle("pl-st-mary")]
    assert parish["placeref_list"] == [{"ref": "town"}]  # the existing town, found by dedupe
    assert (parish["lat"], parish["long"]) == ("51.5", "-1.25")
    assert fake.store["events"][stable_handle("e")]["place"] == parish["handle"]
    assert [r.status for r in run(fake, ops)] == ["skip"] * 4
    assert any("lat and long go together" in e for e in validate(
        [{"op": "add_place", "key": "x", "ruling": R, "name": "A", "type": "Town", "lat": 1}]))


def test_add_repository_and_link_it_to_a_source(fake):
    ops = [
        {"op": "add_repository", "key": "r-archive", "ruling": R, "name": "Example County Archives", "type": "Archive"},
        {"op": "link_repository", "key": "lk", "ruling": R, "source": "S0001", "repository": "key:r-archive",
         "call_number": "5MI149/R13"},
    ]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done", "done"], [r.actions for r in res]
    repo = fake.store["repositories"][stable_handle("r-archive")]
    assert (repo["name"], repo["type"]) == ("Example County Archives", "Archive")
    src = fake.store["sources"]["src1"]
    assert src["reporef_list"] == [{"ref": repo["handle"], "call_number": "5MI149/R13"}]
    assert [r.status for r in run(fake, ops)] == ["skip", "skip"]  # nothing is made or linked twice
    again = [{"op": "add_repository", "key": "r-other-key", "ruling": R, "name": "example county archives", "type": "Archive"}]
    assert [r.status for r in run(fake, again)] == ["skip"]  # same name, found by name
    assert len(fake.store["repositories"]) == 1


def test_link_repository_needs_an_existing_repository(fake):
    ops = [{"op": "link_repository", "key": "lk", "ruling": R, "source": "S0001", "repository": "R0099"}]
    assert [r.status for r in run(fake, ops)] == ["conflict"]


def _two_repos(fake):
    fake.add("repositories", {"handle": "repo1", "name": "Example County Archives", "type": "Archive", "urls": [], "address_list": [], "note_list": []})  # R0001
    fake.add("repositories", {"handle": "repo2", "name": "County Archive (old name)", "type": "Library", "urls": [{"path": "https://old.example", "type": "Web Link", "desc": ""}], "address_list": [], "note_list": []})  # R0002
    fake.add("sources", {"handle": "src2", "title": "Parish register of Shelbyville", "reporef_list": [{"ref": "repo2", "call_number": "B7", "media_type": "Book", "note_list": []}]})  # S0002


def test_update_repository_edits_fields_and_is_idempotent(fake):
    _two_repos(fake)
    ops = [{"op": "update_repository", "key": "u", "ruling": R, "repository": "R0001",
            "set": {"name": "Example County Record Office", "type": "Library", "url": "https://records.example",
                    "address": {"street": "1 Fake Street", "city": "Springfield", "country": "Nowhere"}}}]
    assert [r.status for r in run(fake, ops)] == ["done"]
    repo = fake.store["repositories"]["repo1"]
    assert (repo["name"], repo["type"]) == ("Example County Record Office", "Library")
    assert [u["path"] for u in repo["urls"]] == ["https://records.example"]
    assert repo["address_list"][0]["street"] == "1 Fake Street"
    assert [r.status for r in run(fake, ops)] == ["skip"]
    assert len(fake.store["repositories"]["repo1"]["urls"]) == 1
    clash = [{"op": "update_repository", "key": "u2", "ruling": R, "repository": "R0001",
              "set": {"name": "county archive (OLD name)"}}]
    assert [r.status for r in run(fake, clash)] == ["conflict"]  # another repository has that name


def test_update_repository_dry_run_writes_nothing(fake):
    _two_repos(fake)
    ops = [{"op": "update_repository", "key": "u", "ruling": R, "repository": "R0001", "set": {"type": "Church"}}]
    res = run(fake, ops, dry_run=True)
    assert [r.status for r in res] == ["done"] and fake.writes() == []
    assert any("type" in a for a in res[0].actions)


def test_link_repository_updates_call_number_and_media_type_then_unlinks(fake):
    _two_repos(fake)
    link = [{"op": "link_repository", "key": "l", "ruling": R, "source": "S0001", "repository": "R0001",
             "call_number": "A1", "media_type": "Manuscript"}]
    assert [r.status for r in run(fake, link)] == ["done"]
    ref = fake.store["sources"]["src1"]["reporef_list"][0]
    assert (ref["call_number"], ref["media_type"]) == ("A1", "Manuscript")
    assert [r.status for r in run(fake, link)] == ["skip"]
    fix = [{"op": "link_repository", "key": "l2", "ruling": R, "source": "S0001", "repository": "R0001", "call_number": "A2"}]
    assert [r.status for r in run(fake, fix)] == ["done"]  # an existing link takes the new call number, no second link
    refs = fake.store["sources"]["src1"]["reporef_list"]
    assert len(refs) == 1 and refs[0]["call_number"] == "A2" and refs[0]["media_type"] == "Manuscript"
    off = [{"op": "unlink_repository", "key": "x", "ruling": R, "source": "S0001", "repository": "R0001"}]
    assert [r.status for r in run(fake, off)] == ["done"]
    assert fake.store["sources"]["src1"]["reporef_list"] == []
    assert [r.status for r in run(fake, off)] == ["skip"]
    assert "R0001" in fake.by_id("repositories", "R0001")["gramps_id"]  # the repository itself stays


def test_merge_repository_moves_sources_and_removes_the_loser(fake):
    _two_repos(fake)
    fake.by_id("sources", "S0001")["reporef_list"] = [{"ref": "repo1", "call_number": "", "media_type": "Book", "note_list": []}]
    fake.by_id("sources", "S0001")["reporef_list"].append({"ref": "repo2", "call_number": "C9", "media_type": "Book", "note_list": []})
    ops = [{"op": "merge_repository", "key": "m", "ruling": R, "winner": "R0001", "loser": "R0002", "reason": "same archive"}]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"], res[0].actions
    assert "repo2" not in fake.store["repositories"]
    assert [r["ref"] for r in fake.store["sources"]["src2"]["reporef_list"]] == ["repo1"]
    assert fake.store["sources"]["src2"]["reporef_list"][0]["call_number"] == "B7"
    both = fake.store["sources"]["src1"]["reporef_list"]
    assert [r["ref"] for r in both] == ["repo1"] and both[0]["call_number"] == "C9"  # one entry, call number kept
    assert [u["path"] for u in fake.store["repositories"]["repo1"]["urls"]] == ["https://old.example"]
    assert [r.status for r in run(fake, ops)] == ["skip"]  # a rerun finds the merge note


def test_merge_repository_keeps_media_type_and_notes_of_a_twin_entry(fake):
    _two_repos(fake)
    fake.by_id("sources", "S0001")["reporef_list"] = [
        {"ref": "repo1", "call_number": "A1", "media_type": "", "note_list": ["n-winner"]},
        {"ref": "repo2", "call_number": "C9", "media_type": "Film", "note_list": ["n-loser", "n-winner"]},
    ]
    ops = [{"op": "merge_repository", "key": "m", "ruling": R, "winner": "R0001", "loser": "R0002"}]
    assert [r.status for r in run(fake, ops)] == ["done"]
    (ref,) = fake.store["sources"]["src1"]["reporef_list"]
    assert ref["call_number"] == "A1"  # the winner's own call number stays
    assert ref["media_type"] == "Film" and ref["note_list"] == ["n-winner", "n-loser"]


def test_merge_repository_retries_a_delete_that_failed(fake):
    # the DELETE of the loser answers 503 once: the retry must still delete it, not skip on the merge note
    _two_repos(fake)
    real, failed = fake.request, []

    def request(method, url, **kw):
        if method == "DELETE" and "/repositories/" in url and not failed:
            failed.append(url)
            return Resp(503, "busy")
        return real(method, url, **kw)

    fake.request = request
    ops = [{"op": "merge_repository", "key": "m", "ruling": R, "winner": "R0001", "loser": "R0002"}]
    res = run(fake, ops)
    assert failed and res[0].status == "done", res[0].actions
    assert "repo2" not in fake.store["repositories"]


def test_merge_repository_dry_run_keeps_everything(fake):
    _two_repos(fake)
    ops = [{"op": "merge_repository", "key": "m", "ruling": R, "winner": "R0001", "loser": "R0002"}]
    res = run(fake, ops, dry_run=True)
    assert res[0].status == "done" and fake.writes() == [] and "repo2" in fake.store["repositories"]
    assert any(a.startswith("delete Repository R0002") for a in res[0].actions)


def test_repository_ops_are_validated():
    base = {"key": "k", "ruling": R}
    bad = [
        {**base, "op": "add_repository", "name": "A", "type": " "},
        {**base, "key": "k2", "op": "add_repository", "name": "A", "type": "Archive", "url": "ftp://x"},
        {**base, "key": "k3", "op": "add_repository", "name": "A", "type": "Archive", "address": {"planet": "Mars"}},
        {**base, "key": "k4", "op": "update_repository", "repository": "R0001", "set": {"gramps_id": "R5"}},
        {**base, "key": "k5", "op": "link_repository", "source": "S0001", "repository": "R0001", "media_type": ""},
        {**base, "key": "k6", "op": "unlink_repository", "source": "S0001", "repository": "0a1b2c3d4e5f"},
        {**base, "key": "k7", "op": "merge_repository", "winner": "R0001", "loser": "R0001"},
        {**base, "key": "k8", "op": "add_repository", "name": 123, "type": "Archive"},
    ]
    errors = validate(bad)
    assert len(errors) == 8, errors


def test_a_note_can_be_attached_to_a_repository(fake):
    _two_repos(fake)
    ops = [{"op": "add_note", "key": "n", "ruling": R, "text": "Opening hours checked on the website.",
            "attach": [{"repository": "R0001"}]}]
    assert [r.status for r in run(fake, ops)] == ["done"]
    assert len(fake.store["repositories"]["repo1"]["note_list"]) == 1


def test_a_concurrent_edit_is_not_overwritten(fake):
    # another writer renames Anna right after our first read; the op must start over and keep that rename
    fake.edit_after_read = ("anna", lambda o: o["primary_name"].update(first_name="Annie"))
    ops = [{"op": "set_attribute", "key": "a", "ruling": R, "target": {"person": "I0001"}, "type": "Nickname", "value": "Nan"}]
    res = run(fake, ops)
    assert res[0].status == "done"
    anna = fake.store["people"]["anna"]
    assert anna["primary_name"]["first_name"] == "Annie"
    assert anna["attribute_list"][-1]["value"] == "Nan"


def test_namesake_is_a_conflict_unless_allowed(fake):
    ops = [{"op": "add_person", "key": "p", "ruling": R, "first_name": "anna", "surname": "Example"}]
    res = run(fake, ops)
    assert res[0].status == "conflict" and "already exists as I0001" in res[0].actions[-1]
    assert fake.writes() == []
    ops[0].update(allow_namesake=True, namesake_reason="born forty years later, other parents", namesake_of="I0099")
    res = run(fake, ops)
    assert res[0].status == "conflict" and "namesake_of does not name" in res[0].actions[-1]
    ops[0]["namesake_of"] = ["I0001"]
    res = run(fake, ops)
    assert res[0].status == "done" and "kept apart: born forty years later" in res[0].actions[0]


def test_person_with_empty_surname(fake):
    """A DNA match known only as "Ruth" has no surname: "" is a real value, a missing field is not."""
    ops = [{"op": "add_person", "key": "p-ruth", "ruling": R, "first_name": "Ruth", "surname": "", "gender": "F"}]
    assert validate(ops) == []
    res = run(fake, ops)
    assert res[0].status == "done"
    person = fake.store["people"][stable_handle("p-ruth")]
    assert person["primary_name"]["first_name"] == "Ruth"
    assert person["primary_name"]["surname_list"][0]["surname"] == ""
    assert any("missing ['surname']" in e for e in validate([{"op": "add_person", "key": "q", "ruling": R, "first_name": "Ruth"}]))


def test_strict_change_list():
    errors = "\n".join(validate([
        {"op": "add_person", "key": "a", "ruling": R, "first_name": "X", "surname": "Y", "allow_namesake": True},
        {"op": "add_person", "key": "b", "ruling": R, "first_name": "X", "surname": "Y", "namesake_reason": "r"},
        {"op": "link_child", "key": "c", "ruling": R, "family": "F1", "child": "I1", "probable": True},
        {"op": "add_note", "key": "d1", "ruling": R, "text": "same", "attach": [{"person": "I1"}]},
        {"op": "add_note", "key": "d2", "ruling": "another-ruling", "text": "same", "attach": [{"person": "I1"}]},
    ]))
    assert "allow_namesake needs namesake_reason" in errors
    assert "go with allow_namesake" in errors
    assert "probable: true and probable_reason go together" in errors
    assert "op 5 (add_note 'd2'): the same change as op 4" in errors


def test_probable_link_is_marked_on_the_child_ref(fake):
    kid = fake.add("people", {"handle": "kid", "gender": 1, "primary_name": {"first_name": "Tom", "surname_list": [{"surname": "Example", "primary": True}]}})
    fam = fake.add("families", {"handle": "fam", "mother_handle": "anna"})
    ops = [{"op": "link_child", "key": "l", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"],
            "probable": True, "probable_reason": "parents from the index only"}]
    assert run(fake, ops)[0].status == "done"
    ref = fake.store["families"]["fam"]["child_ref_list"][0]
    note = fake.store["notes"][ref["note_list"][0]]
    assert note["text"]["string"] == "[probable] parents from the index only" and note["type"] == "Research"
    assert run(fake, ops)[0].status == "skip"
    # a link made earlier without its mark gets it; an existing mark with other words counts
    fake.store["families"]["fam"]["child_ref_list"][0]["note_list"] = []
    assert run(fake, [dict(ops[0], key="l2")])[0].status == "done"
    assert run(fake, [dict(ops[0], key="l3", probable_reason="other words")])[0].status == "skip"


def test_preflight_flags_likely_duplicates_before_any_write(fake):
    from gwt_apply.dupes import preflight
    from gwt_apply.client import Client
    birth = fake.add("events", {"handle": "ab", "type": "Baptism", "date": parse_date("1890-05-01")})
    fake.store["people"]["anna"]["event_ref_list"] = [{"ref": birth["handle"], "role": "Primary"}]
    ops = [
        # Anna Example, born 1891: same first name and first surname as I0001, born a year apart
        {"op": "add_person", "key": "p1", "ruling": R, "first_name": "Anna", "surname": "Example Other"},
        {"op": "add_event", "key": "e1", "ruling": R, "person": "key:p1", "type": "Birth", "date": "1891"},
        # two new people with the same name in one list
        {"op": "add_person", "key": "p2", "ruling": R, "first_name": "Rose", "surname": "Sample"},
        {"op": "add_person", "key": "p3", "ruling": R, "first_name": "rose", "surname": "Sámple"},
        # a namesake born much later, with no shared parent: not flagged
        {"op": "add_person", "key": "p4", "ruling": R, "first_name": "Anna", "surname": "Example Third"},
        {"op": "add_event", "key": "e4", "ruling": R, "person": "key:p4", "type": "Birth", "date": "1950"},
    ]
    c = Client("https://gw.example", "u", "pw", session=fake)
    problems = preflight(ops, c)
    assert len(problems) == 2, problems
    assert "'p1'" in problems[0] and "I0001" in problems[0] and "born within two years" in problems[0]
    assert "'p3'" in problems[1] and "key:p2" in problems[1] and "made by another op" in problems[1]
    ops[0].update(allow_namesake=True, namesake_reason="another baptism book", namesake_of="I0001")
    ops[3].update(allow_namesake=True, namesake_reason="twins", namesake_of="key:p2")
    assert preflight(ops, c) == []
    assert fake.writes() == []
    # a rerun after the list went in: the people it made are not duplicates of themselves
    assert [r.status for r in run(fake, ops)] == ["done"] * 6
    assert preflight(ops, c) == []


def test_namesake_of_a_key_from_an_earlier_list(fake):
    """namesake_of may name key:<key> of a person an earlier list made; once that person is in the tree
    (with a Gramps ID of its own) the key still counts as compared, in preflight and in the apply."""
    from gwt_apply.dupes import preflight
    from gwt_apply.client import Client
    first = [{"op": "add_person", "key": "list1-rose", "ruling": R, "first_name": "Rose", "surname": "Sample"}]
    assert run(fake, first)[0].status == "done"
    made = fake.store["people"][stable_handle("list1-rose")]["gramps_id"]
    assert made
    second = [{"op": "add_person", "key": "list2-rose", "ruling": R, "first_name": "Rose", "surname": "Sample",
               "allow_namesake": True, "namesake_reason": "born forty years later, other parents",
               "namesake_of": "key:list1-rose"}]
    c = Client("https://gw.example", "u", "pw", session=fake)
    assert preflight(second, c) == []
    res = run(fake, second)
    assert res[0].status == "done", res[0].actions
    # a key that names nobody in the tree compares with nobody: the real namesake is still flagged
    third = [dict(second[0], key="list3-rose", namesake_of="key:no-such-person")]
    assert preflight(third, c) and made in preflight(third, c)[0]
    assert run(fake, third)[0].status == "conflict"


def test_update_event_fixes_the_existing_event(fake):
    ev = fake.add("events", {"handle": "b1", "type": "Birth", "date": parse_date("1890"), "description": "old"})
    ops = [{"op": "update_event", "key": "u", "ruling": R, "event": ev["gramps_id"],
            "set": {"date": "1891-02-03", "place": "P0001", "description": "fixed"}}]
    assert run(fake, ops)[0].status == "done"
    e = fake.store["events"]["b1"]
    assert (e["date"]["dateval"], e["place"], e["description"]) == ([3, 2, 1891, False], "plc1", "fixed")
    assert run(fake, ops)[0].status == "skip"


def test_update_place_sets_coordinates_on_an_existing_place(fake):
    ops = [{"op": "update_place", "key": "up", "ruling": R, "place": "P0001", "set": {"lat": 47.39, "long": 0.689}}]
    assert run(fake, ops)[0].status == "done"
    pl = fake.store["places"]["plc1"]
    assert (pl["lat"], pl["long"]) == ("47.39", "0.689")
    assert run(fake, ops)[0].status == "skip"
    for bad in ({"lat": 47.39}, {"lat": 95, "long": 0}, {"title": "x"}, {}):
        assert validate([dict(ops[0], key="bad", set=bad)]), bad


def test_update_place_clears_coordinates_with_two_empty_strings(fake):
    # a place no event uses keeps an old point: "" for both lat and long clears it, like "" clears other fields
    _places_under(fake)
    ops = [{"op": "update_place", "key": "clr", "ruling": R, "place": "P0003", "set": {"lat": "", "long": ""}}]
    assert validate(ops) == []
    plan = run(fake, ops, dry_run=True)[0]
    assert plan.status == "done" and fake.writes() == []
    assert any('lat: "1.5" -> ""' in a and 'long: "2.5" -> ""' in a for a in plan.actions), plan.actions
    assert run(fake, ops)[0].status == "done"
    pl = fake.store["places"]["parish"]
    assert (pl["lat"], pl["long"], pl["name"]) == ("", "", {"value": "St Mary"})
    assert run(fake, ops)[0].status == "skip"  # a rerun, and so --verify, finds the point gone
    # a place that never had a point (no lat key at all) is a skip too, not a write of two empty strings
    assert run(fake, [dict(ops[0], place="P0001")])[0].status == "skip"
    # still both or neither: one empty and one set, or one empty alone, is refused
    for bad in ({"lat": "", "long": 2.5}, {"lat": 1.5, "long": ""}, {"lat": ""}, {"lat": None, "long": None}):
        assert validate([dict(ops[0], set=bad)]), bad
    # add_place keeps asking for numbers
    assert validate([{"op": "add_place", "key": "ap", "ruling": R, "name": "A", "type": "Town", "lat": "", "long": ""}])


def _places_under(fake):
    """plc1 (P0001) > town (P0002) > parish (P0003), and a second town, other (P0004), under plc1."""
    fake.add("places", {"handle": "town", "name": {"value": "Oakford"}, "place_type": "Town", "placeref_list": [{"ref": "plc1"}]})
    fake.add("places", {"handle": "parish", "name": {"value": "St Mary"}, "place_type": "Parish",
                        "placeref_list": [{"ref": "town", "date": {"dateval": [0, 0, 1850, False]}}], "lat": "1.5", "long": "2.5"})
    fake.add("places", {"handle": "other", "name": {"value": "Elmbridge"}, "place_type": "Town", "placeref_list": [{"ref": "plc1"}]})


def test_update_place_moves_a_place_under_another_parent(fake):
    _places_under(fake)
    ops = [{"op": "update_place", "key": "mv", "ruling": R, "place": "P0003", "set": {"enclosed_by": "P0004"}}]
    plan = run(fake, ops, dry_run=True)[0]
    assert plan.status == "done" and fake.writes() == []
    res = run(fake, ops)[0]
    assert res.status == "done", res.actions
    parish = fake.store["places"]["parish"]
    assert [r["ref"] for r in parish["placeref_list"]] == ["other"]  # one parent, the old one gone
    assert "date" not in parish["placeref_list"][0]
    assert (parish["name"], parish["lat"], parish["long"]) == ({"value": "St Mary"}, "1.5", "2.5")  # the rest kept
    assert fake.store["places"]["town"]["placeref_list"] == [{"ref": "plc1"}]


def test_update_place_rerun_of_a_move_is_a_skip(fake):
    _places_under(fake)
    ops = [{"op": "update_place", "key": "mv", "ruling": R, "place": "P0003", "set": {"enclosed_by": "P0004"}}]
    assert run(fake, ops)[0].status == "done"
    before = len(fake.writes())
    res = run(fake, ops)[0]
    assert res.status == "skip" and "already has those values" in res.actions[-1]
    assert fake.writes()[before:] == []
    # already under that parent from the start, with a dated PlaceRef: a skip that leaves the PlaceRef as it is
    same = [dict(ops[0], key="same", set={"enclosed_by": "P0002"}, place="P0003")]
    fake.store["places"]["parish"]["placeref_list"] = [{"ref": "town", "date": {"dateval": [0, 0, 1850, False]}}]
    assert run(fake, same)[0].status == "skip"
    assert fake.store["places"]["parish"]["placeref_list"][0]["date"] == {"dateval": [0, 0, 1850, False]}


def test_update_place_refuses_a_parent_that_does_not_exist(fake):
    _places_under(fake)
    ops = [{"op": "update_place", "key": "mv", "ruling": R, "place": "P0003", "set": {"enclosed_by": "P0999"}}]
    res = run(fake, ops)[0]
    assert res.status == "conflict" and "no Place with Gramps ID P0999" in res.actions[-1]
    assert fake.store["places"]["parish"]["placeref_list"][0]["ref"] == "town"
    for bad in ({"enclosed_by": "town"}, {"enclosed_by": None}, {"enclosed_by": "P0003"}):
        assert validate([dict(ops[0], key="bad", set=bad)]), bad


def test_update_place_refuses_a_move_that_makes_a_loop(fake):
    _places_under(fake)
    for parent in ("P0003", "P0002"):  # the top place under its grandchild, then under its child
        ops = [{"op": "update_place", "key": "loop", "ruling": R, "place": "P0001", "set": {"enclosed_by": parent}}]
        res = run(fake, ops)[0]
        assert res.status == "conflict" and "would make a loop" in res.actions[-1], res.actions
    assert fake.store["places"]["plc1"].get("placeref_list") in (None, [])  # nothing written


def test_verify_sees_a_move_undone_after_the_apply(fake, tmp_path, env, capsys):
    _places_under(fake)
    p = tmp_path / "move.jsonl"
    p.write_text(json.dumps({"op": "update_place", "key": "mv", "ruling": R, "place": "P0003",
                             "set": {"enclosed_by": "P0004"}}) + "\n")
    assert main([str(p), "--verify"]) == 1
    assert "differs: Place P0003 placeref_list" in capsys.readouterr().out
    assert main([str(p), "--apply"]) == 0
    capsys.readouterr()
    assert main([str(p), "--verify"]) == 0
    fake.store["places"]["parish"]["placeref_list"] = [{"ref": "town"}]  # moved back by hand
    assert main([str(p), "--verify"]) == 1


def test_update_place_sees_a_loop_through_a_second_parent_of_the_new_parent(fake):
    a = fake.add("places", {"handle": "pa", "name": {"value": "Aville"}, "place_type": "Town", "placeref_list": []})
    fake.add("places", {"handle": "pc", "name": {"value": "Cshire"}, "place_type": "County", "placeref_list": []})
    b = fake.add("places", {"handle": "pb", "name": {"value": "Bshire"}, "place_type": "County",
                            "placeref_list": [{"ref": "pc"}, {"ref": "pa"}]})   # B sits under C and under A
    loop = [{"op": "update_place", "key": "lp", "ruling": R, "place": a["gramps_id"], "set": {"enclosed_by": b["gramps_id"]}}]
    assert run(fake, loop)[0].status == "conflict"
    assert fake.store["places"]["pa"]["placeref_list"] == []


def test_update_place_renames_a_place_and_keeps_the_rest(fake):
    _places_under(fake)
    fake.store["places"]["parish"]["name"] = {"value": "St Mary", "lang": "en", "date": {"dateval": [0, 0, 1850, False]}}
    ops = [{"op": "update_place", "key": "rn", "ruling": R, "place": "P0003", "set": {"name": " St Mary the Virgin "}}]
    assert run(fake, ops, dry_run=True)[0].status == "done" and fake.writes() == []
    res = run(fake, ops)[0]
    assert res.status == "done", res.actions
    parish = fake.store["places"]["parish"]
    assert parish["name"]["value"] == "St Mary the Virgin"
    assert (parish["name"]["lang"], parish["name"]["date"]) == ("en", {"dateval": [0, 0, 1850, False]})
    assert [r["ref"] for r in parish["placeref_list"]] == ["town"] and parish["lat"] == "1.5"
    before = len(fake.writes())
    res = run(fake, ops)[0]  # a rerun: the name is already that text
    assert res.status == "skip" and "already has those values" in res.actions[-1]
    assert fake.writes()[before:] == []
    for bad in ({"name": ""}, {"name": "  "}, {"name": None}, {"name": {"value": "X"}}):
        assert validate([dict(ops[0], key="bad", set=bad)]), bad


def test_update_place_refuses_a_name_a_sibling_already_has(fake):
    _places_under(fake)
    fake.add("places", {"handle": "parish2", "name": {"value": "St Mark"}, "place_type": "Parish", "placeref_list": [{"ref": "town"}]})
    ops = [{"op": "update_place", "key": "rn", "ruling": R, "place": "P0003", "set": {"name": "st márk"}}]
    res = run(fake, ops)[0]
    assert res.status == "conflict" and "P0005" in res.actions[-1] and "merge" in res.actions[-1], res.actions
    assert fake.store["places"]["parish"]["name"]["value"] == "St Mary"
    # a place of another type with that name under the same parent is not a duplicate: allowed
    fake.add("places", {"handle": "chapel", "name": {"value": "Hilltop"}, "place_type": "Building", "placeref_list": [{"ref": "town"}]})
    assert run(fake, [dict(ops[0], key="rn3", set={"name": "Hilltop"})])[0].status == "done"
    # the same name under another parent is another place: allowed
    other = [dict(ops[0], key="rn2", set={"name": "St Mark", "enclosed_by": "P0004"})]
    assert run(fake, other)[0].status == "done"


def test_verify_sees_a_rename_undone_after_the_apply(fake, tmp_path, env, capsys):
    _places_under(fake)
    p = tmp_path / "rename.jsonl"
    p.write_text(json.dumps({"op": "update_place", "key": "rn", "ruling": R, "place": "P0003",
                             "set": {"name": "St Mary the Virgin"}}) + "\n")
    assert main([str(p), "--apply"]) == 0
    assert main([str(p), "--verify"]) == 0
    fake.store["places"]["parish"]["name"] = {"value": "St Mary"}  # renamed back by hand
    capsys.readouterr()
    assert main([str(p), "--verify"]) == 1
    assert "differs: Place P0003 name" in capsys.readouterr().out


def test_add_tag_puts_a_tag_on_an_existing_object_and_makes_it_once(fake):
    ops = [{"op": "add_tag", "key": "t1", "ruling": R, "target": {"place": "P0001"}, "name": "Hypothesis"}]
    assert run(fake, ops)[0].status == "done"
    tags = [t for t in fake.store["tags"].values() if t["name"] == "Hypothesis"]
    assert len(tags) == 1
    assert fake.store["places"]["plc1"]["tag_list"] == [tags[0]["handle"]]
    assert run(fake, ops)[0].status == "skip"
    assert len([t for t in fake.store["tags"].values() if t["name"] == "Hypothesis"]) == 1
    for bad in (dict(ops[0], key="b1", name=" "), dict(ops[0], key="b2", target={"place": "0123456789abcdef0123456789ab"})):
        assert validate([bad]), bad


def test_add_tag_keeps_the_tags_the_object_has_and_reaches_a_note(fake):
    fake.add("tags", {"handle": "tag-other", "name": "Other"})
    fake.store["places"]["plc1"]["tag_list"] = ["tag-other"]
    ops = [{"op": "add_note", "key": "n", "ruling": R, "text": "Maybe the same man.", "attach": [{"person": "I0001"}]},
           {"op": "add_tag", "key": "t1", "ruling": R, "target": {"place": "P0001"}, "name": "Hypothesis"},
           {"op": "add_tag", "key": "t2", "ruling": R, "target": {"note": "key:n"}, "name": "Hypothesis"}]
    assert [r.status for r in run(fake, ops)] == ["done", "done", "done"]
    tag = next(t["handle"] for t in fake.store["tags"].values() if t["name"] == "Hypothesis")
    assert fake.store["places"]["plc1"]["tag_list"] == ["tag-other", tag]
    assert fake.store["notes"][stable_handle("n")]["tag_list"] == [tag]
    assert [r.status for r in run(fake, ops)] == ["skip", "skip", "skip"]


def test_add_tag_refuses_a_target_that_cannot_carry_tags_before_writing():
    op = {"op": "add_tag", "key": "t", "ruling": R, "name": "Hypothesis"}
    for bad in ({"child_ref": {"family": "F0001", "child": "I0001"}}, {"association": {"person": "I0001", "target": "I0002"}},
                {"bogus": "I0001"}, {"note": ""}, {"note": None}, {"note": "N0001", "person": "I0001"}):
        assert validate([dict(op, target=bad)]), bad


def _tagged_place(fake):
    fake.add("tags", {"handle": "tag-weak", "name": "Weak"})
    fake.add("tags", {"handle": "tag-other", "name": "Other"})
    fake.store["places"]["plc1"]["tag_list"] = ["tag-other", "tag-weak"]
    return [{"op": "remove_tag", "key": "rt", "ruling": R, "target": {"place": "P0001"}, "name": "Weak"}]


def test_remove_tag_takes_one_tag_off_and_keeps_the_tag_and_the_rest(fake):
    ops = _tagged_place(fake)
    assert run(fake, ops, dry_run=True)[0].status == "done" and fake.writes() == []
    res = run(fake, ops)[0]
    assert res.status == "done", res.actions
    place = fake.store["places"]["plc1"]
    assert place["tag_list"] == ["tag-other"] and place["name"] == {"value": "Springfield"}
    assert "tag-weak" in fake.store["tags"]  # the tag itself stays in the tree
    before = len(fake.writes())
    res = run(fake, ops)[0]  # a rerun: the tag is already off, which a list must allow with expect: absent
    assert res.status == "conflict" and "does not have the tag" in res.actions[-1], res.actions
    res = run(fake, [dict(ops[0], expect="absent")])[0]
    assert res.status == "skip" and "does not have the tag" in res.actions[-1], res.actions
    assert fake.writes()[before:] == []


def test_remove_tag_with_a_name_the_tree_has_no_tag_for_is_a_conflict(fake):
    ops = _tagged_place(fake)
    res = run(fake, [dict(ops[0], name="Waek")])[0]
    assert res.status == "conflict" and "no tag 'Waek'" in res.actions[-1], res.actions
    assert fake.store["places"]["plc1"]["tag_list"] == ["tag-other", "tag-weak"] and fake.writes() == []
    for bad in ({"child_ref": {"family": "F0001", "child": "I0001"}}, {"note": ""}, {"place": "0123456789abcdef0123456789ab"}):
        assert validate([dict(ops[0], target=bad)]), bad
    assert validate([dict(ops[0], name=" ")])


def test_verify_sees_a_removed_tag_put_back(fake, tmp_path, env, capsys):
    ops = _tagged_place(fake)
    p = tmp_path / "untag.jsonl"
    p.write_text(json.dumps(ops[0]) + "\n")
    assert main([str(p), "--verify"]) == 1
    assert "differs: Place P0001 tag_list" in capsys.readouterr().out
    assert main([str(p), "--apply"]) == 0
    assert main([str(p), "--verify"]) == 0
    fake.store["places"]["plc1"]["tag_list"] = ["tag-weak"]  # put back by hand
    assert main([str(p), "--verify"]) == 1
    fake.store["places"]["plc1"]["tag_list"] = []
    del fake.store["tags"]["tag-weak"]  # no tag of that name: --verify agrees with --apply, a conflict
    capsys.readouterr()
    assert main([str(p), "--verify"]) == 1
    assert "no tag 'Weak'" in capsys.readouterr().out


def test_remove_tag_reads_the_tag_it_takes_off(fake):
    """A snapshot apply only checks what was read: a tag renamed since the snapshot must stop the run."""
    ops = _tagged_place(fake)
    assert run(fake, ops)[0].status == "done"
    assert ("GET", "/api/tags/tag-weak") in fake.calls


def _two_people_and_events(fake):
    """I0002 lists a residence, its birth (index 1) and its death (index 2); I0003 lists its own birth."""
    for h, gid, t in (("ev-res", "E0001", "Residence"), ("ev-b2", "E0002", "Birth"), ("ev-d2", "E0003", "Death"),
                      ("ev-b3", "E0004", "Birth")):
        fake.add("events", {"handle": h, "gramps_id": gid, "type": t})
    ref = lambda h, role="Primary": {"ref": h, "role": role, "citation_list": [], "note_list": [], "private": False}
    fake.add("people", {"handle": "bob", "gramps_id": "I0002", "gender": 1, "primary_name": {"first_name": "Bob"},
                        "event_ref_list": [ref("ev-res"), ref("ev-b2"), ref("ev-d2")],
                        "birth_ref_index": 1, "death_ref_index": 2})
    fake.add("people", {"handle": "carl", "gramps_id": "I0003", "gender": 1, "primary_name": {"first_name": "Carl"},
                        "event_ref_list": [ref("ev-b3")], "birth_ref_index": 0, "death_ref_index": -1})
    fake.add("families", {"handle": "fam1", "gramps_id": "F0001", "father_handle": "carl"})
    return fake.store["people"]["bob"], fake.store["people"]["carl"]


def _move(event, src, dst, key="mv"):
    return [{"op": "move_event", "key": key, "ruling": R, "event": event, "from": src, "to": dst}]


def test_move_event_moves_the_ref_with_its_role_and_recomputes_both_indexes(fake):
    bob, carl = _two_people_and_events(fake)
    bob["event_ref_list"][2]["citation_list"] = ["cit-x"]
    ops = _move("E0003", {"person": "I0002"}, {"person": "I0003"})  # Bob's death, which is Carl's
    assert run(fake, ops, dry_run=True)[0].status == "done" and fake.writes() == []
    res = run(fake, ops)[0]
    assert res.status == "done", res.actions
    bob, carl = fake.store["people"]["bob"], fake.store["people"]["carl"]
    assert [r["ref"] for r in bob["event_ref_list"]] == ["ev-res", "ev-b2"]
    assert (bob["birth_ref_index"], bob["death_ref_index"]) == (1, -1)  # the death left: -1
    assert [r["ref"] for r in carl["event_ref_list"]] == ["ev-b3", "ev-d2"]
    assert carl["event_ref_list"][1]["role"] == "Primary" and carl["event_ref_list"][1]["citation_list"] == ["cit-x"]
    assert (carl["birth_ref_index"], carl["death_ref_index"]) == (0, 1)  # the moved death is Carl's death now
    # the new owner first, then the old one: a failure in between leaves the event on both, never on neither
    puts = [c for c in fake.writes() if c[0] == "PUT"]
    assert puts == [("PUT", "/api/people/carl"), ("PUT", "/api/people/bob")]
    before = len(fake.writes())
    res = run(fake, ops)[0]
    assert res.status == "skip" and "already on Person I0003" in res.actions[-1], res.actions
    assert fake.writes()[before:] == []


def test_move_event_shifts_the_later_indexes_when_an_earlier_ref_leaves(fake):
    _two_people_and_events(fake)
    res = run(fake, _move("E0001", {"person": "I0002"}, {"family": "F0001"}))[0]  # the residence, index 0
    assert res.status == "done", res.actions
    bob = fake.store["people"]["bob"]
    assert [r["ref"] for r in bob["event_ref_list"]] == ["ev-b2", "ev-d2"]
    assert (bob["birth_ref_index"], bob["death_ref_index"]) == (0, 1)  # both still on the birth and the death
    assert [r["ref"] for r in fake.store["families"]["fam1"]["event_ref_list"]] == ["ev-res"]
    # and the birth itself: off Bob (-1), onto Carl, who has none once his own is gone
    fake.store["people"]["carl"]["event_ref_list"] = [{"ref": "ev-res", "role": "Witness"}]
    fake.store["people"]["carl"]["birth_ref_index"] = -1
    res = run(fake, _move("E0002", {"person": "I0002"}, {"person": "I0003"}, key="mv2"))[0]
    assert res.status == "done", res.actions
    bob, carl = fake.store["people"]["bob"], fake.store["people"]["carl"]
    assert (bob["birth_ref_index"], bob["death_ref_index"]) == (-1, 0)
    assert (carl["birth_ref_index"], carl["death_ref_index"]) == (1, -1)


def test_move_event_between_a_person_and_a_family_swaps_primary_and_family(fake):
    """A marriage entered on a person belongs to the family in role Family, and back again; `role` overrides."""
    bob, _ = _two_people_and_events(fake)
    fake.add("events", {"handle": "ev-m", "gramps_id": "E0005", "type": "Marriage"})
    bob["event_ref_list"].append({"ref": "ev-m", "role": "Primary", "citation_list": ["cit-m"]})
    res = run(fake, _move("E0005", {"person": "I0002"}, {"family": "F0001"}))[0]
    assert res.status == "done", res.actions
    (moved,) = fake.store["families"]["fam1"]["event_ref_list"]
    assert (moved["ref"], moved["role"], moved["citation_list"]) == ("ev-m", "Family", ["cit-m"])
    res = run(fake, _move("E0005", {"family": "F0001"}, {"person": "I0003"}, key="mv2"))[0]
    assert res.status == "done", res.actions
    assert fake.store["people"]["carl"]["event_ref_list"][-1]["role"] == "Primary"
    op = dict(_move("E0005", {"person": "I0003"}, {"family": "F0001"}, key="mv3")[0], role="Unknown")
    res = run(fake, [op])[0]
    assert res.status == "done", res.actions
    assert fake.store["families"]["fam1"]["event_ref_list"][-1]["role"] == "Unknown"
    assert validate([op]) == [] and validate([dict(op, role=" ")])


def test_move_event_refuses_a_second_primary_birth_on_the_new_person(fake):
    """One birth and one death, as add_event: merge the two instead."""
    _two_people_and_events(fake)
    res = run(fake, _move("E0002", {"person": "I0002"}, {"person": "I0003"}))[0]  # Carl has his own birth
    assert res.status == "conflict" and "already has a Primary Birth (Event E0004)" in res.actions[-1], res.actions
    assert fake.writes() == []


def test_move_event_points_the_old_index_at_the_other_birth_left(fake):
    """A person entered with two births: moving the indexed one leaves the other as the birth, never -1."""
    bob, _ = _two_people_and_events(fake)
    fake.add("events", {"handle": "ev-b2b", "gramps_id": "E0005", "type": "Birth"})
    bob["event_ref_list"].append({"ref": "ev-b2b", "role": "Primary"})  # index 3, a second birth
    fake.store["people"]["carl"]["event_ref_list"] = []
    fake.store["people"]["carl"]["birth_ref_index"] = -1
    res = run(fake, _move("E0002", {"person": "I0002"}, {"person": "I0003"}))[0]
    assert res.status == "done", res.actions
    bob = fake.store["people"]["bob"]
    assert [r["ref"] for r in bob["event_ref_list"]] == ["ev-res", "ev-d2", "ev-b2b"]
    assert (bob["birth_ref_index"], bob["death_ref_index"]) == (2, 1)
    assert fake.store["people"]["carl"]["birth_ref_index"] == 0


def test_move_event_conflicts_when_the_tree_is_not_what_the_op_expects(fake):
    _two_people_and_events(fake)
    res = run(fake, _move("E0004", {"person": "I0002"}, {"person": "I0001"}))[0]  # Bob never listed Carl's birth
    assert res.status == "conflict" and "does not list Event E0004" in res.actions[-1], res.actions
    fake.store["people"]["carl"]["event_ref_list"].append({"ref": "ev-res", "role": "Witness"})
    res = run(fake, _move("E0001", {"person": "I0002"}, {"person": "I0003"}))[0]
    assert res.status == "conflict" and "another reference" in res.actions[-1], res.actions
    assert fake.writes() == []
    fake.store["people"]["bob"]["event_ref_list"].append({"ref": "ev-res", "role": "Witness"})
    res = run(fake, _move("E0001", {"person": "I0002"}, {"person": "I0001"}))[0]  # listed twice: which role?
    assert res.status == "conflict" and "2 times" in res.actions[-1], res.actions
    made = [{"op": "add_person", "key": "p", "ruling": R, "first_name": "Dan", "surname": "Example"},
            {"op": "add_event", "key": "e", "ruling": R, "person": "key:p", "type": "Census"}]
    assert [r.status for r in run(fake, made)] == ["done", "done"]
    dan = fake.store["people"][stable_handle("p")]["gramps_id"]
    res = run(fake, _move("key:e", {"person": "key:p"}, {"person": dan}))[0]  # one person, two names for it
    assert res.status == "conflict" and "both Person" in res.actions[-1], res.actions
    assert [r["ref"] for r in fake.store["people"][stable_handle("p")]["event_ref_list"]] == [stable_handle("e")]
    op = _move("E0001", {"person": "I0002"}, {"person": "I0003"})[0]
    for bad in (dict(op, to={"person": "I0002"}), dict(op, to={"event": "E0002"}), dict(op, event="ev-res"),
                dict(op, **{"from": {"person": "0123456789abcdef0123456789ab"}})):
        assert validate([bad]), bad
    assert validate([op]) == []


def _unlink_ev(event, owner, key="ul", **extra):
    return [{"op": "unlink_event", "key": key, "ruling": R, "event": event, "from": owner, **extra}]


def test_unlink_event_takes_the_ref_off_and_leaves_the_event_in_the_tree(fake):
    _two_people_and_events(fake)
    ops = _unlink_ev("E0003", {"person": "I0002"})  # Bob's death
    assert run(fake, ops, dry_run=True)[0].status == "done" and fake.writes() == []
    res = run(fake, ops)[0]
    assert res.status == "done", res.actions
    bob = fake.store["people"]["bob"]
    assert [r["ref"] for r in bob["event_ref_list"]] == ["ev-res", "ev-b2"]
    assert (bob["birth_ref_index"], bob["death_ref_index"]) == (1, -1)  # the death left: -1
    assert fake.store["events"]["ev-d2"]["gramps_id"] == "E0003"  # the event itself stays
    assert [c for c in fake.writes() if c[0] in ("DELETE", "POST")] == []
    assert [c for c in fake.writes() if c[0] == "PUT"] == [("PUT", "/api/people/bob")]


def test_unlink_event_moves_the_birth_index_to_the_other_birth_the_person_still_lists(fake):
    _two_people_and_events(fake)
    fake.add("events", {"handle": "ev-b2b", "gramps_id": "E0006", "type": "Birth"})
    bob = fake.store["people"]["bob"]
    bob["event_ref_list"].append({"ref": "ev-b2b", "role": "Primary", "citation_list": [], "note_list": [],
                                  "private": False})  # a second Primary birth, at index 3
    assert run(fake, _unlink_ev("E0002", {"person": "I0002"}))[0].status == "done"  # the indexed birth leaves
    bob = fake.store["people"]["bob"]
    assert [r["ref"] for r in bob["event_ref_list"]] == ["ev-res", "ev-d2", "ev-b2b"]
    assert (bob["birth_ref_index"], bob["death_ref_index"]) == (2, 1)  # the other birth takes over; the death follows


def test_unlink_event_keeps_the_later_indexes_on_their_events(fake):
    _two_people_and_events(fake)
    assert run(fake, _unlink_ev("E0001", {"person": "I0002"}))[0].status == "done"  # the residence, index 0
    bob = fake.store["people"]["bob"]
    assert [r["ref"] for r in bob["event_ref_list"]] == ["ev-b2", "ev-d2"]
    assert (bob["birth_ref_index"], bob["death_ref_index"]) == (0, 1)


def test_unlink_event_works_on_a_family(fake):
    _two_people_and_events(fake)
    fake.add("events", {"handle": "ev-m", "gramps_id": "E0005", "type": "Marriage"})
    fake.store["families"]["fam1"]["event_ref_list"] = [{"ref": "ev-m", "role": "Family"}]
    assert run(fake, _unlink_ev("E0005", {"family": "F0001"}))[0].status == "done"
    assert fake.store["families"]["fam1"]["event_ref_list"] == []
    assert "ev-m" in fake.store["events"]


def test_unlink_event_that_is_not_listed_is_a_conflict_unless_expect_absent(fake):
    _two_people_and_events(fake)
    res = run(fake, _unlink_ev("E0004", {"person": "I0002"}))[0]  # Carl's birth, never Bob's
    assert res.status == "conflict" and "does not list Event E0004" in res.actions[-1], res.actions
    assert fake.writes() == []
    res = run(fake, _unlink_ev("E0004", {"person": "I0002"}, expect="absent"))[0]
    assert res.status == "skip" and "expect: absent" in res.actions[-1], res.actions
    assert fake.writes() == []


def test_unlink_event_refuses_a_ref_that_carries_citations_and_a_double_listing(fake):
    bob, _ = _two_people_and_events(fake)
    bob["event_ref_list"][2]["citation_list"] = ["cit-x"]
    res = run(fake, _unlink_ev("E0003", {"person": "I0002"}))[0]
    assert res.status == "conflict" and "citation_list" in res.actions[-1], res.actions
    assert fake.writes() == []
    bob["event_ref_list"][2]["citation_list"] = []
    bob["event_ref_list"].append({"ref": "ev-d2", "role": "Witness"})
    res = run(fake, _unlink_ev("E0003", {"person": "I0002"}))[0]
    assert res.status == "conflict" and "2 times" in res.actions[-1], res.actions
    assert fake.writes() == []


def test_unlink_event_is_checked_before_any_write(fake):
    op = _unlink_ev("E0003", {"person": "I0002"})[0]
    assert validate([op]) == []
    for bad in (dict(op, **{"from": {"event": "E0002"}}), dict(op, expect="maybe"), dict(op, event="ev-d2"), dict(op, **{"from": {"person": "0123456789abcdef0123456789ab"}}),
                {k: v for k, v in op.items() if k != "from"}, dict(op, to={"person": "I0003"})):
        assert validate([bad]), bad


def test_move_event_stopped_between_its_writes_is_finished_by_a_rerun(fake, monkeypatch):
    _two_people_and_events(fake)
    real = fake.request

    def refuse_bob(method, url, **kw):  # the second write fails for good
        if method == "PUT" and url.endswith("/people/bob"):
            return Resp(403, "forbidden")
        return real(method, url, **kw)

    monkeypatch.setattr(fake, "request", refuse_bob)
    ops = _move("E0001", {"person": "I0002"}, {"person": "I0003"})
    res = run(fake, ops)[0]
    assert res.status == "error"
    assert any("now on both Person I0002 and Person I0003" in a for a in res.actions), res.actions
    assert "ev-res" in [r["ref"] for r in fake.store["people"]["bob"]["event_ref_list"]]  # on both, never on neither
    assert "ev-res" in [r["ref"] for r in fake.store["people"]["carl"]["event_ref_list"]]
    monkeypatch.setattr(fake, "request", real)
    res = run(fake, ops)[0]
    assert res.status == "done" and any("finishing the move" in a for a in res.actions), res.actions
    bob, carl = fake.store["people"]["bob"], fake.store["people"]["carl"]
    assert [r["ref"] for r in bob["event_ref_list"]] == ["ev-b2", "ev-d2"]
    assert (bob["birth_ref_index"], bob["death_ref_index"]) == (0, 1)
    assert [r["ref"] for r in carl["event_ref_list"]] == ["ev-b3", "ev-res"]


def test_move_event_warns_on_every_try_when_the_second_write_keeps_failing(fake, monkeypatch):
    """A 503 is retried: the try that gives up must still say the event is on both owners."""
    _two_people_and_events(fake)
    real = fake.request

    def busy_bob(method, url, **kw):
        if method == "PUT" and url.endswith("/people/bob"):
            return Resp(503, "busy")
        return real(method, url, **kw)

    monkeypatch.setattr(fake, "request", busy_bob)
    res = run(fake, _move("E0001", {"person": "I0002"}, {"person": "I0003"}))[0]
    assert res.status == "error"
    assert any(a.startswith("warning:") and "on both Person I0002 and Person I0003" in a for a in res.actions), res.actions


def test_move_event_whose_first_answer_was_lost_says_the_reread_found_it(fake):
    _two_people_and_events(fake)
    fake.drop_after = ("PUT", "/api/people/carl")  # Carl's write lands, its answer does not
    res = run(fake, _move("E0001", {"person": "I0002"}, {"person": "I0003"}))[0]
    assert res.status == "done", res.actions
    assert any("PUT /people/carl; the re-read shows the change in place" in a for a in res.actions), res.actions
    assert not any("did not find it" in a for a in res.actions), res.actions
    assert [r["ref"] for r in fake.store["people"]["carl"]["event_ref_list"]] == ["ev-b3", "ev-res"]
    assert "ev-res" not in [r["ref"] for r in fake.store["people"]["bob"]["event_ref_list"]]


def test_verify_sees_a_moved_event_moved_back(fake, tmp_path, env, capsys):
    _two_people_and_events(fake)
    p = tmp_path / "move.jsonl"
    p.write_text(json.dumps(_move("E0003", {"person": "I0002"}, {"person": "I0003"})[0]) + "\n")
    assert main([str(p), "--verify"]) == 1
    assert main([str(p), "--apply"]) == 0
    capsys.readouterr()
    assert main([str(p), "--verify"]) == 0
    bob, carl = fake.store["people"]["bob"], fake.store["people"]["carl"]
    bob["event_ref_list"].append(carl["event_ref_list"].pop())  # moved back by hand
    assert main([str(p), "--verify"]) == 1
    assert "differs: Person I0003 event_ref_list" in capsys.readouterr().out


def test_move_event_counts_only_primary_births_and_deaths(fake):
    """A birth someone only witnessed is not their birth: it never blocks a move, never becomes their index."""
    bob, carl = _two_people_and_events(fake)
    fake.add("events", {"handle": "ev-bw", "gramps_id": "E0005", "type": "Birth"})
    bob["event_ref_list"].append({"ref": "ev-bw", "role": "Witness"})  # Bob witnessed this birth
    carl["event_ref_list"] = [{"ref": "ev-bw", "role": "Witness"}]  # and so did Carl, who has no birth of his own
    carl["birth_ref_index"] = -1
    res = run(fake, _move("E0002", {"person": "I0002"}, {"person": "I0003"}))[0]  # Bob's own birth, onto Carl
    assert res.status == "done", res.actions
    bob, carl = fake.store["people"]["bob"], fake.store["people"]["carl"]
    assert bob["birth_ref_index"] == -1  # the witnessed birth left behind is not Bob's birth
    assert carl["birth_ref_index"] == 1  # the moved birth is Carl's, the witnessed one did not block it
    fake.add("people", {"handle": "dora", "gramps_id": "I0004", "gender": 0, "primary_name": {"first_name": "Dora"},
                        "event_ref_list": [{"ref": "ev-b3", "role": "Primary"}], "birth_ref_index": 0})
    res = run(fake, _move("E0005", {"person": "I0002"}, {"person": "I0004"}, key="mv2"))[0]  # a witness, not a birth
    assert res.status == "done", res.actions
    assert fake.store["people"]["dora"]["birth_ref_index"] == 0


def test_a_move_event_finishing_a_move_does_not_label_the_next_ops_lost_answer(fake):
    """The re-read flag is per op: the next op whose lost write did not land still says this try wrote it."""
    bob, carl = _two_people_and_events(fake)
    carl["event_ref_list"].append(dict(bob["event_ref_list"][0]))  # a half-done move of the residence
    _note(fake, "n1", "Father read as Denis (?)")
    _script(fake, ("PUT", "/api/notes/", _refused))
    res = run(fake, [_move("E0001", {"person": "I0002"}, {"person": "I0003"})[0], NOTE_OP])
    assert [r.status for r in res] == ["done", "done"], [r.actions for r in res]
    assert any("finishing the move" in a for a in res[0].actions), res[0].actions
    assert not res[1].answer_lost, res[1].actions
    assert _lost_lines(res[1]) == [
        "answer lost on try 1: PUT /notes/n1; the re-read did not find it, so this try wrote it"], res[1].actions


def test_coordinates_that_are_not_numbers_are_a_validation_error():
    # float(None) is a TypeError: it must come out as a line in the error list, not a crash
    for bad in (None, "north", [1]):
        up = {"op": "update_place", "key": "up", "ruling": R, "place": "P0001", "set": {"lat": bad, "long": 0.6}}
        add = {"op": "add_place", "key": "ap", "ruling": R, "name": "A", "type": "Town", "lat": 1, "long": bad}
        errors = validate([up, add])
        assert len(errors) == 2 and all("number" in e for e in errors), errors


def test_citation_and_note_on_a_child_ref(fake):
    kid = fake.add("people", {"handle": "kid", "gender": 1, "primary_name": {"first_name": "Tom", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("families", {"handle": "fam", "mother_handle": "anna", "child_ref_list": [{"ref": "kid", "frel": "Birth", "mrel": "Birth"}]})  # F0001
    link = {"child_ref": {"family": "F0001", "child": kid["gramps_id"]}}
    ops = [
        {"op": "add_citation", "key": "c", "ruling": R, "source": "S0001", "page": "no. 9", "attach": [link, {"person": kid["gramps_id"]}]},
        {"op": "add_note", "key": "n", "ruling": R, "type": "Research", "text": "[probable] parents from the index only", "attach": [link]},
    ]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done", "done"], [r.actions for r in res]
    ref = fake.store["families"]["fam"]["child_ref_list"][0]
    assert ref["citation_list"] == [stable_handle("c")] and ref["note_list"] == [stable_handle("n")]
    assert fake.store["people"]["kid"]["citation_list"] == [stable_handle("c")]
    # a note with the same text already on the child_ref is reused, by another key
    ops2 = [dict(ops[1], key="n2")]
    assert run(fake, ops2)[0].status == "skip" and len(fake.store["notes"]) == 1
    # a child that is not in the family is a conflict
    bad = [dict(ops[1], key="n3", text="other", attach=[{"child_ref": {"family": "F0001", "child": "I0001"}}])]
    res = run(fake, bad)
    assert res[0].status == "conflict" and "is not a child of" in res[0].actions[-1]
    media = {"op": "add_media", "key": "m", "ruling": R, "file": __file__, "path": "x.py", "attach": [link]}
    assert any("cannot carry" in e for e in validate([media]))


def test_place_and_namesake_matching_ignore_case_and_accents(fake):
    fake.add("places", {"handle": "pz", "name": {"value": "Mónte Alto"}, "place_type": "Locality", "placeref_list": [{"ref": "plc1"}]})
    ops = [{"op": "add_place", "key": "pl", "ruling": R, "name": "monte  alto", "type": "locality", "enclosed_by": "P0001"},
           {"op": "add_person", "key": "p", "ruling": R, "first_name": "ANNA", "surname": "Exámple"}]
    res = run(fake, ops)
    assert res[0].status == "skip"
    assert res[1].status == "conflict" and "I0001" in res[1].actions[-1]


def test_one_apply_per_tree(fake, monkeypatch):
    from gwt_apply import lock as lockmod
    from gwt_apply.lock import LOCK_HANDLE, LockHeld, TreeLock, read_lock
    c = Client("https://gw.example", "u", "pw", dry_run=False, session=fake)
    other = TreeLock(c, "run-other", retry_wait=0)
    fake.busy = 2  # "database is locked" twice: the lock waits and tries again
    other.acquire()
    mine = TreeLock(c, "run-mine")
    with pytest.raises(LockHeld, match="run-other"):
        mine.acquire()
    # an apply that holds the lock keeps it fresh; one that lost it stops
    clock = [lockmod._now()]
    monkeypatch.setattr(lockmod, "_now", lambda: clock[0])
    clock[0] += 600
    other.refresh()
    assert read_lock(c)["expires_ts"] == clock[0] + 900
    # a dead holder's lock expires and is taken over; --break-lock takes it at once
    clock[0] += 1000
    assert "took over the lock of run run-other" in mine.acquire()
    with pytest.raises(LockHeld, match="lost the lock"):
        clock[0] += 500
        other.refresh()
    TreeLock(c, "run-third").acquire(break_lock=True)
    mine.release()  # not ours any more: left alone
    assert read_lock(c)["run"] == "run-third"
    TreeLock(c, "run-third").release()
    assert LOCK_HANDLE not in fake.store["notes"]


def test_cli_takes_the_lock_releases_it_and_never_reuses_a_log(fake, tmp_path, monkeypatch, capsys):
    import gwt_apply.client as clientmod
    from gwt_apply.lock import LOCK_HANDLE, TreeLock
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    log = tmp_path / "apply.jsonl"
    log.write_text("an older run\n")
    assert main([str(p), "--apply", "--log", str(log)]) == 0
    assert main([str(p), "--apply", "--log", str(log)]) == 0
    assert log.read_text() == "an older run\n"  # never touched
    runs = sorted(tmp_path.glob("apply.*.jsonl"))
    assert len(runs) == 2 and all(r.read_text() for r in runs)
    assert LOCK_HANDLE not in fake.store["notes"]  # released after each run
    assert any(c == ("POST", "/api/objects/") for c in fake.calls)
    # while another apply holds the tree, an apply writes nothing
    TreeLock(Client("https://gw.example", "u", "pw", dry_run=False, session=fake), "run-busy").acquire()
    before = len(fake.writes())
    p.write_text(json.dumps({"op": "add_note", "key": "n2", "ruling": R, "text": "y", "attach": [{"person": "I0001"}]}) + "\n")
    assert main([str(p), "--apply", "--log", str(log)]) == 1
    assert "another apply holds this tree: run run-busy" in capsys.readouterr().err
    assert fake.writes()[before:] == []


def test_lookups_are_read_once_per_run_not_once_per_op(fake):
    def whole_class_reads(n):
        f = fake.__class__()
        f.store = json.loads(json.dumps(fake.store))
        seen = []
        request = f.request

        def counting(method, url, params=None, **kw):
            if method == "GET" and "keys" in (params or {}):
                seen.append(url)
            return request(method, url, params=params, **kw)

        f.request = counting
        ops = [
            {"op": "add_event", "key": f"r{i}", "ruling": R, "person": "I0001", "type": "Residence", "date": f"{1900 + i}"}
            for i in range(n)
        ]
        assert all(r.status == "done" for r in run(f, ops))
        return len(seen)

    assert whole_class_reads(5) == whole_class_reads(1)


class NoServer:
    def request(self, *a, **kw):
        raise AssertionError("a dry run on a snapshot must not reach the server")


@pytest.fixture
def env(monkeypatch, fake, tmp_path):
    import gwt_apply.client as clientmod
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr("gwt_apply.snapshot.PAGE", 2)  # several pages even in a small tree


def test_snapshot_dry_run_needs_no_server_and_plans_like_the_server(fake, scan, tmp_path, env, monkeypatch, capsys):
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    assert main(["--save-snapshot", str(snap)]) == 2  # never overwritten
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    live = run(fake, full_list(scan), dry_run=True)
    import gwt_apply.client as clientmod
    monkeypatch.setattr(clientmod.requests, "Session", lambda: NoServer())
    for k in ("GWT_URL", "GWT_USERNAME", "GWT_PASSWORD"):
        monkeypatch.delenv(k)
    capsys.readouterr()
    assert main([str(changes), "--snapshot", str(snap), "--log", str(tmp_path / "plan.jsonl")]) == 0
    out = capsys.readouterr().out
    plan = list(tmp_path.glob("plan.2*.jsonl"))
    assert len(plan) == 1 and _lines(plan[0])[0]["event"] == "start"  # no server, still the log asked for
    for r in live:  # the same plan, op by op
        assert f"[{r.status}] {r.key}" in out
        for a in r.actions:
            assert a in out


def test_apply_on_a_snapshot_refuses_what_changed_since(fake, scan, tmp_path, env, capsys):
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    # someone renames Anna after the snapshot: the plan updates her, so the apply refuses
    fake.store["people"]["anna"].update(gender=1, change=fake.tick())
    before = len(fake.writes())
    assert main([str(changes), "--snapshot", str(snap), "--apply", "--log", str(tmp_path / "run.jsonl")]) == 1
    err = capsys.readouterr().err
    assert "Person I0001 changed after the snapshot" in err and "take a new one" in err
    lines = _lines(next(tmp_path.glob("run.2*.jsonl")))
    assert [e["event"] for e in lines if e.get("event")] == ["start", "refused", "end"]
    assert next(e for e in lines if e.get("event") == "refused")["reason"] == "snapshot-plan"
    from gwt_apply.lock import LOCK_HANDLE
    assert fake.writes()[before:] == [("POST", "/api/objects/"), ("DELETE", f"/api/notes/{LOCK_HANDLE}")]  # the lock only
    # a new person after the snapshot: the plan searched every person for namesakes
    snap2 = tmp_path / "tree2.json.gz"
    assert main(["--save-snapshot", str(snap2)]) == 0
    fake.add("people", {"handle": "late", "primary_name": {"first_name": "Late", "surname_list": [{"surname": "Comer"}]}})
    assert main([str(changes), "--snapshot", str(snap2), "--apply"]) == 1
    assert "1 Person object(s) added" in capsys.readouterr().err


def test_apply_on_a_snapshot_of_another_tree_is_refused_and_logged(fake, tmp_path, env, capsys):
    import gzip
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    with gzip.open(snap, "rt") as fh:
        data = json.load(fh)
    other = tmp_path / "other.json.gz"
    with gzip.open(other, "wt") as fh:
        json.dump(dict(data, tree="another-tree"), fh)
    changes = _changes(tmp_path, [{"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}])
    assert main([str(changes), "--snapshot", str(other), "--apply", "--log", str(tmp_path / "run.jsonl")]) == 1
    assert "another-tree" in capsys.readouterr().err
    lines = _lines(next(tmp_path.glob("run.2*.jsonl")))
    assert [(e["event"], e.get("reason")) for e in lines if e.get("event")] == [
        ("start", None), ("refused", "snapshot-tree"), ("end", None)]


def test_apply_on_a_current_snapshot_reads_almost_nothing(fake, scan, tmp_path, env, capsys):
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    start = len(fake.calls)
    assert main([str(changes), "--snapshot", str(snap), "--apply"]) == 0, capsys.readouterr()
    calls = fake.calls[start:]
    gets = [c for c in calls if c[0] == "GET"]
    assert gets.count(("GET", "/api/metadata/")) == 1  # the server version, once, for If-Match
    lists = [c for c in gets if c[1].endswith("/") and c[1] != "/api/metadata/"]
    assert len(lists) == 8  # the check: one read of handles and stamps per class the plan touched or named by an ID
    # single reads: the stamp check before each PUT, and objects this run wrote, which the snapshot does not have
    # (Anna changed when her new family was written, so the update of her name reads her and checks her again)
    assert [c for c in gets if c[1] in ("/api/places/plc1", "/api/sources/src1")] == []
    assert gets.count(("GET", "/api/people/anna")) == 3  # includes post-PUT verification
    john = fake.store["people"][stable_handle("p-john")]
    assert john["birth_ref_index"] == 0 and len(john["citation_list"]) == 1


def test_an_object_changed_during_a_snapshot_apply_stops_it(fake, tmp_path, env, capsys):
    from gwt_apply.client import Client
    from gwt_apply import snapshot
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    c.login()
    snapshot.save(c, str(tmp_path / "s.json.gz"))
    c.use_snapshot(snapshot.load(str(tmp_path / "s.json.gz")))
    fake.store["people"]["anna"].update(gender=1, change=fake.tick())
    ops = [{"op": "set_attribute", "key": "a", "ruling": R, "target": {"person": "I0001"}, "type": "Nickname", "value": "Nan"}]
    res = Applier(c, retries=1, retry_wait=0).run(ops)
    assert res[0].status == "error" and "changed since the snapshot" in res[0].actions[-1]
    assert fake.store["people"]["anna"]["attribute_list"] == []


def test_apply_on_a_snapshot_survives_a_lost_answer(fake, tmp_path, env):
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    changes = tmp_path / "changes.jsonl"
    op = {"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Death", "date": "abt 1950"}
    changes.write_text(json.dumps(op))
    fake.drop_after = ("POST", "/api/objects/", 1)  # after the lock note, the event's create: made, answer lost
    assert main([str(changes), "--snapshot", str(snap), "--apply", "--retry-wait", "0"]) == 0
    assert len(fake.store["events"]) == 1
    assert fake.store["people"]["anna"]["death_ref_index"] == 0


def test_lock_whose_answer_was_lost_is_still_ours(fake, tmp_path, env):
    changes = tmp_path / "changes.jsonl"
    op = {"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Death", "date": "abt 1950"}
    changes.write_text(json.dumps(op))
    fake.drop_after = ("POST", "/api/objects/")  # the lock note's create
    assert main([str(changes), "--apply", "--retry-wait", "0"]) == 0
    assert len(fake.store["events"]) == 1 and fake.store["notes"] == {}


def test_lock_is_kept_fresh_while_one_op_waits_on_a_busy_server(fake, monkeypatch):
    from gwt_apply import lock as lockmod
    import gwt_apply.ops as opsmod
    from gwt_apply.lock import TreeLock, read_lock
    clock = [lockmod._now()]
    monkeypatch.setattr(lockmod, "_now", lambda: clock[0])
    monkeypatch.setattr(opsmod.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + 600))  # a long wait
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    lock = TreeLock(c, "run-mine")
    lock.acquire()
    fake.busy = 1
    op = {"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Death", "date": "abt 1950"}
    res = Applier(c, retries=3, retry_wait=1, lock=lock).run([op])
    assert res[0].status == "done", res[0].actions
    assert read_lock(c)["expires_ts"] == clock[0] + 900  # refreshed after the wait, before the second try


def test_login_that_times_out_is_retried(fake):
    import requests
    request, timeouts = fake.request, [1]

    def flaky(method, url, **kw):
        if url.endswith("/token/") and timeouts[0]:
            timeouts[0] -= 1
            raise requests.Timeout("no answer")
        return request(method, url, **kw)

    fake.request = flaky
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    op = {"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Death", "date": "abt 1950"}
    res = Applier(c, retries=2, retry_wait=0).run([op])
    assert res[0].status == "done", res[0].actions


def test_preflight_read_that_times_out_is_retried(fake, tmp_path, monkeypatch, capsys):
    """The duplicate preflight lists the whole tree before any op runs: a timeout there is retried like an op's
    read, and the run ends only once the retries are spent."""
    import requests
    import gwt_apply.client as clientmod
    request, timeouts = fake.request, [1]

    def flaky(method, url, **kw):
        if method == "GET" and url.endswith("/api/people/") and "keys" in (kw.get("params") or {}) and timeouts[0]:
            timeouts[0] -= 1
            raise requests.Timeout("Read timed out.")
        return request(method, url, **kw)

    fake.request = flaky
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_person", "key": "p", "ruling": R, "first_name": "Rose", "surname": "Sample"}) + "\n")
    assert main([str(p), "--retry-wait", "0"]) == 0
    assert timeouts == [0]
    assert "1 done, 0 skip, 0 conflict, 0 error" in capsys.readouterr().out
    timeouts[0] = 3
    assert main([str(p), "--retries", "3", "--retry-wait", "0"]) == 1
    assert "GET /people/: Timeout" in capsys.readouterr().err


def test_snapshot_check_read_that_times_out_is_retried(fake, tmp_path, env, capsys):
    """An apply on a snapshot lists the classes its plan touched on the server, to see what changed since: a
    timeout there is retried like the duplicate check's reads."""
    request, timeouts = fake.request, [0]

    def flaky(method, url, **kw):
        if method == "GET" and url.endswith("/api/people/") and "keys" in (kw.get("params") or {}) and timeouts[0]:
            timeouts[0] -= 1
            raise requests.Timeout("Read timed out.")
        return request(method, url, **kw)

    fake.request = flaky
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_person", "key": "p", "ruling": R, "first_name": "Rose", "surname": "Sample"}) + "\n")
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    timeouts[0] = 1
    assert main([str(p), "--snapshot", str(snap), "--apply", "--retry-wait", "0"]) == 0, capsys.readouterr()
    assert timeouts == [0]
    assert "1 done, 0 skip, 0 conflict, 0 error" in capsys.readouterr().out
    snap2 = tmp_path / "tree2.json.gz"
    assert main(["--save-snapshot", str(snap2)]) == 0
    timeouts[0] = 2
    assert main([str(p), "--snapshot", str(snap2), "--apply", "--retries", "2", "--retry-wait", "0"]) == 1
    assert "GET /people/: Timeout" in capsys.readouterr().err


def test_a_retried_preflight_keeps_the_lock_fresh(fake, tmp_path, env, monkeypatch):
    """A long wait between two tries of the duplicate check refreshes the lock before the next try."""
    from gwt_apply import lock as lockmod
    import gwt_apply.cli as climod
    from gwt_apply.lock import LOCK_HANDLE
    clock = [lockmod._now()]
    monkeypatch.setattr(lockmod, "_now", lambda: clock[0])
    sleep = climod.time.sleep
    monkeypatch.setattr(climod.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + 600) if s == 7 else sleep(s))
    request, reads, refreshed = fake.request, [], ("PUT", f"/api/notes/{LOCK_HANDLE}")

    def flaky(method, url, **kw):
        if method == "GET" and url.endswith("/api/people/") and "keys" in (kw.get("params") or {}):
            reads.append(fake.writes().count(refreshed))
            if len(reads) == 1:
                raise requests.Timeout("Read timed out.")
        return request(method, url, **kw)

    fake.request = flaky
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_person", "key": "p", "ruling": R, "first_name": "Rose", "surname": "Sample"}) + "\n")
    assert main([str(p), "--apply", "--retry-wait", "7"]) == 0
    assert reads[:2] == [0, 1]  # the second try ran after the lock was pushed forward


def test_first_login_that_times_out_is_retried_by_the_cli(fake, tmp_path, env, capsys):
    """The run's own first login is retried too, not only a login inside an op."""
    request, timeouts = fake.request, [1]

    def flaky(method, url, **kw):
        if url.endswith("/token/") and timeouts[0]:
            timeouts[0] -= 1
            raise requests.Timeout("Read timed out.")
        return request(method, url, **kw)

    fake.request = flaky
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    assert main([str(p), "--apply", "--retry-wait", "0"]) == 0, capsys.readouterr()
    assert timeouts == [0]
    timeouts[0] = 2
    assert main([str(p), "--apply", "--retries", "2", "--retry-wait", "0"]) == 1
    assert "login: Timeout" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["0", "-1"])
def test_retries_below_one_is_refused(tmp_path, capsys, value):
    """No tries at all would take no lock, run no op and still report every op done."""
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    with pytest.raises(SystemExit) as exc:
        main([str(p), "--retries", value])
    assert exc.value.code == 2
    assert "--retries" in capsys.readouterr().err


class MergingFake(FakeGrampsWeb):
    """The fake API plus the merge endpoints, doing what Gramps' merge does to the lists the tests look at."""

    def _route(self, method, path, headers, params, body, data):
        parts = [p for p in path.split("/") if p][1:]
        if method == "POST" and len(parts) == 4 and parts[2] == "merge":
            ns, w, l_ = parts[0], parts[1], parts[3]
            store = self.store[ns]
            win, lose = store[w], store.pop(l_)
            for lst in ("event_ref_list", "citation_list", "note_list", "child_ref_list", "family_list", "parent_family_list"):
                win[lst] = win.get(lst, []) + [x for x in lose.get(lst, []) if x not in win.get(lst, [])]
            self._merge_by_kind(ns, win, lose, w, l_)
            win["change"] = self.tick()
            return Resp(200, {})
        return super()._route(method, path, headers, params, body, data)

    def _merge_by_kind(self, ns, win, lose, w, l_):
        if ns == "events":
            self._merge_event_refs(win, lose, w, l_)
        elif ns == "people":
            self._merge_person_refs(win, lose, w, l_)
        elif ns == "sources":
            for c in self.store["citations"].values():
                if c.get("source_handle") == l_:
                    c["source_handle"] = w
        else:
            for p in self.store["people"].values():
                for lst in ("family_list", "parent_family_list"):
                    p[lst] = [w if x == l_ else x for x in p.get(lst, [])]

    def _merge_person_refs(self, win, lose, w, l_):
        win["attribute_list"].append({"_class": "Attribute", "type": "Merged Gramps ID", "value": lose["gramps_id"]})
        for fam in self.store["families"].values():
            for role in ("father_handle", "mother_handle"):
                if fam.get(role) == l_:
                    fam[role] = w
            for ref in fam.get("child_ref_list", []):
                if ref["ref"] == l_:
                    ref["ref"] = w

    def _merge_event_refs(self, win, lose, w, l_):
        """Gramps' MergeEventQuery: lists move to the winner; a holder's ref to the loser becomes a ref to the
        winner, and is dropped when the holder already lists the winner in the same role."""
        for lst in ("media_list", "attribute_list"):
            win[lst] = win.get(lst, []) + [x for x in lose.get(lst, []) if x not in win.get(lst, [])]
        for holder in [*self.store["people"].values(), *self.store["families"].values()]:
            refs = holder.get("event_ref_list") or []
            if not any(r["ref"] == l_ for r in refs):
                continue
            first = next((r for r in refs if r["ref"] == w), None)
            for vital in ("birth_ref_index", "death_ref_index"):
                if holder.get(vital, -1) >= 0 and refs[holder[vital]]["ref"] == l_:
                    holder[vital] = -2  # recalculated below, as Gramps does
            kept = []
            for r in refs:
                if r["ref"] == l_ and first is not None and first.get("role") == r.get("role"):
                    continue
                kept.append(dict(r, ref=w) if r["ref"] == l_ else r)
            for vital, kind in (("birth_ref_index", "Birth"), ("death_ref_index", "Death")):
                if holder.get(vital, -1) >= 0:
                    holder[vital] = kept.index(refs[holder[vital]])
                elif holder.get(vital) == -2:
                    holder[vital] = next((i for i, r in enumerate(kept) if r.get("role") == "Primary"
                                          and self.store["events"].get(r["ref"], win).get("type") == kind), -1)
            holder["event_ref_list"] = kept


def test_merge_person_moves_everything_and_notes_it(scan, tmp_path):
    fake = MergingFake()
    fake.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    dup = fake.add("people", {"handle": "anna2", "gender": 0, "primary_name": {"first_name": "Ana", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("events", {"handle": "b2", "type": "Birth", "date": parse_date("1890")})
    dup["event_ref_list"] = [{"_class": "EventRef", "ref": "b2", "role": "Primary"}]
    dup["birth_ref_index"] = 0
    fake.add("people", {"handle": "kid", "primary_name": {"first_name": "Tom", "surname_list": [{"surname": "Example"}]}})
    fake.add("people", {"handle": "bob", "gender": 1, "primary_name": {"first_name": "Bob", "surname_list": [{"surname": "Sample"}]}})
    fake.add("families", {"handle": "fam", "mother_handle": "anna2", "father_handle": "bob", "child_ref_list": [{"ref": "kid", "frel": "Birth", "mrel": "Birth"}]})
    fake.add("families", {"handle": "famw", "mother_handle": "anna", "father_handle": "bob"})
    op = {"op": "merge_person", "key": "mp", "ruling": R, "winner": "I0001", "loser": "I0002", "use_loser": ["birth"],
          "reason": "same baptism entry"}
    plan = run(fake, [op], dry_run=True)
    assert plan[0].status == "done" and fake.writes() == []
    text = "\n".join(plan[0].actions)
    assert "merge Person I0002 into I0001" in text and '"ref": "b2"' in text
    assert "Family F0001: mother I0002 -> I0001" in text and "delete Person I0002" in text
    assert "Family F0001 merges into Family F0002: the same partner" in text
    assert "birth_ref_index: -1 -> 0" in text
    res = run(fake, [op])
    assert res[0].status == "done", res[0].actions
    anna = fake.store["people"]["anna"]
    assert "anna2" not in fake.store["people"] and fake.store["families"]["fam"]["mother_handle"] == "anna"
    assert anna["event_ref_list"][0]["ref"] == "b2" and anna["birth_ref_index"] == 0
    note = fake.store["notes"][stable_handle("mp#merge")]
    assert note["text"]["string"].startswith("Merged Person I0002 (Ana Example) into this person (ruling ruling-0001). same baptism")
    assert note["handle"] in anna["note_list"]
    assert run(fake, [op])[0].status == "skip"  # a rerun finds the merge done


def test_merge_whose_answer_was_lost_is_not_done_twice_and_keeps_the_birth():
    fake = MergingFake()
    fake.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    dup = fake.add("people", {"handle": "anna2", "gender": 0, "primary_name": {"first_name": "Ana", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("events", {"handle": "b2", "type": "Birth", "date": parse_date("1890")})
    dup["event_ref_list"] = [{"_class": "EventRef", "ref": "b2", "role": "Primary"}]
    dup["birth_ref_index"] = 0
    fake.drop_after = ("POST", "/api/people/anna/merge/")
    op = {"op": "merge_person", "key": "mp", "ruling": R, "winner": "I0001", "loser": "I0002", "use_loser": ["birth"]}
    res = run(fake, [op])
    assert res[0].status == "done", res[0].actions  # the retry finds the merge done: the lost answer was a write
    assert res[0].actions[-1].startswith("answer lost on try 1: POST /people/anna/merge/")
    assert sum(1 for m, p in fake.calls if m == "POST" and "/merge/" in p) == 1
    anna = fake.store["people"]["anna"]
    assert "anna2" not in fake.store["people"] and anna["birth_ref_index"] == 0
    assert anna["event_ref_list"][0]["ref"] == "b2"


def _add_then_merge_fake():
    fake = MergingFake()
    for h, n in (("mum", "Mary"), ("dad", "John"), ("kid", "Tom"), ("anna", "Anna")):
        fake.add("people", {"handle": h, "attribute_list": [],
                            "primary_name": {"first_name": n, "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("families", {"handle": "f1", "father_handle": "dad", "mother_handle": "mum"})
    return fake


ADD_THEN_MERGE = {
    "Family": [
        {"op": "add_family", "key": "f-new", "ruling": R, "mother": "I0001", "children": ["I0003"]},
        {"op": "add_note", "key": "f-new-note", "ruling": R, "text": "Baptism of Tom.", "attach": [{"family": "key:f-new"}]},
        {"op": "merge_family", "key": "f-merge", "ruling": R, "winner": "F0001", "loser": "key:f-new"},
    ],
    "Person": [
        {"op": "add_person", "key": "p-new", "ruling": R, "first_name": "Ana", "surname": "Example", "gender": "F"},
        {"op": "add_note", "key": "p-new-note", "ruling": R, "text": "Godmother.", "attach": [{"person": "key:p-new"}]},
        {"op": "update_person", "key": "p-new-name", "ruling": R, "person": "key:p-new", "set": {"first_name": "Anne"}},
        {"op": "merge_person", "key": "p-merge", "ruling": R, "winner": "I0004", "loser": "key:p-new"},
    ],
}


@pytest.mark.parametrize("cls", ["Family", "Person"])
def test_rerun_of_an_add_merged_into_another_object_writes_nothing(cls, tmp_path, monkeypatch, capsys):
    import gwt_apply.client as clientmod
    fake, ops = _add_then_merge_fake(), ADD_THEN_MERGE[cls]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops), [r.actions for r in res]
    ns = "families" if cls == "Family" else "people"
    count = len(fake.store[ns])
    plan = run(fake, ops, dry_run=True)
    assert [r.status for r in plan] == ["skip"] * len(ops), [r.actions for r in plan]
    winner = "F0001" if cls == "Family" else "I0004"
    assert f"is already merged into {winner}" in plan[0].actions[-1]
    assert plan[1].actions[-1].endswith("and this op ran before that merge")
    writes = len(fake.writes())
    res = run(fake, ops)  # a real second --apply
    assert [r.status for r in res] == ["skip"] * len(ops), [r.actions for r in res]
    assert len(fake.writes()) == writes and len(fake.store[ns]) == count
    # the update the list made to the new person before the merge never reaches the winner, which kept its name
    assert fake.store["people"]["anna"]["primary_name"]["first_name"] == "Anna"
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    changes = tmp_path / "list.jsonl"
    changes.write_text("".join(json.dumps(op) + "\n" for op in ops))
    assert main([str(changes), "--verify"]) == 0
    assert f"VERIFY: {len(ops)} of {len(ops)} op(s) in the tree" in capsys.readouterr().out


def test_an_op_after_the_merge_that_names_the_merged_key_still_stops():
    fake, ops = _add_then_merge_fake(), ADD_THEN_MERGE["Person"]
    late = {"op": "add_note", "key": "p-late", "ruling": R, "text": "Late.", "attach": [{"person": "key:p-new"}]}
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    res = run(fake, [*ops, late], dry_run=True)
    assert res[-1].status == "conflict" and "no Person made by that key" in res[-1].actions[-1], res[-1].actions


def test_rerun_skips_an_add_whose_first_merge_landed_when_a_later_op_merges_the_same_loser_again():
    fake = _add_then_merge_fake()
    again = {"op": "merge_person", "key": "p-merge-2", "ruling": R, "winner": "I0001", "loser": "key:p-new"}
    ops = [*ADD_THEN_MERGE["Person"], again]
    first = run(fake, ops)
    assert [r.status for r in first][:4] == ["done"] * 4 and first[-1].status == "conflict", [r.actions for r in first]
    count, writes = len(fake.store["people"]), len(fake.writes())
    res = run(fake, ops)  # the add must read the merge that landed, not the later one that never can
    assert [r.status for r in res][:4] == ["skip"] * 4 and res[-1].status == "conflict", [r.actions for r in res]
    assert len(fake.store["people"]) == count and len(fake.writes()) == writes


def test_an_add_merged_into_a_winner_the_list_makes_later_runs_and_reruns():
    ops = [{"op": "add_person", "key": "p-new", "ruling": R, "first_name": "Ana", "surname": "Example", "gender": "F"},
           {"op": "add_person", "key": "p-kept", "ruling": R, "first_name": "Eve", "surname": "Example", "gender": "F"},
           {"op": "merge_person", "key": "p-merge", "ruling": R, "winner": "key:p-kept", "loser": "key:p-new"}]
    fake = _add_then_merge_fake()
    plan = run(fake, ops, dry_run=True)  # the winner is not made yet: the add makes its person, it does not stop
    assert [r.status for r in plan] == ["done"] * len(ops), [r.actions for r in plan]
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    plan = run(fake, ops, dry_run=True)
    assert [r.status for r in plan] == ["skip"] * len(ops), [r.actions for r in plan]


def test_rerun_skips_the_ops_between_for_a_key_with_a_quote_or_a_backslash():
    key = 'p-"new"\\1'
    ops = [{**op, "key": key} if op["op"] == "add_person" else
           json.loads(json.dumps(op).replace('"key:p-new"', json.dumps(f"key:{key}")))
           for op in ADD_THEN_MERGE["Person"]]
    fake = _add_then_merge_fake()
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    plan = run(fake, ops, dry_run=True)
    assert [r.status for r in plan] == ["skip"] * len(ops), [r.actions for r in plan]


@pytest.mark.parametrize("cls", ["Family", "Person"])
def test_rerun_after_a_run_that_stopped_before_the_merge_still_merges(cls):
    fake, ops = _add_then_merge_fake(), ADD_THEN_MERGE[cls]
    assert all(r.status == "done" for r in run(fake, ops[:-1]))
    plan = run(fake, ops, dry_run=True)
    assert [r.status for r in plan] == ["skip"] * (len(ops) - 1) + ["done"], [r.actions for r in plan]
    assert any(a.startswith(f"merge {cls} ") for a in plan[-1].actions)


@pytest.mark.parametrize("cls", ["Family", "Person"])
def test_an_add_whose_object_is_gone_with_no_merge_note_makes_it_again(cls):
    fake, ops = _add_then_merge_fake(), ADD_THEN_MERGE[cls]
    assert run(fake, ops[:1])[0].status == "done"
    fake.store["families" if cls == "Family" else "people"].pop(stable_handle(ops[0]["key"]))
    plan = run(fake, ops, dry_run=True)
    assert plan[0].status == "done" and plan[0].actions[-1].startswith(f"create {cls}"), plan[0].actions


def _chain_fake():
    """_add_then_merge_fake plus Eve I0005, two more families of John and Mary (F0002, F0003),
    three places (P0001-P0003) and three repositories (R0001-R0003), so a list can merge one object into a second
    and the second into a third."""
    fake = _add_then_merge_fake()
    fake.add("people", {"handle": "eve", "attribute_list": [],
                        "primary_name": {"first_name": "Eve", "surname_list": [{"surname": "Example", "primary": True}]}})
    for h in ("f2", "f3"):
        fake.add("families", {"handle": h, "father_handle": "dad", "mother_handle": "mum"})
    for h in ("pl1", "pl2", "pl3"):
        fake.add("places", {"handle": h, "name": {"value": "Springfield"}})
    for h in ("rp1", "rp2", "rp3"):
        fake.add("repositories", {"handle": h, "name": "Springfield archive", "urls": []})
    return fake


def _merge(cls, key, winner, loser):
    return {"op": f"merge_{cls.lower()}", "key": key, "ruling": R, "winner": winner, "loser": loser}


ADD_PERSON = {"op": "add_person", "key": "p-new", "ruling": R, "first_name": "Ana", "surname": "Example", "gender": "F"}
ADD_FAMILY = {"op": "add_family", "key": "f-new", "ruling": R, "mother": "I0001", "children": ["I0003"]}
CHAINS = {  # each merges a winner of an earlier merge of the same list away again
    "Person add, 2 merges": [ADD_PERSON, _merge("Person", "m1", "I0004", "key:p-new"), _merge("Person", "m2", "I0001", "I0004")],
    "Family add, 2 merges": [ADD_FAMILY, _merge("Family", "m1", "F0002", "key:f-new"), _merge("Family", "m2", "F0001", "F0002")],
    "Person add, 3 merges": [ADD_PERSON, _merge("Person", "m1", "I0004", "key:p-new"),
                             _merge("Person", "m2", "I0005", "I0004"), _merge("Person", "m3", "I0001", "I0005")],
    "Person, 2 merges": [_merge("Person", "m1", "I0004", "I0005"), _merge("Person", "m2", "I0001", "I0004")],
    "Family, 2 merges": [_merge("Family", "m1", "F0002", "F0003"), _merge("Family", "m2", "F0001", "F0002")],
    "Place, 2 merges": [_merge("Place", "m1", "P0002", "P0003"), _merge("Place", "m2", "P0001", "P0002")],
    "Repository, 2 merges": [_merge("Repository", "m1", "R0002", "R0003"), _merge("Repository", "m2", "R0001", "R0002")],
    "Person, key winner merged away": [
        ADD_PERSON, {**ADD_PERSON, "key": "p-kept", "first_name": "Eva"},
        _merge("Person", "m1", "key:p-kept", "key:p-new"), _merge("Person", "m2", "I0001", "key:p-kept")],
}


def _counts(fake):
    return {ns: len(fake.store[ns]) for ns in ("people", "families", "places", "repositories", "notes")}


@pytest.mark.parametrize("chain", list(CHAINS))
def test_rerun_of_a_list_whose_merge_winner_is_merged_away_later_writes_nothing(chain, tmp_path, monkeypatch, capsys):
    import gwt_apply.client as clientmod
    fake, ops = _chain_fake(), CHAINS[chain]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops), [r.actions for r in res]
    counts, writes = _counts(fake), len(fake.writes())
    plan = run(fake, ops, dry_run=True)
    assert [r.status for r in plan] == ["skip"] * len(ops), [r.actions for r in plan]
    res = run(fake, ops)  # a real second --apply: no object made again, no write at all
    assert [r.status for r in res] == ["skip"] * len(ops), [r.actions for r in res]
    assert _counts(fake) == counts and len(fake.writes()) == writes
    final = ops[-1]["winner"]  # every merge note now sits on the last winner, which the skips name
    assert all(f"into {final}" in r.actions[-1] for r in res), [r.actions for r in res]
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    changes = tmp_path / "list.jsonl"
    changes.write_text("".join(json.dumps(op) + "\n" for op in ops))
    assert main([str(changes), "--verify"]) == 0
    assert f"VERIFY: {len(ops)} of {len(ops)} op(s) in the tree" in capsys.readouterr().out


@pytest.mark.parametrize("chain", ["Person add, 2 merges", "Family add, 2 merges", "Person, 2 merges"])
def test_rerun_after_a_run_that_stopped_between_two_chained_merges_still_merges(chain):
    fake, ops = _chain_fake(), CHAINS[chain]
    assert all(r.status == "done" for r in run(fake, ops[:-1]))
    res = run(fake, ops)
    assert [r.status for r in res] == ["skip"] * (len(ops) - 1) + ["done"], [r.actions for r in res]
    last = ops[-1]
    assert any(a.startswith(f"merge {last['op'][6:].capitalize()} {last['loser']} into") for a in res[-1].actions)


def _drop_merge_note(fake, key):
    for ns in ("people", "families"):
        for o in fake.store[ns].values():
            o["note_list"] = [h for h in o.get("note_list") or [] if h != stable_handle(key + "#merge")]


def test_chained_merge_whose_note_no_object_holds_still_stops():
    fake, ops = _chain_fake(), CHAINS["Person, 2 merges"]
    assert all(r.status == "done" for r in run(fake, ops))
    _drop_merge_note(fake, "m1")
    res = run(fake, ops, dry_run=True)
    assert res[0].status == "conflict" and "no Person with Gramps ID I0004" in res[0].actions[-1], res[0].actions


def test_chained_merge_whose_note_two_objects_hold_still_stops():
    fake, ops = _chain_fake(), CHAINS["Person, 2 merges"]
    assert all(r.status == "done" for r in run(fake, ops))
    fake.store["people"]["kid"]["note_list"] = [stable_handle("m1#merge")]  # no way to tell which one is the winner
    res = run(fake, ops, dry_run=True)
    assert res[0].status == "conflict" and "no Person with Gramps ID I0004" in res[0].actions[-1], res[0].actions


def test_an_add_whose_chained_merge_left_no_note_is_made_again():
    fake, ops = _chain_fake(), CHAINS["Person add, 2 merges"]
    assert all(r.status == "done" for r in run(fake, ops))
    _drop_merge_note(fake, "m1")
    plan = run(fake, ops, dry_run=True)  # gone with no note: the add makes it again, as for a single merge
    assert plan[0].status == "done" and plan[0].actions[-1].startswith("create Person"), plan[0].actions


def _classes_fake():
    """_chain_fake plus three sources (S0001-S0003), three unlinked Baptisms of 1890 (E0001-E0003) and three
    citations of page "p. 5" in S0001 (C0001-C0003), so every class with a merge op has a winner to merge into."""
    fake = _chain_fake()
    for h in ("src1", "src2", "src3"):
        fake.add("sources", {"handle": h, "title": f"Parish register {h[-1]}"})
    for h in ("ev1", "ev2", "ev3"):
        fake.add("events", {"handle": h, "type": "Baptism", "date": parse_date("1890")})
    for h in ("ct1", "ct2", "ct3"):
        fake.add("citations", {"handle": h, "source_handle": "src1", "page": "p. 5"})
    return fake


ADD_THEN_MERGE_ANY = {  # every class with a merge op: the list makes an object, then merges it into another one
    "Person": ADD_THEN_MERGE["Person"],
    "Family": ADD_THEN_MERGE["Family"],
    "Place": [{"op": "add_place", "key": "pl-new", "ruling": R, "name": "Shelbyville", "type": "Town"},
              _merge("Place", "m1", "P0001", "key:pl-new")],
    "Source": [{"op": "add_source", "key": "s-new", "ruling": R, "title": "Register of baptisms, book 2"},
               _merge("Source", "m1", "S0001", "key:s-new")],
    "Repository": [{"op": "add_repository", "key": "r-new", "ruling": R, "name": "Shelbyville archive", "type": "Archive"},
                   _merge("Repository", "m1", "R0001", "key:r-new")],
    "Event": [{"op": "add_event", "key": "e-new", "ruling": R, "type": "Baptism", "date": "1890", "person": "I0004"},
              _merge("Event", "m1", "E0001", "key:e-new")],
    "Citation": [{"op": "add_citation", "key": "c-new", "ruling": R, "source": "S0001", "page": "p. 6",
                  "attach": [{"person": "I0004"}]},
                 {"op": "update_citation", "key": "c-fix", "ruling": R, "citation": "key:c-new", "set": {"page": "p. 5"},
                  "expect": "p. 6"},
                 _merge("Citation", "m1", "C0001", "key:c-new")],
}
NS_OF = {"Person": "people", "Family": "families", "Place": "places", "Source": "sources",
         "Repository": "repositories", "Event": "events", "Citation": "citations"}
# a second object of each class to take the winner away into, outside the list, and an unrelated object that gets the
# winner's Gramps ID after that
SECOND = {"Person": "I0001", "Family": "F0002", "Place": "P0002", "Source": "S0002", "Repository": "R0002",
          "Event": "E0002", "Citation": "C0002"}
UNRELATED = {
    "Person": {"primary_name": {"first_name": "Zoe", "surname_list": [{"surname": "Other", "primary": True}]}},
    "Family": {},
    "Place": {"name": {"value": "Ogdenville"}},
    "Source": {"title": "Another book"},
    "Repository": {"name": "Another archive", "urls": []},
    "Event": {"type": "Death", "date": parse_date("1950")},
    "Citation": {"source_handle": "src2", "page": "p. 99"},
}


def _all_counts(fake):
    return {ns: len(objs) for ns, objs in fake.store.items()}


def _assert_rerun_writes_nothing(fake, ops, winner):
    plan = run(fake, ops, dry_run=True)
    assert [r.status for r in plan] == ["skip"] * len(ops), [r.actions for r in plan]
    counts, writes, store = _all_counts(fake), len(fake.writes()), json.dumps(fake.store, sort_keys=True)
    res = run(fake, ops)  # a real second --apply: no object made again, nothing merged, no write at all
    assert [r.status for r in res] == ["skip"] * len(ops), [r.actions for r in res]
    assert _all_counts(fake) == counts and len(fake.writes()) == writes
    assert json.dumps(fake.store, sort_keys=True) == store
    assert f"is already merged into {winner}" in res[0].actions[-1], res[0].actions
    return res


@pytest.mark.parametrize("cls", list(ADD_THEN_MERGE_ANY))
def test_rerun_of_an_add_of_any_class_merged_into_another_object_writes_nothing(cls, tmp_path, monkeypatch, capsys):
    import gwt_apply.client as clientmod
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY[cls]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops), [r.actions for r in res]
    _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    changes = tmp_path / "list.jsonl"
    changes.write_text("".join(json.dumps(op) + "\n" for op in ops))
    assert main([str(changes), "--verify"]) == 0
    assert f"VERIFY: {len(ops)} of {len(ops)} op(s) in the tree" in capsys.readouterr().out


@pytest.mark.parametrize("cls,edit", [
    ("Place", lambda fake: fake.store["places"]["pl1"].update(name={"value": "Shelbyville"}, place_type="Town")),
    ("Source", lambda fake: fake.store["sources"]["src1"].update(title="Register of baptisms, book 2")),
    ("Repository", lambda fake: fake.store["repositories"]["rp1"].update(name="Shelbyville archive")),
])
def test_rerun_skips_an_add_merged_away_even_when_its_winner_now_matches_it(cls, edit):
    """The winner now has the fields the add asks for: the add must not reuse it, or the merge stops on one object."""
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY[cls]
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    edit(fake)
    _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])



@pytest.mark.parametrize("cls", list(ADD_THEN_MERGE_ANY))
def test_the_merged_away_check_sends_no_request_on_a_first_run(cls, monkeypatch):
    """The add reads the winner only when the merge note exists, which it learns from the note handles the merge
    reads anyway: a first run sends the same requests as one with no check at all."""
    ops = ADD_THEN_MERGE_ANY[cls]
    fake = _classes_fake()
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    with_check = len(fake.calls)
    monkeypatch.setattr(Applier, "_merged_away", lambda self, cls, op, reuses=None: False)
    fake = _classes_fake()
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    assert with_check == len(fake.calls)

def _take_winner_away_and_reuse_its_id(fake, cls, winner):
    """Merge the winner into a second object outside the list, then give an unrelated object the winner's Gramps ID."""
    outside = _merge(cls, "outside", SECOND[cls], winner)
    assert run(fake, [outside])[0].status == "done"
    return fake.add(NS_OF[cls], {"handle": "unrelated", "gramps_id": winner, **UNRELATED[cls]})


@pytest.mark.parametrize("cls", list(ADD_THEN_MERGE_ANY))
def test_rerun_of_an_add_whose_winner_id_now_names_another_object_writes_nothing(cls):
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY[cls]
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    unrelated = _take_winner_away_and_reuse_its_id(fake, cls, ops[-1]["winner"])
    _assert_rerun_writes_nothing(fake, ops, SECOND[cls])
    assert fake.store[NS_OF[cls]]["unrelated"] == unrelated  # never touched


@pytest.mark.parametrize("old_notes", [False, True])
@pytest.mark.parametrize("chain", ["Person add, 2 merges", "Person, 2 merges", "Family add, 2 merges",
                                   "Place, 2 merges", "Repository, 2 merges"])
def test_rerun_of_a_chain_whose_middle_winner_id_now_names_another_object_writes_nothing(chain, old_notes):
    """A note of this version shows it twice: the last merge's note records another loser. A note of an earlier
    version records none, so only the first merge shows that the ID names another object now."""
    fake, ops = _chain_fake(), CHAINS[chain]
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    if old_notes:
        _old_merge_notes(fake)
    cls = ops[-1]["op"][6:].capitalize()
    unrelated = fake.add(NS_OF[cls], {"handle": "unrelated", "gramps_id": ops[-1]["loser"], **UNRELATED[cls]})
    res = _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])
    assert all(f"into {ops[-1]['winner']}" in r.actions[-1] for r in res), [r.actions for r in res]
    assert fake.store[NS_OF[cls]]["unrelated"] == unrelated  # never merged into the last winner


def _old_merge_notes(fake):
    """Every merge note as an earlier version wrote it: no last line with the loser's handle."""
    for n in fake.store["notes"].values():
        text = n["text"]["string"]
        if text.startswith("Merged ") and "\nLoser handle: " in text:
            n["text"]["string"] = text.rsplit("\n", 1)[0]


# the merge that shows the op's ID is gone: the later one that took it as its loser, which only a note of this version
# records, or, for a note an earlier version wrote, the earlier one that made it a winner
GONE_BY = {False: "the note of this list's merge of it is on I0001 now",
           True: "the note of this list's merge into it is on I0001 now"}


@pytest.mark.parametrize("old_notes", [False, True])
def test_an_op_between_the_merges_naming_a_reused_id_stops_and_verify_reads_it_on_the_holder(old_notes, tmp_path, monkeypatch, capsys):
    import gwt_apply.client as clientmod
    note = {"op": "add_note", "key": "n-mid", "ruling": R, "text": "Godmother.", "attach": [{"person": "I0004"}]}
    c = CHAINS["Person add, 2 merges"]
    ops = [*c[:2], note, c[2]]
    fake = _chain_fake()
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    if old_notes:
        _old_merge_notes(fake)
    unrelated = fake.add("people", {"handle": "unrelated", "gramps_id": "I0004", **UNRELATED["Person"]})
    writes = len(fake.writes())
    res = run(fake, ops)  # the note is never put on the unrelated person who has I0004 now
    assert [r.status for r in res] == ["skip", "skip", "conflict"], [r.actions for r in res]
    assert GONE_BY[old_notes] in res[-1].actions[-1], res[-1].actions
    assert len(fake.writes()) == writes and fake.store["people"]["unrelated"] == unrelated
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    changes = tmp_path / "list.jsonl"
    changes.write_text("".join(json.dumps(op) + "\n" for op in ops))
    assert main([str(changes), "--verify"]) == 0  # --verify reads I0004 on I0001, which holds the note now
    assert f"VERIFY: {len(ops)} of {len(ops)} op(s) in the tree" in capsys.readouterr().out


def _verify(fake, ops, tmp_path, monkeypatch):
    import gwt_apply.client as clientmod
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    changes = tmp_path / "list.jsonl"
    changes.write_text("".join(json.dumps(op) + "\n" for op in ops))
    return main([str(changes), "--verify"])


@pytest.mark.parametrize("old_notes", [False, True])
def test_an_op_before_the_first_merge_naming_a_reused_winner_id_stops(old_notes, tmp_path, monkeypatch, capsys):
    """The op comes before every merge of the list, so no merge has read the reused ID yet when it runs."""
    note = {"op": "add_note", "key": "n-pre", "ruling": R, "text": "Godmother.", "attach": [{"person": "I0004"}]}
    ops = [note, *CHAINS["Person, 2 merges"]]
    fake = _chain_fake()
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    if old_notes:
        _old_merge_notes(fake)
    unrelated = fake.add("people", {"handle": "unrelated", "gramps_id": "I0004", **UNRELATED["Person"]})
    writes = len(fake.writes())
    res = run(fake, ops)  # the note is never put on the unrelated person who has I0004 now
    assert [r.status for r in res] == ["conflict"], [r.actions for r in res]
    assert GONE_BY[old_notes] in res[0].actions[-1], res[0].actions
    assert len(fake.writes()) == writes and fake.store["people"]["unrelated"] == unrelated
    assert _verify(fake, ops, tmp_path, monkeypatch) == 0  # --verify reads I0004 on I0001, which holds both notes now
    assert f"VERIFY: {len(ops)} of {len(ops)} op(s) in the tree" in capsys.readouterr().out


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("at", [0, 2])
def test_naming_a_merge_winner_on_a_first_run_sends_no_extra_request(at, dry_run, monkeypatch):
    """Before the merge its note does not exist, and the merge reads the merges its winner won as it names it, before
    it writes its note: no op reads the winner for that."""
    note = {"op": "add_note", "key": "n-mid", "ruling": R, "text": "Godmother.", "attach": [{"person": "I0004"}]}
    ops = list(CHAINS["Person add, 2 merges"])
    ops.insert(at, note)
    fake = _chain_fake()
    assert [r.status for r in run(fake, ops, dry_run=dry_run)] == ["done"] * len(ops)
    with_check = len(fake.calls)
    monkeypatch.setattr(Applier, "_read_merges_won_by", lambda self, cls, ref: None)
    fake = _chain_fake()
    assert [r.status for r in run(fake, ops, dry_run=dry_run)] == ["done"] * len(ops)
    assert with_check == len(fake.calls)


def test_a_rerun_of_a_merge_reads_its_winner_once():
    fake, ops = _chain_fake(), CHAINS["Person, 2 merges"][:1]
    assert [r.status for r in run(fake, ops)] == ["done"]
    start = len(fake.calls)
    assert [r.status for r in run(fake, ops)] == ["skip"]
    assert [c for c in fake.calls[start:] if c[1].startswith("/api/people/anna")] == [("GET", "/api/people/anna")]


def test_a_failed_read_of_a_merge_won_by_an_id_is_read_again_on_the_next_try(monkeypatch):
    from gwt_apply.client import Retryable
    note = {"op": "add_note", "key": "n-pre", "ruling": R, "text": "Godmother.", "attach": [{"person": "I0004"}]}
    ops = [note, *CHAINS["Person, 2 merges"]]
    fake = _chain_fake()
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    _old_merge_notes(fake)  # else the second merge's note, which records another loser, shows I0004 is reused anyway
    fake.add("people", {"handle": "unrelated", "gramps_id": "I0004", **UNRELATED["Person"]})
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", session=fake)
    client.login()
    applier, real, failed = Applier(client, retries=3, retry_wait=0), Applier._merge_winner, []

    def flaky(self, cls, merge):
        if not failed:
            failed.append(merge["key"])
            raise Retryable("answer lost")
        return real(self, cls, merge)

    monkeypatch.setattr(Applier, "_merge_winner", flaky)
    res = applier.run(ops)
    assert failed == ["m1"] and [r.status for r in res] == ["conflict"], [r.actions for r in res]


@pytest.mark.parametrize("cls", ["Person", "Family"])
def test_an_add_that_landed_skips_when_its_merge_note_was_deleted_but_its_handle_stayed(cls):
    """Someone deleted the merge note and the winner's note list kept its handle. The add an earlier --apply of the
    list logged as done reads the winner still, as before the check of the note; one that never landed makes it."""
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY[cls]
    assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
    del fake.store["notes"][stable_handle(ops[-1]["key"] + "#merge")]
    counts, writes = _all_counts(fake), len(fake.writes())
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", session=fake)
    client.login()
    res = Applier(client, retries=1, retry_wait=0, landed=frozenset({ops[0]["key"]})).run(ops)
    assert [r.status for r in res] == ["skip"] * len(ops), [r.actions for r in res]
    assert _all_counts(fake) == counts and len(fake.writes()) == writes
    plan = run(fake, ops, dry_run=True)  # no log shows the add landed: nothing shows the merge did, so it is made again
    assert plan[0].status == "done", plan[0].actions


REUSE_THEN_MERGE = {  # the add finds an object of the tree by its fields and reuses it, then the list merges it away
    "Family": ("f1", [{"op": "add_family", "key": "f-new", "ruling": R, "father": "I0002", "mother": "I0001"},
                      _merge("Family", "m1", "F0002", "key:f-new")]),
    "Event": ("ev2", [{"op": "add_event", "key": "e-new", "ruling": R, "type": "Baptism", "date": "1890",
                       "person": "I0004"},
                      _merge("Event", "m1", "E0001", "key:e-new")]),
    "Place": ("pl2", [{"op": "add_place", "key": "pl-new", "ruling": R, "name": "Springfield", "type": "Town"},
                      _merge("Place", "m1", "P0001", "key:pl-new")]),
    "Source": ("src2", [{"op": "add_source", "key": "s-new", "ruling": R, "title": "Parish register 2"},
                        _merge("Source", "m1", "S0001", "key:s-new")]),
    "Repository": ("rp1", [{"op": "add_repository", "key": "r-new", "ruling": R, "name": "Springfield archive"},
                           _merge("Repository", "m1", "R0002", "key:r-new")]),
    "Citation": ("ct1", [{"op": "add_citation", "key": "c-new", "ruling": R, "source": "S0001", "page": "p. 5",
                          "attach": [{"person": "I0004"}]},
                         _merge("Citation", "m1", "C0003", "key:c-new")]),
}


def _reuse_fake(cls):
    """_classes_fake where the add of REUSE_THEN_MERGE[cls] finds the object it reuses: Anna's Baptism E0002 and
    the town P0002. The family of John and Mary, the source, the repository and the citation are there already."""
    fake = _classes_fake()
    if cls == "Event":
        fake.store["people"]["anna"]["event_ref_list"] = [{"ref": "ev2", "role": "Primary"}]
    elif cls == "Place":
        fake.store["places"]["pl2"]["place_type"] = "Town"
    return fake


def _fail_first_merge(fake):
    route = fake._route

    def failing(method, path, headers, params, body, data):
        merging = (method == "POST" and "/merge/" in path) or (method == "DELETE" and "/repositories/" in path)
        if merging and not getattr(fake, "merge_failed", False):  # merge_repository deletes the loser itself
            fake.merge_failed = True
            return Resp(400, {"error": "refused"})
        return route(method, path, headers, params, body, data)
    fake._route = failing


@pytest.mark.parametrize("cls", list(REUSE_THEN_MERGE))
def test_a_rerun_finishes_a_merge_of_a_reused_object_that_stopped_after_its_note(cls):
    """The note is on the winner, but the merge request failed, so the reused object is still there: the rerun must
    not read the note as the merge, or both ops skip and the object stays."""
    (loser, ops), fake = REUSE_THEN_MERGE[cls], _reuse_fake(cls)
    _fail_first_merge(fake)
    res = run(fake, ops)
    assert res[-1].status == "error" and loser in fake.store[NS_OF[cls]], [r.actions for r in res]
    winner = next(o for o in fake.store[NS_OF[cls]].values() if o.get("gramps_id") == ops[-1]["winner"])
    assert stable_handle("m1#merge") in winner["note_list"]  # the run stopped between the note and the merge
    res = run(fake, ops)
    assert res[-1].status == "done" and loser not in fake.store[NS_OF[cls]], [r.actions for r in res]
    _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])


LOSER_ID_REUSED = {**{f"made {cls}": (cls, _classes_fake, ops) for cls, ops in ADD_THEN_MERGE_ANY.items()},
                   **{f"reused {cls}": (cls, lambda c=cls: _reuse_fake(c), ops)
                      for cls, (_, ops) in REUSE_THEN_MERGE.items()}}


@pytest.mark.parametrize("old_notes", [False, True])
@pytest.mark.parametrize("case", list(LOSER_ID_REUSED))
def test_rerun_of_an_add_whose_loser_id_now_names_another_object_writes_nothing(case, old_notes):
    """The merge freed the Gramps ID the add's object had, and an unrelated object got it. No log of the list is at
    hand. The rerun must not read that object as a loser the merge never took: it is not one the add would reuse."""
    cls, make, ops = LOSER_ID_REUSED[case]
    fake = make()
    res = run(fake, ops)  # an add that reuses an object is a skip
    assert [r.status for r in res][-1] == "done" and "conflict" not in [r.status for r in res], [r.actions for r in res]
    made = res[-1].actions[-1].split()[-1]  # "delete Place P0004": the Gramps ID the loser had
    if old_notes:
        # a note of an earlier version records no loser handle: only the add's own rule tells the object from the loser
        _old_merge_notes(fake)
    unrelated = fake.add(NS_OF[cls], {"handle": "unrelated", "gramps_id": made, **UNRELATED[cls]})
    _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])
    assert fake.store[NS_OF[cls]]["unrelated"] == unrelated


@pytest.mark.parametrize("cls,unrelated_fields", [
    ("Event", {"type": "Baptism", "date": parse_date("1890")}),  # same type and date, but on no one: not I0004's
    ("Citation", {"source_handle": "src2", "page": "p. 6"}),  # the add's page, but in another source
])
def test_an_object_with_the_freed_loser_id_that_matches_only_part_of_the_reuse_rule_is_not_the_loser(cls, unrelated_fields):
    """The object that got the freed loser ID shares some fields with the add, not all its reuse rule asks for, so the
    add would not reuse it: the rerun skips, and never reuses the winner or touches that object."""
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY[cls]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops), [r.actions for r in res]
    made = res[-1].actions[-1].split()[-1]  # "delete Event E0004": the Gramps ID the add's object had
    _old_merge_notes(fake)  # else the recorded loser handle settles it before the add's own rule
    unrelated = fake.add(NS_OF[cls], {"handle": "unrelated", "gramps_id": made, **unrelated_fields})
    _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])
    assert fake.store[NS_OF[cls]]["unrelated"] == unrelated


FULL_RULE = {  # an add that sets a field its reuse rule checks after the key fields, and an object that differs there
    "Source author": (
        [{"op": "add_source", "key": "s-new", "ruling": R, "title": "Register of baptisms, book 2", "author": "The clerk"},
         _merge("Source", "m1", "S0001", "key:s-new")],
        {"title": "Register of baptisms, book 2", "author": "Another clerk"}),
    "Citation confidence": (
        [{"op": "add_citation", "key": "c-new", "ruling": R, "source": "S0001", "page": "p. 6", "confidence": 2,
          "attach": [{"person": "I0004"}]},
         {"op": "update_citation", "key": "c-fix", "ruling": R, "citation": "key:c-new", "set": {"page": "p. 5"},
          "expect": "p. 6"},
         _merge("Citation", "m1", "C0001", "key:c-new")],
        {"source_handle": "src1", "page": "p. 6", "confidence": 4}),
    "Event description": (
        [{"op": "add_event", "key": "e-new", "ruling": R, "type": "Baptism", "date": "1890", "person": "I0004",
          "description": "In the parish church"},
         _merge("Event", "m1", "E0001", "key:e-new")],
        {"type": "Baptism", "date": parse_date("1890"), "description": "At home"}),
    "Event place": (
        [{"op": "add_event", "key": "e-new", "ruling": R, "type": "Baptism", "date": "1890", "person": "I0004",
          "place": "P0001"},
         _merge("Event", "m1", "E0001", "key:e-new")],
        {"type": "Baptism", "date": parse_date("1890"), "place": "pl2"}),
}


@pytest.mark.parametrize("case", list(FULL_RULE))
def test_an_object_with_the_freed_loser_id_that_the_full_reuse_rule_rejects_is_not_the_loser(case):
    """The object that got the freed loser ID matches the add's key fields, but not a field _reuse checks after them,
    so the add would stop on it, not reuse it: the rerun skips instead of stopping."""
    ops, fields = FULL_RULE[case]
    cls = ops[-1]["op"][6:].capitalize()
    fake = _classes_fake()
    fake.store["events"]["ev1"].update(description="In the parish church", place="pl1")  # what the merge keeps
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops), [r.actions for r in res]
    made = res[-1].actions[-1].split()[-1]  # "delete Source S0004": the Gramps ID the add's object had
    _old_merge_notes(fake)  # else the recorded loser handle settles it before the add's own rule
    unrelated = fake.add(NS_OF[cls], {"handle": "unrelated", "gramps_id": made, **fields})
    if cls == "Event":  # on the add's person, so only the field after type and date tells it apart
        fake.store["people"]["anna"]["event_ref_list"].append({"ref": "unrelated", "role": "Primary"})
    _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])
    assert fake.store[NS_OF[cls]]["unrelated"] == unrelated


def test_an_add_whose_loser_id_names_an_object_with_its_own_fields_skips_by_the_recorded_handle():
    """The object that got the freed loser ID has the add's own fields, but not the handle the merge note records:
    the rerun neither reuses it nor merges it."""
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY["Place"]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops)
    made = res[-1].actions[-1].split()[-1]  # "delete Place P0004": the Gramps ID the place got
    unrelated = fake.add("places", {"handle": "unrelated", "gramps_id": made, "name": {"value": "Shelbyville"},
                                    "place_type": "Town"})
    _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])
    assert fake.store["places"]["unrelated"] == unrelated


def test_a_merge_an_earlier_apply_logged_as_done_skips_its_add_when_its_loser_id_names_another_object():
    """With a merge note of an earlier version, which records no loser handle, the object that got the freed loser
    ID has the add's own fields, so only the log tells it from a loser the merge never took: without the log the
    dry run reuses it and merges it, the limit docs/apply.md names."""
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY["Place"]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops)
    _old_merge_notes(fake)
    made = res[-1].actions[-1].split()[-1]  # "delete Place P0004": the Gramps ID the place got
    unrelated = fake.add("places", {"handle": "unrelated", "gramps_id": made, "name": {"value": "Shelbyville"},
                                    "place_type": "Town"})
    plan = run(fake, ops, dry_run=True)
    assert plan[-1].status == "done" and plan[-1].actions[-1] == f"delete Place {made}", [r.actions for r in plan]
    counts, writes = _all_counts(fake), len(fake.writes())
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", session=fake)
    client.login()
    res = Applier(client, retries=1, retry_wait=0, landed=frozenset(op["key"] for op in ops)).run(ops)
    assert [r.status for r in res] == ["skip"] * len(ops), [r.actions for r in res]
    assert _all_counts(fake) == counts and len(fake.writes()) == writes
    assert fake.store["places"]["unrelated"] == unrelated


@pytest.mark.parametrize("cls", ["Event", "Family"])
def test_a_merge_of_an_add_that_reused_its_winner_stops_instead_of_deleting_the_winner(cls):
    """The add finds the winner itself by its fields, so key:<key> names the winner. Merging an object into itself
    would delete it: the merge stops, and the winner stays as it was."""
    fake = _classes_fake()
    if cls == "Event":
        fake.store["people"]["anna"]["event_ref_list"] = [{"ref": "ev1", "role": "Primary"}]
        ops, winner = [REUSE_THEN_MERGE["Event"][1][0], _merge("Event", "m1", "E0001", "key:e-new")], "ev1"
    else:
        fake.store["people"]["mum"]["family_list"] = ["f1"]
        ops, winner = [REUSE_THEN_MERGE["Family"][1][0], _merge("Family", "m1", "F0001", "key:f-new")], "f1"
    before = json.dumps(fake.store[NS_OF[cls]][winner], sort_keys=True)
    res = run(fake, ops)
    assert res[-1].status == "conflict", [r.actions for r in res]
    assert f"winner and loser are the same {cls.lower()}" in res[-1].actions[-1], res[-1].actions
    assert json.dumps(fake.store[NS_OF[cls]][winner], sort_keys=True) == before
    assert not [c for c in fake.writes() if "/merge/" in c[1] or c[0] == "DELETE"]


def test_a_merge_person_whose_key_names_its_winner_stops_instead_of_deleting_it():
    fake = _classes_fake()
    assert run(fake, [ADD_PERSON])[0].status == "done"
    made = fake.store["people"][stable_handle("p-new")]["gramps_id"]
    res = run(fake, [_merge("Person", "m1", made, "key:p-new")])  # a later list: its key names the same person
    assert res[0].status == "conflict" and "winner and loser are the same person" in res[0].actions[-1], res[0].actions
    assert stable_handle("p-new") in fake.store["people"]
    assert not [c for c in fake.writes() if "/merge/" in c[1] or c[0] == "DELETE"]


@pytest.mark.parametrize("old_notes", [False, True])
@pytest.mark.parametrize("holders", [0, 2])
def test_a_reused_winner_id_whose_note_no_one_object_holds_stops_as_before(holders, old_notes):
    """With a note of this version the later merge, which took I0004 as its loser, shows that I0004 is another
    person now; with a note of an earlier version the first merge stops on the winner it cannot find."""
    fake, ops = _chain_fake(), CHAINS["Person, 2 merges"]
    assert all(r.status == "done" for r in run(fake, ops))
    if old_notes:
        _old_merge_notes(fake)
    fake.add("people", {"handle": "unrelated", "gramps_id": "I0004", **UNRELATED["Person"]})
    if holders == 0:
        _drop_merge_note(fake, "m1")
    else:  # no way to tell which one holds it as the winner
        fake.store["people"]["kid"]["note_list"] = [stable_handle("m1#merge")]
    writes = len(fake.writes())
    res = run(fake, ops)
    stop = "I0004 has no note of this merge" if old_notes else GONE_BY[False]
    assert res[0].status == "conflict" and stop in res[0].actions[-1], res[0].actions
    assert len(fake.writes()) == writes


def test_an_add_whose_reused_winner_id_and_note_no_one_holds_is_made_again_as_before():
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY["Place"]
    assert all(r.status == "done" for r in run(fake, ops))
    _take_winner_away_and_reuse_its_id(fake, "Place", "P0001")
    for o in fake.store["places"].values():
        o["note_list"] = [h for h in o.get("note_list") or [] if h != stable_handle("m1#merge")]
    plan = run(fake, ops, dry_run=True)  # no evidence the merge landed: the add makes the place, as after a single merge
    assert plan[0].status == "done" and plan[0].actions[-1].startswith("create Place"), plan[0].actions


# a lone merge of each class, between two objects _classes_fake has: no op before it shows the loser's ID is freed
LONE = {"Person": _merge("Person", "m1", "I0004", "I0005"), "Family": _merge("Family", "m1", "F0002", "F0003"),
        "Place": _merge("Place", "m1", "P0002", "P0003"), "Source": _merge("Source", "m1", "S0001", "S0002"),
        "Repository": _merge("Repository", "m1", "R0002", "R0003"), "Event": _merge("Event", "m1", "E0001", "E0002"),
        "Citation": _merge("Citation", "m1", "C0001", "C0002")}


def _reuse_loser_id(fake, cls):
    """An unrelated object gets the Gramps ID the lone merge of `cls` freed."""
    return fake.add(NS_OF[cls], {"handle": "unrelated", "gramps_id": LONE[cls]["loser"], **UNRELATED[cls]})


@pytest.mark.parametrize("cls", list(LONE))
def test_rerun_of_a_lone_merge_whose_loser_id_names_another_object_writes_nothing(cls, tmp_path, monkeypatch, capsys):
    """The merge note records the loser's handle, so the rerun tells the unrelated object from the loser."""
    fake, ops = _classes_fake(), [LONE[cls]]
    assert [r.status for r in run(fake, ops)] == ["done"]
    unrelated = _reuse_loser_id(fake, cls)
    res = _assert_rerun_writes_nothing(fake, ops, LONE[cls]["winner"])
    assert res[0].actions[-1].endswith(f"and {LONE[cls]['loser']} names another {cls.lower()} now"), res[0].actions
    assert fake.store[NS_OF[cls]]["unrelated"] == unrelated  # never merged into the winner
    assert _verify(fake, ops, tmp_path, monkeypatch) == 0
    assert "VERIFY: 1 of 1 op(s) in the tree" in capsys.readouterr().out


@pytest.mark.parametrize("suffix", ["\nVerified against parish book.", "\n\n"])
def test_user_appended_line_on_merge_note_still_protects_reused_loser_id(suffix):
    fake = MergingFake()
    for h, gid in [("p1", "I0001"), ("p7", "I0007")]:
        fake.add("people", {"handle": h, "gramps_id": gid, "gender": 1,
            "primary_name": {"first_name": "Ana", "surname_list": [{"surname": "Ruiz"}]},
            "event_ref_list": [], "family_list": [], "parent_family_list": [], "note_list": [], "tag_list": []})
    op = {"op": "merge_person", "key": "m1", "ruling": R, "winner": "I0001", "loser": "I0007", "reason": "dup"}
    assert [r.status for r in run(fake, [op])] == ["done"]
    fake.store["notes"][stable_handle("m1#merge")]["text"]["string"] += suffix
    fake.add("people", {"handle": "u7", "gramps_id": "I0007", "gender": 0,
        "primary_name": {"first_name": "Luis", "surname_list": [{"surname": "Vega"}]},
        "event_ref_list": [], "family_list": [], "parent_family_list": [], "note_list": [], "tag_list": []})
    writes = len(fake.writes())
    res = run(fake, [op])
    assert [r.status for r in res] == ["skip"], [r.actions for r in res]
    assert len(fake.writes()) == writes
    assert "u7" in fake.store["people"]


@pytest.mark.parametrize("suffix", ["\nVerified against parish book.", "\n\n"])
def test_user_appended_line_on_merge_note_still_protects_a_key_loser_id_with_the_adds_fields(suffix):
    """The key: loser path: the object that got the freed ID has the add's own fields, and a line the user added
    after the loser handle must not turn the note into one of an earlier version, which would reuse and merge it."""
    fake, ops = _classes_fake(), ADD_THEN_MERGE_ANY["Place"]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops)
    made = res[-1].actions[-1].split()[-1]  # "delete Place P0004": the Gramps ID the place got
    fake.store["notes"][stable_handle(ops[-1]["key"] + "#merge")]["text"]["string"] += suffix
    unrelated = fake.add("places", {"handle": "unrelated", "gramps_id": made, "name": {"value": "Shelbyville"},
                                    "place_type": "Town"})
    _assert_rerun_writes_nothing(fake, ops, ops[-1]["winner"])
    assert fake.store["places"]["unrelated"] == unrelated


@pytest.mark.parametrize("cls", list(LONE))
@pytest.mark.parametrize("old_notes", [False, True])
def test_a_rerun_finishes_a_lone_merge_that_stopped_after_its_note(cls, old_notes):
    """The loser is still there with the handle the note records (or a note of an earlier version records none):
    the merge never ran, so the rerun runs it."""
    fake, ops = _classes_fake(), [LONE[cls]]
    _fail_first_merge(fake)
    assert run(fake, ops)[0].status == "error"
    if old_notes:
        _old_merge_notes(fake)
    loser = fake.by_id(NS_OF[cls], LONE[cls]["loser"])["handle"]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"], [r.actions for r in res]
    assert loser not in fake.store[NS_OF[cls]]


def test_a_lone_merge_with_a_note_of_an_earlier_version_skips_when_a_log_shows_it_landed():
    """A note an earlier version wrote records no loser handle; the log of an earlier --apply of the list does."""
    fake, ops = _classes_fake(), [LONE["Person"]]
    assert [r.status for r in run(fake, ops)] == ["done"]
    _old_merge_notes(fake)
    unrelated = _reuse_loser_id(fake, "Person")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", session=fake)
    client.login()
    writes = len(fake.writes())
    res = Applier(client, retries=1, retry_wait=0, landed=frozenset({"m1"})).run(ops)
    assert [r.status for r in res] == ["skip"], [r.actions for r in res]
    assert len(fake.writes()) == writes and fake.store["people"]["unrelated"] == unrelated


def test_a_lone_merge_whose_loser_id_names_another_object_and_whose_note_no_one_holds_stops():
    fake, ops = _classes_fake(), [LONE["Person"]]
    assert [r.status for r in run(fake, ops)] == ["done"]
    _drop_merge_note(fake, "m1")
    _reuse_loser_id(fake, "Person")
    writes = len(fake.writes())
    res = run(fake, ops)
    assert res[0].status == "conflict" and "I0005 is another person than the one this merge took" in res[0].actions[-1]
    assert len(fake.writes()) == writes


@pytest.mark.parametrize("cls", list(LONE))
def test_an_op_before_a_lone_merge_naming_its_reused_loser_id_stops_and_verify_reads_it_on_the_winner(
        cls, tmp_path, monkeypatch, capsys):
    """The op ran on the loser before the merge took it: a rerun never sends it to the unrelated object."""
    before = {"op": "add_note", "key": "n-pre", "ruling": R, "text": "Seen twice.",
              "attach": [{cls.lower(): LONE[cls]["loser"]}]}
    fake, ops = _classes_fake(), [before, LONE[cls]]
    assert [r.status for r in run(fake, ops)] == ["done"] * 2
    unrelated = _reuse_loser_id(fake, cls)
    writes = len(fake.writes())
    res = run(fake, ops)
    assert [r.status for r in res] == ["conflict"], [r.actions for r in res]
    assert (f"no {cls} with Gramps ID {LONE[cls]['loser']}: the note of this list's merge of it is on "
            f"{LONE[cls]['winner']} now") in res[0].actions[-1], res[0].actions
    assert len(fake.writes()) == writes and fake.store[NS_OF[cls]]["unrelated"] == unrelated
    assert _verify(fake, ops, tmp_path, monkeypatch) == 0  # the note is on the winner, with the merge's own
    assert "VERIFY: 2 of 2 op(s) in the tree" in capsys.readouterr().out


def test_an_op_before_a_lone_merge_naming_its_reused_loser_id_stops_when_no_one_holds_the_note():
    """No object holds the note, but it records another loser: the object with the ID is not the list's."""
    before = {"op": "add_note", "key": "n-pre", "ruling": R, "text": "Seen twice.", "attach": [{"person": "I0005"}]}
    fake, ops = _classes_fake(), [before, LONE["Person"]]
    assert [r.status for r in run(fake, ops)] == ["done"] * 2
    _drop_merge_note(fake, "m1")
    _reuse_loser_id(fake, "Person")
    writes = len(fake.writes())
    res = run(fake, ops)
    assert res[0].status == "conflict" and "no one object holds the note of that merge" in res[0].actions[-1], res[0].actions
    assert len(fake.writes()) == writes


def test_a_failed_read_of_a_merge_that_took_an_id_is_read_again_on_the_next_try(monkeypatch):
    from gwt_apply.client import Retryable
    before = {"op": "add_note", "key": "n-pre", "ruling": R, "text": "Seen twice.", "attach": [{"person": "I0005"}]}
    fake, ops = _classes_fake(), [before, LONE["Person"]]
    assert [r.status for r in run(fake, ops)] == ["done"] * 2
    unrelated = _reuse_loser_id(fake, "Person")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", session=fake)
    client.login()
    applier, real, failed = Applier(client, retries=3, retry_wait=0), Applier._merge_winner, []

    def flaky(self, cls, merge):
        if not failed:
            failed.append(merge["key"])
            raise Retryable("answer lost")
        return real(self, cls, merge)

    monkeypatch.setattr(Applier, "_merge_winner", flaky)
    res = applier.run(ops)
    assert failed == ["m1"] and [r.status for r in res] == ["conflict"], [r.actions for r in res]
    assert fake.store["people"]["unrelated"] == unrelated


# an add whose owner, source or parent the list merges away by Gramps ID, after it merges the add's own object away
OWNER_MERGED_AWAY = {
    "Event": [{"op": "add_event", "key": "e-new", "ruling": R, "type": "Baptism", "date": "1890", "person": "I0005"},
              _merge("Event", "m1", "E0001", "key:e-new"), _merge("Person", "m2", "I0004", "I0005")],
    "Citation": [{"op": "add_citation", "key": "c-new", "ruling": R, "source": "S0002", "page": "p. 6",
                  "attach": [{"person": "I0004"}]},
                 {"op": "update_citation", "key": "c-fix", "ruling": R, "citation": "key:c-new", "set": {"page": "p. 5"},
                  "expect": "p. 6"},
                 _merge("Citation", "m1", "C0001", "key:c-new"), _merge("Source", "m2", "S0001", "S0002")],
    "Family": [{"op": "add_family", "key": "f-new", "ruling": R, "father": "I0005", "mother": "I0001"},
               _merge("Family", "m1", "F0001", "key:f-new"), _merge("Person", "m2", "I0002", "I0005")],
}


@pytest.mark.parametrize("cls", list(OWNER_MERGED_AWAY))
def test_rerun_of_an_add_whose_owner_the_list_merged_away_writes_nothing(cls):
    """The add looks for its merge's note before it reads the person, family or source it names, which is gone."""
    fake, ops = _classes_fake(), OWNER_MERGED_AWAY[cls]
    if cls == "Family":  # Mary's family F0001 has no father yet, so the one with Eve can merge into it
        fake.store["families"]["f1"]["father_handle"] = None
    if cls == "Citation":  # C0001 cites S0002, the source the add names
        fake.store["citations"]["ct1"]["source_handle"] = "src2"
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * len(ops), [r.actions for r in res]
    res = _assert_rerun_writes_nothing(fake, ops, next(op["winner"] for op in ops if op.get("loser", "").startswith("key:")))
    assert "is already merged into" in res[0].actions[-1]


@pytest.mark.parametrize("cls", list(LONE))
def test_the_loser_checks_send_no_request_on_a_first_run(cls, monkeypatch):
    """A merge whose loser is there reads the merge note only when it exists, which it learns from the note handles
    the merge reads anyway; an op that names the loser before the merge does the same."""
    before = {"op": "add_note", "key": "n-pre", "ruling": R, "text": "Seen twice.",
              "attach": [{cls.lower(): LONE[cls]["loser"]}]}
    for ops in ([LONE[cls]], [before, LONE[cls]]):
        fake = _classes_fake()
        assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
        with_check = len(fake.calls)
        with monkeypatch.context() as m:
            m.setattr(Applier, "_loser_replaced", lambda self, merge, handle: False)
            m.setattr(Applier, "_read_merges_lost_by", lambda self, cls, ref, handle: None)
            fake = _classes_fake()
            assert [r.status for r in run(fake, ops)] == ["done"] * len(ops)
        assert with_check == len(fake.calls)


def test_merge_family_needs_the_same_parents(tmp_path):
    fake = MergingFake()
    for h, n in (("dad", "John"), ("dad2", "Jon"), ("mum", "Mary"), ("kid", "Tom")):
        fake.add("people", {"handle": h, "primary_name": {"first_name": n, "surname_list": [{"surname": "Example"}]}})
    fake.add("families", {"handle": "f1", "father_handle": "dad", "mother_handle": "mum"})
    fake.add("families", {"handle": "f2", "mother_handle": "mum", "child_ref_list": [{"ref": "kid", "frel": "Birth", "mrel": "Birth"}]})
    fake.add("families", {"handle": "f3", "father_handle": "dad2", "mother_handle": "mum"})
    res = run(fake, [{"op": "merge_family", "key": "mf", "ruling": R, "winner": "F0001", "loser": "F0003"}])
    assert res[0].status == "conflict" and "different fathers" in res[0].actions[-1]
    res = run(fake, [{"op": "merge_family", "key": "mf2", "ruling": R, "winner": "F0001", "loser": "F0002"}])
    assert res[0].status == "done", res[0].actions
    assert "f2" not in fake.store["families"]
    assert fake.store["families"]["f1"]["child_ref_list"][0]["ref"] == "kid"
    assert fake.store["people"]["kid"]["parent_family_list"] == ["f1"]
    assert "winner and loser are the same" in "\n".join(validate([{"op": "merge_family", "key": "x", "ruling": R, "winner": "F1", "loser": "F1"}]))


def test_run_and_op_tags_go_on_every_object_created(fake, scan):
    fake.add("tags", {"handle": "tagold", "name": "r12"})
    ops = full_list(scan)
    ops[1]["tag"] = "r12-weak"
    client = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    res = Applier(client, retries=1, retry_wait=0, tag="r12").run(ops)
    assert all(r.status == "done" for r in res), [r.actions for r in res]
    weak = stable_handle("tag:r12-weak")
    assert fake.store["tags"][weak]["name"] == "r12-weak"  # made once, when first needed
    assert len(fake.store["tags"]) == 2  # the existing r12 is reused by name
    created = [fake.store[ns][stable_handle(k)] for ns, k in
               [("people", "p-john"), ("families", "f-anna"), ("citations", "c-bapt"), ("media", "m-bapt"), ("notes", "n-john")]]
    assert all(o["tag_list"] == ["tagold"] for o in created)
    assert fake.store["events"][stable_handle("e-john-birth")]["tag_list"] == ["tagold", weak]
    assert fake.store["people"]["anna"].get("tag_list", []) == []  # changed objects are not tagged, only new ones
    assert any("tag is a non-empty name" in e for e in validate([dict(ops[0], key="x", tag="")]))


def test_tag_whose_answer_was_lost_is_made_once(fake):
    fake.drop_after = ("POST", "/api/objects/")  # the tag's create, the first write of the run
    client = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    op = {"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Death", "date": "abt 1950"}
    res = Applier(client, retries=2, retry_wait=0, tag="r12").run([op])
    assert res[0].status == "done", res[0].actions
    assert list(fake.store["tags"]) == [stable_handle("tag:r12")]
    assert fake.store["events"][stable_handle("e")]["tag_list"] == [stable_handle("tag:r12")]


def test_run_tag_is_checked_against_the_snapshot_and_never_empty(fake, scan, tmp_path, env, capsys):
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    assert main([str(changes), "--tag", "  "]) == 2
    # the run's tag is made by hand after the snapshot: the plan would make it again, so the apply refuses
    fake.add("tags", {"handle": "late-tag", "name": "r12"})
    before = len(fake.writes())
    assert main([str(changes), "--snapshot", str(snap), "--apply", "--tag", "r12"]) == 1
    assert "1 Tag object(s) added" in capsys.readouterr().err
    from gwt_apply.lock import LOCK_HANDLE
    assert fake.writes()[before:] == [("POST", "/api/objects/"), ("DELETE", f"/api/notes/{LOCK_HANDLE}")]  # the lock only


def test_a_tag_renamed_after_the_snapshot_stops_the_apply(fake, scan, tmp_path, env, capsys):
    fake.add("tags", {"handle": "tag-r12", "name": "r12", "change": fake.tick()})
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    fake.store["tags"]["tag-r12"].update(name="r13", change=fake.tick())
    assert main([str(changes), "--snapshot", str(snap), "--apply", "--tag", "r12"]) == 1
    assert "Tag" in capsys.readouterr().err


def test_dna_association_with_its_segment_note_and_citation(fake):
    segments = "Chromosome,Start Location,End Location,Centimorgans,Matching SNPs\n7,1000,90000,12.5,1500"
    ops = [
        {"op": "add_person", "key": "m1", "ruling": R, "first_name": "Match", "surname": "Kit", "tag": ["dna-match", "dna-small"]},
        {"op": "add_association", "key": "a1", "ruling": R, "person": "I0001", "target": "key:m1", "relation": "DNA"},
        {"op": "add_note", "key": "n1", "ruling": R, "text": segments,
         "attach": [{"association": {"person": "I0001", "target": "key:m1"}}]},
        {"op": "add_citation", "key": "c1", "ruling": R, "source": "S0001", "page": "match list, kit A",
         "attach": [{"association": {"person": "I0001", "target": "key:m1", "relation": "DNA"}}]},
    ]
    res = run(fake, ops)
    assert all(r.status == "done" for r in res), [r.actions for r in res]
    ref = fake.store["people"]["anna"]["person_ref_list"]
    assert len(ref) == 1 and ref[0]["ref"] == stable_handle("m1") and ref[0]["rel"] == "DNA"
    assert ref[0]["note_list"] == [stable_handle("n1")] and ref[0]["citation_list"] == [stable_handle("c1")]
    assert fake.store["notes"][stable_handle("n1")]["text"]["string"] == segments  # exactly as given
    match = fake.store["people"][stable_handle("m1")]
    assert len(match["tag_list"]) == 2
    assert all(r.status == "skip" for r in run(fake, ops))  # a rerun changes nothing


def test_association_checks():
    def errs(**kw):
        return "\n".join(validate([{"op": "add_association", "key": "a", "ruling": R, **kw}]))
    assert "missing ['relation']" in errs(person="I1", target="I2")
    assert "the same" in errs(person="I1", target="I1", relation="DNA")
    assert "never a handle" in errs(person="I1", target="f3a9e1c27b4d", relation="DNA")
    assert "no attributes" in "\n".join(validate([{"op": "set_attribute", "key": "s", "ruling": R, "type": "X", "value": "y",
                                                     "target": {"association": {"person": "I1", "target": "I2"}}}]))
    assert "cannot carry" in "\n".join(validate([{"op": "add_media", "key": "m", "ruling": R, "file": __file__, "path": "x.py",
                                                    "attach": [{"association": {"person": "I1", "target": "I2"}}]}]))


def test_association_reads_no_whole_class_per_op(fake):
    for i in range(3):
        fake.add("people", {"handle": f"k{i}", "primary_name": {"first_name": f"K{i}", "surname_list": [{"surname": "Kit"}]}})
    seen, request = [], fake.request

    def counting(method, url, params=None, **kw):
        if method == "GET" and "keys" in (params or {}):
            seen.append(url)
        return request(method, url, params=params, **kw)

    fake.request = counting
    ops = [{"op": "add_association", "key": f"a{i}", "ruling": R, "person": "I0001", "target": f"I000{i + 2}",
            "relation": "DNA"} for i in range(3)]
    assert all(r.status == "done" for r in run(fake, ops))
    assert len(seen) == 1  # the people index, once


def _dna_block(n, start=0):
    """n matches the way a DNA block lists them: the person, the association, a note on the person."""
    ops = []
    for i in range(start, start + n):
        ops += [
            {"op": "add_person", "key": f"m{i}", "ruling": R, "first_name": f"Match{i}", "surname": "Kit"},
            {"op": "add_association", "key": f"a{i}", "ruling": R, "person": "I0001", "target": f"key:m{i}", "relation": "DNA"},
            {"op": "add_note", "key": f"n{i}", "ruling": R, "text": f"match {i}", "attach": [{"person": f"key:m{i}"}]},
        ]
    return ops


def test_a_block_of_associations_is_one_write_of_the_person(fake, tmp_path):
    ops = _dna_block(5)
    plan = run(fake, ops, dry_run=True)
    res = run(fake, ops, tmp_path=tmp_path)
    assert [r.status for r in res] == ["done"] * 15, [r.actions for r in res if r.status != "done"]
    assert [r.status for r in plan] == [r.status for r in res]
    assert [r.actions for r in plan if r.op == "add_association"] == [r.actions for r in res if r.op == "add_association"]
    assert fake.writes().count(("PUT", "/api/people/anna")) == 1
    refs = fake.store["people"]["anna"]["person_ref_list"]
    assert [r["ref"] for r in refs] == [stable_handle(f"m{i}") for i in range(5)]  # in the order of the list
    log = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert sorted(e["key"] for e in log if e.get("event") == "op") == sorted(op["key"] for op in ops)  # every op logged once
    assert [e["written"] for e in log if e.get("event") == "held-write"] == [5]
    before = len(fake.writes())
    assert all(r.status == "skip" for r in run(fake, ops))  # a rerun changes nothing
    assert len(fake.writes()) == before


def test_a_rerun_adds_only_the_missing_associations(fake):
    run(fake, _dna_block(3))
    res = run(fake, _dna_block(5))
    assert [r.status for r in res if r.op == "add_association"] == ["skip"] * 3 + ["done"] * 2
    assert len(fake.store["people"]["anna"]["person_ref_list"]) == 5


def test_anything_else_reading_the_person_gets_the_held_associations_written_first(fake):
    ops = _dna_block(2) + [
        {"op": "set_attribute", "key": "s", "ruling": R, "target": {"person": "I0001"}, "type": "Nickname", "value": "Nan"},
    ] + _dna_block(2, start=2)
    res = run(fake, ops)
    assert all(r.status == "done" for r in res), [r.actions for r in res]
    anna = fake.store["people"]["anna"]
    assert len(anna["person_ref_list"]) == 4 and anna["attribute_list"][0]["value"] == "Nan"
    assert fake.writes().count(("PUT", "/api/people/anna")) == 3  # two held writes, one attribute


def test_a_merge_writes_the_held_associations_first(scan, tmp_path):
    fake = MergingFake()
    fake.add("people", {"handle": "anna", "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example"}]}})
    fake.add("people", {"handle": "k1", "primary_name": {"first_name": "Kit", "surname_list": [{"surname": "One"}]}})
    fake.add("people", {"handle": "k2", "primary_name": {"first_name": "Kit", "surname_list": [{"surname": "Two"}]}})
    ops = [
        {"op": "add_association", "key": "a", "ruling": R, "person": "I0001", "target": "I0003", "relation": "DNA"},
        {"op": "merge_person", "key": "mp", "ruling": R, "winner": "I0002", "loser": "I0003"},
    ]
    res = run(fake, ops)
    assert all(r.status == "done" for r in res), [r.actions for r in res]
    writes = fake.writes()
    assert writes.index(("PUT", "/api/people/anna")) < writes.index(("POST", "/api/people/k1/merge/k2"))


def test_a_lost_answer_to_the_held_write_does_not_add_an_association_twice(fake):
    for i in range(3):
        fake.add("people", {"handle": f"k{i}", "primary_name": {"first_name": f"K{i}", "surname_list": [{"surname": "Kit"}]}})
    fake.drop_after = ("PUT", "/api/people/anna")
    ops = [{"op": "add_association", "key": f"a{i}", "ruling": R, "person": "I0001", "target": f"I000{i + 2}",
            "relation": "DNA"} for i in range(3)]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done"] * 3
    assert len(fake.store["people"]["anna"]["person_ref_list"]) == 3
    assert fake.writes().count(("PUT", "/api/people/anna")) == 1  # the retry found them all there


def test_a_held_write_that_fails_fails_every_op_it_carried(fake, tmp_path):
    for i in range(2):
        fake.add("people", {"handle": f"k{i}", "primary_name": {"first_name": f"K{i}", "surname_list": [{"surname": "Kit"}]}})
    fake.busy = 10
    ops = [{"op": "add_association", "key": f"a{i}", "ruling": R, "person": "I0001", "target": f"I000{i + 2}",
            "relation": "DNA"} for i in range(2)]
    res = run(fake, ops, tmp_path=tmp_path)
    assert [r.status for r in res] == ["error"] * 2
    assert "held associations of Person I0001 failed" in res[0].actions[-1]
    assert not fake.store["people"]["anna"].get("person_ref_list")
    fake.busy = 0
    assert [r.status for r in run(fake, ops)] == ["done"] * 2  # and a rerun writes them


def test_held_associations_are_written_when_a_later_op_crashes(fake, tmp_path):
    fake.add("people", {"handle": "k0", "primary_name": {"first_name": "K0", "surname_list": [{"surname": "Kit"}]}})
    ops = [
        {"op": "add_association", "key": "a", "ruling": R, "person": "I0001", "target": "I0002", "relation": "DNA"},
        {"op": "add_media", "key": "m", "ruling": R, "file": str(tmp_path / "gone.jpg"), "path": "x.jpg",
         "attach": [{"person": "I0001"}]},
    ]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done", "error"]
    assert res[1].actions[-1].startswith("error: FileNotFoundError"), res[1].actions
    assert len(fake.store["people"]["anna"]["person_ref_list"]) == 1


def test_a_held_write_that_fails_inside_a_later_op_stops_the_run_there(fake):
    fake.add("people", {"handle": "k0", "primary_name": {"first_name": "K0", "surname_list": [{"surname": "Kit"}]}})
    ops = [
        {"op": "add_association", "key": "a", "ruling": R, "person": "I0001", "target": "I0002", "relation": "DNA"},
        {"op": "set_attribute", "key": "s", "ruling": R, "target": {"person": "I0001"}, "type": "Nickname", "value": "Nan"},
        {"op": "add_person", "key": "later", "ruling": R, "first_name": "Not", "surname": "Run"},
    ]
    fake.busy = 10
    res = run(fake, ops)
    assert [r.status for r in res] == ["error", "error"]  # the association, and the op that needed it written
    assert "were not written" in res[1].actions[-1]


def _event_fixture():
    fake = MergingFake()
    fake.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("events", {"handle": "d1", "type": "Death", "date": parse_date("1884-05-02"), "citation_list": ["c1"]})   # E0001
    fake.add("events", {"handle": "d2", "type": "Death", "date": parse_date("1884-05-02"), "citation_list": ["c2"]})   # E0002
    anna = fake.store["people"]["anna"]
    anna["event_ref_list"] = [{"_class": "EventRef", "ref": "d1", "role": "Primary"},
                              {"_class": "EventRef", "ref": "d2", "role": "Primary"}]
    anna["death_ref_index"] = 1  # points at the loser
    return fake


def test_merge_event_is_gramps_own_merge_and_shows_every_holder_first():
    fake = _event_fixture()
    fake.add("families", {"handle": "fam", "event_ref_list": [{"_class": "EventRef", "ref": "d2", "role": "Family"}]})
    op = {"op": "merge_event", "key": "me", "ruling": R, "winner": "E0001", "loser": "E0002", "reason": "one death, two citations"}
    plan = run(fake, [op], dry_run=True)
    text = "\n".join(plan[0].actions)
    assert plan[0].status == "done" and fake.writes() == []
    assert 'merge Event E0002 into E0001: citation_list +["c2"]' in text
    assert "Person I0001: already lists E0001, drops E0002" in text
    assert "Family F0001: lists E0001 instead of E0002" in text
    assert plan[0].actions[-1] == "delete Event E0002"
    res = run(fake, [op])
    assert res[0].status == "done", res[0].actions
    assert [p for m, p in fake.calls if m == "DELETE" or (m == "PUT" and "/events/" not in p)] == []  # holders: Gramps
    assert sum(1 for m, p in fake.calls if m == "POST" and p.endswith("/events/d1/merge/d2")) == 1
    assert "d2" not in fake.store["events"] and fake.store["events"]["d1"]["citation_list"] == ["c1", "c2"]
    anna = fake.store["people"]["anna"]
    assert [r["ref"] for r in anna["event_ref_list"]] == ["d1"] and anna["death_ref_index"] == 0
    note = fake.store["notes"][stable_handle("me#merge")]
    assert "Merged Event E0002" in note["text"]["string"] and note["handle"] in fake.store["events"]["d1"]["note_list"]
    assert run(fake, [op])[0].status == "skip"  # a rerun finds it done


@pytest.mark.parametrize("change, why", [
    ({"date": "1884-05-03"}, "differ in date"),
    ({"date": "about 1884-05-02"}, "differ in date"),  # the same day, but not the same fact
    ({"type": "Burial"}, "is a Death"),
    ({"description": "at sea"}, "differ in description"),
    ({"place": "pl1"}, "has none, the merge would lose it"),
])
def test_merge_event_never_picks_a_fact(change, why):
    fake = _event_fixture()
    if "date" in change:
        change = {"date": parse_date(change["date"])}
    fake.store["events"]["d2"].update(change)
    res = run(fake, [{"op": "merge_event", "key": "me", "ruling": R, "winner": "E0001", "loser": "E0002"}])
    assert res[0].status == "conflict" and why in res[0].actions[-1], res[0].actions
    assert "d2" in fake.store["events"] and fake.writes() == []


def test_merge_event_refuses_a_holder_with_both_events_in_different_roles():
    fake = _event_fixture()
    fake.store["people"]["anna"]["event_ref_list"][1]["role"] = "Witness"
    res = run(fake, [{"op": "merge_event", "key": "me", "ruling": R, "winner": "E0001", "loser": "E0002"}])
    assert res[0].status == "conflict" and "in different roles" in res[0].actions[-1]
    assert "d2" in fake.store["events"] and fake.writes() == []
    assert "winner and loser are the same" in "\n".join(
        validate([{"op": "merge_event", "key": "x", "ruling": R, "winner": "E0001", "loser": "E0001"}]))


def test_merge_event_moves_a_holder_that_only_had_the_loser():
    fake = _event_fixture()
    anna = fake.store["people"]["anna"]
    anna["event_ref_list"] = [{"_class": "EventRef", "ref": "d2", "role": "Primary"}]
    anna["death_ref_index"] = 0
    res = run(fake, [{"op": "merge_event", "key": "me", "ruling": R, "winner": "E0001", "loser": "E0002"}])
    assert res[0].status == "done", res[0].actions
    anna = fake.store["people"]["anna"]
    assert [r["ref"] for r in anna["event_ref_list"]] == ["d1"] and anna["death_ref_index"] == 0


def test_transcription_is_a_transcript_note_with_a_required_margin_reading(fake):
    base = {"op": "add_transcription", "key": "t", "ruling": R, "text": "Joseph, son of Anna.",
            "attach": [{"person": "I0001"}]}
    assert any("margin_reading" in e for e in validate([base]))
    assert any("margin_reading" in e for e in validate([dict(base, margin_reading="  ")]))
    ok = dict(base, margin_reading="none")
    assert validate([ok]) == []
    assert run(fake, [ok])[0].status == "done"
    note = next(iter(fake.store["notes"].values()))
    assert note["type"] == "Transcript"
    assert note["text"]["string"].endswith("Margin reading: none")
    assert fake.store["people"]["anna"]["note_list"] == [stable_handle("t")]
    assert run(fake, [dict(ok, key="t2")])[0].status == "skip"  # same text on the same person: reused
    on_child_ref = dict(ok, key="m", attach=[{"child_ref": {"family": "F0001", "child": "I0001"}}])
    assert validate([on_child_ref]) == []


def test_attach_existing_links_an_orphan_and_is_a_skip_the_second_time():
    fake = FakeGrampsWeb()
    fake.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})  # I0001
    fake.add("citations", {"handle": "cit", "source_handle": "src1", "page": "p. 1"})                  # C0001
    fake.add("media", {"handle": "med", "path": "a.jpg"})                                             # O0001
    fake.add("notes", {"handle": "nt", "text": {"string": "x"}})                                       # N0001
    ops = [
        {"op": "attach_existing", "key": "a1", "ruling": R, "object": {"citation": "C0001"}, "attach": [{"person": "I0001"}]},
        {"op": "attach_existing", "key": "a2", "ruling": R, "object": {"media": "O0001"}, "attach": [{"citation": "C0001"}]},
        {"op": "attach_existing", "key": "a3", "ruling": R, "object": {"note": "N0001"}, "attach": [{"person": "I0001"}]},
    ]
    assert validate(ops) == []
    plan = run(fake, ops, dry_run=True)
    assert [r.status for r in plan] == ["done"] * 3 and fake.writes() == []
    assert [r.status for r in run(fake, ops)] == ["done"] * 3
    assert fake.store["people"]["anna"]["citation_list"] == ["cit"]
    assert fake.store["people"]["anna"]["note_list"] == ["nt"]
    assert fake.store["citations"]["cit"]["media_list"][0]["ref"] == "med"
    assert [r.status for r in run(fake, [dict(o, key=o["key"] + "b") for o in ops])] == ["skip"] * 3
    fake.add("media", {"handle": "scan", "gramps_id": "D051-b", "path": "b.jpg"})  # a suffix an import added
    op = {"op": "attach_existing", "key": "a4", "ruling": R, "object": {"media": "D051-b"}, "attach": [{"person": "I0001"}]}
    assert validate([op]) == [] and run(fake, [op])[0].status == "done"
    assert fake.store["people"]["anna"]["media_list"][0]["ref"] == "scan"


def test_attach_existing_refuses_what_cannot_be_attached_or_carried():
    bad = [
        {"op": "attach_existing", "key": "b1", "ruling": R, "object": {"person": "I0001"}, "attach": [{"person": "I0002"}]},
        {"op": "attach_existing", "key": "b2", "ruling": R, "object": {"media": "O0001"}, "attach": [{"child_ref": {"family": "F0001", "child": "I0001"}}]},
        {"op": "attach_existing", "key": "b3", "ruling": R, "object": {"media": "0123b4e9269542049080d7a4c798"}, "attach": [{"person": "I0001"}]},
        {"op": "attach_existing", "key": "b4", "ruling": R, "object": {"note": "N0001"}},
        {"op": "set_attribute", "key": "b5", "ruling": R, "target": {"note": "N0001"}, "type": "x", "value": "y"},
    ]
    errors = "\n".join(validate(bad))
    assert "object is a citation, media or note, got person" in errors
    assert "cannot carry a media" in errors
    assert "neither key:<key> nor a Gramps ID" in errors
    assert "missing ['attach']" in errors
    assert "bad target {'note': 'N0001'}" in errors  # a note is an object to attach, never a target
    fake = FakeGrampsWeb()
    res = run(fake, [{"op": "attach_existing", "key": "c", "ruling": R, "object": {"note": "N0099"}, "attach": [{"person": "I0099"}]}])
    assert res[0].status == "conflict"


def test_dedupe_list_keeps_the_first_of_a_repeated_reference():
    fake = FakeGrampsWeb()
    fake.add("people", {"handle": "anna", "gender": 0, "citation_list": ["c1", "c2", "c1"], "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    op = {"op": "dedupe_list", "key": "d", "ruling": R, "target": {"person": "I0001"}, "list": "citation_list"}
    assert validate([op]) == []
    assert run(fake, [op], dry_run=True)[0].status == "done" and fake.writes() == []
    assert run(fake, [op])[0].status == "done"
    assert fake.store["people"]["anna"]["citation_list"] == ["c1", "c2"]
    assert run(fake, [dict(op, key="d2")])[0].status == "skip"
    assert any("list is one of" in e for e in validate([dict(op, list="event_ref_list")]))
    assert any("has no media_list" in e for e in validate([dict(op, target={"child_ref": {"family": "F0001", "child": "I0001"}}, list="media_list")]))


def test_dedupe_list_keys_a_media_ref_on_its_region_and_keeps_what_a_repeat_carries():
    fake = FakeGrampsWeb()
    whole, face = {"ref": "m1", "rect": None}, {"ref": "m1", "rect": [10, 10, 40, 40]}
    fake.add("people", {"handle": "anna", "gender": 0, "media_list": [whole, face, dict(face)],
                        "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    op = {"op": "dedupe_list", "key": "d", "ruling": R, "target": {"person": "I0001"}, "list": "media_list"}
    assert run(fake, [op])[0].status == "done"
    assert fake.store["people"]["anna"]["media_list"] == [whole, face]  # a second region of one photo stays
    fake.store["people"]["anna"]["media_list"].append(dict(face, note_list=["n1"]))
    res = run(fake, [dict(op, key="d2")])
    assert res[0].status == "conflict" and "note_list" in res[0].actions[-1]
    assert len(fake.store["people"]["anna"]["media_list"]) == 3


def test_a_tag_the_server_says_it_made_but_does_not_have_stops_the_op_loudly(fake):
    real = fake._route

    def forgetful(method, path, headers, params, body, data):
        if method == "POST" and path.endswith("/objects/") and body and body[0].get("_class") == "Tag":
            return Resp(201, [{"type": "add", "handle": body[0]["handle"]}])  # says yes, keeps nothing
        return real(method, path, headers, params, body, data)

    fake._route = forgetful
    op = {"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}], "tag": "batch-a"}
    res = run(fake, [op])
    assert res[0].status == "error" and "is not there when read back" in res[0].actions[-1]
    assert fake.store["notes"] == {}  # nothing was tagged with a handle that does not exist


def test_a_gramps_id_may_carry_a_suffix_but_a_handle_is_still_refused():
    note = {"op": "add_note", "key": "n", "ruling": R, "text": "x"}
    ok = validate([dict(note, attach=[{"person": "I0001-b"}])])
    assert ok == []
    bad = validate([dict(note, attach=[{"person": "0123b4e9269542049080d7a4c798"}])])
    assert any("neither key:<key> nor a Gramps ID" in e for e in bad)
    fake = FakeGrampsWeb()
    fake.add("people", {"handle": "anna", "gender": 0, "gramps_id": "I0001-b", "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    assert run(fake, [dict(note, attach=[{"person": "I0001-b"}])])[0].status == "done"
    fake.add("media", {"handle": "scan", "gramps_id": "D051-b", "path": "scan.jpg", "desc": "scan"})
    assert run(fake, [dict(note, key="m", attach=[{"media": "D051-b"}])])[0].status == "done"


def test_held_associations_on_a_snapshot_apply(fake, tmp_path, env, capsys):
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in _dna_block(4)))
    assert main([str(changes), "--snapshot", str(snap)]) == 0  # the offline plan
    assert main([str(changes), "--snapshot", str(snap), "--apply"]) == 0, capsys.readouterr()
    assert fake.writes().count(("PUT", "/api/people/anna")) == 1
    assert len(fake.store["people"]["anna"]["person_ref_list"]) == 4


def test_a_snapshot_since_an_older_one_reads_only_what_changed(fake, scan, tmp_path, env, capsys):
    before, after, full = (tmp_path / f"{n}.json.gz" for n in ("before", "after", "full"))
    assert main(["--save-snapshot", str(before)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    assert main([str(changes), "--apply"]) == 0
    fake.store["places"]["plc1"].update(name={"value": "Shelbyville"}, change=fake.tick())  # an edit by someone else
    start = len(fake.calls)
    assert main(["--save-snapshot", str(after), "--since", str(before)]) == 0
    calls = fake.calls[start:]
    assert not [c for c in calls if c[0] != "GET" and c[1] != "/api/token/"]
    # per class: the stamps twice (the second time nothing moved) and the changed objects at most; then the members
    # of the changed families
    assert len([c for c in calls if c[0] == "GET"]) <= 10 * 3 + 1
    assert main(["--save-snapshot", str(full)]) == 0
    from gwt_apply import snapshot
    by_handle = lambda p: {cls: {o["handle"]: o for o in rows} for cls, rows in snapshot.load(str(p))["objects"].items()}
    assert by_handle(after) == by_handle(full)  # the same as reading the whole tree again
    capsys.readouterr()
    assert main([str(changes), "--snapshot", str(after)]) == 0  # the fast redry: offline, every op skips
    assert "0 done, 8 skip" in capsys.readouterr().out


def test_the_fast_redry_reports_an_object_changed_after_the_apply(fake, scan, tmp_path, env, capsys):
    before, after = tmp_path / "before.json.gz", tmp_path / "after.json.gz"
    assert main(["--save-snapshot", str(before)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    assert main([str(changes), "--apply"]) == 0
    anna = fake.store["people"]["anna"]  # in the older snapshot too
    anna["primary_name"]["first_name"] = "Anna"  # someone undoes the list's rename
    anna["change"] = fake.tick()
    gone = fake.store["citations"].pop(stable_handle("c-bapt"))  # and deletes its citation
    assert main(["--save-snapshot", str(after), "--since", str(before)]) == 0
    from gwt_apply import snapshot
    assert gone["handle"] not in {o["handle"] for o in snapshot.load(str(after))["objects"]["Citation"]}
    capsys.readouterr()
    main([str(changes), "--snapshot", str(after)])
    out = capsys.readouterr().out
    assert "[done] u-anna" in out and "[done] c-bapt" in out


def _as_check_dump(snap_path, out, drop=(), **meta):
    """The snapshot written the way `gwt-check dump` writes a tree: API type names, tree, read_started, dumped_at."""
    import gzip
    from gwt_apply import snapshot
    from gwt_apply.client import NAMESPACE
    snap = snapshot.load(str(snap_path))
    dump = {"tree": snap["tree"], "read_started": 1793000000, "dumped_at": "2026-10-26T01:36:27+0100",
            "objects": {ns: snap["objects"].get(cls, []) for cls, ns in NAMESPACE.items()}}
    dump.update(meta)
    for k in drop:
        dump.pop(k, None) if k in dump else dump["objects"].pop(k)
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        json.dump(dump, fh)
    return out


def test_a_gwt_check_dump_serves_as_a_snapshot_for_a_dry_run_and_verify(fake, scan, tmp_path, env, monkeypatch,
                                                                          capsys):
    before, after = tmp_path / "before.json.gz", tmp_path / "after.json.gz"
    assert main(["--save-snapshot", str(before)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    pre = _as_check_dump(before, tmp_path / "pre-dump.json.gz")
    capsys.readouterr()
    assert main([str(changes), "--snapshot", str(before)]) == 0
    on_snapshot = capsys.readouterr().out.split("\n", 2)[2]  # past the run id and the header line
    assert main([str(changes), "--snapshot", str(pre)]) == 0
    out = capsys.readouterr().out
    assert "of 2026-10-26T07:33:20+00:00" in out and out.split("\n", 2)[2] == on_snapshot  # read_started, the same plan
    assert main([str(changes), "--apply"]) == 0
    assert main(["--save-snapshot", str(after)]) == 0
    post = _as_check_dump(after, tmp_path / "post-dump.json")  # check writes plain JSON without .gz
    import gwt_apply.client as clientmod
    monkeypatch.setattr(clientmod.requests, "Session", lambda: NoServer())
    capsys.readouterr()
    assert main([str(changes), "--verify", "--snapshot", str(post)]) == 0  # offline, every op in the tree
    assert "VERIFY: 8 of 8 op(s) in the tree" in capsys.readouterr().out
    assert main([str(changes), "--verify", "--snapshot", str(pre)]) == 1  # the dump from before the apply


def test_a_gwt_check_dump_without_a_tree_or_a_type_is_refused(fake, scan, tmp_path, env, capsys):
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    for drop, why in ((("tree",), "records no tree"), (("citations",), "without citations")):
        bad = _as_check_dump(snap, tmp_path / f"bad-{drop[0]}.json.gz", drop)
        assert main([str(changes), "--snapshot", str(bad)]) == 2
        assert why in capsys.readouterr().err
    import gzip
    for name, rows in (("people", [1]), ("events", [{"gramps_id": "E1"}]), ("tags", {"a": {}})):
        bad = _as_check_dump(snap, tmp_path / f"bad-rows-{name}.json.gz")
        with gzip.open(bad, "rt", encoding="utf-8") as fh:
            dump = json.load(fh)
        dump["objects"][name] = rows
        with gzip.open(bad, "wt", encoding="utf-8") as fh:
            json.dump(dump, fh)
        assert main([str(changes), "--snapshot", str(bad)]) == 2, name
        assert f"whose {name} is not a list of objects with handles" in capsys.readouterr().err
    (tmp_path / "cut.json.gz").write_bytes(snap.read_bytes()[:40])
    (tmp_path / "junk.json").write_text("[1, 2]")
    (tmp_path / "text.json").write_text("not json")
    for junk in ("cut.json.gz", "junk.json", "text.json"):
        assert main([str(changes), "--snapshot", str(tmp_path / junk)]) == 2, junk
        assert "neither a gwt-apply snapshot nor a gwt-check dump" in capsys.readouterr().err, junk


def test_a_gwt_check_dump_time_is_read_started_then_dumped_at_and_never_a_reason_to_refuse(fake, scan, tmp_path, env,
                                                                                          capsys):
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    for name, drop, meta, shown in (
            ("odd-dumped-at", (), {"dumped_at": 1793000000}, "of 2026-10-26T07:33:20+00:00"),
            ("no-offset", ("read_started",), {"dumped_at": "2026-10-26T01:36:27"}, "of 2026-10-26T01:36:27,"),
            ("offset", ("read_started",), {}, "of 2026-10-26T01:36:27+01:00,"),
            ("no-time", ("read_started", "dumped_at"), {}, "of unknown,"),
            ("odd-dumped-at-alone", ("read_started",), {"dumped_at": 1793000000}, "of unknown,"),
            ("bad-dumped-at-alone", ("read_started",), {"dumped_at": "yesterday"}, "of unknown,"),
            ("huge-read-started", (), {"read_started": 1e300}, "of 2026-10-26T01:36:27+01:00,"),
            ("nan-read-started", (), {"read_started": float("nan")}, "of 2026-10-26T01:36:27+01:00,")):
        dump = _as_check_dump(snap, tmp_path / f"{name}.json.gz", drop, **meta)
        capsys.readouterr()
        assert main([str(changes), "--snapshot", str(dump)]) == 0, name
        assert shown in capsys.readouterr().out, name


def test_the_help_says_snapshot_and_since_take_a_gwt_check_dump(monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "400")  # one help line per option, so no phrase is wrapped
    with pytest.raises(SystemExit):
        main(["-h"])
    lines = {ln.split()[0]: ln for ln in capsys.readouterr().out.splitlines() if ln.strip().startswith("--")}
    assert "gwt-check dump" in lines["--snapshot"] and "gwt-check dump" in lines["--since"]


def test_since_refuses_a_snapshot_of_another_tree(fake, tmp_path, env, monkeypatch, capsys):
    old = tmp_path / "old.json.gz"
    assert main(["--save-snapshot", str(old)]) == 0
    fake.tree = "tree-other"
    monkeypatch.setenv("GWT_TREE", "tree-other")
    assert main(["--save-snapshot", str(tmp_path / "new.json.gz"), "--since", str(old)]) == 2
    assert "tree-test" in capsys.readouterr().err
    assert not (tmp_path / "new.json.gz").exists()


# ---- corrections: update_note, update_citation, update_family, update_child_ref, detach


def _note(fake, handle, text, ntype="Research"):
    return fake.add("notes", {"handle": handle, "type": ntype, "format": 0,
                              "text": {"_class": "StyledText", "string": text, "tags": []}})


def test_update_note_needs_the_old_text_and_never_overwrites_a_changed_note(fake):
    n = _note(fake, "n1", "Father read as Denis (?)")
    op = {"op": "update_note", "key": "u", "ruling": R, "note": n["gramps_id"],
          "set": {"text": "Father read as Rene (?)"}, "expect": "Father read as Denis (?)"}
    assert validate([{k: v for k, v in op.items() if k != "expect"}])  # a text change without expect is refused
    assert run(fake, [op])[0].status == "done"
    assert fake.store["notes"]["n1"]["text"]["string"] == "Father read as Rene (?)"
    assert run(fake, [op])[0].status == "skip"  # already the new text
    res = run(fake, [dict(op, key="u2", set={"text": "Something else"}, expect="Father read as Denis (?)")])
    assert res[0].status == "conflict" and fake.store["notes"]["n1"]["text"]["string"] == "Father read as Rene (?)"


def test_update_note_type_only_and_validation(fake):
    n = _note(fake, "n1", "text", "General")
    op = {"op": "update_note", "key": "u", "ruling": R, "note": n["gramps_id"], "set": {"type": "Research"}}
    assert run(fake, [op])[0].status == "done" and fake.store["notes"]["n1"]["type"] == "Research"
    assert run(fake, [op])[0].status == "skip"
    for bad in ({}, {"colour": "red"}, {"text": ""}):
        assert validate([dict(op, key="b", set=bad)]), bad
    assert validate([dict(op, key="b", expect="x")])  # expect without set.text


def test_update_citation_page_confidence_and_date(fake):
    c = fake.add("citations", {"handle": "c1", "source_handle": "src1", "page": "folio 12", "confidence": 2})
    op = {"op": "update_citation", "key": "u", "ruling": R, "citation": c["gramps_id"],
          "set": {"page": "folio 12v, no. 40", "confidence": 3, "date": "1890-03-14"}, "expect": "folio 12"}
    assert run(fake, [op])[0].status == "done"
    got = fake.store["citations"]["c1"]
    assert (got["page"], got["confidence"], got["date"]["dateval"]) == ("folio 12v, no. 40", 3, [14, 3, 1890, False])
    assert run(fake, [op])[0].status == "skip"
    assert run(fake, [dict(op, key="u2", set={"page": "other"}, expect="folio 99")])[0].status == "conflict"
    assert validate([dict(op, key="b", expect=None)])
    assert validate([dict(op, key="b", set={"confidence": 7})])
    assert validate([dict(op, key="b", set={"source": "S0001"})])


def test_update_source_title_needs_the_old_title(fake):
    src = fake.add("sources", {"handle": "s1", "title": "Parish books, baptisms", "author": "Parish of Example"})
    other = fake.add("sources", {"handle": "s2", "title": "Parish books, marriages", "author": "Parish of Example"})
    op = {"op": "update_source", "key": "u", "ruling": R, "source": src["gramps_id"],
          "set": {"title": "Parish books, baptisms (1792-1829) and marriages (1786-1849)"},
          "expect": "Parish books, baptisms"}
    assert run(fake, [op])[0].status == "done"
    got = fake.store["sources"]["s1"]
    assert got["title"] == "Parish books, baptisms (1792-1829) and marriages (1786-1849)"
    assert got["author"] == "Parish of Example"  # nothing else changes
    again = run(fake, [op])[0]
    assert (again.status, again.noop) == ("skip", True)  # already the new title: a no-op, not a rerun
    # renamed by someone since it was read: never overwritten
    res = run(fake, [dict(op, key="u2", set={"title": "Something else"}, expect="Parish books, baptisms")])
    assert res[0].status == "conflict" and got["title"].startswith("Parish books, baptisms (")
    # the title another source with the same author already has
    res = run(fake, [dict(op, key="u3", source=other["gramps_id"], set={"title": got["title"]},
                          expect="Parish books, marriages")])
    assert res[0].status == "conflict" and fake.store["sources"]["s2"]["title"] == "Parish books, marriages"
    assert validate([{k: v for k, v in op.items() if k != "expect"}])  # a title change without expect
    for bad in ({}, {"title": ""}, {"title": "x", "author": "y"}, {"author": "y"}):
        assert validate([dict(op, key="b", set=bad)]), bad


def test_update_family_type(fake):
    f = fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown"})
    op = {"op": "update_family", "key": "u", "ruling": R, "family": f["gramps_id"], "set": {"type": "Married"}}
    assert run(fake, [op])[0].status == "done" and fake.store["families"]["fam"]["type"] == "Married"
    assert run(fake, [op])[0].status == "skip"
    assert validate([dict(op, key="b", set={"colour": "red"})]) and validate([dict(op, key="b", set={})])


def test_update_child_ref_relations_and_confirming_a_probable_link(fake):
    kid = fake.add("people", {"handle": "kid", "gender": 1, "primary_name": {"first_name": "Tom", "surname_list": [{"surname": "Example", "primary": True}]}})
    fam = fake.add("families", {"handle": "fam", "mother_handle": "anna"})
    link = {"op": "link_child", "key": "l", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"],
            "probable": True, "probable_reason": "same names in the same parish"}
    assert run(fake, [link])[0].status == "done"
    op = {"op": "update_child_ref", "key": "c", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"],
          "confirm_probable": "the 1890 baptism names both parents", "set": {"mrel": "Adopted"}}
    assert run(fake, [op])[0].status == "done"
    ref = fake.store["families"]["fam"]["child_ref_list"][0]
    assert ref["mrel"] == "Adopted"
    assert fake.store["notes"][ref["note_list"][0]]["text"]["string"] == (
        "[confirmed] the 1890 baptism names both parents (was: [probable] same names in the same parish)")
    assert run(fake, [op])[0].status == "skip"  # settled once
    # a link that was never probable cannot be "confirmed"
    kid2 = fake.add("people", {"handle": "kid2", "gender": 1, "primary_name": {"first_name": "Sam", "surname_list": [{"surname": "Example", "primary": True}]}})
    run(fake, [{"op": "link_child", "key": "l2", "ruling": R, "family": fam["gramps_id"], "child": kid2["gramps_id"]}])
    assert run(fake, [dict(op, key="c2", child=kid2["gramps_id"], set={})])[0].status == "conflict"
    for bad in ({"set": {}}, {"set": {"colour": "x"}}, {"expect": "x", "confirm_probable": None}):
        base = {k: v for k, v in op.items() if k not in ("set", "confirm_probable")}
        assert validate([dict(base, key="b", **bad)]), bad


def test_detach_takes_a_reference_off_and_keeps_the_object(fake):
    n = _note(fake, "n1", "stray")
    fake.store["people"]["anna"]["note_list"] = ["n1"]
    fake.store["people"]["anna"]["media_list"] = []
    op = {"op": "detach", "key": "d", "ruling": R, "target": {"person": "I0001"}, "object": {"note": n["gramps_id"]}}
    assert run(fake, [op])[0].status == "done"
    assert fake.store["people"]["anna"]["note_list"] == [] and "n1" in fake.store["notes"]
    assert run(fake, [op])[0].status == "conflict"  # nothing to take off
    assert run(fake, [dict(op, expect="absent")])[0].status == "skip"
    # the way back is attach_existing
    back = {"op": "attach_existing", "key": "a", "ruling": R, "object": {"note": n["gramps_id"]}, "attach": [{"person": "I0001"}]}
    assert run(fake, [back])[0].status == "done" and fake.store["people"]["anna"]["note_list"] == ["n1"]
    assert validate([dict(op, key="b", object={"person": "I0001"})])
    assert validate([dict(op, key="b", target={"source": "S0001"}, object={"note": "N0001"}, )]) == []  # a source carries notes


# ---- --revert: undo a run from its log and the pre-run copy


def _pre_copy(fake, path):
    """What `--save-snapshot` or `gwt-check dump` would hold: every object, by class."""
    from gwt_apply.client import NAMESPACE
    objs = {ns: [json.loads(json.dumps(o)) for o in fake.store[ns].values()] for ns in NAMESPACE.values() if ns in fake.store}
    import gzip
    with gzip.open(path, "wt") as fh:
        json.dump({"tree": "tree-test", "objects": objs}, fh)


def _revert(fake, tmp_path, log, pre, *, apply):
    from gwt_apply import revert
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, session=fake)
    client.login()
    steps = revert.plan(revert.read_log(log), revert.load_pre(pre), lambda c, h: client.get_live(c, h))
    problems = revert.execute(client, [s for s in steps if s["action"] in ("restore", "delete")], revert.load_pre(pre)) if apply else []
    return steps, problems


def test_revert_undoes_a_run_and_leaves_what_changed_since(fake, tmp_path):
    n = _note(fake, "n1", "Father read as Denis (?)")
    fam = fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown"})
    pre = str(tmp_path / "pre.json.gz")
    _pre_copy(fake, pre)
    ops = [
        {"op": "update_note", "key": "u", "ruling": R, "note": n["gramps_id"], "set": {"text": "Father read as Rene (?)"},
         "expect": "Father read as Denis (?)"},
        {"op": "update_family", "key": "f", "ruling": R, "family": fam["gramps_id"], "set": {"type": "Married"}},
        {"op": "add_note", "key": "new", "ruling": R, "text": "A note this run made", "attach": [{"family": fam["gramps_id"]}]},
    ]
    log = str(tmp_path / "run.jsonl")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, log_path=log, session=fake)
    client.login()
    assert [r.status for r in Applier(client, retries=1, retry_wait=0).run(ops)] == ["done", "done", "done"]
    # someone edits the family after the run: the revert must not overwrite that
    fake.store["families"]["fam"]["type"] = "Civil Union"
    steps, _ = _revert(fake, tmp_path, log, pre, apply=False)
    by = {(s["cls"], s["handle"]): s for s in steps}
    assert by[("Family", "fam")]["action"] == "skip" and "changed since" in by[("Family", "fam")]["why"]
    assert by[("Note", "n1")]["action"] == "restore"
    # the family changed since and still lists the run's new note, so that note is kept too
    new = [s for s in steps if s["cls"] == "Note" and s["handle"] != "n1"]
    assert [s["action"] for s in new] == ["skip"] and "still points at it" in new[0]["why"]
    # a plan writes nothing
    assert fake.store["notes"]["n1"]["text"]["string"] == "Father read as Rene (?)"
    _, problems = _revert(fake, tmp_path, log, pre, apply=True)
    assert problems == []
    assert fake.store["notes"]["n1"]["text"]["string"] == "Father read as Denis (?)"
    assert fake.store["families"]["fam"]["type"] == "Civil Union"  # untouched
    assert len(fake.store["notes"]) == 2  # nothing the changed family points at is deleted
    again, _ = _revert(fake, tmp_path, log, pre, apply=False)
    assert all(s["action"] in ("skip", "manual") for s in again)


def test_revert_puts_an_unlinked_event_back_on_its_person(fake, tmp_path):
    _two_people_and_events(fake)
    pre = str(tmp_path / "pre.json.gz")
    _pre_copy(fake, pre)
    log = str(tmp_path / "run.jsonl")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, log_path=log, session=fake)
    client.login()
    assert [r.status for r in Applier(client, retries=1, retry_wait=0).run(_unlink_ev("E0003", {"person": "I0002"}))] == ["done"]
    assert [r["ref"] for r in fake.store["people"]["bob"]["event_ref_list"]] == ["ev-res", "ev-b2"]
    _, problems = _revert(fake, tmp_path, log, pre, apply=True)
    assert problems == []
    bob = fake.store["people"]["bob"]
    assert [r["ref"] for r in bob["event_ref_list"]] == ["ev-res", "ev-b2", "ev-d2"] and bob["death_ref_index"] == 2


def test_revert_sends_people_merges_and_deletes_to_the_backup(fake, tmp_path):
    from gwt_apply import revert
    entries = [
        {"method": "POST", "path": "/objects/", "status": 201, "body": [{"_class": "Person", "handle": "p9"}]},
        {"method": "POST", "path": "/people/a/merge", "status": 200, "body": {}},
        {"method": "DELETE", "path": "/notes/n1", "status": 200},
        {"method": "PUT", "path": "/notes/n2", "status": 400, "body": {}},   # a refused write is not a write
        {"method": "PUT", "path": "/notes/n3", "status": 200, "body": {"handle": "n3"}, "dry_run": True},
    ]
    log = tmp_path / "log.jsonl"
    log.write_text("\n".join(json.dumps(e) for e in entries) + "\n")
    steps = revert.plan(revert.read_log(str(log)), {}, lambda c, h: None)
    assert [s["action"] for s in steps] == ["manual", "manual", "manual"]
    assert any("merge" in s["why"] for s in steps) and any("restore the backup" in s["why"] for s in steps)


def test_revert_cli_needs_pre_and_stands_alone(capsys):
    for argv in (["--revert", "x.jsonl"], ["--revert", "x.jsonl", "--pre", "p.gz", "changes.json"], ["--pre", "p.gz"]):
        with pytest.raises(SystemExit):
            main(argv)


def test_revert_deletes_what_the_run_made_when_nothing_points_at_it_from_a_changed_object(fake, tmp_path):
    fam = fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown"})
    pre = str(tmp_path / "pre.json.gz")
    _pre_copy(fake, pre)
    log = str(tmp_path / "run.jsonl")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, log_path=log, session=fake)
    client.login()
    op = {"op": "add_note", "key": "new", "ruling": R, "text": "made by the run", "attach": [{"family": fam["gramps_id"]}]}
    Applier(client, retries=1, retry_wait=0).run([op])
    assert len(fake.store["notes"]) == 1
    _, problems = _revert(fake, tmp_path, log, pre, apply=True)
    assert problems == [] and fake.store["notes"] == {} and fake.store["families"]["fam"]["note_list"] == []


def test_revert_compares_what_the_server_keeps_not_its_defaults(tmp_path):
    from gwt_apply import revert
    written = {"handle": "n1", "text": {"_class": "StyledText", "string": "x", "tags": []}, "change": 1, "gramps_id": ""}
    live = {"handle": "n1", "text": {"string": "x", "tags": []}, "change": 9, "gramps_id": "N0007", "private": False}
    assert revert._same(live, written)
    assert not revert._same(dict(live, text={"string": "y", "tags": []}), written)
    log = tmp_path / "l.jsonl"
    log.write_text("\n".join(json.dumps(e) for e in [
        {"method": "POST", "path": "/token/", "status": 200},
        {"method": "POST", "path": "/token/sync/", "status": 200},  # the GWT_TOKEN login
        {"method": "DELETE", "path": "/notes/" + revert.LOCK_HANDLE, "status": 200},
        {"method": "POST", "path": "/objects/", "status": 201, "body": [{"_class": "Note", "handle": revert.LOCK_HANDLE}]},
    ]) + "\n")
    assert revert.read_log(str(log)) == []  # login and lock note are not changes to the tree


# ---- --revert, the cases that must never lose or overwrite data


def _apply_list(tmp_path, ops, name, *extra):
    """A real --apply of `ops` through the CLI; returns its log."""
    p = tmp_path / f"{name}.changes.jsonl"
    p.write_text("".join(json.dumps(o) + "\n" for o in ops))
    assert main([str(p), "--apply", "--log", str(tmp_path / f"{name}.jsonl"), "--retry-wait", "0", *extra]) == 0
    return str(next(tmp_path.glob(f"{name}.2*.jsonl")))


def _undo(log, pre, *extra):
    return main(["--revert", log, "--pre", pre, "--retry-wait", "0", *extra])


def _live_client(fake):
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, session=fake)
    client.login()
    return client


def test_revert_undoes_a_write_whose_answer_was_lost(fake, tmp_path, env):
    _note(fake, "n1", "Father read as Denis (?)")
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    fake.drop_after = ("PUT", "/api/notes/")  # the server writes, the answer never arrives; the retry reads it back
    log = _apply_list(tmp_path, [{"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
                                  "set": {"text": "Father read as Rene (?)"}, "expect": "Father read as Denis (?)"}], "run")
    assert fake.store["notes"]["n1"]["text"]["string"] == "Father read as Rene (?)"
    mark = len(fake.calls)
    assert _undo(log, pre, "--apply") == 0
    assert fake.store["notes"]["n1"]["text"]["string"] == "Father read as Denis (?)"
    # the lock is taken before the plan reads anything
    calls = fake.calls[mark:]
    assert calls.index(("POST", "/api/objects/")) < calls.index(("GET", "/api/notes/n1"))


def test_revert_undoes_a_write_that_answered_5xx_but_was_written(fake, tmp_path):
    from gwt_apply import revert
    _note(fake, "n1", "old text")
    pre = {("Note", "n1"): json.loads(json.dumps(fake.store["notes"]["n1"]))}
    new = {"_class": "Note", "handle": "n1", "type": "Research", "format": 0,
           "text": {"_class": "StyledText", "string": "new text", "tags": []}}
    fake.store["notes"]["n1"]["text"]["string"] = "new text"  # the server kept it, then answered 500
    log = tmp_path / "run.jsonl"
    log.write_text(json.dumps({"ts": "2026-01-01T10:00:00+00:00", "dry_run": False, "method": "PUT",
                               "path": "/notes/n1", "status": 500, "body": new}) + "\n")
    client = _live_client(fake)
    steps = revert.plan(revert.read_log(str(log)), pre, client.get_live)
    assert [s["action"] for s in steps] == ["restore"]
    assert revert.execute(client, steps, pre, retry_wait=0) == []
    assert fake.store["notes"]["n1"]["text"]["string"] == "old text"


def test_revert_keeps_a_tag_and_a_note_that_a_later_run_still_uses(fake, tmp_path, env):
    fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown"})  # F0001
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log_a = _apply_list(tmp_path, [{"op": "add_note", "key": "a-note", "ruling": R, "text": "Note from list A",
                                    "attach": [{"family": "F0001"}]}], "list-a", "--tag", "r1")
    _apply_list(tmp_path, [
        {"op": "add_note", "key": "b-note", "ruling": R, "text": "Note from list B", "attach": [{"person": "I0001"}]},
        {"op": "attach_existing", "key": "b-move", "ruling": R, "object": {"note": "key:a-note"}, "attach": [{"source": "S0001"}]},
    ], "list-b", "--tag", "r1")
    tag = stable_handle("tag:r1")
    assert _undo(log_a, pre, "--apply") == 0
    assert fake.store["families"]["fam"]["note_list"] == []  # list A's own change is undone
    assert stable_handle("a-note") in fake.store["notes"]  # list B attached it to the source
    assert tag in fake.store["tags"]  # list B's note carries it
    for o in [*fake.store["notes"].values(), *fake.store["sources"].values()]:  # nothing points at a missing object
        for h in o.get("note_list", []) + o.get("tag_list", []):
            assert h in fake.store["notes"] or h in fake.store["tags"]


def test_revert_does_not_overwrite_what_changed_between_plan_and_write(fake, tmp_path):
    from gwt_apply import revert
    _note(fake, "n1", "Father read as Denis (?)")
    pre = {("Note", "n1"): json.loads(json.dumps(fake.store["notes"]["n1"]))}
    log = str(tmp_path / "run.jsonl")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, log_path=log, session=fake)
    client.login()
    Applier(client, retries=1, retry_wait=0).run([{"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
                                                   "set": {"text": "Father read as Rene (?)"}, "expect": "Father read as Denis (?)"}])
    client = _live_client(fake)
    steps = revert.plan(revert.read_log(log), pre, client.get_live)
    assert [s["action"] for s in steps] == ["restore"]
    fake.store["notes"]["n1"]["text"]["string"] = "Father read as Rene, son of Paul"  # someone edits it now
    fake.store["notes"]["n1"]["change"] = fake.tick()

    class Lock:
        refreshed = 0

        def refresh(self):
            Lock.refreshed += 1

    assert revert.execute(client, steps, pre, lock=Lock(), retry_wait=0) == []
    assert fake.store["notes"]["n1"]["text"]["string"] == "Father read as Rene, son of Paul"
    assert steps[0]["action"] == "skip" and "changed since the plan" in steps[0]["why"]
    assert Lock.refreshed >= 1


def test_revert_waits_out_a_busy_server(fake, tmp_path):
    from gwt_apply import revert
    _note(fake, "n1", "old text")
    pre = {("Note", "n1"): json.loads(json.dumps(fake.store["notes"]["n1"]))}
    log = str(tmp_path / "run.jsonl")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, log_path=log, session=fake)
    client.login()
    Applier(client, retries=1, retry_wait=0).run([{"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
                                                   "set": {"text": "new text"}, "expect": "old text"}])
    client = _live_client(fake)
    steps = revert.plan(revert.read_log(log), pre, client.get_live)
    fake.busy = 2  # "database is locked" twice
    assert revert.execute(client, steps, pre, retries=3, retry_wait=0) == []
    assert fake.store["notes"]["n1"]["text"]["string"] == "old text"


def test_revert_refuses_a_pre_copy_that_is_not_from_before_the_run(fake, tmp_path, env, capsys):
    import gzip
    fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown"})
    good = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", good]) == 0
    log = _apply_list(tmp_path, [
        {"op": "update_family", "key": "f", "ruling": R, "family": "F0001", "set": {"type": "Married"}},
        {"op": "add_note", "key": "n", "ruling": R, "text": "made by the run", "attach": [{"family": "F0001"}]},
    ], "run")
    late = str(tmp_path / "late.json.gz")
    assert main(["--save-snapshot", late]) == 0
    with gzip.open(good, "rt") as fh:
        snap = json.load(fh)
    other = str(tmp_path / "other.json.gz")
    with gzip.open(other, "wt") as fh:
        json.dump(dict(snap, tree="another-tree"), fh)
    future = str(tmp_path / "future.json.gz")
    with gzip.open(future, "wt") as fh:
        json.dump(dict(snap, taken="2999-01-01T00:00:00+00:00"), fh)
    before = fake.writes()
    for i, (bad, why) in enumerate(((late, "the run made"), (other, "another-tree"), (future, "after the run's first write"))):
        capsys.readouterr()
        assert _undo(log, bad, "--apply", "--log", str(tmp_path / f"undo{i}.jsonl")) == 2, bad
        assert why in capsys.readouterr().err
        lines = _lines(next(tmp_path.glob(f"undo{i}.2*.jsonl")))
        assert [(e["event"], e.get("reason")) for e in lines if e.get("event")] == [
            ("start", None), ("refused", "pre"), ("end", None)]
        assert fake.writes() == before  # nothing written, not even the lock
    assert fake.store["families"]["fam"]["type"] == "Married"
    assert _undo(log, good, "--apply") == 0
    assert fake.store["families"]["fam"]["type"] == "Unknown" and fake.store["notes"] == {}


def test_revert_exits_1_when_something_changed_since_and_honours_log(fake, tmp_path, env, capsys):
    fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown"})
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [{"op": "update_family", "key": "f", "ruling": R, "family": "F0001",
                                  "set": {"type": "Married"}}], "run")
    fake.store["families"]["fam"]["type"] = "Civil Union"  # someone settles it by hand after the run
    capsys.readouterr()
    assert _undo(log, pre, "--apply", "--log", str(tmp_path / "undo.jsonl")) == 1
    out = capsys.readouterr().out
    assert "1 changed since the run and left alone" in out
    assert fake.store["families"]["fam"]["type"] == "Civil Union"
    assert list(tmp_path.glob("undo.2*.jsonl"))  # next to the run it undoes, not in the working directory


def test_update_child_ref_conflict_writes_nothing(fake):
    kid = fake.add("people", {"handle": "kid", "gender": 1, "primary_name": {"first_name": "Sam", "surname_list": [{"surname": "Example", "primary": True}]}})
    fam = fake.add("families", {"handle": "fam", "mother_handle": "anna"})
    assert run(fake, [{"op": "link_child", "key": "l", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"]}])[0].status == "done"
    puts = len(fake.writes())
    res = run(fake, [{"op": "update_child_ref", "key": "c", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"],
                      "set": {"mrel": "Adopted"}, "confirm_probable": "the 1890 baptism names both parents"}])
    assert res[0].status == "conflict"
    assert fake.store["families"]["fam"]["child_ref_list"][0]["mrel"] == "Birth"
    assert len(fake.writes()) == puts


@pytest.mark.parametrize("dry_run", [True, False])
def test_update_child_ref_confirms_a_link_made_earlier_in_the_same_list(fake, dry_run):
    kid = fake.add("people", {"handle": "kid", "gender": 1, "primary_name": {"first_name": "Tom", "surname_list": [{"surname": "Example", "primary": True}]}})
    fam = fake.add("families", {"handle": "fam", "mother_handle": "anna"})
    ops = [{"op": "link_child", "key": "l", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"],
            "probable": True, "probable_reason": "same names in the same parish"},
           {"op": "update_child_ref", "key": "c", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"],
            "confirm_probable": "the 1890 baptism names both parents"}]
    res = run(fake, ops, dry_run=dry_run)
    assert [r.status for r in res] == ["done", "done"], [r.actions for r in res]
    if not dry_run:
        ref = fake.store["families"]["fam"]["child_ref_list"][0]
        assert fake.store["notes"][ref["note_list"][0]]["text"]["string"].startswith("[confirmed] the 1890 baptism")


def test_revert_never_restores_a_copy_older_than_what_the_run_read(fake, tmp_path, env, capsys):
    _note(fake, "n1", "Father read as Denis (?)")
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    fake.store["notes"]["n1"]["text"]["string"] = "Father read as Denis, miller"  # an edit between the copy and the run
    fake.store["notes"]["n1"]["change"] = fake.tick()
    log = _apply_list(tmp_path, [{"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
                                  "set": {"text": "Father read as Rene, miller"}, "expect": "Father read as Denis, miller"}], "run")
    assert _undo(log, pre, "--apply") == 1
    assert "older than what the run read" in capsys.readouterr().out
    assert fake.store["notes"]["n1"]["text"]["string"] == "Father read as Rene, miller"  # not back to the older copy


def _links(client):
    return lambda c, h: (client.get_live(c, h, backlinks=True) or {}).get("backlinks")


def _run_a_note_on_a_family(fake, tmp_path):
    fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown"})
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [{"op": "add_note", "key": "a-note", "ruling": R, "text": "Note from list A",
                                  "attach": [{"family": "F0001"}]}], "list-a")
    return log, pre, stable_handle("a-note")


def test_revert_restores_when_the_live_object_holds_an_earlier_write_of_the_run(fake, tmp_path):
    from gwt_apply import revert
    _note(fake, "n1", "old text")
    pre = {("Note", "n1"): json.loads(json.dumps(fake.store["notes"]["n1"]))}
    first = {"_class": "Note", "handle": "n1", "type": "Research", "format": 0,
             "text": {"_class": "StyledText", "string": "first text", "tags": []}}
    fake.store["notes"]["n1"]["text"]["string"] = "first text"  # the second write never reached the server
    log = tmp_path / "run.jsonl"
    log.write_text("".join(json.dumps(e) + "\n" for e in (
        {"ts": "2026-01-01T10:00:00+00:00", "dry_run": False, "method": "PUT", "path": "/notes/n1", "status": 200,
         "body": first},
        {"ts": "2026-01-01T10:00:01+00:00", "dry_run": False, "method": "PUT", "path": "/notes/n1", "status": None,
         "body": dict(first, text={"_class": "StyledText", "string": "second text", "tags": []})})))
    client = _live_client(fake)
    steps = revert.plan(revert.read_log(str(log)), pre, client.get_live)
    assert [s["action"] for s in steps] == ["restore"]
    assert revert.execute(client, steps, pre, retry_wait=0) == []
    assert fake.store["notes"]["n1"]["text"]["string"] == "old text"


def test_revert_plan_already_shows_a_delete_kept_for_a_referrer(fake, tmp_path, env, capsys):
    log, pre, note = _run_a_note_on_a_family(fake, tmp_path)
    fake.add("sources", {"handle": "src", "title": "A later source", "note_list": [note]})
    capsys.readouterr()
    before = fake.writes()
    assert _undo(log, pre) == 0
    out = capsys.readouterr().out
    assert f"[skip] Note {note}: still referenced by Source src" in out
    assert fake.writes() == before


def test_revert_keeps_an_object_something_points_at_since_the_plan(fake, tmp_path, env):
    from gwt_apply import revert
    log, pre, note = _run_a_note_on_a_family(fake, tmp_path)
    client = _live_client(fake)
    snap = revert.load_pre(pre)
    steps = revert.plan(revert.read_log(log), snap, client.get_live, _links(client))
    assert sorted(s["action"] for s in steps) == ["delete", "restore"]
    fake.add("sources", {"handle": "src", "title": "A later source", "note_list": [note]})  # between plan and write
    assert revert.execute(client, steps, snap, retry_wait=0) == []
    assert note in fake.store["notes"]
    kept = next(s for s in steps if s["handle"] == note)
    assert kept["action"] == "skip" and "still referenced by Source src" in kept["why"]


def test_revert_keeps_a_made_object_edited_since_the_plan(fake, tmp_path, env):
    from gwt_apply import revert
    log, pre, note = _run_a_note_on_a_family(fake, tmp_path)
    client = _live_client(fake)
    snap = revert.load_pre(pre)
    steps = revert.plan(revert.read_log(log), snap, client.get_live, _links(client))
    fake.store["notes"][note]["text"]["string"] = "Note from list A, corrected by hand"
    assert revert.execute(client, steps, snap, retry_wait=0) == []
    assert fake.store["notes"][note]["text"]["string"] == "Note from list A, corrected by hand"
    kept = next(s for s in steps if s["handle"] == note)
    assert kept["action"] == "skip" and kept["changed"]


def test_revert_restore_whose_answer_is_lost_reads_as_done(fake, tmp_path):
    from gwt_apply import revert
    _note(fake, "n1", "old text")
    pre = {("Note", "n1"): json.loads(json.dumps(fake.store["notes"]["n1"]))}
    log = str(tmp_path / "run.jsonl")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, log_path=log, session=fake)
    client.login()
    Applier(client, retries=1, retry_wait=0).run([{"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
                                                   "set": {"text": "new text"}, "expect": "old text"}])
    client = _live_client(fake)
    steps = revert.plan(revert.read_log(log), pre, client.get_live)
    fake.drop_after = ("PUT", "/api/notes/")  # the restore lands, its answer does not
    assert revert.execute(client, steps, pre, retries=3, retry_wait=0) == []
    assert fake.store["notes"]["n1"]["text"]["string"] == "old text"
    assert steps[0]["action"] == "restore" and not steps[0].get("changed")


def test_revert_reports_a_restore_that_does_not_read_back(fake, tmp_path, monkeypatch):
    from gwt_apply import revert
    _note(fake, "n1", "old text")
    pre = {("Note", "n1"): json.loads(json.dumps(fake.store["notes"]["n1"]))}
    fake.store["notes"]["n1"]["text"]["string"] = "new text"
    log = tmp_path / "run.jsonl"
    log.write_text(json.dumps({"ts": "2026-01-01T10:00:00+00:00", "dry_run": False, "method": "PUT", "path": "/notes/n1",
                               "status": 200, "body": json.loads(json.dumps(fake.store["notes"]["n1"]))}) + "\n")
    client = _live_client(fake)
    steps = revert.plan(revert.read_log(str(log)), pre, client.get_live)
    monkeypatch.setattr(client, "update", lambda obj: None)  # the server says 200 and keeps nothing
    assert revert.execute(client, steps, pre, retry_wait=0) == ["Note n1 does not read back as before the run"]


def test_revert_never_deletes_what_the_server_gives_no_backlinks_for(fake, tmp_path, env, monkeypatch):
    from gwt_apply import revert
    log, pre, note = _run_a_note_on_a_family(fake, tmp_path)
    client = _live_client(fake)
    snap = revert.load_pre(pre)
    steps = revert.plan(revert.read_log(log), snap, client.get_live)  # planned without asking for backlinks
    live = client.get_live
    monkeypatch.setattr(client, "get_live", lambda c, h, backlinks=False: (
        o if (o := live(c, h)) is None else {k: v for k, v in o.items() if k != "backlinks"}))
    assert revert.execute(client, steps, snap, retry_wait=0) == []
    assert note in fake.store["notes"]
    assert "did not say what points at it" in next(s for s in steps if s["handle"] == note)["why"]


def test_update_child_ref_conflicts_when_the_probable_note_moved_on(fake):
    kid = fake.add("people", {"handle": "kid", "gender": 1, "primary_name": {"first_name": "Tom", "surname_list": [{"surname": "Example", "primary": True}]}})
    fam = fake.add("families", {"handle": "fam", "mother_handle": "anna"})
    assert run(fake, [{"op": "link_child", "key": "l", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"],
                       "probable": True, "probable_reason": "same names in the same parish"}])[0].status == "done"
    puts = len(fake.writes())
    res = run(fake, [{"op": "update_child_ref", "key": "c", "ruling": R, "family": fam["gramps_id"], "child": kid["gramps_id"],
                      "set": {"mrel": "Adopted"}, "confirm_probable": "the 1890 baptism names both parents",
                      "expect": "[probable] an older reason"}])
    assert res[0].status == "conflict"
    assert fake.store["families"]["fam"]["child_ref_list"][0]["mrel"] == "Birth"
    assert len(fake.writes()) == puts


def test_revert_plan_only_cannot_write_and_logs_as_a_dry_run(fake, tmp_path, env):
    log, pre, _ = _run_a_note_on_a_family(fake, tmp_path)
    before = fake.writes()
    assert _undo(log, pre, "--log", str(tmp_path / "plan.jsonl")) == 0
    assert fake.writes() == before
    lines = [json.loads(x) for p in tmp_path.glob("plan.2*.jsonl") for x in p.read_text().splitlines() if x]
    assert lines and all(e["dry_run"] for e in lines)


def test_update_citation_page_must_be_a_text():
    op = {"op": "update_citation", "key": "c", "ruling": R, "citation": "C0001", "set": {"page": 12}, "expect": "folio 12"}
    assert any("page is a non-empty text" in e for e in validate([op]))


def test_detach_refuses_a_media_reference_that_carries_its_own_data(fake):
    fake.add("media", {"handle": "m1", "path": "scan.jpg", "mime": "image/jpeg", "desc": "a scan"})
    mid = fake.store["media"]["m1"]["gramps_id"]
    fake.store["people"]["anna"]["media_list"] = [{"_class": "MediaRef", "ref": "m1", "rect": [10, 10, 60, 60],
                                                  "note_list": [], "citation_list": [], "attribute_list": []}]
    puts = len(fake.writes())
    res = run(fake, [{"op": "detach", "key": "d", "ruling": R, "target": {"person": "I0001"}, "object": {"media": mid}}])
    assert res[0].status == "conflict"
    assert len(fake.store["people"]["anna"]["media_list"]) == 1 and len(fake.writes()) == puts
    fake.store["people"]["anna"]["media_list"][0]["rect"] = []  # a plain reference goes
    res = run(fake, [{"op": "detach", "key": "d2", "ruling": R, "target": {"person": "I0001"}, "object": {"media": mid}}])
    assert res[0].status == "done" and fake.store["people"]["anna"]["media_list"] == []


def test_revert_deletes_a_note_the_run_made_and_then_corrected(fake, tmp_path, env):
    fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown"})
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [
        {"op": "add_note", "key": "n", "ruling": R, "text": "first draft", "attach": [{"family": "F0001"}]},
        {"op": "update_note", "key": "u", "ruling": R, "note": "key:n", "set": {"text": "second draft"}, "expect": "first draft"},
    ], "run")
    assert fake.store["notes"][stable_handle("n")]["text"]["string"] == "second draft"
    assert _undo(log, pre, "--apply") == 0
    assert fake.store["notes"] == {} and fake.store["families"]["fam"]["note_list"] == []


# ---- honest status: a write whose answer was lost, and inputs that would crash mid-run


def test_update_note_whose_answer_was_lost_reports_done(fake):
    _note(fake, "n1", "Father read as Denis (?)")
    fake.drop_after = ("PUT", "/api/notes/")  # the server writes, the answer never arrives
    op = {"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
          "set": {"text": "Father read as Rene (?)"}, "expect": "Father read as Denis (?)"}
    res = run(fake, [op])
    assert res[0].status == "done", res[0].actions
    assert any(a.startswith("answer lost on try 1: PUT /notes/n1") for a in res[0].actions), res[0].actions
    assert fake.writes().count(("PUT", "/api/notes/n1")) == 1  # the retry read it back and wrote nothing
    assert run(fake, [op])[0].status == "skip"  # a rerun of the applied list writes nothing


def test_add_person_whose_answer_was_lost_reports_done(fake, env, tmp_path, capsys):
    op = {"op": "add_person", "key": "p-tom", "ruling": R, "first_name": "Tom", "surname": "Sample"}
    changes = tmp_path / "changes.jsonl"
    changes.write_text(json.dumps(op))
    fake.drop_after = ("POST", "/api/objects/", 1)  # after the lock note: the person is made, the answer is lost
    assert main([str(changes), "--apply", "--retry-wait", "0"]) == 0
    out = capsys.readouterr().out
    assert "[done] p-tom" in out and "answer lost on try 1: POST /objects/" in out, out
    assert "1 done (answer lost: 1), 0 skip" in out, out
    assert list(fake.store["people"]).count(stable_handle("p-tom")) == 1
    writes = len(fake.writes())
    assert main([str(changes), "--apply", "--retry-wait", "0"]) == 0
    assert "0 done, 1 skip" in capsys.readouterr().out
    assert [w for w in fake.writes()[writes:] if "/objects/" in w[1] or "/people/" in w[1]] == [
        ("POST", "/api/objects/")]  # only the lock note: no write for the person


@pytest.mark.parametrize("op, says", [
    ({"op": "add_person", "first_name": "Tom", "surname": "Sample", "attach": [{"person": "I1"}]}, "unknown fields ['attach']"),
    ({"op": "add_citation", "source": "S1", "page": "p. 1", "attach": [{"person": "I1"}], "confidence": "high"}, "confidence is a whole number 0-4"),
    ({"op": "add_citation", "source": "S1", "page": "p. 1", "attach": [{"person": "I1"}], "confidence": 9}, "confidence is a whole number 0-4"),
    ({"op": "add_event", "person": "I1", "type": "  "}, "type is a non-empty text"),
    ({"op": "add_event", "person": "I1", "type": "Birth", "date": "1890-02-31"}, "impossible date '1890-02-31'"),
    ({"op": "add_person", "first_name": 5, "surname": "Sample"}, "first_name is a non-empty text"),
    ({"op": "add_family", "mother": "I1", "children": "I2"}, "children is a list of"),
    ({"op": "add_note", "text": ["a"], "attach": [{"person": "I1"}]}, "text is a non-empty text"),
    ({"op": "add_person", "first_name": "Tom", "surname": "Sample", "tag": ["ok", 3]}, "tag is a non-empty name"),
    ({"op": "add_citation", "source": "S1", "page": "p. 1", "attach": [{"person": "I1"}], "confidence": True}, "confidence is a whole number 0-4"),
    ({"op": "add_person", "first_name": "Tom", "surname": "Sample", "gender": ["M"]}, "gender is one of"),
    ({"op": "update_person", "person": "I1", "set": {"gender": ["M"]}}, "gender is one of"),
    ({"op": "dedupe_list", "target": {"person": "I1"}, "list": ["note_list"]}, "list is one of"),
    ({"op": "update_event", "event": "E1", "set": {"place": 5}}, "5 is neither key:<key> nor a Gramps ID"),
    ({"op": "merge_person", "winner": "I1", "loser": "I2", "use_loser": [["birth"]]}, "unhashable type"),  # a TypeError
])
def test_validate_refuses_inputs_that_would_crash_mid_run(op, says):
    errors = validate([dict(op, key="k", ruling=R)])
    assert any(says in e for e in errors), errors


def test_validate_keeps_real_dates_and_allowed_empty_texts():
    assert validate([
        {"op": "add_event", "key": "a", "ruling": R, "person": "I1", "type": "Birth", "date": "1892-02-29"},
        {"op": "add_person", "key": "b", "ruling": R, "first_name": "Tom", "surname": ""},
        {"op": "add_citation", "key": "c", "ruling": R, "source": "S1", "page": "", "attach": [{"person": "I1"}], "confidence": 0},
        {"op": "add_citation", "key": "d", "ruling": R, "source": "S1", "page": "p. 2", "attach": [{"person": "I1"}], "date": ""},
        {"op": "add_event", "key": "e", "ruling": R, "person": "I1", "type": "Death", "date": "", "description": ""},
    ]) == []
    assert any("description is a non-empty text" in e for e in validate(  # "" is none, spaces are a mistake
        [{"op": "add_event", "key": "a", "ruling": R, "person": "I1", "type": "Death", "description": "  "}]))
    assert any("impossible date" in e for e in validate(
        [{"op": "add_event", "key": "a", "ruling": R, "person": "I1", "type": "Birth", "date": "1900-02-29"}]))



def test_an_optional_text_left_blank_or_null_is_none_as_older_lists_write_it(fake, env, tmp_path):
    ops = [{"op": "add_source", "key": "s", "ruling": R, "title": "Register of Testville", "author": ""},
           {"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Residence", "date": None,
            "description": None}]
    assert validate(ops) == []
    assert [r.status for r in run(fake, ops)] == ["done", "done"]
    assert any("title is a non-empty text" in e for e in validate(  # a required text still may not be blank
        [{"op": "add_source", "key": "s", "ruling": R, "title": "  "}]))
    assert any("author is a non-empty text" in e for e in validate(  # nor may an optional one hold spaces
        [{"op": "add_source", "key": "s", "ruling": R, "title": "Register of Testville", "author": " "}]))

def test_a_list_that_would_crash_halfway_writes_nothing(fake, env, tmp_path):
    ops = [{"op": "add_note", "key": "n", "ruling": R, "text": "a note", "attach": [{"person": "I0001"}]},
           {"op": "add_citation", "key": "c", "ruling": R, "source": "S0001", "page": "p. 1",
            "attach": [{"person": "I0001"}], "confidence": "high"}]
    changes = tmp_path / "changes.jsonl"
    changes.write_text("".join(json.dumps(o) + "\n" for o in ops))
    assert main([str(changes), "--apply", "--retry-wait", "0"]) == 2
    assert fake.store["notes"] == {} and fake.writes() == []


def test_an_op_that_crashes_is_an_error_that_stops_the_run(fake):
    ops = [{"op": "add_note", "key": "n", "ruling": R, "text": "a note", "attach": [{"person": "I0001"}]},
           {"op": "add_citation", "key": "c", "ruling": R, "source": "S0001", "page": "p. 1",
            "attach": [{"person": "I0001"}], "confidence": "high"},  # what validate refuses, run without it
           {"op": "add_note", "key": "n2", "ruling": R, "text": "never reached", "attach": [{"person": "I0001"}]}]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done", "error"]
    assert res[1].actions[-1].startswith("error: ValueError"), res[1].actions


LOCKED = "sqlite3.OperationalError: database is locked"


def _script(fake, *steps):
    """Answer requests by a script. Each step (method, path prefix, what) is used once, in order; requests that do
    not match the next step go through. `what` is "lost" (done, then the connection drops), a Resp (done, then that
    answer) or a function of the fake (not done; its return value is the answer)."""
    steps, real = list(steps), fake.request

    def request(method, url, **kw):
        path = urlparse(url).path
        if steps and method == steps[0][0] and path.startswith(steps[0][1]):
            what = steps.pop(0)[2]
            if callable(what):
                fake.calls.append((method, path))
                return what(fake)
            real(method, url, **kw)
            if what == "lost":
                raise requests.ConnectionError("connection dropped after the server did the work")
            return what
        return real(method, url, **kw)

    fake.request = request


def _refused(fake):
    return Resp(500, LOCKED)


def _rename(fake):  # another writer changes the note, and this write is refused
    fake.store["notes"]["n1"]["text"]["string"] = "Father read as Remy (?)"
    return Resp(500, LOCKED)


def _crash(fake):
    raise RuntimeError("the client broke")


NOTE_OP = {"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
           "set": {"text": "Father read as Rene (?)"}, "expect": "Father read as Denis (?)"}


def _lost_lines(res):
    return [a for a in res.actions if a.startswith("answer lost")]


@pytest.mark.parametrize("answer", [Resp(500, LOCKED), Resp(200, LOCKED)])
def test_a_write_that_lands_and_answers_locked_is_done_with_the_lost_answer(fake, answer):
    _note(fake, "n1", "Father read as Denis (?)")
    _script(fake, ("PUT", "/api/notes/", answer))
    res = run(fake, [NOTE_OP])[0]
    assert res.status == "done" and res.answer_lost, res.actions
    assert _lost_lines(res) == ["answer lost on try 1: PUT /notes/n1; the re-read shows the change in place"], res.actions
    assert fake.store["notes"]["n1"]["text"]["string"] == "Father read as Rene (?)"


def test_each_lost_answer_is_named_once_with_its_own_try(fake):
    _note(fake, "n1", "Father read as Denis (?)")
    _script(fake, ("PUT", "/api/notes/", _refused), ("PUT", "/api/notes/", "lost"))
    res = run(fake, [NOTE_OP])[0]
    assert res.status == "done" and res.answer_lost, res.actions
    assert [a.split(";")[0] for a in _lost_lines(res)] == [
        "answer lost on try 1: PUT /notes/n1", "answer lost on try 2: PUT /notes/n1"], res.actions


def test_a_held_write_whose_answer_was_lost_is_not_the_answer_of_the_op_that_flushed_it(fake):
    fake.add("people", {"handle": "k0", "primary_name": {"first_name": "K0", "surname_list": [{"surname": "Kit"}]}})
    _script(fake, ("PUT", "/api/people/anna", "lost"),  # the held association write
            ("PUT", "/api/people/anna", _refused))  # set_attribute's own write, refused once
    ops = [{"op": "add_association", "key": "a", "ruling": R, "person": "I0001", "target": "I0002", "relation": "DNA"},
           {"op": "set_attribute", "key": "s", "ruling": R, "target": {"person": "I0001"}, "type": "Nickname", "value": "Nan"}]
    res = run(fake, ops)
    assert [r.status for r in res] == ["done", "done"], [r.actions for r in res]
    assert not res[1].answer_lost
    assert _lost_lines(res[1]) == [
        "answer lost on try 1: PUT /people/anna; the re-read did not find it, so this try wrote it"
    ], res[1].actions
    anna = fake.store["people"]["anna"]
    assert len(anna["person_ref_list"]) == 1 and len(anna["attribute_list"]) == 1


def test_an_op_that_gives_up_says_the_server_may_hold_each_lost_write(fake):
    _note(fake, "n1", "Father read as Denis (?)")
    fake.busy = 10
    res = run(fake, [NOTE_OP])[0]
    assert res.status == "error" and not res.answer_lost
    assert _lost_lines(res) == [f"answer lost on try {n}: PUT /notes/n1; the server may hold that write"
                                for n in (1, 2, 3)], res.actions
    assert res.actions[-1].endswith("(gave up after 3 tries)")


@pytest.mark.parametrize("second, status, last", [
    (None, "error", "error: update result differs from both preimage and intended object; no automatic retry"),
    (("GET", "/api/notes/", _crash), "error", "error: RuntimeError: the client broke"),
    (("PUT", "/api/notes/", lambda f: Resp(400, "bad request")), "error", "error: "),
])
def test_an_op_that_ends_in_conflict_or_error_says_the_server_may_hold_the_lost_write(fake, second, status, last):
    _note(fake, "n1", "Father read as Denis (?)")
    _script(fake, ("PUT", "/api/notes/", _rename if second is None else _refused), *([second] if second else []))
    res = run(fake, [NOTE_OP])[0]
    assert res.status == status, res.actions
    assert _lost_lines(res) == ["answer lost on try 1: PUT /notes/n1; the server may hold that write"], res.actions
    assert res.actions[-1].startswith(last), res.actions


# -- the connection: User-Agent, sync token, GWT_URL ---------------------------


def test_every_request_names_the_toolkit(fake, scan):
    run(fake, full_list(scan))
    assert len(fake.headers) == len(fake.calls) > 5
    for (method, path), headers in zip(fake.calls, fake.headers):
        ua = headers.get("User-Agent", "")
        assert ua.startswith("gramps-web-toolkit/"), (method, path, headers)
        assert "(gwt-apply; +https://github.com/GeiserX/gramps-web-toolkit)" in ua


def test_a_sync_token_logs_in_without_a_password(fake, tmp_path, env, monkeypatch, capsys):
    fake.sync_tokens["persistent-sync-token"] = "tree-test"
    for k in ("GWT_USERNAME", "GWT_PASSWORD"):
        monkeypatch.delenv(k)
    monkeypatch.setenv("GWT_TOKEN", "persistent-sync-token")
    assert main(["--save-snapshot", str(tmp_path / "s.json.gz")]) == 0, capsys.readouterr().err
    assert ("POST", "/api/token/sync/") in fake.calls and ("POST", "/api/token/") not in fake.calls
    sent = fake.headers[fake.calls.index(("POST", "/api/token/sync/"))]
    assert "Authorization" not in sent


def test_a_sync_token_is_exchanged_again_after_a_401(fake):
    fake.sync_tokens["persistent-sync-token"] = "tree-test"
    c = Client("https://gw.example", "", "", token="persistent-sync-token", tree="tree-test", dry_run=False,
               session=fake)
    op = {"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}
    c.login()
    fake.expire = 1  # the short-lived JWT runs out mid-run; no refresh token to fall back on
    res = Applier(c, retries=1, retry_wait=0).run([op])
    assert res[0].status == "done", res[0].actions
    assert fake.calls.count(("POST", "/api/token/sync/")) == 2


def test_a_sync_token_for_another_tree_is_refused(fake):
    fake.sync_tokens["persistent-sync-token"] = "another-tree"
    c = Client("https://gw.example", "", "", token="persistent-sync-token", tree="tree-test", session=fake)
    with pytest.raises(ApiError, match="expected"):
        c.login()


def test_a_trailing_api_in_the_url_is_dropped(fake):
    for url in ("https://gw.example/api", "https://gw.example/api/", "https://gw.example/"):
        fake.calls.clear()
        Client(url, "u", "pw", session=fake).login()
        assert fake.calls == [("POST", "/api/token/")], url


def test_a_url_without_a_scheme_is_a_settings_error(env, monkeypatch, capsys):
    monkeypatch.setenv("GWT_URL", "gw.example")
    assert main(["--save-snapshot", "never.json.gz"]) == 2
    err = capsys.readouterr().err
    assert "GWT_URL" in err and "http" in err and "snapshot:" not in err


# -- one test per row of apply/mutants.txt: each fails when its guard is mutated away --


def test_preflight_flags_a_namesake_who_shares_a_spouse(fake):
    from gwt_apply.dupes import preflight
    fake.add("people", {"handle": "bob", "gender": 1, "primary_name": {"first_name": "Bob", "surname_list": [{"surname": "Sample"}]}})  # I0002
    fake.add("families", {"handle": "fam", "father_handle": "bob", "mother_handle": "anna"})
    # no birth years and no parents on either side: only the shared husband ties the new Anna to I0001
    ops = [
        {"op": "add_person", "key": "p", "ruling": R, "first_name": "Anna", "surname": "Example Other"},
        {"op": "add_family", "key": "f", "ruling": R, "father": "I0002", "mother": "key:p"},
    ]
    problems = preflight(ops, Client("https://gw.example", "u", "pw", session=fake))
    assert len(problems) == 2 and "I0001" in problems[0] and "a spouse in common" in problems[0], problems
    assert "'f'" in problems[1] and "family F0001" in problems[1]  # and the couple is the tree's couple


def test_an_event_type_in_another_case_is_the_same_event(fake):
    ev = fake.add("events", {"handle": "bap", "type": "Baptism", "date": parse_date("1890-03-20")})
    fake.store["people"]["anna"]["event_ref_list"] = [{"ref": ev["handle"], "role": "Primary"}]
    res = run(fake, [{"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "baptism", "date": "1890-03-20"}])
    assert res[0].status == "skip", res[0].actions
    assert fake.writes() == []


def test_database_is_locked_is_retried_whatever_the_status(fake):
    fake.busy, fake.busy_status = 2, 400
    res = run(fake, [{"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}])
    assert res[0].status == "done", res[0].actions
    assert fake.store["people"]["anna"]["note_list"] == [stable_handle("n")]


def test_update_event_refuses_a_place_given_as_a_handle():
    errors = "\n".join(validate([{"op": "update_event", "key": "u", "ruling": R, "event": "E0001",
                                  "set": {"place": "0123b4e9269542049080d7a4c798"}}]))
    assert "is neither key:<key> nor a Gramps ID" in errors


def test_add_place_with_the_same_name_and_parent_but_another_type_is_a_new_place(fake):
    fake.add("places", {"handle": "town", "name": {"value": "Oakford"}, "place_type": "Town", "placeref_list": [{"ref": "plc1"}]})
    ops = [{"op": "add_place", "key": "pl", "ruling": R, "name": "Oakford", "type": "Parish", "enclosed_by": "P0001"}]
    res = run(fake, ops)
    assert res[0].status == "done", res[0].actions
    assert fake.store["places"][stable_handle("pl")]["place_type"] == "Parish"


def test_a_birth_where_the_person_is_only_a_witness_does_not_block_their_own(fake):
    ev = fake.add("events", {"handle": "other", "type": "Birth", "date": parse_date("1910-06-01")})
    fake.store["people"]["anna"]["event_ref_list"] = [{"ref": ev["handle"], "role": "Witness"}]
    res = run(fake, [{"op": "add_event", "key": "b", "ruling": R, "person": "I0001", "type": "Birth", "date": "1885"}])
    assert res[0].status == "done", res[0].actions
    assert fake.store["people"]["anna"]["birth_ref_index"] == 1


def test_merge_person_refuses_an_unknown_use_loser_vital():
    errors = "\n".join(validate([{"op": "merge_person", "key": "m", "ruling": R, "winner": "I0001", "loser": "I0002",
                                  "use_loser": ["marriage"]}]))
    assert "use_loser takes ['birth', 'death']" in errors


# -- reuse only what is the same: a new citation, event, note or source never folds into one that differs --

def _two_baptisms(fake):
    for h in ("bap-a", "bap-b"):
        fake.add("events", {"handle": h, "type": "Baptism", "date": parse_date("1890-03-16")})  # E0001, E0002
    return [{"event": "E0001"}], [{"event": "E0002"}]


def _weak_and_firm(a, b):
    page = "book 3, folio 12v"
    return [{"op": "add_citation", "key": "weak", "ruling": R, "source": "S0001", "page": page, "confidence": 1, "attach": a},
            {"op": "add_citation", "key": "firm", "ruling": R, "source": "S0001", "page": page, "confidence": 3, "attach": b}]


def test_two_citations_of_one_page_that_differ_are_a_validation_error(fake):
    a, b = _two_baptisms(fake)
    errors = "\n".join(validate(_weak_and_firm(a, b)))
    assert "op 2" in errors and "confidence" in errors and "own page" in errors, errors
    other_date = [dict(_weak_and_firm(a, b)[0], date="1890"), dict(_weak_and_firm(a, b)[0], key="w2", attach=b, date="1891")]
    assert "date" in "\n".join(validate(other_date))
    same = [_weak_and_firm(a, b)[0], dict(_weak_and_firm(a, b)[0], key="w2", attach=b)]
    assert validate(same) == []  # the same citation on two targets
    no_confidence = [_weak_and_firm(a, b)[0], {k: v for k, v in _weak_and_firm(a, b)[1].items() if k != "confidence"}]
    assert validate(no_confidence) == []  # sets nothing that differs: it reuses


def test_a_firm_citation_never_reuses_a_weak_one_of_the_same_page(fake):
    a, b = _two_baptisms(fake)
    weak, firm = _weak_and_firm(a, b)
    assert run(fake, [weak])[0].status == "done"
    res = run(fake, [firm])
    assert res[0].status == "conflict", res[0].actions
    assert "C0001" in res[0].actions[-1] and "confidence 1" in res[0].actions[-1] and "update_citation" in res[0].actions[-1]
    assert fake.store["events"]["bap-b"]["citation_list"] == []  # event B unchanged
    assert len(fake.store["citations"]) == 1


def test_an_identical_citation_is_reused_and_says_so(fake):
    a, b = _two_baptisms(fake)
    weak, _ = _weak_and_firm(a, b)
    run(fake, [weak])
    res = run(fake, [dict(weak, key="weak2", attach=b)])
    assert res[0].status == "done", res[0].actions
    assert any(x.startswith("reused C0001 (same ") for x in res[0].actions), res[0].actions
    assert fake.store["events"]["bap-b"]["citation_list"] == [stable_handle("weak")]
    again = run(fake, [dict(weak, key="weak2", attach=b)])
    assert again[0].status == "skip"  # a rerun of an applied list still skips


def test_a_second_undated_residence_with_another_place_is_not_skipped(fake):
    fake.add("places", {"handle": "plc2", "name": {"value": "Shelbyville"}})  # P0002
    ops = [{"op": "add_event", "key": "res1", "ruling": R, "person": "I0001", "type": "Residence", "place": "P0001"},
           {"op": "add_event", "key": "res2", "ruling": R, "person": "I0001", "type": "Residence", "place": "P0002"}]
    res = run(fake, ops)
    assert res[0].status == "done"
    assert res[1].status == "conflict", res[1].actions
    assert "place" in res[1].actions[-1] and "E0001" in res[1].actions[-1]
    assert len(fake.store["events"]) == 1
    # the same place again is the same residence: reused, and a rerun skips
    res = run(fake, [dict(ops[0], key="res3")])
    assert res[0].status == "skip" and any(x.startswith("reused E0001 (same ") for x in res[0].actions), res[0].actions
    assert run(fake, [ops[0]])[0].status == "skip"



def test_a_citation_of_the_same_page_with_another_date_is_not_reused(fake):
    a, b = _two_baptisms(fake)
    weak, _ = _weak_and_firm(a, b)
    assert run(fake, [dict(weak, date="1890-03-16")])[0].status == "done"
    res = run(fake, [dict(weak, key="w2", attach=b, date="1891")])
    assert res[0].status == "conflict", res[0].actions
    assert "C0001" in res[0].actions[-1] and "date 1890-03-16" in res[0].actions[-1], res[0].actions
    assert fake.store["events"]["bap-b"]["citation_list"] == []
    assert len(fake.store["citations"]) == 1


def test_a_second_undated_residence_with_another_description_is_not_skipped(fake):
    ops = [{"op": "add_event", "key": "r1", "ruling": R, "person": "I0001", "type": "Residence", "description": "farm"},
           {"op": "add_event", "key": "r2", "ruling": R, "person": "I0001", "type": "Residence", "description": "mill"}]
    res = run(fake, ops)
    assert res[0].status == "done"
    assert res[1].status == "conflict", res[1].actions
    assert "description 'farm'" in res[1].actions[-1] and "E0001" in res[1].actions[-1], res[1].actions
    assert len(fake.store["events"]) == 1

def test_a_note_of_another_type_with_the_same_text_is_not_reused(fake):
    ops = [{"op": "add_note", "key": "n1", "ruling": R, "type": "Research", "text": "Born in the mill house.",
            "attach": [{"person": "I0001"}]},
           {"op": "add_note", "key": "n2", "ruling": R, "type": "Transcript", "text": "Born in the mill house.",
            "attach": [{"person": "I0001"}]}]
    res = run(fake, ops)
    assert res[0].status == "done"
    assert res[1].status == "conflict", res[1].actions
    assert "type" in res[1].actions[-1] and "N0001" in res[1].actions[-1]
    assert len(fake.store["notes"]) == 1
    res = run(fake, [dict(ops[0], key="n3")])
    assert res[0].status == "skip" and any(x.startswith("reused N0001 (same ") for x in res[0].actions), res[0].actions


def test_a_source_with_the_same_title_but_another_author_is_not_reused(fake):
    fake.store["sources"]["src1"]["author"] = "Parish of Springfield"
    op = {"op": "add_source", "key": "s", "ruling": R, "title": "Parish register of Springfield, book 3"}
    res = run(fake, [dict(op, author="Diocese of Capital City")])
    assert res[0].status == "conflict", res[0].actions
    assert "author" in res[0].actions[-1] and "S0001" in res[0].actions[-1]
    assert len(fake.store["sources"]) == 1
    res = run(fake, [dict(op, author="Parish of Springfield")])
    assert res[0].status == "skip" and any(x.startswith("reused S0001 (same ") for x in res[0].actions), res[0].actions


def _couple(fake):
    """Bob Example x Anna Example as F0001."""
    fake.add("people", {"handle": "bob", "gender": 1, "primary_name": {"first_name": "Bob", "surname_list": [{"surname": "Example", "primary": True}]}})
    return fake.add("families", {"handle": "fam-ba", "father_handle": "bob", "mother_handle": "anna"})


def _readd_couple():
    return [
        {"op": "add_person", "key": "p-bob", "ruling": R, "first_name": "Bob", "surname": "Example", "gender": "M",
         "allow_namesake": True, "namesake_reason": "another parish", "namesake_of": ["I0002"]},
        {"op": "add_person", "key": "p-anna", "ruling": R, "first_name": "Anna", "surname": "Example", "gender": "F",
         "allow_namesake": True, "namesake_reason": "another parish", "namesake_of": ["I0001"]},
        {"op": "add_family", "key": "f-ba", "ruling": R, "father": "key:p-bob", "mother": "key:p-anna"},
    ]



def test_preflight_flags_a_couple_already_in_the_tree(fake):
    """Each person waived as a namesake, the pair together is still the tree's couple: flag it, write nothing."""
    from gwt_apply.dupes import preflight
    fam = _couple(fake)
    assert fam["gramps_id"] == "F0001"
    ops = _readd_couple()
    assert validate(ops) == []
    c = Client("https://gw.example", "u", "pw", session=fake)
    problems = preflight(ops, c)
    assert len(problems) == 1 and "'f-ba'" in problems[0] and "family F0001" in problems[0], problems
    assert "allow_namesake on key:p-bob, key:p-anna keeps the person apart, not the couple" in problems[0]
    assert fake.writes() == []
    # the tree couple's own two people: the apply reuses F0001, nothing to flag
    assert preflight([{"op": "add_family", "key": "f-same", "ruling": R, "father": "I0002", "mother": "I0001"}], c) == []
    # the waiver names the family it compared: the list goes in, and a rerun flags nothing
    ops[2].update(allow_new_couple=True, new_couple_reason="married in another parish thirty years later",
                  new_couple_of=["F0001"])
    assert validate(ops) == [] and preflight(ops, c) == []
    assert [r.status for r in run(fake, ops)] == ["done"] * 3
    assert len(fake.store["families"]) == 2
    # a fresh client: the old one caches the tree as it was before the apply
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []


def test_new_couple_waiver_is_validated():
    fam = {"op": "add_family", "key": "f", "ruling": R, "father": "I0002", "mother": "I0001"}
    def errors(**kw):
        return "\n".join(validate([dict(fam, **kw)]))
    assert errors() == ""
    assert "allow_new_couple needs new_couple_reason" in errors(allow_new_couple=True, new_couple_of=["F0001"])
    assert "allow_new_couple needs new_couple_reason" in errors(allow_new_couple=True, new_couple_reason="other")
    assert "allow_new_couple needs new_couple_reason" in errors(allow_new_couple=True, new_couple_reason=" ",
                                                                new_couple_of=["F0001"])
    assert "allow_new_couple is true or absent" in errors(allow_new_couple="yes", new_couple_reason="r",
                                                          new_couple_of=["F0001"])
    assert "go with allow_new_couple" in errors(new_couple_reason="r", new_couple_of=["F0001"])
    assert "neither key:<key> nor a Gramps ID" in errors(allow_new_couple=True, new_couple_reason="r",
                                                          new_couple_of=["a1b2c3handle!"])
    assert "both a father and a mother" in "\n".join(validate([{
        "op": "add_family", "key": "f", "ruling": R, "mother": "I0001",
        "allow_new_couple": True, "new_couple_reason": "r", "new_couple_of": ["F0001"]}]))
    assert errors(allow_new_couple=True, new_couple_reason="r", new_couple_of="F0001") == ""


def test_a_waiver_must_name_every_couple_compared(fake):
    from gwt_apply.dupes import preflight
    _couple(fake)  # F0001
    # a second Bob x Anna Example already in the tree, as F0002
    fake.add("people", {"handle": "bob2", "gender": 1, "primary_name": {"first_name": "bob", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("people", {"handle": "anna2", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Exámple", "primary": True}, {"surname": "Other", "primary": False}]}})
    fake.add("families", {"handle": "fam-ba2", "father_handle": "bob2", "mother_handle": "anna2"})
    ops = _readd_couple()
    ops[2].update(allow_new_couple=True, new_couple_reason="r", new_couple_of=["F0001"])
    c = Client("https://gw.example", "u", "pw", session=fake)
    problems = [p for p in preflight(ops, c) if "'f-ba'" in p]  # p-bob and p-anna are also namesakes of F0002's
    assert len(problems) == 1 and "family F0002" in problems[0], problems


def test_namesake_married_to_the_namesakes_spouse_is_flagged(fake):
    """A new Bob kept apart from the tree's Bob, then married to the tree Bob's own wife: the same couple."""
    from gwt_apply.dupes import preflight
    _couple(fake)
    ops = [_readd_couple()[0],
           {"op": "add_family", "key": "f-b", "ruling": R, "father": "key:p-bob", "mother": "I0001"}]
    c = Client("https://gw.example", "u", "pw", session=fake)
    problems = preflight(ops, c)
    assert len(problems) == 1 and "'f-b'" in problems[0] and "family F0001" in problems[0], problems
    assert "allow_namesake on key:p-bob" in problems[0]
    assert [r.status for r in run(fake, ops[:1])] == ["done"]  # the person alone goes in


def test_couple_in_the_list_twice_and_couples_that_only_share_given_names(fake):
    from gwt_apply.dupes import preflight
    _couple(fake)
    ops = [
        {"op": "add_person", "key": "p-tom", "ruling": R, "first_name": "Tom", "surname": "Sample"},
        {"op": "add_person", "key": "p-mary", "ruling": R, "first_name": "Mary", "surname": "Testing"},
        {"op": "add_family", "key": "f-1", "ruling": R, "father": "key:p-tom", "mother": "key:p-mary"},
        # a second Tom x Mary, kept apart as people, married again: the same couple
        {"op": "add_person", "key": "p-tom2", "ruling": R, "first_name": "Tom", "surname": "Sample",
         "allow_namesake": True, "namesake_reason": "another parish", "namesake_of": ["key:p-tom"]},
        {"op": "add_person", "key": "p-mary2", "ruling": R, "first_name": "Mary", "surname": "Testing",
         "allow_namesake": True, "namesake_reason": "another parish", "namesake_of": ["key:p-mary"]},
        {"op": "add_family", "key": "f-2", "ruling": R, "father": "key:p-tom2", "mother": "key:p-mary2", "type": "Married"},
        # Bob and Anna again, but of other families: no surname word in common with F0001's
        {"op": "add_person", "key": "p-bob-z", "ruling": R, "first_name": "Bob", "surname": "de Zed"},
        {"op": "add_person", "key": "p-anna-z", "ruling": R, "first_name": "Anna", "surname": "de la Why"},
        {"op": "add_family", "key": "f-3", "ruling": R, "father": "key:p-bob-z", "mother": "key:p-anna-z"},
        # and a third Bob and Anna whose only common surname word with f-3's is "de"
        {"op": "add_person", "key": "p-bob-w", "ruling": R, "first_name": "Bob", "surname": "de Why"},
        {"op": "add_person", "key": "p-anna-w", "ruling": R, "first_name": "Anna", "surname": "de Zed"},
        {"op": "add_family", "key": "f-4", "ruling": R, "father": "key:p-bob-w", "mother": "key:p-anna-w"},
    ]
    c = Client("https://gw.example", "u", "pw", session=fake)
    problems = preflight(ops, c)
    assert len(problems) == 1 and "'f-2'" in problems[0] and "family key:f-1" in problems[0], problems
    assert "made by another op" in problems[0]
    ops[5].update(allow_new_couple=True, new_couple_reason="a second marriage", new_couple_of="key:f-1")
    assert preflight(ops, c) == []


def test_a_rerun_does_not_flag_the_couple_the_list_made(fake):
    """A plain new couple, applied once: a rerun meets its own family in the tree and must leave it alone."""
    from gwt_apply.dupes import preflight
    ops = [
        {"op": "add_person", "key": "p-tom", "ruling": R, "first_name": "Tom", "surname": "Sample", "gender": "M"},
        {"op": "add_person", "key": "p-mary", "ruling": R, "first_name": "Mary", "surname": "Testing", "gender": "F"},
        {"op": "add_family", "key": "f-1", "ruling": R, "father": "key:p-tom", "mother": "key:p-mary"},
    ]
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
    assert [r.status for r in run(fake, ops)] == ["done"] * 3
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
    # someone then fixed the family in Gramps to a namesake Tom: the apply still skips the op by its key
    tom2 = fake.add("people", {"handle": "tom2", "gender": 1, "primary_name": {"first_name": "Tom", "surname_list": [{"surname": "Sample", "primary": True}]}})
    fake.store["families"][stable_handle("f-1")]["father_handle"] = "tom2"
    ops[0].update(allow_namesake=True, namesake_reason="another parish", namesake_of=[tom2["gramps_id"]])
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
    assert [r.status for r in run(fake, ops)] == ["skip"] * 3


def test_a_later_list_waives_a_couple_an_earlier_list_made_by_its_key(fake):
    """new_couple_of may name a family an earlier list made by that list's key:<key>, once it is in the tree."""
    from gwt_apply.dupes import preflight
    first = [
        {"op": "add_person", "key": "p-tom", "ruling": R, "first_name": "Tom", "surname": "Sample", "gender": "M"},
        {"op": "add_person", "key": "p-mary", "ruling": R, "first_name": "Mary", "surname": "Testing", "gender": "F"},
        {"op": "add_family", "key": "f-1", "ruling": R, "father": "key:p-tom", "mother": "key:p-mary"},
    ]
    assert [r.status for r in run(fake, first)] == ["done"] * 3
    later = [
        {"op": "add_person", "key": "p-tom2", "ruling": R, "first_name": "Tom", "surname": "Sample", "gender": "M",
         "allow_namesake": True, "namesake_reason": "another parish", "namesake_of": ["key:p-tom"]},
        {"op": "add_person", "key": "p-mary2", "ruling": R, "first_name": "Mary", "surname": "Testing", "gender": "F",
         "allow_namesake": True, "namesake_reason": "another parish", "namesake_of": ["key:p-mary"]},
        {"op": "add_family", "key": "f-2", "ruling": R, "father": "key:p-tom2", "mother": "key:p-mary2"},
    ]
    problems = preflight(later, Client("https://gw.example", "u", "pw", session=fake))
    assert len(problems) == 1 and "'f-2'" in problems[0], problems
    later[2].update(allow_new_couple=True, new_couple_reason="married in another parish", new_couple_of=["key:f-1"])
    assert validate(later) == []
    assert preflight(later, Client("https://gw.example", "u", "pw", session=fake)) == []


def test_couple_pass_rules(fake):
    """Both spouses must match, either way round; a list of only add_family ops is still compared."""
    from gwt_apply.dupes import preflight
    _couple(fake)  # Bob Example (I0002) x Anna Example (I0001) as F0001

    def check(ops):
        return preflight(ops, Client("https://gw.example", "u", "pw", session=fake))
    # a second marriage: Bob matches, the new wife does not
    assert check([
        {"op": "add_person", "key": "p-clara", "ruling": R, "first_name": "Clara", "surname": "Other"},
        {"op": "add_family", "key": "f-2", "ruling": R, "father": "I0002", "mother": "key:p-clara"},
    ]) == []
    # the same couple written the other way round
    ops = _readd_couple()
    ops[2].update(father="key:p-anna", mother="key:p-bob")
    problems = check(ops)
    assert len(problems) == 1 and "'f-ba'" in problems[0] and "family F0001" in problems[0], problems
    # no add_person at all: a second Bob x Anna Example in the tree, married again by Gramps IDs
    bob2 = fake.add("people", {"handle": "bob2", "gender": 1, "primary_name": {"first_name": "Bob", "surname_list": [{"surname": "Example", "primary": True}]}})
    anna2 = fake.add("people", {"handle": "anna2", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    problems = check([{"op": "add_family", "key": "f-x", "ruling": R, "father": bob2["gramps_id"], "mother": anna2["gramps_id"]}])
    assert len(problems) == 1 and "'f-x'" in problems[0] and "family F0001" in problems[0], problems
    # a parent nobody can find is left to the apply, not a crash
    assert check([{"op": "add_family", "key": "f-y", "ruling": R, "father": "I0999", "mother": "I0001"}]) == []


def test_couple_pass_skips_what_the_list_already_waived_and_blank_given_names(fake):
    from gwt_apply.dupes import preflight
    c = Client("https://gw.example", "u", "pw", session=fake)
    # the earlier op names the later one as a different couple: the later one needs no waiver of its own
    ops = [
        {"op": "add_person", "key": "p-tom", "ruling": R, "first_name": "Tom", "surname": "Sample"},
        {"op": "add_person", "key": "p-mary", "ruling": R, "first_name": "Mary", "surname": "Testing"},
        {"op": "add_family", "key": "f-1", "ruling": R, "father": "key:p-tom", "mother": "key:p-mary",
         "allow_new_couple": True, "new_couple_reason": "a second marriage", "new_couple_of": ["key:f-2"]},
        {"op": "add_person", "key": "p-tom2", "ruling": R, "first_name": "Tom", "surname": "Sample",
         "allow_namesake": True, "namesake_reason": "another parish", "namesake_of": ["key:p-tom"]},
        {"op": "add_family", "key": "f-2", "ruling": R, "father": "key:p-tom2", "mother": "key:p-mary"},
    ]
    assert validate(ops) == [] and preflight(ops, c) == []
    # resumed after a partial run: f-1 is now a tree family, and its waiver still covers f-2
    assert [r.status for r in run(fake, ops[:3])] == ["done", "done", "done"]
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
    # people with no given name match nobody, so their couples are never the same
    blank = []
    for h in ("x1", "y1", "x2", "y2"):
        blank.append(fake.add("people", {"handle": h, "gender": 1 if h[0] == "x" else 0, "primary_name": {"first_name": "", "surname_list": [{"surname": "Blank", "primary": True}]}}))
    fake.add("families", {"handle": "fam-xy", "father_handle": "x1", "mother_handle": "y1"})
    assert preflight([{"op": "add_family", "key": "f-b", "ruling": R, "father": blank[2]["gramps_id"],
                       "mother": blank[3]["gramps_id"]}], Client("https://gw.example", "u", "pw", session=fake)) == []


def test_a_family_of_parents_who_already_have_one_is_reused_not_flagged(fake):
    """Parents who already have a family together get it back from the apply, whatever namesake couples exist."""
    from gwt_apply.dupes import preflight
    _couple(fake)  # Bob Example (I0002) x Anna Example (I0001) as F0001
    # a namesake couple in the tree, as F0002
    fake.add("people", {"handle": "bob2", "gender": 1, "primary_name": {"first_name": "Bob", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("people", {"handle": "anna2", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("families", {"handle": "fam-ba2", "father_handle": "bob2", "mother_handle": "anna2"})
    ops = [{"op": "add_person", "key": "kid", "ruling": R, "first_name": "Carl", "surname": "Example"},
           {"op": "add_family", "key": "f", "ruling": R, "father": "I0002", "mother": "I0001", "children": ["key:kid"]}]
    assert validate(ops) == []
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
    assert [r.status for r in run(fake, ops)] == ["done", "done"]
    assert len(fake.store["families"]) == 2
    # the same parents written the other way round are not that family: the apply would make a second one
    swapped = [{"op": "add_family", "key": "f-sw", "ruling": R, "father": "I0001", "mother": "I0002"}]
    problems = preflight(swapped, Client("https://gw.example", "u", "pw", session=fake))
    assert any("family F0001" in p for p in problems), problems


def test_two_ops_with_the_same_parents_make_one_family(fake):
    """The second add_family of the same two parents gets the first one's family: nothing to waive."""
    from gwt_apply.dupes import preflight
    ops = [
        {"op": "add_person", "key": "p-x", "ruling": R, "first_name": "Tom", "surname": "Sample", "gender": "M"},
        {"op": "add_person", "key": "p-y", "ruling": R, "first_name": "Mary", "surname": "Testing", "gender": "F"},
        {"op": "add_person", "key": "k1", "ruling": R, "first_name": "Ann", "surname": "Sample"},
        {"op": "add_person", "key": "k2", "ruling": R, "first_name": "Ned", "surname": "Sample"},
        {"op": "add_family", "key": "f1", "ruling": R, "father": "key:p-x", "mother": "key:p-y", "children": ["key:k1"]},
        {"op": "add_family", "key": "f2", "ruling": R, "father": "key:p-x", "mother": "key:p-y", "children": ["key:k2"]},
    ]
    assert validate(ops) == []
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
    assert [r.status for r in run(fake, ops)] == ["done"] * 6
    (fam,) = fake.store["families"].values()  # f1 only; f2 linked its child there
    assert [c["ref"] for c in fam["child_ref_list"]] == [stable_handle("k1"), stable_handle("k2")]
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []


def test_new_couple_of_must_be_a_list_or_a_text():
    fam = {"op": "add_family", "key": "f", "ruling": R, "father": "I0002", "mother": "I0001",
           "allow_new_couple": True, "new_couple_reason": "r"}
    for bad in (7, {"F0001": True}):
        assert "new_couple_of is a list of Gramps IDs or key:<key>" in "\n".join(validate([dict(fam, new_couple_of=bad)]))


def test_one_parent_family_reuses_the_partnerless_one(fake):
    """A mother-only family beside her family with no father is no duplicate: the apply reuses that family."""
    from gwt_apply.dupes import preflight
    fake.add("families", {"handle": "fam-a", "mother_handle": "anna"})  # F0001, no father
    ops = [{"op": "add_family", "key": "f-a2", "ruling": R, "mother": "I0001"}]
    c = Client("https://gw.example", "u", "pw", session=fake)
    assert preflight(ops, c) == []
    res = run(fake, ops)
    assert res[0].status == "skip" and "F0001" in res[0].actions[-1]
    assert len(fake.store["families"]) == 1


# ---- where the log goes and what it says


def _lines(path):
    return [json.loads(x) for x in open(path, encoding="utf-8").read().splitlines() if x]


def _changes(tmp_path, ops, name="changes.jsonl"):
    p = tmp_path / name
    p.write_text("".join(json.dumps(o) + "\n" for o in ops))
    return p


def test_a_dry_run_and_a_snapshot_leave_no_log_anywhere(fake, tmp_path, env, state_home, monkeypatch):
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    changes = _changes(tmp_path, [{"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}])
    assert main([str(changes)]) == 0
    assert main(["--save-snapshot", str(tmp_path / "s.json.gz")]) == 0
    with pytest.raises(SystemExit) as exc:
        main(["--save-snapshot", str(tmp_path / "s2.json.gz"), "--apply"])
    assert exc.value.code == 2
    assert not (tmp_path / "s2.json.gz").exists()
    assert list(cwd.iterdir()) == []
    assert not state_home.exists()


def test_a_revert_plan_leaves_no_log_and_a_revert_logs_its_counts(fake, tmp_path, env, state_home, monkeypatch, capsys):
    _note(fake, "n1", "old text")
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [{"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
                                  "set": {"text": "new text"}, "expect": "old text"}], "run")
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    capsys.readouterr()
    assert _undo(log, pre) == 0  # a plan
    first = capsys.readouterr().out.splitlines()[0]
    assert first.startswith("run 2") and "log none" in first, first
    assert list(cwd.iterdir()) == [] and not state_home.exists()
    assert _undo(log, pre, "--apply") == 0
    first = capsys.readouterr().out.splitlines()[0]
    logs = list((state_home / "gwt-apply" / "tree-test").glob("gwt-apply-revert-*.jsonl"))
    assert len(logs) == 1 and first.startswith("run 2") and str(logs[0]) in first, first
    assert list(cwd.iterdir()) == []
    lines = _lines(logs[0])
    assert lines[0]["event"] == "start" and lines[0]["list"] == log and lines[0]["pre"] == pre
    assert lines[-1]["event"] == "end" and lines[-1]["exit"] == 0
    assert lines[-1]["counts"] == {"undone": 1, "changed": 0, "manual": 0, "problems": 0}
    assert fake.store["notes"]["n1"]["text"]["string"] == "old text"


@pytest.mark.parametrize("tree, folder", [("..", "_"), (".", "_"), ("", "_"), ("a/b", "a_b"), ("tree-1", "tree-1")])
def test_the_log_folder_stays_inside_the_state_dir(tree, folder, state_home):
    from types import SimpleNamespace
    from gwt_apply.cli import _log_path
    got = _log_path(SimpleNamespace(log=None), "RUN", tree, prefix="gwt-apply", writes=True)
    assert got == str(state_home / "gwt-apply" / folder / "gwt-apply-RUN.jsonl")


def test_dry_merge_delete_and_upload_lines_are_planned_never_status(fake, tmp_path):
    log = tmp_path / "dry.jsonl"
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=True, session=fake,
                    log_path=str(log))
    client.login()
    client.merge("Event", "e1", "e2", {"x": 1})
    client.remove("Repository", "r2")
    assert client.upload_missing_file("m1", b"data", "image/jpeg") == "would upload"
    client.end_log(exit=0)
    writes = [e for e in _lines(log) if e.get("method") and not e["path"].startswith("/token/")]
    assert [(e["method"], e["path"]) for e in writes] == [
        ("POST", "/events/e1/merge/e2"), ("DELETE", "/repositories/r2"), ("PUT", "/media/m1/file?uploadmissing=1")]
    assert all(e.get("planned") is True and "status" not in e for e in writes), writes
    assert fake.writes() == []


def test_a_real_run_logs_under_the_state_dir_and_names_it_first(fake, tmp_path, env, state_home, monkeypatch, capsys):
    import hashlib
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    changes = _changes(tmp_path, [{"op": "add_person", "key": "p-tom", "ruling": R, "first_name": "Tom", "surname": "Sample"}])
    argv = [str(changes), "--apply", "--retry-wait", "0"]
    assert main(argv) == 0
    first = capsys.readouterr().out.splitlines()[0]
    logs = list((state_home / "gwt-apply" / "tree-test").glob("gwt-apply-*.jsonl"))
    assert len(logs) == 1 and str(logs[0]) in first, first
    assert list(cwd.iterdir()) == []
    lines = _lines(logs[0])
    start, end = lines[0], lines[-1]
    assert start["event"] == "start" and start["argv"] == argv and start["list"] == str(changes)
    assert start["list_sha256"] == hashlib.sha256(changes.read_bytes()).hexdigest()
    assert start["tree"] == "tree-test" and start["snapshot"] is None and start["run"] in first and start["version"]
    assert end["event"] == "end" and end["exit"] == 0 and end["not_run"] == 0
    assert end["counts"] == {"done": 1, "skip": 0, "conflict": 0, "error": 0}
    # the create's line names the Gramps ID the server gave the new person
    made = [e for e in lines if e.get("method") == "POST" and e.get("path") == "/objects/"
            and e["body"][0]["_class"] == "Person"]
    assert [e["gramps_id"] for e in made] == [fake.store["people"][stable_handle("p-tom")]["gramps_id"]]


def test_a_preflight_refusal_is_in_the_log(fake, tmp_path, env, state_home):
    changes = _changes(tmp_path, [
        {"op": "add_person", "key": "p2", "ruling": R, "first_name": "Rose", "surname": "Sample"},
        {"op": "add_person", "key": "p3", "ruling": R, "first_name": "rose", "surname": "Sámple"},
    ])
    log = tmp_path / "run.jsonl"
    assert main([str(changes), "--apply", "--log", str(log), "--retry-wait", "0"]) == 1
    lines = _lines(next(tmp_path.glob("run.2*.jsonl")))
    refused = [e for e in lines if e.get("event") == "refused"]
    assert len(refused) == 1 and refused[0]["reason"] == "preflight" and "'p3'" in refused[0]["problems"][0]
    assert lines[-1]["event"] == "end" and lines[-1]["exit"] == 1


def test_a_dry_run_logs_its_writes_as_planned_never_as_status_null(fake, tmp_path, env, scan):
    changes = _changes(tmp_path, full_list(scan))
    assert main([str(changes), "--log", str(tmp_path / "dry.jsonl")]) == 0
    lines = _lines(next(tmp_path.glob("dry.2*.jsonl")))
    writes = [e for e in lines if e.get("method") in ("POST", "PUT", "DELETE") and not e["path"].startswith("/token/")]
    assert writes and all(e.get("planned") is True and "status" not in e for e in writes), writes
    assert lines[0]["event"] == "start" and lines[-1]["event"] == "end" and lines[-1]["exit"] == 0


def test_a_big_put_logs_its_full_body_and_revert_restores_it(fake, tmp_path, env):
    old, new = "a" * 100_000, "b" * 100_000
    _note(fake, "n1", old)
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    op = {"op": "update_note", "key": "u", "ruling": R, "note": "N0001", "set": {"text": new}, "expect": old}
    assert main([str(_changes(tmp_path, [op], "dry.changes.jsonl")), "--log", str(tmp_path / "dry.jsonl")]) == 0
    planned = [e for e in _lines(next(tmp_path.glob("dry.2*.jsonl"))) if e.get("method") == "PUT"]
    assert len(planned) == 1 and planned[0]["body"]["text"]["string"] == new
    log = _apply_list(tmp_path, [op], "big")
    put = [e for e in _lines(log) if e.get("method") == "PUT"]
    assert len(put) == 1 and put[0]["body"]["text"]["string"] == new and len(json.dumps(put[0]["body"])) > 65536
    assert fake.store["notes"]["n1"]["text"]["string"] == new
    assert _undo(log, pre, "--apply") == 0
    assert fake.store["notes"]["n1"]["text"]["string"] == old


def test_a_big_put_edited_since_the_run_is_left_alone(fake, tmp_path, env):
    old, new = "a" * 100_000, "b" * 100_000
    _note(fake, "n1", old)
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [{"op": "update_note", "key": "u", "ruling": R, "note": "N0001",
                                  "set": {"text": new}, "expect": old}], "big")
    fake.store["notes"]["n1"]["text"]["string"] = new + " edited by hand"
    assert _undo(log, pre, "--apply") == 1
    assert fake.store["notes"]["n1"]["text"]["string"] == new + " edited by hand"


def test_a_big_put_with_nested_class_is_restored_by_revert(fake, tmp_path, env):
    # a big body is logged whole: the server fills defaults into the PersonRef, so a hash of the body could not match
    fake.add("people", {"handle": "k0", "primary_name": {"first_name": "K0", "surname_list": [{"surname": "Kit"}]}})
    fake.store["people"]["anna"].update(person_ref_list=[], attribute_list=[{"type": "Description", "value": "x" * 100_000}])
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [{"op": "add_association", "key": "a", "ruling": R, "person": "I0001",
                                  "target": "I0002", "relation": "DNA"}], "big")
    put = [e for e in _lines(log) if e.get("method") == "PUT"]
    assert len(put) == 1 and len(put[0]["body"]["person_ref_list"]) == 1 and len(json.dumps(put[0]["body"])) > 65536
    assert len(fake.store["people"]["anna"]["person_ref_list"]) == 1
    assert _undo(log, pre, "--apply") == 0
    assert fake.store["people"]["anna"]["person_ref_list"] == []


def _kill(fake):
    raise KeyboardInterrupt


@pytest.mark.parametrize("how, exc", [("crash", RuntimeError), ("kill", KeyboardInterrupt)])
def test_a_crash_or_a_kill_ends_the_log_with_the_error(fake, tmp_path, env, monkeypatch, how, exc):
    if how == "crash":
        monkeypatch.setattr("gwt_apply.cli.preflight", lambda ops, client: _crash(fake))
    else:
        _script(fake, ("POST", "/api/objects/", _kill))
    changes = _changes(tmp_path, [{"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}])
    with pytest.raises(exc):
        main([str(changes), "--apply", "--log", str(tmp_path / "run.jsonl"), "--retry-wait", "0"])
    end = _lines(next(tmp_path.glob("run.2*.jsonl")))[-1]
    assert end["event"] == "end" and end["exit"] is None, end
    assert end["error"].startswith(exc.__name__), end


def test_a_run_stopped_by_sigterm_ends_the_log_with_exit_1(fake, tmp_path, env, monkeypatch):
    import signal
    monkeypatch.setattr("gwt_apply.cli.preflight", lambda ops, client: signal.raise_signal(signal.SIGTERM))
    changes = _changes(tmp_path, [{"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}])
    with pytest.raises(SystemExit):
        main([str(changes), "--apply", "--log", str(tmp_path / "run.jsonl"), "--retry-wait", "0"])
    end = _lines(next(tmp_path.glob("run.2*.jsonl")))[-1]
    assert end["event"] == "end" and end["exit"] == 1, end
    from gwt_apply.lock import LOCK_HANDLE
    assert LOCK_HANDLE not in fake.store["notes"]  # the kill still released the lock


def test_a_login_into_another_tree_leaves_a_refused_line(fake, tmp_path, env, state_home, capsys):
    fake.tree = "tree-other"
    changes = _changes(tmp_path, [{"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}])
    assert main([str(changes), "--apply", "--retry-wait", "0"]) == 1
    assert "expected 'tree-test'" in capsys.readouterr().err
    logs = list((state_home / "gwt-apply" / "tree-test").glob("gwt-apply-*.jsonl"))
    assert len(logs) == 1
    events = [e.get("event") for e in _lines(logs[0]) if e.get("event")]
    assert events == ["start", "refused", "end"]
    assert fake.writes() == []


def test_a_missing_change_list_is_one_line_and_exit_2(tmp_path, capsys):
    assert main([str(tmp_path / "missing.jsonl")]) == 2
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "missing.jsonl" in err, err


def test_a_failed_login_prints_the_run_id_and_writes_no_log(fake, tmp_path, env, state_home, monkeypatch, capsys):
    monkeypatch.setenv("GWT_TOKEN", "a-revoked-token")  # the fake answers 403 to a token it does not know
    changes = _changes(tmp_path, [{"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}])
    assert main([str(changes), "--apply", "--retry-wait", "0"]) == 1
    out = capsys.readouterr()
    assert "run 2" in out.out and "login failed" in out.err, out
    assert not state_home.exists()


# -- --verify: prove a list landed -------------------------------------------


def _verify_list(tmp_path):
    p = tmp_path / "landed.jsonl"
    p.write_text("\n".join(json.dumps(op) for op in [
        {"op": "add_note", "key": "v-note", "ruling": R, "text": "Seen in the 1901 census.", "attach": [{"person": "I0001"}]},
        {"op": "add_citation", "key": "v-cit", "ruling": R, "source": "S0001", "page": "folio 7", "confidence": 3,
         "attach": [{"person": "I0001"}]},
        {"op": "update_citation", "key": "v-raise", "ruling": R, "citation": "C0001", "set": {"confidence": 3}},
    ]) + "\n")
    return p


def test_verify_exits_1_and_names_the_field_that_differs(fake, tmp_path, env, capsys):
    fake.add("citations", {"handle": "cit1", "source_handle": "src1", "page": "folio 2", "confidence": 2})  # C0001
    changes = _verify_list(tmp_path)
    assert main([str(changes), "--verify"]) == 1  # nothing applied yet: every op is missing or differs
    out = capsys.readouterr().out
    assert "missing: Note key v-note" in out and "missing: Citation key v-cit" in out
    assert "differs: Citation C0001 confidence 2 != 3" in out
    assert main([str(changes), "--apply"]) == 0
    capsys.readouterr()
    assert main([str(changes), "--verify"]) == 0  # an untouched applied list
    assert "3 of 3 op(s) in the tree" in capsys.readouterr().out
    before = len(fake.writes())
    fake.store["citations"]["cit1"]["confidence"] = 1  # someone lowered it after the apply
    assert main([str(changes)]) == 0  # a plain rerun is a dry run: its exit code proves nothing
    capsys.readouterr()
    report = tmp_path / "verify.json"
    assert main([str(changes), "--verify", "--json", str(report)]) == 1
    out = capsys.readouterr().out
    assert "[done] v-raise" in out and "differs: Citation C0001 confidence 1 != 3" in out
    assert fake.writes()[before:] == []  # never writes, never takes the lock
    assert json.loads(report.read_text()) == [
        {"key": "v-note", "op": "add_note", "status": "skip", "reason": ""},
        {"key": "v-cit", "op": "add_citation", "status": "skip", "reason": ""},
        {"key": "v-raise", "op": "update_citation", "status": "done", "reason": "differs: Citation C0001 confidence 1 != 3"},
    ]


def test_verify_refuses_apply(tmp_path, capsys):
    p = _verify_list(tmp_path)
    with pytest.raises(SystemExit):
        main([str(p), "--verify", "--apply"])
    assert "--verify is a dry run" in capsys.readouterr().err


def test_verify_follows_a_merged_away_person_to_its_winner(tmp_path, monkeypatch, capsys):
    import gwt_apply.client as clientmod
    fake = MergingFake()
    fake.add("people", {"handle": "anna", "gender": 0, "attribute_list": [],
                        "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("people", {"handle": "anna2", "gender": 0, "attribute_list": [],
                        "primary_name": {"first_name": "Ana", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("sources", {"handle": "src1", "title": "Parish register, book 3"})
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    first = tmp_path / "first.jsonl"
    first.write_text("\n".join(json.dumps(op) for op in [
        {"op": "add_note", "key": "m-note", "ruling": R, "text": "Godmother at a baptism.", "attach": [{"person": "I0002"}]},
        {"op": "add_citation", "key": "m-cit", "ruling": R, "source": "S0001", "page": "folio 9", "attach": [{"person": "I0002"}]},
    ]) + "\n")
    merge = tmp_path / "merge.jsonl"
    merge.write_text(json.dumps({"op": "merge_person", "key": "m-merge", "ruling": R, "winner": "I0001", "loser": "I0002"}) + "\n")
    assert main([str(first), "--apply"]) == 0
    assert main([str(merge), "--verify"]) == 1
    assert "missing: merge Person I0002 into I0001" in capsys.readouterr().out
    assert main([str(merge), "--apply"]) == 0
    assert "anna2" not in fake.store["people"]
    capsys.readouterr()
    assert main([str(merge), "--verify"]) == 0
    assert main([str(first), "--verify"]) == 0, capsys.readouterr()
    assert "I0002 was merged into I0001" in capsys.readouterr().out
    assert main([str(first)]) == 1  # the plain dry run still stops on the person that went away
    # the merge note on a second person too: no way to tell the winner, so --verify stops instead of picking one
    note = next(h for h, n in fake.store["notes"].items() if n["text"]["string"].startswith("Merged Person I0002 "))
    fake.add("people", {"handle": "anna3", "gramps_id": "I0003", "gender": 0, "note_list": [note],
                        "primary_name": {"first_name": "Annie", "surname_list": [{"surname": "Example", "primary": True}]}})
    capsys.readouterr()
    assert main([str(first), "--verify"]) == 1
    out = capsys.readouterr().out
    assert "[conflict] m-note" in out and "no Person with Gramps ID I0002" in out and "was merged into" not in out


def test_json_rows_for_a_conflict_and_the_ops_it_never_reached(fake, tmp_path, env, capsys):
    changes = _changes(tmp_path, [
        {"op": "add_note", "key": "j-a", "ruling": R, "text": "x", "attach": [{"person": "I0099"}]},
        {"op": "add_note", "key": "j-b", "ruling": R, "text": "y", "attach": [{"person": "I0001"}]},
    ])
    report = tmp_path / "run.json"
    assert main([str(changes), "--json", str(report)]) == 1
    assert json.loads(report.read_text()) == [
        {"key": "j-a", "op": "add_note", "status": "conflict", "reason": "conflict: no Person with Gramps ID I0099"},
        {"key": "j-b", "op": "add_note", "status": "not run", "reason": "not run: an earlier op stopped the list"},
    ]


def test_json_rows_when_the_preflight_refuses_the_list(fake, tmp_path, env, capsys):
    changes = _changes(tmp_path, [
        {"op": "add_person", "key": "d-1", "ruling": R, "first_name": "Rose", "surname": "Sample"},
        {"op": "add_person", "key": "d-2", "ruling": R, "first_name": "Rose", "surname": "Sample", "gender": "F"},
    ])
    report = tmp_path / "run.json"
    assert main([str(changes), "--json", str(report)]) == 1
    assert "likely duplicate" in capsys.readouterr().err
    assert json.loads(report.read_text()) == [
        {"key": k, "op": "add_person", "status": "not run", "reason": "not run: the list stopped on likely duplicates"}
        for k in ("d-1", "d-2")
    ]


def test_noop_skips_are_told_apart_from_a_rerun(fake, tmp_path, env, capsys):
    # a tag already on the place and a note type it already has are no-ops; the add_note made by this list's key,
    # run a second time, is a rerun and never a no-op
    fake.add("tags", {"handle": "tag-weak", "name": "Weak"})
    fake.store["places"]["plc1"]["tag_list"] = ["tag-weak"]
    note = fake.add("notes", {"handle": "n1", "type": "Research", "format": 0,
                              "text": {"_class": "StyledText", "string": "x", "tags": []}})
    ops = [{"op": "add_tag", "key": "t", "ruling": R, "target": {"place": "P0001"}, "name": "Weak"},
           {"op": "update_note", "key": "u", "ruling": R, "note": note["gramps_id"], "set": {"type": "Research"}},
           {"op": "add_note", "key": "n", "ruling": R, "text": "Maybe the same man.", "attach": [{"person": "I0001"}]}]
    res = run(fake, ops)
    assert [(r.status, r.noop) for r in res] == [("skip", True), ("skip", True), ("done", False)]
    res = run(fake, ops)
    assert [(r.status, r.noop) for r in res] == [("skip", True), ("skip", True), ("skip", False)]
    report = tmp_path / "run.json"
    assert main([str(_changes(tmp_path, ops)), "--json", str(report)]) == 0
    out = capsys.readouterr().out
    assert "3 skip, 0 conflict, 0 error" in out  # the summary line keeps its form
    assert "NOOP: 2 of 3 skip(s) found the tree already as the op asks (t add_tag, u update_note)" in out
    rows = json.loads(report.read_text())
    assert [r.get("noop", False) for r in rows] == [True, True, False]
    assert rows[0]["reason"] == "skip: Place P0001 already has the tag 'Weak'" and rows[2]["reason"] == ""


def test_json_needs_a_change_list(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main(["--save-snapshot", str(tmp_path / "s.json.gz"), "--json", str(tmp_path / "r.json")])
    assert "--json goes with a change list" in capsys.readouterr().err


def test_verify_reasons_of_a_retried_op_are_said_once(fake, monkeypatch):
    from gwt_apply.client import Retryable
    fake.add("citations", {"handle": "cit1", "source_handle": "src1", "page": "folio 2", "confidence": 2})  # C0001
    real, tries = Applier.update_citation, []

    def flaky(self, op):  # the first try finds the difference, then loses the server
        real(self, op)
        tries.append(1)
        if len(tries) == 1:
            raise Retryable("GET citations: HTTP 503", 503)

    monkeypatch.setattr(Applier, "update_citation", flaky)
    client = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=True, session=fake)
    client.login()
    res = Applier(client, retries=3, retry_wait=0, verify=True).run(
        [{"op": "update_citation", "key": "r", "ruling": R, "citation": "C0001", "set": {"confidence": 3}}])
    assert len(tries) == 2 and res[0].status == "done"
    assert res[0].reasons == ["differs: Citation C0001 confidence 2 != 3"]


# -- unlink_child: take a child out of a family linked by mistake ------------


def _linked_kid(fake, ref_notes=(), ref_cits=()):
    """Tom Example (I0002), child of Family F0001 (mother Anna), both sides of the link in place."""
    fake.add("people", {"handle": "kid", "gender": 1, "primary_name": {"first_name": "Tom", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("families", {"handle": "fam", "mother_handle": "anna", "type": "Unknown", "child_ref_list": [
        {"ref": "kid", "frel": "Birth", "mrel": "Birth", "note_list": list(ref_notes), "citation_list": list(ref_cits)}]})
    assert fake.store["people"]["kid"]["parent_family_list"] == ["fam"]


def _unlink(**extra):
    return {"op": "unlink_child", "key": "u-tom", "ruling": R, "family": "F0001", "child": "I0002",
            "reason": "the baptism names another mother", **extra}


def test_unlink_child_takes_both_sides_and_keeps_people_and_family(fake):
    _linked_kid(fake)
    res = run(fake, [_unlink()])
    assert res[0].status == "done", res[0].actions
    assert fake.store["families"]["fam"]["child_ref_list"] == [] and fake.store["families"]["fam"]["mother_handle"] == "anna"
    kid = fake.store["people"]["kid"]
    assert kid["parent_family_list"] == [] and len(fake.store["people"]) == 2
    (note,) = [fake.store["notes"][h] for h in kid["note_list"]]
    assert note["text"]["string"] == "[unlinked from Family F0001] the baptism names another mother"
    assert note["type"] == "Research"
    assert not any(a.startswith("warning") for a in res[0].actions)  # the family still has its mother
    writes = len(fake.writes())
    again = run(fake, [_unlink()])  # a rerun finds nothing to remove: a conflict, unless the list allows it
    assert again[0].status == "conflict" and "not a child of Family F0001" in again[0].actions[-1]
    again = run(fake, [dict(_unlink(), expect="absent")])
    assert again[0].status == "skip" and "not a child of Family F0001" in again[0].actions[-1]
    assert len(fake.writes()) == writes
    # linked again by mistake and taken out again under another key: the same note is reused, not repeated
    fake.store["families"]["fam"]["child_ref_list"] = [{"ref": "kid", "frel": "Birth", "mrel": "Birth"}]
    kid["parent_family_list"] = ["fam"]
    assert run(fake, [_unlink(key="u-tom-2")])[0].status == "done"
    assert len(fake.store["people"]["kid"]["note_list"]) == 1 and len(fake.store["notes"]) == 1


def test_unlink_child_repairs_a_one_sided_link_and_warns_on_an_empty_family(fake):
    _linked_kid(fake)
    fake.store["people"]["kid"]["parent_family_list"] = []  # only the family has it
    res = run(fake, [_unlink()])
    assert res[0].status == "done"
    assert any("fixed the family's side only" in a for a in res[0].actions), res[0].actions
    assert fake.store["families"]["fam"]["child_ref_list"] == []
    # only the person has it, in a family with nobody else
    fake.add("families", {"handle": "fam2", "type": "Unknown"})  # F0002
    fake.store["people"]["kid"]["parent_family_list"] = ["fam2"]
    res = run(fake, [_unlink(key="u2", family="F0002")])
    assert res[0].status == "done"
    assert any("fixed the person's side only" in a for a in res[0].actions), res[0].actions
    assert fake.store["people"]["kid"]["parent_family_list"] == [] and "fam2" in fake.store["families"]
    assert not any(a.startswith("warning") for a in res[0].actions)  # this op took no child out of it
    # the last member taken out: the family stays, with a warning
    fake.store["families"]["fam2"]["child_ref_list"] = [{"ref": "kid", "frel": "Birth", "mrel": "Birth"}]
    res = run(fake, [_unlink(key="u3", family="F0002")])
    assert "warning: Family F0002 now has no father, no mother and no children; it is not deleted" in res[0].actions
    assert "fam2" in fake.store["families"]


def test_unlink_child_removes_the_probable_mark_with_the_link(fake):
    _linked_kid(fake)
    assert run(fake, [{"op": "link_child", "key": "l", "ruling": R, "family": "F0001", "child": "I0002",
                       "probable": True, "probable_reason": "parents from the index only"}])[0].status == "done"
    mark = fake.store["families"]["fam"]["child_ref_list"][0]["note_list"][0]
    res = run(fake, [_unlink()])
    assert res[0].status == "done", res[0].actions
    assert mark not in fake.store["notes"]
    assert any(a.startswith("delete Note") and "[probable]" in a for a in res[0].actions)
    assert fake.store["families"]["fam"]["child_ref_list"] == []


def test_unlink_child_keeps_what_else_the_link_carries(fake):
    _note(fake, "wl", "[wrong link] the godmother, not the mother")  # N0001
    _note(fake, "why", "Read in the 1890 census")  # N0002
    fake.add("citations", {"handle": "cit1", "source_handle": "src1", "page": "folio 3"})  # C0001
    _linked_kid(fake, ref_notes=["wl", "why"], ref_cits=["cit1"])
    res = run(fake, [_unlink()])
    assert res[0].status == "conflict"
    assert "Note N0002, Citation C0001" in res[0].actions[-1] and "N0001" not in res[0].actions[-1]
    assert fake.writes() == [] or all(w[0] != "PUT" for w in fake.writes())
    assert fake.store["people"]["kid"]["parent_family_list"] == ["fam"]
    res = run(fake, [_unlink(drop_link_sources=True)])
    assert res[0].status == "done", res[0].actions
    assert "why" in fake.store["notes"] and "cit1" in fake.store["citations"]  # detached, still in the tree
    assert "wl" not in fake.store["notes"]  # the mark went with the link
    assert any("detached from the link" in a and "Note N0002" in a for a in res[0].actions)


def test_unlink_child_keeps_a_mark_that_is_also_held_elsewhere(fake):
    _note(fake, "wl", "[wrong link] the godmother, not the mother")  # N0001
    _linked_kid(fake, ref_notes=["wl"])
    fake.store["people"]["kid"]["note_list"] = ["wl"]  # the same note on the person too
    res = run(fake, [_unlink()])
    assert res[0].status == "conflict" and "Note N0001" in res[0].actions[-1]
    fake.store["people"]["kid"]["note_list"] = []
    fake.store["families"]["fam"]["note_list"] = ["wl"]  # on the family itself, outside the link
    res = run(fake, [_unlink()])
    assert res[0].status == "conflict" and "Note N0001" in res[0].actions[-1]


def test_unlink_child_whose_second_write_lost_its_answer_is_done(fake):
    _linked_kid(fake)
    fake.drop_after = ("PUT", "/api/people/", 1)  # the reason note goes on Tom, then his parent families: answer lost
    res = run(fake, [_unlink()])
    assert res[0].status == "done" and res[0].answer_lost, res[0].actions
    assert any(a.startswith("answer lost on try 1: PUT /people/kid") and "shows the change in place" in a
               for a in res[0].actions), res[0].actions
    assert fake.store["people"]["kid"]["parent_family_list"] == []
    assert fake.writes().count(("PUT", "/api/people/kid")) == 2


def test_unlink_child_finishes_deleting_the_mark_after_a_lost_answer(fake):
    _note(fake, "wl", "[wrong link] the godmother, not the mother")
    _linked_kid(fake, ref_notes=["wl"])
    fake.drop_after = ("PUT", "/api/people/", 1)
    res = run(fake, [_unlink()])
    assert res[0].status == "done", res[0].actions
    assert "wl" not in fake.store["notes"] and fake.store["people"]["kid"]["parent_family_list"] == []


def test_unlink_child_keeps_a_mark_taken_up_between_its_tries(fake, monkeypatch):
    _note(fake, "wl", "[wrong link] the godmother, not the mother")
    _linked_kid(fake, ref_notes=["wl"])
    fake.drop_after = ("PUT", "/api/people/", 1)
    drop = Applier._drop_mark

    def taken_up(self, handle):  # another writer puts the mark on Anna after the pre-check
        fake.store["people"]["anna"]["note_list"] = ["wl"]
        return drop(self, handle)

    monkeypatch.setattr(Applier, "_drop_mark", taken_up)
    res = run(fake, [_unlink()])
    assert res[0].status == "done", res[0].actions
    assert "wl" in fake.store["notes"]
    assert any(a.startswith("kept Note N0001: still held by person anna") for a in res[0].actions), res[0].actions


def test_unlink_child_whose_mark_delete_lost_its_answer_is_done(fake):
    _note(fake, "wl", "[wrong link] the godmother, not the mother")
    _linked_kid(fake, ref_notes=["wl"])
    fake.drop_after = ("DELETE", "/api/notes/")  # the mark is deleted, the answer never arrives
    res = run(fake, [_unlink()])
    assert res[0].status == "done", res[0].actions
    assert "wl" not in fake.store["notes"] and fake.store["people"]["kid"]["parent_family_list"] == []
    assert fake.writes().count(("DELETE", "/api/notes/wl")) == 1


def test_unlink_child_conflicts_when_the_server_names_no_holder_of_the_mark(fake, monkeypatch):
    _note(fake, "wl", "[wrong link] the godmother, not the mother")
    _linked_kid(fake, ref_notes=["wl"])
    monkeypatch.setattr(fake, "backlinks", lambda handle: {})  # a server that ignores the backlinks parameter
    res = run(fake, [_unlink()])
    assert res[0].status == "conflict" and "Note N0001" in res[0].actions[-1], res[0].actions
    assert "wl" in fake.store["notes"] and fake.store["people"]["kid"]["parent_family_list"] == ["fam"]


def test_validate_unlink_child():
    assert validate([_unlink()]) == [] and validate([_unlink(drop_link_sources=False)]) == []
    op = _unlink()
    del op["reason"]
    assert "missing ['reason']" in "\n".join(validate([op]))
    assert "reason is a non-empty text" in "\n".join(validate([_unlink(reason="   ")]))
    assert "drop_link_sources is true or false" in "\n".join(validate([_unlink(drop_link_sources="yes")]))
    assert "never a handle" in "\n".join(validate([_unlink(family="0123b4e9269542049080d7a4c798")]))


def test_revert_puts_an_unlinked_child_and_its_mark_back(fake, tmp_path, env):
    _note(fake, "wl", "[wrong link] the godmother, not the mother")
    _linked_kid(fake, ref_notes=["wl"])
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [_unlink()], "run")
    assert "wl" not in fake.store["notes"] and fake.store["families"]["fam"]["child_ref_list"] == []
    assert _undo(log, pre, "--apply") == 0
    assert fake.store["families"]["fam"]["child_ref_list"][0]["ref"] == "kid"
    assert fake.store["families"]["fam"]["child_ref_list"][0]["note_list"] == ["wl"]
    assert fake.store["people"]["kid"]["parent_family_list"] == ["fam"]
    assert fake.store["notes"]["wl"]["text"]["string"] == "[wrong link] the godmother, not the mother"
    assert fake.store["notes"]["wl"]["gramps_id"] == "N0001"
    assert list(fake.store["notes"]) == ["wl"] and fake.store["people"]["kid"]["note_list"] == []  # reason note gone


def test_revert_of_an_unlink_twice_and_after_a_lost_answer(fake, tmp_path, env):
    from gwt_apply import revert
    _note(fake, "wl", "[wrong link] the godmother, not the mother")
    _linked_kid(fake, ref_notes=["wl"])
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [_unlink()], "run")
    snap = revert.load_pre(pre)
    client = _live_client(fake)
    steps = revert.plan(revert.read_log(log), snap, client.get_live)
    assert next(s for s in steps if s["handle"] == "wl")["action"] == "recreate"
    posts = fake.writes().count(("POST", "/api/objects/"))
    fake.drop_after = ("POST", "/api/objects/")  # the note is made again, the answer never arrives
    assert revert.execute(client, steps, snap, retries=3, retry_wait=0) == []
    assert fake.writes().count(("POST", "/api/objects/")) == posts + 1  # the retry saw it back and posted nothing
    assert fake.store["notes"]["wl"]["text"]["string"] == "[wrong link] the godmother, not the mother"
    assert fake.store["families"]["fam"]["child_ref_list"][0]["note_list"] == ["wl"]
    again = revert.plan(revert.read_log(log), snap, client.get_live)  # a revert run twice
    step = next(s for s in again if s["handle"] == "wl")
    assert step["action"] == "skip" and step["why"] == "already in the tree"


def test_revert_skips_a_mark_the_same_run_made_and_unlinked(fake, tmp_path, env):
    from gwt_apply import revert
    _linked_kid(fake)
    pre = str(tmp_path / "pre.json.gz")
    assert main(["--save-snapshot", pre]) == 0
    log = _apply_list(tmp_path, [
        {"op": "add_note", "key": "m", "ruling": R, "type": "Research", "text": "[wrong link] the godmother, not the mother",
         "attach": [{"child_ref": {"family": "F0001", "child": "I0002"}}]},
        _unlink()], "run")
    mark = stable_handle("m")
    assert mark not in fake.store["notes"] and fake.store["families"]["fam"]["child_ref_list"] == []
    steps = revert.plan(revert.read_log(log), revert.load_pre(pre), _live_client(fake).get_live)
    step = next(s for s in steps if s["handle"] == mark and s["cls"] == "Note")
    assert step["action"] == "skip" and step["why"] == "made and deleted by this run"
    assert not any(s["action"] == "manual" for s in steps), steps
    assert _undo(log, pre, "--apply") == 0
    assert fake.store["families"]["fam"]["child_ref_list"][0]["ref"] == "kid" and fake.store["notes"] == {}


def test_unlink_child_dry_run_on_a_snapshot_and_verify(fake, tmp_path, env, monkeypatch, capsys):
    _note(fake, "wl", "[wrong link] the godmother, not the mother")
    _linked_kid(fake, ref_notes=["wl"])
    changes = _changes(tmp_path, [_unlink()])
    assert main([str(changes), "--verify"]) == 1  # pending: a write
    out = capsys.readouterr().out
    assert "[done] u-tom" in out and "differs: Family F0001 child_ref_list" in out and "missing: delete Note N0001" in out
    snap = tmp_path / "tree.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    import gwt_apply.client as clientmod
    monkeypatch.setattr(clientmod.requests, "Session", lambda: NoServer())
    capsys.readouterr()
    assert main([str(changes), "--snapshot", str(snap)]) == 0
    out = capsys.readouterr().out
    assert "update Family F0001: child_ref_list" in out and "update Person I0002: parent_family_list" in out, out
    assert "delete Note N0001" in out
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    assert main([str(changes), "--apply"]) == 0
    capsys.readouterr()
    assert main([str(changes), "--verify"]) == 0  # applied: a skip
    assert "[skip] u-tom" in capsys.readouterr().out


def _server_backup_env(fake, tmp_path, monkeypatch):
    import gwt_apply.client as clientmod
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    return p


def test_server_backup_is_made_before_the_first_write_and_never_restored(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 0
    assert "server backup stored: bk1" in capsys.readouterr().out
    posts = [c for c in fake.calls if c[0] == "POST" and not c[1].startswith("/api/token/")]
    objects = [i for i, c in enumerate(posts) if c == ("POST", "/api/objects/")]
    # the tree lock is the first object written, the change list's note the last: the backup sits between them
    assert posts.index(("POST", "/api/backups/")) < objects[-1] and posts.index(("POST", "/api/backups/")) > objects[0]
    assert not any("restore" in c[1] for c in fake.calls)


def test_server_backup_refused_writes_nothing(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    fake.backup_status = 403
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "did not store a backup (HTTP 403" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes  # the lock is released and the change list added nothing


def _backup_202(fake, monkeypatch, script, items):
    import gwt_apply.cli as climod
    monkeypatch.setattr(climod.time, "sleep", lambda s: None)
    fake.backup_status = 202
    fake.task_script = script
    fake.backup_items = items


PENDING = {"state": "PENDING", "status": "queued"}
GOOD = [{"id": "bk9", "size": 10, "restorable": True}]


def _done(bid="bk9"):
    return {"state": "SUCCESS", "status": "succeeded", "info": json.dumps({"id": bid, "size": 10, "restorable": True})}


def test_server_backup_202_waits_for_the_task_then_checks_the_backup(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [PENDING, PENDING, _done()], GOOD)
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 0
    assert "server backup stored: bk9" in capsys.readouterr().out
    task_gets = [c for c in fake.calls if c == ("GET", "/api/tasks/t1")]
    assert len(task_gets) == 3  # it polled until the task finished
    assert [c for c in fake.calls if c == ("POST", "/api/backups/")] == [("POST", "/api/backups/")]
    assert not any("restore" in c[1] for c in fake.calls)


def test_server_backup_202_ignores_a_foreign_or_unrestorable_backup(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    # the task names bk9, which is not listed; another, unrestorable backup is
    _backup_202(fake, monkeypatch, [_done()], [{"id": "foreign", "size": 10, "restorable": False}])
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "not in the server's list" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_server_backup_202_refuses_a_listed_backup_that_is_not_restorable(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [_done()], [{"id": "bk9", "size": 10, "restorable": False}])
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "not restorable" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_server_backup_202_task_that_never_finishes_writes_nothing(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [PENDING], GOOD)
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "did not finish in 10 min; the server may still store the backup" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_server_backup_202_failed_task_writes_nothing(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [{"state": "FAILURE", "status": "failed"}], GOOD)
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "failed" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_server_backup_202_retries_a_busy_read_but_not_the_post(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [_done()], GOOD)
    fake.task_get_failures = 1
    fake.backup_get_failures = 1
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 0
    assert "server backup stored: bk9" in capsys.readouterr().out
    assert len([c for c in fake.calls if c == ("POST", "/api/backups/")]) == 1  # one POST only, the 503 reads were retried


def test_server_backup_201_path_is_unchanged(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 0
    assert "server backup stored: bk1" in capsys.readouterr().out


def test_server_backup_needs_apply(fake, tmp_path, monkeypatch):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    with pytest.raises(SystemExit):
        main([str(p), "--server-backup"])


@pytest.mark.parametrize("status, why", [
    (403, "needs an owner or admin login"),
    (422, "could not make a backup of this tree"),
    (429, "backup limit for this tree is used up"),
    (501, "no backup directory set"),
])
def test_server_backup_refusal_names_the_servers_reason(fake, tmp_path, monkeypatch, capsys, status, why):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    fake.backup_status = status
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    err = capsys.readouterr().err
    assert why in err and f"HTTP {status}" in err
    assert err.count("nothing was written") == 1
    if status != 403:
        assert "owner or admin" not in err
    assert set(fake.store["notes"]) == notes


def test_server_backup_201_without_a_restorable_backup_writes_nothing(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    fake.backup_201_body = {}
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "HTTP 201 but the server named no backup id" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes
    fake.backup_201_body = {"id": "bk1", "size": 10, "restorable": False}
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "b.jsonl")]) == 1
    assert "not restorable" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_server_backup_202_without_a_task_id_writes_nothing(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [_done()], GOOD)
    fake.backup_202_body = {"task": {}}
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "without a task id" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_server_backup_202_task_read_refused_stops_polling(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [PENDING], GOOD)
    fake.task_status = 403
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "cannot be read (HTTP 403)" in capsys.readouterr().err
    assert len([c for c in fake.calls if c == ("GET", "/api/tasks/t1")]) == 1


def test_server_backup_202_list_that_is_not_a_list_writes_nothing(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [_done()], {"backups": GOOD})
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "not in the server's list" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_revert_does_not_count_a_server_backup_as_a_write(tmp_path):
    from gwt_apply import revert
    log = tmp_path / "run.jsonl"
    lines = [{"dry_run": False, "method": "POST", "path": "/backups/", "status": s} for s in (201, None, 503)]
    lines.append({"dry_run": False, "method": "POST", "path": "/objects/", "status": 201, "body": []})
    log.write_text("".join(json.dumps(x) + "\n" for x in lines))
    assert [e["path"] for e in revert.read_log(str(log))] == ["/objects/"]


def test_server_backup_202_reads_the_id_from_result_object(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    slept = []
    _backup_202(fake, monkeypatch, [PENDING, {"state": "SUCCESS", "result_object": GOOD[0]}], GOOD)
    import gwt_apply.cli as climod
    monkeypatch.setattr(climod.time, "sleep", slept.append)
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 0
    assert "server backup stored: bk9" in capsys.readouterr().out
    assert slept == [2]  # one wait between the two task reads


@pytest.mark.parametrize("task, items, why", [
    ({"state": "SUCCESS"}, [{"size": 10, "restorable": True}], "not in the server's list"),  # no id on either side
    (_done(), [{"id": "bk9", "size": 0, "restorable": True}], "not restorable or empty"),
    (_done(), None, "not in the server's list"),
])
def test_server_backup_202_refuses_a_backup_it_cannot_tie_to_the_task(fake, tmp_path, monkeypatch, capsys, task, items, why):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [task], items)
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert why in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_server_backup_202_skips_list_entries_that_are_not_backups(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    _backup_202(fake, monkeypatch, [_done()], ["junk"] + GOOD)
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 0
    assert "server backup stored: bk9" in capsys.readouterr().out


def test_server_backup_201_without_a_size_writes_nothing(fake, tmp_path, monkeypatch, capsys):
    p = _server_backup_env(fake, tmp_path, monkeypatch)
    fake.backup_201_body = {"id": "bk1", "restorable": True}
    notes = set(fake.store["notes"])
    assert main([str(p), "--apply", "--server-backup", "--log", str(tmp_path / "a.jsonl")]) == 1
    assert "not restorable or empty" in capsys.readouterr().err
    assert set(fake.store["notes"]) == notes


def test_private_new_makes_every_created_object_private_and_default_does_not(fake, scan):
    ops = full_list(scan)
    client = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    res = Applier(client, retries=1, retry_wait=0, private_new=True).run(ops)
    assert all(r.status == "done" for r in res), [r.actions for r in res]
    created = [fake.store[ns][stable_handle(k)] for ns, k in
               [("people", "p-john"), ("families", "f-anna"), ("citations", "c-bapt"), ("media", "m-bapt"), ("notes", "n-john")]]
    assert all(o["private"] is True for o in created)


def test_without_private_new_created_objects_are_not_forced_private(fake, scan):
    ops = full_list(scan)
    client = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    Applier(client, retries=1, retry_wait=0).run(ops)
    assert not fake.store["notes"][stable_handle("n-john")].get("private")


def test_private_new_from_the_command_line_with_a_run_tag(fake, scan, tmp_path, env):
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in full_list(scan)))
    assert main([str(changes), "--apply", "--private-new", "--tag", "r1"]) == 0
    for ns, k in [("people", "p-john"), ("events", "e-john-birth"), ("families", "f-anna"),
                  ("citations", "c-bapt"), ("media", "m-bapt"), ("notes", "n-john")]:
        assert fake.store[ns][stable_handle(k)]["private"] is True, (ns, k)
    assert "private" not in fake.store["tags"][stable_handle("tag:r1")]  # a Gramps tag has no private flag
    assert not fake.store["people"]["anna"].get("private")  # changed, not created: keeps its own value


def test_cli_rerun_of_a_list_whose_removals_landed_is_all_skip(fake, tmp_path, monkeypatch, capsys):
    """After a crash the same list runs again with --apply: the removals an earlier apply of it logged as done find
    nothing and skip. A list that never ran (another sha256) with the same removal is a conflict: a mistyped ID."""
    import gwt_apply.client as clientmod
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    fake.add("notes", {"handle": "n1", "type": "Research", "format": 0, "text": {"string": "on Anna", "tags": []}})
    fake.store["people"]["anna"]["note_list"] = ["n1"]
    ops = [{"op": "detach", "key": "d", "ruling": R, "target": {"person": "I0001"}, "object": {"note": "N0001"}},
           {"op": "delete", "key": "x", "ruling": R, "object": {"note": "N0001"}, "expect_unreferenced": True},
           {"op": "add_note", "key": "n", "ruling": R, "text": "after the cleanup", "attach": [{"person": "I0001"}]}]
    p = tmp_path / "changes.jsonl"
    p.write_text("".join(json.dumps(o) + "\n" for o in ops[:2]))
    assert main([str(p), "--apply"]) == 0 and "n1" not in fake.store["notes"]
    p.write_text("".join(json.dumps(o) + "\n" for o in ops[:2]))  # the same list, byte for byte
    capsys.readouterr()
    assert main([str(p)]) == 0 and main([str(p), "--apply"]) == 0
    assert "[conflict]" not in capsys.readouterr().out
    other = tmp_path / "other.jsonl"
    other.write_text("".join(json.dumps(o) + "\n" for o in ops))
    assert main([str(other)]) == 1
    assert "[conflict] d (detach" in capsys.readouterr().out


def test_cli_rerun_reads_only_the_done_ops_of_an_earlier_apply(fake, tmp_path, env, capsys):
    """A dry run's log (planned, never written) and an op an earlier apply logged as a conflict never make an
    absent removal landed; the plan on a --snapshot reads the same logs as the run."""
    for h in ("n1", "n2", "n3"):  # N0001-N0003
        fake.add("notes", {"handle": h, "type": "Research", "format": 0, "text": {"string": h, "tags": []}})
    fake.store["people"]["anna"]["note_list"] = ["n1", "n3"]
    det = {"op": "detach", "key": "d", "ruling": R, "target": {"person": "I0001"}, "object": {"note": "N0001"}}
    p = tmp_path / "dry.jsonl"
    p.write_text(json.dumps(det) + "\n")
    log = str(tmp_path / "plan.jsonl")
    assert main([str(p), "--log", log]) == 0  # a dry run, logged
    fake.store["people"]["anna"]["note_list"] = ["n3"]  # someone else takes the note off
    capsys.readouterr()
    assert main([str(p), "--log", log]) == 1 and "[conflict] d (detach" in capsys.readouterr().out
    q = tmp_path / "typo.jsonl"
    q.write_text(json.dumps(dict(det, key="t", object={"note": "N0002"})) + "\n")  # a note Anna never had
    assert main([str(q), "--apply"]) == 1
    capsys.readouterr()
    assert main([str(q), "--apply"]) == 1 and "[conflict] t (detach" in capsys.readouterr().out
    r = tmp_path / "cleanup.jsonl"
    r.write_text(json.dumps(dict(det, key="x", object={"note": "N0003"})) + "\n" + json.dumps(
        {"op": "delete", "key": "y", "ruling": R, "object": {"note": "N0003"}, "expect_unreferenced": True}) + "\n")
    assert main([str(r), "--apply"]) == 0 and "n3" not in fake.store["notes"]
    snap = tmp_path / "after.json.gz"
    assert main(["--save-snapshot", str(snap)]) == 0
    capsys.readouterr()
    assert main([str(r), "--snapshot", str(snap), "--apply"]) == 0, capsys.readouterr().out


def test_apply_rejects_snapshot_only_mode_before_any_read(tmp_path, monkeypatch):
    import gwt_apply.cli as cli
    def unexpected(*args, **kwargs):
        pytest.fail("conflicting modes must fail before configuration or API access")
    monkeypatch.setattr(cli, "read_config", unexpected)
    for argv in (["--apply", "--save-snapshot", str(tmp_path / "s.json.gz")],
                 [str(tmp_path / "missing.json"), "--apply", "--save-snapshot", str(tmp_path / "s.json.gz")]):
        with pytest.raises(SystemExit) as exc:
            main(argv)
        assert exc.value.code == 2
    assert not (tmp_path / "s.json.gz").exists()


def test_a_held_lock_names_its_host_and_the_seconds_left(fake, monkeypatch):
    import gwt_apply.lock as lockmod
    from gwt_apply.lock import LockHeld, TreeLock, read_lock
    c = Client("https://gw.example", "u", "pw", dry_run=False, session=fake)
    clock = [1_800_000_000.0]
    monkeypatch.setattr(lockmod, "_now", lambda: clock[0])
    TreeLock(c, "owner").acquire()
    host = read_lock(c)["host"]
    for advance, left in ((0, 900), (299.5, 601), (899.25, 1)):
        clock[0] = 1_800_000_000.0 + advance
        with pytest.raises(LockHeld) as exc:
            TreeLock(c, "next").acquire()
        message = str(exc.value)
        assert message.startswith("another apply holds this tree: run owner")
        assert f"about {left} seconds left on its lease" in message
        assert f"--break-lock once you have checked on {host} that it stopped" in message


def test_person_key_collision_stops_before_dependent_evidence(fake):
    original = {"op": "add_person", "key": "batch-person", "ruling": R,
                "first_name": "Alice", "surname": "Example"}
    assert run(fake, [original])[0].status == "done"
    before = len(fake.writes())
    changed = dict(original, first_name="Bob")
    note = {"op": "add_note", "key": "bob-evidence", "ruling": R,
            "text": "Evidence for Bob", "attach": [{"person": "key:batch-person"}]}
    result = run(fake, [changed, note])
    assert result[0].status == "conflict"
    assert "key collision" in result[0].actions[-1]
    assert len(result) == 1
    assert fake.writes()[before:] == []
    assert stable_handle("bob-evidence") not in fake.store["notes"]
    assert run(fake, [original])[0].status == "skip"


def test_person_key_collision_uses_normalized_name_but_checks_explicit_gender(fake):
    original = {"op": "add_person", "key": "batch-person", "ruling": R,
                "first_name": "Alice", "surname": "Example", "gender": "F"}
    assert run(fake, [original])[0].status == "done"
    assert run(fake, [dict(original, first_name="ALÍCE")])[0].status == "skip"
    assert run(fake, [dict(original, gender="M")])[0].status == "conflict"


def test_person_key_retry_uses_proven_same_list_completion_after_identity_update(fake):
    original = {"op": "add_person", "key": "p", "ruling": R,
                "first_name": "Alice", "surname": "Example", "gender": "U"}
    update = {"op": "update_person", "key": "u", "ruling": R,
              "person": "key:p", "set": {"gender": "F"}}
    assert [r.status for r in run(fake, [original, update])] == ["done", "done"]
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    c.login()
    result = Applier(c, landed=frozenset({"p", "u"})).run([original, update])
    assert [r.status for r in result] == ["skip", "skip"]


def test_person_key_changed_by_an_update_of_the_same_list_verifies_without_the_apply_logs(fake, tmp_path, env, capsys):
    # gwt run's layout: the apply and the verify each log under their own stem, so the verify sees no landed keys
    ops = [{"op": "add_person", "key": "p", "ruling": R, "first_name": "Alice", "surname": "Example", "gender": "U",
            "gramps_id": "I0900"},
           {"op": "update_person", "key": "u", "ruling": R, "person": "key:p", "set": {"gender": "F"}},
           {"op": "update_person", "key": "v", "ruling": R, "person": "I0900", "set": {"first_name": "Alicia"}}]
    p = tmp_path / "list.jsonl"
    p.write_text("".join(json.dumps(op) + "\n" for op in ops))
    d = tmp_path / "logs"
    d.mkdir()
    assert main([str(p), "--apply", "--log", str(d / "apply.jsonl")]) == 0
    capsys.readouterr()
    assert main([str(p), "--verify", "--log", str(d / "verify.jsonl")]) == 0, capsys.readouterr().out
    fake.store["people"][stable_handle("p")]["primary_name"]["surname_list"][0]["surname"] = "Other"  # not set by the list
    capsys.readouterr()
    assert main([str(p), "--verify", "--log", str(d / "verify.jsonl")]) == 1
    assert "surname 'Other' in the tree, 'Example' in this op" in capsys.readouterr().out


def test_person_key_collision_names_each_differing_field_and_the_way_out(fake):
    original = {"op": "add_person", "key": "p", "ruling": R, "first_name": "Alice", "surname": "Example", "gender": "F"}
    assert run(fake, [original])[0].status == "done"
    res = run(fake, [dict(original, first_name="Bob", gender="M")])[0]
    assert res.status == "conflict"
    line = res.actions[-1]
    assert "first_name 'Alice' in the tree, 'Bob' in this op" in line
    assert "gender 'F' in the tree, 'M' in this op" in line
    assert "surname" not in line.split("differs:")[1].split(".")[0]
    assert "make this op match the tree or drop it" in line and "give it a new key" in line


def test_person_key_landed_by_this_list_skips_after_a_hand_correction(fake):
    original = {"op": "add_person", "key": "p", "ruling": R, "first_name": "Alice", "surname": "Example"}
    assert run(fake, [original])[0].status == "done"
    fake.store["people"][stable_handle("p")]["primary_name"]["first_name"] = "Alicia"  # corrected by hand since
    assert run(fake, [original])[0].status == "conflict"  # no apply log of this list: the key check runs
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake)
    c.login()
    assert Applier(c, landed=frozenset({"p"})).run([original])[0].status == "skip"


def test_person_key_collision_compares_an_explicit_gramps_id(fake):
    original = {"op": "add_person", "key": "p", "ruling": R, "first_name": "Alice", "surname": "Example",
                "gramps_id": "I0900"}
    assert run(fake, [original])[0].status == "done"
    assert run(fake, [original])[0].status == "skip"
    res = run(fake, [dict(original, gramps_id="I0901")])[0]
    assert res.status == "conflict"
    assert "gramps_id 'I0900' in the tree, 'I0901' in this op" in res.actions[-1]


@pytest.mark.parametrize("op", [
    {"op": "move_event", "event": "abc123handle0000000000", "from": {"person": "I1"}, "to": {"family": "F1"}},
    {"op": "link_event", "person": "I1", "event": "abc123handle0000000000", "role": "Witness"},
    {"op": "update_event", "event": "abc123handle0000000000", "set": {"description": "d"}},
])
def test_an_event_given_as_a_handle_is_refused(op):
    errors = validate([{**op, "key": "k", "ruling": R}])
    assert any("neither key:<key> nor a Gramps ID" in e for e in errors)


def _source_fixture():
    fake = MergingFake()
    fake.add("sources", {"handle": "s1", "title": "Parish register, book 3", "author": "", "pubinfo": "", "abbrev": ""})  # S0001
    fake.add("sources", {"handle": "s2", "title": "Parish register, book 3", "author": "", "pubinfo": "", "abbrev": "",
                         "note_list": ["n2"]})  # S0002
    fake.add("citations", {"handle": "c1", "source_handle": "s1", "page": "f. 1"})  # C0001
    fake.add("citations", {"handle": "c2", "source_handle": "s2", "page": "f. 2"})  # C0002
    fake.add("citations", {"handle": "c3", "source_handle": "s2", "page": ""})  # C0003
    return fake


SRC_OP = {"op": "merge_source", "key": "ms", "ruling": R, "winner": "S0001", "loser": "S0002", "reason": "one register twice"}


def test_merge_source_is_gramps_own_merge_and_names_every_citation_first():
    fake = _source_fixture()
    plan = run(fake, [SRC_OP], dry_run=True)
    text = "\n".join(plan[0].actions)
    assert plan[0].status == "done" and fake.writes() == []
    assert 'merge Source S0002 into S0001: note_list +["n2"]' in text
    assert "Citation C0002 (f. 2): cites S0001 instead of S0002" in text
    assert "Citation C0003: cites S0001 instead of S0002" in text and "C0001" not in text.split("delete")[0].split("merge Source")[1]
    assert plan[0].actions[-1] == "delete Source S0002"
    res = run(fake, [SRC_OP])
    assert res[0].status == "done", res[0].actions
    assert sum(1 for m, p in fake.calls if m == "POST" and p.endswith("/sources/s1/merge/s2")) == 1
    assert [m for m, p in fake.calls if m == "DELETE"] == []  # the server deletes the loser
    assert "s2" not in fake.store["sources"]
    assert {c["source_handle"] for c in fake.store["citations"].values()} == {"s1"}
    note = fake.store["notes"][stable_handle("ms#merge")]
    assert "Merged Source S0002" in note["text"]["string"] and note["handle"] in fake.store["sources"]["s1"]["note_list"]
    assert run(fake, [SRC_OP])[0].status == "skip"  # a rerun finds it done


def test_merge_source_takes_a_loser_without_text_and_refuses_the_same_source():
    fake = _source_fixture()
    fake.store["sources"]["s2"]["title"] = ""
    assert run(fake, [SRC_OP])[0].status == "done"
    assert "winner and loser are the same" in "\n".join(validate([dict(SRC_OP, loser="S0001")]))
    assert "reason" not in "\n".join(validate([SRC_OP]))


@pytest.mark.parametrize("cls, ns, citations_stale", [("Source", "sources", True), ("Event", "events", False)])
def test_a_source_merge_makes_the_snapshot_untrusted_for_citations(cls, ns, citations_stale):
    """A source merge repoints citations all over, so a snapshot may not answer for them any more."""
    fake = MergingFake()
    fake.add(ns, {"handle": "w", "title": "x", "type": "Death"})
    fake.add(ns, {"handle": "l", "title": "x", "type": "Death"})
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, session=fake)
    client.login()
    client.snapshot = {}
    client.merge(cls, "w", "l")
    assert ("Citation" in client.unsnapped) is citations_stale


def _three_sources():
    fake = _source_fixture()
    fake.add("sources", {"handle": "s3", "title": "Parish register, book 3", "author": "", "pubinfo": "", "abbrev": ""})  # S0003
    return fake


CHAIN = [dict(SRC_OP, key="m1"), dict(SRC_OP, key="m2", winner="S0003", loser="S0001")]


def _run_with_snapshot(fake, ops, dry_run):
    from gwt_apply.client import NAMESPACE
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=dry_run, session=fake)
    client.login()
    client.snapshot = {cls: {h: dict(o) for h, o in fake.store.get(ns, {}).items()} for cls, ns in NAMESPACE.items()}
    return Applier(client, retries=3, retry_wait=0).run(ops)


@pytest.mark.parametrize("snapshot", [False, True])
@pytest.mark.parametrize("dry_run", [True, False])
def test_chained_source_merges_name_the_citations_the_first_merge_moved(snapshot, dry_run):
    """S2 into S1, then S1 into S3: the second merge touches the citations of all three, whatever the cache held."""
    fake = _three_sources()
    res = _run_with_snapshot(fake, CHAIN, dry_run) if snapshot else run(fake, CHAIN, dry_run=dry_run)
    assert [r.status for r in res] == ["done", "done"], [r.actions for r in res]
    first, second = "\n".join(res[0].actions), "\n".join(res[1].actions)
    assert "Citation C0002 (f. 2): cites S0001 instead of S0002" in first and "C0001" not in first
    for cit in ("C0001 (f. 1)", "C0002 (f. 2)", "C0003"):
        assert f"Citation {cit}: cites S0003 instead of S0001" in second, second
    if not dry_run:
        assert {c["source_handle"] for c in fake.store["citations"].values()} == {"s3"}


CHAIN3 = [dict(SRC_OP, key="m1", winner="S0002", loser="S0003"),
          dict(SRC_OP, key="m2", winner="S0001", loser="S0002"),
          dict(SRC_OP, key="m3", winner="S0004", loser="S0001")]


@pytest.mark.parametrize("snapshot", [False, True])
@pytest.mark.parametrize("dry_run", [True, False])
def test_three_chained_source_merges_follow_the_citation_of_the_first_loser_to_the_last_winner(snapshot, dry_run):
    """S3 into S2, S2 into S1, S1 into S4: a citation of S3 is three hops from its final source, and the lookup follows all."""
    fake = _three_sources()
    fake.add("sources", {"handle": "s4", "title": "Parish register, book 3", "author": "", "pubinfo": "", "abbrev": ""})  # S0004
    fake.add("citations", {"handle": "c4", "source_handle": "s3", "page": "f. 4"})  # C0004
    res = _run_with_snapshot(fake, CHAIN3, dry_run) if snapshot else run(fake, CHAIN3, dry_run=dry_run)
    assert [r.status for r in res] == ["done"] * 3, [r.actions for r in res]
    third = "\n".join(res[2].actions)
    assert "Citation C0004 (f. 4): cites S0004 instead of S0001" in third, third
    if not dry_run:
        assert {c["source_handle"] for c in fake.store["citations"].values()} == {"s4"}


def _twin_couples(fake):
    for h, n in (("dad", "John"), ("dad2", "Johan"), ("mum", "Mary"), ("mum2", "Maria")):
        fake.add("people", {"handle": h, "primary_name": {"first_name": n, "surname_list": [{"surname": "Example"}]}})
    fake.add("families", {"handle": "f1", "father_handle": "dad", "mother_handle": "mum"})
    fake.add("families", {"handle": "f2", "father_handle": "dad2", "mother_handle": "mum2"})


TWIN_OPS = [
    {"op": "merge_person", "key": "m-dad", "ruling": R, "winner": "I0001", "loser": "I0002"},
    {"op": "merge_person", "key": "m-mum", "ruling": R, "winner": "I0003", "loser": "I0004"},
    {"op": "merge_family", "key": "m-fam", "ruling": R, "winner": "F0001", "loser": "F0002"},
]


def test_a_dry_run_merges_the_family_after_the_person_merges_that_make_its_parents_equal():
    fake = MergingFake()
    _twin_couples(fake)
    res = run(fake, TWIN_OPS, dry_run=True)
    assert [r.status for r in res] == ["done", "done", "done"], [r.actions for r in res]
    assert not fake.writes()


def test_a_real_run_merges_the_family_after_the_person_merges_too():
    fake = MergingFake()
    _twin_couples(fake)
    res = run(fake, TWIN_OPS)
    assert [r.status for r in res] == ["done", "done", "done"], [r.actions for r in res]
    assert "f2" not in fake.store["families"]


class AutoFamilyMergeFake(MergingFake):
    """Gramps' family_merger: when a person merge leaves two families with the same pair, they become one."""

    def _merge_person_refs(self, win, lose, w, l_):
        super()._merge_person_refs(win, lose, w, l_)
        fams = list(self.store["families"].items())
        for i, (ha, fa) in enumerate(fams):
            for hb, fb in fams[i + 1:]:
                if fa.get("father_handle") and (fa.get("father_handle"), fa.get("mother_handle")) == (
                        fb.get("father_handle"), fb.get("mother_handle")):
                    fa["attribute_list"].append({"type": "Merged Gramps ID", "value": fb["gramps_id"]})
                    self.store["families"].pop(hb, None)


def test_auto_family_merge_is_recognized_on_apply_and_restart():
    fake = AutoFamilyMergeFake()
    _twin_couples(fake)
    res = run(fake, TWIN_OPS)
    assert [r.status for r in res] == ["done", "done", "skip"], [r.actions for r in res]
    assert [r.status for r in run(fake, TWIN_OPS)] == ["skip"] * 3
    assert not any("/families/" in path and "/merge/" in path for _, path in fake.writes())


def test_a_missing_loser_family_with_no_person_merge_in_the_run_still_conflicts():
    fake = MergingFake()
    _twin_couples(fake)
    fake.store["families"].pop("f2")
    res = run(fake, TWIN_OPS[2:])
    assert res[0].status == "conflict" and "has no note of this merge" in res[0].actions[-1]


@pytest.mark.parametrize("first, surname", [("ANNA", "Example"), ("Ánna", "Example"), ("anna", "  Example ")])
def test_namesake_ignores_case_accents_and_spacing(fake, first, surname):
    res = run(fake, [{"op": "add_person", "key": "p", "ruling": R, "first_name": first, "surname": surname}])
    assert res[0].status == "conflict" and "already exists as I0001" in res[0].actions[-1]


def test_namesake_ignores_hyphens_dots_and_apostrophes():
    fake = FakeGrampsWeb()
    fake.add("people", {"handle": "h", "gender": 0, "primary_name": {
        "first_name": "Ana María", "surname_list": [{"surname": "Quénla-Xelmo", "primary": True}]}})  # I0001
    for first, surname in (("Ana-Maria", "Quenla Xelmo"), ("ana.maria", "QUENLA XELMO")):
        res = run(fake, [{"op": "add_person", "key": "p", "ruling": R, "first_name": first, "surname": surname}])
        assert res[0].status == "conflict" and "already exists as I0001" in res[0].actions[-1], (first, surname)
    res = run(fake, [{"op": "add_person", "key": "q", "ruling": R, "first_name": "Ana María", "surname": "Quénla Quarnel"}])
    assert res[0].status == "done"


def test_the_final_tally_counts_what_the_run_did_and_says_a_dry_run_is_simulated(fake, tmp_path, env, capsys):
    ops = [{"op": "add_person", "key": "p", "ruling": R, "first_name": "Carl", "surname": "Sample", "gender": "M",
            "tag": "Batch"},
           {"op": "update_person", "key": "u", "ruling": R, "person": "I0001", "set": {"first_name": "Anna Maria"}}]
    p = _changes(tmp_path, ops)
    assert main([str(p)]) == 0
    dry = capsys.readouterr().out
    lines = dry.splitlines()
    summary = next(i for i, ln in enumerate(lines) if "done," in ln and "conflict," in ln)
    assert lines[summary + 1].startswith("TALLY")  # right after the summary line, before NOOP and VERIFY
    assert "TALLY (dry run, simulated, nothing written): would create 1 Person; update 1 Person" in dry
    assert main([str(p), "--apply"]) == 0
    real = capsys.readouterr().out
    real_line = next(ln for ln in real.splitlines() if ln.startswith("TALLY"))
    assert "TALLY: create 1 Person; update 1 Person" in real
    assert "simulated" not in real_line
    assert main([str(p), "--apply"]) == 0
    assert "TALLY: nothing" in capsys.readouterr().out  # a rerun writes nothing
    assert "Tag" not in real_line  # the batch tag is made, but it is not a change of the tree
    bad = _changes(tmp_path, [{"op": "update_person", "key": "x", "ruling": R, "person": "I0001",
                               "set": {"first_name": "Zed"}, "expect": {"first_name": "Nobody"}}], "bad.jsonl")
    assert main([str(bad), "--apply"]) == 1
    assert "TALLY: nothing" in capsys.readouterr().out  # a conflict wrote nothing, so it is not counted


# -- unlink_spouse: take a spouse out of a family linked by mistake -------------


def _spouses(fake):
    """Anna (I0001) and Rick (I0002) as the parents of Family F0001; both sides of the link in place."""
    fake.add("people", {"handle": "rick", "gender": 1, "primary_name": {"first_name": "Rick", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("families", {"handle": "fam", "father_handle": "rick", "mother_handle": "anna", "type": "Married"})
    assert fake.store["people"]["rick"]["family_list"] == ["fam"] and "fam" in fake.store["people"]["anna"]["family_list"]


def _spouse_op(**extra):
    return {"op": "unlink_spouse", "key": "u-rick", "ruling": R, "family": "F0001", "spouse": "I0002",
            "reason": "the marriage entry names another husband", **extra}


def test_unlink_spouse_takes_both_sides_and_keeps_people_and_family(fake):
    _spouses(fake)
    assert run(fake, [_spouse_op()], dry_run=True)[0].status == "done" and fake.writes() == []
    res = run(fake, [_spouse_op()])
    assert res[0].status == "done", res[0].actions
    fam = fake.store["families"]["fam"]
    assert not fam.get("father_handle") and fam["mother_handle"] == "anna"
    rick = fake.store["people"]["rick"]
    assert rick["family_list"] == [] and len(fake.store["people"]) == 2
    (note,) = [fake.store["notes"][h] for h in rick["note_list"]]
    assert note["text"]["string"] == "[unlinked as spouse from Family F0001] the marriage entry names another husband"
    assert not any(a.startswith("warning") for a in res[0].actions)  # the family still has its mother
    writes = len(fake.writes())
    again = run(fake, [dict(_spouse_op(), expect="absent")])
    assert again[0].status == "skip" and "not a spouse of Family F0001" in again[0].actions[-1]
    assert len(fake.writes()) == writes
    assert run(fake, [_spouse_op(key="u-again")])[0].status == "conflict"  # without expect, a missing spouse is a mistake


def test_unlink_spouse_refuses_a_family_that_lists_events_and_writes_nothing(fake):
    _spouses(fake)
    fake.add("events", {"handle": "ev-m", "gramps_id": "E0001", "type": "Marriage"})
    fake.store["families"]["fam"]["event_ref_list"] = [{"ref": "ev-m", "role": "Family"}]
    res = run(fake, [_spouse_op()])
    assert res[0].status == "conflict" and "E0001" in res[0].actions[-1] and "unlink_event or move_event" in res[0].actions[-1]
    assert fake.store["families"]["fam"]["father_handle"] == "rick" and fake.writes() == []


def test_unlink_spouse_repairs_a_one_sided_link_and_warns_on_an_empty_family(fake):
    _spouses(fake)
    fake.store["people"]["rick"]["family_list"] = []  # only the family has him
    res = run(fake, [_spouse_op()])
    assert res[0].status == "done" and any("fixed the family's side only" in a for a in res[0].actions), res[0].actions
    assert not fake.store["families"]["fam"].get("father_handle")
    fake.add("families", {"handle": "fam2", "type": "Unknown"})  # F0002: only the person has it
    fake.store["people"]["rick"]["family_list"] = ["fam2"]
    res = run(fake, [_spouse_op(key="u2", family="F0002")])
    assert res[0].status == "done" and any("fixed the person's side only" in a for a in res[0].actions), res[0].actions
    assert fake.store["people"]["rick"]["family_list"] == [] and "fam2" in fake.store["families"]
    fake.store["families"]["fam"]["mother_handle"] = "anna"
    fake.store["families"]["fam"]["father_handle"] = None
    res = run(fake, [_spouse_op(key="u3", spouse="I0001")])  # the last parent leaves: the family stays, with a warning
    assert "warning: Family F0001 now has no father, no mother and no children; it is not deleted" in res[0].actions
    assert "fam" in fake.store["families"]


def test_unlink_spouse_needs_a_reason_and_names_its_people():
    assert validate([{"op": "unlink_spouse", "key": "k", "ruling": R, "family": "F0001", "spouse": "I0002"}])
    assert validate([_spouse_op(spouse="handle-1234")])  # a handle is never a reference
    assert validate([_spouse_op()]) == []


def test_progress_goes_to_stderr_one_flushed_line_per_op_and_stdout_is_unchanged(fake, scan, tmp_path, env,
                                                                                monkeypatch, capsys):
    import io
    import sys
    changes = tmp_path / "changes.jsonl"
    ops = full_list(scan)
    changes.write_text("\n".join(json.dumps(op) for op in ops))

    class Spy(io.StringIO):
        flushes = 0

        def flush(self):
            Spy.flushes += 1
            super().flush()

    spy = Spy()
    monkeypatch.setattr(sys, "stderr", spy)
    assert main([str(changes)]) == 0
    lines = [l for l in spy.getvalue().splitlines() if l.startswith("progress ")]
    assert [l.split()[1] for l in lines] == [f"{i}/{len(ops)}" for i in range(1, len(ops) + 1)]
    assert [l.split()[2] for l in lines] == [op["key"] for op in ops]
    assert Spy.flushes >= len(ops), "every progress line is flushed when written"
    assert "progress " not in capsys.readouterr().out


def test_a_closed_stderr_never_stops_a_run_that_is_writing(fake, scan, tmp_path, env, monkeypatch, capsys):
    import sys
    changes = tmp_path / "changes.jsonl"
    ops = full_list(scan)
    changes.write_text("\n".join(json.dumps(op) for op in ops))

    class Dead:
        def write(self, text):
            raise BrokenPipeError("stderr is gone")

        def flush(self):
            raise BrokenPipeError("stderr is gone")

    monkeypatch.setattr(sys, "stderr", Dead())
    assert main([str(changes), "--apply"]) == 0
    assert f"{len(ops)} done" in capsys.readouterr().out
    assert fake.store["people"][stable_handle("p-john")]["primary_name"]["first_name"] == "John"


def _conflict_list():
    return [
        {"op": "add_person", "key": "p-ok", "ruling": R, "first_name": "Rosa", "surname": "Example", "gender": "F"},
        {"op": "add_family", "key": "f-bad", "ruling": R, "mother": "I9999", "children": []},
        {"op": "add_citation", "key": "c-needs-bad", "ruling": R, "source": "S0001", "page": "folio 1", "confidence": 3,
         "attach": [{"family": "key:f-bad"}]},
        {"op": "add_note", "key": "n-needs-held", "ruling": R, "type": "Research", "text": "On the held citation.",
         "attach": [{"citation": "key:c-needs-bad"}]},
        {"op": "add_note", "key": "n-free", "ruling": R, "type": "Research", "text": "On Rosa.",
         "attach": [{"person": "key:p-ok"}]},
    ]


def test_without_the_flag_the_first_conflict_still_ends_the_run(fake, tmp_path, env, capsys):
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in _conflict_list()))
    main([str(changes), "--apply"])
    cap = capsys.readouterr()
    out = cap.out + cap.err
    assert "[conflict] f-bad" in out and "3 not run" in out and "n-free" not in out


def test_continue_on_conflict_holds_back_only_the_ops_that_name_a_failed_key(fake, tmp_path, env, capsys):
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in _conflict_list()))
    assert main([str(changes), "--apply", "--continue-on-conflict", "--log", str(tmp_path / "apply.jsonl")]) == 1, "held-back ops never read as success"
    out = capsys.readouterr().out
    assert "[conflict] f-bad" in out
    assert "[error] c-needs-bad" in out and "not run: needs key:f-bad, which did not land" in out
    assert "[error] n-needs-held" in out and "not run: needs key:c-needs-bad, which did not land" in out, \
        "a held-back op is a failed op for the ops that name it"
    assert "[done] n-free" in out and "[done] p-ok" in out
    logged = [json.loads(l) for f in sorted(tmp_path.glob("*.jsonl")) if f.name != "changes.jsonl"
              for l in f.read_text().splitlines() if l.strip()]
    held = [e for e in logged if e.get("event") == "op" and any("not run: needs key:" in a for a in e.get("actions", []))]
    assert [e.get("key") for e in held] == ["c-needs-bad", "n-needs-held"], "a held-back op logs under its own key"

    assert "not run" in out and " 0 not run" not in out
    assert len(fake.store["notes"]) == 1, "only the independent note was written"


def test_continue_on_conflict_needs_apply_and_does_not_mix_with_until_done(tmp_path, env, capsys):
    changes = tmp_path / "changes.jsonl"
    changes.write_text("\n".join(json.dumps(op) for op in _conflict_list()))
    for flags in (["--continue-on-conflict"], ["--apply", "--continue-on-conflict", "--until-done"]):
        with pytest.raises(SystemExit) as exc:
            main([str(changes)] + flags)
        assert exc.value.code == 2


def _lock_clock(monkeypatch, on_sleep=None):
    """A fake clock for the lock: sleeping moves it, and on_sleep(clock, slept) may act while the waiter sleeps."""
    from gwt_apply import lock as lockmod
    clock, slept = [lockmod._now()], []
    monkeypatch.setattr(lockmod, "_now", lambda: clock[0])

    def sleep(seconds):
        slept.append(seconds)
        assert len(slept) < 100, "a wait that never ends"
        clock[0] += seconds
        if on_sleep:
            on_sleep(clock, slept)

    monkeypatch.setattr(lockmod.time, "sleep", sleep)
    return clock, slept


def test_wait_free_returns_when_the_holder_lets_go_and_reports_each_wait(fake, monkeypatch):
    from gwt_apply.lock import TreeLock, read_lock
    c = Client("https://gw.example", "u", "pw", dry_run=False, session=fake)
    holder, mine = TreeLock(c, "run-holder"), TreeLock(c, "run-mine")
    holder.acquire()
    clock, slept = _lock_clock(monkeypatch, lambda clock, slept: holder.release() if len(slept) == 3 else None)
    said = []
    assert mine.wait_free(120, poll=10, say=said.append) is True
    assert slept == [10, 10, 10] and len(said) == 3
    assert "waiting for run run-holder" in said[0] and "seconds left on its lease" in said[0]
    assert read_lock(c) is None, "waiting takes nothing: acquire() is the real test-and-set"
    mine.acquire()
    assert read_lock(c)["run"] == "run-mine"


def test_wait_free_gives_up_at_the_deadline_and_never_sleeps_past_it(fake, monkeypatch):
    from gwt_apply.lock import LockHeld, TreeLock, read_lock
    c = Client("https://gw.example", "u", "pw", dry_run=False, session=fake)
    TreeLock(c, "run-holder").acquire()
    clock, slept = _lock_clock(monkeypatch)
    mine = TreeLock(c, "run-mine")
    assert mine.wait_free(25, poll=10) is False
    assert slept == [10, 10, 5], "the last sleep is cut to the time left"
    with pytest.raises(LockHeld, match="run-holder"):
        mine.acquire()
    assert read_lock(c)["run"] == "run-holder"


def test_wait_free_does_not_wait_for_an_expired_lock_or_an_empty_tree(fake, monkeypatch):
    from gwt_apply.lock import TreeLock
    c = Client("https://gw.example", "u", "pw", dry_run=False, session=fake)
    mine = TreeLock(c, "run-mine")
    clock, slept = _lock_clock(monkeypatch)
    assert mine.wait_free(60) is True and slept == []
    TreeLock(c, "run-dead", ttl=5).acquire()
    clock[0] += 6
    assert mine.wait_free(60) is True and slept == []
    assert mine.wait_free(0) is True


def test_wait_free_does_not_wait_for_a_lock_that_is_already_its_own(fake, monkeypatch):
    from gwt_apply.lock import TreeLock
    c = Client("https://gw.example", "u", "pw", dry_run=False, session=fake)
    mine = TreeLock(c, "run-mine")
    mine.acquire()
    clock, slept = _lock_clock(monkeypatch)
    assert mine.wait_free(30) is True and slept == [], "an earlier try that made the lock is not a holder to wait for"


def test_wait_free_stops_waiting_when_the_lease_ends_even_if_time_is_left(fake, monkeypatch):
    from gwt_apply.lock import TreeLock
    c = Client("https://gw.example", "u", "pw", dry_run=False, session=fake)
    TreeLock(c, "run-holder", ttl=15).acquire()
    clock, slept = _lock_clock(monkeypatch)
    assert TreeLock(c, "run-mine").wait_free(600, poll=10) is True
    assert slept[0] == 10 and len(slept) == 2 and slept[1] == pytest.approx(5, abs=0.5), "never sleeps past the lease"


def test_cli_wait_lock_waits_for_the_holder_then_applies(fake, tmp_path, env, monkeypatch, capsys):
    from gwt_apply.lock import LOCK_HANDLE, TreeLock
    holder = TreeLock(Client("https://gw.example", "u", "pw", dry_run=False, session=fake), "run-busy")
    holder.acquire()
    _lock_clock(monkeypatch, lambda clock, slept: holder.release() if len(slept) == 2 else None)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    assert main([str(p), "--apply", "--wait-lock", "300"]) == 0
    err = capsys.readouterr().err
    assert err.count("waiting for run run-busy") == 2
    assert LOCK_HANDLE not in fake.store["notes"]
    assert len(fake.store["notes"]) == 1


def test_cli_wait_lock_that_runs_out_stops_as_before_and_writes_nothing(fake, tmp_path, env, monkeypatch, capsys):
    from gwt_apply.lock import TreeLock
    TreeLock(Client("https://gw.example", "u", "pw", dry_run=False, session=fake), "run-busy").acquire()
    _lock_clock(monkeypatch)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    before = len(fake.writes())
    assert main([str(p), "--apply", "--wait-lock", "20"]) == 1
    assert "another apply holds this tree: run run-busy" in capsys.readouterr().err
    assert fake.writes()[before:] == []


def test_wait_lock_is_refused_without_apply_with_break_lock_and_when_negative(tmp_path, env, capsys):
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": R, "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    for flags, why in ((["--wait-lock", "5"], "goes with --apply"),
                       (["--apply", "--wait-lock", "5", "--break-lock"], "do not mix"),
                       (["--apply", "--wait-lock", "-1"], "0 or more")):
        with pytest.raises(SystemExit) as exc:
            main([str(p)] + flags)
        assert exc.value.code == 2 and why in capsys.readouterr().err
    # a --revert in its own valid form (a log and --pre, no change list): only the --wait-lock guard stops it
    with pytest.raises(SystemExit) as exc:
        main(["--revert", "run.jsonl", "--pre", "pre.json", "--apply", "--wait-lock", "5"])
    assert exc.value.code == 2 and "a --revert takes the lock at once" in capsys.readouterr().err


def _scan_op(scan):
    return [{"op": "add_media", "key": "m-acta", "ruling": R, "file": str(scan), "path": "actas/baptism-1890.jpg",
             "attach": [{"person": "I0001"}]}]


def test_an_uploaded_file_is_read_back_and_a_match_is_done(fake, scan):
    res = run(fake, _scan_op(scan))
    assert res[0].status == "done", res[0].actions
    handle = stable_handle("m-acta")
    assert fake.calls.count(("GET", f"/api/media/{handle}/file")) == 1
    assert "file: uploaded" in res[0].actions


def test_a_short_file_on_the_server_is_an_error_naming_both_sizes(fake, scan):
    fake.file_read_as = lambda b: b[:-3]
    res = run(fake, _scan_op(scan))
    assert res[0].status == "error"
    n = len(scan.read_bytes())
    assert f"the server holds {n - 3} bytes, the file has {n}" in "\n".join(res[0].actions)


def test_a_file_of_the_same_size_but_other_bytes_is_an_error(fake, scan):
    fake.file_read_as = lambda b: b[:-1] + bytes([b[-1] ^ 1])
    res = run(fake, _scan_op(scan))
    assert res[0].status == "error"
    assert "same size but another MD5" in "\n".join(res[0].actions)


def test_a_failed_read_back_is_an_error_not_a_pass(fake, scan):
    fake.file_read_status = 404
    res = run(fake, _scan_op(scan))
    assert res[0].status == "error"
    assert "reading it back gave HTTP 404" in "\n".join(res[0].actions)


def test_a_dry_run_reads_no_file_back(fake, scan):
    res = run(fake, _scan_op(scan), dry_run=True)
    assert res[0].status == "done" and "file: would upload" in res[0].actions
    assert not [c for c in fake.calls if c[0] == "GET" and c[1].endswith("/file")]


def test_a_file_already_on_the_server_is_not_read_back(fake, scan):
    import hashlib
    handle = stable_handle("m-acta")
    data = scan.read_bytes()
    fake.add("media", {"handle": handle, "path": "actas/baptism-1890.jpg", "checksum": hashlib.md5(data).hexdigest()})
    fake.files[handle] = data
    res = run(fake, _scan_op(scan))
    assert "file: file already on server" in res[0].actions
    assert not [c for c in fake.calls if c[0] == "GET" and c[1].endswith("/file")]


def test_link_event_cannot_silently_change_a_role(fake):
    fake.add('events', dict(handle='other-event', type='Marriage'))
    fake.store['people']['anna']['event_ref_list'] = [{'ref': 'other-event', 'role': 'Primary'}]
    op = dict(op='link_event', key='witness', ruling=R, person='I0001', event='E0001', role='Witness')
    result = run(fake, [op])[0]
    assert result.status == 'conflict' and 'Primary' in result.actions[-1]
    assert not fake.writes()


def test_unlink_spouse_whose_family_write_lost_its_answer_still_writes_the_reason(fake):
    _spouses(fake)
    fake.store["people"]["rick"]["family_list"] = []  # one-sided: only the family names him
    fake.drop_after = ("PUT", "/api/families/", 0)  # the family write lands, its answer is lost
    res = run(fake, [_spouse_op()])
    assert res[0].status == "done", res[0].actions
    assert any(a.startswith("answer lost on try 1: PUT /families/fam") for a in res[0].actions), res[0].actions
    assert not fake.store["families"]["fam"].get("father_handle")
    notes = [fake.store["notes"][h]["text"]["string"] for h in fake.store["people"]["rick"].get("note_list") or []]
    assert notes == ["[unlinked as spouse from Family F0001] the marriage entry names another husband"], res[0].actions




def test_a_source_merge_with_a_lost_answer_still_moves_cached_citations_for_the_next_merge():
    fake = _source_fixture()
    fake.add("sources", {"handle": "s3", "title": "Parish register, book 3 (copy)", "author": "", "pubinfo": "",
                         "abbrev": ""})  # S0003
    fake.drop_after = ("POST", "/api/sources/s1/merge/s2")  # S0002 into S0001 lands, its answer is lost
    first = dict(SRC_OP)
    second = {"op": "merge_source", "key": "ms2", "ruling": R, "winner": "S0003", "loser": "S0001",
              "reason": "the copy is the same register"}
    res = run(fake, [first, second])
    assert [r.status for r in res] == ["done", "done"], [r.actions for r in res]
    text = "\n".join(res[1].actions)
    for cit in ("C0001", "C0002", "C0003"):  # C0002 and C0003 cited S0002 when the list was read
        assert f"Citation {cit}" in text and "cites S0003 instead of S0001" in text, text
    assert {c["source_handle"] for c in fake.store["citations"].values()} == {"s3"}


def test_a_rename_after_an_unconfirmed_rename_to_the_same_title_is_a_conflict(fake):
    fake.add("sources", {"handle": "s1", "title": "Parish books, baptisms", "author": "Parish of Example"})
    fake.add("sources", {"handle": "s2", "title": "Parish books, marriages", "author": "Parish of Example"})
    first = {"op": "update_source", "key": "u1", "ruling": R, "source": "S0002", "set": {"title": "Parish books"},
             "expect": "Parish books, baptisms"}
    second = dict(first, key="u2", source="S0003", expect="Parish books, marriages")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, session=fake)
    client.login()
    real = client.get_live

    def get_live(cls, handle, **kw):  # every read of s1 after its PUT still serves the old title
        got = real(cls, handle, **kw)
        if cls == "Source" and handle == "s1" and got and got["title"] == "Parish books":
            return {**got, "title": "Parish books, baptisms"}
        return got
    client.get_live = get_live
    applier = Applier(client, retries=1, retry_wait=0)
    applier.continue_on_conflict = True
    res = applier.run([first, second])
    assert res[0].status == "error" and "readback differs" in res[0].actions[-1], res[0].actions
    assert res[1].status == "conflict" and "S0002 already has the title" in res[1].actions[-1], res[1].actions
    assert fake.store["sources"]["s2"]["title"] == "Parish books, marriages"


# A server can compute date fields and maintain both sides of a family link on PUT.
@pytest.mark.parametrize("wrong_day", [False, True])
def test_event_date_readback_checks_the_date_not_derived_fields(fake, wrong_day):
    fake.add("events", {"handle": "event", "type": "Birth", "date": parse_date("1800"), "year": 1800})
    request = fake.request

    def normalize(method, url, **kwargs):
        response = request(method, url, **kwargs)
        if method == "PUT" and "/events/" in url:
            event = fake.store["events"]["event"]
            event["year"] = 1810
            event["date"].update(year=1810, sortval=1234, format=None)
            if wrong_day:
                event["date"]["dateval"][0] = 7
        return response

    fake.request = normalize
    client = Client("https://gw.example", "u", "pw", session=fake, dry_run=False)
    client.readback_waits = ()
    op = {"op": "update_event", "key": "correct-date", "ruling": R, "event": "E0001", "set": {"date": "1810-02-03"}}
    result = Applier(client).run([op])[0]
    assert result.status == ("error" if wrong_day else "done"), result.actions
    if wrong_day:
        assert "readback differs" in result.actions[-1]


def test_empty_spouse_readback_still_attaches_reason(fake):
    _spouses(fake)
    original = fake._family_refs

    def normalize(old, new):
        original(old, new)
        if new["father_handle"] is None:
            new["father_handle"] = ""
            fake.store["people"]["rick"]["family_list"].clear()

    fake._family_refs = normalize
    client = Client("https://gw.example", "u", "pw", session=fake, dry_run=False)
    client.readback_waits = ()
    result = Applier(client).run([_spouse_op()])[0]
    assert result.status == "done", result.actions
    assert fake.store["people"]["rick"]["note_list"] == [stable_handle("u-rick#unlinked")]


def test_spouse_reason_survives_restart_after_family_put(fake, env, tmp_path, monkeypatch):
    _spouses(fake)
    path = _changes(tmp_path, [_spouse_op()])
    log = str(tmp_path / "unlink.jsonl")
    request = fake.request

    def cut(method, url, **kwargs):
        if method == "POST" and url.endswith("/objects/") and kwargs["json"][0]["handle"] == stable_handle("u-rick#unlinked"):
            return Resp(400, {})
        response = request(method, url, **kwargs)
        if method == "PUT" and "/families/" in url:
            fake.store["people"]["rick"]["family_list"].clear()
        return response

    monkeypatch.setattr(fake, "request", cut)
    assert main([str(path), "--apply", "--log", log]) == 1
    assert not fake.store["people"]["rick"]["family_list"]
    monkeypatch.setattr(fake, "request", request)
    assert main([str(path), "--verify", "--log", log]) == 1
    assert main([str(path), "--apply", "--log", log]) == 0
    assert fake.store["people"]["rick"]["note_list"] == [stable_handle("u-rick#unlinked")]
    assert main([str(path), "--verify", "--log", log]) == 0


@pytest.mark.parametrize("finish", ["merge", "delete"])
@pytest.mark.parametrize("verify", [False, True])
def test_update_before_later_removal_is_not_replayed(finish, verify):
    fake = MergingFake()
    for h in ("keep", "drop"):
        fake.add("people", {"handle": h, "primary_name": {"first_name": h}})
    op = {"op": "update_person", "key": "edit", "ruling": R, "person": "I0002", "set": {"first_name": "Corrected"}}
    end = (_merge("Person", "finish", "I0001", "I0002") if finish == "merge" else
           {"op": "delete", "key": "finish", "ruling": R, "object": {"person": "I0002"}, "expect_unreferenced": True})
    ops = [op, end]
    assert validate(ops) == []
    assert [r.status for r in run(fake, ops)] == ["done", "done"]
    writes = len(fake.writes())
    client = Client("https://gw.example", "u", "pw", session=fake, dry_run=verify)
    result = Applier(client, verify=verify, landed=frozenset() if verify else {"edit", "finish"}).run(ops)
    assert [r.status for r in result] == ["skip", "skip"], [r.actions for r in result]
    assert len(fake.writes()) == writes
    assert fake.store["people"]["keep"]["primary_name"]["first_name"] == "keep"


@pytest.mark.parametrize("exact_path", [True, False])
def test_corrected_copy_resumes_unchanged_removals_with_explicit_log(fake, tmp_path, env, exact_path):
    fake.add("notes", {"handle": "old"})
    fake.store["people"]["anna"]["note_list"] = ["old"]
    ops = [{"op": "detach", "key": "detach", "ruling": R, "target": {"person": "I0001"}, "object": {"note": "N0001"}},
           {"op": "delete", "key": "remove", "ruling": R, "object": {"note": "N0001"}, "expect_unreferenced": True}]
    path = _changes(tmp_path, ops)
    log = str(tmp_path / "cleanup.jsonl")
    assert main([str(path), "--apply", "--log", log]) == 0
    if exact_path:
        saved, = tmp_path.glob("cleanup.*.jsonl")
        log = str(saved)
    path.unlink()
    copy = _changes(tmp_path, ops + [{"op": "add_tag", "key": "last", "ruling": R,
                                         "target": {"person": "I0001"}, "name": "reviewed"}], "copy.jsonl")
    assert main([str(copy), "--apply", "--log", log]) == 0
    changed = _changes(tmp_path, [dict(ops[1], object={"note": "N0999"})], "different.jsonl")
    assert main([str(changed), "--apply", "--log", log]) == 1


def test_already_linked_siblings_do_not_block_preflight_on_resume(fake):
    from gwt_apply.dupes import preflight

    fake.add("people", {"handle": "older", "primary_name": {"first_name": "Test One",
                                                            "surname_list": [{"surname": "Sample"}]}})
    ops = [{"op": "add_person", "key": "younger", "ruling": R, "first_name": "Test Two", "surname": "Sample"},
           {"op": "add_family", "key": "parents", "ruling": R, "mother": "I0001", "children": ["I0002", "key:younger"]}]
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
    assert [r.status for r in run(fake, ops)] == ["done", "done"]
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
    # A third child who hasn't been added must still be checked against both siblings.
    other = [dict(ops[0], key="third", first_name="Test Three"), dict(ops[1], children=["key:third"])]
    assert len(preflight(other, Client("https://gw.example", "u", "pw", session=fake))) == 2


def test_single_parent_reuse_refuses_a_second_marriage(fake):
    fake.add("events", {"handle": "first", "type": "Marriage", "date": parse_date("1810")})
    fake.add("families", {"handle": "old", "mother_handle": "anna",
                          "event_ref_list": [{"ref": "first", "role": "Family"}]})
    ops = [{"op": "add_family", "key": "another", "ruling": R, "mother": "I0001"},
           {"op": "add_event", "key": "second", "ruling": R, "family": "key:another", "type": "Marriage", "date": "1820"}]
    result = run(fake, ops)
    assert result[-1].status == "conflict" and "Marriage" in result[-1].actions[-1]
    assert not fake.writes()
    assert [r.status for r in run(fake, [ops[0], dict(ops[1], date="1810")])] == ["skip", "skip"]


def test_auto_family_merge_cannot_take_a_reassigned_family_id():
    fake = AutoFamilyMergeFake()
    _twin_couples(fake)
    run(fake, TWIN_OPS)
    fake.add("families", {"handle": "replacement", "gramps_id": "F0002", "father_handle": "dad"})
    count = len(fake.writes())
    result = run(fake, TWIN_OPS)
    assert result[-1].status == "conflict"
    assert len(fake.writes()) == count and "replacement" in fake.store["families"]


def test_family_merge_recognizes_the_servers_merged_id():
    fake = MergingFake()
    fake.add("families", {"handle": "survivor",
                          "attribute_list": [{"type": "Merged Gramps ID", "value": "F0002"}]})
    assert run(fake, TWIN_OPS[2:])[0].status == "skip"
    assert not fake.writes()


def test_single_parent_guard_survives_confirmed_prefix(fake):
    fake.add("events", {"handle": "first", "type": "Marriage", "date": parse_date("1810")})
    fake.add("families", {"handle": "old", "mother_handle": "anna",
                          "event_ref_list": [{"ref": "first", "role": "Family"}]})
    ops = [{"op": "add_family", "key": "reused", "ruling": R, "mother": "I0001"},
           {"op": "add_event", "key": "new", "ruling": R, "family": "key:reused", "type": "Marriage", "date": "1820"}]
    client = Client("https://gw.example", "u", "pw", session=fake, dry_run=False)
    result = Applier(client, keymap={"reused": "old"}).run(ops, resume=1)
    assert result[-1].status == "conflict"
    assert not fake.writes()


def test_two_stored_child_keys_still_check_for_exact_namesakes(fake):
    from gwt_apply.dupes import preflight

    ops = [{"op": "add_person", "key": "child-one", "ruling": R, "first_name": "Test One", "surname": "Sample"},
           {"op": "add_person", "key": "child-two", "ruling": R, "first_name": "Test Two", "surname": "Sample"},
           {"op": "add_family", "key": "parents", "ruling": R, "mother": "I0001",
            "children": ["key:child-one", "key:child-two"]}]
    assert [r.status for r in run(fake, ops)] == ["done"] * 3
    client = Client("https://gw.example", "u", "pw", session=fake)
    assert preflight(ops, client) == []
    ops[1]["first_name"] = "Test One"
    assert "same name" in preflight(ops, client)[0]


def test_explicit_log_keeps_complete_records_before_a_torn_tail(fake, env, tmp_path):
    fake.add("notes", {"handle": "old"})
    op = {"op": "delete", "key": "remove", "ruling": R, "object": {"note": "N0001"}, "expect_unreferenced": True}
    path = _changes(tmp_path, [op])
    assert main([str(path), "--apply", "--log", str(tmp_path / "cleanup.jsonl")]) == 0
    saved, = tmp_path.glob("cleanup.*.jsonl")
    with saved.open("ab") as log:
        log.write(b'{"event": "op", "key": ')
    assert main([str(path), "--log", str(saved)]) == 0


@pytest.mark.parametrize("kind", ["association", "child_ref"])
@pytest.mark.parametrize("field", ["note_list", "citation_list"])
def test_resume_nested_dedupe_uses_the_reference(fake, kind, field):
    fake.add("people", {"handle": "relative"})
    link = {"ref": "relative", field: ["one", "one", "two"]}
    if kind == "association":
        target = {kind: {"person": "I0001", "target": "I0002"}}
        link["rel"] = "Friend"
        fake.store["people"]["anna"]["person_ref_list"] = [link]
        ns, handle, refs = "people", "anna", "person_ref_list"
    else:
        target = {kind: {"family": "F0001", "child": "I0002"}}
        fake.add("families", {"handle": "parent", "mother_handle": "anna", "child_ref_list": [link]})
        ns, handle, refs = "families", "parent", "child_ref_list"
    ops = [{"op": "dedupe_list", "key": "cleanup", "ruling": R, "target": target, "list": field}]
    assert validate(ops) == []
    result = run(fake, ops)[0]
    assert result.status == "done", result.actions
    assert fake.store[ns][handle][refs][0][field] == ["one", "two"]
    assert run(fake, ops)[0].status == "skip"


@pytest.mark.parametrize("verify", [True, False])
def test_resume_unlink_checks_full_reason(fake, env, tmp_path, verify):
    _spouses(fake)
    path = _changes(tmp_path, [_spouse_op()])
    assert main([str(path), "--apply"]) == 0
    assert main([str(path), "--verify"]) == 0
    note = fake.store["notes"][stable_handle("u-rick#unlinked")]
    note["text"]["string"] = _spouse_op()["reason"]  # lost the family prefix
    assert main([str(path), "--verify" if verify else "--apply"]) == 1
    assert note["text"]["string"] == _spouse_op()["reason"]


def test_resume_auto_merge_rechecks_cached_family_after_lost_answer():
    fake = AutoFamilyMergeFake()
    _twin_couples(fake)
    fake.drop_after = ("POST", "/api/people/mum/merge/mum2")
    client = Client("https://gw.example", "u", "pw", session=fake, dry_run=False)
    assert client.handle_for_gramps_id("Family", "F0002") == "f2"
    result = Applier(client, retries=2, retry_wait=0).run(TWIN_OPS)
    assert [r.status for r in result] == ["done", "done", "skip"], [r.actions for r in result]
    assert result[1].answer_lost


def test_resume_pair_is_not_proof_of_transfer():
    fake = MergingFake()
    _twin_couples(fake)
    assert [r.status for r in run(fake, TWIN_OPS[:2])] == ["done", "done"]
    # Reproduce the recorded prediction and an independent deletion.
    note = fake.store["notes"][stable_handle("m-mum#merge")]
    note["text"]["string"] += "\nFamily pair: F0001 F0002 f1 f2"
    del fake.store["families"]["f2"]
    for verify in (True, False):
        client = Client("https://gw.example", "u", "pw", session=fake, dry_run=verify)
        result = Applier(client, verify=verify).run(TWIN_OPS)
        assert result[-1].status == "conflict", result[-1].actions


@pytest.mark.parametrize("source", ["elsewhere", "unknown"])
def test_resume_edited_copy_requires_same_deployment(fake, env, tmp_path, monkeypatch, source):
    fake.add("notes", {"handle": "old"})
    op = {"op": "delete", "key": "remove", "ruling": R, "object": {"note": "N0001"}, "expect_unreferenced": True}
    original = _changes(tmp_path, [op])
    log = str(tmp_path / "deploy.jsonl")
    assert main([str(original), "--apply", "--log", log]) == 0
    saved, = tmp_path.glob("deploy.*.jsonl")
    if source == "elsewhere":
        monkeypatch.setenv("GWT_URL", "https://other.example")
    else:
        entries = _lines(saved)
        entries[0].pop("deployment_sha256", None)
        saved.write_text("".join(json.dumps(e) + "\n" for e in entries))
    edited = _changes(tmp_path, [op, {"op": "add_tag", "key": "later", "ruling": R,
                                      "target": {"person": "I0001"}, "name": "checked"}], "edited.jsonl")
    assert main([str(edited), "--log", log]) == 1


def test_resume_sibling_exception_is_bound_to_the_requested_family(fake):
    from gwt_apply.dupes import preflight

    fake.add("people", {"handle": "older", "primary_name": {"first_name": "Test One",
                                                            "surname_list": [{"surname": "Sample"}]}})
    ops = [{"op": "add_person", "key": "young", "ruling": R, "first_name": "Test Two", "surname": "Sample"},
           {"op": "add_family", "key": "intended", "ruling": R, "mother": "I0001",
            "children": ["I0002", "key:young"]}]
    assert run(fake, ops[:1])[0].status == "done"
    fake.add("families", {"handle": "other", "mother_handle": "anna",
                          "child_ref_list": [{"ref": "older"}, {"ref": stable_handle("young")}]})
    fake.add("families", {"handle": stable_handle("intended"), "mother_handle": "anna"})
    problems = preflight(ops, Client("https://gw.example", "u", "pw", session=fake))
    assert len(problems) == 1 and "a parent in common" in problems[0]


def test_resume_sibling_exception_tracks_a_reused_family(fake):
    from gwt_apply.dupes import preflight

    fake.add("people", {"handle": "older", "primary_name": {"first_name": "Test One",
                                                            "surname_list": [{"surname": "Sample"}]}})
    fake.add("families", {"handle": "reused", "mother_handle": "anna"})
    ops = [{"op": "add_person", "key": "young", "ruling": R, "first_name": "Test Two", "surname": "Sample"},
           {"op": "add_family", "key": "parents", "ruling": R, "mother": "I0001",
            "children": ["I0002", "key:young"]}]
    assert [r.status for r in run(fake, ops)] == ["done", "done"]
    assert preflight(ops, Client("https://gw.example", "u", "pw", session=fake)) == []
