"""Differential parity and regression tests for gwt_fetch.leads locale tables (#307).

Compares every regex built from core/gwt_core/locales/fr.toml against main's
original literal patterns on a generated corpus with whitespace, accent, case,
apostrophe and neighbour variants, plus regression tests for findings 1, 2 and 4.
"""
from __future__ import annotations

import copy
import inspect
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

from gwt_fetch import leads
from gwt_core.rules import LOCALES, load_locale

# --- Main's original literal patterns and vocabulary (commit a4ca2d8) --------

MAIN_FR_LEADS = {
    "particles": ["de", "du", "des", "d'"],
    "gap_join": ["et"],
    "gap_of": ["de"],
    "relation": ["de l'épouse", "de l'époux", "de la mariée", "de lui", "de elle"],
    "dead": ["fils de feu", "fils de feue", "fille de feu", "fille de feue"],
    "parent": ["fils de", "fille de"],
    "god": ["parrain", "marraine"],
    "witness": ["témoin", "témoins", "présent", "présents", "présence de", "amis"],
    "sibling": ["frère"],
    "grand": ["grand-père", "grand père", "grand-mère", "grand mère"],
    "spouse": ["veuf de", "veuve de"],
    "other": ["oncle", "cousin", "feu", "feue"],
    "principal": [
        "mariage de", "baptême de", "bapteme de", "baptise de", "baptie de",
        "baptêse de", "baptêe de", "enterrement de", "inhumation de",
    ],
    "friends": ["amis de l'époux", "amis de l'épouse"],
    "doubt_elided": ["n'"],
    "doubt_words": [
        "ne", "pas", "jamais", "sans", "non", "ni", "aucun", "aucune",
        "peut-être", "peut être", "peutêtre", "ou", "soit",
        "{role} présumé {name}", "{role} présumée {name}", "{role} présumés {name}",
        "{role} présumées {name}", "{role} serait {name}", "{role} seraient {name}",
    ],
    "doubt_stems": ["probabl", "vraisemblabl", "possibl", "suppos", "semble", "incertain", "douteu",
                    "sous réserve de confirmation"],
}

MAIN_WORD = r"[A-ZÀ-ÖØ-Þ][a-zA-ZÀ-ÖØ-öø-ÿ]*(?:[-'’][A-Za-zÀ-ÖØ-öø-ÿ]+)*"
MAIN_NAME = re.compile(
    rf"(?<![\w'’])(?:[=+@-])?{MAIN_WORD}(?:\s*\(\?\))?(?:[ \t]+(?:(?:de|du|des|d['’])[ \t]*)?{MAIN_WORD}(?:\s*\(\?\))?)+"
)
MAIN_RELATION = r"(?:\s+de\s+(?:l['’](?:epouse|épouse|epoux|époux)|la\s+mariee|la\s+mariée|lui|elle))?"
MAIN_MARKER = re.compile(
    r"(?<!\w)(?:(?P<dead>(?:fils|fille)\s+de\s+feu[e]?)\b|"
    r"(?P<parent>(?:fils|fille)\s+de)\b|"
    r"(?P<god>parrain|marraine)\b|"
    r"(?P<witness>t[eé]moins?|pr[eé]sents?|pr[eé]sence\s+de|amis)\b" + MAIN_RELATION + r"|"
    r"(?P<sibling>fr[eè]re)\b" + MAIN_RELATION + r"|"
    r"(?P<grand>grand[- ](?:p[eè]re|m[eè]re))\b" + MAIN_RELATION + r"|"
    r"(?P<spouse>veuf\s+de|veuve\s+de)\b|"
    r"(?P<other>oncle|cousin|feue?)\b" + MAIN_RELATION + r")",
    re.I,
)
MAIN_PRINCIPAL = re.compile(r"(?:mariage|bapt[eê]me|bapt[iê]s?e|enterrement|inhumation)\s+de\s*$", re.I)
MAIN_FRIENDS = re.compile(r"(?:\s*,\s*|\s+)(amis\s+de\s+l['’][eé]pou(?:x|se)\b)", re.I)
MAIN_DOUBT = re.compile(
    r"(?<!\w)n['’]|"
    r"(?<!\w)(?:ne|pas|jamais|sans|non|ni|aucune?|"
    r"probabl\w*|peut[- ]?[eê]tre|vraisemblabl\w*|possibl\w*|suppos\w*|semble\w*|"
    r"incertain\w*|douteu\w*|"
    r"sous\s+r[eé]serve\s+de\s+confirmation\w*|"
    r"ou|soit)(?!\w)|\?",
    re.I,
)
MAIN_ROLE_DOUBT = re.compile(rf"\s+(?:pr[eé]sum[eé]e?s?|serai(?:t|ent))\s+(?={MAIN_NAME.pattern})")
MAIN_GAP_BETWEEN_NAMES = re.compile(r"\s*(?:,\s*)?(?:et\s+(?:de\s+)?)?")

WHITESPACE_VARIANTS = (" ", "  ", "\t", "\n", "-", "")


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _matches(rx: re.Pattern, text: str):
    return [(m.span(), m.group(), m.groups(), m.groupdict()) for m in rx.finditer(text)]


def _build_corpus() -> list[str]:
    # Pin main's original vocabulary as literal data (and include loaded entries too)
    # so deleting, changing, or adding any entry in fr.toml turns the parity test red.
    loaded = load_locale("fr")["leads"]
    lines: list[str] = []
    for key in sorted(set(MAIN_FR_LEADS) | set(loaded)):
        phrases = list(dict.fromkeys(list(MAIN_FR_LEADS.get(key, ())) + list(loaded.get(key, ()))))
        for phrase in phrases:
            base_forms = {phrase, _strip_accents(phrase), phrase.upper(), phrase.title()}
            if "'" in phrase:
                base_forms.add(phrase.replace("'", "’"))
            expanded = set(base_forms)
            for form in list(base_forms):
                if " " in form or "-" in form:
                    sep = " " if " " in form else "-"
                    for ws in WHITESPACE_VARIANTS:
                        expanded.add(form.replace(sep, ws))
            for form in sorted(expanded):
                lines.append(form)
                lines.append(f"{form} ")
                lines.append(f"  {form}  ")
                lines.append(f", {form} Louis Dupont")
                lines.append(f"parrain Louis Dupont {form} son oncle")
                lines.append(f"x{form}y")
                if key in ("witness", "sibling", "grand", "other"):
                    for rel in ("de l'épouse", "de l’epoux", "de la mariée", "de  la\tmariée", "de lui", "de elle"):
                        lines.append(f"{form} {rel} Paul Beta")
                if key == "doubt_stems":
                    lines.append(f"{form}ement Paul Beta")
                    lines.append(f"{form}e Paul Beta")
                if key == "particles":
                    lines.append(f"Anne {form} Bois")
                    lines.append(f"Anne {form}Bois")
    # Explicit edge cases for principal, grand, peut-être, gap, friends, and names.
    for intro in ("mariage", "baptême", "bapteme", "baptise", "baptie", "baptêse", "baptêe",
                  "baptese", "baptee", "enterrement", "inhumation"):
        for ws in WHITESPACE_VARIANTS:
            lines.append(f"{intro}{ws}de")
            lines.append(f"{intro}{ws}de ")
            lines.append(f"Acte de {intro}{ws}de ")
    for stem in ("peut", "grand"):
        for tail in ("être", "etre", "père", "pere", "mère", "mere"):
            for ws in WHITESPACE_VARIANTS:
                lines.append(f"{stem}{ws}{tail}")
                lines.append(f"parrain Louis Dupont {stem}{ws}{tail} son oncle")
    for word in ("présumé", "presume", "présumée", "presumee", "présumés", "présumées", "Présumé", "serait", "Serait",
                 "seraient", "serai", "sera"):
        for ws in WHITESPACE_VARIANTS:
            lines.append(f"témoin{ws}{word}{ws}Louis Dupont")
            lines.append(f"témoin{ws}{word}{ws}du hameau")
    for sep in ("", " ", ",", ", ", " et ", " et de ", "  et\tde\n", ", et de ", " ou ", " et  de "):
        lines.append(sep)
    return lines


def _act(body: str) -> str:
    return f"ref: 6NUM8/001\ndate: 1790-01-01\n{body}\n"


class LeadsLocaleParityTest(unittest.TestCase):
    def test_raw_fr_leads_table_matches_main_exactly(self):
        self.assertEqual(load_locale("fr")["leads"], MAIN_FR_LEADS)
        for code in LOCALES:
            if code != "fr":
                self.assertTrue(
                    all(v == [] for v in load_locale(code)["leads"].values()),
                    code,
                )

    def test_lazy_module_discoverability_and_wildcard_import(self):
        expected = ("NAME", "RELATION", "MARKER", "PRINCIPAL", "FRIENDS", "DOUBT", "ROLE_DOUBT", "GAP_BETWEEN_NAMES")
        d = dir(leads)
        member_names = {k for k, _ in inspect.getmembers(leads)}
        self.assertTrue(hasattr(leads, "__all__"))
        ns = {}
        exec("from gwt_fetch.leads import *", ns)
        for name in expected:
            self.assertIn(name, d, name)
            self.assertIn(name, leads.__all__, name)
            self.assertIn(name, member_names, name)
            self.assertIn(name, ns, name)
        repo = Path(__file__).resolve().parents[2]
        probe = (
            "import sys\n"
            f"sys.path.insert(0, {str(repo / 'core')!r})\n"
            f"sys.path.insert(0, {str(repo / 'fetch')!r})\n"
            "import gwt_core.rules as r\n"
            "calls = []\n"
            "orig = r.load_locale\n"
            "def spy(code):\n"
            "    calls.append(code)\n"
            "    return orig(code)\n"
            "r.load_locale = spy\n"
            "from gwt_fetch import leads\n"
            "_ = dir(leads)\n"
            "_ = leads.__all__\n"
            "assert not calls, f'load_locale called at import/dir time: {calls}'\n"
        )
        res = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_all_regexes_match_main_literals_on_generated_corpus(self):
        corpus = _build_corpus()
        self.assertGreater(len(corpus), 2000)
        pairs = (
            ("NAME", MAIN_NAME, leads.NAME),
            ("MARKER", MAIN_MARKER, leads.MARKER),
            ("PRINCIPAL", MAIN_PRINCIPAL, leads.PRINCIPAL),
            ("FRIENDS", MAIN_FRIENDS, leads.FRIENDS),
            ("DOUBT", MAIN_DOUBT, leads.DOUBT),
            ("ROLE_DOUBT", MAIN_ROLE_DOUBT, leads.ROLE_DOUBT),
            ("GAP_BETWEEN_NAMES", MAIN_GAP_BETWEEN_NAMES, leads.GAP_BETWEEN_NAMES),
        )
        for name, main_rx, pr_rx in pairs:
            for line in corpus:
                self.assertEqual(
                    _matches(pr_rx, line),
                    _matches(main_rx, line),
                    f"{name} differed on {line!r}",
                )

    def test_finding_1_grand_and_peut_etre_require_single_space_or_hyphen(self):
        for body in (
            "parrain Louis Dupont peut  être son oncle.",
            "parrain Louis Dupont peut\nêtre son oncle.",
            "parrain Louis Dupont peut\têtre son oncle.",
        ):
            rows = leads.extract(_act(body))
            self.assertEqual(len(rows), 1, body)
            self.assertEqual((rows[0]["role"], rows[0]["confidence"]), ("godparent", "high"), body)

        for body in (
            "parrain Louis Dupont peut-être son oncle.",
            "parrain Louis Dupont peut être son oncle.",
            "parrain Louis Dupont peutêtre son oncle.",
        ):
            rows = leads.extract(_act(body))
            self.assertEqual(len(rows), 1, body)
            self.assertEqual((rows[0]["role"], rows[0]["confidence"]), ("other", "low"), body)

        for body in (
            "grand\tpère Louis Dupont.",
            "grand  père Louis Dupont.",
            "grand\npère Louis Dupont.",
        ):
            rows = leads.extract(_act(body))
            self.assertEqual(len(rows), 1, body)
            self.assertEqual((rows[0]["role"], rows[0]["confidence"]), ("other", "low"), body)

        for body in ("grand-père Louis Dupont.", "grand père Louis Dupont."):
            rows = leads.extract(_act(body))
            self.assertEqual(len(rows), 1, body)
            self.assertEqual((rows[0]["role"], rows[0]["confidence"]), ("grandparent", "high"), body)

    def test_finding_2_principal_keeps_main_exact_accent_set(self):
        for body in ("baptee de Anne du Bois.", "baptese de Anne du Bois."):
            rows = leads.extract(_act(body))
            self.assertEqual(len(rows), 1, body)
            self.assertEqual(
                (rows[0]["name"], rows[0]["role"], rows[0]["confidence"]),
                ("Anne du Bois", "other", "low"),
                body,
            )

        for body in (
            "baptêe de Anne du Bois.",
            "baptêse de Anne du Bois.",
            "baptise de Anne du Bois.",
            "baptie de Anne du Bois.",
            "bapteme de Anne du Bois.",
            "baptême de Anne du Bois.",
        ):
            self.assertEqual(leads.extract(_act(body)), [], body)

    def test_finding_4_empty_leads_list_raises(self):
        table = copy.deepcopy(load_locale("fr")["leads"])
        for key in table:
            broken = dict(table, **{key: []})
            with self.assertRaises(ValueError, msg=key):
                if key == "doubt_stems":
                    leads._stems(key, table=broken)
                else:
                    leads._alt(key, table=broken)

    def test_doubt_words_need_both_free_and_role_bound_entries(self):
        # an empty half would match any text, or any double space after a role
        fr = load_locale("fr")["leads"]
        for words, role_bound in ((["ne", "ou"], True), (["{role} serait {name}"], False)):
            with self.assertRaisesRegex(ValueError, "empty leads.doubt_words"):
                leads._alt("doubt_words", table=dict(fr, doubt_words=words), role_bound=role_bound)

    def test_empty_leads_list_is_lazy_for_unrelated_cli_and_raises_on_use(self):
        repo = Path(__file__).resolve().parents[2]
        patch = (
            "import copy, sys\n"
            f"sys.path.insert(0, {str(repo / 'core')!r})\n"
            f"sys.path.insert(0, {str(repo / 'fetch')!r})\n"
            "import gwt_core.rules as r\n"
            "orig = r.load_locale\n"
            "def fake(code):\n"
            "    tab = copy.deepcopy(orig(code))\n"
            "    if code == 'fr':\n"
            "        tab['leads']['sibling'] = []\n"
            "    return tab\n"
            "r.load_locale = fake\n"
            "from gwt_fetch import cli\n"
        )
        # Unrelated command works even when French leads.sibling is empty.
        res = subprocess.run(
            [sys.executable, "-c", patch + "sys.exit(cli.main(['crop', '--help']))"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        # The owning tool still raises loudly when it actually runs extract.
        with tempfile.TemporaryDirectory() as tmp:
            act_file = Path(tmp) / "acts.txt"
            act_file.write_text("ref: 6NUM8/001\ndate: 1790-01-01\n\nfrère Paul Beta\n", encoding="utf-8")
            res_use = subprocess.run(
                [sys.executable, "-c", patch + f"sys.exit(cli.main(['leads', 'extract', '--in', {str(act_file)!r}]))"],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_use.returncode, 0)
            self.assertIn("empty leads.sibling", res_use.stderr)


if __name__ == "__main__":
    unittest.main()
