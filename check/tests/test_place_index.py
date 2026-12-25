"""place-vs-description looks up the words of a description in an index of place names. It must report exactly what
trying every place of the tree against every description reported."""
import copy
import random

import pytest

from gwt_check import checks, selftest
from gwt_check.synth import big_tree
from gwt_check.tree import Tree

ALL = lambda *_: True  # noqa: E731


def _indexed(d):
    out = checks.Findings()
    checks.place_vs_description_checks(Tree(d).objs, out, ALL)
    return [(f["check"], f["key"], f["detail"]) for f in out.items]


def _scanned(d):
    """The reference: every place of the tree tried against every description, in the order of the dump."""
    T = Tree(d).objs
    names, on_event, found = checks.named_places(T), checks.event_holders(T), []
    for e in T["events"].values():
        raw, words, desc = checks._description_words(e)
        padded, h = f" {desc} ", e.get("place")
        if h not in T["places"] or not desc:
            continue
        own = checks.chain_names(T, h)
        if any(f" {n} " in padded for n in own):
            continue
        people = checks.own_names(on_event, e["handle"])
        residence = checks.type_label(e.get("type")) == "Residence"
        hits = {oh: n for oh, n in names.items()
                if n not in own and n not in people and f" {n} " in padded
                and checks.as_event_place(n, words, raw, residence)}
        hits = {oh: n for oh, n in hits.items() if not any(f" {n} " in f" {m} " and n != m for m in hits.values())}
        if hits:
            labels = ", ".join(sorted(checks.place_label(T, oh) for oh in hits))
            found.append(("place-vs-description", e["gramps_id"],
                          f"place {checks.place_label(T, h)}, description names {labels}"))
    return found


def _tree(*names):
    """The clean tree plus one place per name, P0101 onwards."""
    d = selftest.clean_tree()
    model = selftest._get(d, "places", "P0001")
    for i, name in enumerate(names, 101):
        d["places"].append({**copy.deepcopy(model), "handle": f"hP{i:04d}", "gramps_id": f"P{i:04d}",
                            "name": {"value": name}, "placeref_list": []})
    return d


def _named(description, *names):
    """What the finding on E0001 says the description names, or None without a finding."""
    d = _tree(*names)
    selftest._get(d, "events", "E0001")["description"] = description
    found = _indexed(d)
    assert found == _scanned(d)
    return found[0][2].split("description names ")[1] if found else None


@pytest.mark.parametrize("description, names, want", [
    # nested and overlapping names: the longest wins, and names that only share a word both count
    ("Bautismo en San Juan de la Cruz", ("San Juan", "San Juan de la Cruz"), "San Juan de la Cruz (P0102)"),
    ("Bautismo en San Juan", ("San Juan", "San Juan de la Cruz"), "San Juan (P0101)"),
    ("Bautismo en Puente Olmo Viejo", ("Puente Olmo", "Olmo Viejo"), "Olmo Viejo (P0102), Puente Olmo (P0101)"),
    # places with one name, or names that fold to one, are all reported
    ("Bautismo en Robleda", ("Robleda", "Robleda"), "Robleda (P0101), Robleda (P0102)"),
    ("Bautismo en Ybarra", ("Ibarra", "Ýbarra"), "Ibarra (P0101), Ýbarra (P0102)"),
    # accents, case, punctuation, line breaks and the particle «de»
    ("Bautismo en ALCAÑIZUELA", ("Alcanizuela",), "Alcanizuela (P0101)"),
    ("Bautismo en Val-de-Olmo.", ("Val de Olmo",), "Val de Olmo (P0101)"),
    ("Bautismo en Val\nOlmo", ("Val (de Olmo)",), "Val (de Olmo) (P0101)"),
    ("Bautismo en la Lasa", ("Lassa",), "Lassa (P0101)"),
    # whole words only, all of them, in a row
    ("Bautismo en Robledales", ("Robleda",), None),
    ("Bautismo en San Pedro y Juan", ("San Juan",), None),
    ("Bautismo en San", ("San Juan",), None),
    # the first and the last word of a description
    ("Robleda", ("Robleda",), "Robleda (P0101)"),
    ("San Juan, bautismo", ("San Juan",), "San Juan (P0101)"),
    # labels go in their own order, not in the order of the tree or of the description
    ("Entre Zarzal, Robleda y Abedul", ("Zarzal", "Abedul", "Robleda"),
     "Abedul (P0102), Robleda (P0103), Zarzal (P0101)"),
    # one mention as an origin does not hide another where the event happened
    ("Vecino de Robleda, murió en Robleda", ("Robleda",), "Robleda (P0101)"),
    ("Bautismo, natural de Robleda", ("Robleda",), None),
])
def test_an_indexed_name_matches_as_a_scan_of_every_place(description, names, want):
    assert _named(description, *names) == want


NAMES = ["San Juan", "SAN JUÁN", "San  Juan", "San Juan de la Cruz", "Juan de la Cruz", "La Cruz", "Cruz", "Lasa",
         "Lassa", "Ybarra", "Ibarra", "Val de Olmo", "Val-Olmo", "Olmo", "Puente (el Viejo)", "L'Olmeda", "Olmeda",
         "Olmo_Viejo", "Cru\u0301z Alta", "de de Olmo", "de la Cruz", "Ñora", "Nora", "Ala", "Straße", "Σίσυφος",
         "Villaejemplo", "Ortega", "Lucía", "", None]
WORDS = ["San", "Juan", "JUÁN", "de", "la", "Cruz", "Cru\u0301z", "Alta", "Lasa", "Lassa", "Ybarra", "Ibarra", "Val",
         "Olmo", "Puente", "el", "Viejo", "l'Olmeda", "Olmo_Viejo", "Ñora", "nora", "Ala", "strasse", "Straße",
         "ΣΊΣΥΦΟΣ", "natural de", "vecino de", "domicilié à", "Bautismo en", "Olmos", "Ortega", "Lucía", "1850"]
GAPS = [" ", " ", " ", "  ", "\n", ", ", ". ", "-", " (", ") ", "; ", " «", "_", "\u00a0"]


def _stress_tree(seed):
    rnd = random.Random(seed)
    d = _tree(*rnd.choices(NAMES, k=60))
    for pl in d["places"][3:]:
        if rnd.random() < 0.3:
            pl["placeref_list"] = [{"ref": rnd.choice(d["places"])["handle"], "date": selftest._date()}]
    model = selftest._get(d, "events", "E0001")
    for i in range(400):
        text = "".join(rnd.choice(WORDS) + rnd.choice(GAPS) for _ in range(rnd.randint(0, 9)))
        d["events"].append({**copy.deepcopy(model), "handle": f"hE9{i:03d}", "gramps_id": f"E9{i:03d}",
                            "type": rnd.choice(["Birth", "Residence"]), "description": text,
                            "place": rnd.choice([*(p["handle"] for p in d["places"]), "", "ghost"])})
        if rnd.random() < 0.3:
            rnd.choice(d["people"])["event_ref_list"].append(selftest._ref(f"hE9{i:03d}", role="Primary"))
    return d


@pytest.mark.parametrize("seed", range(6))
def test_an_invented_tree_of_awkward_names_gives_the_same_findings_in_the_same_order(seed):
    d = _stress_tree(seed)
    found = _scanned(d)
    assert len(found) > 50
    assert _indexed(d) == found


def test_every_planted_tree_gives_the_same_findings():
    for plant in dict.fromkeys(p for p, *_ in selftest.PLANTS):
        d = selftest.clean_tree()
        plant(d)
        assert _indexed(d) == _scanned(d), plant.__name__


def test_a_description_is_compared_only_with_the_places_it_names(monkeypatch):
    # the cost of the check: a big tree must not try every place against every description
    d = big_tree(2000)
    for i, e in enumerate(d["events"]):
        e["description"] = f"Bautismo en Lugar {i % 50 + 1}, folio {i}"
    tried = []
    real = checks._place_hits
    monkeypatch.setattr(checks, "_place_hits", lambda named, *a: tried.append(len(named)) or real(named, *a))
    assert _indexed(d)
    assert len(tried) > 1000
    assert max(tried) == 1
