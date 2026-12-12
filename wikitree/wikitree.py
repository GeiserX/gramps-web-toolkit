"""Read-only WikiTree connector. Public API, no account. Never writes."""
import json, time, urllib.parse, urllib.request

_last = [0.0]

API = "https://api.wikitree.com/api.php"
UA = "gramps-web-toolkit (read-only research)"
FIELDS = "Name,FirstName,LastNameAtBirth,BirthDate,BirthLocation,DeathDate,DeathLocation,IsLiving"
FIELDS_FAMILY = FIELDS + ",Father,Mother"   # profile ids of the parents; pass fields=FIELDS_FAMILY

class WikiTreeError(RuntimeError):
    """The API answered, but with an error status (not the same as no results)."""


def _check(out):
    if not isinstance(out, list) or len(out) != 1 or not isinstance(out[0], dict):
        raise WikiTreeError("expected a single result object")
    out = out[0]
    status = out.get("status")
    if status not in (None, 0, "0", ""):
        raise WikiTreeError(f"WikiTree status: {status}")
    return out


def _post(params):
    data = urllib.parse.urlencode(dict(params, appId="gramps-web-toolkit")).encode()
    req = urllib.request.Request(API, data=data, headers={"User-Agent": UA})
    wait = 2.0 - (time.monotonic() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.monotonic()
    # Any refusal, including HTTP 429, ends the request without a retry.
    with urllib.request.urlopen(req, timeout=20) as response:
        return _check(json.load(response))


def _deceased(person):
    if not isinstance(person, dict):
        raise WikiTreeError("expected a profile object")
    flag = person.get("IsLiving")
    return flag is False or str(flag) == "0"


def search_person(first=None, last=None, birth_location=None, birth_year=None):
    p = {"action": "searchPerson", "fields": FIELDS, "limit": 20}
    if first: p["FirstName"] = first
    if last: p["LastName"] = last
    if birth_location: p["BirthLocation"] = birth_location
    if birth_year: p["DateOfBirth"] = str(birth_year)
    matches = _post(p).get("matches")
    if not isinstance(matches, list):
        raise WikiTreeError("missing search results")
    return [m for m in matches if _deceased(m)]


def get_person(key, fields=FIELDS):
    p = _post({"action": "getPerson", "key": key, "fields": fields})
    if "person" not in p:
        raise WikiTreeError("missing profile response")
    person = p["person"]
    return person if person is not None and _deceased(person) else None
