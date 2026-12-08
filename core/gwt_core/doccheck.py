"""Check that every `gwt-...` command a docs page names exists.

A command exists when it is a script in pyproject.toml ([project.scripts]) or a wrapper file `<folder>/gwt-<name>`
in the checkout (the tools that run straight from a clone). Link anchors (`#gwt-...`), paths (`novelty/gwt-clues`)
and format tags (`gwt-apply-snapshot/1`) are not commands and are skipped. Offline, standard library only.
"""
import glob
import os
import re

NAME = re.compile(r'(?<![\w/.#-])(gwt-[a-z0-9]+(?:-[a-z0-9]+)*)(?![\w-])(?!/\d)')


def known_commands(scripts, root):
    """The script names plus the wrapper files `<folder>/gwt-*` found under root."""
    names = set(scripts)
    for path in glob.glob(os.path.join(root, '*', 'gwt-*')):
        names.add(os.path.basename(path))
    return names


def missing_commands(docs_dir, known):
    """Return {command: ['page.md:LINE', ...]} for each gwt- name in docs_dir/*.md that is not in known."""
    out = {}
    for path in sorted(glob.glob(os.path.join(docs_dir, '*.md'))):
        with open(path, encoding='utf-8') as fh:
            for number, line in enumerate(fh, 1):
                for match in NAME.finditer(line):
                    if match.group(1) not in known:
                        out.setdefault(match.group(1), []).append('%s:%d' % (os.path.basename(path), number))
    return out
