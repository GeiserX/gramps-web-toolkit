"""The recipes in docs/apply.md are real change lists: every op in them passes the op rules."""
import json
import re
from pathlib import Path

from gwt_apply.ops import validate

DOC = Path(__file__).resolve().parents[2] / "docs" / "apply.md"


def recipe_ops():
    text = DOC.read_text(encoding="utf-8")
    block = re.search(r"<!-- recipes:start -->\s*```jsonl\n(.*?)```\s*<!-- recipes:end -->", text, re.S)
    assert block, "the recipes block is missing from docs/apply.md"
    return [json.loads(line) for line in block.group(1).splitlines() if line.strip()]


def test_the_recipes_are_valid_change_lists():
    ops = recipe_ops()
    assert [op["op"] for op in ops] == ["update_family", "unlink_child", "link_child", "unlink_spouse"]
    assert not validate(ops), validate(ops)


def test_every_recipe_op_names_its_ruling_and_its_key():
    for op in recipe_ops():
        assert op["ruling"] and op["key"]
