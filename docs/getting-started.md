---
title: "Install the toolkit and connect it to Gramps Web"
description: "What you need, how to install the tools with pipx, how to connect with a password or a token, and a first dry run against your Gramps Web tree."
---

# Getting started

The Python tools install together as one package. Each installed `gwt-<tool>` command also runs as `gwt <tool>` on the current Git revision.

## What you need

- Python 3.11 or newer on macOS or Linux. The package needs only `requests`.
- A Gramps Web server and a user of the tree you want to work on, for `gwt-apply` and the live reads of `gwt-check`. No other tool talks to Gramps Web.
- Node 18 or newer with Playwright, only for `gwt-spanish-poller`.
- Python Playwright and a Chrome reachable over CDP, only for `gwt-mh`.

## Install

```sh
pipx install gramps-web-toolkit            # every Python tool
pipx install 'gramps-web-toolkit[mh]'      # the same, plus Playwright for gwt mh
gwt                                        # lists the tools
gwt --version
```

The commands above install the latest published release, which can lag behind Git. To install a specific Git revision instead, use `pipx install 'git+https://github.com/HALCONDEORO/gramps-web-toolkit@COMMIT'` with the commit you intend to use. Plain `pip install` into a virtualenv works too.

`gwt --help` lists the subcommands in your version. `gwt <tool> ...` loads only the selected tool, and `gwt <tool> --help` prints its options. For example, `gwt film --help` and `gwt-film --help` are equivalent on the current Git revision. On older releases, some tools only have the `gwt-<tool>` spelling. Existing `gwt-<tool>` scripts keep working. The PyPI package named `gwt` is an unrelated project: install `gramps-web-toolkit`, never `gwt`.

A copy that is behind says so. When `gwt <tool>` runs from a checkout whose `origin/main` is ahead of its `HEAD`, it prints one line on stderr before the tool answers: how many commits behind it is, both commit ids and `git pull --ff-only`. A checkout with no `origin/main` at all gets a line saying it cannot tell, which is the copy that silently keeps working two merges old. It reads only what git already holds locally, never fetches, and says nothing from an installed wheel. `gwt-book-queue` gives the same line, because a queue handed out by an old copy is the case it was built for.

`gwt brief` starts a shift with what the copy knows: whether there is a newer version (`--fetch` asks the remote first; see [Install for readers](readers.md)), and the field notes of the tools about to be used (`--tool ad37 --tool fulltext`, repeatable; no `--tool` prints every note). The notes ship in the repository, so updating is enough to have them; a tool with no notes exits 2 rather than passing for an empty answer.

To work on the code, install the clone in editable mode: `python3 -m pip install -e .` at its root. The tools still run from their folders too (`ledger/gwt-ledger`, `check/gwt-check`, ...).

Two tools are not in the package. [gwt-spanish-poller](spanish-poller.md) needs Node 18+ and `npm install` in its folder. [ocr-bench](ocr-bench.md) needs one virtualenv per engine, built by `ocr-bench/setup.sh`. Read their pages.

## Connect to your tree

`gwt-apply` and `gwt-check` read the same settings, from the environment or from a `KEY=VALUE` file passed with `--config`. The environment wins. Keep the file out of git.

```sh
GWT_URL=https://gramps.example.org
GWT_USERNAME=researcher
GWT_PASSWORD=...
GWT_TREE=<the tree id the login must land in>
```

Both tools compare `GWT_TREE` with the tree named in the login token and stop if they differ, so a wrong account never reads or writes the wrong tree.

`GWT_URL` is the address of the site. The API address works too: a trailing `/api` is dropped. An address without `http://` or `https://` stops the run with a settings error before anything is read.

### Log in with a token instead of a password

A server that signs users in only through single sign-on (OIDC) has no password to give. On any server, a token is also easier to take back than a password. Set `GWT_TOKEN` and leave out `GWT_USERNAME` and `GWT_PASSWORD`:

```sh
GWT_URL=https://gramps.example.org
GWT_TOKEN=<a sync access token>
GWT_TREE=<the tree id the login must land in>
```

To create the token, sign in to Gramps Web, open your user settings, and under **Access tokens** choose **Add sync device**. Give it a label such as `gwt`, then copy the token it shows; the server does not keep it, so it is shown only once. The token belongs to your user and carries the `sync` scope: it can read, add, edit and delete objects, which covers every `gwt-apply` op and every `gwt-check` read, and nothing else (no user or tree administration). You can revoke it from the same list at any time: from then on it can no longer be exchanged, and a login already made with it ends when it expires (15 minutes on a default server). One token per machine or per script keeps each one revocable on its own. Your Gramps Web version must show **Access tokens** in the user settings.

The tools exchange the token at `POST /api/token/sync/` for a short-lived login, and exchange it again when that login expires. When `GWT_TOKEN` is set, a username and password in the same settings are ignored.

### How the tools identify themselves

Every request to Gramps Web carries a User-Agent, as the Gramps Web maintainer asks of every API client:

```text
gramps-web-toolkit/<version> (gwt-apply; +https://github.com/GeiserX/gramps-web-toolkit)
```

`gwt-check` sends the same with `gwt-check`. A server admin can tell the toolkit apart from the web app and from other scripts in the logs. The version is `0+checkout` when a tool runs from a clone without being installed, and it carries the commit it is on (`0+checkout+g1a2b3c4`), so an agent can say which version it is running.

## First run

1. Prove the checks can fail. This needs no server:

    ```sh
    gwt check selftest
    ```

    It plants every kind of error in a made-up tree and ends with `OK: <n> planted errors, 0 problem(s)`. Any other ending means a check did not fire.

    To watch `gwt apply` refuse a duplicate before you connect a tree, run the offline demo in `examples/` of the clone (`./demo.sh`). Its 30-person tree and change lists are invented, and the [README quick start](https://github.com/HALCONDEORO/gramps-web-toolkit#quick-start) lists its commands.

2. Save the tree once, then check it offline:

    ```sh
    gwt apply --save-snapshot tree.json.gz
    gwt check check tree.json.gz
    ```

3. Write a change list, one JSON object per line (the format is in [gwt-apply](apply.md#the-change-list)), and dry-run it against the snapshot. Nothing is written:

    ```sh
    gwt apply changes.jsonl --snapshot tree.json.gz
    ```

    The dry run prints the plan: what each op would create, what it skips because it is already there, and any conflict that would stop the run.

4. When the plan is right, write it, then check the tree again:

    ```sh
    gwt apply changes.jsonl --snapshot tree.json.gz --apply
    gwt check check --since tree.json.gz
    ```

    `--since` reads the live tree, diffs it against the snapshot and checks only what is new or changed since then.

## Using it from an AI agent

The repository ships an [Agent Skills](https://agentskills.io/specification) skill, [`skills/gramps-web-toolkit/SKILL.md`](https://github.com/GeiserX/gramps-web-toolkit/blob/main/skills/gramps-web-toolkit/SKILL.md). It teaches an agent the safe order of steps (snapshot, change list, lint, dry run, `gwt run`, verify) and the traps, such as a dry run that exits 0 while nothing is written yet. For options it sends the agent to `--help` and to these pages.

Install it with either command:

```sh
npx skills add GeiserX/gramps-web-toolkit --skill gramps-web-toolkit
gh skill install GeiserX/gramps-web-toolkit gramps-web-toolkit --pin v<version> --agent claude-code
```

`--pin` takes a release tag, so the skill matches the toolkit version you installed. `--agent` names your agent (`claude-code`, `cursor`, `codex`, ...): without it, an install that runs without a terminal goes to `.agents/skills`, which some agents never read. The first release with the skill is 1.1.0. The skill does not install the tools: install the toolkit as above.

CI checks the skill against the code: every tool and option it names must be in that tool's `--help`, and every link to this site must reach a real page and heading.

## Next

- [The research pipeline](pipeline.md) explains who researches, who verifies, who decides and who writes.
- [The autonomous research loop](agent-loop.md) wires the queue, the ledger, the gate and the cache into one loop an agent runs on its own.
- [Hard-won lessons](hard-won.md) lists the failures behind every rule here. Read it before you point an agent at a rate-limited site.
