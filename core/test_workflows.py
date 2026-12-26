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
    # The mutants job runs only the packages a change touches, but a row may target a file of another package.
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
