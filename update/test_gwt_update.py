"""gwt-update: fast-forward only, offline is not an error, and the version it prints is the commit it is on."""
import json
import os
import subprocess

import pytest

import gwt_update as U

RULING = "update-ruling"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def commit(repo, name, text="x"):
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", f"commit {name}")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def origin_and_clone(tmp_path, monkeypatch):
    """An origin with one commit and a clone of it, both invented, and the state dir pointed at tmp."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "--bare", "-b", "main")
    seed = tmp_path / "seed"
    seed.mkdir()
    git(seed, "init", "-q", "-b", "main")
    commit(seed, "a.txt")
    git(seed, "remote", "add", "origin", str(origin))
    git(seed, "push", "-q", "origin", "main")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    return seed, clone


def test_an_up_to_date_checkout_says_so_and_touches_nothing(origin_and_clone, capsys):
    seed, clone = origin_and_clone
    assert U.main(["--repo", str(clone)]) == 0
    out = capsys.readouterr().out
    assert "already on" in out and "0+checkout+g" in out
    assert U.head(clone) == U.head(seed)


def test_a_checkout_behind_fast_forwards_and_reports_the_new_commit(origin_and_clone, capsys):
    seed, clone = origin_and_clone
    new = commit(seed, "b.txt")
    git(seed, "push", "-q", "origin", "main")
    assert U.main(["--repo", str(clone), "--stamp"]) == 0
    out = capsys.readouterr().out
    assert "->" in out and new[:8] in out
    assert U.head(clone) == new
    assert U.read_stamp()[0] == new  # la marca que las otras lanes leen


def test_a_dirty_checkout_is_refused_and_nothing_is_touched(origin_and_clone, capsys):
    seed, clone = origin_and_clone
    commit(seed, "c.txt")
    git(seed, "push", "-q", "origin", "main")
    before = U.head(clone)
    (clone / "local.txt").write_text("mine", encoding="utf-8")
    git(clone, "add", "-A")
    assert U.main(["--repo", str(clone)]) == 1
    assert "uncommitted changes" in capsys.readouterr().err
    assert U.head(clone) == before


def test_offline_is_not_an_error(origin_and_clone, capsys):
    _, clone = origin_and_clone
    assert U.main(["--repo", str(clone), "--offline"]) == 0
    assert "staying on" in capsys.readouterr().out


def test_check_says_whether_this_checkout_is_the_stamped_main(origin_and_clone, capsys):
    seed, clone = origin_and_clone
    U.write_stamp(U.head(seed))
    assert U.main(["--repo", str(clone), "--check"]) == 0
    assert "is the stamped main" in capsys.readouterr().out
    new = commit(seed, "d.txt")
    git(seed, "push", "-q", "origin", "main")
    U.write_stamp(new)  # otra lane actualizo y dejo la marca: este clon ya no esta en el main marcado
    assert U.main(["--repo", str(clone), "--check", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["up_to_date"] is False and report["stamped"][:8] == new[:8]


def test_a_checkout_ahead_is_not_rewound(origin_and_clone, capsys):
    _, clone = origin_and_clone
    commit(clone, "mine.txt")
    assert U.main(["--repo", str(clone)]) == 1
    assert "would lose them" in capsys.readouterr().err


def test_a_folder_that_is_not_a_checkout_is_refused(tmp_path, capsys):
    assert U.main(["--repo", str(tmp_path)]) == 2
    assert "no git checkout" in capsys.readouterr().err


def test_a_hung_fetch_is_offline_and_never_a_crash(origin_and_clone, monkeypatch, capsys):
    # una red colgada (sin rechazo y sin respuesta) es el caso normal de estar sin red: se dice y se sigue
    _, clone = origin_and_clone

    def hung(*args, **kwargs):  # git no contesta ni rechaza: lo que hace una red colgada
        raise subprocess.TimeoutExpired(cmd="git fetch", timeout=kwargs.get("timeout", 60))

    monkeypatch.setattr(U.subprocess, "run", hung)
    ok, why = U.fetch(clone, "main")
    assert ok is False and "did not answer" in why
    monkeypatch.setattr(U, "fetch", lambda repo, branch, timeout=60: (False, "git fetch did not answer in 60s"))
    assert U.main(["--repo", str(clone)]) == 0
    assert "staying on" in capsys.readouterr().out


def test_check_says_ahead_when_the_checkout_has_its_own_commit(origin_and_clone, capsys):
    seed, clone = origin_and_clone
    U.write_stamp(U.head(seed))  # la marca es el main de origin
    commit(clone, "mine.txt")  # este clon lleva un commit propio encima
    assert U.main(["--repo", str(clone), "--check"]) == 0
    out = capsys.readouterr().out
    assert "is ahead of the stamped main" in out and "run gwt-update" not in out
    assert U.main(["--repo", str(clone), "--check", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["relation"] == "ahead"


def test_offline_stamp_records_the_main_the_last_fetch_brought(origin_and_clone, capsys):
    _, clone = origin_and_clone
    assert U.main(["--repo", str(clone), "--offline", "--stamp"]) == 0
    assert "stamped" in capsys.readouterr().out
    assert U.read_stamp()[0] == U.head(clone)  # HEAD es lo que trajo el ultimo fetch: se puede marcar


def test_offline_stamp_refuses_a_checkout_that_is_not_the_fetched_main(origin_and_clone, capsys):
    # una marca solo puede nombrar un commit que la lane sabe que era main, o otra lane se salta una actualizacion
    _, clone = origin_and_clone
    commit(clone, "mine.txt")
    assert U.main(["--repo", str(clone), "--offline", "--stamp"]) == 0
    assert "nothing stamped" in capsys.readouterr().out
    assert U.read_stamp() is None


def test_check_fetch_sees_main_move_without_any_stamp(origin_and_clone, capsys):
    # el sello no cruza cajas: con --fetch la frescura se pregunta a origin, que es lo que todas las lanes tienen
    seed, clone = origin_and_clone
    new = commit(seed, "b.txt")
    git(seed, "push", "-q", "origin", "main")
    assert U.read_stamp() is None  # nadie ha marcado nada
    assert U.main(["--repo", str(clone), "--check", "--fetch"]) == 0
    out = capsys.readouterr().out
    assert "is behind origin/main" in out and new[:8] in out and "run gwt-update" in out
    assert U.main(["--repo", str(clone), "--check", "--fetch", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["source"] == "origin" and report["relation"] == "behind" and report["up_to_date"] is False


def test_check_fetch_says_when_the_checkout_is_origin(origin_and_clone, capsys):
    _, clone = origin_and_clone
    assert U.main(["--repo", str(clone), "--check", "--fetch"]) == 0
    assert "is origin/main as just fetched" in capsys.readouterr().out


def test_check_fetch_offline_falls_back_to_the_stamp_and_says_so(origin_and_clone, monkeypatch, capsys):
    _, clone = origin_and_clone
    U.write_stamp(U.head(clone))
    monkeypatch.setattr(U, "fetch", lambda repo, branch, timeout=60: (False, "git fetch did not answer in 60s"))
    assert U.main(["--repo", str(clone), "--check", "--fetch"]) == 0
    out = capsys.readouterr().out
    assert "the fetch failed" in out and "is the stamped main" in out
