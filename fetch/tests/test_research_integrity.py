"""Regressions: the Europeana key in error text, the Gazeta error box, a twice-decoded manifest address, and
two writers in one output folder. Offline."""
import argparse
import io
import os

import pytest
import requests

from gwt_fetch import cli, gazeta, iiif, net
from gwt_fetch.store import Store
from test_fetch import FakeClient, Resp, rows

KEY = "SENTINELKEY123"
ERROR_BOX = '<div class="mensajeError"><p>Los valores de b&amp;uacute;squeda enviados son incorrectos.</p></div>'


# ---------------------------------------------------------------- europeana key

class Session:
    """A requests session that answers every GET with one status, or raises."""

    def __init__(self, status=None, error=None):
        self.status, self.error, self.headers = status, error, {}

    def get(self, url, params=None, **kw):
        full = requests.Request("GET", url, params=params).prepare().url
        if self.error:
            raise self.error(f"HTTPSConnectionPool(host='api.europeana.eu', port=443): Max retries exceeded "
                             f"with url: {full.split('europeana.eu', 1)[1]} (Caused by NewConnectionError)")
        r = requests.Response()
        r.status_code, r.url, r.reason, r.raw = self.status, full, "No", io.BytesIO()
        return r


@pytest.mark.parametrize("session", [Session(404), Session(500), Session(error=requests.ConnectionError)],
                         ids=["404", "500", "connection"])
def test_europeana_error_never_prints_the_key(session, monkeypatch, capsys):
    monkeypatch.setenv("EUROPEANA_KEY", KEY)
    monkeypatch.setattr(net.time, "sleep", lambda s: None)
    real = net.Client
    monkeypatch.setattr(net, "Client", lambda delay: real(delay=0, retries=1, session=session))
    assert cli.main(["europeana", "Ferrol"]) == 2
    out, err = capsys.readouterr()
    assert KEY not in out + err
    assert "wskey=***" in err
    last = err.strip().splitlines()[-1]
    assert last.startswith("gwt-fetch: ") and ("404" in last or "500" in last or "ConnectionError" in last)


class Answers:
    """A client whose json() gives one answer."""

    def __init__(self, answer):
        self.answer = answer

    def json(self, url, **kw):
        return self.answer


REFUSALS = ["wskey={key}", "Invalid API key: {key}", "No such key ({quoted}) for wskey={quoted}&query=x"]


@pytest.mark.parametrize("said", REFUSALS)
def test_an_answer_that_repeats_the_key_is_shown_without_it(said, monkeypatch, capsys):
    from urllib.parse import quote
    monkeypatch.setenv("EUROPEANA_KEY", KEY)
    said = said.format(key=KEY, quoted=quote(KEY, safe=""))
    monkeypatch.setattr(net, "Client", lambda delay: Answers({"success": False, "error": said}))
    assert cli.main(["europeana", "Ferrol"]) == 1
    out, err = capsys.readouterr()
    assert KEY not in out + err and quote(KEY, safe="") not in out + err
    assert err.startswith("gwt-fetch: Europeana says: ") and "***" in err


def test_europeana_run_itself_cuts_the_key_from_the_refusal(monkeypatch):
    from argparse import Namespace
    from gwt_fetch import europeana
    monkeypatch.setenv("EUROPEANA_KEY", KEY)
    args = Namespace(rows=5, provider="any", query="Ferrol", data_provider=None, country=None, year_from=None,
                     year_to=None, iiif_only=False)
    with pytest.raises(SystemExit) as stop:
        europeana.run(args, Answers({"success": False, "error": f"Invalid API key: {KEY}"}))
    assert stop.value.code == "gwt-fetch: Europeana says: Invalid API key: ***"


def test_any_command_that_stops_with_a_message_has_the_key_cut_out(monkeypatch, capsys):
    from gwt_fetch import europeana
    monkeypatch.setenv("EUROPEANA_KEY", KEY)

    def stop(args, client):
        raise SystemExit(f"gwt-fetch: gave up on https://api.europeana.eu/record/v2/search.json?wskey={KEY}&rows=1")

    monkeypatch.setattr(europeana, "run", stop)
    assert cli.main(["europeana", "Ferrol"]) == 1
    out, err = capsys.readouterr()
    assert KEY not in out + err and err == "gwt-fetch: gave up on https://api.europeana.eu/record/v2/search.json?wskey=***&rows=1\n"


def test_a_command_that_stops_with_a_code_keeps_its_code(monkeypatch, capsys):
    from gwt_fetch import europeana
    monkeypatch.setenv("EUROPEANA_KEY", KEY)

    def stop(args, client):
        raise SystemExit(7)

    monkeypatch.setattr(europeana, "run", stop)
    with pytest.raises(SystemExit) as stopped:
        cli.main(["europeana", "Ferrol"])
    assert stopped.value.code == 7 and capsys.readouterr().err == ""


def test_redact_cuts_the_key_in_any_spelling(monkeypatch):
    monkeypatch.setenv("EUROPEANA_KEY", "k/e+y 12")
    assert cli.redact("for url: https://x/search.json?WSKEY=abc&query=x") == "for url: https://x/search.json?WSKEY=***&query=x"
    assert cli.redact("params {'wskey': 'k/e+y 12'}") == "params {'wskey': '***'}"
    assert cli.redact("sent k%2Fe%2By%2012 and k%2Fe%2By+12") == "sent *** and ***"
    monkeypatch.setenv("EUROPEANA_KEY", "ab")
    assert cli.redact("a table about absent pages") == "a table about absent pages"


# ---------------------------------------------------------------- gazeta

def gazeta_args(**kw):
    base = dict(action="search", text="x", title=None, date_from=None, date_to=None, gazette=None, limit=5)
    return argparse.Namespace(**{**base, **kw})


def test_gazeta_error_box_is_an_error_and_not_zero_results(capsys):
    client = FakeClient({gazeta.SEARCH: Resp(ERROR_BOX)})
    assert gazeta.run(gazeta_args(), client) == 2
    cap = capsys.readouterr()
    assert "refused" in cap.err and "result(s)" not in cap.err and cap.out == ""


@pytest.mark.parametrize("dates", [{"date_from": "1870"}, {"date_to": "09/02/1870"},
                                   {"date_from": "1871-01-01", "date_to": "1870-01-01"}])
def test_gazeta_refuses_a_date_the_form_would_quietly_drop(dates, capsys):
    client = FakeClient({gazeta.SEARCH: Resp("<html></html>")})
    assert gazeta.run(gazeta_args(**dates), client) == 2
    assert client.calls == []
    cap = capsys.readouterr()
    assert cap.out == "" and "result(s)" not in cap.err


def test_gazeta_search_with_good_dates_still_reports_its_rows(capsys):
    client = FakeClient({gazeta.SEARCH: Resp("<html>nada</html>")})
    assert gazeta.run(gazeta_args(date_from="1870-01-01", date_to="1870-12-31"), client) == 0
    assert "0 result(s)" in capsys.readouterr().err


# ---------------------------------------------------------------- iiif

@pytest.mark.parametrize("name", ["manifest", "iiif-content", "manifestUrl"])
def test_a_manifest_address_in_a_viewer_link_is_decoded_once(name):
    manifest = "https://m.example/iiif/a%2Fb/manifest?next=1%262"
    viewer = "https://viewer.example/x?" + requests.compat.urlencode({name: manifest})
    assert iiif.resolve(viewer, FakeClient({}))[0] == manifest


# ---------------------------------------------------------------- store

def parts(folder):
    return [p.name for p in folder.iterdir() if p.name.endswith(".part")]


def test_a_file_another_run_finished_meanwhile_is_never_replaced(tmp_path):
    ours, theirs = Store(tmp_path), Store(tmp_path)

    def chunks():
        yield b"ours"
        theirs.write("0001_a", [b"theirs"], "image/jpeg", "a", "http://i/1", "http://m")

    final = ours.write("0001_a", chunks(), "image/jpeg", "a", "http://i/1", "http://m")
    assert final.read_bytes() == b"theirs"
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_a.jpg"]
    assert parts(tmp_path) == []


def test_each_write_has_its_own_part_file_that_is_not_a_finished_scan(tmp_path):
    store, seen = Store(tmp_path), []

    def chunks():
        yield b"one"
        seen.extend(parts(tmp_path))
        assert store.find("0001_a") is None

    store.write("0001_a", chunks(), "image/jpeg", "a", "http://i/1", "http://m")
    assert len(seen) == 1 and seen[0] != "0001_a.jpg.part"
    assert parts(tmp_path) == []


def test_a_write_that_fails_leaves_no_part_file(tmp_path):
    store = Store(tmp_path)

    def chunks():
        yield b"half"
        raise OSError("connection cut")

    with pytest.raises(OSError):
        store.write("0001_a", chunks(), "image/jpeg", "a", "http://i/1", "http://m")
    assert [p.name for p in tmp_path.iterdir()] == []


def test_a_saved_file_keeps_the_mode_of_an_ordinary_new_file(tmp_path):
    plain = tmp_path / "plain"
    plain.write_bytes(b"x")
    saved = Store(tmp_path).write("0001_a", [b"one"], "image/jpeg", "a", "http://i/1", "http://m")
    assert oct(saved.stat().st_mode) == oct(plain.stat().st_mode)


def test_the_header_is_written_once_and_rows_wait_for_the_lock(tmp_path):
    fcntl = pytest.importorskip("fcntl")
    first, second = Store(tmp_path), Store(tmp_path)  # both opened before the manifest exists
    first.write("0001_a", [b"one"], "image/jpeg", "a", "http://i/1", "http://m")
    second.write("0002_b", [b"two"], "image/jpeg", "b", "http://i/2", "http://m")
    assert (tmp_path / "manifest.tsv").read_text().count("file\tlabel") == 1
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_a.jpg", "0002_b.jpg"]
    other = os.open(tmp_path, os.O_RDONLY)
    try:
        with first._lock():
            with pytest.raises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)  # released when the block ends
    finally:
        os.close(other)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["0001_a.jpg", "0002_b.jpg", "manifest.tsv"]


def test_a_manifest_that_holds_only_its_header_gets_no_second_header(tmp_path):
    (tmp_path / "manifest.tsv").write_text("file\tlabel\timage_url\tmanifest_url\tsha256\tfetched_at\n")
    Store(tmp_path).write("0001_a", [b"one"], "image/jpeg", "a", "http://i/1", "http://m")
    assert (tmp_path / "manifest.tsv").read_text().count("file\tlabel") == 1
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_a.jpg"]


def test_a_file_another_store_recorded_meanwhile_keeps_its_one_row(tmp_path):
    first, second = Store(tmp_path), Store(tmp_path)  # both opened before either writes
    saved = first.write("one", [b"1"], "image/jpeg", "a", "http://i/1", "http://m")
    assert second.done("one", "another label", "http://i/other", "http://m") == saved
    assert [(r["file"], r["label"]) for r in rows(tmp_path / "manifest.tsv")] == [("one.jpg", "a")]
    assert second.rows["one.jpg"]["label"] == "a"  # the row that is in the manifest, not the one it would have added
    assert second.done("one", "another label", "http://i/other", "http://m") == saved
    assert len(rows(tmp_path / "manifest.tsv")) == 1


@pytest.mark.parametrize("label", ["a", "b"])
def test_two_stores_that_find_one_unrecorded_file_give_it_one_row(tmp_path, label):
    (tmp_path / "one.jpg").write_bytes(b"1")  # a run died between the rename and the row
    first, second = Store(tmp_path), Store(tmp_path)
    first.done("one", "a", "http://i/1", "http://m")
    second.done("one", label, "http://i/1", "http://m")
    assert [(r["file"], r["label"]) for r in rows(tmp_path / "manifest.tsv")] == [("one.jpg", "a")]


def test_a_name_downloaded_again_after_its_file_was_deleted_gets_the_new_checksum(tmp_path):
    import hashlib
    for other in (False, True):  # the same store, then a store made after the first file had its row
        folder = tmp_path / str(other)
        store = Store(folder)
        one = store.write("scan", [b"one"], "image/jpeg", "a", "http://i/1", "http://m")
        one.unlink()
        if other:
            store = Store(folder)
        two = store.write("scan", [b"two"], "image/jpeg", "b", "http://i/2", "http://m")
        assert two == one and two.read_bytes() == b"two"
        written = rows(folder / "manifest.tsv")
        assert [(r["file"], r["sha256"]) for r in written] == [
            ("scan.jpg", hashlib.sha256(b"one").hexdigest()), ("scan.jpg", hashlib.sha256(b"two").hexdigest())]
        for seen in (store.rows, Store(folder).rows):  # the last row for a name is the one a reader takes
            assert (seen["scan.jpg"]["sha256"], seen["scan.jpg"]["label"]) == (hashlib.sha256(b"two").hexdigest(), "b")
        assert store.done("scan", "c", "http://i/3", "http://m") == two  # a file that is there adds no row
        assert len(rows(folder / "manifest.tsv")) == 2


def test_done_repairs_stale_checksum_when_redownload_died_before_append(tmp_path, monkeypatch):
    import hashlib
    store = Store(tmp_path)
    one = store.write("scan", [b"one"], "image/jpeg", "a", "http://i/1", "http://m")
    one.unlink()
    monkeypatch.setattr(store, "_append", lambda _row: (_ for _ in ()).throw(OSError("killed after rename")))
    with pytest.raises(OSError):
        store.write("scan", [b"two"], "image/jpeg", "a", "http://i/1", "http://m")
    reopened = Store(tmp_path)
    assert reopened.done("scan", "a", "http://i/1", "http://m") == one
    assert reopened.rows["scan.jpg"]["sha256"] == hashlib.sha256(b"two").hexdigest()
    assert len(rows(tmp_path / "manifest.tsv")) == 2


@pytest.mark.parametrize("asked", [("b", "http://i/1", "http://m"), ("a", "http://i/2", "http://m"),
                                   ("a", "http://i/1", "http://n")], ids=["label", "image", "manifest"])
def test_done_never_puts_the_callers_source_on_bytes_another_download_left(tmp_path, asked):
    store = Store(tmp_path)
    store.write("scan", [b"one"], "image/jpeg", "a", "http://i/1", "http://m").write_bytes(b"two")
    before = (tmp_path / "manifest.tsv").read_bytes()
    assert Store(tmp_path).done("scan", *asked) == tmp_path / "scan.jpg"
    assert (tmp_path / "manifest.tsv").read_bytes() == before  # the old checksum still shows that the bytes changed


def test_a_repair_row_describes_the_file_that_is_there_when_the_lock_is_held(tmp_path, monkeypatch):
    import contextlib
    import hashlib
    source = ("a", "http://i/1", "http://m")
    repair, other = Store(tmp_path), Store(tmp_path)
    scan = other.write("scan", [b"one"], "image/jpeg", *source)
    scan.write_bytes(b"two")  # a redownload that died before its row
    real = repair._lock

    @contextlib.contextmanager
    def late():
        scan.unlink()
        other.write("scan", [b"three"], "image/jpeg", *source)  # another run gets the folder first
        with real():
            yield

    monkeypatch.setattr(repair, "_lock", late)
    repair.done("scan", *source)
    assert rows(tmp_path / "manifest.tsv")[-1]["sha256"] == hashlib.sha256(b"three").hexdigest()


@pytest.mark.parametrize("during", [True, False], ids=["while it streams", "before it starts"])
def test_a_run_that_finds_the_file_already_published_learns_its_row(tmp_path, during):
    ours, theirs = Store(tmp_path), Store(tmp_path)

    def publish():
        theirs.write("0001_a", [b"theirs"], "image/jpeg", "a", "http://i/1", "http://m")

    def chunks():
        yield b"ours"
        if during:
            publish()

    if not during:
        publish()
    ours.write("0001_a", chunks(), "image/jpeg", "a", "http://i/1", "http://m")
    assert ours.rows["0001_a.jpg"] == theirs.rows["0001_a.jpg"]


def test_a_long_scan_name_that_the_disk_takes_can_be_written(tmp_path):
    stem = "a" * 251  # with .jpg, the 255 bytes a file name may have
    assert Store(tmp_path).write(stem, [b"1"], "image/jpeg", "a", "http://i/1", "http://m").read_bytes() == b"1"
    assert parts(tmp_path) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root lists any folder")
def test_a_folder_that_may_be_written_but_not_listed_still_takes_a_file(tmp_path):
    out = tmp_path / "out"
    store = Store(out)
    out.chmod(0o300)
    try:
        store.write("one", [b"1"], "image/jpeg", "a", "http://i/1", "http://m")
        assert (out / "one.jpg").read_bytes() == b"1"
        assert [r["file"] for r in rows(out / "manifest.tsv")] == ["one.jpg"]
    finally:
        out.chmod(0o700)


@pytest.mark.parametrize("committed", [False, True], ids=["died before its row", "wrote its row"])
def test_touraine_keeps_its_note_until_the_row_of_the_file_is_there(tmp_path, monkeypatch, committed):
    from gwt_fetch import touraine
    pages = {1: {"url": "https://archives.example/ark:/1/a/00000000-0000-4000-8000-000000000001"}}
    monkeypatch.setattr(touraine, "uuid_of", lambda _page: "u1")
    image, manifest = f"{touraine.BASE}/images/u1.jpg", f"{touraine.BASE}/ark:/{touraine.NAAN}/abc"
    note = tmp_path / ".abc_p0001.provenance"

    class Late(Resp):
        """An image that another run finishes first, while this one streams it."""

        def iter_content(self, size):
            yield b"ours"
            if committed:
                Store(tmp_path).write("abc_p0001", [b"theirs"], "image/jpeg", "page 1", image, manifest)
                note.unlink()  # that run is done with the note both share
            else:
                (tmp_path / "abc_p0001.jpg").write_bytes(b"theirs")

    args = argparse.Namespace(out=str(tmp_path), ark="abc")
    monkeypatch.setattr(touraine, "_get", lambda *_a, **_kw: Late(b"", "image/jpeg"))
    assert touraine._download(args, None, pages, [1]) == 0
    assert note.exists() is not committed
    assert touraine._download(args, None, pages, [1]) == 0  # the next run knows the file and gives it its row
    assert [r["image_url"] for r in rows(tmp_path / "manifest.tsv")] == [image]
    assert (tmp_path / "abc_p0001.jpg").read_bytes() == b"theirs" and not note.exists()


def test_a_new_file_gets_its_row_in_the_lock_that_put_it_in_place(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")
    store, held = Store(tmp_path), []

    def probe(row, real=store._append):
        other = os.open(tmp_path, os.O_RDONLY)
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held.append(False)
        except BlockingIOError:
            held.append(True)
        finally:
            os.close(other)
        real(row)
    monkeypatch.setattr(store, "_append", probe)
    store.write("one", [b"1"], "image/jpeg", "a", "http://i/1", "http://m")
    assert held == [True] and [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["one.jpg"]


def test_a_store_that_writes_reads_the_rows_other_stores_added_first(tmp_path):
    (tmp_path / "found.jpg").write_bytes(b"f")  # a run died between the rename and the row
    first, second = Store(tmp_path), Store(tmp_path)
    second.done("found", "a", "http://i/f", "http://m")
    first.write("new", [b"n"], "image/jpeg", "n", "http://i/n", "http://m")
    first.done("found", "b", "http://i/f", "http://m")  # it has a row: the write above read it
    assert [(r["file"], r["label"]) for r in rows(tmp_path / "manifest.tsv")] == [("found.jpg", "a"), ("new.jpg", "n")]


def test_a_store_alone_reads_the_manifest_once(tmp_path, monkeypatch):
    from gwt_fetch import store as store_module
    Store(tmp_path).write("zero", [b"0"], "image/jpeg", "z", "http://i/0", "http://m")
    read, real = [], store_module.csv.DictReader
    monkeypatch.setattr(store_module.csv, "DictReader", lambda *a, **kw: read.append(1) or real(*a, **kw))
    store = Store(tmp_path)
    for n in ("one", "two", "three"):
        store.write(n, [n.encode()], "image/jpeg", n, "http://i/" + n, "http://m")
    assert read == [1]  # when the store was made: its own rows do not send it back to the file
    Store(tmp_path).write("four", [b"4"], "image/jpeg", "4", "http://i/4", "http://m")
    store.write("five", [b"5"], "image/jpeg", "5", "http://i/5", "http://m")
    assert read == [1, 1, 1]  # the other store, and this one after the other store's row
    monkeypatch.undo()
    names = [r["file"] for r in rows(tmp_path / "manifest.tsv")]
    assert names == ["zero.jpg", "one.jpg", "two.jpg", "three.jpg", "four.jpg", "five.jpg"] and sorted(store.rows) == sorted(names)


# ---------------------------------------------------------------- leads

def test_french_names_with_the_oe_ligature_are_read_whole():
    from gwt_fetch import leads
    text = "ref: SYN-A/001\ndate: 1719-05-09\nparrain Paul Lecœur, marraine Anne Œuvrard Delta"
    assert [(r["name"], r["role"]) for r in leads.extract(text)] == [
        ("Paul Lecœur", "godparent"), ("Anne Œuvrard Delta", "godparent")]
    found = leads.match_names(leads.extract(text), ["Lecœur|Lecoeur"])
    assert [r["match"] for r in found] == ["posible coincidencia", ""]
