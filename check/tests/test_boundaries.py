import gzip
import json
import os
import stat
import urllib.request
from email.utils import formatdate

import pytest

from gwt_check import selftest
from gwt_check.cli import main
from gwt_check.client import Client, _retry_after
from gwt_check.tree import BadInput, load, save


def test_redirect_keeps_credentials_only_on_the_original_origin():
    client = Client("https://tree.example", "", "")
    redirect = next(h for h in client.open.__self__.handlers if isinstance(h, urllib.request.HTTPRedirectHandler))
    req = urllib.request.Request(client.base, headers={"Authorization": "example", "Accept": "text/plain"})
    for url, expected in [("https://tree.example/path", "example"), ("https://other.example/", None),
                          ("http://tree.example/", None), ("https://tree.example:444/", None)]:
        target = redirect.redirect_request(req, None, 302, "", {}, url)
        assert target.get_header("Authorization") == expected
        assert target.get_header("Accept") == "text/plain"


@pytest.mark.parametrize("scheme,port", [("https", 443), ("http", 80)])
def test_redirect_with_default_port_keeps_authorization(scheme, port):
    client = Client(f"{scheme}://tree.example", "", "")
    handler = next(h for h in client.open.__self__.handlers if isinstance(h, urllib.request.HTTPRedirectHandler))
    req = urllib.request.Request(client.base, headers={"Authorization": "example"})
    target = handler.redirect_request(req, None, 301, "", {}, f"{scheme}://tree.example:{port}/next")
    assert target.get_header("Authorization") == "example"


@pytest.mark.skipif(os.name != "posix", reason="POSIX devices")
def test_json_to_dev_null_never_changes_device_permissions(tmp_path, monkeypatch):
    path = tmp_path / "tree.json"
    save(selftest.clean_tree(), str(path))
    monkeypatch.setattr(os, "fchmod", lambda *args: pytest.fail("attempted to change a device mode"))
    assert main(["check", str(path), "--json", os.devnull]) == 0


def test_retry_after_on_login_and_page(monkeypatch):
    now = 1700000000
    monkeypatch.setattr("gwt_check.client.time.time", lambda: now)
    waits = []
    client = Client("https://tree.example", "", "", sleep=waits.append)
    replies = iter([(429, {"retry-after": formatdate(now + 7, usegmt=True)}, b""),
                    (200, {}, b'{"access_token":"x.e30.y"}'),
                    (429, {"Retry-After": formatdate(now + 8, usegmt=True)}, b""), (200, {}, b"[]")])
    monkeypatch.setattr(client, "_call", lambda req: next(replies))
    assert client.get("/people/", {}) == ({}, [])
    assert waits == [7, 8]
    assert _retry_after({"Retry-After": formatdate(now - 1, usegmt=True)}, 5) == 0
    assert _retry_after({"Retry-After": "999999"}, 5) == 86400
    for value in ("NaN", "unknown", "-1", "1" * 5000):
        assert _retry_after({"Retry-After": value}, 5) == 5


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
@pytest.mark.parametrize("suffix", [".json", ".json.gz"])
def test_dump_and_report_are_private_on_create_and_overwrite(tmp_path, suffix):
    dump, report = tmp_path / ("tree" + suffix), tmp_path / "report.json"
    old = os.umask(0o022)
    try:
        for existing in (False, True):
            if existing:
                dump.chmod(0o644)
                report.chmod(0o644)
            save(selftest.clean_tree(), str(dump))
            assert load(str(dump)).objs["people"]
            assert main(["check", str(dump), "--json", str(report)]) == 0
            for path in (dump, report):
                assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        os.umask(old)


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
def test_a_file_whose_mode_cannot_be_set_keeps_its_contents(tmp_path, monkeypatch):
    path = tmp_path / "tree.json"
    path.write_text("the earlier dump")

    def refused(*args):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(os, "fchmod", refused)
    with pytest.raises(PermissionError):
        save(selftest.clean_tree(), str(path))
    assert path.read_text() == "the earlier dump"


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
def test_the_file_a_link_points_at_keeps_its_mode_and_is_emptied_first(tmp_path):
    shared, link = tmp_path / "shared.json", tmp_path / "link.json"
    shared.write_text("x" * 1_000_000)
    shared.chmod(0o664)
    link.symlink_to(shared)
    save(selftest.clean_tree(), str(link))
    assert stat.S_IMODE(shared.stat().st_mode) == 0o664
    assert load(str(shared)).objs["people"]


@pytest.mark.parametrize("known", [{}, {"findings": {}}, {"findings": None}, "", {"counts": {}}])
def test_a_known_file_with_no_findings_list_exits_2(tmp_path, capsys, known):
    dump, path = tmp_path / "tree.json", tmp_path / "known.json"
    save(selftest.clean_tree(), str(dump))
    path.write_text(json.dumps(known))
    assert main(["check", str(dump), "--known", str(path)]) == 2
    assert "expected a findings list" in capsys.readouterr().err
    path.write_text(json.dumps({"findings": []}))
    assert main(["check", str(dump), "--known", str(path)]) == 0


@pytest.mark.parametrize("raw", [
    b'{"objects":', b'{"objects":[]}', b'{"objects":{"people":"x"}}', b'{"people":[{}]}',
    b'{"people":[null]}', b'{"people":[{"handle":[]}]}', b'<database>', b'<other/>',
    b'<database><person handle="_p" change="bad"/></database>', gzip.compress(b"{}", mtime=0)[:-5],
    gzip.compress(b"<database>" + b" " * 600 + b"</database>", mtime=0)[:-4],
    b"\x1f\x8b\x08" + bytes(7) + b"\xff" * 20,
])
def test_bad_dump_exits_two(tmp_path, capsys, raw):
    path = tmp_path / "broken.gz"
    path.write_bytes(raw)
    with pytest.raises(BadInput):
        load(str(path))
    assert main(["check", str(path)]) == 2
    assert "Traceback" not in capsys.readouterr().err


@pytest.mark.parametrize("command", [["check"], ["dump", "unused"]])
def test_unreadable_config_exits_two(tmp_path, capsys, command):
    bad = tmp_path / "bad"
    bad.write_bytes(b"\xff")
    for path in (tmp_path / "missing", tmp_path, bad):
        assert main([*command, "--config", str(path)]) == 2
        err = capsys.readouterr().err
        assert "--config" in err and "Traceback" not in err


@pytest.mark.parametrize("report", [None, [], 3, {"findings": None}, {"findings": [{}]},
                                     {"findings": [{"check": "x", "key": []}]}])
def test_bad_mark_known_report_exits_two(tmp_path, report, capsys):
    src, dest = tmp_path / "report.json", tmp_path / "known.json"
    src.write_text(json.dumps(report))
    assert main(["mark-known", str(src), "--check", "x", "--key", "k", "--reason", "ok", "--out", str(dest)]) == 2
    assert not dest.exists()
    err = capsys.readouterr().err
    assert "expected a findings list" in err and "Traceback" not in err


@pytest.mark.parametrize("command", ["check", "public", "show", "links", "cite-gaps"])
def test_invalid_nested_references_are_bad_input(tmp_path, capsys, command):
    data = selftest.clean_tree()
    data["people"][0]["event_ref_list"] = [42]
    path = tmp_path / "tree.json"
    path.write_text(json.dumps(data))
    args = {"public": [str(path)], "show": [data["people"][0]["gramps_id"]]}.get(command, [])
    assert main([command, *args, str(path)]) == 2
    err = capsys.readouterr().err
    assert "malformed tree record" in err and "Traceback" not in err


@pytest.mark.parametrize("option", ["--pagesize", "--workers"])
def test_nonpositive_page_settings_stop_before_login(option, capsys, monkeypatch):
    monkeypatch.setattr("gwt_check.cli._client", lambda args: pytest.fail("unexpected login"))
    assert main(["check", option, "0"]) == 2
    assert option in capsys.readouterr().err
