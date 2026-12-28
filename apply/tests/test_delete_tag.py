"""delete_tag: only a tag nothing carries goes, and a revert makes it again. Every name here is invented."""

from gwt_apply.ops import validate

from test_ops_new import R, fake, roundtrip, run  # noqa: F401


def _op(**over):
    return {"op": "delete_tag", "key": "d", "ruling": R, "name": "lote-demo", "expect_unreferenced": True, **over}


def _tagged(fake, on=()):
    fake.add("tags", {"handle": "tg1", "name": "lote-demo", "color": "#000000000000", "priority": 0})
    for handle in on:
        fake.store["people"][handle]["tag_list"] = ["tg1"]


def test_an_unused_tag_is_deleted_and_reverted(fake, tmp_path):  # noqa: F811
    _tagged(fake)
    roundtrip(fake, tmp_path, [_op()])


def test_a_tag_still_carried_is_kept(fake):  # noqa: F811
    _tagged(fake, on=["anna"])
    result = run(fake, [_op()])[0]
    assert result.status == "conflict", result.actions
    assert "tg1" in fake.store["tags"]


def test_remove_then_delete_in_one_list(fake, tmp_path):  # noqa: F811
    _tagged(fake, on=["anna"])
    ops = [{"op": "remove_tag", "key": "r", "ruling": R, "target": {"person": "I0001"}, "name": "lote-demo"}, _op()]
    roundtrip(fake, tmp_path, ops)


def test_without_expect_unreferenced_it_is_refused():
    assert validate([_op(expect_unreferenced=False)])
