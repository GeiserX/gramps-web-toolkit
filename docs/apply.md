---
title: "Apply a change list to a Gramps Web tree: gwt-apply"
description: "Write a reviewed change list to Gramps Web. It reads before every write, skips what is already there, logs each real run and is a dry run by default."
---

# gwt-apply

`gwt-apply` applies a change list to one Gramps Web tree. It reads the tree before every write, skips what is already there, turns Gramps IDs into handles itself, and logs every API call. It is dry-run unless you pass `--apply`.

It exists because agents that call the Gramps Web REST API directly keep making the same mechanical mistakes. Those are listed under [Traps](#traps).

## Install and run

```sh
pipx install gramps-web-toolkit      # Python 3.11+, see Getting started
gwt apply changes.jsonl              # dry-run: prints the plan and the diff
gwt apply changes.jsonl --apply      # writes
```

Settings come from the environment, or from a `KEY=VALUE` file passed with `--config` (keep it out of git; `.env` is already ignored). The environment wins.

| Setting | Meaning |
|---|---|
| `GWT_URL` | Base URL of the Gramps Web server, e.g. `https://gramps.example.org`. A trailing `/api` is dropped; an address without `http://` or `https://` is a settings error (exit `2`) |
| `GWT_USERNAME`, `GWT_PASSWORD` | A user of the tree you want to change |
| `GWT_TOKEN` | Instead of a username and password: a persistent Gramps Web access token of scope `sync` ([how to create and revoke one](getting-started.md#log-in-with-a-token-instead-of-a-password)). Works on servers that allow only single sign-on |
| `GWT_TREE` | The tree id the login must land in. Required with `--apply` |
| `GWT_BACKUP_USERNAME`, `GWT_BACKUP_PASSWORD` | Optional, with `--server-backup`: an owner or admin of the same tree that makes only the server backup ([a separate backup login](#a-backup-stored-by-the-server-server-backup)) |

On a multi-tree server, the tree comes from the user: the login (`POST /api/token/` with a password, `POST /api/token/sync/` with `GWT_TOKEN`) returns a token whose `tree` claim names that user's tree. `gwt-apply` refuses to go on if that claim is not `GWT_TREE`, so a wrong account or a token of another user cannot write into the wrong tree. The sync endpoint gives no refresh token, so when the short-lived login expires mid-run, `gwt-apply` exchanges `GWT_TOKEN` again and repeats the call once.

Every request carries the User-Agent `gramps-web-toolkit/<version> (gwt-apply; +https://github.com/GeiserX/gramps-web-toolkit)`, so a server admin can tell the toolkit apart in the logs.

Other flags:

- Verification and logs: `--verify` and `--json FILE` ([Prove a list landed](#prove-a-list-landed)), `--log PATH`.
- Retries and readback: `--retries N` (default 5, at least 1), `--retry-wait SECONDS` (default 30), `--reloop N` and `--reloop-wait SECONDS` ([Reread a slow readback](#reread-a-slow-readback)), `--continue-on-conflict` ([Carry on past a conflict](#carry-on-past-a-conflict-continue-on-conflict)), `--until-done` and `--until-done-max N` ([Repeat until nothing is left](#repeat-until-nothing-is-left-until-done)), `--retry-guard` ([Try a list again](#try-a-list-again-retry-guard)).
- Snapshots, tags and safety: `--snapshot FILE`, `--save-snapshot FILE` and `--since OLD` ([Snapshots](#snapshots)), `--tag NAME` ([Tags](#tags)), `--server-backup` ([A backup stored by the server](#a-backup-stored-by-the-server-server-backup)), `--private-new` ([Private by default](#private-by-default)).
- Locking: `--wait-lock SECONDS` ([Wait for another apply](#wait-for-another-apply-wait-lock)), `--break-lock` (below).

Every run gets a run id, `<date>-<time>-<6 hex>`. The first line of output names it and the log, before the login, so a run whose login fails still says which run it was. The log path carries `(created once logged in)`: the file appears only after the login. See [The log](#the-log).

Exit codes: `0` every op done or skipped (with `--verify`: every op skipped); `1` a conflict or an error stopped the run (with `--verify`: also any op that is not in the tree); `2` the change list or the settings are invalid, or the change list file cannot be read (nothing was read or written).

## The log

Where it goes:

| Run | Log |
|---|---|
| `--log PATH` | `PATH` with the run id before the extension: `--log apply.jsonl` writes `apply.20261021-101500-a1b2c3.jsonl` |
| `--apply`, no `--log` | `$XDG_STATE_HOME/gwt-apply/<GWT_TREE>/gwt-apply-<run id>.jsonl`, or under `~/.local/state` when `XDG_STATE_HOME` is unset |
| a dry run or `--save-snapshot`, no `--log` | none: they write nothing to the tree, so they leave nothing on disk either |
| a run whose login fails | none, with or without `--log`; a login that lands in another tree than `GWT_TREE` does leave one, with its `start`, a `refused` line and the `end` |

The file is created with `O_EXCL`: a run never appends to or overwrites another run's log, so rerunning the same command after a crash leaves both logs. The folder per tree keeps the logs of two trees apart.

What it holds is one JSON object per line. Every line has `ts` (UTC) and `dry_run`. The first and last lines say what ran and how it ended:

```jsonl
{"ts": "2026-10-21T10:15:00+00:00", "dry_run": false, "event": "start", "run": "20261021-101500-a1b2c3", "version": "0.2.0", "argv": ["changes.jsonl", "--apply"], "list": "changes.jsonl", "list_sha256": "9f2c...", "snapshot": null, "tree": "tree-example"}
{"ts": "2026-10-21T10:15:02+00:00", "dry_run": false, "event": "end", "exit": 0, "counts": {"done": 3, "skip": 1, "conflict": 0, "error": 0}, "not_run": 0}
```

- `start`: the run id, the toolkit version, the arguments, the change list's path and the sha256 of its bytes, the tree the login landed in, and the `--snapshot` file if any. A `--revert` names the log it undoes as `list` and the pre-run copy as `pre`.
- `end`: the exit code, the count of each status (for a revert: undone, changed since the run, manual, problems), and the ops not run. `counts` is `null` when the run stopped before any op; `error` says why when an API error, a held lock or a crash stopped it, and then `exit` is `null` for a crash. A run stopped by SIGTERM or SIGHUP ends with `exit` 1.
- `refused`: a run that stopped before its first write says why, with `reason` (`tree` for a login that landed in another tree than `GWT_TREE`, `lock` when the tree lock could not be taken, `preflight` for likely duplicates, `snapshot-plan` when the plan on the snapshot does not go through or the tree changed since, `snapshot-tree`, `server-backup` when `--server-backup` did not get a stored, restorable backup, or `pre` for a revert's pre-run copy) and `problems`, the lines it printed.
- Every API call in between: the op's `key` and `ruling`, `method`, `path`, `status`, and the body of every write. `status: null` means a real request whose answer was lost: the server may have done it. A dry run's writes carry `planned: true` and no `status`.
- The line of a write that was answered has `busy`: `true` when the client took the answer for a busy server (5xx, or "database is locked" in its text), so the write may have been done.
- `named`: the object an op took a Gramps ID or a `key:` for, with `cls`, `ref` and `handle`. `planned`: the same for every op of the list, as the plan on the `--snapshot` found them, in `meant`: `[key, cls, ref, handle]` each. `handle` is `null` when no object had that ID or key.
- `settled`: an object that a write or a delete without an answer left in doubt was read again, and it is as it was, as the list wrote it, or gone (`after` is `null`). `update-refused`: the server refused the update with a redirect, so nothing was written.
- After a create, its line carries `gramps_id`, the Gramps ID the server gave the new object (from the server's answer).

The password and the token are never logged. Logs contain private tree data, including the original object before each update. Keep them private.

## The change list

A JSON array of ops, an object `{"ops": [...]}`, or JSONL with one op per line. Every op has:

- `op`: one of the operations below.
- `key`: a natural key, unique in the file and stable across runs, such as `birth-john-smith-1890`. The object an op creates gets a handle derived from its key (`gwt` + 25 hex characters of SHA-256), so a second run finds it.
- `ruling`: the id of the decision the change comes from. An op without one is refused.
- `tag` (optional, any op): a Gramps tag name for the objects this op creates, such as `r12-weak`.

### Tags

Every object a run creates gets the Gramps tag named by `--tag` (for example `--tag r12`), plus the op's own `tag` if it has one: a name, or a list of names. A tag the tree does not have yet is created the first time it is needed; one it has is reused by name. Objects the run only changes (a person who gets a new event or citation) are not tagged.

A tag makes a block findable: filter by it in the web UI's lists, or list it through the API with the Gramps filter rule `HasTag`, for example `GET /api/people/?rules={"rules":[{"name":"HasTag","values":["r12"]}]}`, the same for `events`, `families`, `citations`, `notes`, `media`, `places` and `sources`. That is the list to review, or to delete in reverse order (notes, media and citations first, then events and families, then people) if a block has to be rolled back; the changes the block made to existing objects are in its log.

References to other objects are either a **Gramps ID** (`I0042`, `P0007`, or with the suffix an import may add, `D051-b`) or **`key:<key>`** for an object made by an op (in this file or an earlier run). A bare handle is refused.

| op | Required | Optional | What it does |
|---|---|---|---|
| `add_person` | `first_name`, `surname` | `gender` (`M`, `F`, `U`), `gramps_id`, `allow_namesake` with `namesake_reason` and `namesake_of` | New person. `first_name` or `surname` may be `""` when only the other part is known (a surname-only parent or a DNA match shown by first name). Both fields must still be present, and at least one must be non-blank. Do not insert a guessed name or placeholder to satisfy validation. Two people with the same surname and no first name count as namesakes, like two with the same first name and no surname. If someone with the same first name and surname exists, the op is a conflict that names them. When it really is another person, set `allow_namesake: true`, say why in `namesake_reason`, and list in `namesake_of` the Gramps ID (or `key:<key>`) of every namesake you compared; one the op does not name is still a conflict. A `key:<key>` from an earlier list still counts once that person is in the tree under a Gramps ID of its own |
| `update_person` | `person`, `set` | `expect` | `set` takes `first_name`, `surname`, `gender`, `call_name`, `nickname`, `title`, `suffix` (`""` clears one of these four) and `private`. `first_name` or `surname` may be set to `""`, but not both: a change that would leave the person with no first name and no surname is refused, in the list check when `set` blanks both and as a conflict when the other part is already blank in the tree. `expect` guards fields against a change made since you read them; see [Updates and expect](#updates-and-expect) |
| `add_place` | `name`, `type` | `enclosed_by`, `lat` and `long`, `gramps_id` | New place inside its parent, or the existing one with the same name, type and parent |
| `add_event` | `type`, and `person` or `family` | `date`, `place`, `description`, `role`, `gramps_id` | New event, linked to the person (role `Primary` by default) or the family (role `Family`). An event of the same type and date already on that person or family is reused when its place and description match too; see [Reuse only what is the same](#reuse-only-what-is-the-same). An event counts only in the role the op asks for: when the event this key made is on the person in another role, as a witness say, the op is a conflict |
| `link_event` | `person`, `event`, `role` | | Puts a person on an event the tree already has, in a role other than `Primary` or `Family`, for example `Witness` of a marriage: the event reference on the person and nothing else, the event is never edited. Skipped when the person already has that event in that role; a different role is a conflict |
| `update_event` | `event`, `set` | `expect` | `set` takes only `type`, `date`, `place`, `description`, `private`: the way to correct an event instead of adding a second one. `expect` guards fields against a change made since you read them; see [Updates and expect](#updates-and-expect) |
| `update_place` | `place`, `set` | `expect` | `set` takes `lat` and `long`, given together, `enclosed_by`, `name` and `private`. `lat` and `long` put coordinates on a place the tree already has, for what `gwt-check` reports as `place-no-coords`. `"lat": "", "long": ""` clears the point, for a place no event uses that still has one (the map shows one marker per event place); one empty and one set is refused, and a place with no point is skipped. `enclosed_by` (a Gramps ID or `key:<key>`) moves the place under that one parent: its list of parents becomes just that place, and nothing else about it changes. A parent that does not exist, or that lies inside the place (a loop), is a conflict. `name` (a non-empty string) changes the text of the place's name and keeps its date and language; another place of the same type under the same parent that already has that name is a conflict (merge the two instead). A place that already has those values, and only that parent, is skipped. `expect` guards fields against a change made since you read them; see [Updates and expect](#updates-and-expect) |
| `update_note` | `note`, `set` | `expect` | `set` takes only `text`, `type` and `private`. A new `text` needs `expect`, the text the note has now: a note that changed since you read it is a conflict and is never overwritten. The old text stays in the log line. A note that already has the new values is skipped |
| `update_citation` | `citation`, `set` | `expect`, `expect_source` | `set` takes only `page`, `confidence` (0-4), `date`, `source` and `private`. A new `page` needs `expect`, the page the citation has now, with the same conflict rule. `source` (a Gramps ID or `key:<key>`) moves the citation, page and all, to another source, and needs `expect_source`, the Gramps ID of the source it is on now: a citation already moved elsewhere is a conflict |
| `update_source` | `source`, `set` | `expect` | `set` takes only `title` and `private`. A new `title` needs `expect`, the title the source has now: a source renamed since you read it is a conflict and is never overwritten. A title that another source with the same author and publication info already has is a conflict too, because the two may be one source. Author, publication info, notes and citations stay as they are. A source that already has the new title is skipped |
| `update_family` | `family`, `set` | `expect` | `set` takes `type` (for example `Married`), `father`, `mother` and `private`. `father` and `mother` (a Gramps ID or `key:<key>`) fill an empty place: a family that already has another father or mother is a conflict, because a parent is never swapped (merge the two people if they are one), and so is a couple another family already has (merge the two families), or a person who is already the family's other parent or one of its children. `null` is refused: a parent is never taken away by an update (`unlink_child`, or merge the two people). The server adds the family to the parent's own list, so a later write of the same run to that parent comes back from `--revert` as `manual`: the revert cannot tell the server's edit from someone else's. `expect` guards fields against a change made since you read them; see [Updates and expect](#updates-and-expect) |
| `update_child_ref` | `family`, `child` | `set`, `confirm_probable`, `expect` | `set` takes only `frel` and `mrel`. `confirm_probable` is the reason, the document that settles a `[probable]` link: the mark becomes `[confirmed] <reason> (was: [probable] <old reason>)`, so the doubt stays on the link. A link with no `[probable]` mark is a conflict, one already confirmed is skipped. `expect` is the mark's current text |
| `detach` | `target`, `object` | `expect` (`present`, `absent`) | Takes a note, citation or media reference off a target (`{"note": "N0042"}`). The object stays in the tree, which `gwt-check` lists as an orphan, and `attach_existing` puts it back. A media reference that carries a region, notes, citations or attributes is a conflict, because `attach_existing` cannot put those back. A target that does not have the reference is a conflict; see [Removals and expect](#removals-and-expect) |
| `fix_ref` | `target`, `list`, `handle` | `expect` (`present`, `absent`) | Takes a dangling reference off a target: a handle in its `note_list`, `citation_list` or `media_list` that no object has any more, left behind when the object was deleted. `detach` cannot do this, since it names objects by Gramps ID and a dangling reference has none. This is the one op that takes a bare handle, read from the tree by `gwt-check` or the server's error. A handle whose object is still in the tree is a conflict that points to `detach`. A handle the target does not have is a conflict; see [Removals and expect](#removals-and-expect) |
| `set_vital_pointer` | `person`, `vital`, `event` | | Points a person's `birth_ref_index` (`vital: "birth"`) or `death_ref_index` (`vital: "death"`) at an event the person already lists, for a person whose pointer reads -1 although the event is there. It adds, moves and edits no event. The event must be a Birth for `birth` and a Death for `death`, listed once, with the role Primary; anything else is a conflict that says which. A pointer that already points there is a skip |
| `add_family` | `father` or `mother` | `children`, `type`, `gramps_id`, `allow_new_couple` with `new_couple_reason` and `new_couple_of` | New family, or the existing one with the same parents. If a single known parent matches, a second distinct Marriage through that reused key stops with a conflict. Check the intended family and use its ID. An identical marriage still skips. A family with both parents whose couple looks like a couple already in the tree, or made by another `add_family` of the list, stops the run before any write (see below). When it really is another couple, set `allow_new_couple: true`, say why in `new_couple_reason`, and list in `new_couple_of` the Gramps ID (or `key:<key>`) of every family you compared; one the op does not name is still flagged. A `key:<key>` from an earlier list still counts once that family is in the tree under a Gramps ID of its own |
| `repair_child_backlink` | `family`, `child`, `frel`, `mrel`, either `citation` or `mechanical_reason` | | [Repairs a child link](#repair-a-one-sided-child-link) when the child already lists this parent family. |
| `estimated_date` | `person`, `vital`, `way`, `year`, `rule`, `events` | | [Records an estimated year](#record-an-estimated-year) for a birth or death without a date. |
| `link_child` | `family`, `child` | `frel`, `mrel` (default `Birth`), `probable: true` with `probable_reason` | Adds a child to a family. With `probable`, the link also gets a `Research` note on its child_ref that reads `[probable] <probable_reason>`; a link that is already there gets the note if it has none starting with `[probable]` |
| `unlink_child` | `family`, `child`, `reason` | `drop_link_sources` (`true` or `false`), `expect` (`present`, `absent`) | Takes a child out of a family linked by mistake: the child_ref off the family, then the family off the child's parent families. Nobody is deleted, and neither is the family; a family left with no father, no mother and no children gets a `warning:` line. `reason` goes on the child as a `Research` note `[unlinked from Family <F>] <reason>` (an identical note already on the child is reused). A note on the link that starts with `[probable]`, `[confirmed]` or `[wrong link]` and is attached nowhere else is deleted with it (the server must say so through its backlinks; when it names no holder at all, the note counts as other). Any other note or citation on the link is a conflict, because it would be lost; with `drop_link_sources: true` it is detached and stays in the tree, an orphan `gwt-check` lists. A child that neither side lists is a skip. When only one side lists it, that side is fixed and the action line says the tree was inconsistent. A child the family does not have is a conflict; see [Removals and expect](#removals-and-expect) |
| `unlink_spouse` | `family`, `spouse`, `reason` | `expect` (`present`, `absent`) | Takes a spouse out of a family linked by mistake (a namesake wrongly made a parent): the father or mother off the family, then the family off the person's own families. Nobody is deleted, the family neither, and its children stay; a family left with no father, no mother and no children gets a `warning:` line and is not deleted (use `delete` for that). `reason` goes on the person as a `Research` note `[unlinked as spouse from Family <F>] <reason>`. A family that lists events (a marriage describes this very couple) is a conflict that names them: `unlink_event` or `move_event` them first, and nothing is written. A person that neither side lists is a skip with `expect: "absent"`, otherwise a conflict. When only one side lists it, that side is fixed and the action line says the tree was inconsistent. It never swaps a parent: to put another person in, use `update_family` after this op. See [Removals and expect](#removals-and-expect) |
| `add_source` | `title` | `author`, `pubinfo`, `abbrev`, `gramps_id` | New source, or the existing one with the same title, author and publication info |
| `add_repository` | `name`, `type` | `gramps_id`, `url`, `address` | New repository, or the existing one with the same name, ignoring case and accents. `type` is a non-empty string; the built-in ones are `Library`, `Cemetery`, `Church`, `Archive`, `Album`, `Web site`, `Bookstore`, `Collection`, `Safe`, and another name becomes a custom type. `url` starts with `http://` or `https://`; `address` takes some of `street`, `locality`, `city`, `county`, `state`, `country`, `postal`, `phone` |
| `update_repository` | `repository`, `set` | | `set` takes only `name`, `type`, `url`, `address`. A `url` already listed is kept, `address` completes the first address, and a `name` another repository already has is a conflict (use `merge_repository`). A note goes on with `add_note` and `{"repository": ...}` as the target |
| `link_repository` | `source`, `repository` | `call_number`, `media_type` | Adds the repository to the source's repository list. If the source already lists it, a `call_number` or `media_type` that differs is updated in that entry, and nothing else changes. `media_type` is a non-empty string; the built-in ones are `Audio`, `Book`, `Card`, `Electronic`, `Fiche`, `Film`, `Magazine`, `Manuscript`, `Map`, `Newspaper`, `Photo`, `Tombstone`, `Video`, `Unknown` |
| `unlink_repository` | `source`, `repository` | | Takes the repository out of the source's list. The repository stays. Skipped when the source does not list it |
| `merge_repository` | `winner`, `loser` | `reason` | Moves every source from the loser to the winner (a source that lists both keeps one entry, with the loser's call number and media type where the winner's are empty, and the notes of both), adds the loser's urls, addresses and notes to the winner, then deletes the loser. A `Research` note on the winner records the merge, so a rerun skips. A dry run shows each source that moves and the delete. A real run asks the server which sources cite the loser before it writes, and again right before the delete: a source that cites it since the snapshot moves too, and a loser that something still cites is kept, as a conflict |
| `add_citation` | `source`, `page`, `attach` | `confidence` (0-4, default 2), `date`, `gramps_id` | New citation, or the existing one with the same page on that source and the same confidence and date, attached to each target. One page text per role: two ops that cite one page with different confidence or date are refused |
| `add_media` | `file`, `path`, `attach` | `desc`, `mime`, `gramps_id`, `rect`, `force` | Media object for a local file, or the existing one with the same MD5, attached to each target. `rect` is a region of the image, `[x1, y1, x2, y2]` in whole percentages (0-100) of its width and height: a face in a group photo, one entry on a register page; the reference to that region is its own reference. A file whose type is text, HTML, JSON or a saved mail is a conflict: those are read and cited, or go in `add_transcription`; `force: true` stores it anyway |
| `add_note` | `text`, `attach` | `type` (default `General`), `gramps_id` | New note, or a note with the same text and type already on a target |
| `add_transcription` | `text`, `margin_reading`, `attach` | `gramps_id` | A transcript as a `Transcript` note (never as media) whose text ends with `Margin reading: <margin_reading>`. `margin_reading` is required: what the page margins say (annotations, later notes, corrections) or `none` once you have looked. Same reuse rule as `add_note` |
| `attach_existing` | `object`, `attach` | `expect` (`present`, `absent`), `rect` | Links a citation, media object or note the tree already has (`{"media": "O0054"}`) to more targets. For what an import left with no reference, which `gwt-check` reports as `orphan-citation`, `orphan-note` and `orphan-media`, or a document that belongs to a second person; `add_citation`, `add_media` and `add_note` only make new objects. Targets already carrying it are skipped. `rect` attaches a region of a media object, as in `add_media`. With `expect: absent`, a target that already has the link is a conflict instead of a skip |
| `add_tag` | `target`, `name` | | Puts a tag on an object the tree already has, for example a research mark such as `Hypothesis` on a person, an event or a note (`{"note": "N0012"}`); the tag is made if the tree has none. A child_ref or an association has no tags, so they are refused. Nothing else on the object changes. Skipped when the object already has the tag. Different from the per-op `tag`, which only tags what an op creates. `remove_tag` takes one off |
| `remove_tag` | `target`, `name` | `expect` (`present`, `absent`) | Takes one tag off an object the tree already has, for example a weak mark once a document proves the fact; the same targets as `add_tag`. The tag itself stays in the tree, and nothing else on the object changes. A name the tree has no tag for is a conflict, so a misspelt name never passes as done. An object that does not carry the tag is a conflict too, unless the op says `expect: absent`; see [Removals and expect](#removals-and-expect). Once it lands, a `--verify` or a rerun of the older list that put the tag on reports that op as not in the tree, and applying that list again puts the tag back |
| `move_event` | `event`, `from`, `to` | `role` | Moves an event reference from one person or family to another (`"from": {"person": "I0042"}`, `"to": {"family": "F0003"}`), with its citations, notes and attributes. The role is `role` when given; otherwise it stays, except that a move between a person and a family swaps `Primary` and `Family`, so a marriage entered on a person lands on the family in role `Family`. The new owner gets it first, then the old one loses it: a run that stops in between leaves the event on both, never on neither, says so in a `warning:` line, and a rerun finishes the move. A person's `birth_ref_index` and `death_ref_index` keep pointing at the same events after its list shifts, and when that event is the one that left they point at the first other `Primary` event of that type still listed, or become `-1` when there is none; a moved `Primary` birth or death becomes the new person's birth or death when they had none. A conflict when the old owner does not list the event, lists it twice, when the new owner already lists it with another reference (another role, say), or when a `Primary` birth or death goes to a person who already has one (merge the two with `merge_event` instead). Skipped when the event is already on the new owner and not on the old one. Once it lands, the older list that put the event on the old owner no longer verifies, and applying it again puts the reference back |
| `unlink_event` | `event`, `from` | `expect` (`present`, `absent`) | Takes an event reference off a person or a family (`"from": {"person": "I0042"}` or `{"family": "F0003"}`) and leaves the event in the tree with its date, place, citations and notes: `gwt-check` lists it as an event nobody owns, and `move_event` or `link_event` can give it to someone else. It is the way to say "this baptism is not this person's" without deleting the record; `delete` removes the event itself. A person's `birth_ref_index` and `death_ref_index` keep pointing at the same events; one that pointed at the event that left moves to the next `Primary` event of that type, or becomes `-1`. The reference's own citations, notes and attributes go with it, so a reference that carries any is a conflict (move them first); an event listed twice is a conflict too. An owner that does not list the event is a conflict, unless the op says `expect: absent`; see [Removals and expect](#removals-and-expect). `--revert` puts the reference back, with the indexes it had |
| `dedupe_list` | `target`, `list` | | Keeps the first of each repeated reference in one `citation_list`, `note_list` or `media_list`: what `gwt-check` reports as `repeated-ref` there, with the same identity: two media refs to one photo with different regions are not a repeat. A conflict when the dropped media ref carries notes, citations or attributes the kept one lacks. Nothing repeated is a skip |
| `set_attribute` | `target`, `type`, `value` | | Sets an attribute; replaces the value of an attribute of the same type |
| `add_association` | `person`, `target`, `relation` | | An association (Gramps `PersonRef`) from `person` to `target` with that relation, skipped when the person already has one to the same target with the same relation. Gramps Web's DNA view reads associations with relation `DNA`: put the match's segments in a note attached to the association |
| `merge_person` | `winner`, `loser` | `use_loser` (`birth`, `death`), `reason` | Gramps' own person merge: everything that points at the loser moves to the winner, the loser's families with the same partner merge, and the loser is deleted. See [Merges](#merges) |
| `merge_family` | `winner`, `loser` | `reason` | Gramps' own family merge. Refused when the two families have different fathers or different mothers: merge those people first |
| `merge_event` | `winner`, `loser` | `reason` | Gramps' own event merge, for two events that are one fact (a death entered once per citation): the loser's citations, notes, media and attributes move to the winner, every person and family that listed the loser lists the winner (once, when it already listed it in the same role), and the loser is deleted. Refused when the two differ in type, date (the whole date: `about 1884-05-02` is not `1884-05-02`), place or description, when the loser has one of those and the winner does not (the merge would lose it), and when a person or family lists both in different roles: correct one with `update_event` first. See [Merges](#merges) |
| `merge_place` | `winner`, `loser` | `reason` | Moves events and enclosed places to the winner and keeps the loser's name as an alternate name. See [Place maintenance](#place-maintenance) for conflicts. |
| `merge_source` | `winner`, `loser` | `reason` | Moves citations to the winner. The winner keeps its title, author and publication information. The merge note records the loser's title. Review differing details before merging. The dry run lists the citations that move. |
| `delete_place` | `place`, `reason`, `expect_unreferenced: true` | `expect` | Removes an unreferenced place. An unexplained absence is a conflict. See [Place maintenance](#place-maintenance). |
| `merge_citation` | `winner`, `loser` | `reason` | Gramps' own citation merge, for one page cited twice: everything that cited the loser cites the winner. A conflict when they cite different sources, or differ in page, confidence or date, because the merge keeps only the winner's (correct one with `update_citation` first) |
| `update_media` | `media`, `set` | `expect` | `set` takes `desc`, `date`, `path`, `file` and `private`. `path` points the object at another file already in the media folder; the file is not moved. `file` is a local file that replaces the stored one, and needs `expect`, the MD5 the object has now (its `checksum`): the server checks it as well (`If-Match`), so a file someone replaced since is a conflict, and it stores the new file under its own name, setting path and MIME type. `file` and `path` do not go in one op. A file already stored is a skip |
| `delete` | `object`, `expect_unreferenced` | `expect` (`present`, `absent`) | Deletes an object nothing points at: an orphan note, citation or media object, a duplicate place emptied by hand, a family left with no one. `object` is one of the target kinds or a note (`{"note": "N0042"}`), and `expect_unreferenced` must be `true`. Anything that still points at it (the server's backlinks, less what earlier ops of the list take off) is a conflict that names it by Gramps ID with the op that frees it: `detach` for a note, citation or media object, `unlink_repository` for a repository, a merge or an update for the rest. The log line keeps the whole object, so `--revert` makes it again. An object the tree does not have is a conflict; see [Removals and expect](#removals-and-expect) |
| `reorder_refs` | `target`, `list`, `ref`, `position` | | Moves one reference to `position` (0 is first) in a list: `event_ref_list` of a person or family, `child_ref_list` of a family (children in birth order), or a `citation_list`, `note_list` or `media_list`. `ref` is the Gramps ID or `key:<key>` of the referenced object. The others keep their order, and a person's birth and death keep pointing at the same events. A reference the list lacks or holds twice, or a position past the end, is a conflict; one already there is a skip |
| `add_alternate_name` | `target` | for a person: `first_name`, `surnames`, `type` (default `Also Known As`), `call`, `nick`, `title`, `suffix`, `date`; for a place: `name`, `lang`, `date` | Another name for a person (a married name, the spelling of another record) or a place (its name in another language, or before a renaming). `surnames` is a list of `{"surname": ..., "origin": ..., "prefix": ..., "primary": ...}`, only `surname` required; `origin` is a Gramps origin type such as `Patrilineal`, `Taken` or `Patronymic`. A person needs `first_name` or `surnames`, a place `name`. One the person or place already has, by the fields given, is a skip; a person's own primary name again (same first name and surnames, and the same type when one is given) is a conflict |
| `remove_alternate_name` | `target` | the fields of `add_alternate_name`, `expect` (`present`, `absent`) | Takes the one other name that matches every field given off the person or place. Two matches are a conflict: give more fields. None follows [Removals and expect](#removals-and-expect) |
| `set_external_id` | `target`, `system`, `id` | `url` | The id another tree gives this person or record. `system: "FamilySearch"` (or `Family Search`) writes the attribute `_FSFTID`, where Gramps' FamilySearch support and its GEDCOM export read a FamilySearch tree id (`GWT0-001`); any other system writes an attribute `<system> ID`. `url` (a person or a repository) adds the link too. Another id of the same system already there is a conflict, never replaced: `set_attribute` replaces one on purpose |

`attach` and `target` take objects with one key, the kind of object: `{"person": "I0042"}`, `{"event": "key:birth-john"}`. Kinds: `person`, `family`, `event`, `citation`, `source`, `media`, `place`, `repository`, `association` and `child_ref`, the link between a child and a family, written `{"child_ref": {"family": "F0003", "child": "I0042"}}`. A child_ref carries citations and notes (no media, no attributes); that is where a doubtful parent link gets its source and its "probable" note. Mark the link with `probable` on `link_child` rather than with a separate `add_note`, so the mark cannot be left out. A link found to be wrong but not taken out yet is best marked with a note on its child_ref starting with `[wrong link]`: `unlink_child` removes that note together with the link, and until then anyone reading the tree sees the doubt. The child must already be in that family. An association is written `{"association": {"person": "I0042", "target": "I0107"}}`, with `"relation": "DNA"` when the person has more than one association with that target; it carries citations and notes (no media, no attributes) and must already exist. A citation goes on a person, family, event, media object, place, child_ref or association; a source, repository or citation holds none, so a reading you cannot tie to one of those yet goes in an `add_note` on it.

Every `update_*` op takes `private` (`true` or `false`) in `set`: the object's own private flag, which hides it from a guest login.

### Removals and expect

`detach`, `fix_ref`, `remove_tag`, `unlink_child`, `unlink_spouse`, `unlink_event`, `delete` and `remove_alternate_name` take something away. When the thing is not there, the op is a conflict, already on the first dry run: a mistyped ID or a wrong target never passes as a skip with 0 conflicts. `expect` says what the list knows:

- `expect: "present"`, the default: the thing must be there.
- `expect: "absent"`: it may already be gone, and then the op is a skip (a no-op, see [Prove a list landed](#prove-a-list-landed)).

Three cases tell a removal that already happened from a mistyped ID, and skip it:

- `--verify` asks whether the list landed, and there nothing left to remove is what the op leaves.
- A rerun after a crash: an earlier `--apply` of the same list (the same file, by its sha256) logged the op as `done`. `gwt-apply` reads those logs where it keeps its own (under `$XDG_STATE_HOME/gwt-apply/<tree>/`, or beside `--log PATH`), so the rerun skips the removals that landed and goes on with the rest. For an edited copy, supply the same `--log PATH` or the earlier log file. The deployment, tree and full removal op must match, including the key, targets and ruling. The log stores a digest of the API root. Older logs without that digest can confirm the original list but cannot confirm an edited copy. Without that evidence, review the removal before using `expect: "absent"`.
- A retry of an op whose earlier try wrote and lost its answer reads the change back as done.

Gramps can clear both sides of a spouse link in one write. If the run stops there, the next run reads the successful family write from the log and finishes the reason note on the same person. With the default expectation, `--verify` checks the attachment and the complete text, including the family prefix. A changed reason stops the run.

A `detach` whose object is gone, when a `delete` op of the same list takes it (detach a note, then delete it), follows the same rule; without that `delete`, an object the tree does not have is a conflict.

`attach_existing` is the other way round. Without `expect`, a target that already has the link is a skip; with `expect: "absent"`, the list says the link is not there yet, so finding it is a conflict. `--verify` and a rerun of the same list, whose earlier `--apply` logged the op as `done`, read the link as landed and skip.

### Updates and expect

`update_note`, `update_citation`, `update_source` and `update_media` need `expect` to change their main field (see the table). `update_person`, `update_event`, `update_place` and `update_family` take an optional `expect` object instead: for each field of `set` you want guarded, the value the object had when you read it, written the way `set` writes it (`""` for none). Before anything is written, each field `expect` names is compared with the tree:

- The field still has the `expect` value: the op writes the new value.
- The field already has the value `set` gives it: nothing changes for that field. A rerun and `--verify` of a landed list stay a skip, not a conflict.
- Anything else: someone changed the field since. The op is a conflict, in the dry run and in `--apply`, and nothing of it is written. The conflict line shows the value the tree has now: `Event E0042 no longer has description 'Baptised at home' (it has 'Baptised in church'); read it again`.

```json
{"op": "update_event", "key": "fix-birth", "ruling": "book-42 p. 7", "event": "E0042",
 "set": {"description": "Baptised at home, born the day before", "date": "1890-03-16"},
 "expect": {"description": "Baptised at home", "date": "1890"}}
```

Text compares exactly, case and accents included; only spaces at either end are ignored. Dates compare as dates, so `1890-3-16` and `1890-03-16` are the same value; a place (`place`, `enclosed_by`) compares by the place its Gramps ID or `key:<key>` names. A field `set` changes and `expect` leaves out is not compared, as before. The list check refuses an `expect` that is not an object with at least one field, a field that is not in `set`, and a value `set` would refuse. `update_family` takes no `father` or `mother` in `expect`: it never replaces a parent it finds, so there is nothing to guard.

Place names, place types and person names are compared without case, accents or repeated spaces: `Mónte  Alto` matches `monte alto`.

Types (event, note, place, family, attribute, repository, media type) are Gramps' internal English names, whatever language the web UI shows: `Research`, `Transcript`, `Baptism`, `Parish`. A name the server does not recognise is stored as a new custom type, separate from the built-in one; whether a translated name is recognised depends on the server's language, so do not rely on it. Custom types the tree already uses are written as they are.

Dates are written in this format: `1890`, `1890-03`, `1890-03-14`, optionally after `abt`, `bef` or `aft`, and optionally after `est` or `calc`. Ranges are `bet 1890 and 1895`, spans `from 1890 to 1895`. A range or span that ends before it starts, such as `bet 1895 and 1890`, is refused. The two ends are compared only as far as both are written, so `bet 1890-03-14 and 1890-03` is in order. No calendar has a year 0, so `0`, `0-05-12` and `french 0` are refused; leave the date out when there is no year. A full date must be a real calendar day: `1890-02-31` is refused, `1892-02-29` is not. A date in the Julian or French Republican calendar starts with `julian` or `french`: `julian 1700-02-11`, `julian bet 1700 and 1701`, `french an XII-01-01` (or `french 12-01-01`; French months are 1-12 and 13 for the extra days). It keeps its own day, month and year, as Gramps stores them, and sorts on the Gregorian day it fell on, so `julian 1752-09-02` sorts the day before `1752-09-14`. Each calendar has its own leap years: `julian 1700-02-29` is a real day, `french 4-13-06` is not. A date that only makes sense as words is written `text: the winter of the great flood`, and Gramps keeps it as text, unsorted. Anything else is refused rather than stored as text.

The prefixes `fr` and `republican` are aliases for `french` and follow the same date rules.

### Example

All people here are invented.

```jsonl
{"op": "add_person", "key": "p-john-smith", "ruling": "R-12", "first_name": "John", "surname": "Smith", "gender": "M"}
{"op": "add_place", "key": "pl-st-mary", "ruling": "R-12", "name": "St Mary", "type": "Parish", "enclosed_by": "P0007", "lat": 39.51, "long": -89.26}
{"op": "add_event", "key": "e-john-birth", "ruling": "R-12", "person": "key:p-john-smith", "type": "Birth", "date": "1890-03-14", "place": "key:pl-st-mary"}
{"op": "link_child", "key": "l-john-parents", "ruling": "R-12", "family": "F0003", "child": "key:p-john-smith"}
{"op": "add_citation", "key": "c-john-bapt", "ruling": "R-12", "source": "S0011", "page": "book 3, folio 12v, no. 40", "confidence": 3, "attach": [{"event": "key:e-john-birth"}, {"person": "key:p-john-smith"}]}
{"op": "add_media", "key": "m-john-bapt", "ruling": "R-12", "file": "scans/smith-baptism-1890.jpg", "path": "sources/parish/smith-baptism-1890.jpg", "desc": "Baptism of John Smith, 1890", "attach": [{"citation": "key:c-john-bapt"}]}
{"op": "add_note", "key": "n-john-parents", "ruling": "R-12", "type": "Research", "text": "[probable] Parents taken from the index only.", "attach": [{"child_ref": {"family": "F0003", "child": "key:p-john-smith"}}]}
{"op": "add_note", "key": "n-john-godparents", "ruling": "R-12", "type": "Research", "text": "Godparents: Peter Brown and Mary Green.", "attach": [{"person": "key:p-john-smith"}]}
{"op": "unlink_child", "key": "u-mary-parents", "ruling": "R-13", "family": "F0005", "child": "I0077", "reason": "The baptism of 1893 names another mother; this family came from a namesake."}
{"op": "set_attribute", "key": "a-john-occupation", "ruling": "R-12", "target": {"person": "key:p-john-smith"}, "type": "Occupation", "value": "miller"}
```

The dry-run prints one block per op:

```
[done] e-john-birth (add_event, ruling R-12)
    create Event: {"_class": "Event", "handle": "gwt7f36...", "type": "Birth", ...}
    update Person gwtaf04...: birth_ref_index: -1 -> 0; event_ref_list: [] -> [{"ref": "gwt7f36...", "role": "Primary"}]
[skip] c-john-bapt (add_citation, ruling R-12)
    reused C0123 (same source and page, confidence)
    skip: Event E0456 already has it in citation_list
```

### Build a list from one act

Run `gwt-act act.json > changes.json` to generate a source and a citation attached to an existing event. The command validates the list locally. Review it with `gwt-apply changes.json --explain --lang en` and dry-run it with `gwt-apply changes.json`.

```json
{"ruling": "R-14", "slug": "act-1", "title": "Example register", "page": "12v", "event": "E0001"}
```

Use a unique `slug` of lowercase letters, digits and dashes for the operation keys. An optional `file` adds a scan. Supply `transcript` and `margin_reading` together to add a transcription. Each entry in `declared` gives a `page` and an `attach` list for an additional citation. Confidence defaults to 4 for the main citation and 3 for each declaration.

### A batch of scanned acts

One `add_media` op per scan, each attached to its citation, gives a batch that can be run again. Make the plan first with the dry run: it lists each file as `would upload` (or `skip` when the MD5 is already in the tree) and writes nothing. Then run it with `--private-new`, so the new media objects are private, and read the closing lines: every `file: uploaded` was read back and matched. A second run of the same list is all `skip`.

```
{"op": "add_media", "key": "m-act-1", "ruling": "R-14", "file": "scans/act-0001.png", "path": "actas/act-0001.png", "desc": "Baptism act 1, folio 12v", "attach": [{"citation": "C0101"}]}
{"op": "add_media", "key": "m-act-2", "ruling": "R-14", "file": "scans/act-0002.png", "path": "actas/act-0002.png", "desc": "Baptism act 2, folio 13r", "attach": [{"citation": "C0102"}]}
```

Send a few files per run and check the closing lines before the next one: the requests go one at a time, never in parallel.

### Results

Each op ends with one status, and the last line of the run counts them:

- `done`: the op wrote something.
- `skip`: everything it would write was already in the tree, so nothing was sent. A rerun of a list that was fully applied is all `skip`, its removals too ([Removals and expect](#removals-and-expect)).
- `conflict`: the tree disagrees with the op in a way only a person can settle.
- `error`: the server refused, kept failing after `--retries` tries, or the op itself failed (the error names the exception). The run stops there.

A write can land on the server while its answer is lost: a timeout, a dropped connection, a 5xx, or "database is locked". The op then starts over from fresh reads, finds its change already in place and writes nothing more. That op is `done`, not `skip`, because this run made the change, and it says which request lost its answer:

```
[done] u-note (update_note, ruling R-12)
    answer lost on try 1: PUT /notes/gwt1a2b...; the re-read shows the change in place
1 done (answer lost: 1), 0 skip, 0 conflict, 0 error
```

When the re-read did not find the change and a later try wrote it, the op is plain `done` and the line ends `the re-read did not find it, so this try wrote it`. That write cannot leave a second copy: an update replaces the whole object, and a new object gets the same handle on every try. When an op whose answer was lost later ends in a `conflict` or an `error`, the same line says `the server may hold that write`. `--revert` treats such a write as made either way.

### Reuse only what is the same

An existing object an op finds (the page on that source, the event of that type and date) stands in for the new one only when every other field the op sets is equal, and the plan says so: `reused C0123 (same source and page, confidence)`. A field the op leaves out is not compared: an `add_citation` without `confidence` reuses the citation of that page whatever its confidence, and the default of 2 applies only when a new citation is made. When the found object differs, the op is a conflict that names it, the field and the fix, and nothing is written.

| Op | Found by | Must also be equal, when the op sets it |
|---|---|---|
| `add_citation` | source and page | `confidence`, `date` |
| `add_event` (no object made by its key yet) | type and date on that person or family | `place`, `description` |
| `add_note`, `add_transcription` | text on a target | `type` |
| `add_source` | title | `author`, `pubinfo` |

So a firm fact never ends up carrying a weak citation. If one op cites a page with confidence 1 for one event and a later op cites the same page with confidence 3 for another, the second is refused:

```
conflict: Citation C0123 has the same source and page with confidence 1; this op says 3: raise it with update_citation, or give this role its own page
```

Within one list the same pair is refused before any request. **One page text per role**: give each role its own page text, for example `book 3, folio 12v, no. 40 (baptism)` and `book 3, folio 12v, no. 40 (godparent)`, so each citation keeps its own confidence and date.

`add_media` still reuses by MD5 alone, the `[probable]` mark of `link_child` is still found by its prefix, and an object an earlier run made by the same key is skipped as before (an `add_person` only when it still names the same person, and an `add_citation` only when it still cites the same source and page, below), so a rerun of an applied list is still all `skip`.

**A person key stands for one person.** An `add_person` whose key already made a person is a skip only when that person still has the op's first name and surname (compared without case and accents) and, when the op gives them, its gender and Gramps ID. Otherwise the op is a key collision: it names each field that differs, with the tree's value and the op's, and the list stops before the ops that would hang evidence on the wrong person. A key reused in another list for someone else is caught this way. Two cases still skip:

- a field an `update_person` of the same list sets on that person (`key:<key>`, or the Gramps ID the `add_person` gives), since the list itself changes it;
- an op an earlier `--apply` of this same list logged as `done` (the logs `--apply` reads to resume, in the default folder or next to the same `--log` stem), so an unchanged list skips even after a later edit by hand.

Outside those cases, a person corrected since the list landed (by hand or by another list) is a collision too, for example when a changed list is run again or verified with a `--log` that has no apply log beside it. If it is the same person, make the `add_person` match the tree or drop it from the list: later ops that say `key:<key>` still find the person. If it is another person, give it a new key.

```
conflict: key collision: 'p-john' already made Person I0042, and it differs: first_name 'Jon' in the tree, 'John' in this op. If it is the same person, corrected since, make this op match the tree or drop it (key:p-john still finds the person); if it is another person, give it a new key
```

**A citation key stands for one source and page.** An `add_citation` whose key already made a citation is a skip only when that citation still has the op's source and page (compared without the spaces around it). Otherwise the op is a key collision, and nothing is attached: reusing the citation would give this act the source and page of another one. The same two cases still skip:

- a source or page that an `update_citation` of the same list sets on that citation (`key:<key>`, or the Gramps ID the `add_citation` gives). Only the values the list sets fit; any other source or page is a collision;
- an op an earlier `--apply` of this same list logged as `done`.

If it is the same citation, corrected since, make the `add_citation` match the tree. If it is another one, give it a new key.

```
conflict: key collision: 'c-bapt' already made Citation C0042, and it differs: page 'folio 12' in the tree, 'folio 40' in this op. If it is the same citation, corrected since, make this op match the tree; if it is another one, give it a new key
```

The other `add_*` ops do not compare what a key already made yet: a reused key there is a skip whatever the object says, so keep keys unique across lists too.

### DNA matches

Gramps Web's DNA view shows, for a person, every association with relation `DNA` and parses the notes on that association. The first line of a note is the CSV header and every other line one segment, so the note text goes in exactly as the DNA view expects it; `add_note` stores it as given. A match is three ops (all people invented):

```jsonl
{"op": "add_person", "key": "m-kit-a17", "ruling": "R-40", "first_name": "Ruth", "surname": "Example", "tag": ["dna-match"]}
{"op": "add_association", "key": "a-kit-a17", "ruling": "R-40", "person": "I0042", "target": "key:m-kit-a17", "relation": "DNA"}
{"op": "add_note", "key": "n-kit-a17", "ruling": "R-40", "text": "Chromosome,Start Location,End Location,Centimorgans,Matching SNPs\n7,1000000,9000000,12.5,1500", "attach": [{"association": {"person": "I0042", "target": "key:m-kit-a17"}}]}
```

An association lives inside its person, and a `PUT` rewrites the whole person, so writing associations one by one gets slower with every match: a tested person with thousands of matches is a large object rewritten once per op. `gwt-apply` holds them instead. Every association a run adds to one person goes in a single `PUT`, made when the run ends or as soon as another op reads, writes or merges that person (the segment note on an association, for example). Each `add_association` still reports `done` or `skip` on its own, the dry run shows the same thing, and the log has one `op` line per op plus a `held-write` line for the write itself. If that write fails, every op it carried reports the error and a rerun adds what is missing; a write whose answer was lost is read back first, so nothing is added twice.

### Merges

A merge deletes its loser, so it says everything it will do before it does it. The dry run lists, list by list, what moves from the loser to the winner (events, citations, notes, media, attributes, names, families), which families (for an event merge, which people and families) now point at the winner instead of the loser, which of the loser's families merge with the winner's because they share the partner, and the loser that goes away.

The merge itself is the server's (`POST /api/people/<winner>/merge/<loser>`, `POST /api/families/<winner>/merge/<loser>`, `POST /api/events/<winner>/merge/<loser>`), the same code the Gramps Web merge screen runs, so references are moved by Gramps and never by hand-written `PUT`s. `merge_place`, `merge_source` and `merge_citation` call the same kind of endpoint for their class. `merge_repository` is the exception: Gramps Web had no repository merge when it was written, so it moves each source's entry with a `PUT` and then deletes the loser with `DELETE`. On a person merge the winner keeps its own name, gender, birth and death; `use_loser: ["birth"]` makes the loser's birth event the winner's birth instead (likewise `death`). That change is written to the winner before the merge. Every merge op stops with `winner and loser are the same` when both name one object, for example a loser `key:e-new` whose `add_event` reused the winner itself: a merge of an object into itself would delete it.

Before writing a new `merge_person`, the tool checks people with matching normalized given names and surnames. If both have a Primary Birth on the same exact Gregorian day, or both have a Primary Baptism on the same exact Gregorian day, the merge stops for review. A reason or a namesake waiver cannot override this check. Partial and estimated dates do not trigger it. A rerun checks for a completed merge first.

Before the merge, the winner gets a note that records it: `Merged Person I0042 (John Smith) into this person (ruling R-12). <reason>`, and on its last line `Loser handle: <handle>`, the Gramps handle of the loser. The note is how a rerun knows the merge is done: when the loser is gone and the winner has that note, the op is skipped; a missing loser without a note usually means a conflict. Family merges have the extra checks below. The handle tells the loser apart from an object that got its Gramps ID later (see below).

When a list includes `merge_family`, a person merge records matching family pairs in its note before the request. Each pair has the two family IDs and handles. The pair lets a retry check for reassigned IDs. If Gramps combines the families itself, the later family merge checks the surviving handle and looks for the absent loser's `Merged Gramps ID` on the winner. A missing family without evidence still stops the run.

A list can make an object and then merge it away: `add_family` with key `f-new`, then `merge_family` with winner `F0001` and loser `key:f-new`. The same holds for every add whose class has a merge op: `add_person`, `add_family`, `add_event`, `add_place`, `add_source`, `add_repository` and `add_citation`. After the first apply the object made by `f-new` is gone. A rerun or `--verify` of that list finds the note of its `merge_family` on `F0001`. So the `add_family` skips with `already merged into F0001` instead of making the family again, and the merge skips too. The add looks for the note before it looks for an object to reuse, so a winner that now has the same fields as the add (the same place name and type, say) is not reused. It also looks before it reads the person or family that `add_event` puts the event on, the source that `add_citation` cites and the parents of `add_family`: the list may have merged those away too, and the add still skips instead of stopping on the missing Gramps ID. An op between the two that names `key:f-new` skips as well: it ran before the merge, since a list runs in order. It is never sent to `F0001`, which kept its own values in the merge. An op after the merge that names `key:f-new` still stops, as it did on the first run. An add can also reuse an object the tree already has, found by its fields, and the merge then takes that object away. Its key does not show whether that object is still there. So when an object still has the Gramps ID that the merge note names as the loser, and the add would reuse that object (the same place name, type and parent place, say), the run stopped between the note and the merge: the rerun reuses the object again and the merge runs. An object that the add would not reuse is not the loser: it got the Gramps ID after the merge freed it, so the add skips. `add_person` never reuses an object, so it reads no such ID. The handle the merge note records settles it too: an object with the loser's Gramps ID but another handle is not the loser, even when the add would reuse it, so the add skips. For a note that 1.7.0 or earlier wrote, which records no handle, an earlier `--apply` of the same list that logged the merge as done also counts as proof that the merge landed. When the winner has no such note, nothing changes: if the run stopped before the merge, the rerun finds the family by its key and then merges it, and if the family is gone with no note, the add makes it again. `--verify` writes nothing in either case.

A list can also merge a winner away again: `merge_person` with winner `I0004` and loser `I0005`, then `merge_person` with winner `I0001` and loser `I0004`. Gramps moves the note of the first merge on to `I0001` with the rest of `I0004`'s notes. So when a rerun finds the winner of a merge gone, it reads the merge on the one object that holds that merge's note now, and the merge skips with `already merged into I0001`. This works for every merge op and for chains of any length. An add that the list merged into such a winner skips as well, so a second `--apply` of a chain that starts with an add writes nothing. When no object holds the note, or two do, the rerun stops on the missing winner as before. A direct update before the second merge skips once that merge has landed. Other operations that need the missing ID still stop on apply.

The Gramps ID of a gone winner can name another object by the time of the rerun. For example, the chain above merged `I0004` away, and then a new, unrelated person got `I0004`. That person does not have the merge note. So when a winner lacks the note of its merge, the rerun also looks for the one object that holds it. When one object does, the merge landed: the add and the merge skip with `already merged into I0001`. A later merge of the list with loser `I0004` reads that ID as gone, so it skips when its own note shows that it landed. The new `I0004` is never merged. An op of the list that names `I0004`, before the merges or between them, stops with `the note of this list's merge into it is on I0001 now, and that ID names another person`, and `--verify` reads it on `I0001`. The first op that names a merge winner by its Gramps ID reads that merge, so this holds wherever the op sits. When no object holds the note, or two do, nothing changes, because nothing shows that the merge landed: the add makes its object again and its merge runs, and a merge without an add stops on the missing note. The dry run shows this before the second `--apply`.

The same can happen to a loser's Gramps ID. A list merges `I0005` into `I0004`, and then a new, unrelated person gets `I0005`. On a rerun the merge finds a person with `I0005`, but not the one its note records as the loser: the handles differ. So the merge skips with `already merged into I0004, and I0005 names another person now`, and the new `I0005` is never merged. This holds for every merge op, also when the merge is the only op of the list. An op of the list before the merge that names `I0005` stops with `the note of this list's merge of it is on I0004 now, and that ID names another person`, and `--verify` reads it on `I0004`. When the note records another loser and neither the winner nor one other object holds the note (no object holds it, or two others do), the merge and that op stop instead. When the person with `I0005` is the one the note records, the run stopped between the note and the merge, and the rerun merges it. An add whose object the list merged away skips when another object has that object's Gramps ID now. Only when that object has the handle the note records is it the loser of a merge that stopped: then the rerun reuses it and merges it. For a note that 1.7.0 or earlier wrote, with no log that shows the merge as done, the rerun reads the object as that loser when the add would reuse it. The dry run shows all of this before the second `--apply`.

A merge note that version 1.7.0 or earlier wrote has no `Loser handle` line. For such a note the rerun cannot tell the loser from a new object with its Gramps ID. It skips the merge only when an earlier `--apply` of the same list logged the merge as done; otherwise it reads the object with that ID as the loser and merges it, as those versions did. Check the dry run before you rerun an old list whose losers' Gramps IDs may have been given out again.

A merge note is an ordinary note, so a person can edit it in Gramps Web. The rerun reads the last line that starts with `Loser handle: `, wherever it is in the note, so a line added after it, or blank lines at the end, change nothing. Edits to that line itself do change what the rerun reads:

- **The line is deleted, or its `Loser handle: ` label is changed.** The note reads as one that 1.7.0 or earlier wrote. The rerun skips the merge only when a log of an earlier `--apply` shows it as done. Otherwise it merges and deletes the object that has the loser's Gramps ID now, even when that object is an unrelated one.
- **The handle is changed to another value.** The object with the loser's Gramps ID no longer matches the note, so the rerun reads it as an unrelated object and skips. If the run had stopped between the note and the merge, the real loser is not merged; merge it by hand or restore the handle.
- **A second `Loser handle: ` line is added after the first.** The last one counts.

Leave the `Loser handle` line as the merge wrote it.

On a first run a person merge reads the affected families when the list also contains a family merge. An add, an op that names a merge winner or loser, and a merge whose loser is there read the merge note only when an earlier run wrote it, and they learn that from the list of note handles, which the merge reads anyway. A merge that stops before it writes its note leaves that one read of the note list. An add that an earlier `--apply` of the same list logged as done reads its winner even when the merge note is gone, since someone may have deleted the note and left its handle on the winner.

### Private by default

`--private-new` saves every object the run creates with `private` set: a person, family, event, place, source, citation, media object or note. The tags `--tag` makes are not marked, because a Gramps tag has no private flag. Gramps Web hides private objects from a guest login, so a tree that shows guests only a chosen set of people never shows a new object to them. Members and every role above them still see private objects. Without the flag every created object is public; no op can set `private`.

The flag covers only the objects this run creates. An object that already exists keeps its own value: the objects the run changes, and the ones an earlier run made without the flag. A rerun of a list that already landed skips every op, so it makes nothing private, and `--verify` does not compare `private`. Mark those with `private: true` in an `update_*` op, or by hand in Gramps Web.

Private objects are also hidden from some of the toolkit's own reading. `gwt-check` reports each new object under its `private` check (leave that out with `--ignore-check private`, [check options](check.md#options-of-check)), and it does not read private citations and notes as evidence for a parent link ([links](check.md#what-the-records-say-about-parent-links-links)) or for an act. `gwt-leads` holds back private people and ignores private events.

## Read a list in one minute (`--explain`)

`gwt-apply changes.jsonl --explain` reads only the change list (no server, no snapshot, nothing written) and prints what applying it would do, in plain words: a one-line count by kind of change, one numbered line per op, and a closing warning when the list deletes or merges something that already exists. Spanish by default, `--lang en` for English.

```
$ gwt-apply changes.jsonl --explain
La lista tiene 7 cambios: fusiona 1, borra 1, crea 5
1. Crea a Ana Example (mujer)
2. Crea a Luis Sample (hombre)
3. Crea la familia de Luis Sample y Ana Example con 1 hijo
4. Añade un evento matrimonio (1872-05-04, P0007) a la familia Luis Sample y Ana Example
5. Cita la fuente S0011, página "libro 3, folio 12v", en el evento matrimonio 1872-05-04, la familia Luis Sample y Ana Example
6. Fusiona la persona I0002 en Ana Example (se queda Ana Example) (razón: misma persona en dos lecturas)
7. Borra la nota N0005
OJO: toca lo que ya existe: 1 borrado, 1 fusión
```

Objects the list itself creates (`key:<key>`) are narrated with the name of the op that creates them, so a line reads "Ana Example", not `p-ana`. The list is validated first: a malformed list prints its problems and exits `2`. `--explain` combines with no other mode (`--apply`, `--verify`, `--snapshot`, `--save-overlay`). What it cannot say: whether a person it touches is living, or whether an op would conflict with the tree — that needs the dry run or `--verify` against a snapshot.

## Reread a slow readback

Some servers answer a read a moment before the write shows. With `--apply --reloop N`, an op that stopped with `readback differs` is read again, at most N times, `--reloop-wait` seconds apart (default 2). The rereads use the verify comparison and never send a write, so nothing is put twice. An op that reads as landed becomes done. An op that still differs after N reads becomes a conflict. Each read is logged as a `reloop` event with the key, the attempt, the state and a short diff. The run ends with a `VERIFY: k of N op(s) in the tree` line. `--reloop` without `--apply` is refused. Use it with a single writer only.

## Carry on past a conflict (`--continue-on-conflict`)

By default the first conflict or error ends the run: every later op is "not run". A list of independent ops loses its good tail that way, for example when one `link_child` writes but its readback differs. With `--apply --continue-on-conflict`, the run goes on. Only the ops that name a failed op by `key:` (in any field, at any depth) are held back; they are reported as `error` with `not run: needs key:NAME, which did not land`. A held-back op counts as failed for the ops that name it, so the chain is held back to its end. Every other op is applied as usual. The batch still ends with the conflict, so the exit code and the `VERIFY` line tell the truth about what is missing. Run the same list again later: what landed reads as `skip`. `--continue-on-conflict` without `--apply`, or together with `--until-done`, is refused. Use it with a single writer only.

Limits to know. The hold-back follows `key:` references only: a later op that touches the same object by its Gramps ID or handle after a failure is not held back and goes on, so check the order of the list. `key:` is looked for in every field of an op, at any depth, so a free-text field that starts with `key:` would hold its op back by mistake. A held association whose final combined write fails turns into an error when it is flushed, but its key is not yet counted as failed for the ops that name it; that has no visible effect today and is a known weakness.

## Wait for another apply (`--wait-lock`)

By default an `--apply` that finds another apply's live lock stops at once (see [Safety rules](#safety-rules)). With `--apply --wait-lock SECONDS` it waits up to that long instead, reading the lock every 10 seconds and saying on stderr who holds it and how long its lease has left. When the holder lets go, or its lease ends, the run takes the lock and goes on. Waiting writes nothing: the lock is still taken by the same test-and-set as before, so two runs that wait together cannot both get it. If the time is up with the lock still held, the run stops as it always did and writes nothing. The wait never lasts past the end of the holder's lease (15 minutes without a refresh), so on Gramps Web API 3.26.0 or later a holder that died needs no `--break-lock`: two runs that wake at the moment its lease ends both try to put their name in the old note, and the server lets one through. On an older server a run that waited for a dead holder stops at the end of the lease and asks for `--break-lock` (see [Safety rules](#safety-rules)). `--wait-lock` is refused without `--apply`, with `--break-lock` and with `--revert`.


## Progress while it runs

The per-op list (`[done] key ...`) and the totals are printed when the run ends, so a long batch used to show nothing for minutes. Now every op that was read prints one line on stderr as soon as it finishes, flushed at once: `progress 12/170 key done`. The status is the op's own (`done`, `skip`, `conflict`, `error`); an association write that is held for one combined PUT prints `held`, because its final status comes when that write is made. Ops that `--until-done` does not read again print no line. Send stderr to a file (`2> progress.log`) and `tail -f` it to watch a run.

## Repeat until nothing is left (`--until-done`)

A slow tree can land one op per pass: the write goes through, the readback still shows the old object, and the op is only confirmed on a later read. With `--apply --until-done`, the whole pass repeats on the live tree until one pass writes nothing (`0 done`), at most `--until-done-max` times (default 30). What a pass wrote reads as `skip` in the next one, so nothing is put twice. A pass that stops on an op (a slow readback, an error) does not make the next pass read the whole list again: the next pass starts at the op that stopped it, and the ops before it, which the pass confirmed as `done` or `skip`, are not read again (they print as `skip`, `not read again: an earlier pass confirmed it`). The key map of a pass carries over, so a later op that names an earlier one by key still finds the object it ended up as. Without this, a list that lands one op per pass read the first n ops again on pass n, so the reads grew with the square of the list. A list with a merge op keeps whole passes (an op before a landed merge skips on state the add built while it was read), and a `skip` that carries a reason is read again, never counted as confirmed. The `NOOP:` line counts only the ops the last pass read: the ones it did not read again are left out of both numbers (so the line can read `NOOP: 0 of 0`). The final `VERIFY` still reads every op once; an op whose readback failed is not written again in the same pass — `--reloop N` reads it again, and only a later pass that finds the tree still without it writes it again. The batch ends with one `VERIFY: k of N op(s) in the tree` line over the whole list. A pass cap that is reached while writes still land says so, and the same command can simply be run again. A write whose answer was lost and whose next read shows neither the old nor the sent object, or no read at all, ends the passes: someone else may have written that value, and another pass would overwrite it. `--until-done` without `--apply` or with `--snapshot` is refused: every pass plans on the live tree. Use it with a single writer only.

## Prove a list landed

`--verify` answers "is this list in the tree?". It is a dry run: it writes nothing and takes no lock. It exits `0` when every op comes out `skip`, and `1` when any op would write, conflicts or errs. Under each op that would write, it says why:

- `missing: <class> key <key>`: the object the op makes does not exist. A merge that has not happened reads `missing: merge Person I0002 into I0001`, an association `missing: Person I0001 DNA association with I0007`.
- `differs: <class> <ID> <field> <in the tree> != <the list>`: the object is there, and a field the op sets has another value.

```
$ gwt-apply changes.jsonl --verify
VERIFY (nothing written) on tree example, run 20261025-101500-a1b2c3, reading the server, 3 op(s)
[skip] n-census (add_note, ruling R-12)
    skip: Note N0031 already made by key 'n-census'
    skip: Person I0001 already has it in note_list
[skip] c-folio (add_citation, ruling R-12)
    ...
[done] u-raise (update_citation, ruling R-12)
    update Citation C0001: confidence: 1 -> 3
    differs: Citation C0001 confidence 1 != 3
1 done, 2 skip, 0 conflict, 0 error
VERIFY: 2 of 3 op(s) in the tree; 1 not (see the missing, differs, conflict and error lines above)
```

A direct update before a merge or deletion can outlive its target. A rerun skips that update when the merge is confirmed or the deletion was logged as done. `--verify` also accepts the absence of a later deletion's target. The update does not run on the winner.

A merge counts as applied when the loser is gone and the winner has the note the merge op wrote ([Merges](#merges)). A later op that names the loser by its Gramps ID is read on the winner instead of stopping with `no Person with Gramps ID ...`, and the plan says `Person I0002 was merged into I0001: reading it there`. So a list applied before a merge, and the merge list, both verify after the merge. Only `--verify` follows a merge this way; a plain dry run or `--apply` still stops on the missing ID.

What it does not see:

- An automatic family merge without a merge note or merged ID. A missing family alone cannot prove which family survived. Check those with `gwt-check` instead ([lesson 18](hard-won.md#18-a-merge-brings-the-losers-events-along-and-a-second-run-of-the-list-does-not-skip)).
- An object a list made by key and that was later merged away by another list: its key no longer finds it, so the op reads `missing`. A merge in the same list is recognised ([Merges](#merges)).
- A field changed after the apply on an object a list made by key: the key finds the object and the op skips, as in any rerun ([Reuse only what is the same](#reuse-only-what-is-the-same)). An `add_person` is the exception: a changed name, gender or Gramps ID reads `conflict`, unless this list's own `update_person` set it or the verify reads this list's apply log. An `update_*` op does compare its fields, so a value someone changed back reads `differs`.

`--json FILE` writes one object per op of the list, in order, for scripts. It works with any run that has a change list, not only `--verify`:

```json
[
 {"key": "n-census", "op": "add_note", "status": "skip", "reason": ""},
 {"key": "c-folio", "op": "add_citation", "status": "skip", "reason": ""},
 {"key": "u-raise", "op": "update_citation", "status": "done", "reason": "differs: Citation C0001 confidence 1 != 3"}
]
```

`status` is `done`, `skip`, `conflict`, `error`, or `not run` for an op the run never reached (after a conflict, or when the pre-flight found likely duplicates). `reason` is the missing and differs lines joined with `; ` for `done`, the conflict or error line for those, and empty for `skip`.

A skip has three causes. The op may find what this list made by its key on an earlier run (a rerun). It may match an object the tree already had and reuse it (`reused ...`, `already has that child`, `already links it`). Or it may find an object the tree already had exactly as the op asks: an `update_*` with the same values, an `add_tag` whose tag is already on, a removal with `expect: "absent"` whose thing is already gone, a `set_attribute` already set. The last kind is a no-op. Its row carries `"noop": true` and the skip line as `reason`, and after the summary line the run prints, whenever there is a skip:

```
NOOP: 2 of 3 skip(s) found the tree already as the op asks (t add_tag, u update_note)
```

On a list's first dry run every skip should be a no-op. A chain that refuses any other skip can accept exactly these and still stop on a list that already ran. A no-op does not tell who made the value: on a rerun it is what the earlier run wrote. So a list whose keyed ops skip as well has run before.

Right after the summary line, and before the `NOOP:` and `VERIFY:` lines, the run prints a tally of what the ops changed, by verb and class (a tag made for the batch is not counted):

```
TALLY: create 1 Person; update 1 Person
```

A dry run writes nothing, so its `done` only means "would write", and the tally says it: `TALLY (dry run, simulated, nothing written): would create 1 Person; update 1 Person`. The IDs of the new objects are not in it: the server assigns them. A run that wrote nothing prints `TALLY: nothing`. A write whose answer was lost counts once a later try of its op reads it back in place; a write the server refused never counts.

Use `--verify --snapshot` with a fresh snapshot to verify offline ([Checking an apply quickly](#checking-an-apply-quickly)).

## Snapshots

A dry run against the server reads the tree op by op, which takes hours for a list of thousands of ops. With a snapshot it reads nothing from the server:

```sh
gwt-apply --save-snapshot tree-0412.json.gz                     # the whole tree, once; a few minutes
gwt-apply changes.jsonl --snapshot tree-0412.json.gz            # dry run, offline, needs no settings
gwt-apply changes.jsonl --snapshot tree-0412.json.gz --apply    # checks the snapshot is current, then writes
```

`--save-snapshot` pages through every object of every class and writes them, as the API returns them, to a new gzip JSON file; it never overwrites one. A write during the read shifts the pages, so before it writes the file it lists the `change` stamps of every class, reads again what is missing or moved, and repeats until nothing moves. If the tree is still changing after 10 rounds it writes no file and says so. The dry run on a snapshot plans exactly as against the server, op by op, and never opens a connection.

`--save-snapshot` only reads: with `--apply` it exits 2 before logging in. Save the snapshot, then apply the list in a second command.

`--apply` with a snapshot first plans the whole list on the snapshot, offline. If the plan stops at a conflict, nothing is written. Then it reads the `change` stamp of every object in each class the plan touched, one request per class, and refuses to write if, since the snapshot:

- an object the plan read or would change was changed, deleted or made (a keyed object made by an earlier run counts: after a crash, take a new snapshot),
- an object the list only names by its Gramps ID, such as the place of a new event, was deleted or has another ID now, or an ID that was free is taken, or
- a class the plan searched as a whole (names for namesakes, places, sources, citation pages, media checksums) gained or lost an object, because the plan's "already there" answers could be wrong.

Then it applies, reading from the snapshot. Before each `PUT` of an object read from the snapshot it reads the object's `change` stamp from the server, and stops with an error if it moved. Objects the run itself wrote, and the people whose family lists the server updated for it, are read from the server from then on.

### What a list would break, before it is applied

`--save-overlay FILE` goes with `--snapshot` and a plain dry run (not `--apply` or `--verify`). After the plan it writes the tree as the plan would leave it, as a new snapshot file that [`gwt-check`](check.md) reads. It never overwrites a file. Then `gwt-check` says which problems the list would add, using the rules it already has (a child born before a parent, a parent too young, a death before a birth):

```sh
gwt-apply changes.jsonl --snapshot tree-0412.json.gz --save-overlay after.json.gz
gwt-check check after.json.gz --baseline tree-0412.json.gz    # exit 1: the list adds a finding
```

Findings the tree already had are counted as known, so only the new ones show. Objects the plan creates have no Gramps ID yet, so they carry stand-ins: a letter, `9` and six digits (`I9000003`). A family the plan writes is put in its members' family lists, as the server would. This is a plan, not the server: it shows what the rules see in the planned tree, and it says nothing about ops the plan stopped on (a conflict or an error leaves the overlay partial). Nothing is written to the tree.

### Checking an apply quickly

After an apply, prove it landed with `--verify` ([Prove a list landed](#prove-a-list-landed)). Against the server that rereads the tree op by op. Instead, bring the snapshot taken before the apply up to date and verify on it, offline:

```sh
gwt-apply --save-snapshot tree-0413.json.gz --since tree-0412.json.gz   # only what changed since 0412
gwt-apply changes.jsonl --verify --snapshot tree-0413.json.gz           # exit 0: every op is in the tree
```

A `gwt-check` dump works anywhere a snapshot does (`--snapshot`, `--since`): `gwt-check dump`, or the `--save-dump` of a `gwt-check check --from PRE`, holds the same objects as the API returns them. So a writer that refreshes its dump after each apply with `gwt-check check --from PRE --save-dump POST` verifies on that same file, with no second read of the tree:

```sh
gwt-check check --from pre.json.gz --save-dump post.json.gz   # the gate: what the apply changed, read in seconds
gwt-apply changes.jsonl --verify --snapshot post.json.gz       # exit 0: every op is in the tree
```

The header line dates a dump by when its read began (`read_started`), or by when it was written (`dumped_at`) if it has no `read_started`; that time is only shown, never compared. A dump that records no tree or lacks a type is refused with exit `2`: take a new one. A dump `gwt-check` marked `settled` stopped reading again while other writes went on, so it is not one moment's view of the whole tree: verify on it only when nothing else writes to that tree.

`--since` reads one list of `change` stamps per class, then only the objects whose stamp moved and the new ones, and leaves out the deleted ones; it repeats this until nothing moves. It also reads again two kinds of object whose stamp may not have moved: those stamped at or after the moment the older snapshot's read began, minus 2 s, and the father, mother and children of every family that changed or went away. The new file holds what a full `--save-snapshot` would, so the check is as strong as `--verify` against the server: an object the list touched and someone changed afterwards, or one that went away, makes its op come out `done` or `conflict` instead of `skip`. That holds for any change since the older snapshot, not only the ones the list made, so the new snapshot is also the one to plan and apply the next list on. The older file's `read_started` comes from the clock of the machine that read it and stamps from the server's clock, so keep both in step (NTP). A file without it is taken to have begun its read an hour before its `taken` or `dumped_at`; one with no time at all is read again whole.

## Safety rules

- **Dry-run by default.** Without `--apply` nothing is written. Reads run, so the plan reflects the real tree, and objects the plan would create are kept in memory so later ops can refer to them.
- **The whole list is checked before the first request**: known ops and fields, a `ruling` and a unique `key` on each op, references that are Gramps IDs or keys, dates in the format above, media files that exist, a reason and the compared IDs on every `allow_namesake` and `allow_new_couple` (which goes only on a family with both parents), a reason on every `probable`, no two ops that are the same change under different keys (everything but `key` and `ruling` equal), and no two `add_citation` ops that cite the same page of the same source with a different `confidence` or `date`. Values have the right kind: every text field is a non-blank string (`first_name` or `surname` of `add_person` may be `""` when the other is non-blank, and `page` of `add_citation` may be `""`, and any optional text may be `""` or `null`, which means none), `children`, `attach` and `use_loser` are lists, `namesake_of`, `new_couple_of` and `tag` are a name or a list of names, and `confidence` is a whole number from 0 to 4. A value of the wrong kind is reported here instead of failing halfway through the run, after earlier ops wrote.
- **Duplicates are looked for before the first write.** After login, and before any op runs, every `add_person` is compared with everyone in the tree and with the other people the list makes. It is flagged when someone has the same first name and surname, or the same first given name and first surname and also a birth or baptism year within two years, a parent in common or a spouse in common. Every flag is printed at once and nothing is written; an op clears a flag by naming that person in `namesake_of`, with `allow_namesake` and a `namesake_reason`.
  On a rerun, siblings the list has already linked to the intended family can share a parent without triggering a fresh warning. A matching full name or close birth years still triggers review.

  Couples are checked the same way: every `add_family` with a father and a mother is compared with every tree family that has both parents and with the other families the list makes. It is flagged when each spouse has the same given names as one of the other couple and shares a surname word with them (particles such as `de`, `la` or `y` do not count), either way round, so two couples that only share common given names are not flagged. Waiving each parent with `allow_namesake` keeps the person apart, not the couple: a list that adds a second Bob Example and a second Anna Example and marries them is flagged against the tree's Bob x Anna Example family until the `add_family` names that family in `new_couple_of`, with `allow_new_couple` and a `new_couple_reason`. Two `add_family` ops of one list need the waiver on only one of them, either one, and it still holds when the list is run again after a partial run already made the first family. An `add_family` whose father and mother already have a family together, in the tree or from an earlier `add_family` of the same list, is not compared at all, because the apply reuses that family (a father and mother written the other way round are not that family, and are compared). A one-parent `add_family` is not compared: when that parent already has a family with no partner, the apply reuses it.
- **Read before every write, skip what exists.** The same event type and date on that person or family; the same page on that source; a media object with the same MD5; a note with the same text on a target; a family with the same parents; a place with the same name, type and parent; a source with the same title; a link that is already there.
- **Reuse only what is the same.** An object found that way stands in for the new one only when every other field the op sets is equal too; otherwise the op is a conflict. See [Reuse only what is the same](#reuse-only-what-is-the-same).
- **No silent namesakes.** A new person whose first name and surname already exist in the tree stops the run until the change list either uses the existing ID or says `allow_namesake`, with the reason and the IDs it compared. The reason goes into the plan and the log.
- **Repositories.** Link a source to a repository only where the source is unambiguous, for example the archive named in the register's own title, and never from a guess. A source that already lists the repository is never linked twice: a different `call_number` or `media_type` is updated in that entry. `merge_repository` moves the loser's call number to a source's entry when the winner's is empty, so a throwaway repository made to try a merge should have no call number.
- **One birth and one death.** If the person already has a `Birth` (or `Death`) in role `Primary` with another date, `add_event` is a conflict. Correct the existing event with `update_event` instead of adding a second one. `move_event` of a `Primary` birth or death onto a person who already has one is a conflict whatever the dates: merge the two with `merge_event`.
- **One apply per tree.** `--apply` takes a lock before its first write and holds it to the end: a private note with a fixed handle and Gramps ID `GWTLOCK`, inside the tree, so it works whichever machine the apply runs on. Creating it is the test: the server refuses a second object with the same handle. The note says which run, host and process hold it and until when; the holder moves that time 15 minutes ahead while it works and deletes the note when it stops, also on Ctrl-C, `SIGTERM` or `SIGHUP`. On Gramps Web API 3.26.0 (Gramps Web 26.11.3) and later, if the lease is expired or in the second half of its 15-minute window at release time, the holder does not delete the note (an expired note is left for the next apply's conditional takeover, and a live one in its second half is expired via a conditional `PUT` carrying `If-Match`), so a late release cannot remove a successor's lock. A second `--apply` on the tree stops before writing, names the holder and says how many seconds are left on its lease. A lock whose holder died (power cut, `kill -9`) expires after 15 minutes. What happens then depends on the server. From Gramps Web API 3.26.0 the next apply takes the lock over and says so: it writes its own name in the old note with one `PUT` that carries `If-Match`, so when two applies see the same expired lock, one gets it and the other stops without touching it. An older server has no such conditional write, and neither does an answer without a strong `ETag`: a delete and a create would let the second apply delete the lock the first one just made. There an expired lock is refused, and you take it with `--break-lock`, from one apply at a time. `--break-lock` also takes a lock that has not expired. Use it only once you have checked on the holder's host or container that it stopped: the holder may run on another machine, so a PID checked on yours proves nothing. A holder that finds its lock gone stops. A dry run takes no lock, and says so when an apply holds the tree. While the lock is held, an export of the tree includes the lock note.
- **An apply stops at the first conflict or error by default.** With [`--continue-on-conflict`](#carry-on-past-a-conflict-continue-on-conflict), later operations can still run.
- **Writes are narrow.** A merge deletes its loser (through Gramps' own merge, or for `merge_repository` with a `DELETE` once no source lists it). `delete` and `delete_place` remove unreferenced objects and keep the record in the log for `--revert`. Both read the live object right before the delete: one that changed since the snapshot is a conflict and stays, and so is one that changed after a try to delete it got no answer. `unlink_child` removes the marks on the link it takes off. Objects are created with `POST /api/objects/`. Changes to an existing object are a `GET` followed by a `PUT` of the same object with only the named field changed. Right before the `PUT` the object is read again; if it changed since the op read it, the op starts over, so an edit made before that read is not overwritten. An edit that lands between that read and the `PUT` still is: see the lost update under [Traps](#traps).
- **Busy server.** An uncertain object update first goes through [readback and reconciliation](#object-update-verification). For retryable failures, including "database is locked", any 5xx, a request that timed out or lost its connection, or an object that changed since it was read, the op waits `--retry-wait` seconds and starts over from fresh reads. A create whose answer never came is looked up again before the op tries it a second time, so a timeout cannot make an object twice. A login answered 429 (the server rate-limits logins) waits and tries again; a login that times out, the run's first one included, is retried like a read. The whole-tree list reads before the first op retry the same way: the duplicate check, which lists every person, event and family, and on an `--apply --snapshot` the check of what changed since the snapshot. One slow list read does not end a run that has written nothing. A `Retry-After` header is read as seconds or as a date, and waited for up to an hour.
- **Redirects.** A login or a write follows a 307 or 308 only on its own server (the same host and port, or `http` to `https` on the standard ports). Any other redirect stops with an error that names the new address, and nothing is sent there. Set `GWT_URL` to the server's final address.
- **A log of every call.** One JSONL line per API call with the op's `key` and `ruling`, the method, path, status, and the body of every write, between a `start` and an `end` line ([The log](#the-log)). The password and the token are never logged.
- **Reruns.** Inspect uncertain writes before retrying. After a crash, run the same list again with `--apply`: what was written is skipped, a removal an earlier apply of it logged as done is skipped, and an object that was created but not yet linked gets linked. For a corrected copy, use the [earlier log](#removals-and-expect) to identify unchanged removals. A rerun without `--apply` is only a dry run, and it exits `0` even when ops would write; `--verify` is what proves a list landed.

## Speed

An op costs a few requests, and on a real server the writes dominate: 100 to 150 ms for a `POST` or `PUT` on a LAN, while a single read takes about 20 ms. Two things help.

- **Lookups are read once per run.** Gramps ID to handle, "does this handle exist", and the whole-class lists the checks need (sources by title, places by name, media by checksum) are each one `GET` per class for the whole run, with the run's own writes added on top. They stay right because the [lock](#safety-rules) keeps other appliers out. The lock does not stop someone editing in the web UI, so do not edit a tree by hand while an apply runs: a source or place added by hand halfway through is not in the lists, and the run would make a second one. The object an op changes is still read fresh, and read again right before its `PUT`.
- **Run it near the server.** Every request pays the round trip. A client behind a VPN that sends the server's traffic the long way round can take 250 ms a request where the LAN takes 70 ms; for a long list, run `gwt-apply` from a machine on the server's network.

There is a `POST /api/transactions/` endpoint that takes many changes in one call, and `gwt-apply` does not use it. It wants objects in Gramps' internal form (types as `{"_class": "EventType", "value": 12, "string": ""}`, which no read endpoint returns), it answers "Object has changed" when the old object is sent in the form a `GET` returns, and its own documentation says it does not keep references or the birth and death indexes in step, so it can leave the tree inconsistent.

`apply/bench/` measures this on a throwaway server: `synth.py seed` fills an empty tree with invented people, `synth.py ops` writes an invented change list, and `run.py` runs `gwt-apply` with a timing session and prints the requests by kind.

## Recipes

Each recipe is a list you can paste, with invented IDs; replace them with the tree's. Every one is checked against the op rules by a test, so the docs cannot drift from the code.

<!-- recipes:start -->
```jsonl
{"op": "update_family", "key": "mother-f0100", "ruling": "R-20", "family": "F0100", "set": {"mother": "I0200"}}
{"op": "unlink_child", "key": "unlink-i0300", "ruling": "R-20", "family": "F0101", "child": "I0300", "reason": "The baptism names the parents of F0102, not these."}
{"op": "link_child", "key": "link-i0300", "ruling": "R-20", "family": "F0102", "child": "I0300"}
{"op": "unlink_spouse", "key": "unlink-i0400", "ruling": "R-20", "family": "F0103", "spouse": "I0400", "reason": "A namesake was made the mother; the marriage act names another woman."}
```
<!-- recipes:end -->

- **Add a mother or a father to a family that has none.** `update_family` with `set.mother` or `set.father` fills the empty place; the server adds the family to that person's own list (see the `update_family` row above). It never replaces a parent: a family that already has another mother or father is a conflict (merge the two people with `merge_person` if they are one), and so are a person who is already the other parent or a child of that family, and a couple that another family already has (`merge_family`). If the family does not exist yet, use `add_family` with the parent and `children`.
- **Move a child to another family.** `unlink_child` from the wrong family with its `reason`, then `link_child` into the right one, in that order in the same list. Nobody is deleted; the reason stays on the child as a Research note. A note or citation on the old link is a conflict unless `drop_link_sources` says what to do with it.
- **Take a wrongly linked spouse out of a family.** `unlink_spouse` with the `family`, the `spouse` and the `reason`. The person and the family stay; `update_family` can then fill the place with the right person. If the family lists events (a marriage describes this very couple), `unlink_spouse` is a conflict: `unlink_event` or `move_event` those events first, in the same list.

## Traps

These are the mechanical mistakes `gwt-apply` makes impossible. The lost update is the one exception: it is made rare, not impossible.

- **A vital event added twice.** An agent adds a birth the person already has. Here the op is skipped when the type and date match, and refused when a different birth or death exists.
- **A Gramps ID where a handle belongs.** `"place": "P0007"` in an event body stores a dangling reference. Here every reference is resolved to a handle by the tool, and a bare handle is refused in the change list.
- **Media uploaded the wrong way.** `POST /api/media/` with the file creates a new object stored under a name the server derives from the checksum, outside the folder layout you keep, and a repeat call makes another one. Here the media object is created with `POST /api/objects/`, with your `path` and the file's MD5 as `checksum`, and the file is stored with `PUT /api/media/<handle>/file?uploadmissing=true`, which writes it to that path and changes nothing in the record. A file whose MD5 is already in the tree is not uploaded again. After each upload the file is read back (`GET /api/media/<handle>/file`) and its byte count and MD5 are compared with the local file; a short or different file is an `error` on that op, and a read back that fails is one too. A file already on the server is not read back. So after a read back error, check that file by hand before running the list again: download it (`GET /api/media/<handle>/file`) and compare both its byte count and its MD5 with the local file, because a file of the right size can still differ: the second run finds the media object by its key, the server answers that the file is already there, and nothing reads it a second time. A media object whose `path` is its own MD5 and extension at the root of the media folder (`<md5>.jpg`) was made by the other route; it works, but `add_media` with your own `path` is the one that keeps the folder layout.
- **A change beyond its ruling.** An agent asked to add a citation also "tidies" a name. Here each op touches only the objects and fields it names, every write carries its `ruling` in the log, and there is no generic "PUT this object" op.
- **A lost update.** Two writers read the same person and the second `PUT` erases the first one's change. gwt-apply guards against it twice. Right before the `PUT` it reads the object again: an object taken from a snapshot must still have the snapshot's `change`, or the op stops with "changed since the snapshot"; an object read live must still match the previously read semantic object, or the op starts over. The semantic comparison ignores the top-level `change`, `_read`, `_snap`, `extended`, `profile` and `backlinks` metadata and recursive `_class` transport tags; it does not ignore other stored fields. Then the `PUT` carries the `ETag` of that last read as `If-Match`, and the server compares it with a hash of the stored object. If another writer landed in between, the server answers 412, their change stays, and the op ends as a `conflict` that names the object and says someone else changed it. Neither `--until-done` nor `gwt-run` tries it again: check the object, then run the list again. The `If-Match` part needs Gramps Web API 3.26.0 (Gramps Web 26.11.3) or later, where a plain `GET` returns the object's own hash; a `GET` with `backlinks` does not, so its `ETag` is never used. A compressed response adds `:gzip` or `:br` to the `ETag`, which `PUT` accepts only from 3.27.1, so gwt-apply removes it for every version. Before 3.26.0 the `ETag` is never that hash (up to 3.23.x it is a hash of the response body, from 3.24.0 a hash of the request cache key), so `If-Match` always answers 412 there. gwt-apply reads the server's version once per run (`GET /api/metadata/`) and sends no `If-Match` to an older server or to one that does not say its version; there, a write that lands between the read and the `PUT` is still overwritten. The same is true when the answer has no `ETag`, or a weak one (`W/"..."`, which some proxies make when they compress), because the server does not check weak ones. On every version the server compares the hash just before its own database transaction, so a very small window stays. The takeover of an expired [lock](#safety-rules) has the same window.
- **Half-applied runs.** A crash between creating an event and linking it leaves an orphan, and a naive rerun creates a second event. Here the key gives the event a fixed handle, so the rerun finds it and only adds the link.
- **A misnamed type.** A type string the server does not recognise silently becomes a new custom type, so the object no longer groups with the built-in one. Use the internal English names.
- **Login storms.** Several logins in a few seconds get 429. Here the client spaces logins out, waits on 429, and reuses one token until it expires.

## Traps from real applies

Ten rounds of LLM-driven applies on two trees, each followed by a verification pass, turned up these mechanical failures. The left column is what happened; the right column is what covers it now.

| What went wrong | Covered by |
|---|---|
| An event's `place` held a Gramps ID instead of a handle | `gwt-apply`: references are resolved by the tool, bare handles refused |
| The same marriage was added twice to one family | `gwt-apply`: same type and date on the family is skipped |
| An event was created but linked to nobody | `gwt-apply`: create and link are one op, and a rerun links a created event |
| A child link pointed to notes that were never created | `gwt-apply`: every reference is read before it is written |
| A new place duplicated one already in the tree | `gwt-apply`: same name, type and parent is reused, ignoring case and accents. Alternative names and spelling variants are not caught: search before adding |
| A birth date was written into the baptism event | `gwt-apply`: one op per event, with its own date |
| A citation, note or media object was left with no references | `gwt-apply`: `add_citation`, `add_media` and `add_note` require `attach` |
| Two ops cited one page with different confidence; the second was folded into the first, and a firm event kept only the weak citation | `gwt-apply`: [reuse only what is the same](#reuse-only-what-is-the-same); one page text per role |
| A media object was linked to one citation when two needed it | Change list: one `attach` entry per target; the second op with the same file reuses the object by MD5 |
| Birth and death pointers left at -1 or pointing at the wrong event | `gwt-apply` sets the pointer when it adds a `Primary` birth or death and none is set. A baptism without a birth leaves it at -1, by design |
| A correction was interrupted halfway by a usage limit | `gwt-apply`: rerun the same list, unedited; done ops skip, removals included |
| The apply printed the password in its output | `gwt-apply`: the password and token never reach the output or the log |
| New events had no place although their description names one | Change list: give `place`. Verification: count events without a place |
| New places used by events had no coordinates | Change list: give `lat`/`long` on `add_place`, or geocode after the apply. Verification: count places used by events without coordinates. Containers that no event uses stay without coordinates, so the map shows one marker per event |
| The geocoder put a place on a same-name building or the town centre | Verification: check each new point against a map |
| Events had no date although the source gives a range | Change list: use `bet A and B`, `bef`, `aft` |
| Notes repeated values the reviewer had rejected | Change list: the text is the author's job; fix the source file too, or the next apply copies it again |
| Citations from machine indexes were written at high confidence | Change list: set `confidence` by your own rule |
| Person and family links were one-sided | The server keeps them in step when a family is written; `gwt-apply` writes families, never a person's family lists |
| Listing the whole tree with `profile=all` answered 500 | Verification: page through large trees (100 per page) |
| The verifier's dump was older than the tree and reported false gaps | Verification: dump the tree after the apply, not before |

Two habits from those rounds belong around every apply, with or without this tool: export a backup of the tree before writing (`POST /api/exporters/gramps/file`) and compare its checksum after copying it; and prove the verification script can fail by running it on a copy of the dump with errors injected.

## A backup stored by the server (`--server-backup`)

```bash
gwt-apply changes.jsonl --apply --server-backup
```

With `--apply`, `--server-backup` asks the Gramps Web server to store a backup of the tree (`POST /api/backups/`) after the tree lock is taken and the plan has passed its checks, and before the first write. If the server does not store it, nothing is written and the run exits 1. The backup id is printed and logged as a `server-backup` event. It only creates a backup: `gwt-apply` never calls the server's restore, and a restore stays a decision for a person.

What the server allows decides how often to use it. Gramps Web API's defaults: backups are off until the server sets a backup directory (`BACKUP_DIR`; without it the answer is HTTP 501), a tree gets at most 10 backups a day (`RATE_LIMIT_BACKUP`, HTTP 429 after that), and the server keeps the newest 5 per tree (`BACKUP_KEEP`) and deletes older ones, a backup made by hand included. So use `--server-backup` on the first run of a session, not on every block, and keep an export for anything older. Creating a backup needs an owner or admin login; a lower role gets HTTP 403. Every refusal names its status and stops the run before it writes. A server with a task queue answers 202; the run waits up to 10 minutes for the task, and if it gives up the server may still store that backup.

The backup is taken while the tree lock is held, so it holds the lock note (`GWTLOCK`). A restore brings that note back; within 15 minutes of the backup, or at any time on a server older than Gramps Web API 3.26.0, the next apply then needs `--break-lock`. A `--revert` ignores the backup request in the log: it is not a change to the tree.

Only an owner or admin can create a backup, so a writer that is an editor needs a second login for it. Put `GWT_BACKUP_USERNAME` and `GWT_BACKUP_PASSWORD` of an owner or admin of the same tree in the `--config` file or the environment (the environment wins, as for the other keys). With `--server-backup`, that login makes the backup, on the writer's `GWT_URL` and `GWT_TREE`, and must land in that tree; the writer keeps the lock and makes every write. The backup login's calls go into the writer's log marked `backup_login`, with no credential. `gwt-apply` sends that login only the backup calls (`/backups/` and `/tasks/<id>`) and follows no redirect for it, but the server would allow it everything an owner can do, so guard it like any owner password. A token cannot do this: a `sync` token never gets the backup permission, so `GWT_BACKUP_TOKEN` is refused, as is only one of the two keys (exit 2, before any request). Without `--server-backup` the keys are ignored, so one `--config` serves every step of a `gwt-run`.

A dry run needs no backup, so `--server-backup` without `--apply` is refused.

## Undo a run

A backup restores the whole tree. When one run went wrong and the rest of the tree has moved on since, undo only that run:

```bash
gwt-apply --save-snapshot before.json.gz   # or gwt-check dump before.json.gz, right before the run
gwt-apply changes.jsonl --apply --log run.jsonl
gwt-apply --revert run.<run id>.jsonl --pre before.json.gz           # plan: prints every step, writes nothing
gwt-apply --revert run.<run id>.jsonl --pre before.json.gz --apply   # undo, then read each object back
```

`--pre` must be a `--save-snapshot` or a `gwt-check dump` of the same tree, taken right before the run. A `.gramps` export is not accepted. The revert refuses, with exit 2 and nothing written, a copy of another tree, a copy taken after the run's first write, and a copy that already holds an object the run made.

`--revert` reads the real run's log: the file `--log` named, or the one under `$XDG_STATE_HOME/gwt-apply/<tree>/` (or `~/.local/state/gwt-apply/<tree>/`) that the run printed on its first line. It ignores dry-run lines and the `start`, `end` and `refused` lines, and reads the pre-run copy, and goes through the writes newest first. A write whose answer was lost, or that came back 5xx or "database is locked", counts as a write: the server may have done it.

| In the log | Step |
|---|---|
| PUT of an object that exists in the pre-run copy | `restore`: the object goes back to its pre-run copy, once, however many times the run wrote it |
| POST of a note, citation, event, place, source, repository or tag | `delete`, after every restore, and only once nothing points at it |
| DELETE of an object: the `delete` op, the mark `unlink_child` removes with a link, the loser of `merge_repository` | `recreate`: the object is made again from its pre-run copy, or from the copy the log line keeps, with the same handle and Gramps ID, before the objects that pointed at it are restored |
| anything else: a person or family the run made, a merge done by the server, a media upload or file replacement | `manual`: the server also edits the objects around these, so restore the backup |

The revert never overwrites anything that differs from what the run left:

- An object that changed since the run is a `skip` line that says why (for one the run made, also when someone added a citation, a photo, a note or a private flag, or gave it another Gramps ID, and also when that happens while a busy server makes the revert repeat the delete), and so is a delete of something a changed object still points at.
- A delete reads the object's backlinks first. While anything still points at it, it is kept: a later run that used the same `--tag`, or attached the note somewhere else, keeps the tag and the note.
- A restore is `manual` when the pre-run copy is older than what the run read. Restoring it would also undo the edits made in between.
- An object the run made is `manual` when the answer to its create was lost and the log therefore does not hold its Gramps ID: nobody can tell whether someone gave it another one. A tag has no Gramps ID, so it is deleted as usual.
- An object already as before the run is a `skip` too, so running the revert twice is safe.

With `--apply` the tree lock is taken before the plan reads anything. Each object is read again right before it is written, and an object that changed since the plan is skipped. Busy answers are tried again. If the revert stops halfway, run the same command again: what is already undone reads as a skip. At the end it reads every restored object back and checks every deleted one again.

The exit code is 0 when the run is undone. It is 1 on a problem, when a `manual` step is left, or when an object changed since the run and was left alone. The revert writes its own log, as an apply does: with `--apply`, `gwt-apply-revert-<run id>.jsonl` in the same per-tree folder, or `<stem>.<run id><suffix>` next to `--log`; a plan writes one only with `--log`. A revert is a tree write like any other, so run it as that tree's only writer and check the tree after it.

## Try a list again: --retry-guard

A run that is killed, or that gives up on a busy server, may leave a write whose outcome nobody knows. Without the flag, a rerun of the list reads the tree again and writes the list's values, also over an edit someone made in between. With `--apply --retry-guard --log PATH`, the run first reads the earlier logs of the same list and tree next to `PATH`. The line before every `PUT` and `DELETE` holds the object as it was. When such an object is now neither as it was nor as the list wrote it, no op of the list writes over it or deletes it, the other person's change stays, and the log gets a `no-retry` line that names the object. What the list itself wrote to the object since is no such change, but what the server refused to write is not the list's. An op that finds its own change in place still looks at the whole object, so an edit of another field stops the run too. The log also keeps which object each Gramps ID and `key:` meant for each op (`named` lines). With `--snapshot` it does so for the whole list before the first write (`planned`), also for the ops the run never came to; without it, only for the ops that ran. Once a run began to write, an op whose reference names another object in a later run is a conflict, and it touches neither. So is one whose reference named no object (a `delete` with `expect: absent`) and names one now, unless the list itself made it, and one whose `key:` was the list's own new object and is now an object someone else made. A `no-retry` line settles the matter: look at the object, and the next run of the list goes on. `gwt-run` always passes the flag. It does not go with `--revert`, which compares every object with the log anyway.

## Place maintenance

Give `merge_place` a `winner` and a `loser`, with an optional `reason`. The tool refuses different known types, different sets of parent places, containment in either direction, unsupported references, and a latitude, longitude, code or private flag on the loser that differs from the winner. The research note records the loser's ID, name and handle. The dry run models changes to events and child places for the operations that follow.

`delete_place` takes `place`, `reason`, `expect_unreferenced: true`, `key` and `ruling`. It refuses remaining backlinks. A missing place causes a conflict unless you set `expect: "absent"`, verify the list, retry a lost reply or rerun a deletion logged as done for the same list. First use `update_event`/`update_place` to move references, or use `merge_place`.

Plan with `gwt-apply changes.jsonl` and save a backup before applying. A server merge requires a backup to undo. For a `delete_place`, `--revert` can recreate the place from the pre-run snapshot or the record in the log.

## Repair a one-sided child link

`repair_child_backlink` takes `family`, `child`, an existing `citation`, and explicit `frel` and `mrel` strings, plus the usual `key` and `ruling`. Without a citation it takes `mechanical_reason` instead (exactly one of the two): the link then carries a Research note that starts with `mecánico:` and the reason, made just before the one Family PUT, and a rerun skips only when that note is on the ref. It requires the person's parent-family list to already include that family. It adds a missing Family ChildRef with the citation on that ChildRef in **one Family PUT**. It is not a parentage inference, a general new-child operation, or permission to choose Birth relationships without evidence. An existing ref with different relationships or citation is a conflict, not silently replaced. An exact ref and citation is an idempotent skip.

The private log marks the older Person link that reversal must preserve. Keep pre-run images of **both Family and Person**. The API can automatically remove the older person-side family link when reversing the Family child ref. Reversal therefore may require **two PUTs**, with checks and readback: restore Family, then compensate only that removed Person link at its original position. It is not atomic rollback. Drift stops automatic reversal; a failure after the Family PUT can leave a partial reversal requiring inspection and completion from the persisted log/preimages. `unlink_child` is not this operation's inverse. No automatic rollback on an uncertain response, and no claim of server compare-and-swap or protection against every concurrent writer.

## Record an estimated year

`estimated_date` takes `person`, `vital` (`birth` or `death`), `way` (`about`, `before` or `after`), `year`, `rule` and `events`, plus the usual `key` and `ruling`. It is meant to be filled from a row of `gwt report estimated-batch` that has no `conflict`: the row's rule goes in `rule` and the Gramps ids behind it in `events`.

It writes the year as `about`, `before` or `after` that year with the quality `estimated`. A month or a day cannot be given: the `year` is a whole number from 1000 to 1950. A note of type Research on the event says `FECHA ESTIMADA: regla <rule>, eventos <events>`. Nothing is cited: an estimate is not an act, so a citation-based check never takes it for one.

- A person with an empty Primary birth (or death) event gets the date and the note on that event, in one Event PUT. A person with no such event gets a new one, linked as Primary, and the vital pointer is set when the person had none.
- A vital event that already has any date, even a text one, is never touched: the op skips. A rerun and `--verify` therefore skip too.
- A private person is a conflict. A year after 1900 is a conflict unless the person has a Primary Death, Burial or Cremation event, so someone who may be living never gets an estimate.
- Two empty Primary events of the same kind are a conflict to review by hand. An event where the person is only a witness is not the person's own.
- `--revert` takes the date, the note and a new event back like any other op.

Use the estimated year as a search hint. Review the evidence behind the rule before applying the list.

## Object update verification

Normal CLI updates now keep an exclusive-created private mode-0600 log, flush and fsync the preimage before PUT, then GET the written object and compare its semantic fields with the intended object (server change stamps and transport class tags excluded). An event reference or child reference written without its empty `attribute_list`, `citation_list`, `note_list` and `private` flag reads back with them, because the server fills them in; the comparison fills the same defaults on both sides, so that is not a mismatch. Any other difference, a private flag the server set included, still is. A failed preimage write prevents that PUT. A 200 response without matching readback is not success. This concerns object PUTs, not proof of create/delete/merge/media restore coverage.

Readback treats an empty spouse handle and `null` as the same empty slot. It compares the stored date values, calendar, modifier, quality and new-year day. It ignores what the server derives from them: the year, the sort value and the display text, such as `before 1717`. A date that is only text has no values, so its text must match.

After a timeout or server failure, the client reads once to distinguish the intended object, unchanged preimage, and divergent/unknown state **before an operation can be retried**. It never immediately resends the PUT. Divergence or unreadable reconciliation stops automatic retry; landed/unchanged states retain the existing operation-level re-read and idempotence path. Inspect a failed operation's private log before repeating it manually. Direct library callers must supply `log_path` to retain persistent preimages; normal CLI writes supply it automatically. Logs contain private tree data and must not be published.

Pre-read, write and readback are separate requests. From Gramps Web API 3.26.0 the PUT carries `If-Match`, so the server refuses it with 412 when the object changed after the pre-read; before that version nothing makes the PUT conditional. This does not establish exclusive access against every other writer, close the gap between the server's If-Match check and its DbTxn, or prove complete backup restoration. Use the reviewed small scope and an appropriate operational window. Reversals must also preserve older reciprocal links and require their own preimages and checks.
