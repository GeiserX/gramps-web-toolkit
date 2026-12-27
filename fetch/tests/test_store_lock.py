"""Two runs in one folder: one row per file, one header, and never a file overwritten."""
import csv

from gwt_fetch.store import Store


def rows(folder):
    with open(folder / "manifest.tsv", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def test_two_stores_in_one_folder_give_each_file_one_row(tmp_path):
    first, second = Store(tmp_path), Store(tmp_path)
    first.write("uno", [b"a"], "image/jpeg", "uno", "http://x/1", "")
    second.write("dos", [b"b"], "image/jpeg", "dos", "http://x/2", "")
    first.done("dos", "dos", "http://x/2", "")
    second.done("uno", "uno", "http://x/1", "")
    got = rows(tmp_path)
    assert sorted(r["file"] for r in got) == ["dos.jpg", "uno.jpg"]
    assert not list(tmp_path.glob("*.part")), "no temporary file is left behind"


def test_the_header_is_written_once_whichever_store_writes_first(tmp_path):
    first, second = Store(tmp_path), Store(tmp_path)
    second.write("dos", [b"b"], "image/jpeg", "dos", "http://x/2", "")
    first.write("uno", [b"a"], "image/jpeg", "uno", "http://x/1", "")
    with open(tmp_path / "manifest.tsv", encoding="utf-8") as fh:
        header = [line for line in fh if line.startswith("file\t")]
    assert len(header) == 1
    assert len(rows(tmp_path)) == 2


def test_a_second_writer_never_overwrites_a_file_already_published(tmp_path):
    first, second = Store(tmp_path), Store(tmp_path)
    first.write("uno", [b"first"], "image/jpeg", "uno", "http://x/1", "")
    second.write("uno", [b"second"], "image/jpeg", "otro", "http://x/9", "")
    assert (tmp_path / "uno.jpg").read_bytes() == b"first"
    got = rows(tmp_path)
    assert len(got) == 1, "one row for the one file"
    assert got[0]["sha256"] == rows(tmp_path)[0]["sha256"]
