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
    assert m.register(1793, 1) == 'parish register (baptêmes, mariages, sépultures), before 1793'
    assert m.register(1850, 1).startswith('year unknown')
    assert m.register(1792, 8) == 'parish register (baptêmes, mariages, sépultures), to 1792'
    assert m.register(1793, 8).startswith('year unknown')
    assert m.register(1792, 2).startswith('year unknown')
    assert m.register(1850, 4).startswith('year unknown')
    assert m.register(1850, 3) == 'état civil act, about 1850; tables décennales 1843-1852'


def test_private_birth_year_is_not_exposed_in_worksheet(tmp_path):
    p = person('p1', 'I1', 'Ana', 'Ejemplo', ['e1', 'e2'])
    p['death_ref_index'] = 1
    ev_birth = {**birth('e1', 1850, 'v'), 'private': True}
    ev_death = {'handle': 'e2', 'gramps_id': 'E2', 'type': 'Death', 'place': 'v',
                'date': {'dateval': [0, 0, 1920, False], 'year': 1920, 'modifier': 0, 'quality': 0}}
    places = [place('f', 'France'), place('v', 'Villefictive', 'f')]
    dump = tmp_path / 'tree.json'
    dump.write_text(json.dumps({'objects': {'people': [p], 'families': [], 'events': [ev_birth, ev_death], 'places': places}}),
                    encoding='utf-8')
    lead_rows = [{'person': 'I1', 'priority': 10, 'gap': 'branch-end', 'what': 'parents'}]
    text, held = m.worksheet(str(dump), lead_rows, this_year=YEAR)
    assert held == []
    assert '| I1 |' in text and '1850' not in text and '1843-1852' not in text, text
    assert 'year unknown: start with the tables décennales of the commune' in text, text


def test_before_1793_date_preserves_modifier_in_worksheet(tmp_path):
    p = person('p1', 'I1', 'Ana', 'Ejemplo', ['e1'])
    ev_birth = {'handle': 'e1', 'gramps_id': 'E1', 'type': 'Birth', 'place': 'v',
                'date': {'dateval': [0, 0, 1793, False], 'year': 1793, 'modifier': 1, 'quality': 0}}
    places = [place('f', 'France'), place('v', 'Villefictive', 'f')]
    dump = tmp_path / 'tree.json'
    dump.write_text(json.dumps({'objects': {'people': [p], 'families': [], 'events': [ev_birth], 'places': places}}),
                    encoding='utf-8')
    lead_rows = [{'person': 'I1', 'priority': 10, 'gap': 'branch-end', 'what': 'parents'}]
    text, _ = m.worksheet(str(dump), lead_rows, this_year=YEAR)
    assert 'parish register (baptêmes, mariages, sépultures), before 1793' in text, text
    assert '1793-1802' not in text, text


def test_private_primary_name_or_surname_is_held_back(tmp_path):
    p_name = person('p1', 'I1', 'Hilda', 'Secreto', ['e1'])
    p_name['primary_name']['private'] = True
    p_surn = person('p2', 'I2', 'Ines', 'Oculto', ['e2'])
    p_surn['primary_name']['surname_list'][0]['private'] = True
    p_pub = person('p3', 'I3', 'Ana', 'Ejemplo', ['e3'])
    events = [birth('e1', 1850, 'v'), birth('e2', 1851, 'v'), birth('e3', 1852, 'v')]
    places = [place('f', 'France'), place('v', 'Villefictive', 'f')]
    dump = tmp_path / 'tree.json'
    dump.write_text(json.dumps({'objects': {'people': [p_name, p_surn, p_pub], 'families': [], 'events': events, 'places': places}}),
                    encoding='utf-8')
    lead_rows = [{'person': gid, 'priority': 10, 'gap': 'branch-end', 'what': 'parents'} for gid in ('I1', 'I2', 'I3')]
    text, held = m.worksheet(str(dump), lead_rows, this_year=YEAR)
    assert held == ['I1', 'I2'], held
    assert 'Secreto' not in text and 'Oculto' not in text and '| I1 |' not in text and '| I2 |' not in text, text
    assert '| I3 |' in text, text


def test_private_event_ref_is_excluded_from_place_fallback(tmp_path):
    p_priv_ref = person('p1', 'I1', 'Ana', 'Privref', ['e1', 'e2'])
    p_priv_ref['event_ref_list'][1]['private'] = True
    p_pub_ref = person('p2', 'I2', 'Bea', 'Pubref', ['e3', 'e4'])
    events = [
        birth('e1', 1850, ''),
        {'handle': 'e2', 'gramps_id': 'E2', 'type': 'Residence', 'place': 'v'},
        birth('e3', 1850, ''),
        {'handle': 'e4', 'gramps_id': 'E4', 'type': 'Residence', 'place': 'v'},
    ]
    places = [place('f', 'France'), place('v', 'Villefictive', 'f')]
    dump = tmp_path / 'tree.json'
    dump.write_text(json.dumps({'objects': {'people': [p_priv_ref, p_pub_ref], 'families': [], 'events': events, 'places': places}}),
                    encoding='utf-8')
    lead_rows = [{'person': 'I1', 'priority': 10, 'gap': 'branch-end', 'what': 'parents'},
                 {'person': 'I2', 'priority': 10, 'gap': 'branch-end', 'what': 'parents'}]
    text, _ = m.worksheet(str(dump), lead_rows, this_year=YEAR)
    assert '| I1 |' not in text and 'Privref' not in text, text
    assert '| I2 |' in text and 'Villefictive' in text, text


def test_missing_explicit_ledger_exits_2(tmp_path, capsys):
    dump = tmp_path / 'tree.json'
    dump.write_text(json.dumps(tree()), encoding='utf-8')
    leads_file = tmp_path / 'leads.jsonl'
    leads_file.write_text('{"person": "I1", "priority": 10, "gap": "branch-end", "what": "parents"}\n', encoding='utf-8')
    assert m.main([str(dump), str(leads_file)]) == 0
    capsys.readouterr()
    code = m.main([str(dump), str(leads_file), '--ledger', str(tmp_path / 'does-not-exist.tsv')])
    assert code == 2
    assert 'ledger file not found' in capsys.readouterr().err


def test_non_object_jsonl_line_exits_2_with_line_number(tmp_path, capsys):
    dump = tmp_path / 'tree.json'
    dump.write_text(json.dumps(tree()), encoding='utf-8')
    leads_file = tmp_path / 'leads.jsonl'
    leads_file.write_text('\nnull\n', encoding='utf-8')
    code = m.main([str(dump), str(leads_file)])
    assert code == 2
    err = capsys.readouterr().err
    assert ':2:' in err and 'JSON object' in err, err
