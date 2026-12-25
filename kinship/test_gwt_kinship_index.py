"""label_all and descendants look families up by parent. They must label people exactly as trying every family of the
tree for every person did. Every id is invented."""
import random
from collections import deque

import pytest

import gwt_kinship as k


def _scanned_descendants(families, start):
    seen, q = {start}, deque([start])
    while q:
        pid = q.popleft()
        for fam in families.values():
            if pid in (fam.get("father"), fam.get("mother")):
                for c in fam.get("children", []):
                    if c not in seen:
                        seen.add(c)
                        q.append(c)
    return seen


def _scanned_labels(people, families, root):
    """The reference: every family of the tree tried against every person the walk reaches."""
    anc = k.ancestors(people, families, root)
    res = {pid: {"label": "root" if pid == root else "directo", "generation": gen, "path": path, "confirmed": ok}
           for pid, (gen, path, ok) in anc.items()}
    for aid, (gen, _path, ok) in anc.items():
        if gen < 1:
            continue
        seen, q = {aid}, deque([(aid, ok)])
        while q:
            pid, cok = q.popleft()
            if pid == root:
                continue
            for fam in families.values():
                if pid in (fam.get("father"), fam.get("mother")):
                    fok = cok and bool(fam.get("verified"))
                    for c in fam.get("children", []):
                        if c in seen:
                            continue
                        seen.add(c)
                        q.append((c, fok))
                        if c not in res or (not res[c]["confirmed"] and fok and res[c]["label"] == "colateral"):
                            res[c] = {"label": "colateral", "generation": None, "path": "via " + aid, "confirmed": fok}
    for did in _scanned_descendants(families, root) - {root}:
        if did not in res or res[did]["label"] == "colateral":
            res[did] = {"label": "descendiente", "generation": None, "path": "descendiente de " + root,
                        "confirmed": False}
    blood = set(res)
    for fam in families.values():
        a, b = fam.get("father"), fam.get("mother")
        for x, y in ((a, b), (b, a)):
            if x in blood and y and y not in res:
                res[y] = {"label": "politico", "generation": None, "path": "conyuge de " + x,
                          "confirmed": res[x]["confirmed"] and bool(fam.get("verified"))}
    for pid in people:
        res.setdefault(pid, {"label": "sin_conexion", "generation": None, "path": "", "confirmed": False})
    return res


def _graph(rnd, n):
    """Remarriages, missing parents, one person as both parents, children in two families, loops, unread links."""
    ids = [f"I{i}" for i in range(n)]
    people = {p: {"name": p, "parents": None} for p in ids}
    families = {}
    for i in range(n):
        fam = {"father": rnd.choice([*ids, None]), "mother": rnd.choice([*ids, None]),
               "children": rnd.sample(ids, rnd.randint(0, 3)), "verified": rnd.random() < 0.6}
        if rnd.random() < 0.1:
            fam["mother"] = fam["father"]
        if rnd.random() < 0.1:
            del fam["father"]
        families[f"F{i}"] = fam
        for c in fam["children"]:
            if rnd.random() < 0.8:
                people[c]["parents"] = [*(people[c]["parents"] or []), f"F{i}"]
    return people, families


@pytest.mark.parametrize("seed", range(150))
def test_the_index_gives_the_labels_of_the_full_scan(seed):
    people, families = _graph(random.Random(seed), 4 + seed % 14)
    for root in list(people)[:4]:
        got = k.label_all(people, families, root)
        want = _scanned_labels(people, families, root)
        assert got == want
        assert k.descendants(people, families, root) == _scanned_descendants(families, root)


class _Families(dict):
    reads = 0

    def values(self):
        _Families.reads += 1
        return super().values()


def _line(n):
    """A straight line of n people, each the child of the one before."""
    people = {f"I{i}": {"parents": f"F{i}" if i else None} for i in range(n)}
    families = _Families({f"F{i}": {"father": f"I{i - 1}", "mother": None, "children": [f"I{i}"], "verified": True}
                          for i in range(1, n)})
    return people, families


def test_the_families_are_not_read_again_for_every_person():
    reads = []
    for n in (5, 60):
        people, families = _line(n)
        _Families.reads = 0
        labels = k.label_all(people, families, f"I{n - 1}")
        reads.append(_Families.reads)
        assert {i["label"] for i in labels.values()} == {"root", "directo"}
    assert reads[0] == reads[1] <= 4
