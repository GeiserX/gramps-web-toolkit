"""gwt_fr_branches on an invented tree, fed by the real gwt-leads. No real people, places or archives."""
import json
import subprocess  # skipcq: B404 - runs this repository's own gwt-leads
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_fr_branches as m  # noqa: E402

LEADS = Path(__file__).resolve().parents[2] / 'leads' / 'gwt_leads.py'
YEAR = 2026


def person(h, gid, given, surname, events, private=False):
    return {'handle': h, 'gramps_id': gid, 'private': private, 'gender': 1,
            'primary_name': {'first_name': given, 'surname_list': [{'surname': surname}]},
            'event_ref_list': [{'ref': e, 'role': 'Primary'} for e in events], 'birth_ref_index': 0,
            'death_ref_index': -1, 'family_list': [], 'parent_family_list': []}


def birth(h, y, place):
    return {'handle': h, 'gramps_id': h.upper(), 'type': 'Birth', 'place': place,
            'date': {'dateval': [0, 0, y, False], 'year': y, 'modifier': 0, 'quality': 0}}


def place(h, name, parent=None):
    return {'handle': h, 'name': {'value': name}, 'placeref_list': [{'ref': parent}] if parent else []}


def tree():
    people = [person('p1', 'I1', 'Ana', 'Ejemplo', ['e1']),        # France, 1850: état civil
              person('p2', 'I2', 'Bea', 'Ejemplo', ['e2']),        # France, 1760: parish register
              person('p3', 'I3', 'Celine', 'Modele', ['e3']),      # France, 1990: possibly living
              person('p4', 'I4', 'Dora', 'Muestra', ['e4']),       # Spain: not French
              person('p5', 'I5', 'Eva', 'Modele', ['e5'], True),   # private
              person('p6', 'I6', 'Flor', 'Modele', ['e6']),        # in the ledger
              person('p7', 'I7', 'Gala', 'Prueba', ['e7'])]        # Frankreich: France by another name
    events = [birth('e1', 1850, 'v'), birth('e2', 1760, 'v'), birth('e3', 1990, 'v'), birth('e4', 1870, 's'),
              birth('e5', 1800, 'v'), birth('e6', 1880, 'v'), birth('e7', 1805, 'k')]
    places = [place('f', 'France'), place('d', 'Département Imaginaire', 'f'), place('v', 'Villefictive', 'd'),
              place('es', 'España'), place('s', 'Villaejemplo', 'es'),
              place('fk', 'Frankreich'), place('k', 'Beispielort', 'fk')]
    return {'objects': {'people': people, 'families': [], 'events': events, 'places': places}}


@pytest.fixture
def run(tmp_path):
    dump = tmp_path / 'tree.json'
    dump.write_text(json.dumps(tree()), encoding='utf-8')
    out = subprocess.run([sys.executable, str(LEADS), str(dump), '--include-living', '--kinds', 'branch-end',  # skipcq: B603
                          '--format', 'json'], capture_output=True, text=True, check=True).stdout
    lead_rows = [json.loads(line) for line in out.splitlines() if line.strip()]
    assert {r['person'] for r in lead_rows} >= {'I1', 'I2', 'I3', 'I4', 'I6', 'I7'}, lead_rows

    def go(ledger=None):
        return m.worksheet(str(dump), lead_rows, ledger, this_year=YEAR)
    return go, tmp_path


def test_french_gaps_grouped_by_branch_with_their_register(run):
    go, _ = run
    text, held = go()
    assert '## Ejemplo (2)' in text and '## Prueba (1)' in text, text
    assert 'état civil act, about 1850; tables décennales 1843-1852' in text, text
    assert 'parish register (baptêmes, mariages, sépultures), about 1760' in text, text
    assert '| I7 |' in text, text                     # Frankreich is France: the name comes from the catalogue
    assert '| I4 |' not in text, text                 # a Spanish place is not a French branch


def test_possibly_living_and_private_are_held_even_with_include_living(run):
    go, _ = run
    text, held = go()
    assert 'I3' in held and 'Celine' not in text and '| I3 |' not in text, (held, text)
    assert '| I5 |' not in text and 'Eva' not in text, text


def test_ledger_drops_people_already_searched(run):
    go, tmp = run
    log = tmp / 'ledger.tsv'
    log.write_text('person_key\tperson_label\tsource\tquery\tdate\tresult\tevidence\tagent\tnext_date\tcontrol\n'
                   'I6\tFlor Modele\tad-example\tFlor Modele 1880\t2026-01-02\tnone\tnothing in 1873-1882\tlane\t\t\n',
                   encoding='utf-8')
    assert '| I6 |' in go()[0]
    text, _ = go(str(log))
    assert '| I6 |' not in text and 'Already in the ledger: 1.' in text, text
    row_id = m.ledger.with_ids(m.ledger.read_rows(str(log)))[0]['id']
    with log.open('a', encoding='utf-8') as f:     # a void row retracts that search: I6 is a gap again
        f.write(f'I6\tFlor Modele\tad-example\tFlor Modele 1880\t2026-01-03\tvoid\tvoids {row_id}; wrong register\tlane\t\t\n')
    assert '| I6 |' in go(str(log))[0]


def test_no_leads_is_an_empty_worksheet(tmp_path):
    dump = tmp_path / 'tree.json'
    dump.write_text(json.dumps(tree()), encoding='utf-8')
    text, held = m.worksheet(str(dump), [], this_year=YEAR)
    assert text.startswith('# French branches: 0 gaps in 0 surnames') and held == []


def test_register_boundary():
    assert m.register(1792).startswith('parish register')
    assert m.register(1793) == 'état civil act, about 1793; tables décennales 1793-1802'
    assert m.register(None).startswith('year unknown')
