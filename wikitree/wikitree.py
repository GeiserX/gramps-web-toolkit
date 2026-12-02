"""Read-only WikiTree connector. Public API, no account. Never writes."""
import json, time, urllib.error, urllib.parse, urllib.request
_last=[0.0]

API = "https://api.wikitree.com/api.php"
UA = "genealogy-toolkit/0.1 (read-only research)"
FIELDS = "Name,FirstName,LastNameAtBirth,BirthDate,BirthLocation,DeathDate,DeathLocation,IsLiving"

def _post(params):
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(API, data=data, headers={"User-Agent": UA})
    wait = 2.0 - (time.time() - _last[0])  # at most one request per 2 s
    if wait > 0: time.sleep(wait)
    for delay in (10, 30, None):
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or delay is None: raise
            time.sleep(delay)

def search_person(first=None, last=None, birth_location=None, birth_year=None):
    p = {"action": "searchPerson", "fields": FIELDS, "limit": 20}
    if first: p["FirstName"] = first
    if last: p["LastName"] = last
    if birth_location: p["BirthLocation"] = birth_location
    if birth_year: p["DateOfBirth"] = str(birth_year)
    out = _post(p)[0]
    # Skip living profiles: no data on living people.
    return [m for m in out.get("matches", []) if not m.get("IsLiving")]

def get_person(key):
    p = _post({"action": "getPerson", "key": key, "fields": FIELDS})[0]
    person = p.get("person")
    # No data on living people: drop the profile unless WikiTree says it is not living.
    if not person or str(person.get("IsLiving", "1")) != "0":
        return None
    return person

if __name__ == "__main__":
    print(get_person("Lechat-1"))
    print(len(search_person(last="Lechat")), "Lechat matches")
