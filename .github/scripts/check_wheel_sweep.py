#!/usr/bin/env python3
"""Fail when a package folder of the repo is not wired into pyproject.toml.

check_wheel.sh builds the wheel and runs every tool it installs, but it learns the tool list from
pyproject itself: a package folder missing from pyproject passes that job green without being
checked at all (this happened: a folder without its script entry, dev-mode dir and force-include
lines installed nothing and the wheel job stayed green). This sweep is the other half. A folder
qualifies when it holds gwt_*.py modules at its root, gwt-* launcher files (executable or not),
or a gwt_* subpackage one level down (a directory gwt_* with __init__.py, the layout lint uses).
Every qualifying folder must be in dev-mode-dirs, every module and subpackage must reach the
wheel (force-include, or a hatch packages entry), and every launcher must have a
[project.scripts] entry or a place in gwt_core.cli.TOOLS, or live in the exemption lists below
with the reason. An exemption is a decision: the reason is part of it, so an empty reason fails
the sweep. A launcher file without the executable bit still counts (the web flow cannot set it),
and the sweep warns about the missing bit.

Runs on the checkout alone: no wheel is built, so it fails fast and works outside CI too.

  python3 .github/scripts/check_wheel_sweep.py [repo-root]
"""
import os, re, sys

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 outside CI
    try:
        import tomli as tomllib
    except ModuleNotFoundError:
        from pip._vendor import tomli as tomllib

KINSHIP = ('helpers of the gwt-kinship repo launcher, a script without --help whose logic is not in a '
           'module; wiring it means moving that logic first, its own PR')
VUEREAD = ('the reading-montage workbench: a library without a CLI or launcher yet, exercised by its own '
           'CI step from the folder; it ships when it gets a tool entry')
EXEMPT_DIRS = {
    'spanish-poller': 'a Node tool; the pyproject header says it is not part of the Python distribution',
    'vueread': VUEREAD,
}
EXEMPT_MODULES = {
    ('kinship', 'gwt_kinship.py'): KINSHIP,
    ('kinship', 'gwt_connections.py'): KINSHIP,
    ('kinship', 'gwt_kinship_gramps.py'): KINSHIP,
    ('ledger', 'gwt_handoff_point.py'): (
        'checkout-only preview of a reviewed, exact handoff cursor; no installed entry point '
        'until a separate release decision'),
    ('ledger', 'gwt_round_reconcile.py'): (
        'checkout-only preview of counts from a private reviewed projection; no installed entry '
        'point until a separate release decision'),
}
EXEMPT_LAUNCHERS = {
    ('kinship', 'gwt-kinship'): KINSHIP,
}

LAUNCHER = re.compile(r'gwt-[a-z0-9-]+$')
MODULE = re.compile(r'gwt_.*\.py$')
SUBPKG = re.compile(r'gwt_[a-z0-9_]*$')


def tools_names(root):
    """The tool names gwt_core.cli.TOOLS multiplexes, read from its source (importing it would need
    the repo python)."""
    src = open(os.path.join(root, 'core', 'gwt_core', 'cli.py'), encoding='utf-8').read()
    return set(re.findall(r'^\s+"([a-z0-9-]+)":\s*\("', src, re.M))


def bad_exemptions():
    """Exemption entries whose reason is empty: an exemption without its reason is not a decision."""
    bad = []
    for table, name in ((EXEMPT_DIRS, 'EXEMPT_DIRS'), (EXEMPT_MODULES, 'EXEMPT_MODULES'),
                        (EXEMPT_LAUNCHERS, 'EXEMPT_LAUNCHERS')):
        for key, reason in table.items():
            if not str(reason).strip():
                bad.append('%s[%r]: exemption with an empty reason' % (name, key))
    return bad


def sweep(root):
    with open(os.path.join(root, 'pyproject.toml'), 'rb') as fh:
        pp = tomllib.load(fh)
    wheel = pp['tool']['hatch']['build']['targets']['wheel']
    dev_dirs = set(wheel.get('dev-mode-dirs', []))
    forced = set(wheel.get('force-include', {}))
    packages = set(wheel.get('packages', []))
    pkg_dirs = {p.split('/')[0] for p in packages}
    scripts = set(pp['project']['scripts'])
    tools = tools_names(root)
    gaps, warns, ok = [], [], []
    for d in sorted(os.listdir(root)):
        full = os.path.join(root, d)
        if d.startswith('.') or not os.path.isdir(full):
            continue
        files = os.listdir(full)
        mods = sorted(f for f in files if MODULE.fullmatch(f))
        launchers = sorted(f for f in files if LAUNCHER.fullmatch(f)
                           and os.path.isfile(os.path.join(full, f)))
        subpkgs = sorted(f for f in files
                         if SUBPKG.fullmatch(f) and os.path.isdir(os.path.join(full, f))
                         and os.path.isfile(os.path.join(full, f, '__init__.py')))
        if not mods and not launchers and not subpkgs:
            continue
        if d in EXEMPT_DIRS:
            ok.append('%-16s exempt: %s' % (d, EXEMPT_DIRS[d]))
            continue
        if d not in dev_dirs and d not in pkg_dirs:
            gaps.append('%s: not in dev-mode-dirs (nor a hatch packages entry)' % d)
        for m in mods:
            if d in pkg_dirs or ('%s/%s' % (d, m)) in forced or (d, m) in EXEMPT_MODULES:
                continue
            gaps.append('%s/%s: not force-included into the wheel' % (d, m))
        for l in launchers:
            if not os.access(os.path.join(full, l), os.X_OK):
                warns.append('%s/%s: launcher file without the executable bit' % (d, l))
            if l in scripts or l[len('gwt-'):] in tools or (d, l) in EXEMPT_LAUNCHERS:
                continue
            gaps.append('%s/%s: no [project.scripts] entry and not in gwt_core.cli.TOOLS' % (d, l))
        for s in subpkgs:
            if ('%s/%s' % (d, s)) in forced or ('%s/%s' % (d, s)) in packages:
                continue
            gaps.append('%s/%s: subpackage not force-included into the wheel (nor a hatch packages entry)'
                        % (d, s))
        ok.append('%-16s wired (%d modules, %d launchers, %d subpackages)'
                  % (d, len(mods), len(launchers), len(subpkgs)))
    return gaps, warns, ok


def main(argv):
    root = os.path.realpath(argv[1] if len(argv) > 1 else
                            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
    gaps = bad_exemptions()
    sweep_gaps, warns, ok = sweep(root)
    gaps += sweep_gaps
    for line in ok:
        print('ok   ' + line)
    for w in warns:
        print('WARN ' + w)
    for g in gaps:
        print('GAP  ' + g)
    if gaps:
        sys.exit('check_wheel_sweep: %d gap(s): wire the folder into pyproject.toml or exempt it with the reason' % len(gaps))
    print('ok   every package folder of the repo is wired into pyproject.toml (or exempt with a reason)')


if __name__ == '__main__':
    main(sys.argv)
