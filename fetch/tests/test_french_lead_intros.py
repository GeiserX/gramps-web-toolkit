"""Invented cases for the small French subset of the upstream locale move."""
import itertools
import re
import subprocess
import sys
from pathlib import Path

import pytest

from gwt_fetch import leads


OLD_PRINCIPAL = re.compile(r"(?:mariage|bapt[eê]me|bapt[iê]s?e|enterrement|inhumation)\s+de\s*$", re.I)
OLD_FRIENDS = re.compile(r"(?:\s*,\s*|\s+)(amis\s+de\s+l['’][eé]pou(?:x|se)\b)", re.I)


def token(match):
    return (match.span(), match.groups()) if match else None


def test_french_intro_matches_equal_the_old_grammar():
    principal, friends = leads._french_intro_patterns()
    introductions = ('mariage', 'baptême', 'bapteme', 'baptise', 'baptie', 'baptêse', 'baptêe',
                     'baptese', 'baptee', 'baptiser', 'enterrement', 'inhumation')
    for name, space, suffix in itertools.product(introductions, (' ', '  ', '\t', '\n', '-', ''), ('', ' ', ' nom')):
        for intro in (name, name.upper()):
            text = f'Acte de {intro}{space}de{suffix}'
            assert token(principal.search(text)) == token(OLD_PRINCIPAL.search(text)), text
    for start, space, apostrophe, ending in itertools.product(
            (' ', ',', ', ', '\n', ';', ''), (' ', '  ', '\t', '\n', '-', ''), ("'", '’'),
            ('epoux', 'époux', 'epouse', 'épouse', 'épouses', 'epou')):
        for text in (f'{start}amis{space}de{space}l{apostrophe}{ending}',
                     f'{start}AMIS{space}DE{space}L{apostrophe}{ending.upper()}'):
            assert token(friends.match(text)) == token(OLD_FRIENDS.match(text)), text


def test_patterns_are_read_from_the_french_locale_and_escape_literals(monkeypatch):
    leads._french_intro_patterns.cache_clear()
    monkeypatch.setattr(leads, '_load_french_leads', lambda: {'principal': ['a+b de'], 'friends': ["amis+ de l'epoux"]})
    try:
        p, f = leads._french_intro_patterns()
        assert p.search('a+b de') and not p.search('aab de')
        assert f.match(' amis+ de l’epoux') and not f.match(' amiss de l’epoux')
        assert not p.search('mariage de')
    finally:
        leads._french_intro_patterns.cache_clear()


@pytest.mark.parametrize('invalid', [None, [], '', [''], [3]])
def test_an_invalid_french_pattern_list_is_not_compiled(invalid):
    with pytest.raises(ValueError, match=r'leads\.principal'):
        leads._literal_alternatives({'principal': invalid}, 'principal')


def test_unrelated_fetch_command_does_not_build_lead_patterns():
    root = Path(__file__).resolve().parents[2]
    command = [sys.executable, str(root / 'fetch' / 'gwt-fetch'), '--help']
    result = subprocess.run(command, cwd=root, capture_output=True, text=True)
    assert result.returncode == 0 and 'leads' in result.stdout
