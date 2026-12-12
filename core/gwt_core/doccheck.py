"""Check that every `gwt-...` command a docs page names exists.

A command exists when it is a script in pyproject.toml ([project.scripts]) or a wrapper file `<folder>/gwt-<name>`
in the checkout (the tools that run straight from a clone). Link anchors (`#gwt-...`), paths (`novelty/gwt-clues`)
and format tags (`gwt-apply-snapshot/1`) are not commands and are skipped. Offline, standard library only.

`example_problems` goes one step further: it checks the flags and subcommands in examples against supplied help data. A command written as its clone path (`leads/gwt-leads ...`) is the same tool and is checked the
same way. A flag after the tool belongs to the tool; a flag after a subcommand belongs to that subcommand,
except that a tool-level option may come before the subcommand. A word after the tool that names another
tool is a dispatch to it (`gwt-acts who ...` runs `gwt-who`), and two words can dispatch together
(`gwt-leads archives probe ...` answers only as the pair). Help comes from the caller as `help_flags`:
{(tool, *subpath): flags} and `value_flags`: {(tool, *subpath): flags that take a value}, read from the
tools' own --help, so this module never imports a tool.
"""
import glob
import shlex
import os
import re

NAME = re.compile(r'(?<![\w/.#-])(gwt-[a-z0-9]+(?:-[a-z0-9]+)*)(?![\w-])(?!/\d)')


def known_commands(scripts, root):
    """The script names plus the wrapper files `<folder>/gwt-*` found under root."""
    names = set(scripts)
    for path in glob.glob(os.path.join(root, '*', 'gwt-*')):
        if os.path.isfile(path):
            names.add(os.path.basename(path))
    return names


def missing_commands(docs_dir, known):
    """Return {command: ['page.md:LINE', ...]} for each gwt- name in docs_dir/**/*.md that is not in known."""
    out = {}
    for path in sorted(glob.glob(os.path.join(docs_dir, '**', '*.md'), recursive=True)):
        with open(path, encoding='utf-8') as fh:
            for number, line in enumerate(fh, 1):
                for match in NAME.finditer(line):
                    if match.group(1) not in known:
                        out.setdefault(match.group(1), []).append('%s:%d' % (os.path.relpath(path, docs_dir), number))
    return out

CODE = re.compile(r'```.*?```|`[^`\n]+`', re.S)
FLAG = re.compile(r'--([A-Za-z0-9][A-Za-z0-9_-]*)')
WORD = re.compile(r'^[a-z][a-z0-9-]*$')


def example_commands(docs_dir):
    """(page, line, tokens) of every example command in docs_dir/**/*.md: a line in a code span or fenced
    block that starts with `gwt-`, split into pipeline stages on `|`."""
    for path in sorted(glob.glob(os.path.join(docs_dir, '**', '*.md'), recursive=True)):
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
        for match in CODE.finditer(text):
            block = match.group(0)
            if block.startswith('```'):
                if '\n' not in block:
                    continue
                block = block.split('\n', 1)[1].rsplit('```', 1)[0]
                base = text[:match.start()].count('\n') + 2  # the fence's own line holds no command
            else:
                block = block.strip('`')
                base = text[:match.start()].count('\n') + 1
            for offset, line in enumerate(block.splitlines()):
                stripped = line.strip().lstrip('$').strip()
                first = stripped.split(' ', 1)[0].split('/')[-1]  # `leads/gwt-leads` is `gwt-leads`
                if not (first.startswith('gwt-') or first == 'gwt'):
                    continue
                try:
                    tokens = shlex.split(stripped)
                except ValueError:
                    tokens = stripped.split()
                if tokens:
                    tokens[0] = tokens[0].split('/')[-1]  # a clone path is the same tool
                if tokens and tokens[0] == 'gwt' and len(tokens) > 1 and WORD.match(tokens[1]):
                    tokens = ['gwt-' + tokens[1]] + tokens[2:]  # `gwt apply ...` is `gwt-apply ...`
                if not tokens or not tokens[0].startswith('gwt-'):
                    continue
                stage = []
                for tok in tokens:
                    if tok.startswith('#'):
                        break  # a shell comment: nothing after it is part of the command
                    if tok == '|':
                        if stage:
                            yield os.path.relpath(path, docs_dir), base + offset, stage
                        stage = []
                    else:
                        stage.append(tok)
                if stage:
                    yield os.path.relpath(path, docs_dir), base + offset, stage


def _check_stage(tokens, known, help_flags, value_flags):
    """Problems in one example command, as 'what :: command' strings. [] when it runs as written."""
    tool = tokens[0]
    if '*' in tool or '<' in tool or tool.endswith(':'):
        return []  # a placeholder (`gwt-*`, `gwt-<tool>`) or a log line (`gwt-run: ...`)
    if (tool,) not in help_flags:
        return []  # no --help data: a wrapper-only tool, or one the caller could not run
    path = [tool]
    allowed = set(help_flags[(tool,)])
    takes_value = set(value_flags.get((tool,), ()))
    consumed_sub, first_bare, blocked_from, problems = False, None, None, []
    i = 1
    while i < len(tokens):
        tok = tokens[i]
        if tok == '--':
            break  # everything after is positional
        if tok.startswith('-'):
            if tok.startswith('--'):
                flag = tok[2:].split('=', 1)[0]
                if blocked_from is None and flag != 'help' and flag not in allowed:
                    where = ' '.join(path)
                    problems.append('--%s is not an option of `%s`' % (flag, where))
                if '=' not in tok and flag in takes_value:
                    i += 2  # the next token is this flag's value, never a subcommand
                    continue
            i += 1
            continue
        if WORD.match(tok):
            if first_bare is None:
                first_bare = tok
            if tuple(path + [tok]) in help_flags:
                path.append(tok)
                allowed = set(help_flags[tuple(path)])  # after the subcommand, only its own options
                takes_value = set(value_flags.get(tuple(path), set()))
                consumed_sub = True
                i += 1
                continue
            if (i + 1 < len(tokens) and WORD.match(tokens[i + 1])
                    and tuple(path + [tok, tokens[i + 1]]) in help_flags):
                # a two-word dispatch: `gwt-leads archives probe` answers only as the pair
                path.extend([tok, tokens[i + 1]])
                allowed = set(help_flags[tuple(path)])
                takes_value = set(value_flags.get(tuple(path), set()))
                consumed_sub = True
                i += 2
                continue
            if len(path) == 1 and 'gwt-' + tok in known and ('gwt-' + tok,) in help_flags:
                tool = 'gwt-' + tok  # a dispatch: `gwt-acts who ...` runs `gwt-who`
                path = [tool]
                allowed = set(help_flags[(tool,)])
                takes_value = set(value_flags.get((tool,), ()))
                consumed_sub = True
                i += 1
                continue
            if blocked_from is None and any(len(k) > len(path) and k[:len(path)] == tuple(path) for k in help_flags):
                blocked_from = i  # a bare word that is neither a subcommand nor a dispatch:
                # nothing after it can be attributed to a known (sub)command
        i += 1
    if not consumed_sub and first_bare and any(len(k) > len(path) and k[:len(path)] == tuple(path)
                                               for k in help_flags):
        later_flag = any(t.startswith('--') for t in tokens[1:])
        if later_flag:
            problems.append('`%s` has no subcommand `%s`' % (' '.join(path), first_bare))
    return ['%s :: %s' % (p, ' '.join(tokens)) for p in problems]


def example_problems(docs_dir, known, help_flags, value_flags=None):
    """Return {page: ['LINE: problem :: command', ...]} for example commands whose subcommand or flags
    are not in the tool's own --help. `known` is known_commands(); `help_flags` and `value_flags` map
    (tool, *subpath) to the flags of that (sub)command's --help and to the ones that take a value."""
    out = {}
    for page, line, tokens in example_commands(docs_dir):
        for problem in _check_stage(tokens, known, help_flags, value_flags or {}):
            out.setdefault(page, []).append('%d: %s' % (line, problem))
    return out
