"""Fixes from the review of the verified-update port: each test names the case that broke. Every name is invented."""
from gwt_apply.ops import validate


def test_a_missing_required_field_is_a_validation_error_not_a_crash():
    errors = validate([
        {"op": "link_event", "key": "a", "ruling": "r", "event": "E1", "person": "I1"},
        {"op": "add_tag", "key": "b", "ruling": "r", "target": {"person": "I1"}},
    ])
    assert any("link_event 'a'" in e and "role" in e for e in errors)
    assert any("add_tag 'b'" in e and "name" in e for e in errors)
