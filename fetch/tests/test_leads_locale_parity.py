"""Differential parity and regression tests for gwt_fetch.leads locale tables (#307).

Compares every regex built from core/gwt_core/locales/fr.toml against main's
original literal patterns on a generated corpus with whitespace, accent, case,
apostrophe and neighbour variants, plus regression tests for findings 1, 2 and 4.
"""
from __future__ import annotations

import copy
import re
import unicodedata
import unittest
from unittest import mock

from gwt_fetch import leads
from gwt_core.rules import load_locale

# --- Main's original literal patterns (commit a4ca2d8) -----------------------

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
    r"ou|soit)(?!\w)|\?",
    re.I,
)
MAIN_GAP_BETWEEN_NAMES = re.compile(r"\s*(?:,\s*)?(?:et\s+(?:de\s+)?)?")

WHITESPACE_VARIANTS = (" ", "  ", "\t", "\n", "-", "")


def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _matches(rx: re.Pattern, text: str):
    return [(m.span(), m.group(), m.groups(), m.groupdict()) for m in rx.finditer(text)]


def _build_corpus() -> list[str]:
    table = load_locale("fr")["leads"]
    lines: list[str] = []
    # Every phrase in every [leads] key, with accent, case, apostrophe, whitespace and neighbour variants.
    for key, phrases in table.items():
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
    for sep in ("", " ", ",", ", ", " et ", " et de ", "  et\tde\n", ", et de ", " ou ", " et  de "):
        lines.append(sep)
    return lines


def _act(body: str) -> str:
    return f"ref: 6NUM8/001\ndate: 1790-01-01\n{body}\n"


class LeadsLocaleParityTest(unittest.TestCase):
    def test_all_regexes_match_main_literals_on_generated_corpus(self):
        corpus = _build_corpus()
        self.assertGreater(len(corpus), 2000)
        pairs = (
            ("NAME", MAIN_NAME, leads.NAME),
            ("MARKER", MAIN_MARKER, leads.MARKER),
            ("PRINCIPAL", MAIN_PRINCIPAL, leads.PRINCIPAL),
            ("FRIENDS", MAIN_FRIENDS, leads.FRIENDS),
            ("DOUBT", MAIN_DOUBT, leads.DOUBT),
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


if __name__ == "__main__":
    unittest.main()
