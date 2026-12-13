"""Fixes from the review of the verified-update port: each test names the case that broke. Every name is invented."""
from gwt_apply.ops import validate


def test_a_missing_required_field_is_a_validation_error_not_a_crash():
    errors = validate([
        {"op": "link_event", "key": "a", "ruling": "r", "event": "E1", "person": "I1"},
        {"op": "add_tag", "key": "b", "ruling": "r", "target": {"person": "I1"}},
    ])
    assert any("link_event 'a'" in e and "role" in e for e in errors)
    assert any("add_tag 'b'" in e and "name" in e for e in errors)



def _narrate(ops, lang="en"):
    import io
    from contextlib import redirect_stdout
    from gwt_apply import explain
    out = io.StringIO()
    with redirect_stdout(out):
        explain.run(ops, lang)
    return out.getvalue()


def test_explain_names_the_other_name_of_a_place():
    for kind in ("add_alternate_name", "remove_alternate_name"):
        out = _narrate([{"op": kind, "key": "n", "ruling": "r", "target": {"place": "P0001"},
                         "name": "Invented Hollow"}])
        assert "Invented Hollow" in out, kind
    person = _narrate([{"op": "add_alternate_name", "key": "n", "ruling": "r", "target": {"person": "I0001"},
                        "first_name": "Ilda", "surnames": [{"surname": "Quarvo"}]}])
    assert "Ilda Quarvo" in person


def test_explain_reads_a_raw_gramps_id_parent_as_that_id_even_when_a_key_has_its_text():
    ops = [{"op": "add_person", "key": "I0001", "ruling": "r", "first_name": "Nueva", "surname": "Persona"},
           {"op": "add_family", "key": "f", "ruling": "r", "father": "I0001"},
           {"op": "add_event", "key": "e", "ruling": "r", "family": "key:f", "type": "Marriage"}]
    out = _narrate(ops)
    assert "Adds an event Marriage to family I0001" in out
    assert "to family Nueva Persona" not in out


def test_free_text_that_reads_like_a_key_is_no_dependency():
    from gwt_apply.ops import _failed_needs
    note = {"op": "add_note", "key": "n", "ruling": "key:bad", "text": "key:bad", "attach": [{"person": "I0001"}]}
    assert _failed_needs(note, {"bad"}) is None
    assert _failed_needs({**note, "attach": [{"person": "key:bad"}]}, {"bad"}) == "bad"
    update = {"op": "update_event", "key": "u", "ruling": "r", "event": "E1",
              "set": {"description": "key:bad", "place": "key:gone"}}
    assert _failed_needs(update, {"bad"}) is None and _failed_needs(update, {"gone"}) == "gone"
