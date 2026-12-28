"""Backlog 62, 64, 69, 72, 80, 87, 88. Every address, parish and word here is invented."""
import json
from types import SimpleNamespace

import pytest

from gwt_fetch import cli, locate, net, probe, store, touraine


class Response:
    def __init__(self, status=200, content=b"", ctype="application/json"):
        self.status_code, self.content = status, content
        self.headers = {"Content-Type": ctype}
        self.text = content.decode("utf-8", "replace")

    def close(self):
        pass


class Session:
    def __init__(self, answer):
        self.headers, self.answer, self.calls = {}, answer, []

    def get(self, url, **kw):
        self.calls.append(url)
        return self.answer(url)


INFO = json.dumps({"width": 3000, "height": 2000}).encode()
BASE = "https://img.example.invalid/iiif/X_{unit:03}/X_{unit:03}_{page:04}.jpg"


def client(answer, **kw):
    return net.Client(delay=0, session=Session(answer), **kw)


def views(total, units=(6, 7)):
    def answer(url):
        unit, page = url.split("/")[-2].removesuffix(".jpg").split("_")[-2:]
        ok = int(unit) in units and int(page) <= total
        return Response(200, INFO) if ok else Response(404)
    return answer


# 69
@pytest.mark.parametrize("total", [1, 2, 16, 25])
def test_count_finds_the_last_view_without_walking_to_the_404(total):
    c = client(views(total))
    assert probe.count(c, BASE.replace("{unit:03}", "006"), 0) == total
    assert len(c.session.calls) <= 14


def test_count_reads_the_256_error_image_as_absent():
    jpeg = b"\xff\xd8\xff\xc0\x00\x11\x08\x01\x00\x01\x00" + b"\x00" * 12
    c = client(lambda url: Response(200, INFO) if url.endswith("1.jpg/info.json") else Response(200, jpeg, "image/jpeg"))
    assert probe.count(c, "https://img.example.invalid/{page}.jpg", 0) == 1


def test_count_gives_no_total_when_views_have_gaps():
    c = client(lambda url: Response(200, INFO) if url.split("/")[-2] in ("1.jpg", "3.jpg") else Response(404))
    with pytest.raises(probe.Unclear):
        probe.count(c, "https://img.example.invalid/{page}.jpg", 0)


def test_a_refusal_is_never_read_as_absent():
    c = client(lambda url: Response(403), stop_on_refusal=True)
    with pytest.raises(net.ArchiveRefused):
        probe.count(c, "https://img.example.invalid/{page}.jpg", 0)


# 80
def args(**kw):
    return SimpleNamespace(image_base=BASE, pad=0, probe="6-8", **kw)


def test_probe_lists_each_unit_with_its_controls(capsys):
    assert probe.run(args(), client(views(3))) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1:3] == ["999\t404\tabsent\tcontrol", "998\t404\tabsent\tcontrol"]
    assert out[3:] == ["6\t200\texists\tunit", "7\t200\texists\tunit", "8\t404\tabsent\tunit"]


def test_probe_fails_when_a_control_answers(capsys):
    assert probe.run(args(), client(lambda url: Response(200, INFO))) == 1
    assert "cannot tell units apart" in capsys.readouterr().err


# 64
def test_ad37_403_says_it_is_deliberate_and_is_not_retried():
    c = client(lambda url: Response(403))
    with pytest.raises(net.ArchiveRefused, match="deliberate block.*User-Agent"):
        c.get("https://archives.touraine.fr/images/x.jpg")
    assert len(c.session.calls) == 1


def test_another_host_403_keeps_its_old_answer():
    assert client(lambda url: Response(403)).get("https://img.example.invalid/x").status_code == 403


def test_touraine_stops_with_the_block_message(capsys):
    c = client(lambda url: Response(403))
    ns = SimpleNamespace(action="search", table=True, query="Exampleville", page=None, per_page=None,
                         start=None, limit=None)
    assert touraine.run(ns, c) == 1
    assert "deliberate block" in capsys.readouterr().err


# 62
def table(rows):
    cell = '<td><span class="label">{}</span>{}</td>'
    return "".join(
        '<tr class="result record"><a href="/ark:/37621/{}">x</a>{}{}{}<td>{} medias</td></tr>'.format(
            ark, cell.format("Cote", cote), cell.format("Date", date), cell.format("Lieu", place), n)
        for ark, cote, date, place, n in rows).encode()


def test_units_maps_year_to_ark_for_one_parish_and_cote(capsys):
    page = table([("bbbbbbbbbbbb", "DEMO-9/999/2", "1701", "Exampleville", 9),
                  ("aaaaaaaaaaaa", "DEMO-9/999/1", "1700", "Exampleville", 7),
                  ("cccccccccccc", "DEMO-9/9990", "1702", "Exampleville", 1),
                  ("dddddddddddd", "DEMO-9/999/3", "1703", "Otherville", 1)])
    c = client(lambda url: Response(200, page, "text/html"))
    ns = SimpleNamespace(action="units", parish="exampleville", cote="DEMO-9/999", max_pages=2)
    assert touraine.run(ns, c) == 0
    out = capsys.readouterr().out.splitlines()
    assert [line.split("\t")[-1] for line in out[1:]] == ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]


# 87
@pytest.mark.parametrize("chunks,ctype", [([b""], "application/pdf"), ([b"<html>no</html>"], "application/pdf"),
                                          ([], "image/jpeg")])
def test_an_empty_or_html_download_is_an_error_and_leaves_no_file(tmp_path, chunks, ctype):
    s = store.Store(tmp_path)
    with pytest.raises(store.BadDownload):
        s.write("inv", chunks, ctype, "inv", "u", "m")
    assert list(tmp_path.iterdir()) == []


def test_an_empty_file_left_behind_is_fetched_again(tmp_path):
    (tmp_path / "inv.pdf").write_bytes(b"")
    s = store.Store(tmp_path)
    assert s.done("inv", "inv", "u", "m") is None
    s.write("inv", [b"%PDF-1.4"], "application/pdf", "inv", "u", "m")
    assert (tmp_path / "inv.pdf").read_bytes() == b"%PDF-1.4"


# 88
TSV = ("level\tleft\ttop\twidth\theight\tconf\ttext\n"
       "5\t10\t20\t80\t15\t90\tTestname,\n5\t100\t20\t40\t15\t80\t1650\n5\t200\t20\t40\t15\t70\t1651\n"
       "5\t10\t60\t80\t15\t60\tTestnarne\n")


def test_locate_gives_coordinates_in_the_original_image():
    hits = list(locate.matches(TSV, ["testname", "1650"], (1000, 500)))
    assert [(h[0], h[2], h[3], h[7]) for h in hits] == [
        ("testname", 1010, 520, "exact"), ("1650", 1100, 520, "exact"), ("testname", 1010, 560, "near")]


def test_locate_says_so_without_tesseract(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.jpg").write_bytes(b"x")
    monkeypatch.setattr(locate.shutil, "which", lambda name: None)
    assert cli.main(["locate", str(tmp_path / "a.jpg"), "--word", "Testname"]) == 2
    assert "tesseract is not installed" in capsys.readouterr().err


# 72
@pytest.mark.parametrize("argv", [["--help"], ["iiif", "--help"]])
def test_help_records_the_ad41_case(argv, capsys):
    with pytest.raises(SystemExit):
        cli.main(argv)
    out = capsys.readouterr().out
    assert "curl" in out and "Referer" in out and "200" in out


def test_the_probe_itself_turns_a_403_into_a_stop():
    c = client(lambda url: Response(403))  # no --stop-on-refusal
    with pytest.raises(net.ArchiveRefused):
        probe.run(args(), c)
