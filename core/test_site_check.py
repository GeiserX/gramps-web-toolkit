"""site-check.py on a tiny invented site: a good one passes, and each planted fault turns the exit code to 1."""
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "site-check.py"
CONFIG = '[project]\nsite_url = "https://docs.example.org/demo/"\n'
PAGE = """<html><head><title>Demo</title><link rel="stylesheet" href="{up}assets/stylesheets/modern/main.css"></head>
<body><a class="md-nav__link" href="{up}index.html">Home</a><a class="md-nav__link" href="{up}guide/">Guide</a>
<div class="md-content"><article><h1 id="top-of-page">Demo</h1>{body}</article></div></body></html>"""


def check(site, config=CONFIG, body=""):
    """Build the two-page site with `body` in its guide, and run the script on it as docs.yml does."""
    (site / "site" / "guide").mkdir(parents=True)
    (site / "site" / "assets" / "stylesheets" / "modern").mkdir(parents=True)
    (site / "site" / "assets" / "stylesheets" / "modern" / "main.css").touch()
    (site / "site" / "index.html").write_text(PAGE.format(up="", body=""))
    (site / "site" / "guide" / "index.html").write_text(PAGE.format(up="../", body=body))
    if config:
        (site / "zensical.toml").write_text(config)
    return run(site)


def run(site):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "site"], cwd=site, capture_output=True, text=True)


def test_a_good_site_passes(tmp_path):
    done = check(tmp_path, body='<a href="../index.html#top-of-page">up</a>')
    assert (done.returncode, done.stdout) == (0, "site-check: 2 pages, 0 errors, prefix /demo/\n"), done.stderr


@pytest.mark.parametrize("body, says", [
    ('<img src="gone.png">', "missing guide/gone.png"),
    ('<a href="../index.html#nowhere">x</a>', "no id 'nowhere' on index.html"),
    ('<a href="/other/">x</a>', "absolute link /other/ (outside /demo/)"),
    ('<a href="../notes.md">x</a>', "missing notes.md"),
    ("<title>swallowed", "raw <title> in the page body"),
])
def test_a_fault_in_a_page_fails_the_check(tmp_path, body, says):
    done = check(tmp_path, body=body)
    assert done.returncode == 1 and says in done.stdout, done.stdout


@pytest.mark.parametrize("config, says", [
    (None, "config file not found"),
    (CONFIG + '[project.plugins.llmstxtt]\n', "plugin 'llmstxtt' is unknown"),
    (CONFIG + '[project.theme]\nfeatures = ["search.suggest"]\n', "feature 'search.suggest' is unknown"),
])
def test_a_fault_in_the_config_fails_the_check(tmp_path, config, says):
    done = check(tmp_path, config=config)
    assert done.returncode == 1 and says in done.stdout, done.stdout


def test_a_page_in_no_navigation_entry_fails_the_check(tmp_path):
    check(tmp_path)
    (tmp_path / "site" / "stray.html").write_text("<p>an asset, not a page</p>")
    assert run(tmp_path).returncode == 0
    (tmp_path / "site" / "stray").mkdir()
    (tmp_path / "site" / "stray" / "index.html").write_text(PAGE.format(up="../", body=""))
    done = run(tmp_path)
    assert done.returncode == 1 and "stray/index.html: page is in no navigation entry" in done.stdout


def test_a_build_that_wrote_nothing_fails_the_check(tmp_path):
    (tmp_path / "site").mkdir()
    done = run(tmp_path)
    assert done.returncode == 1 and "no index.html" in done.stdout
