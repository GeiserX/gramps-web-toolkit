"""Print kinship labels relative to a root in a local graph or Gramps export."""
import argparse
import json
from pathlib import Path

import gwt_kinship as kinship


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _rows(path):
    data = _read(path)
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ValueError("expected a list of rows")
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(prog="gwt-kinship", description=__doc__)
    parser.add_argument("graph", type=Path)
    parser.add_argument("root")
    parser.add_argument("--gramps", action="store_true", help="convert a raw Gramps export")
    parser.add_argument("--rows", type=Path, help="data rows to group by confirmed relationship")
    parser.add_argument("--checks", type=Path, help="readings to check against the graph")
    args = parser.parse_args(argv)
    try:
        graph = _read(args.graph)
        if args.gramps:
            from gwt_kinship_gramps import to_graph
            people, families = to_graph(graph)
        else:
            people, families = graph["people"], graph["families"]
        if args.root not in people:
            parser.error("root is missing from the graph")
        labels = kinship.label_all(people, families, args.root)
        result = {"labels": labels}
        if args.rows:
            rows = _rows(args.rows)
            result["directos_confirmados"], result["colaterales_confirmados"] = kinship.root_lists(labels, rows)
        if args.checks:
            checks = _rows(args.checks)
            result["alertas"] = kinship.crosscheck(people, families, checks)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        parser.error("cannot read graph or companion file")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0
