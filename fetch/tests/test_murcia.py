"""gwt-fetch murcia: URLs, page ranges, downloads, contact sheet and letter table. Offline."""
import argparse
import io

import pytest

from gwt_fetch import cli, murcia
from test_fetch import rows

Image = pytest.importorskip("PIL.Image")


def jpeg(w=600, h=800, colour="white"):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, "JPEG")
    return buf.getvalue()


class Resp:
    def __init__(self, status=200, ctype="image/jpeg", body=b""):
        self.status_code, self.headers, self.content = status, {"Content-Type": ctype}, body

    @property
    def ok(self):
        return self.status_code < 400


class Client:
    def __init__(self, table):
        self.table, self.seen = table, []

    def get(self, url, **kw):
        self.seen.append(url)
        return self.table.get(url, Resp(404, "text/html"))


def test_book_id_pads_and_rejects():
    assert murcia.book_id("1417464") == "0001417464"
    assert murcia.book_id("0001417464") == "0001417464"
    for bad in ("RD1031", "12", "abc", "12345678901"):
        with pytest.raises(SystemExit):
            murcia.book_id(bad)


def test_page_url_is_the_portal_form():
    assert murcia.page_url("1417464", 96) == (
        "https://archivo.murcia.es/fondos/pdf.raw?query=id:%220001417464%22&page=96&jpeg=true")


def test_pages_ranges_dedupe_and_limits():
    assert murcia.pages_of("5-7,6,10") == [5, 6, 7, 10]
    for bad in (None, "", "0-3", "5-2", "x", "1-500"):
        with pytest.raises(SystemExit):
            murcia.pages_of(bad)


def test_pages_downloads_resumes_and_reports_failures(tmp_path):
    ok = murcia.page_url("1417464", 1)
    client = Client({ok: Resp(body=jpeg())})
    a = argparse.Namespace(id="1417464", pages="1-2", out=str(tmp_path), list=False, page_retries=0)
    assert murcia.run_pages(a, client) == 1            # page 2 is a 404
    assert (tmp_path / "0001417464_0001.jpg").exists()
    assert len(rows(tmp_path / "manifest.tsv")) == 1 and rows(tmp_path / "manifest.tsv")[0]["image_url"] == ok
    client.seen.clear()
    murcia.run_pages(argparse.Namespace(id="1417464", pages="1", out=str(tmp_path), list=False,
                                        page_retries=0), client)
    assert client.seen == []                           # a finished page is not fetched again


def test_a_non_image_answer_is_a_failure_not_a_file(tmp_path):
    url = murcia.page_url("1417464", 1)
    client = Client({url: Resp(200, "text/html", b"<html>login</html>")})
    a = argparse.Namespace(id="1417464", pages="1", out=str(tmp_path), list=False, page_retries=0)
    assert murcia.run_pages(a, client) == 1
    assert not list(tmp_path.glob("*.jpg"))


class Flaky(Client):
    """Answers 504 the first `fail_times` times each URL is asked, then serves the table."""

    def __init__(self, table, fail_times=1):
        super().__init__(table)
        self.fail_times, self.calls = fail_times, {}

    def get(self, url, **kw):
        seen = self.calls.get(url, 0)
        self.calls[url] = seen + 1
        self.seen.append(url)
        if seen < self.fail_times:
            return Resp(504, "text/html")
        return self.table.get(url, Resp(404, "text/html"))


def test_failed_pages_are_retried_and_recover(tmp_path):
    one, two = murcia.page_url("1417464", 1), murcia.page_url("1417464", 2)
    client = Flaky({one: Resp(body=jpeg()), two: Resp(body=jpeg(colour="black"))}, fail_times=1)
    a = argparse.Namespace(id="1417464", pages="1-2", out=str(tmp_path), list=False,
                           page_retries=2, retry_wait=0)
    assert murcia.run_pages(a, client) == 0            # both pages recover on the second round
    assert len(rows(tmp_path / "manifest.tsv")) == 2


def test_pages_that_never_recover_fail_after_the_rounds(tmp_path):
    one = murcia.page_url("1417464", 1)
    client = Flaky({one: Resp(body=jpeg())}, fail_times=99)
    a = argparse.Namespace(id="1417464", pages="1", out=str(tmp_path), list=False,
                           page_retries=2, retry_wait=0)
    assert murcia.run_pages(a, client) == 1
    assert client.calls[one] == 3                      # first pass plus two retry rounds
    assert not list(tmp_path.glob("*.jpg"))


def test_the_error_notice_image_is_retried_not_saved(tmp_path):
    one = murcia.page_url("1417464", 1)
    notice = Resp(body=b"x" * murcia.ERROR_IMAGE_BYTES)   # the archive's 504 notice, served as an image
    client = Flaky({one: notice}, fail_times=0)
    real = Resp(body=jpeg())
    original_get = client.get
    def get(url, **kw):                                   # the notice on the first pass, the scan later
        return original_get(url, **kw) if client.calls.get(url, 0) == 0 else real
    client.get = get
    a = argparse.Namespace(id="1417464", pages="1", out=str(tmp_path), list=False,
                           page_retries=1, retry_wait=0)
    assert murcia.run_pages(a, client) == 0
    assert len(rows(tmp_path / "manifest.tsv")) == 1


def test_an_empty_body_is_a_failure(tmp_path):
    one = murcia.page_url("1417464", 1)
    client = Client({one: Resp(body=b"")})
    a = argparse.Namespace(id="1417464", pages="1", out=str(tmp_path), list=False,
                           page_retries=1, retry_wait=0)
    assert murcia.run_pages(a, client) == 1
    assert not list(tmp_path.glob("*.jpg"))


def test_a_byte_identical_next_page_is_a_gap_not_a_scan(tmp_path):
    one, two = murcia.page_url("1417464", 1), murcia.page_url("1417464", 2)
    client = Client({one: Resp(body=jpeg()), two: Resp(body=jpeg())})   # same bytes twice: the gap signature
    a = argparse.Namespace(id="1417464", pages="1-2", out=str(tmp_path), list=False,
                           page_retries=1, retry_wait=0)
    assert murcia.run_pages(a, client) == 1
    assert len(rows(tmp_path / "manifest.tsv")) == 1                    # only page 1 was saved


def test_sheet_tiles_the_top_of_each_page():
    sheet = murcia.make_sheet({1: jpeg(600, 800), 2: jpeg(600, 800), 3: None}, top=0.25, width=300, cols=2)
    assert sheet.size == (600, 2 * 100)                # 300 wide, top quarter of 600x800 is 600x200 -> 300x100
    with pytest.raises(ValueError):
        murcia.make_sheet({1: jpeg()}, top=0)


def test_sheet_command_marks_missing_pages(tmp_path):
    client = Client({murcia.page_url("1417464", 1): Resp(body=jpeg())})
    out = tmp_path / "s.jpg"
    a = argparse.Namespace(id="1417464", pages="1-2", out=str(out), top=0.2, width=300, cols=6, threads=1)
    assert murcia.run_sheet(a, client) == 1 and out.exists()


def table(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("libro_RD,id_pdf_raw,letra,pagina_inicio,paginas_indice_letra\n"
                 "RD1030,0001417464,S,96,96-97\nRD1031,0001417465,S,70,70-71\n", encoding="utf-8")
    return str(p)


def test_letter_lookup(tmp_path, capsys):
    a = argparse.Namespace(table=table(tmp_path), book="rd1031", letter="s")
    assert murcia.run_letter(a) == 0
    assert capsys.readouterr().out.strip() == "RD1031\t0001417465\tS\t70\t70-71"
    assert murcia.run_letter(argparse.Namespace(table=table(tmp_path), book="RD1031", letter="Z")) == 1


def test_letter_table_needs_its_columns(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        murcia.read_table(str(p))


def test_cli_wiring(tmp_path):
    a = cli.parser().parse_args(["murcia", "letter", table(tmp_path), "RD1030", "S"])
    assert a.cmd == "murcia" and a.action == "letter"
    assert cli.parser().parse_args(["murcia", "sheet", "1417464", "--pages", "1-3", "--out", "s.jpg"]).threads == 1


def test_duplicate_is_still_a_gap_on_resume_but_not_across_nonadjacent_pages(tmp_path):
    urls = [murcia.page_url("1417464", n) for n in (1, 2, 4)]
    client = Client({url: Resp(body=jpeg()) for url in urls})
    args = argparse.Namespace(id="1417464", pages="1", out=tmp_path, list=False, page_retries=0)
    assert murcia.run_pages(args, client) == 0
    args.pages = "2,4"                                            # 4 is not 2's neighbour: it is not compared
    assert murcia.run_pages(args, client) == 1
    assert [row["image_url"] for row in rows(tmp_path / "manifest.tsv")] == [urls[0], urls[2]]


def test_the_second_of_two_missing_scans_in_a_row_is_a_gap_too(tmp_path):
    # the archive serves a copy of the last real page for every missing scan: 2 and 3 both repeat page 1
    urls = [murcia.page_url("1417464", n) for n in (1, 2, 3, 4)]
    client = Client({urls[0]: Resp(body=jpeg()), urls[1]: Resp(body=jpeg()), urls[2]: Resp(body=jpeg()),
                     urls[3]: Resp(body=jpeg(colour="black"))})
    a = argparse.Namespace(id="1417464", pages="1-4", out=str(tmp_path), list=False, page_retries=2, retry_wait=0)
    assert murcia.run_pages(a, client) == 1
    assert [r["image_url"] for r in rows(tmp_path / "manifest.tsv")] == [urls[0], urls[3]]


@pytest.mark.parametrize("action", ["sheet", "pages"])
@pytest.mark.parametrize("status", [302, 403, 429, 200])
def test_unexpected_response_stops_murcia_before_more_pages_or_retries(tmp_path, action, status):
    one = murcia.page_url("1417464", 1)
    client = Client({one: Resp(status, "text/html", b"stop")})
    out = tmp_path if action == "pages" else tmp_path / "sheet.jpg"
    args = cli.parser().parse_args(["murcia", action, "1417464", "--pages", "1-3", "--out", str(out)])
    assert murcia.run(args, client) == 1
    assert client.seen == [one]
    assert not list(tmp_path.iterdir())


def test_sheet_disallows_parallel_requests():
    with pytest.raises(SystemExit):
        cli.parser().parse_args(["murcia", "sheet", "1417464", "--pages", "1-2", "--out", "s.jpg",
                                 "--threads", "2"])


def test_a_page_waits_while_the_page_before_it_has_not_arrived(tmp_path):
    # page 1 fails once; page 2 is the archive's copy of page 1 (a gap). Saved before page 1 arrived,
    # page 2 would pass as a scan; it must wait for page 1 and then be refused.
    one, two = murcia.page_url("1417464", 1), murcia.page_url("1417464", 2)
    client = Flaky({one: Resp(body=jpeg()), two: Resp(body=jpeg())}, fail_times=0)
    original_get = client.get
    def get(url, **kw):
        if url == one and client.calls.get(url, 0) == 0:
            client.calls[url] = 1
            return Resp(504, "text/html")
        return original_get(url, **kw)
    client.get = get
    a = argparse.Namespace(id="1417464", pages="2,1", out=str(tmp_path), list=False, page_retries=2, retry_wait=0)
    assert murcia.run_pages(a, client) == 1
    assert [r["image_url"] for r in rows(tmp_path / "manifest.tsv")] == [one]


def test_a_page_after_a_known_gap_is_not_held_back(tmp_path):
    urls = [murcia.page_url("1417464", n) for n in (1, 2, 3)]
    client = Client({urls[0]: Resp(body=jpeg()), urls[1]: Resp(body=jpeg()), urls[2]: Resp(body=jpeg(colour="black"))})
    a = argparse.Namespace(id="1417464", pages="1-3", out=str(tmp_path), list=False, page_retries=0, retry_wait=0)
    assert murcia.run_pages(a, client) == 1                       # page 2 is a gap
    assert [r["image_url"] for r in rows(tmp_path / "manifest.tsv")] == [urls[0], urls[2]]


def test_sheet_marks_a_copy_of_the_page_before_as_missing(tmp_path, capsys):
    urls = [murcia.page_url("1417464", n) for n in (1, 2, 4)]
    client = Client({url: Resp(body=jpeg()) for url in urls})     # 2 copies 1; 4 is not 2's neighbour
    out = tmp_path / "s.jpg"
    a = argparse.Namespace(id="1417464", pages="1,2,4", out=str(out), top=0.2, width=300, cols=6, threads=1)
    assert murcia.run_sheet(a, client) == 1
    assert "2/3 pages" in capsys.readouterr().err
