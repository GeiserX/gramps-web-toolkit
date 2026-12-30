"""Every subcommand whose module reads `args.json` has to accept `--json` through the parser.

The OCR tests build their Namespace by hand, so a merge that dropped `--json` from a subparser
left them green while the command crashed on `args.json` the moment a lane ran it.
"""
import re
from pathlib import Path

from gwt_fetch import cli

HERE = Path(__file__).resolve().parents[1] / "gwt_fetch"


def _modules_reading_json() -> set[str]:
    """The modules that read `args.json`, by the name the dispatcher gives them."""
    reading = set()
    for path in HERE.glob("*.py"):
        body = path.read_text(encoding="utf-8")
        if re.search(r"args\.json\b", body):
            reading.add(path.stem)
    return reading


def _subcommands() -> dict:
    """The parser's subcommands, by name."""
    parser = cli.parser()
    for action in parser._actions:
        if getattr(action, "choices", None) and "ocr-screen" in action.choices:
            return action.choices
    raise AssertionError("the parser has no subcommands")


def test_every_subcommand_that_reads_json_accepts_it():
    reading = _modules_reading_json()
    assert reading, "no module reads args.json; the check would pass for the wrong reason"
    missing = []
    for name, sub in _subcommands().items():
        options = {option for action in sub._actions for option in action.option_strings}
        module = name.replace("-", "_")
        if module in reading and "--json" not in options:
            missing.append(name)
    assert missing == [], f"these read args.json but do not accept --json: {missing}"


def test_the_ocr_subcommands_accept_json():
    """The nine that a merge once left without it."""
    subs = _subcommands()
    for name in ("ocr-screen", "ocr-vote", "ocr-expect", "ocr-nouns", "ocr-formulas", "ocr-mark",
                 "ocr-years", "ocr-twice", "ocr-cost"):
        options = {option for action in subs[name]._actions for option in action.option_strings}
        assert "--json" in options, f"{name} lost --json"


def test_no_subcommand_is_registered_twice():
    """Un subcomando registrado dos veces aborta el parser, y ninguna prueba de su modulo lo ve.

    Paso al juntar dos paquetes que anadian el mismo bloque: argparse se queda con el ultimo y el
    primero desaparece sin decir nada. Se mira el fuente del parser, que es donde se ve."""
    source = (HERE / "cli.py").read_text(encoding="utf-8")
    names = re.findall(r'sub\.add_parser\("([^"]+)"', source)
    twice = sorted({name for name in names if names.count(name) > 1})
    assert not twice, f"registered twice: {', '.join(twice)}"
