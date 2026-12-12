import json
import os
import subprocess
import sys

from gwt_check.checks import run_checks
from gwt_check.synth import big_tree
from gwt_check.tree import Tree


def test_the_invented_tree_has_the_size_asked_and_no_broken_links():
    d = big_tree(400, seed=3)
    assert len(d["people"]) == 400
    kinds = {f["check"] for f in run_checks(Tree(d))[0]}
    assert not kinds & {"orphan-note", "orphan-event", "missing-ref", "dangling-reference"}


def _semantic_json(raw):
    report = json.loads(raw)
    seconds = report.pop("seconds")
    assert set(seconds) == {"read", "check"}
    assert all(type(v) in (int, float) and v >= 0 for v in seconds.values())
    # Keep dictionary insertion order and every array element. Only execution
    # duration varies with scheduling, not findings, scope or report order.
    return json.dumps(report, ensure_ascii=False, indent=2)


def test_clock_noise_is_excluded_but_semantic_order_is_not():
    report = {"counts": {"x": 2}, "findings": [{"key": "first"}, {"key": "second"}],
              "seconds": {"read": 0.0, "check": 0.0}}
    first = _semantic_json(json.dumps(report))
    report["seconds"] = {"read": 3.4, "check": 0.1}
    assert _semantic_json(json.dumps(report)) == first
    report["findings"].reverse()
    assert _semantic_json(json.dumps(report)) != first
    report["findings"].reverse()
    report["counts"]["x"] = 3
    assert _semantic_json(json.dumps(report)) != first


def test_the_report_order_does_not_depend_on_the_hash_seed(tmp_path):
    p = tmp_path / "t.json"
    d = big_tree(300, seed=5)
    for i, q in enumerate(d["people"]):  # few names, so there are findings to put in order
        q["primary_name"]["surname_list"][0]["surname"] = "Apellido" + str(i % 4)
    p.write_text(json.dumps(d))
    outs = []
    for seed in ("1", "2"):
        r = subprocess.run([sys.executable, "-m", "gwt_check", "check", str(p), "--json", "-", "--limit", "0"],
                           capture_output=True, text=True, env={**os.environ, "PYTHONHASHSEED": seed})
        assert r.returncode in (0, 1), r.stderr
        outs.append(_semantic_json(r.stdout))
    assert outs[0] == outs[1]


def test_common_surnames_do_not_make_the_duplicate_search_quadratic():
    # one family name for everyone: the duplicate search must stay near-linear. A tight absolute bound is flaky
    # on a slow runner, so the same tree with its varied names is the baseline; quadratic would take minutes,
    # not a small multiple. A generous absolute bound still guards a slowdown the relative one cannot see: a
    # quadratic that does not depend on surnames and hits both trees the same way.
    d = big_tree(6000, seed=7)
    for p in d["people"]:
        for s in p["primary_name"]["surname_list"]:
            s["surname"] = "Comun"
    import time
    t = time.time()
    run_checks(Tree(d))
    common = time.time() - t
    t = time.time()
    run_checks(Tree(big_tree(6000, seed=7)))
    varied = time.time() - t
    assert common < max(10, 10 * varied)
    assert common < 60  # a real quadratic on 6000 people takes minutes, not one minute


def test_the_scale_script_runs_every_command_on_an_invented_tree_and_on_a_dump(tmp_path):
    from gwt_check import synth
    real = tmp_path / "real.json.gz"
    assert synth.main(["50", str(real), "--seed", "3"]) == 0
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    out = subprocess.run([sys.executable, "-m", "gwt_check.scale", "--people", "50", "--real", str(real)],
                         capture_output=True, text=True, env=env, timeout=120)
    assert out.returncode == 0, out.stderr
    rows = [l.split()[:2] for l in out.stdout.splitlines()[1:]]
    expected = {"check", "repos", "fill-places", "links", "cites", "republican"}
    assert len(rows) == 2 * len(expected)
    for label in ("invented", "real"):
        assert {cmd for kind, cmd in rows if kind == label} == expected
    assert str(real) not in out.stdout


def test_synth_refuses_a_population_below_one(tmp_path, capsys):
    import pytest
    from gwt_check import synth
    for n in ("0", "-3"):
        with pytest.raises(SystemExit) as exc:
            synth.main([n, str(tmp_path / "t.json")])
        assert exc.value.code == 2 and "at least 1 person" in capsys.readouterr().err
    assert not (tmp_path / "t.json").exists()
    with pytest.raises(ValueError):
        synth.big_tree(0)
    assert len(synth.big_tree(1)["people"]) == 1
