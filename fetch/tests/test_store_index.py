"""Store.find looks a stem up in one listing of the folder. It must find what a glob of the folder found, also when the
folder changes during the run. Every file name is invented."""
import os
import random

import pytest

from gwt_fetch import store as store_mod
from gwt_fetch.store import Store


def _globbed(folder, stem):
    """The reference: the folder read once per lookup."""
    return next((p for p in sorted(folder.glob(stem + ".*")) if p.suffix not in (".part", ".tsv")), None)


def _touch(folder, *names):
    for name in names:
        (folder / name).write_bytes(b"x")


@pytest.fixture
def listings(monkeypatch):
    """How many times the store listed the folder."""
    calls = []
    real = os.listdir
    monkeypatch.setattr(store_mod.os, "listdir", lambda path: calls.append(path) or real(path))
    return calls


def test_find_gives_what_a_glob_gives(tmp_path):
    rnd = random.Random(11)
    parts = ["0001", "a", "A", "a b", "ñ", "", "x-1", "0001_p"]
    exts = [".jpg", ".JPG", ".png", ".part", ".tsv", ".jpg.part", ".", "", ".b.pdf", ".PART"]
    names = {rnd.choice(parts) + rnd.choice(["", "_f", ".v2"]) + rnd.choice(exts) for _ in range(150)} - {"", ".", ".."}
    _touch(tmp_path, *names)
    s = Store(tmp_path)
    stems = {n[:i] for n in names for i in range(len(n) + 1)} | {"none", "0002"}
    found = {stem: s.find(stem) for stem in stems}
    assert found == {stem: _globbed(tmp_path, stem) for stem in stems}
    assert sum(p is not None for p in found.values()) > 20


def test_a_stem_with_brackets_is_still_a_pattern(tmp_path):
    """gwt-fetch crop makes stems from the names of the reader's own files."""
    _touch(tmp_path, "scan [1]_left.jpg", "scan 1_left.jpg", "scan 2_left.png")
    s = Store(tmp_path)
    for stem in ("scan [1]_left", "scan [12]_left", "scan ?_left", "scan*"):
        assert s.find(stem) == _globbed(tmp_path, stem)
    assert s.find("scan [1]_left").name == "scan 1_left.jpg"


def test_a_finished_folder_is_listed_once(tmp_path, listings):
    _touch(tmp_path, *(f"{i:04d}_f.jpg" for i in range(40)))
    s = Store(tmp_path)
    assert all(s.find(f"{i:04d}_f").name == f"{i:04d}_f.jpg" for i in range(40))
    assert len(listings) == 1


def test_a_lookup_in_a_finished_folder_does_not_search_it(tmp_path, monkeypatch):
    _touch(tmp_path, *(f"{i:04d}_f.v2.jpg" for i in range(40)))
    s, searches, real = Store(tmp_path), [], type(tmp_path).glob
    monkeypatch.setattr(type(tmp_path), "glob", lambda self, pattern: searches.append(pattern) or real(self, pattern))
    assert all(s.find(f"{i:04d}_f") for i in range(40))
    assert len(searches) == 1


def test_a_first_run_does_not_list_the_folder_again_after_each_file(tmp_path, listings):
    s = Store(tmp_path)
    for i in range(20):
        assert s.done(f"{i:04d}_f", "f", "http://i", "http://m") is None
        s.write(f"{i:04d}_f", [b"scan"], "image/jpeg", "f", "http://i", "http://m")
    assert listings == []


def _freeze_stat(monkeypatch, folder):
    """Freeze folder stat (mtime, ctime, size), simulating a coarse clock tick with unchanged directory metadata."""
    fixed = folder.stat()
    real = type(folder).stat

    def _stat(self, *args, **kwargs):
        return fixed if self == folder else real(self, *args, **kwargs)

    monkeypatch.setattr(type(folder), "stat", _stat)


def test_what_the_run_writes_is_found_when_the_folder_time_stands_still(tmp_path, monkeypatch):
    _touch(tmp_path, "0001_a.png")
    _freeze_stat(monkeypatch, tmp_path)
    s = Store(tmp_path)
    assert s.find("0001_a").name == "0001_a.png" and s.find("0002_a") is None
    s.write("0002_a", [b"scan"], "image/jpeg", "a", "http://i/2", "http://m")
    assert s.find("0002_a").name == "0002_a.jpg"
    s.write("0001_a", [b"scan"], "image/gif", "a", "http://i/1", "http://m")
    assert s.find("0001_a") == _globbed(tmp_path, "0001_a") == tmp_path / "0001_a.gif"


def test_two_stores_on_one_folder_see_each_other_when_its_time_stands_still(tmp_path, monkeypatch):
    _touch(tmp_path, "0001_a.png", "0003_a.jpg.part")
    _freeze_stat(monkeypatch, tmp_path)
    one, two = Store(tmp_path), Store(tmp_path)
    assert one.find("0001_a").name == "0001_a.png" and one.find("0002_a") is None and one.find("0003_a") is None
    # Same-tick sibling write through a second Store with completely frozen stat
    two.write("0001_a", [b"new"], "image/gif", "a", "http://i", "http://m")
    assert one.done("0001_a", "a", "http://i", "http://m") == _globbed(tmp_path, "0001_a") == tmp_path / "0001_a.gif"
    # External write and deletion while stat stays completely frozen
    _touch(tmp_path, "0002_a.jpg")
    assert one.done("0002_a", "a", "http://i", "http://m") == tmp_path / "0002_a.jpg"
    for name in ("0001_a.gif", "0001_a.png", "0002_a.jpg"):
        (tmp_path / name).unlink()
    for s in (one, two):
        assert s.done("0001_a", "a", "http://i", "http://m") is None  # gone: a rerun downloads it again
        assert s.done("0002_a", "a", "http://i", "http://m") is None
    _touch(tmp_path, "0001_a.png")
    assert one.find("0001_a").name == "0001_a.png"  # the same page, saved again in another format


def test_a_sibling_extension_added_under_same_mtime_is_seen(tmp_path):
    """An external writer adding an earlier-sorting extension while mtime is restored must invalidate the cache."""
    one = Store(tmp_path)
    _touch(tmp_path, "0001_a.png")
    stamp = tmp_path.stat().st_mtime_ns
    for _ in range(2):
        assert one.find("0001_a").name == "0001_a.png"
    _touch(tmp_path, "0001_a.gif")
    os.utime(tmp_path, ns=(stamp, stamp))
    found = one.done("0001_a", "a", "http://i", "http://m")
    assert found == _globbed(tmp_path, "0001_a") == tmp_path / "0001_a.gif"
    assert (tmp_path / "manifest.tsv").read_text(encoding="utf-8").splitlines()[-1].split("\t")[0] == "0001_a.gif"


def test_a_file_another_program_adds_or_removes_is_seen(tmp_path):
    _touch(tmp_path, "0001_a.jpg")
    os.utime(tmp_path, ns=(1, 1))
    s = Store(tmp_path)
    assert s.find("0001_a") and s.find("0002_a") is None
    _touch(tmp_path, "0002_a.png")
    os.utime(tmp_path, ns=(2, 2))
    assert s.find("0002_a").name == "0002_a.png"
    (tmp_path / "0001_a.jpg").unlink()
    os.utime(tmp_path, ns=(3, 3))
    assert s.find("0001_a") is None


def test_a_listed_page_saved_again_in_another_format_is_seen(tmp_path):
    _touch(tmp_path, "0001_a.png")
    os.utime(tmp_path, ns=(1, 1))
    s = Store(tmp_path)
    assert [s.find("0001_a").name for _ in range(3)] == ["0001_a.png"] * 3
    _touch(tmp_path, "0001_a.gif")
    os.utime(tmp_path, ns=(2, 2))
    assert [s.find("0001_a") for _ in range(3)] == [_globbed(tmp_path, "0001_a")] * 3 == [tmp_path / "0001_a.gif"] * 3
