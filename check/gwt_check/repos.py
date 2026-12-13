"""`gwt-check repos`: find repositories by name or type, and list what is not linked. Read-only."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from urllib.parse import urlsplit

from .checks import norm
from .tree import Tree


def repository_report(tree: Tree, *, name: str | None = None, rtype: str | None = None) -> dict:
    """Repositories matching `name` (a part of the name, compared like people's names) and `rtype`, each with the
    sources that list it; plus the sources that list no repository and the repositories no source lists."""
    repos, sources = tree.objs["repositories"], tree.objs["sources"]
    used: dict[str, list[dict]] = {h: [] for h in repos}
    bare = []
    for s in sources.values():
        refs = s.get("reporef_list") or []
        if not refs:
            bare.append({"id": s.get("gramps_id"), "title": s.get("title", "")})
        for r in refs:
            if r.get("ref") in used:
                used[r["ref"]].append({"id": s.get("gramps_id"), "title": s.get("title", ""),
                                       "call_number": r.get("call_number", ""), "media_type": r.get("media_type", "")})
    found = []
    for h, o in repos.items():
        kind = o.get("type") if isinstance(o.get("type"), str) else (o.get("type") or {}).get("string", "")
        if name and norm(name) not in norm(o.get("name") or ""):
            continue
        if rtype and norm(rtype) != norm(kind):
            continue
        found.append({"id": o.get("gramps_id"), "name": o.get("name") or "", "type": kind,
                      "urls": [u.get("path") for u in o.get("urls") or []], "sources": used[h]})
    found.sort(key=lambda r: r["id"] or "")
    return {
        "repositories": found,
        "sources_without_repository": sorted(bare, key=lambda r: r["id"] or ""),
        "repositories_without_sources": [{"id": o.get("gramps_id"), "name": o.get("name", "")}
                                         for h, o in sorted(repos.items(), key=lambda x: x[1].get("gramps_id") or "")
                                         if not used[h]],
    }


def print_repository_report(rep: dict, *, unlinked: bool, limit: int) -> None:
    for r in rep["repositories"]:
        print(f"{r['id']}  {r['name']}  [{r['type']}]  {len(r['sources'])} sources")
    if not rep["repositories"]:
        print("no repository matches")
    if unlinked:
        print(f"\nrepositories no source lists: {len(rep['repositories_without_sources'])}")
        for r in rep["repositories_without_sources"][:limit]:
            print(f"  {r['id']}  {r['name']}")
        bare = rep["sources_without_repository"]
        print(f"sources that list no repository: {len(bare)}")
        for s in bare[:limit]:
            print(f"  {s['id']}  {s['title']}")
        if len(bare) > limit:
            print(f"  ... {len(bare) - limit} more (--limit, or --json)")


def suggest_links(tree: Tree) -> dict:
    """For each source with no repository, the repository whose name its own publication info starts with, when
    exactly one does. A source that names no repository, or two, or one whose Gramps ID another repository shares,
    is left out: proposals only, never a guess."""
    repos = [(o.get("gramps_id"), o.get("name"), norm(o.get("name") or ""))
             for o in tree.objs["repositories"].values()]
    repo_counts: dict[str, int] = {}
    for rid, _, _ in repos:
        repo_counts[rid] = repo_counts.get(rid, 0) + 1
    proposals, ambiguous = [], []
    for s in tree.objs["sources"].values():
        if s.get("reporef_list"):
            continue
        pub = norm(s.get("pubinfo") or "")
        hit = [(rid, name) for rid, name, key in repos if key and _first_whole(pub, key) == 0]
        if len(hit) == 1 and repo_counts[hit[0][0]] > 1:  # the ID could not say which repository it means
            ambiguous.append({"source": s.get("gramps_id"), "repositories": [hit[0][0]]})
        elif len(hit) == 1 and hit[0][0] and s.get("gramps_id"):
            proposals.append({"source": s.get("gramps_id"), "title": s.get("title", ""), "pubinfo": s.get("pubinfo", ""),
                              "repository": hit[0][0], "name": hit[0][1]})
        elif len(hit) > 1:
            ambiguous.append({"source": s.get("gramps_id"), "repositories": [r for r, _ in hit]})
    key = lambda x: x["source"] or ""
    return {"proposals": sorted(proposals, key=key), "ambiguous": sorted(ambiguous, key=key)}


def print_suggestions(rep: dict, limit: int) -> None:
    for x in rep["proposals"][:limit]:
        print(f"  {x['source']} -> {x['repository']} {x['name']}   (publication info: {x['pubinfo']})")
    if len(rep["proposals"]) > limit:
        print(f"  ... {len(rep['proposals']) - limit} more (--limit, or --json)")
    print(f"proposed links: {len(rep['proposals'])}; sources with ambiguous repository targets: {len(rep['ambiguous'])}")
    print("proposals only: read each source before applying one")


def write_link_ops(rep: dict, path: str) -> int:
    """One gwt-apply link_repository op per proposal, with an empty ruling, so gwt-apply refuses the file until
    someone has read each source and written the ruling. Refuses to replace a file that exists."""
    with open(path, "x", encoding="utf-8") as fh:
        for x in rep["proposals"]:
            fh.write(json.dumps({"op": "link_repository", "key": f"link-repo-{x['source']}", "ruling": "",
                                 "source": x["source"], "repository": x["repository"]}, ensure_ascii=False) + "\n")
    return len(rep["proposals"])


# Words that open the name of an institution that keeps records, lowercase and without accents. One table, so a
# language is added here and nowhere else.
INSTITUTION_WORDS = ("archives", "archive", "archivo", "archiv", "boletin oficial", "registro civil", "registre",
                     "mairie", "ayuntamiento", "musee", "museo", "biblioteca", "bibliotheque", "parroquia", "paroisse",
                     "hemeroteca", "arxiu", "archivio")


def _host(url: str) -> str:
    """The host of a URL or bare address: no scheme, credentials, port, path or `www.`; lowercase."""
    url = (url or "").strip().lower()
    if "://" not in url:
        url = "//" + url
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return host.strip(".").removeprefix("www.")


_ADDRESS = re.compile(r"(?:[a-z][a-z0-9+.-]*://)?[^\s|<>\"'()\[\]{},;]+")


def _hosts_in(text: str) -> set[str]:
    """Hosts a free text mentions: each address-looking token (a scheme, or a dot between name parts) is parsed on
    its own, so `host.evil.invalid`, `host@evil.invalid` and `evil.invalid/host` are never the host."""
    out = set()
    for tok in _ADDRESS.findall((text or "").lower()):
        tok = tok.rstrip(".:!?")
        if "://" in tok or re.search(r"[a-z0-9]\.[a-z]{2,}", tok):
            h = _host(tok)
            if "." in h:
                out.add(h)
    return out


def _fold(s: str) -> str:
    return norm((s or "").replace("\u2019", "'").replace("\u2018", "'"))


def _first_whole(text: str, phrase: str) -> int:
    """Where `phrase` first occurs in `text` as whole words, or -1."""
    i = text.find(phrase)
    while i >= 0:
        before = text[i - 1] if i else " "
        after = text[i + len(phrase)] if i + len(phrase) < len(text) else " "
        if not before.isalnum() and not after.isalnum():
            return i
        i = text.find(phrase, i + 1)
    return -1


def _plain(s: str) -> str:
    """Lowercase, no accents, the same length as `s`, so an index into it is an index into `s`. Web addresses are
    blanked with NUL: `web.archive.org` is not an archive named in the text."""
    out = []
    for c in s:
        base = unicodedata.normalize("NFD", c)[0]
        low = base.lower()
        out.append(low if len(low) == 1 else base)
    text = "".join(out)
    for m in _ADDRESS.finditer(text):
        tok = m.group().rstrip(".:!?")
        if "://" in tok or re.search(r"[a-z0-9]\.[a-z]{2,}", tok):
            text = text[:m.start()] + "\0" * len(tok) + text[m.start() + len(tok):]
    return text


_LABEL_END = re.compile(r"[,;:()\0]| [|/\-\u2014\u2013] ")


def _institution(raw: str) -> str:
    """The institution `raw` names, in its own spelling: from the first institution word to the first comma, colon,
    semicolon, bracket, web address or dash; "" when it names none."""
    text = _plain(raw)
    starts = [i for i in (_first_whole(text, w) for w in INSTITUTION_WORDS) if i >= 0]
    if not starts:
        return ""
    i = min(starts)
    m = _LABEL_END.search(text, i)
    return " ".join(raw[i:m.start() if m else len(raw)][:60].split()).strip(" ,;.-")


def classify_repositories(tree: Tree) -> dict:
    """Read-only. Sources with no repository, sorted by what their own text says:
    `names_existing`: title, author or publication info names a repository the tree has (by its name as whole words,
    or by its web host); `names_other`: it opens with an institution word but that institution is not a repository
    of the tree (grouped, so one new repository can serve many sources); `names_nothing`: no institution at all."""
    repos, sources = tree.objs["repositories"], tree.objs["sources"]
    known = []
    for h, o in repos.items():
        name = _fold(o.get("name"))
        hosts = {_host(u.get("path") or "") for u in o.get("urls") or []} - {""}
        if name:
            known.append((h, o.get("gramps_id") or "", name, hosts))
    existing, other, nothing = [], {}, []
    for s in sources.values():
        if s.get("reporef_list"):
            continue
        fields = {k: _fold(s.get(k)) for k in ("title", "author", "pubinfo")}
        named_hosts = {k: _hosts_in(s.get(k)) for k in fields}
        hit = [(h, rid, f) for h, rid, name, hosts in known
               for f in fields if _first_whole(fields[f], name) >= 0 or (hosts & named_hosts[f])]
        if hit:
            # a repository with no Gramps ID is listed as "": two of them are still two repositories
            ids = sorted({r for _, r, _ in hit})
            existing.append({"source": s.get("gramps_id"), "title": s.get("title", ""), "repositories": ids,
                             "fields": sorted({f for _, _, f in hit}), "certain": len({h for h, _, _ in hit}) == 1})
            continue
        label = next((x for x in (_institution(s.get(k) or "") for k in ("title", "author", "pubinfo")) if x), "")
        if label:
            other.setdefault(_fold(label), (label, []))[1].append(s.get("gramps_id"))
        else:
            nothing.append(s.get("gramps_id"))
    return {
        "names_existing": sorted(existing, key=lambda x: x["source"] or ""),
        "names_other": [{"institution": label, "sources": sorted(ids, key=lambda x: x or "")}
                        for _, (label, ids) in sorted(other.items(), key=lambda kv: (-len(kv[1][1]), kv[0]))],
        "names_nothing": sorted(nothing, key=lambda x: x or ""),
    }


def print_classification(rep: dict, limit: int) -> None:
    ex = rep["names_existing"]
    print(f"sources with no repository that name one the tree has: {len(ex)} "
          f"({sum(1 for x in ex if x['certain'])} name exactly one)")
    for x in ex[:limit]:
        print(f"  {x['source']} -> {','.join(x['repositories'])}  (in {', '.join(x['fields'])})  {x['title'][:60]}")
    if len(ex) > limit:
        print(f"  ... {len(ex) - limit} more (--limit, or --json)")
    print(f"institutions named but not a repository of the tree: {len(rep['names_other'])}")
    for x in rep["names_other"][:limit]:
        print(f"  {len(x['sources']):3d} sources  {x['institution']}")
    if len(rep["names_other"]) > limit:
        print(f"  ... {len(rep['names_other']) - limit} more (--limit, or --json)")
    print(f"sources that name no institution (a family photo, an e-mail, a website): {len(rep['names_nothing'])}")
    print("report only: nothing is changed; link with gwt-apply link_repository after reading each source")


# Words in a source's title or publication info that mark a letter, an e-mail or a request, one table for every
# language. Such a source names an archive without being kept there, so the plan never links it. Compared as whole
# words after the same folding as the text.
CORRESPONDENCE_WORDS = (
    "gmail", "mail", "mails", "e-mail", "e-mails", "email", "emails", "message", "messages", "letter", "letters",
    "request", "requests", "reply", "replies", "enquiry", "enquiries",
    "mensaje", "mensajes", "correo", "correos", "carta", "cartas", "solicitud", "solicitudes", "respuesta",
    "respuestas", "consulta", "consultas",
    "courriel", "courriels", "courrier", "courriers", "lettre", "lettres", "demande", "demandes", "reponse", "reponses")
_CORRESPONDENCE = tuple(sorted({_fold(w) for w in CORRESPONDENCE_WORDS}))

# The Gramps repository type a new repository gets from the word its name opens with; any other word: Archive.
INSTITUTION_TYPES = {"biblioteca": "Library", "bibliotheque": "Library", "hemeroteca": "Library",
                     "museo": "Museum", "musee": "Museum", "parroquia": "Church", "paroisse": "Church"}

HOLD_REASONS = ("correspondence", "names_several", "few_sources", "no_id", "repeated_id")


def _correspondence(source: dict) -> bool:
    text = " | ".join(_fold(source.get(k)) for k in ("title", "pubinfo"))
    return any(_first_whole(text, w) >= 0 for w in _CORRESPONDENCE)


def _institution_type(label: str) -> str:
    text = _plain(label)
    return next((t for w, t in INSTITUTION_TYPES.items() if _first_whole(text, w) == 0), "Archive")


def _repository_key(institution: str) -> str:
    """A key for the new repository that two institutions never share: a readable part, then a digest of the
    folded name, so names that differ only in punctuation or script still get their own key."""
    folded = _fold(institution)
    slug = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:40].strip("-")
    digest = hashlib.sha256(folded.encode("utf-8")).hexdigest()[:10]
    return f"add-repo-{slug}-{digest}" if slug else f"add-repo-{digest}"


def repository_hygiene(tree: Tree) -> dict:
    """Read-only. Repositories with no web address and no postal address, web hosts more than one repository
    gives, and how many source-to-repository links carry no call number."""
    repos, sources = tree.objs["repositories"], tree.objs["sources"]
    by_host: dict[str, list[str]] = {}
    for o in repos.values():
        for h in sorted({_host(u.get("path") or "") for u in o.get("urls") or []} - {""}):
            by_host.setdefault(h, []).append(o.get("gramps_id") or "")
    return {
        "repositories_without_url_or_address": sorted(o.get("gramps_id") or "" for o in repos.values()
                                                      if not (o.get("urls") or o.get("address_list"))),
        "repositories_sharing_a_host": {h: sorted(ids) for h, ids in sorted(by_host.items()) if len(ids) > 1},
        "links_without_call_number": sum(1 for s in sources.values() for r in s.get("reporef_list") or []
                                         if not str(r.get("call_number") or "").strip()),
    }


def plan_repositories(tree: Tree, *, min_sources: int = 2) -> dict:
    """Read-only. The `classify_repositories` result as proposed `gwt-apply` ops, each with an empty ruling:
    `link_repository` for a source that names exactly one repository the tree has; `add_repository` for an
    institution at least `min_sources` sources name, then `link_repository` for each of them through its key.
    Held, with the reason, and never in the ops: a letter, e-mail or request (it names an archive without being
    kept there), a source naming several repositories, an institution with too few sources, and a source or
    repository with no Gramps ID or a Gramps ID two sources, or two repositories, share."""
    rep = classify_repositories(tree)
    sources = tree.objs["sources"]
    counts: dict[str, int] = {}
    for s in sources.values():
        if s.get("gramps_id"):
            counts[s["gramps_id"]] = counts.get(s["gramps_id"], 0) + 1
    repo_counts: dict[str, int] = {}
    for o in tree.objs["repositories"].values():
        if o.get("gramps_id"):
            repo_counts[o["gramps_id"]] = repo_counts.get(o["gramps_id"], 0) + 1
    letters = {s["gramps_id"] for s in sources.values() if s.get("gramps_id") and _correspondence(s)}
    ops, held = [], []

    def hold(sid, reason, **extra):
        held.append({"source": sid or "", "reason": reason, **extra})

    def usable(sid):
        if not sid:
            hold(sid, "no_id")
        elif counts.get(sid, 0) > 1:
            hold(sid, "repeated_id")
        elif sid in letters:
            hold(sid, "correspondence")
        else:
            return True
        return False

    def link(sid, repository):
        return {"op": "link_repository", "key": f"link-repo-{sid}", "ruling": "", "source": sid,
                "repository": repository}

    for x in rep["names_existing"]:
        if not usable(x["source"]):
            continue
        if not x["certain"]:
            hold(x["source"], "names_several", repositories=x["repositories"])
        elif not x["repositories"][0]:
            hold(x["source"], "no_id")
        elif repo_counts.get(x["repositories"][0], 0) > 1:  # the link could not say which repository it means
            hold(x["source"], "repeated_id", repositories=x["repositories"])
        else:
            ops.append(link(x["source"], x["repositories"][0]))
    for g in rep["names_other"]:
        keep = [sid for sid in g["sources"] if usable(sid)]
        if len(keep) < max(1, min_sources):
            for sid in keep:
                hold(sid, "few_sources", institution=g["institution"])
            continue
        key = _repository_key(g["institution"])
        ops.append({"op": "add_repository", "key": key, "ruling": "", "name": g["institution"],
                    "type": _institution_type(g["institution"])})
        ops += [link(sid, "key:" + key) for sid in keep]
    keys = [op["key"] for op in ops]
    if len(keys) != len(set(keys)):  # never reached with the keys above; a plan with a repeated key is never written
        raise ValueError("two planned ops share a key")
    return {"ops": ops, "held": sorted(held, key=lambda h: (h["reason"], h["source"])),
            "hygiene": repository_hygiene(tree)}


def print_plan(plan: dict, limit: int) -> None:
    adds = [op for op in plan["ops"] if op["op"] == "add_repository"]
    links = [op for op in plan["ops"] if op["op"] == "link_repository"]
    print(f"proposed: {len(adds)} new repositories, {len(links)} links")
    for op in plan["ops"][:limit]:
        if op["op"] == "add_repository":
            print(f"  add {op['name']} [{op['type']}]  ({op['key']})")
        else:
            print(f"  link {op['source']} -> {op['repository']}")
    if len(plan["ops"]) > limit:
        print(f"  ... {len(plan['ops']) - limit} more (--limit, or --json)")
    by_reason: dict[str, int] = {}
    for h in plan["held"]:
        by_reason[h["reason"]] = by_reason.get(h["reason"], 0) + 1
    held = ", ".join(f"{r} {by_reason[r]}" for r in HOLD_REASONS if r in by_reason)
    print(f"held, never planned: {held or 'none'}")
    hy = plan["hygiene"]
    print(f"repositories with no URL and no address: {len(hy['repositories_without_url_or_address'])}")
    for h, ids in hy["repositories_sharing_a_host"].items():
        print(f"  repositories on one web host {h}: {', '.join(ids)}")
    print(f"repository links with no call number: {hy['links_without_call_number']}")
    print("proposals only: nothing is changed; every op has an empty ruling until someone reads its sources")


def write_plan(plan: dict, path: str) -> int:
    """Write the planned ops, one JSON object per line, to a new file; an existing file is never replaced. Every op
    keeps its empty ruling, so `gwt-apply` refuses the file until each one is read and ruled."""
    if any(op.get("ruling") for op in plan["ops"]):
        raise ValueError("a planned op carries a ruling; only a person writes one")
    with open(path, mode="x", encoding="utf-8") as fh:
        for op in plan["ops"]:
            fh.write(json.dumps(op, ensure_ascii=False) + "\n")
    return len(plan["ops"])
