"""One person's events in date order, as the server's own timeline lists them: a report that changes nothing.

Each row is the event's Gramps ID, type, role and date, and the person's Gramps ID. The description, place and
citations stay on the server."""

from __future__ import annotations

from .client import Client


def timeline(client: Client, handles: list[str], limit: int = 200) -> list[dict]:
    """The events of `handles` (people) in the order the server gives them, newest last."""
    if limit == 0:  # the server refuses a page of size 0
        return []
    # page 1 turns the server's paging on, so it sends at most `limit` rows; undated events stay in, with an empty date
    params = {"handles": ",".join(handles), "page": 1, "pagesize": limit, "discard_empty": "false"}
    _, rows = client.get("/timelines/people/", params)
    out = []
    for r in rows[:limit]:
        person = r.get("person") if isinstance(r.get("person"), dict) else {}
        out.append({"person": person.get("gramps_id"), "event": r.get("gramps_id"), "type": r.get("type"),
                    "role": r.get("role"), "date": r.get("date")})
    return out
