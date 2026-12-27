"""Rules of the workflow files that no job checks by running."""
from pathlib import Path
import re

import pytest

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
KEY = re.compile(r"""(?<![\w-])["']?uses["']?\s*:""")
PINNED = re.compile(r"\s*(?:- )?uses: [\w.-]+(?:/[\w.-]+)+@[0-9a-f]{40} # v\d+\.\d+\.\d+")
ROWS_STEP = "python .github/scripts/run_tests.py --rows"
# The required check, line by line. It is the only job a merge waits for, so any other wording needs a new look here.
REQUIRED = """\
    if: always()
    needs: [tests, mutants]
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: tests and mutants passed
        env:
          TESTS: ${{ needs.tests.result }}
          MUTANTS: ${{ needs.mutants.result }}
        run: |
          echo "tests: $TESTS, mutants: $MUTANTS"
          [ "$TESTS" = success ] || exit 1
          [ "$MUTANTS" = success ] || { [ "$GITHUB_EVENT_NAME" = push ] && [ "$MUTANTS" = skipped ]; }"""
# The step that runs the mutants: the rows a pull request can affect, and every row on the weekly and the manual run.
MUTANTS_STEP = """\
      - name: mutants
        env:
          BASE: ${{ github.base_ref }}
          SHARD: ${{ matrix.shard }}/${{ strategy.job-total }}
        run: |
          if [ "$GITHUB_EVENT_NAME" = pull_request ]; then
            python .github/scripts/run_tests.py --mutants --shard "$SHARD" --base "origin/$BASE"
          else
            python .github/scripts/run_tests.py --mutants --shard "$SHARD"
          fi"""


def uses(text):
    """The lines with a `uses` key, however the YAML is written: a step, an inline {uses: ...}, a quoted key."""
    return [line for line in text.splitlines() if not line.lstrip().startswith("#") and KEY.search(line)]


def unpinned(text):
    """The `uses` lines that are not one action pinned to a full commit, with its version in a comment."""
    return [line.strip() for line in uses(text) if not PINNED.fullmatch(line.rstrip())]


def test_the_release_runs_only_pinned_actions():
    # A tag can be moved. These jobs build, sign and publish the package, so a moved tag would change what ships.
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert len(uses(text)) >= 10, "the scan lost the steps"
    assert unpinned(text) == []


def test_a_tag_a_branch_or_a_missing_version_is_not_a_pin():
    sha = "a" * 40
    for line in ("uses: actions/checkout@v7", "- uses: actions/checkout@main", f"uses: actions/checkout@{sha[:12]} # v7.0.1",
                 f"uses: actions/checkout@{sha}", "- {uses: actions/checkout@v7}", "- { name: get, uses: actions/checkout@v7 }",
                 '- "uses": actions/checkout@v7', "- uses : actions/checkout@v7", "- uses:", "- uses: docker://alpine:3.20",
                 f"steps: [{{uses: actions/checkout@{sha}}}, {{uses: actions/setup-python@v7}}] # v7.0.1"):
        assert unpinned(f"      {line}\n"), line
    assert unpinned(f"      - uses: actions/checkout@{sha} # v7.0.1\n      # uses: a note\n") == []


def block(text, head):
    """The lines under `head`, without comments, up to the next line that is not indented deeper."""
    lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert lines.count(head) == 1, f"{head!r} must be there once"
    depth, out = len(head) - len(head.lstrip()), []
    for line in lines[lines.index(head) + 1:]:
        if len(line) - len(line.lstrip()) <= depth:
            break
        out.append(line)
    return out


def rows_check_problems(text):
    """Why a pull request could pass `ci.yml` with a stale mutant row, or []. Any key not named here is a problem: an
    `if`, a `continue-on-error`, a `needs` or a `shell` can each skip the step or hide its result."""
    problems = []
    if "pull_request:" not in [line.strip() for line in block(text, "on:")]:
        problems.append("the workflow does not run on every pull request")
    elif block(text, "  pull_request:"):
        problems.append("pull_request has a filter")
    if re.search(r"^(defaults|env):", text, re.M):
        problems.append("the workflow sets defaults for every step")
    job = block(text, "  tests:")
    keys = {line.strip().split(":")[0] for line in job if re.match(r" {4}\S", line)}
    if keys != {"runs-on", "timeout-minutes", "steps"}:
        problems.append(f"the tests job has the keys {sorted(keys)}")
    steps = re.split(r"^ {6}- ", "\n".join(block("\n".join(job), "    steps:")), flags=re.M)[1:]
    found = [step for step in steps if ROWS_STEP in step]
    if len(found) != 1:
        return problems + [f"{len(found)} steps run {ROWS_STEP}"]
    lines = sorted(line.strip() for line in found[0].splitlines() if not line.strip().startswith("name: "))
    if lines != [f"run: {ROWS_STEP}"]:
        problems.append(f"the step has more than its command: {lines}")
    if "\n".join(block(text, "  python:")) != REQUIRED:
        problems.append("the required check is not REQUIRED")
    if [line for line in block(text, "  mutants:") if re.match(r" {4}if:", line)] != ["    if: github.event_name != 'push'"]:
        problems.append("the mutants job can be skipped on a pull request")
    if any("continue-on-error" in line for line in text.splitlines() if not line.lstrip().startswith("#")):
        problems.append("a failure can be hidden by continue-on-error")
    return problems


def test_every_pull_request_checks_the_mutant_rows_of_every_package():
    # The mutants job runs only the rows a change can affect, and a change can make any other row impossible to apply.
    assert rows_check_problems((WORKFLOWS / "ci.yml").read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("old, new", [
    (ROWS_STEP, ROWS_STEP + " --only core"),
    (ROWS_STEP, ROWS_STEP + " || true"),
    (ROWS_STEP, "true"),
    (ROWS_STEP, ROWS_STEP + "\n        if: github.event_name == 'push'"),
    (ROWS_STEP, ROWS_STEP + "\n        if: false"),
    (ROWS_STEP, ROWS_STEP + "\n        continue-on-error: true"),
    (ROWS_STEP, ROWS_STEP + "\n        shell: bash -c 'true {0}'"),
    ("- name: every mutant row still applies", "- if: false\n        name: every mutant row still applies"),
    ("  tests:\n", "  tests:\n    if: github.event_name == 'push'\n"),
    ("  tests:\n", "  tests:\n    continue-on-error: true\n"),
    ("  pull_request:\n", ""),
    ("  pull_request:\n", "  pull_request:\n    paths: [core/**]\n"),
    ('[ "$TESTS" = success ] || exit 1', "true"),
    ("    if: always()\n", ""),
    ("    if: always()\n", "    if: success()\n"),
    ("    if: always()\n", "    if: always()\n    continue-on-error: true\n"),
    ("  python:\n", "  python:\n    name: checks\n"),
    ("needs: [tests, mutants]", "needs: [mutants]"),
    ("${{ needs.tests.result }}", "${{ needs.mutants.result }}"),
    ("${{ needs.mutants.result }}", "success"),
    ("if: github.event_name != 'push'", "if: github.event_name == 'schedule'"),
    ("      fail-fast: false\n", "      fail-fast: false\n    continue-on-error: true\n"),
])
def test_every_way_to_skip_the_rows_check_is_seen(old, new):
    text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    end = "\n" if old == ROWS_STEP else ""
    assert text.count(old + end) == 1
    assert rows_check_problems(text.replace(old + end, new + end))


def mutants_step_problems(text):
    """Why the mutants job of `ci.yml` could pass without the rows it must run, or []."""
    problems = [f"no {event} run" for event in ("schedule", "workflow_dispatch")
                if not any(line.startswith(f"  {event}:") for line in block(text, "on:"))]
    job = block(text, "  mutants:")
    keys = {line.strip().split(":")[0] for line in job if re.match(r" {4}\S", line)}
    if keys != {"if", "runs-on", "timeout-minutes", "strategy", "steps"}:
        problems.append(f"the mutants job has the keys {sorted(keys)}")
    strategy = block("\n".join(job), "    strategy:")
    matrix = block("\n".join(strategy), "      matrix:")
    mkeys = {line.strip().split(":")[0] for line in matrix if re.match(r" {8}\S", line)}
    m = re.search(r"^ {8}shard:\s*\[([^\]]+)\]\s*$", "\n".join(matrix), flags=re.M)
    shards = [s.strip() for s in m.group(1).split(",")] if m else []
    if mkeys != {"shard"} or not shards or shards != [str(i) for i in range(1, len(shards) + 1)]:
        problems.append("the mutants shard matrix must have only shard 1..N without duplicates or gaps")
    steps = re.split(r"^(?= {6}- )", "\n".join(block("\n".join(job), "    steps:")), flags=re.M)
    if [step.rstrip("\n") for step in steps if "run_tests.py" in step] != [MUTANTS_STEP]:
        problems.append("the step that runs the mutants is not MUTANTS_STEP")
    return problems


def test_a_pull_request_runs_the_rows_it_can_affect_and_the_other_runs_every_row():
    assert mutants_step_problems((WORKFLOWS / "ci.yml").read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("old, new", [
    ('--base "origin/$BASE"', "--only none"),
    ('--base "origin/$BASE"', '--only core --base "origin/$BASE"'),
    (' --base "origin/$BASE"', ""),
    ("--shard \"$SHARD\" --base", "--base"),
    ('--mutants --shard "$SHARD"\n', '--mutants --shard "$SHARD" --base origin/main\n'),
    ('--mutants --shard "$SHARD"\n', "--mutants --shard 1/4\n"),
    ('if [ "$GITHUB_EVENT_NAME" = pull_request ]; then', "if true; then"),
    ("BASE: ${{ github.base_ref }}", "BASE: ${{ github.head_ref }}"),
    ("${{ matrix.shard }}/${{ strategy.job-total }}", "1/${{ strategy.job-total }}"),
    ("      - name: mutants\n", "      - name: mutants\n        if: false\n"),
    ("      - name: mutants\n", "      - name: mutants\n        continue-on-error: true\n"),
    ("  mutants:\n", "  mutants:\n    continue-on-error: true\n"),
    ("shard: [1, 2, 3, 4]", "shard: [1, 2, 2, 4]"),
    ("shard: [1, 2, 3, 4]", "shard: [1, 2, 4]"),
    ("shard: [1, 2, 3, 4]", "shard: []"),
    ("        shard: [1, 2, 3, 4]\n", ""),
    ("        shard: [1, 2, 3, 4]\n", "        shard: [1, 2, 3, 4]\n        runtime: [a, b]\n"),
    ('  schedule:\n    - cron: "17 2 * * 0"', "  # no weekly run"),
    ("  workflow_dispatch:", "  # no manual run"),
])
def test_every_way_to_run_the_wrong_mutants_is_seen(old, new):
    text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert text.count(old) == 1
    assert mutants_step_problems(text.replace(old, new))
