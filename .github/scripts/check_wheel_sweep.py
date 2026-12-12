#!/usr/bin/env python3
"""Check the checkout for tools missing from the wheel configuration before building it."""
import os
from pathlib import Path
import re
import sys
import tomllib

EXEMPT = {
    "spanish-poller": "The browser watcher ships separately as a Node application.",
}


def sweep(root):
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    wheel = config["tool"]["hatch"]["build"]["targets"]["wheel"]
    included = set(wheel.get("packages", ())) | set(wheel.get("force-include", {}))
    scripts = config["project"]["scripts"]
    gaps = [f"{key}: exemption needs a reason" for key, reason in EXEMPT.items() if not reason.strip()]
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or folder.name.startswith(".") or folder.name in EXEMPT:
            continue
        for path in sorted(folder.iterdir()):
            name = path.name
            rel = path.relative_to(root).as_posix()
            if path.is_file() and re.fullmatch(r"gwt-[a-z0-9-]+", name):
                if name not in scripts:
                    gaps.append(f"{rel}: missing from project.scripts")
                if not os.access(path, os.X_OK):
                    print(f"WARN {rel}: launcher is not executable")
            elif name.startswith("gwt_") and ((path.is_file() and path.suffix == ".py")
                                              or (path / "__init__.py").is_file()):
                if rel not in included:
                    gaps.append(f"{rel}: missing from wheel packages or force-include")
            else:
                continue
            if folder.name not in wheel.get("dev-mode-dirs", ()):
                gaps.append(f"{folder.name}: missing from dev-mode-dirs")
    return sorted(set(gaps))


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
    problems = sweep(root)
    for problem in problems:
        print(f"GAP  {problem}")
    sys.exit(bool(problems))
