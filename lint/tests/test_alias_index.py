"""The living rule finds the snapshot source or citation an add op reuses through an index. It must find what a walk over
every source and citation found. Every title and page is invented."""
import json
import os
import random

import pytest

from gwt_apply import dates
from gwt_apply.ops import stable_handle
from gwt_lint import framework as F
from gwt_lint import rules_tree as T

TREE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "tree", "tree.json")


def _walked(view, ops):
    """The reference: every source and every citation of the tree tried for every op."""
    sources, citations = view.tree.handles["Source"], view.tree.handles["Citation"]
    aliases = {}
    for op in ops:
        if op["op"] == "add_source":
            k, made = f"key:{op['key']}", stable_handle(op["key"])
            hits = [made] if made in sources else [
                h for h, row in sources.items()
                if (row.get("title") or "").strip() == (op.get("title") or "").strip()
                and all((row.get(f) or "").strip() == op[f].strip() for f in ("author", "pubinfo") if op.get(f))]
            if len(hits) == 1:
                aliases[("Source", k)] = hits[0]
    for op in ops:
        if op["op"] == "add_citation":
            k, made = f"key:{op['key']}", stable_handle(op["key"])
            src = T._stored_or_made(view, "Source", op.get("source"), aliases)
            want = dates.date_key(dates.parse_date(op["date"])) if op.get("date") else None
            hits = [made] if made in citations else [
                h for h, row in citations.items()
                if row.get("source_handle") == src and (row.get("page") or "").strip() == (op.get("page") or "").strip()
                and (op.get("confidence") is None or int(row.get("confidence", 2)) == op["confidence"])
                and (want is None or dates.date_key(row.get("date")) == want)]
            if len(hits) == 1:
                aliases[("Citation", k)] = hits[0]
    return aliases


def _tree(rnd):
    t = F.Tree.load(TREE)
    for i in range(12):
        h = stable_handle("s1") if i == 0 else f"hSx{i}"
        t.handles["Source"][h] = {"handle": h, "gramps_id": f"S9{i}", "title": rnd.choice(["Book", " Book ", "Roll", "", None]),
                                  "author": rnd.choice(["", "Clerk", None])}
    for i in range(40):
        h = stable_handle("c1") if i == 0 else f"hCx{i}"
        t.handles["Citation"][h] = {"handle": h, "gramps_id": f"C9{i}", "page": rnd.choice(["f. 1", " f. 1", "f. 2", "", None]),
                                    "source_handle": rnd.choice([*list(t.handles["Source"])[:6], None]),
                                    "confidence": rnd.randint(1, 3),
                                    "date": rnd.choice([None, dates.parse_date("1801")])}
    return t


def _ops(rnd):
    out = []
    for i in range(5):
        op = {"op": "add_source", "key": f"s{i}", "title": rnd.choice(["Book", "Roll ", "Parish book of Villaejemplo", ""])}
        if rnd.random() < 0.4:
            op["author"] = "Clerk"
        out.append(op)
    for i in range(30):
        op = {"op": "add_citation", "key": f"c{i}", "page": rnd.choice(["f. 1", "f. 1 ", "f. 2", "folio 3", ""]),
              "source": rnd.choice(["S1", "S2", "S91", "S92", "S93", "hSx4", "key:s2", "key:s3", "key:none", "S404"])}
        if rnd.random() < 0.6:
            op["confidence"] = rnd.randint(1, 3)
        if rnd.random() < 0.3:
            op["date"] = "1801"
        out.append(op)
    return out


@pytest.mark.parametrize("seed", range(60))
def test_the_index_finds_the_objects_a_full_walk_finds(seed):
    rnd = random.Random(seed)
    t, ops = _tree(rnd), _ops(rnd)
    t.gids["Source"].update({o["gramps_id"]: h for h, o in t.handles["Source"].items()})
    view = F.View(t, ops)
    want = _walked(view, ops)
    assert T._Citers._build_aliases(view, ops) == want
    assert sum(cls == "Citation" for cls, _ in want) > 1


def test_the_citations_are_not_walked_again_for_every_op():
    class Rows(dict):
        walks = 0

        def items(self):
            Rows.walks += 1
            return super().items()

    with open(TREE, encoding="utf-8") as fh:
        assert json.load(fh)["objects"]["citations"]
    walks = []
    for n in (2, 50):
        t = F.Tree.load(TREE)
        t.handles["Citation"], t.handles["Source"] = Rows(t.handles["Citation"]), Rows(t.handles["Source"])
        ops = [{"op": "add_source", "key": f"s{i}", "title": f"Book {i}"} for i in range(n)]
        ops += [{"op": "add_citation", "key": f"c{i}", "source": "S1", "page": f"f. {i}"} for i in range(n)]
        view = F.View(t, ops)
        Rows.walks = 0
        T._Citers._build_aliases(view, ops)
        walks.append(Rows.walks)
    assert walks[0] == walks[1] == 2
