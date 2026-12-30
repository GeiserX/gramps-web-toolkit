"""gwt: every gramps-web-toolkit tool behind one command. `gwt <tool> ARGS` imports only that tool."""
import importlib
import importlib.machinery
import importlib.util
import sys
from pathlib import Path

from .version import DIST, version

TOOLS = {
    "brief": ("gwt_core.brief", "what this copy knows and what the field taught about a tool"),
    "queue-audit": ("gwt_queue_audit", "offline read-only queue consistency audit"),
    "install-doctor": ("gwt_install_doctor", "offline static packaging diagnostic"),
    "retry-after": ("gwt_retry_after", "offline Retry-After proposal, never changes live gate state"),
    "act-packet": ("gwt_act_packet", "offline evidence review, never writes to a tree"),
    "pagination-audit": ("gwt_pagination_audit", "offline evidence review, never writes to a tree"),
    "genae-act-link": ("gwt_genae_act_link", "offline evidence review, never writes to a tree"),
    "genae-page": ("gwt_genae_page", "offline read of a Genae page a person kept, never a request"),
    "transcription-review": ("gwt_transcription_review", "offline evidence review, never writes to a tree"),
  # name: (module with main(argv), one line)
    "surname-clusters": ("gwt_fetch.surname_clusters", "offline human-maintained surname suggestions, never identity evidence"),
    "apply": ("gwt_apply.cli", "apply a JSON Lines change list to a tree, dry-run until --apply"),
    "check": ("gwt_check.cli", "read-only checks of a whole tree, with a self-test"),
    "fetch": ("gwt_fetch.cli", "download archive images and text without a browser"),
    "import-excel": ("gwt_import_excel", "turn a research workbook into a gwt-apply change list"),
    "leads": ("gwt_leads", "list a tree's gaps as queue tasks"),
    "access": ("gwt_access", "offline archive coverage and ready-to-read copy checks"),
    "queue": ("gwt_queue", "a durable 'what to search next' queue"),
    "ledger": ("gwt_ledger", "a shared 'already searched' ledger"),
    "hipotesis": ("gwt_hipotesis", "hypotheses in the tree: list, load and promote them, offline"),
    "padron": ("gwt_padron", "turn a census page into concrete search leads with year windows"),
    "tablon": ("gwt_tablon", "the branch board agents read before they start: busy, read, free; merges boards sent as attachments"),
    "rank": ("gwt_rank", "order record-search results by fit to a person"),
    "gate": ("gwt_gate", "one request pace shared by every agent on a machine"),
    "fscache": ("gwt_fscache", "an on-disk cache for rate-limited genealogy APIs"),
    "rawstore": ("gwt_rawstore", "keep source images in an S3-compatible bucket"),
    "mh": ("gwt_mh_cli", "MyHeritage records through a signed-in browser (extra: mh)"),
    "film": ("gwt_film", "image numbers of a film from verified anchors"),
    "fulltext": ("gwt_fulltext", "FamilySearch full-text addresses and transcript checks"),
    "ad37": ("gwt_ad37", "Indre-et-Loire archive addresses and view numbers"),
    "ad41": ("gwt_ad41", "read one public AD41 IIIF view or save one local crop"),
    "read": ("gwt_read", "FamilySearch and PARES record search and records, slow and cached"),
    "report": ("gwt_report", "how two people are related, and what is new since the family was told"),
    "geocode": ("gwt_geocode", "coordinates for the places events use, as a gwt-apply change list"),
    "run": ("gwt_run", "backup, dry run, apply, verify and check of one list, resumable"),
    "import-dna": ("gwt_dna", "DNA match lists from a testing site into Gramps Web's DNA view"),
    "lint": ("gwt_lint.cli", "check a change list against the tree before it is applied, with self-proving rules"),
    "import-gedcom": ("gwt_gedcom.cli", "turn a GEDCOM file into a gwt-apply change list; audit, split and export one"),
    "corpus": ("gwt_corpus", "search everything already downloaded before going back to a site"),
}


def _module(name):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as e:
        if name != "gwt_mh_cli" or e.name != name:
            raise
    # an editable install or a clone: gwt-mh's code is the extensionless script itself
    path = Path(__file__).resolve().parents[2] / "myheritage" / "gwt-mh"
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _stale_line():
    """The line about a copy that is behind main, or ''. A warning never breaks the tool it warns about."""
    try:
        from .stalecopy import line
        return line()
    except Exception:
        return ''


def _warn_stale():
    """Say it on stderr when this copy is behind main, before a tool answers with what it has."""
    warning = _stale_line()
    if warning:
        print(warning, file=sys.stderr)


def run(tool, argv):
    sys.argv[0] = "gwt-" + tool
    return _module(TOOLS[tool][0]).main(argv)


def mh():
    return run("mh", sys.argv[1:])


def console_aliases():
    """Map packaged gwt-* commands to their console launchers without importing any tool."""
    from importlib.metadata import EntryPoint, PackageNotFoundError, distribution

    # In a checkout (including an editable install), prefer its declared scripts over
    # a possibly older installation on sys.path. Installed wheels use their own metadata.
    source = Path(__file__).resolve()
    if source.parents[1].name == "core" and (project := source.parents[2] / "pyproject.toml").is_file():
        import tomllib

        with project.open("rb") as stream:
            entries = (EntryPoint(name, target, "console_scripts")
                       for name, target in tomllib.load(stream)["project"]["scripts"].items())
            return _prefixed(entries)
    try:
        return _prefixed(distribution(DIST).entry_points)
    except PackageNotFoundError:
        return {}


def _prefixed(entries):
    return {entry.name[4:]: entry for entry in entries
            if entry.group == "console_scripts" and entry.name.startswith("gwt-")}


def run_console(entry, argv):
    # Call it as the installed gwt-* wrapper does. Some entry points take no argv
    # parameter, so passing a list to main() would not preserve their contract.
    original = sys.argv
    try:
        sys.argv = [entry.name, *argv]
        return entry.load()()
    finally:
        sys.argv = original


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-V", "--version"):
        print("gwt " + version())
        return 0
    if argv and argv[0] in TOOLS:
        _warn_stale()
        return run(argv[0], argv[1:])
    aliases = console_aliases()
    if argv and argv[0] in aliases:
        _warn_stale()
        return run_console(aliases[argv[0]], argv[1:])
    out = sys.stdout if not argv or argv[0] in ("-h", "--help") else sys.stderr
    if out is sys.stderr:
        print("gwt: unknown tool %r" % argv[0], file=out)
    print("usage: gwt <tool> [args...]   (gwt <tool> --help for its options)\n\ntools:", file=out)
    for name, (_, line) in TOOLS.items():
        print("  %-13s %s" % (name, line), file=out)
    for name in sorted(aliases.keys() - TOOLS.keys()):
        print("  %-13s same as %s" % (name, aliases[name].name), file=out)
    return 0 if out is sys.stdout else 2
