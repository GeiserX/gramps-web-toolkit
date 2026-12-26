"""Check that every `gwt-...` command a docs page names exists.

A command exists when it is a script in pyproject.toml ([project.scripts]) or a wrapper file `<folder>/gwt-<name>`
in the checkout (the tools that run straight from a clone). Link anchors (`#gwt-...`), paths (`novelty/gwt-clues`)
and format tags (`gwt-apply-snapshot/1`) are not commands and are skipped. Offline, standard library only.

`example_problems` goes one step further: it checks the flags and subcommands in examples against supplied help data. A command written as its clone path (`leads/gwt-leads ...`) is the same tool and is checked the
same way. A flag after the tool belongs to the tool; a flag after a subcommand belongs to that subcommand,
except that a tool-level option may come before the subcommand. A declared alias dispatches to another
tool (`gwt-acts who ...` runs `gwt-who`), and two words can dispatch together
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

FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
SPAN = re.compile(r"`([^`]+)`")
FLAG = re.compile(r'--([A-Za-z0-9][A-Za-z0-9_-]*)')
WORD = re.compile(r'^[a-z][a-z0-9-]*$')
DISPATCH = {('gwt-acts', 'who'): 'gwt-who'}


def _examples(lines):
    """Yield inline spans and logical shell lines with their first physical line number."""
    fence = pending = ''
    for number, line in enumerate(lines, 1):
        line = line.rstrip('\r\n')
        match = FENCE.match(line)
        if not fence:
            if match:
                fence = match[1]
            else:
                for span in SPAN.finditer(line):
                    yield number, span[1]
            continue
        if match and match[1].startswith(fence) and not match[2].strip():
            fence = pending = ''
            continue
        if not pending:
            start = number
        pending += line
        if (len(pending) - len(pending.rstrip('\\'))) % 2:
            pending = pending[:-1]
            continue
        yield start, pending
        pending = ''


def _stages(line):
    """Split only at unquoted pipes, command separators (; && ||) and shell comments, before shlex removes quotes."""
    start = 0
    quote = ''
    escaped = False
    for i, char in enumerate(line):
        if escaped:
            escaped = False
        elif char == '\\' and quote != "'":
            escaped = True
        elif quote:
            if char == quote:
                quote = ''
        elif char in ("'", '"'):
            quote = char
        elif char == '#' and (i == start or line[i - 1].isspace()):
            yield line[start:i]
            return
        elif char in '|;' or (char == '&' and (i == 0 or line[i - 1] not in '<>') and line[i + 1:i + 2] != '>'):
            yield line[start:i]  # `2>&1`, `>&2` and `&>log` are redirections, not command separators
            start = i + 1
    yield line[start:]


def example_commands(docs_dir):
    """Yield (relative page, starting line, command tokens) without running any example."""
    for path in sorted(glob.glob(os.path.join(docs_dir, '**', '*.md'), recursive=True)):
        with open(path, encoding='utf-8') as fh:
            for number, line in _examples(fh):
                for stage in _stages(line):
                    lexer = shlex.shlex(stage.strip().removeprefix('$'), posix=True)
                    lexer.whitespace_split = True
                    lexer.commenters = ''  # _stages already handles unquoted shell comments
                    tokens = []
                    try:
                        tokens.extend(lexer)
                    except ValueError:
                        pass  # keep complete tokens before an unfinished quote or escape
                    if not tokens:
                        continue
                    tokens[0] = os.path.basename(tokens[0])
                    if tokens[0] == 'gwt' and len(tokens) > 1 and WORD.match(tokens[1]):
                        tokens = ['gwt-' + tokens[1]] + tokens[2:]
                    if tokens[0].startswith('gwt-'):
                        yield os.path.relpath(path, docs_dir), number, tokens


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
            dispatch = DISPATCH.get((tool, tok))
            if len(path) == 1 and dispatch in known and (dispatch,) in help_flags:
                tool = dispatch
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
