"""Kinship path, certainty state and row-vs-reading cross-checks.

Pure functions over a plain graph, so they run on an export copy and never
touch the live tree. Input shapes:

  people:   {id: {"name": str, "birth": year|None, "death": year|None,
                  "parents": family_id|None}}
  families: {id: {"father": id|None, "mother": id|None, "children": [id],
                  "verified": bool}}   # verified = parent link read in an image

Labels: "root", "directo", "colateral", "politico", "sin_conexion".
"""
from collections import deque

VERIFIED, READ, HYPOTHESIS = "verificado", "leido_sin_verificar", "hipotesis"
STATES = (VERIFIED, READ, HYPOTHESIS)


def _fams(families, ref):
    """"parents" may be one family id or a list of them (birth and adoptive families)."""
    refs = ref if isinstance(ref, (list, tuple)) else [ref]
    return [families[r] for r in refs if r in families]


def _norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(s.split())


def _same_name(a, b):
    """Token overlap: every token of the shorter name is in the longer one."""
    ta, tb = set(_norm(a).split()), set(_norm(b).split())
    return bool(ta and tb) and (ta <= tb or tb <= ta)


def ancestors(people, families, root):
    """{id: (generation, path, edges_verified)}; path like 'P-M-P' (father/mother)."""
    out = {root: (0, "", True)}
    q = deque([root])
    while q:
        pid = q.popleft()
        gen, path, ok = out[pid]
        for fam in _fams(families, people.get(pid, {}).get("parents")):
            for role, letter in (("father", "P"), ("mother", "M")):
                par = fam.get(role)
                if par and par not in out:   # first (shortest) path wins; implex is not listed
                    out[par] = (gen + 1, (path + "-" if path else "") + letter,
                                ok and bool(fam.get("verified")))
                    q.append(par)
    return out


def _by_parent(families):
    """{parent id: the families it is a parent in, in the order of `families`}."""
    out = {}
    for fam in families.values():
        for pid in {fam.get("father"), fam.get("mother")}:
            out.setdefault(pid, []).append(fam)
    return out


def descendants(people, families, start):
    of_parent = _by_parent(families)
    seen, q = {start}, deque([start])
    while q:
        pid = q.popleft()
        for fam in of_parent.get(pid, ()):
            for c in fam.get("children", []):
                if c not in seen:
                    seen.add(c)
                    q.append(c)
    return seen


def label_all(people, families, root):
    """{id: {"label", "generation", "path", "confirmed"}}.

    directo = ancestor of root; colateral = descendant of an ancestor (blood,
    not an ancestor); politico = spouse of a blood relative; confirmed = every
    parent link used on the way is verified."""
    anc = ancestors(people, families, root)
    res = {}
    for pid, (gen, path, ok) in anc.items():
        res[pid] = {"label": "root" if pid == root else "directo",
                    "generation": gen, "path": path, "confirmed": ok}
    # colaterals: descend from every ancestor; confirmed if the descent edges
    # are verified and the ancestor chain is.
    of_parent = _by_parent(families)
    for aid, (gen, path, ok) in anc.items():
        if gen < 1:      # the root's own descendants are not collaterals
            continue
        seen = {aid}
        q = deque([(aid, ok)])
        while q:
            pid, cok = q.popleft()
            if pid == root:      # do not descend through the root: its children are descendants
                continue
            for fam in of_parent.get(pid, ()):
                fok = cok and bool(fam.get("verified"))
                for c in fam.get("children", []):
                    if c in seen:
                        continue
                    seen.add(c)
                    q.append((c, fok))
                    if c not in res or (not res[c]["confirmed"] and fok and res[c]["label"] == "colateral"):
                        res[c] = {"label": "colateral", "generation": None,
                                  "path": "via " + aid, "confirmed": fok}
    for did in descendants(people, families, root) - {root}:
        if did not in res or res[did]["label"] == "colateral":
            res[did] = {"label": "descendiente", "generation": None,
                        "path": "descendiente de " + root, "confirmed": False}
    blood = set(res)
    for fam in families.values():
        a, b = fam.get("father"), fam.get("mother")
        for x, y in ((a, b), (b, a)):
            if x in blood and y and y not in res:
                res[y] = {"label": "politico", "generation": None,
                          "path": "conyuge de " + x, "confirmed": res[x]["confirmed"] and bool(fam.get("verified"))}
    for pid in people:
        res.setdefault(pid, {"label": "sin_conexion", "generation": None,
                             "path": "", "confirmed": False})
    return res


def root_lists(labels, data_rows):
    """Two lists for the root person: only confirmed links AND only data rows 'verificado'.
    data_rows: [{"id","field","value","state"}]. Returns (directos, colaterales)."""
    ok_rows = {}
    for r in data_rows:
        if r.get("state") == VERIFIED:
            ok_rows.setdefault(r["id"], []).append(r)
    dirs, cols = [], []
    for pid, info in labels.items():
        if not info["confirmed"] or pid not in ok_rows:
            continue
        item = {"id": pid, "path": info["path"], "generation": info["generation"],
                "datos": [(r["field"], r["value"]) for r in ok_rows[pid]]}
        if info["label"] == "directo":
            dirs.append(item)
        elif info["label"] == "colateral":
            cols.append(item)
    dirs.sort(key=lambda i: (i["generation"], i["id"]))
    return dirs, sorted(cols, key=lambda i: i["id"])


def _parentage(families, ref):
    return {(f.get("father"), f.get("mother")) for f in _fams(families, ref)}


def crosscheck(people, families, rows):
    """Flag problems before loading. rows are dicts, any of:
      {"kind":"marriage","cert_year","event_year","id"}      cert before wedding
      {"kind":"baptism","id","birth_year","bapt_year"}
      {"kind":"person","id","birth","death"}
      {"kind":"grandparents","id","side":"paterno"|"materno","names":[a,b]}
      {"kind":"merge","a","b"}
    Returns [{"id","rule","msg"}]."""
    out = []

    def add(i, rule, msg):
        out.append({"id": i, "rule": rule, "msg": msg})

    for r in rows:
        k, i = r.get("kind"), r.get("id")
        if k == "marriage":
            if r.get("cert_year") and r.get("event_year") and r["cert_year"] < r["event_year"]:
                add(i, "cert_antes_de_boda", f"certificado {r['cert_year']} anterior a la boda {r['event_year']}")
        elif k == "baptism":
            b, bp = r.get("birth_year"), r.get("bapt_year")
            if b and bp and (bp < b or bp - b > 1):
                add(i, "bautismo_vs_nacimiento", f"nacimiento {b}, bautismo {bp}")
        elif k == "person":
            b, d = r.get("birth"), r.get("death")
            if b and d and (d < b or d - b > 110):
                add(i, "edad_imposible", f"{b}-{d}")
        elif k == "grandparents":
            side = r.get("side")
            p = people.get(i, {})
            fams = _fams(families, p.get("parents")) or [{}]
            par = next((f.get("father" if side == "paterno" else "mother") for f in fams
                        if f.get("father" if side == "paterno" else "mother")), None)
            gps = _fams(families, (people.get(par) or {}).get("parents")) if par else []
            gp_fam = gps[0] if gps else None
            if gp_fam:
                have = {_norm(people.get(f.get(x), {}).get("name")) for f in gps for x in ("father", "mother")
                        if people.get(f.get(x), {}).get("name")}
                if have and not any(_same_name(a, b) for a in have for b in r.get("names", [])):
                    add(i, "abuelos_cruzados", f"abuelos {side}s en el acta {r.get('names')} no coinciden con el arbol {sorted(have)}")
    # structural rules on the whole tree
    for fam in families.values():
        for c in fam.get("children", []):
            cb = people.get(c, {}).get("birth")
            for role, lo, hi in (("father", 13, 80), ("mother", 12, 55)):
                pb = (people.get(fam.get(role)) or {}).get("birth")
                if cb and pb and not (lo <= cb - pb <= hi):
                    add(c, "edad_padres", f"{role} {fam.get(role)} tenia {cb - pb} anos al nacer")
    for r in rows:
        if r.get("kind") == "merge":
            a, b = people.get(r["a"], {}), people.get(r["b"], {})
            pa, pb = _parentage(families, a.get("parents")), _parentage(families, b.get("parents"))
            if pa and pb and pa != pb:
                add(r["a"], "fusion_padres_distintos", f"{r['a']} y {r['b']} tienen padres distintos: no fusionar sin prueba")
    return out
