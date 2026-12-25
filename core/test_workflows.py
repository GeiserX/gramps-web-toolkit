"""Rules of the workflow files that no job checks by running."""
from pathlib import Path
import re

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)\s*(.*)$", re.M)


def unpinned(text):
    """The actions of a workflow that are not pinned to a full commit with its version in a comment."""
    return [ref for ref, comment in USES.findall(text)
            if not re.search(r"@[0-9a-f]{40}$", ref) or not re.match(r"# v\d+\.\d+\.\d+$", comment.strip())]


def test_the_release_runs_only_pinned_actions():
    # A tag can be moved. These jobs build, sign and publish the package, so a moved tag would change what ships.
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert len(USES.findall(text)) >= 10, "the scan lost the steps"
    assert unpinned(text) == []


def test_a_tag_a_branch_or_a_missing_version_is_not_a_pin():
    sha = "a" * 40
    for line in ("uses: actions/checkout@v7", "- uses: actions/checkout@main", f"uses: actions/checkout@{sha[:12]} # v7.0.1",
                 f"uses: actions/checkout@{sha}"):
        assert unpinned(f"      {line}\n"), line
    assert unpinned(f"      - uses: actions/checkout@{sha} # v7.0.1\n") == []


def test_every_pull_request_checks_the_mutant_rows_of_every_package():
    # The mutants job runs only the packages a change touches, but a row may target a file of another package.
    jobs = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8").split("\njobs:\n")[1]
    tests = re.split(r"\n  (?=[\w-]+:\n)", jobs)[0]
    assert tests.lstrip().startswith("tests:")
    assert re.search(r"^\s+run: python \.github/scripts/run_tests\.py --rows$", tests, re.M)
