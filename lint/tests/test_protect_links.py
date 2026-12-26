"""Protected and living people reached through link_event, move_event and the key of an earlier list, on the invented
fixture tree: I10 Nora is protected and may be living (event E101); E41 is the birth of I4 Luis, who died."""
import json
import os

import pytest

from gwt_apply.ops import stable_handle, validate
from gwt_lint import framework as F
from gwt_lint import rules_tree as T

TREE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "tree", "tree.json")
CONFIG = {"protect": {"ids": ["I10"]}, "living": {"this_year": 2026}}
LINK = {"op": "link_event", "key": "l", "event": "E41", "person": "I10", "role": "Witness"}
MOVE = {"op": "move_event", "key": "m", "event": "E41", "from": {"person": "I4"}, "to": {"person": "I10"}}


def tree(**made):
    """The fixture tree; made(hI10="p-nora") gives I10 the handle an earlier list with that key made."""
    with open(TREE, encoding="utf-8") as fh:
        text = fh.read()
    for handle, key in made.items():
        assert f'"{handle}"' in text
        text = text.replace(f'"{handle}"', f'"{stable_handle(key)}"')
    return F.Tree(json.loads(text))


def found(rule, ops, t=None):
    ops = [dict({"ruling": "R-1"}, **o) for o in ops]
    assert validate(ops) == []
    ctx = F.Context([dict(o, _line=n) for n, o in enumerate(ops, 1)], t or tree(), CONFIG)
    return [(f.key, f.code) for f in rule().check(ctx)]


def note(event, key="n", text="Seen in the register."):
    return {"op": "add_note", "key": key, "type": "Research", "text": text, "attach": [{"event": event}]}


def update(event, **s):
    return {"op": "update_event", "key": "u", "event": event, "set": s}


def test_link_event_to_a_protected_person_is_found():
    assert found(T.Protect, [LINK]) == [("l", "protect-event")]
    assert found(T.Protect, [{**LINK, "person": "I1"}]) == []


@pytest.mark.parametrize("give,key", [(LINK, "l"), (MOVE, "m")])
@pytest.mark.parametrize("op,code", [(update("E41", date="1903"), ("u", "protect-date")), (note("E41"), ("n", "protect-attach"))])
def test_an_edit_of_an_event_the_list_gives_a_protected_person_is_found(give, key, op, code):
    assert found(T.Protect, [op]) == []  # nobody protected has the event before the list
    assert found(T.Protect, [give, op]) == [(key, "protect-event"), code]


NORA = "key:p-nora"


@pytest.mark.parametrize("op,code", [
    ({"op": "add_event", "person": NORA, "type": "Residence", "date": "1950"}, "protect-event"),
    ({"op": "add_note", "type": "Research", "text": "x", "attach": [{"person": NORA}]}, "protect-attach"),
    ({"op": "update_person", "person": NORA, "set": {"gender": "F"}}, "protect-update"),
    ({**LINK, "person": NORA}, "protect-event")])
def test_a_protected_person_named_by_the_key_of_an_earlier_list_is_found(op, code):
    assert found(T.Protect, [{**op, "key": "k"}], tree(hI10="p-nora")) == [("k", code)]


def test_an_event_and_a_place_named_by_key_are_compared_with_what_the_event_has():
    t = tree(hE101="e-nora", hP1="pl-one")
    assert found(T.Protect, [update("key:e-nora", date="1990-05-01", place="key:pl-one")], t) == []
    assert found(T.Protect, [update("key:e-nora", date="1991")], t) == [("u", "protect-date")]


QUOTE = 'It says "she was seen at the old mill with her two brothers that very morning" in full.'


def test_a_quote_on_an_event_the_list_links_to_a_living_person_is_found():
    assert found(T.Living, [note("E41", text=QUOTE)]) == []
    assert found(T.Living, [LINK, note("E41", text=QUOTE)]) == [("n", "living-quote")]


@pytest.mark.parametrize("owner", ["I10", NORA])
@pytest.mark.parametrize("op,code", [(update("key:e-new", date="1903"), ("u", "protect-date")),
                                     (note("key:e-new"), ("n", "protect-attach"))])
def test_an_event_an_earlier_run_stored_but_did_not_link_belongs_to_who_the_list_gives_it_to(op, code, owner):
    add = {"op": "add_event", "key": "e-new", "person": owner, "type": "Residence", "date": "1950"}
    t = tree(hI10="p-nora") if owner == NORA else tree()
    h = stable_handle("e-new")
    t.handles["Event"][h] = {"handle": h, "gramps_id": "E900", "type": "Residence", "date": None}
    assert found(T.Protect, [op], t) == []
    assert found(T.Protect, [add, op], t) == [("e-new", "protect-event"), code]
