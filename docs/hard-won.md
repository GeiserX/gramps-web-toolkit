---
title: "Lessons from running AI agents on genealogy research"
description: "Real failures with rate limits, git, Gramps Web, sources, Spanish registries and agent runs, each with what happened, why, and the rule adopted."
---

# Hard-won lessons

Each entry here is a failure that cost us time, data or an account, and the rule we adopted so it does not happen again. They come from about 30 research rounds run by AI agents against two Gramps Web trees and Spanish, French and Italian archives, in October 2026. How the pipeline fits together is in [pipeline.md](pipeline.md).

Format: what happened, why, and the rule.

## Rate limits and blocks

### 1. Volume got a FamilySearch account suspended and an IP blocked

**What happened.** On 2026-10-20 at about 02:40 the account's sign-in page said it was suspended, and one box's IP got `403` with `errorCode 15` from FamilySearch's security layer. That night one agent was harvesting the catalog through the API while about 15 research and sweep lanes called the record and image endpoints in parallel from three IPs.

**Why.** Each lane paced itself, but nothing paced the total. Fifteen polite lanes add up to one abusive client.

**Rule.** One shared gate for every lane that touches the site, with one common pace (see [pipeline.md](pipeline.md#rate-limit-gates)). Every request goes through `wait`, every warning through `hit`, which pauses everyone. No catalog harvests. Cache every good answer so a repeat costs nothing.

### 2. The per-IP ceiling is below about 10 requests a minute, sustained

**What happened.** After the first block we moved to a second account on another IP, with a gate that started at one request every 6 seconds and sped up while there were no warnings. At 10:50 the same day that IP was blocked too: 461 requests in 42 minutes, one every 4.8 to 6 seconds.

**Why.** A gate that speeds up until it gets a warning finds the limit by crossing it, and the penalty for crossing is a day-long block, not a warning.

**Rule.** Restart at one request every 15 seconds, with a floor of 8 seconds. Give each lane a daily budget (we use about 80 requests). A block parks the gate for 24 hours, and lanes carry on with other sources. Do not move the traffic to another IP to dodge a block, and never to the owner's home IP.

### 3. A "no result" during a block is not a negative

**What happened.** Lanes kept recording "nothing found" after the block started. Those lines would have closed searches that were never really run.

**Rule.** Any result from a site after a known block time is suspect. It goes back on the list, and the ledger row is marked `blocked`, not `none`.

### 4. The official API is not an option for personal projects

**What happened.** We checked whether a FamilySearch API key would solve the limits. The application form says personal and read-only projects are rejected, and that the API gives no search over historical records.

**Rule.** Plan for the website's limits, not around them.

### 5. Automation browsers get blocked at login

**What happened.** FamilySearch's login (behind Incapsula) answered 403 and then "session expired" to headless Chromium, and to any browser launched with `--enable-automation` or a user-agent override. Cloudflare's managed challenge never cleared in Playwright's bundled Chromium. The same kind of block hits Geneanet, Gallica, Geni, MyHeritage and the Spanish national library.

**Rule.** There is no shortcut. A login that refuses an automated browser is a refusal, not a puzzle: sign in by hand in an ordinary browser, as the person who owns the account. Do not automate the login, do not change browser flags or the user agent to get past it, do not solve a challenge by program. The session of a person who signed in by hand is used only by `gwt-read familysearch` ([read](read.md#familysearch)): from a mode 600 file the secret store wrote, sent only to familysearch.org, one request at a time per account, and stopping on any block. If a site blocks, stop, wait hours, and tell the person who decides.

### 6. The shared browser profile is not yours

**What happened.** A lane read cookies from `contexts()[0]` on a remote Chrome. That context is the persistent profile other tools and sessions use.

**Rule.** Every lane opens `browser.newContext()` and works only there. To keep a login between runs, save `context.storageState()` to the lane's own file.

### 62. The full-text search throttles quietly: empty answers, not a block page

**What happened.** After about six quick calls in a row, FamilySearch's full-text search answered empty for a few minutes. Nothing said so: no 429, no block page, exit 0. Lanes read those answers as negatives, and two lanes pacing themselves separately still crossed the limit together.

**Why.** This throttle hides inside a normal-looking empty result, and per-lane pacing cannot see the other lanes' calls.

**Rule.** All lanes share one pace through `gwt-gate` pointed at the same state dir: about one full-text call every 25 seconds for the whole machine. An empty answer from a faster run is not a negative; rerun it through the gate.

## Git and disk

### 7. `git grep HEAD` in a partial clone fetched thousands of packs

**What happened.** To save laptop disk, the research repo was cloned with `--filter=blob:none` and a sparse checkout. Lanes then ran `git grep -n -i <term> HEAD`. Grepping a revision reads blobs from the object store, so git fetched every missing blob from the server one at a time, each as its own pack. A day later the repo had 9,167 packs, the endpoint security agents scanned each new file, and the laptop's load reached 42.

**Why.** In a partial clone, any command that reads many blobs that are not on disk (`git grep <rev>`, `git log -S`, `git log -G`, `git log -p`) turns into one network fetch per object.

**Rule.** Grep the working tree (`rg`, or `git grep` with no revision). For files outside the sparse checkout, use the server's code search or a full clone on a server. `git show HEAD:<path>` for one known file is one fetch; thousands of them are thousands of packs (lesson 57). If load spikes, look for `index-pack --promisor` in `ps` and check `packs:` in `git count-objects -v`.

### 8. Git auto-maintenance repacks filled the disk

**What happened.** The laptop dropped to 1.1 GB free. 10.5 GB of it was `tmp_pack_*` files in the research repo. Every lane commit started `git maintenance run --auto`, which repacked the whole 5 GB store into a temp pack. Several ran at once, ran out of space, and the next commit started them again.

**Rule.** In a large repo that many agents commit to, set `maintenance.auto false` and `gc.auto 0` locally. Repack by hand at a quiet time, on a server.

### 9. Parallel lanes in one checkout share the git index

**What happened.** A lane ran `git add <its paths>` and then `git commit`. The commit also carried two renames another lane had staged.

**Why.** The index belongs to the repository, not to the agent. Staging exact paths limits what you add, not what you commit.

**Rule.** In a shared checkout, commit with `git commit -- <paths>`. Never revert a change that rode along: it is another lane's work.

### 10. Parallel lanes overwrite each other's scratch files

**What happened.** Two lanes wrote the same obvious filename in `/tmp`. One lane's output went out with the other's text, and nothing failed.

**Rule.** Every lane uses its own scratch directory (`mktemp -d`, or a path with the lane name).

### 56. Lazy fetching turned one-off commands into gigabyte downloads

**What happened.** In the same partial clone, a few `git grep <rev>`, `git archive` and `git log -p` runs each fetched most of the tree's history, and each left a pack of several gigabytes. Gigabyte-sized log files committed to the repo made every such fetch bigger.

**Why.** Git fetches a missing object the moment a command needs it, unless lazy fetching is off. Turning it off makes every command that needs a missing blob fail at once instead, `checkout`, `switch`, `pull` and `rebase` included (`GIT_NO_LAZY_FETCH`, git 2.45: https://github.com/git/git/blob/ebdc087dc99d68bb340c282b2ba5f722def28d19/Documentation/git.adoc).

**Rule.** Export `GIT_NO_LAZY_FETCH=1` in every agent's environment, and fetch on purpose: after each `git fetch`, run the batch prefetch of lesson 57 before a `checkout`, `switch`, `pull` or `rebase`, or they fail with "could not fetch ... from promisor remote". `gwt-rawstore doctor` warns when more than 100 promisor packs were written in the last day, which means something is still lazy fetching ([rawstore.md](rawstore.md#repo-health-doctor)).

### 57. Reading fresh files one `git show` at a time made a pack per read

**What happened.** Lanes never pulled. To read the latest version of a shared file they ran `git show origin/main:<path>`, many times an hour, in many lanes. The repo gained over a thousand packs a day, most holding a single blob, and the endpoint security agent scanned every new file (each pack is four: pack, index, reverse index and promisor marker).

**Why.** In a partial clone, each read of a blob that is not local is its own fetch, and each fetch writes its own pack. Git 2.55 batches the fetches of `git grep` and `git cherry` (https://github.com/git/git/blob/ebdc087dc99d68bb340c282b2ba5f722def28d19/Documentation/RelNotes/2.55.0.adoc), not a `git show` of one path.

**Rule.** Read a fresh file over the forge's raw HTTP URL, or fetch every missing blob in one batch after each `git fetch`. One batch is one pack. The test for an empty list matters: `fetch --stdin` with no input fetches every branch of the remote.

```sh
missing=$(git ls-tree -r origin/main -- <paths> | awk '{print $3}' |
  GIT_NO_LAZY_FETCH=1 git cat-file --batch-check | awk '$2 == "missing" {print $1}')
[ -z "$missing" ] || printf '%s\n' "$missing" |
  git -c fetch.negotiationAlgorithm=noop fetch -q origin --no-tags --no-write-fetch-head \
      --recurse-submodules=no --filter=blob:none --stdin
```

### 58. Merge packs with `repack --geometric`, never with a multi-pack-index repack

**What happened.** With thousands of packs and no multi-pack-index, looking up one missing object took tens of seconds on a cold disk, and every lazy fetch starts with such a lookup. The cleanup, one big merge of every pack, ran next to a Time Machine backup on a nearly full disk and froze the laptop.

**Why.** Git looks for an object in each pack's index in turn; a multi-pack-index makes it one lookup. In a partial clone the packs from the server carry a `.promisor` marker, which tells git that the objects they point to may be missing on purpose. On git 2.54, `git multi-pack-index repack --batch-size=0` followed by `expire` merged ten promisor packs into one pack with no marker, and `git fsck` then reported the missing blobs as errors. `git repack --geometric=2 -d` kept the markers; before git 2.53 it did not work with promisor packs (https://github.com/git/git/blob/ebdc087dc99d68bb340c282b2ba5f722def28d19/Documentation/RelNotes/2.53.0.adoc).

**Rule.** In a partial clone, merge packs only with `git repack --geometric=2 -d`, on git 2.53 or newer, in the foreground, on a quiet disk and never while a backup runs; then `git multi-pack-index write`. Never `git multi-pack-index repack` or `git maintenance run --task=incremental-repack` there. `gwt-rawstore doctor` warns at 500 packs and when more than 50 packs are outside the multi-pack-index.

### 71. A bundle merged with the conflict markers still in the page

**What happened.** `docs/familysearch-viewer.md` reached `main` through the bundle #1087 (`65137277`) with `<<<<<<< HEAD`, `=======` and `>>>>>>> origin/main` still in it. The published page showed the markers as text, and the two bullets of the right-hand side - the `.json` record written beside the PNG, and the spread for the two halves of an open book - were buried inside the conflict block, where a reader looking for them would not find them.

**Why.** The conflict was resolved by hand and the markers were never removed, and nothing looked for them: the tests do not read prose, and the docs build renders a marker line as ordinary text instead of failing.

**Rule.** Before merging a bundle, look at its diff for conflict markers and refuse it if any appear: `git diff <base>...<head> | grep -n '^<<<<<<< \|^=======$\|^>>>>>>> '`. A conflict is resolved when the markers are gone, not when the page reads right.

## Gramps Web

### 11. Page URLs use the `gramps_id`, not the handle

**What happened.** Links sent to the family pointed at `/person/<handle>`. They opened nothing. `curl` returned 200 for them anyway, because the site is a single-page app that answers 200 for any path.

**Rule.** Build links from the `gramps_id` (`/person/I0042`, `/media/O0007`). Get it from the API (`keys=gramps_id`). Check the link in a browser logged into the right tree: ids repeat across trees on the same server.

### 12. An event's `place` takes a handle, and a `gramps_id` fails silently

**What happened.** Events were written with `place: "P0123"`. The API accepted them, and the events had no place.

**Rule.** Look up the place (`GET /api/places/?gramps_id=P0123`) and pass its `handle`. The check after every apply counts events without a place.

### 13. LLM appliers create duplicates

**What happened.** Applies created the same wedding twice (same family, date and place, from two index entries), and people who already existed from earlier rounds or earlier rows of the same list.

**Why.** An applier working row by row has no memory of what the tree already holds, and two index entries for one record look like two facts.

**Rule.** Before creating anyone, search the live tree by name, without accents and with alternative spellings. Before creating a place, search all places the same way. The check after the apply lists repeated vital events (same object, same type, same date). Merge by keeping one event, moving the citation over, noting the other index id in the description, and deleting the duplicate only after it has no backlinks.

### 14. Text files uploaded as media are grey icons nobody can read

**What happened.** 41% of the media objects in our trees (4,564 of 11,067) were transcripts, JSON, TSV, HTML, `.eml` and archives. Gramps Web has no preview for them. The gallery shows a grey document icon, and clicking it opens the same icon full screen. The owner reported the media as "broken".

**Rule.** Only images, PDFs, and public audio or video go in as media, in their original format. Transcripts go in as notes of type *Transcript*, the built-in Gramps type (a note typed *Transcription* becomes a separate custom type), on the citation, with the repo path on the first line. Raw captures (JSON, HTML, logs) stay in the repo, and a *Research* note records what was searched and where the file is.

### 15. The media route that works for bulk applies

**What happened.** Gramps Web offers several ways to create media: upload the file body to `/api/media/`, upload a ZIP, or create an object that points at a file already on disk. Early rounds also cited sources by URL only, with no image inside the tree.

**Rule.** For bulk applies, use one route: copy the file into the tree's media folder (with per-tree media prefixes, each tree reads only its own folder), then create the object with `POST /api/objects/` pointing at that path, and link it to the citation in the same pass. A link alone is not enough: the image goes inside the tree.

### 16. A full search reindex takes the site down for 10 to 16 minutes

**What happened.** After an apply, a full reindex (`/api/search/index/` with `full=1`) left the web app on "No connection" for 10 to 16 minutes each time.

**Rule.** Do not run it after an apply. The incremental index updates on every write. If a check needs search, run one search and accept the result.

### 17. A GEDCOM import adds, it does not merge

**Rule.** Back up before importing into a tree that has data. An import into a populated tree duplicates people.

### 18. A merge brings the loser's events along, and a second run of the list does not skip

**What happened.** A correction merged 66 people who had been created twice (the same baptism from two index rows). Each merge kept both copies of the baptism, or a year-only Birth next to a dated Baptism, so the check after the apply listed 14 repeated vital events. Gramps also merged on its own every family that ended up with the same two spouses (22 of them), so the families named in later rows of the list no longer existed. Re-running the list on the applied tree, expecting every row to come back `skip`, stopped instead with `[conflict] no Family with Gramps ID F0191`.

**Rule.** After a person merge, look at the winner and drop the loser's copy of each vital event: move its citation to the kept event, then delete it once it has no backlinks. A family merge whose spouses only coincide after a person merge goes in a second list, applied after the first; the offline dry run cannot see it, because the dry run only marks the loser deleted. Prove the apply landed with `gwt-apply --verify`, not by rerunning the list as a dry run, whose exit code is `0` even when ops would write. `--verify` follows a person merged away to its winner through the merge note, but a family Gramps merged on its own has no note and comes out `conflict`; check those rows with `gwt-check` and the post-apply snapshot.

### 19. A known finding is matched by its whole key

**What happened.** The known file listed `I0042` for a `surname-marker` finding whose key is `I0042 Smi[…]th`. The check reported it as new and exited 1.

**Rule.** Copy the key from the `--json` report of the previous run. The key is the whole string, not the id in it.

## Sources and images

### 20. A screenshot of a viewer is not a source

**What happened.** A wedding record was saved as a 4000×3000 screenshot of the FamilySearch viewer with a side panel open. The panel's overlay dimmed the whole page, and the browser bar, panel and thumbnail strip were inside the image. Grey, unreadable, and full of interface.

**Rule.** Ask where the evidence is. If it is a scanned document in a viewer (parish book, civil register, census, newspaper page), download the image itself: the download button, IIIF at full size (Antenati, Gallica), the portal's PDF or JPG. If the evidence is the page's own text (an indexed record, an archive catalogue entry, a database row), save a clean full-page capture and its text. If both exist, keep both.

### 21. Look at every image before you keep it

**What happened.** Saved captures included cookie banners, Cloudflare's "One moment..." page, half-loaded pages and tiny thumbnails where a full-size image existed.

**Rule.** The agent opens every image before saving or uploading it, and checks that it shows what the citation says. If not, it captures again. An image you cannot read is not a source.

### 22. The index and the OCR are a lead, the image decides

**What happened.** Verifiers kept finding machine readings that were wrong: "February" where the scan says "January", a ditto mark (`id.`) read against the wrong line, a number in a sum copied from the line above, an image number taken for an amount.

**Rule.** An index line or OCR text makes a claim *probable* at most. It becomes *verified* when someone has read the image. Every lane's report goes through a verifier that reopens the sources (see [pipeline.md](pipeline.md#corrected-after-verification)).

### 23. Reading scans as images grew agent transcripts to gigabytes

**What happened.** Two sweep agents told to read scanned PDFs page by page with an image tool grew their transcripts to 6.3 GB and 3.7 GB in six hours. They admitted to appending findings without seeing the pages, and then died. They could not be revived, because reloading the transcript would have run the machine out of memory.

**Rule.** `pdftotext -layout` first. Only for pages with no text layer, render one page at a time at low resolution, make a copy no larger than 1600 px on the long side, read it, append the finding to a report file, delete the image, and move on. Never say a page was read unless the image actually came back. Watch transcript sizes during long sweeps.

### 24. High-resolution scan viewers crash remote browsers

**What happened.** Scan viewers ran a remote Chrome out of memory seven times in two days.

**Rule.** Download the file instead of opening it in the viewer. It is lighter and it is the better source anyway.

### 25. A remote Chrome can look healthy while every page hangs

**What happened.** A remote Chrome answered `/json/version` and accepted websocket connections, but `Runtime.evaluate` timed out on every target, and Playwright's `connectOverCDP` timed out after 30 seconds. The renderers had wedged after two days of lanes.

**Rule.** Health-check with a real attach and an evaluate, not with `/json/version`. If it hangs, restart the browser container and its CDP proxy, after checking no lane holds the box.

### 26. Negative searches are invisible

**What happened.** Lanes repeated each other's searches across rounds, because a negative result leaves nothing in the tree.

**Rule.** Use a shared ledger ([`ledger/`](https://github.com/HALCONDEORO/gramps-web-toolkit/tree/main/ledger)). Check it before every search, append to it after, negatives included.

### 53. The image number you typed was not the image on screen

**What happened.** A handwritten index gave act 412 for a baptism. A lane typed 412 into the scan viewer's image-number box, the URL changed to image 412, and the lane cited it. The screen still showed image 380, and act 412 was on image 97, so the citation pointed at the wrong page twice over.

**Why.** A URL or a number box shows what was asked for, not what loaded, and an index's act number and folio count acts and leaves, not viewer images.

**Rule.** After any move in a viewer (image-number box, URL parameter, arrow or filmstrip), read the image reference shown on screen before you cite it. Use an index's act number and folio to find the act, never as the image number. Put the images you looked at in the ledger query as a range, such as `book 12 images 40-85`, so a later check matches the same images ([ledger.md](ledger.md)).

### 54. An empty search page is not a negative until you know the search ran

**What happened.** A search filtered to 1850-1860 came back empty and the lane logged `none`; the same search without the date filter found the act, because the OCR had not read the year on that page. Another lane read a results table that was still loading and logged its empty frame as `none`. A third site, while throttling, answered with a normal page, HTTP 200 and zero results.

**Why.** A search that did not really run looks the same as one that found nothing.

**Rule.**

- When a date-filtered search comes back empty, run it once without the filter before logging `none`.
- Wait for real rows or the site's own "no results" message. A page still loading, a signed-out page, or a filter the site ignored (rows from outside it) is not a negative.
- Before and after each batch, run a query you know returns a hit. If that control comes back empty, every empty answer between the two runs is `blocked`.
- Search each spelling you would accept as the person, and log each as its own ledger row.
- Anything you could not settle is `blocked`, not `none` (lesson 3). A captcha, challenge or throttling notice is a `gwt-gate hit`, and an account or IP block is `gwt-gate block` ([gate.md](gate.md)).

### 53. The image number you typed was not the image on screen

**What happened.** A handwritten index gave act 412 for a baptism. A lane typed 412 into the scan viewer's image-number box, the URL changed to image 412, and the lane cited it. The screen still showed image 380, and act 412 was on image 97, so the citation pointed at the wrong page twice over.

**Why.** A URL or a number box shows what was asked for, not what loaded, and an index's act number and folio count acts and leaves, not viewer images.

**Rule.** After any move in a viewer (image-number box, URL parameter, arrow or filmstrip), read the image reference shown on screen before you cite it. Use an index's act number and folio to find the act, never as the image number. Put the images you looked at in the ledger query as a range, such as `book 12 images 40-85`, so a later check matches the same images ([ledger.md](ledger.md)).

### 54. An empty search page is not a negative until you know the search ran

**What happened.** A search filtered to 1850-1860 came back empty and the lane logged `none`; the same search without the date filter found the act, because the OCR had not read the year on that page. Another lane read a results table that was still loading and logged its empty frame as `none`. A third site, while throttling, answered with a normal page, HTTP 200 and zero results.

**Why.** A search that did not really run looks the same as one that found nothing.

**Rule.**

- When a date-filtered search comes back empty, run it once without the filter before logging `none`.
- Wait for real rows or the site's own "no results" message. A page still loading, a signed-out page, or a filter the site ignored (rows from outside it) is not a negative.
- Before and after each batch, run a query you know returns a hit. If that control comes back empty, every empty answer between the two runs is `blocked`.
- Search each spelling you would accept as the person, and log each as its own ledger row.
- Anything you could not settle is `blocked`, not `none` (lesson 3). A captcha, challenge or throttling notice is a `gwt-gate hit`, and an account or IP block is `gwt-gate block` ([gate.md](gate.md)).

### 63. The transcript's margin note invented a surname, and the lane reported a phantom discrepancy

**What happened.** A burial act's body named the dead woman with her two surnames, but the lane, reading the viewer's transcript panel, saw the margin note under a different first surname and reported a "margin versus body" discrepancy. A letter-by-letter zoom of the margin itself showed the margin agreed with the body: the OCR had invented the difference, and the transcript panel's text of the margin note was as machine-made as its text of the body.

**Why.** The transcript panel renders margin notes and body as if both were equally readable text. Margin notes are hasty summaries in a smaller, tighter hand, and their machine reading degrades twice: once for the hand, once for the agent who trusts the panel over the image.

**Rule.** A surname from a transcript is a lead, and a surname from a transcript of a margin note is a weak one. Never report a margin-versus-body discrepancy from the transcript alone: zoom the margin letter by letter against the body's word before claiming it. When margin and body truly disagree on the image, the body wins, and the disagreement is logged with both readings.

### 64. A detached tilde and a descending z made one surname into another

**What happened.** A hurried parish hand wrote "Muñoz" with the tilde detached from the n, which the lane read as "ii" and then as a different surname altogether; the final z, descending below the line, looked like a stray mark. The same hand wrote other names on the page whose letterforms gave the answer: the capital M matched a known word elsewhere on the page, and the "ii" was the tilde's two strokes.

**Why.** The lane read the impossible surname letter by letter but never compared its letterforms against the same writer's known words on the same page.

**Rule.** When a reading produces a surname that does not exist, stop and compare letterforms: find the same letters in words you can read on that page (place names, "bauticé", the priest's signature). Detached diacritics (tilde read as "ii", accent read as a separate letter) and letters that descend below the line (z, g, j) are the usual culprits. Report the reading with the letterform evidence, not just the best guess.

## Spanish civil registry (DICIREG) and e-notifications

### 27. One request per applicant, person and certificate type, every 7 days, across all offices

**What happened.** A death certificate request to one civil registry office was refused because the same request had gone to a different office the day before. No case file is created on a refusal. Our older notes said 15 days. The online office's message says 7.

**Rule.** When a certificate may need several offices, chain them 7 days apart and put each next date in a calendar.

### 28. Search your own case files before filing

**What happened.** A round's plan said a certificate had "never been requested". It had been, two days earlier.

**Rule.** Before filing, search "my case files" by the person's name and both surnames, with no dates. Searching that way never returns "too many results".

### 29. Beyond second degree, the registry wants proof of kinship

**What happened.** Twelve requests for great-great-grandparents' records were refused in one day for not proving a legitimate interest (Spain's Ley 20/2011, art. 15.3). Interest is only presumed up to the second degree of kinship.

**Rule.** For anyone further back, attach the chain: the requester's ID, family book, and the birth records linking each generation to the person requested. Plan to collect that chain once per branch.

### 30. The registry sometimes answers only through the e-notification inbox

**What happened.** A certificate arrived only in the government e-notification inbox (DEHú) on 2026-10-15. The email alert just said "new electronic communication", with no case number. Nobody opened it until 2026-10-20.

**Rule.** Every mail pass also opens the e-notification inbox of each requester, with their certificate. Genealogy items are downloaded into the repo. Anything else (fines, tax) is not opened: report the sender and expiry date to the owner.

### 31. Small form traps on the online office

**What happened.** A semicolon in the free-text "Observations" field failed the form at step 4 with "wrong format". Periods, commas, colons, hyphens and parentheses pass. Some regional offices add a language pop-up with its own send button. Downloading the receipt needed CDP's `Browser.setDownloadBehavior`.

**Rule.** Keep observations to plain punctuation. Read the confirmation screen and save the receipt every time.

### 32. Signing a PDF is not a human step, and `pdfsig` lies about it

**What happened.** A filing was left "waiting for a signature" when the certificate was already in the machine's keychain. Then poppler's `pdfsig` reported "Signature is Invalid" on a PDF signed with AutoFirma. pyhanko said the same signature was intact, valid, covered the entire file, and trusted.

**Rule.** AutoFirma's bundled command line signs with no picker: `autofirma.jar sign -i in.pdf -o out.pdf -format pades -store mac -filter "subject.contains:<ID number>"` (`-alias` fails). Validate with pyhanko, not `pdfsig`.

## Letters to archives and people

### 33. Never offer to pay or to visit

**What happened.** Early drafts said things like "if there is a fee or I need to come in person, let me know". That makes it easy for the archive to answer "come in" or "pay".

**Rule.** Ask for the record, free and by mail. If they set a condition, log it in the costs register and decide later. The default is to wait: most things get digitized.

### 34. Never hand relatives work an agent can do

**What happened.** An agent sent a relative a long list of parishes to phone. The owner had to tell them to ignore it. A priest asked for a WhatsApp message; email worked fine.

**Rule.** For any archive, parish or registry, find the email or the web form and send it ourselves. Ask relatives only for what nobody else has: memories, papers at home, a call where no written channel exists. Batch those questions into one message, not several small ones.

### 35. Filled request forms arrived garbled

**What happened.** An archive wrote that our filled request sheets "arrive completely misaligned, and what should take one page takes three or four". They had looked fine in our PDF viewer.

**Rule.** Fill the official PDF without changing page size or layout. Flatten the fields into the page content. Render it with two different engines (`pdftoppm` and Chrome, for example), check the page count matches the blank form, and look at every page. If the text does not fit, use more sheets, never smaller text.

### 36. An archive that asks for silence gets silence

**What happened.** A saturated archive asked us not to write again unless strictly necessary, and said they would contact us.

**Rule.** Log it in the waiting register. Any new or corrected sheet waits for their next message and goes in the reply. Searches that need staff time without an exact date move to the in-person list.

### 37. A sent forum message cannot be taken back

**What happened.** A Geneanet message went out as one block of text, because the rich-text editor had not loaded and the form was submitted directly. Deleting it only moved the thread to our trash. The recipient kept it, and the corrected copy arrived as a second message.

**Rule.** Wait for the editor (TinyMCE), set the content with one `<p>` per paragraph, screenshot the box, then send. Get the final text approved before the first send.

### 38. Read how a person refers to themselves before writing to them

**What happened.** A gendered greeting went to someone of the other gender. Separately, a reply in the formal register went to someone who had written informally, which read as cold.

**Rule.** Before drafting, check how the person signs or refers to themselves, and which register they use. If unknown, use neutral wording and the formal register.

## The agent harness

### 39. The workflow harness passes the last chat message to every agent as the user's voice

**What happened.** An apply was launched right after the owner answered an unrelated question with "Yes, send the message". The read-only stage ran. Every writer stopped with 0 rows applied, saying the user's words did not approve a large write to the live tree.

**Why.** The harness tells each agent that the latest user message overrides the task text. Writers read an unrelated or questioning message as "no approval". Research lanes, which only write files, were not affected.

**Rule.** Get a standing approval for applies of judged rounds written into the project rules, and put that line, verbatim, in every writer's brief, with a note that the relayed message belongs to another conversation. Check the run's journal a few minutes after launch.

### 40. A workflow resume caches only the unchanged prefix of calls

**What happened.** A resumed run had new notes on nine dead lanes. A tenth lane that had already finished kept its prompt byte-identical and ran again anyway.

**Why.** Resume replays calls from cache only up to the first changed prompt, in call order. Everything after that runs live, finished or not.

**Rule.** Pass finished lanes' results in the script's arguments (`done`) so the script skips them by state. Check live agents a few minutes after a resume, and stop at once if a finished lane is writing.

### 41. A second resume must carry every earlier note

**What happened.** A second resume passed notes only for the newly dead stages. The cached prompts of earlier stages contained the first resume's notes, so they no longer matched, and finished builders started again.

**Rule.** Before each resume, collect every earlier note for that run and pass them verbatim, plus the new one. Within a minute, confirm the journal's new "started" line names the dead stage, not a finished one.

### 42. The harness restarts limit-killed agents from scratch

**What happened.** A usage limit killed seven workflow agents, two of them tree writers. When the limit reset, the harness started a fresh agent for each, with the same prompt and no memory of the work already done. For a writer, that risks writing everything twice.

**Rule.** After a limit, look for a second "started" line with the same label. If it is there, stop the run at once and resume it with a note that hands each agent its dead predecessor's transcript and where it stopped.

### 43. A lane's "done" is not final if you have sent it a follow-up

**What happened.** A lane reported done. Main sent it a follow-up, then cleaned up its worktrees. The lane was mid-edit and lost its work twice.

**Rule.** Remove a lane's worktree only after its final report, and only if no follow-up has gone to it since. Or let the lane remove its own.

## Applying change lists

### 44. A namesake flag without a reason let duplicates in

**What happened.** One apply of about 8,800 ops carried 125 `allow_namesake` flags, none with a reason. Several of those people were already in the tree under the same name, and one ruling row went into the list twice under two keys.

**Why.** The flag only said "let it through". Nothing asked which existing person had been compared, and two ops that differ only in their key look like two changes.

**Rule.** `allow_namesake` needs `namesake_reason` and `namesake_of`, the IDs of the people compared; a namesake the op does not name is still a conflict. Two ops that are the same change are refused. Before the first write, every new person is compared with the tree and the rest of the list by name and birth year, parents or spouse, and all likely duplicates are reported at once.

### 45. "Probable" marks on parent links were lost

**What happened.** 218 child links went in without the "probable" mark the rulings gave them.

**Why.** The mark was a separate note op, and `link_child` had nowhere to say it. When the note op was left out, nothing noticed.

**Rule.** `link_child` takes `probable: true` with `probable_reason` and writes the `[probable]` note on the child_ref itself. Rerunning it on an existing link adds a missing mark.

### 46. Two copies of one apply ran on the same tree at once

**What happened.** A second copy of an apply was started on a tree while the first was still writing. They interleaved their writes, and the second overwrote the backup file the first had taken after its block.

**Why.** Nothing in the tree said an apply was running, and the backup and log names came from the date and the block label, which both copies shared.

**Rule.** `--apply` holds a lock note inside the tree for its whole run and refuses to start while another run holds it. Every run has its own id, and its log is created with `O_EXCL` under a name that carries the id, so no run can write into another run's file. Backup names carry a run id too, and are created the same way.

### 47. One slow answer killed a long apply

**What happened.** About 1,000 ops into a long apply on a test server, one `POST` got no answer for two minutes: the server's cache connection had stalled. The client's read timeout fired, the exception was not one `gwt-apply` retried, and the run stopped there. The create may or may not have reached the database.

**Why.** Only an HTTP answer ("database is locked", a 5xx) counted as "busy, try again". A timeout or a dropped connection has no answer at all, so it crashed the run, and a naive retry of a create whose answer was lost could make the object twice.

**Rule.** A timeout or a lost connection starts the op over from fresh reads, like a busy server. A create that got no answer is looked up by its handle before the op tries it again, so it is linked if the server made it and made once if not.

### 48. Duplicates were merged by hand

**What happened.** During an apply, a person turned out to be an empty duplicate of someone already in the tree. The merge was done by hand: the duplicate's family, citation and note were moved to the other person with separate `PUT`s, and the duplicate was deleted. Nothing showed the whole change before it ran, and nothing on the surviving person said a merge had happened.

**Why.** `gwt-apply` had no merge op, so a merge meant leaving it and writing to the API directly, where every reference to move is one more write that can be forgotten.

**Rule.** `merge_person` and `merge_family` call Gramps' own merge on the server, which moves every reference itself. The dry run lists what moves, which families are repointed or merged, and what is deleted. The winner gets a note naming the loser, the ruling and the reason, written before the merge, so a rerun knows the merge is done.

### 49. A Spanish civil registry refused a third-party request for lack of five things

**What happened.** A Registro Civil refused two birth-act requests made for ancestors by a descendant. The reasons given: no proven legitimate interest, no family authorization or ID copy, no concrete purpose, no anonymisation, and no guarantee of use. The refusal opened a one-month appeal to the Dirección General de Seguridad Jurídica y Fe Pública.

**Why.** The first request said only "genealogy". Ley 20/2011 lets a third party see another person's entries only with a legitimate interest (art. 15.3), and the only interest it presumes is that of the spouse or partner and of ascendants and descendants up to the second degree (art. 84). A great-grandchild is past that, so every further link has to be documented. For a person who is still living, the sede offers only "legal representative" or "authorized by the registered person", so an adult child has no route without that person's authorization. For a deceased person it offers "children, spouses and partners of" or "others".

**Rule.** State the interest, the kinship with a document for each link past the second degree, the concrete purpose, that third parties will be anonymised and that the use is private, in the first request. Set "registered person deceased" before "in the capacity of". Before filing again, look in "my cases"; then wait 15 days before asking the same office again, and 7 days before asking another office with the same certificate. Log a refusal in `gwt-ledger` as `denied` with `--next-date` a few days before the last day of the appeal, and run `gwt-ledger due` at the start of each round. The appeal is signed with a digital certificate through AutoFirma.

### 50. A shortened handle, a tag with no handle, and the note an event leaves behind

**What happened.** Three things on one Gramps Web 26.10.1 server while applying fixes with hand-written calls.
(1) A `DELETE` on an event with its handle cut to 14 characters answered `404 Not Found`, though the event existed; a `PUT` with the same cut handle answered 400 or 404 with no hint.
(2) A `DELETE` on an event answered 200 and cleared the reference in the person, but a note that belonged to the event stayed in the tree with nothing pointing at it; `gwt-check` went from 33 orphan notes to 36 after three deletes.
(3) A `POST /api/tags/` with a name and a color answered with JSON that had no `handle` and no error; a later `PUT` of an event with `tag_list` `[""]` answered 400 "Error while updating object".

**Why.** (1) The API wants the full handle and does not say that a prefix is the problem. (2) Gramps removes an event's references, not the objects the event carried. (3) The tag was never created, so the handle the caller put in `tag_list` was empty. We have not found out whether the 7-character color (`#1a7f37`) is why the create was dropped; Gramps stores colors as 12 hex digits, which is what `gwt-apply` writes.

**Rule.** Resolve a Gramps ID to its full handle by reading it (`/api/events/?gramps_id=...`), never type or cut a handle. When one event replaces another, use `merge_event`: it calls Gramps' own merge, which moves the loser's citations, notes, media and attributes to the winner, so nothing is left behind. It refuses two events that differ, so correct one with `update_event` first. After any run that deletes events another way, run `gwt-check` and make sure `orphan-note` did not rise. Make tags through `gwt-apply`: it picks the tag's handle itself, writes the 12-digit color, and stops with an error if the tag is not there when it reads it back.

### 52. One slow page ended a whole-tree read

**What happened.** On a loaded server, `gwt-check` failed six runs in a row with `TimeoutError` and SSL read errors, some with nothing else writing to the tree. A sequential reader taking 100 objects per request and retrying each page got the whole tree.

**Why.** The client retried 429 and 5xx answers but not network errors, so one page that timed out ended a 15-minute read. It is the read side of lesson 48.

**Rule.** Every request of a long read retries network errors with a growing wait, the same as a 5xx; `gwt-check` tries each request 6 times. On a loaded server, read with small pages and one request at a time (`--pagesize 100 --workers 1`), save the dump, and run the checks on the file.

### 53. A restricted record looked like a block, and a skeleton page looked like "no results"

**What happened.** Some FamilySearch records and film images answer 403 to every account that is not at an affiliate library. Lanes read each such 403 as a block, and every lane on the account paused for 20 minutes, several times in one day. Elsewhere, a newspaper site under a soft block answered HTTP 200 with its empty results skeleton, and a reader logged each search as zero results with exit 0: a batch of negatives that proved nothing.

**Why.** A 403 alone does not say whether the account or the record is refused. A page alone does not say whether the site looked and found nothing, or never looked.

**Rule.** Before a 403 reaches the gate, read what the refusal says, and read a record the account is known to see: if that one answers, the 403 is about the first record, and it is logged as `restricted` (a gate denial, no pause), not as a block. If the control read fails for any reason, the 403 stays a block ([gwt-read](read.md#a-403-for-one-record-restricted-or-blocked) does this for indexed records; it reads no images). Every reader names the marks of a page with rows and the site's own words for "nothing found"; any other page is a STOP. Run each source's canary searches before and after a batch, and treat the batch as void when one comes back short ([canary controls](read.md#canary-controls)).

### 59. Separate research passes posted the same person more than once

**What happened.** Repeated creates left distinct people with the same individual
act, sometimes under a one-letter surname variant; another repeated create left
two burial objects on one person. A triple person entry was not fixed by finding
only the first pair.

**Why.** A later pass checked a name but not the exact event/citation already
stored, or retried a POST without reading whether it had landed.

**Rule.** Before creating or retrying, compare current people, events and cited
acts. Run `same-act-person` across the tree for exact individual-act review pairs
and the existing same-person reports for repeated objects on one owner. Do not
merge a couple because both are named in a marriage or a child's act. Keep
same-name people with different records separate. Review originals and take a
verified restorable backup plus checkpoint before a separately approved merge.

### 60. A blocked image or an empty index became a whole-branch negative

**What happened.** Parallel searches produced similar-looking empty results from
very different causes: an index did not cover the requested years, an image could
not be opened, a filtered query silently behaved like a global query, and a
surname match belonged to someone else. A book title also looked like proof that
a whole period had been searched.

**Why.** Access, coverage, query behaviour and identity were collapsed into one
word: "negative". An OCR result also hid whether the original page was read.

**Rule.** Use `gwt-ledger assess` before logging: preserve the collection, period,
section, variants, inspected image ranges and evidence reference. Blocked access
is unresolved; partial coverage cannot answer the full scope; OCR/index negatives
need a known positive control and checked filters. Even a hit does not prove
identity or kinship. The assessment is advisory and offline, not authentication
of its caller's evidence. Existing ledger callers remain unchanged.

### 61. The requested viewer image was not the image on screen

**What happened.** Image-number navigation appeared to change a URL or control,
while the displayed record stayed elsewhere; an OCR date filter also hid pages
whose year text had not been recognized. A dynamic table's loading shell looked
like an empty search.

**Why.** Navigation state, search text and rendered source content were treated
as equivalent evidence.

**Rule.** Verify the displayed image and reference after navigation. Use
handwritten index references as clues, not acts, and test documented spelling
variants and filter behaviour. Wait for an explicit result state. Keep the exact
query and inspected images in the ledger. Stop on challenges or throttling;
no fixed delay is a guarantee of permitted access.

### 65. "De futur mariage" is the banns clause, not a promise

**What happened.** The formula was read as a promise of marriage wherever it
appeared, so acts that celebrate a marriage were counted as promises.

**Why.** The clause appears in any marriage act. What marks a promise is that
the act never reaches "a este espouse" or "benediction nuptiale".

**Rule.** Read the end of the act before counting promises, not the beginning.

### 66. Four readings of one name freeze the list

**What happened.** One name was read four ways in four acts, and each round
added another form without settling any.

**Why.** Past four readings the problem is no longer the hand of a single act:
that name cannot be fixed without an act by another hand or without the
person's burial.

**Rule.** Freeze the list of forms with the act and date each came from, write
"N readings, none certified", and stop collecting forms. A new form costs a
round and does not bring the name closer.

### 67. A margin with the body erased proves nothing

**What happened.** A surname legible in the margin of an act whose body was
erased or cut was taken as proof of the name and of the house.

**Why.** The margin is an access route, and a marginal surname can belong to
the line above. Only the body of the act certifies.

**Rule.** Take the margin as a clue and look for the act in the body. Amendment:
the priest's count only signs if it adds up. The number of leaves a notebook
declares is checked against the real count before it is accepted.

### 68. The recipe belongs to the unit, not to the archive

**What happened.** An enhancement that made one book readable erased another,
and inside a single book a window could sit above the ceiling of every face.

**Why.** The page was not illegible; the recipe was.

**Rule.** Measure the paper ceiling once per unit, with the p99.9 of the face
and never the maximum, which is a stray pixel, and note it beside that unit's
recipe. Flag every signed negative made with a window above the ceiling, and
reopen it only where it holds a conclusion: the absence of a surname, a closed
year, a house that falls. Enlarge at the end, not before normalizing. When the
block is resolution and not window, a face served at 0.58x for instance, the
recipe does not fix it: write "not legible at the served resolution", not
"negative unsigned for recipe".

### 69. Apply the rule before reading, not after doubting

**What happened.** The surname or the year being sought was written down after
the page had been read, and a match was treated as a find.

**Why.** The surname or year sought is the figure that reads worst on the face,
so a match is exactly what needs checking.

**Rule.** Write down what is being looked for before opening the page, and treat
a hit as something to check, not as a finding.

### 70. A name seen through the paper is not a reading

**What happened.** In one unit, "Zorvalo and Quirell" was read off the
neighbouring leaf showing through the page. The act on that face belonged to
another couple, and withdrawing it took with it a date, the narrowed range for a
baptism and the guess at a father's generation.

**Why.** A leaf that shows the next one through it returns names, dates and even
another act's formula, and it can invent a whole couple that is not on that face.

**Rule.** Three signals are seen before writing anything: strokes that run
backwards, faint ink with a double edge, and an act formula that does not match
the names read. When they appear, change face, to the next leaf or to the other
face of the same folio, before writing a word. An act read this way is not
corrected, it is withdrawn, and everything derived from its date, generation or
parentage goes with it.
