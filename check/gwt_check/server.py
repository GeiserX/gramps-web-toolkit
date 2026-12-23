"""Questions the Gramps Web server can answer itself, asked read-only: who changed what, how two people are
related, whether the server thinks a person is alive, a full-text search. Nothing here writes to the tree.

The server's own answers are a second opinion. They never replace a rule of this toolkit: `living` below shows
where the server and `possibly_living` disagree, so the owner can see it before trusting either."""

from __future__ import annotations

import datetime

from .checks import possibly_living
from .client import Client


def history(client: Client, limit: int = 20) -> list[dict]:
    """The newest transactions: id, time, user and how many objects each one changed, never their contents.
    The server only pages when `page` comes with `pagesize`, and refuses a page of size 0. Paged servers
    select the newest `limit` transactions by server transaction id (`sort=-id`, the API's commit order).
    The rows are still sorted and cut here, for a server that ignores the parameters and answers the whole
    list oldest first."""
    params = {"sort": "-id"}
    if limit > 0:
        params.update(page=1, pagesize=limit)
    _, rows = client.get("/transactions/history/", params)
    rows = sorted(rows, key=lambda r: (r.get("timestamp") or 0, r.get("id") or 0), reverse=True)[:limit]
    out = []
    for r in rows:
        conn = r.get("connection")
        out.append({"id": r.get("id"), "timestamp": r.get("timestamp"), "description": r.get("description", ""),
                    "user": conn.get("user") if isinstance(conn, dict) else None,
                    "changes": len(r.get("changes") or [])})
    return out


def can_undo(client: Client, transaction_id) -> dict:
    """Ask whether the server could undo one transaction without a conflict. Asks only; it never undoes."""
    _, res = client.get(f"/transactions/history/{transaction_id}/undo", {})
    return res if isinstance(res, dict) else {"result": res}


def relation(client: Client, handle1: str, handle2: str, all_paths: bool = False) -> list[str] | str:
    """How `handle1` is related to `handle2`, in the server's words."""
    _, res = client.get(f"/relations/{handle1}/{handle2}" + ("/all" if all_paths else ""), {})
    if all_paths:  # an unrelated pair comes back as [{}]
        return [r["relationship_string"] for r in (res if isinstance(res, list) else []) if r.get("relationship_string")]
    return res.get("relationship_string", "") if isinstance(res, dict) else ""


def search(client: Client, query: str, limit: int = 10, types: str | None = None) -> list[dict]:
    """Full-text hits as object type, handle and score: the text itself stays on the server."""
    if limit == 0:  # the server refuses a page of size 0
        return []
    params = {"query": query, "pagesize": limit}
    if types:
        params["type"] = types
    _, rows = client.get("/search/", params)
    return [{"type": r.get("object_type"), "handle": r.get("object", {}).get("handle"),
             "gramps_id": r.get("object", {}).get("gramps_id"), "score": r.get("score")} for r in rows[:limit]]


def _ask_in_batches(client: Client, todo: list[dict], cache: dict, workers: int, batch: int, on_batch) -> list[str]:
    """Ask the server about each person of `todo`, `batch` at a time, merging answers into `cache`. Returns the Gramps
    IDs whose request failed: they are not cached, so the next run asks again."""
    from concurrent.futures import ThreadPoolExecutor

    def ask(p):
        try:
            _, res = client.get(f"/living/{p['handle']}", {})
            value = res.get("living") if isinstance(res, dict) else None
            return p["gramps_id"], value if isinstance(value, bool) else None
        except Exception:  # one failed person must not hide the rest
            return p["gramps_id"], None

    failed = []
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(todo), batch):
            for gid, ans in ex.map(ask, todo[i:i + batch]):
                if ans is None:
                    failed.append(gid)
                else:
                    cache[gid] = ans
            if on_batch:
                on_batch()  # the caller saves here, so an error later keeps what was asked
    return failed


def _tally(out: dict, p: dict, server_says: bool, tool_says: bool) -> None:
    if server_says and not tool_says:
        out["server_only"].append(p["gramps_id"])
    elif tool_says and not server_says:
        out["tool_only"].append(p["gramps_id"])
    else:
        out["agree"] += 1


def living_diff(client: Client, people: list[dict], events: dict, *, year: int | None = None,
                workers: int = 8, answers: dict | None = None, limit: int | None = None,
                on_batch=None, batch: int = 50) -> dict:
    """Compare the server's `living` answer with `possibly_living` for each person of a dump.

    `server_only` are the ones the server calls alive and this toolkit does not, even counting undated people as
    possibly alive: the cases to look at first. Gramps IDs only.

    `answers`, when given, is a {Gramps ID: answer} cache the caller keeps between runs (a file, say): only
    people missing from it are asked, at most `limit` of them, and the new answers are merged in, so a big tree
    can be asked in batches. `asked` is how many the server was asked this run, `pending` how many remain
    unasked. A person whose request failed is in `unknown` and not cached, so it is asked again."""
    year = year or datetime.date.today().year
    cache = answers if answers is not None else {}
    todo = [p for p in people if p["gramps_id"] not in cache]
    if limit is not None:
        todo = todo[:limit]
    failed = _ask_in_batches(client, todo, cache, workers, batch, on_batch)
    out = {"server_only": [], "tool_only": [], "agree": 0, "unknown": failed,
           "asked": len(todo), "pending": sum(1 for p in people if p["gramps_id"] not in cache)}
    for p in people:
        if p["gramps_id"] in cache:
            _tally(out, p, cache[p["gramps_id"]], possibly_living(p, events, year, undated=True))
    return out
