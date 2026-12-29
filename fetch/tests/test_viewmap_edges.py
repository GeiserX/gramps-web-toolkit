"""gwt-fetch viewmap: names outside the folder, a median of zero, repeated names, tabs in file names (invented files)."""
from gwt_fetch import viewmap


def _manifest(folder, names):
    (folder / "manifest.tsv").write_text("file\tlabel\n" + "".join(f"{n}\tx\n" for n in names), encoding="utf-8")


def test_a_manifest_name_outside_the_folder_is_not_measured(tmp_path):
    folder = tmp_path / "reg"
    folder.mkdir()
    (folder / "0000_a.jpg").write_bytes(b"\0" * 1000)
    (tmp_path / "outside.jpg").write_bytes(b"\0" * 5)
    _manifest(folder, ["0000_a.jpg", "../outside.jpg", str(tmp_path / "outside.jpg"), "sub/x.jpg"])
    assert [r["file"] for r in viewmap.rows(folder, 0.55)] == ["0000_a.jpg"]


def test_a_manifest_name_of_a_single_dot_is_skipped(tmp_path):
    (tmp_path / "0000_a.jpg").write_bytes(b"\0" * 1000)
    _manifest(tmp_path, [".", "..", "0000_a.jpg"])
    assert [r["file"] for r in viewmap.rows(tmp_path, 0.55)] == ["0000_a.jpg"]


def test_a_median_of_zero_flags_only_the_empty_files(tmp_path):
    for i, n in enumerate([0, 0, 0, 800]):
        (tmp_path / f"{i:04}_v.jpg").write_bytes(b"\0" * n)
    rows = viewmap.rows(tmp_path, 0.55)
    assert [r["flag"] for r in rows] == ["suspect_blank"] * 3 + [""]
    assert [r["ratio_to_median"] for r in rows] == ["0.000"] * 3 + [""]


def test_a_name_repeated_in_the_manifest_is_measured_once(tmp_path):
    (tmp_path / "0000_a.jpg").write_bytes(b"\0" * 1000)
    (tmp_path / "0001_b.jpg").write_bytes(b"\0" * 100)
    _manifest(tmp_path, ["0000_a.jpg", "0001_b.jpg", "0000_a.jpg"])
    rows = viewmap.rows(tmp_path, 0.55)
    assert [r["file"] for r in rows] == ["0000_a.jpg", "0001_b.jpg"]
    assert rows[1]["ratio_to_median"] == "0.182"


def test_a_tab_in_a_file_name_does_not_break_the_row(tmp_path, capsys):
    import argparse, csv, io
    for name in ("0000_a\tb.jpg", "0001_c  d.jpg", "0002_c d.jpg"):
        (tmp_path / name).write_bytes(b"\0" * 1000)
    assert [r["file"] for r in viewmap.rows(tmp_path, 0.55)] == ["0000_a\tb.jpg", "0001_c  d.jpg", "0002_c d.jpg"]
    assert viewmap.run(argparse.Namespace(folder=str(tmp_path), threshold=0.55, write=False), None) == 0
    got = list(csv.DictReader(io.StringIO(capsys.readouterr().out), delimiter="\t"))
    assert [r["file"] for r in got] == ["0000_a\tb.jpg", "0001_c  d.jpg", "0002_c d.jpg"]  # read back unchanged


def test_exact_names_round_trip_in_stdout_and_saved_tsv(tmp_path, capsys):
    import csv
    import io
    from types import SimpleNamespace

    names = ['tiza  miga.jpg', 'tiza miga.jpg', 'tiza\tmiga.jpg', 'tiza\nmiga.jpg',
             'tiza\rmiga.jpg', 'tiza "miga".jpg', 'tiza ñ.jpg', 'tiza n\u0303.jpg', 'tiza\r\nmiga.jpg']
    (tmp_path / 'tiza ñ.jpg').write_bytes(b'')
    if (tmp_path / 'tiza n\u0303.jpg').exists():  # a file system that folds Unicode forms (APFS) keeps one name
        names.remove('tiza n\u0303.jpg')
    (tmp_path / 'tiza ñ.jpg').unlink()
    for i, name in enumerate(names, 1):
        (tmp_path / name).write_bytes(bytes(i))
    manifest = io.StringIO(newline='')
    writer = csv.writer(manifest, delimiter='\t')
    writer.writerow(['file', 'label'])
    writer.writerows((name, 'ficticio') for name in reversed(names + names[:1]))
    (tmp_path / 'manifest.tsv').write_bytes(manifest.getvalue().encode('utf-8'))

    assert viewmap.run(SimpleNamespace(folder=tmp_path, threshold=0.55, write=True), None) == 0
    captured = capsys.readouterr()
    assert (tmp_path / 'viewmap.tsv').read_bytes() == captured.out.encode('utf-8')
    parsed = list(csv.DictReader(io.StringIO(captured.out, newline=''), delimiter='\t', strict=True))
    assert [row['file'] for row in parsed] == sorted(names)
    assert all(set(row) == set(viewmap.COLUMNS) for row in parsed)
    assert {row['file']: int(row['bytes']) for row in parsed} == dict(zip(names, range(1, len(names) + 1)))


def test_write_is_private_from_creation_and_refuses_link(tmp_path, capsys, monkeypatch):
    import os
    import stat
    from types import SimpleNamespace

    (tmp_path / '=tiza.jpg').write_bytes(b'ficticio')
    report = tmp_path / 'viewmap.tsv'
    original_replace = viewmap.os.replace
    original_mkstemp = viewmap.tempfile.mkstemp

    def verify_creation(*args, **kwargs):
        fd, name = original_mkstemp(*args, **kwargs)
        assert stat.S_IMODE(os.fstat(fd).st_mode) == 0o600
        return fd, name

    monkeypatch.setattr(viewmap.tempfile, 'mkstemp', verify_creation)

    def verify_temp(source, dest):
        assert stat.S_IMODE(os.stat(source).st_mode) == 0o600
        original_replace(source, dest)

    monkeypatch.setattr(viewmap.os, 'replace', verify_temp)
    args = SimpleNamespace(folder=tmp_path, threshold=0.55, write=True)
    mask = os.umask(0o022)
    try:
        assert viewmap.run(args, None) == 0
        assert stat.S_IMODE(report.stat().st_mode) == 0o600
        assert '=tiza.jpg' in capsys.readouterr().out
        report.chmod(0o644)
        assert viewmap.run(args, None) == 0
        assert stat.S_IMODE(report.stat().st_mode) == 0o600
        capsys.readouterr()
    finally:
        os.umask(mask)
    target = tmp_path / 'ficticio-sensible.txt'
    target.write_bytes(b'conservar')
    report.unlink()
    report.symlink_to(target)
    assert viewmap.run(args, None) == 2
    assert capsys.readouterr() == ('', 'gwt-fetch viewmap: cannot write local report\n')
    assert report.is_symlink() and target.read_bytes() == b'conservar'


def test_viewmap_errors_do_not_echo_paths_or_partial_results(tmp_path, capsys, monkeypatch):
    import errno
    from types import SimpleNamespace

    missing = SimpleNamespace(folder=tmp_path / 'privado-ficticio', threshold=0.55, write=True)
    assert viewmap.run(missing, None) == 2
    assert capsys.readouterr() == ('', 'gwt-fetch viewmap: no such folder or folder inaccessible\n')
    args = SimpleNamespace(folder=tmp_path, threshold=0.55, write=True)
    (tmp_path / 'manifest.tsv').write_bytes(b'\xff')
    assert viewmap.run(args, None) == 2
    assert capsys.readouterr() == ('', 'gwt-fetch viewmap: cannot read views\n')
    (tmp_path / 'manifest.tsv').unlink()
    (tmp_path / 'privado-ficticio.jpg').write_bytes(b'ficticio')
    report = tmp_path / 'viewmap.tsv'
    report.write_bytes(b'conservar')

    def fail_save(*_):
        raise OSError(errno.EACCES, 'ficticio', str(report))

    monkeypatch.setattr(viewmap.os, 'replace', fail_save)
    assert viewmap.run(args, None) == 2
    assert capsys.readouterr() == ('', 'gwt-fetch viewmap: cannot write local report\n')
    assert report.read_bytes() == b'conservar' and not list(tmp_path.glob('.viewmap-*.tmp'))


def test_cli_writes_identical_utf8_under_ascii_stdout(tmp_path):
    import csv
    import io
    import os
    from pathlib import Path
    import subprocess
    import sys

    name = 'tiza ñ.jpg'
    (tmp_path / name).write_bytes(b'\xff\xd8\xff\xd9')
    report = tmp_path / 'viewmap.tsv'
    report.write_bytes(b'informe previo')
    cli = Path(viewmap.__file__).resolve().parents[1] / 'gwt-fetch'
    result = subprocess.run([sys.executable, str(cli), 'viewmap', '--folder', str(tmp_path), '--write'],
                            env=dict(os.environ, PYTHONIOENCODING='ascii'), capture_output=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout == report.read_bytes()
    parsed = list(csv.DictReader(io.StringIO(result.stdout.decode('utf-8'), newline=''), delimiter='\t', strict=True))
    assert [row['file'] for row in parsed] == [name]
    assert result.stderr == b'gwt-fetch viewmap: 1 views, 0 below 0.55x median\n'


def test_stdout_failure_uses_fixed_diagnostic(tmp_path, capsys, monkeypatch):
    import errno
    from types import SimpleNamespace

    (tmp_path / 'tiza ñ.jpg').write_bytes(b'ficticio')
    report = tmp_path / 'viewmap.tsv'
    report.write_bytes(b'anterior')

    class FailingOutput:
        def write(self, _content):
            raise OSError(errno.EIO, 'privado-ficticio', str(tmp_path))

        def flush(self):
            pass

    with monkeypatch.context() as patch:
        patch.setattr(viewmap.sys, 'stdout', SimpleNamespace(buffer=FailingOutput()))
        assert viewmap.run(SimpleNamespace(folder=tmp_path, threshold=0.55, write=True), None) == 2
    assert capsys.readouterr() == ('', 'gwt-fetch viewmap: cannot write stdout\n')
    assert 'tiza ñ.jpg'.encode('utf-8') in report.read_bytes()


def test_cli_stdout_device_failure_has_no_shutdown_trace(tmp_path):
    import os
    from pathlib import Path
    import subprocess
    import sys
    import pytest

    if not os.path.exists('/dev/full'):
        pytest.skip('requires a failing output device')
    (tmp_path / 'tiza ñ.jpg').write_bytes(b'ficticio')
    cli = Path(viewmap.__file__).resolve().parents[1] / 'gwt-fetch'
    with open('/dev/full', 'wb') as sink:
        result = subprocess.run([sys.executable, str(cli), 'viewmap', '--folder', str(tmp_path)],
                                stdout=sink, stderr=subprocess.PIPE)
    assert result.returncode == 2
    assert result.stderr == b'gwt-fetch viewmap: cannot write stdout\n'
