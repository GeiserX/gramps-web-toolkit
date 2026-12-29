import csv, io, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pytest
import gwt_acts as A

DUMP = {"objects": {
    "people": [
        {"handle": "a", "gramps_id": "I1", "primary_name": {"first_name": "Rosa Maria", "surname_list": [{"surname": "Marlot"}]},
         "parent_family_list": [], "event_ref_list": [{"ref": "e1"}]},
        {"handle": "b", "gramps_id": "I2", "primary_name": {"first_name": "Jean", "surname_list": [{"surname": "Duval"}]},
         "parent_family_list": [], "event_ref_list": [{"ref": "e2"}]}],
    "events": [{"handle": "e1", "type": "Birth", "date": {"dateval": [9, 3, 1771, False]}, "place": "p1"},
               {"handle": "e2", "type": "Birth", "date": {"dateval": [0, 0, 1750, False]}, "place": "p1"}],
    "places": [{"handle": "p1", "name": {"value": "Saint-Test"}}], "families": []}}

BASE = dict(card="c1", type="nacimiento", given="Rosa Maria", surname="Marlot", date="9 mars 1771", date_iso="1771-03-09",
            republican="", father="", mother="", state="verificado-zoom", cote="6NUM0/000/001", ark="abc123def456",
            url="https://example.org/ark:/1/abc123def456/uuid", filiation="fille de A et de B", zoom="crop p12 full/max", portales="familysearch", original="",
            place="Saint-Test", notes="")


def card(**kw):
    return {**BASE, **kw}


def verdict(c, dump='tree'):
    return A.check([c], DUMP if dump == 'tree' else dump)[0]


def test_a_certified_card_names_the_portals_it_was_looked_for_in():
    assert A.check([card(portales='')])[0][1] == 'rejected'
    assert 'portales' in A.check([card(portales='')])[0][2]


def test_two_portals_have_to_say_whether_they_hold_one_original():
    dos = card(portales='familysearch;genae')
    assert A.check([dos])[0][1] == 'rejected'
    assert 'one original' in A.check([dos])[0][2]
    assert A.check([card(portales='familysearch;genae', original='si')])[0][1] == 'ok'
    assert A.check([card(portales='familysearch, genae', original='no')])[0][1] == 'ok'


def test_portals_are_folded_and_deduplicated_before_counting():
    assert A.check([card(portales='FamilySearch; familysearch ')])[0][1] == 'ok', 'one portal, written twice'
    assert A.check([card(portales='FamilySearch;GENAE', original='unico')])[0][1] == 'rejected', \
        'unico is a verdict about one portal only'


def test_an_original_verdict_that_is_none_of_the_three_is_rejected():
    out = A.check([card(original='quizas')])[0]
    assert out[1] == 'rejected' and 'si, no or unico' in out[2]


def test_a_card_that_is_not_certified_needs_no_portales():
    assert A.check([card(state='dudoso', portales='')])[0][1] == 'ok'


def test_a_complete_card_is_ok_without_a_tree():
    assert A.check([card()])[0] == ('c1', 'ok', '', False)


@pytest.mark.parametrize('field', ['cote', 'ark', 'url', 'filiation', 'date_iso'])
def test_a_card_missing_a_required_field_is_rejected(field):
    r = verdict(card(**{field: ''}), None)
    assert r[1] == 'rejected' and f'missing {field}' in r[2] and r[3]


def test_state_must_be_known_and_zoom_is_required_for_verificado_zoom():
    assert 'state must be' in verdict(card(state='seguro'), None)[2]
    assert 'needs a zoom' in verdict(card(zoom=''), None)[2]
    assert verdict(card(zoom='', state='dudoso'), None)[1] == 'ok'


def test_verificado_zoom_refuses_a_name_marked_doubtful():
    assert 'marked (?)' in verdict(card(surname='Vexlar(?)lot'), None)[2]
    assert verdict(card(surname='Vexlar(?)lot', state='dudoso'), None)[1] == 'ok'


def test_a_republican_date_must_give_the_card_date():
    ok = card(republican='14 germinal an XIII', date_iso='1805-04-04')
    assert verdict(ok, None)[1] == 'ok'
    bad = verdict(card(republican='14 germinal an XIII', date_iso='1805-04-05'), None)
    assert 'gives 1805-04-04' in bad[2]
    assert 'cannot read' in verdict(card(republican='14 germinal an 1.3'), None)[2]


def test_an_acte_delivre_must_be_dated_bef():
    assert 'bef' in verdict(card(notes='Acte délivré le 12 mars 1810'), None)[2]
    assert verdict(card(notes='Acte délivré le 12 mars 1810', date_iso='bef 1810-03-12'), None)[1] == 'ok'


def test_parents_of_a_card_that_is_not_verificado_zoom_are_marked_read_only():
    r = verdict(card(father='Pierre', state='dudoso'), None)
    assert 'read-only' in r[2]
    assert 'read-only' not in verdict(card(father='Pierre'), None)[2]


def test_a_person_already_in_the_tree_is_found_with_a_spelling_note():
    r = verdict(card(surname='Marllot'))
    assert r[1].startswith('already as I1') or r[1].startswith('possible duplicate (?) I1')
    assert 'spelling' in r[2] and 'marlot' in r[2]


def test_an_unknown_person_is_new():
    assert verdict(card(given='Paul', surname='Lemaire', date_iso='1700-01-01', date='1700', place='X'))[1] == 'nouveau'


def test_a_different_day_for_the_same_person_is_a_conflict_and_nothing_is_replaced():
    r = verdict(card(date_iso='1771-03-26'))
    assert r[3] and 'CONFLICT I1 Birth: the act says 1771-03-26, the tree says 1771-03-09' in r[2]
    assert DUMP['objects']['events'][0]['date']['dateval'] == [9, 3, 1771, False]


def test_the_same_day_is_no_conflict_and_a_vaguer_tree_date_holding_the_day_is_none():
    assert not verdict(card())[3]
    d = json.loads(json.dumps(DUMP))
    d['objects']['events'][0]['date']['dateval'] = [0, 3, 1771, False]
    assert not verdict(card(), d)[3]


def test_output_cells_neutralise_formulas_and_tabs():
    assert A.cell('=cmd|x\ty\nz') == "'=cmd|x y z"


def test_cli_prints_a_tsv_and_exit_codes(tmp_path, capsys):
    cards = tmp_path / 'c.tsv'
    dump = tmp_path / 'd.json'
    dump.write_text(json.dumps(DUMP))

    def write(*rows):
        buf = io.StringIO()
        w = csv.DictWriter(buf, list(BASE), delimiter='\t', lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
        cards.write_text(buf.getvalue())
    write(card(given='Paul', surname='Lemaire', date_iso='1700-01-01', place='X'))
    assert A.main(['check', str(cards), '--dump', str(dump)]) == 0
    assert capsys.readouterr().out.splitlines()[0] == 'card\tverdict\tdetail'
    write(card(cote=''))
    assert A.main(['check', str(cards)]) == 1
    write(card(date_iso='1771-03-26'))
    assert A.main(['check', str(cards), '--dump', str(dump)]) == 1
    assert A.main(['check', str(tmp_path / 'missing.tsv')]) == 2


def test_a_cote_ink_that_differs_is_reported_and_the_card_stands(tmp_path, capsys):
    cards = tmp_path / 'c.tsv'
    row = card(cote='228/45', cote_ink='228/46')
    buf = io.StringIO()
    w = csv.DictWriter(buf, list(row), delimiter='\t', lineterminator='\n')
    w.writeheader()
    w.writerow(row)
    cards.write_text(buf.getvalue())
    assert A.main(['check', str(cards)]) == 0, 'a drift is a warning, not a rejection'
    cap = capsys.readouterr()
    assert cap.out.splitlines()[1].split('\t')[1] == 'ok'
    assert cap.err.count('\n') == 1, 'one line per drifting card'
    assert 'card c1' in cap.err and '228/46' in cap.err and '228/45' in cap.err
    assert 'keeps the catalogue cote' in cap.err


def test_a_cote_ink_that_only_differs_in_case_or_spacing_is_silent():
    assert A.cote_drift(card(cote='228/45', cote_ink=' 228/45 ')) == []
    assert A.cote_drift(card(cote='6NUM0/000/001', cote_ink='6num0/000/001')) == []


def test_a_card_without_cote_ink_says_nothing(tmp_path, capsys):
    cards = tmp_path / 'c.tsv'
    row = card()
    buf = io.StringIO()
    w = csv.DictWriter(buf, list(row), delimiter='\t', lineterminator='\n')
    w.writeheader()
    w.writerow(row)
    cards.write_text(buf.getvalue())
    assert A.main(['check', str(cards)]) == 0
    assert capsys.readouterr().err == '', 'the output of a card that names no ink cote does not change'


def test_an_empty_cote_ink_is_the_same_as_none():
    assert A.cote_drift(card(cote='228/45', cote_ink='')) == []
    assert A.cote_drift(card(cote='228/45', cote_ink='   ')) == []


def test_a_rejected_card_still_reports_its_drift(tmp_path, capsys):
    cards = tmp_path / 'c.tsv'
    row = card(cote='228/45', cote_ink='228/46', ark='')
    buf = io.StringIO()
    w = csv.DictWriter(buf, list(row), delimiter='\t', lineterminator='\n')
    w.writeheader()
    w.writerow(row)
    cards.write_text(buf.getvalue())
    assert A.main(['check', str(cards)]) == 1
    cap = capsys.readouterr()
    assert 'missing ark' in cap.out and '228/46' in cap.err


def test_a_sheet_with_other_column_names_is_one_message_not_a_line_per_row(tmp_path, capsys):
    sheet = tmp_path / 'sheet.tsv'
    sheet.write_text('hijo\tpadre\tmadre\tfecha\nAna Zorvalo\tLuis Zorvalo\tEva Lenoir\t30-07-1873\n' * 1)
    assert A.main(['check', str(sheet)]) == 2
    cap = capsys.readouterr()
    assert cap.out == ''
    assert 'hijo, padre, madre, fecha' in cap.err and len(cap.err.splitlines()) == 1


def test_a_header_in_another_case_or_with_space_is_still_a_card_header(tmp_path, capsys):
    sheet = tmp_path / 'sheet.tsv'
    sheet.write_text(' Card \tType\tGIVEN\nc1\tbautismo\tAna\n')
    assert A.main(['check', str(sheet)]) == 1
    cap = capsys.readouterr()
    assert cap.err == ''
    assert cap.out.splitlines()[1].startswith('c1\trejected')


def test_a_card_sheet_with_some_columns_missing_is_still_checked_row_by_row(tmp_path, capsys):
    sheet = tmp_path / 'sheet.tsv'
    sheet.write_text('card\ttype\tgiven\nc1\tbautismo\tAna\n')
    assert A.main(['check', str(sheet)]) == 1
    assert capsys.readouterr().out.splitlines()[1].startswith('c1\trejected')


def test_an_exact_match_is_told_apart_from_a_possible_one():
    assert verdict(card())[1] == 'already as I1'
    r = verdict(card(given='Paul'))
    assert r[1] == 'possible duplicate (?) I1'


@pytest.mark.parametrize('bad', ['1771-99-99', 'anything', '1771-02-30', 'bef', 'x 1771-03-09', '17710309'])
def test_a_date_iso_that_is_not_a_date_is_rejected(bad):
    r = verdict(card(date_iso=bad), None)
    assert r[1] == 'rejected' and 'not a date' in r[2]


@pytest.mark.parametrize('ok', ['1771', '1771-03', '1771-03-09', 'bef 1810-03-12', 'aft 1771', 'abt 1771-03'])
def test_real_dates_with_or_without_a_qualifier_pass(ok):
    assert verdict(card(date_iso=ok), None)[1] == 'ok'


@pytest.mark.parametrize('field', ['given', 'surname', 'type'])
def test_given_surname_and_type_are_required(field):
    assert f'missing {field}' in verdict(card(**{field: ''}), None)[2]


def test_a_baptism_is_compared_with_a_baptism_not_with_a_birth():
    r = verdict(card(type='bautismo', date_iso='1771-03-12'))
    assert not r[3]


def test_a_bound_is_kept_and_a_tree_date_inside_it_is_no_conflict():
    assert not verdict(card(date_iso='bef 1810-03-12', date='acte delivre'))[3]
    r = verdict(card(date_iso='bef 1771-03-01', date='acte delivre'))
    assert r[3] and 'at most 1771-03-01' in r[2]


def test_a_name_and_place_without_a_year_is_not_already_in_the_tree():
    d = json.loads(json.dumps(DUMP))
    d['objects']['events'][0]['date'] = {}
    r = verdict(card(date_iso='1900-01-01'), d)
    assert r[1] == 'possible duplicate (?) I1' and 'not enough' in r[2]
    assert verdict(card())[1] == 'already as I1'


def test_a_bound_is_never_enough_to_say_it_is_already_in_the_tree():
    assert verdict(card(date_iso='bef 1771-03-09', date='acte delivre'))[1].startswith('possible duplicate (?)')


def test_a_republican_issue_date_is_compared_on_its_converted_day():
    c = card(republican='14 germinal an XIII', date='acte delivre', date_iso='bef 1805-04-04')
    assert verdict(c, None)[1] == 'ok'
    assert 'republican date gives' in verdict(card(republican='14 germinal an XIII', date_iso='bef 1805-04-05'), None)[2]


def test_a_year_off_by_a_few_is_not_already_in_the_tree():
    r = verdict(card(date_iso='1775'))
    assert r[1].startswith('possible duplicate (?)') and 'not enough' in r[2]


@pytest.mark.parametrize('extra', [{'modifier': 1}, {'calendar': 2}, {'quality': 1}, {'newyear': 1}])
def test_a_tree_date_that_is_not_exact_gregorian_is_not_compared(extra):
    d = json.loads(json.dumps(DUMP))
    d['objects']['events'][0]['date'].update(extra)
    r = verdict(card(date_iso='1771-03-01'), d)
    assert not r[3] and 'not compared I1 Birth' in r[2]


def test_a_span_in_the_tree_is_not_compared():
    d = json.loads(json.dumps(DUMP))
    d['objects']['events'][0]['date']['dateval'] = [1, 3, 1771, False, 5, 3, 1771, False]
    r = verdict(card(date_iso='1771-03-01'), d)
    assert not r[3] and 'not compared' in r[2]


@pytest.mark.parametrize('extra', [{'modifier': 1}, {'calendar': 2}, {'quality': 1}, {'newyear': 1}])
def test_a_tree_year_that_is_not_exact_never_makes_it_already_in_the_tree(extra):
    d = json.loads(json.dumps(DUMP))
    d['objects']['events'][0]['date'].update(extra)
    r = verdict(card(date_iso='1771-03-09'), d)
    assert r[1].startswith('possible duplicate (?)') and 'not enough' in r[2]


def test_only_the_first_given_name_agreeing_is_not_enough():
    r = verdict(card(given='Rosa Other'))
    assert r[1].startswith('possible duplicate (?)') and 'not enough' in r[2]


def tie_dump(order):
    d = json.loads(json.dumps(DUMP))
    o = d['objects']
    o['events'][0]['place'] = 'p2'
    o['places'].append({"handle": "p2", "name": {"value": "Other"}})
    o['people'].append({"handle": "c", "gramps_id": "I3", "primary_name": {"first_name": "Rosa Other", "surname_list": [{"surname": "de Marlot"}]},
                        "parent_family_list": [], "event_ref_list": [{"ref": "e3"}]})
    o['events'].append({"handle": "e3", "type": "Birth", "date": {"dateval": [9, 3, 1771, False]}, "place": "p1"})
    if order:
        o['people'].reverse()
    return d


@pytest.mark.parametrize('order', [False, True])
def test_every_tied_candidate_is_judged_on_its_own_whatever_the_order(order):
    r = verdict(card(), tie_dump(order))
    assert r[1].startswith('possible duplicate (?)') and 'I1' in r[1] and 'I3' in r[1]
    assert 'not enough' in r[2] and '(I3)' in r[2]


def test_a_dual_dated_tree_year_is_not_exact():
    d = json.loads(json.dumps(DUMP))
    d['objects']['events'][0]['date']['dateval'] = [9, 3, 1771, True]
    r = verdict(card(), d)
    assert r[1].startswith('possible duplicate (?)') and 'not compared' in r[2]


def test_a_matricule_card_needs_the_class_and_the_register_number():
    c = card(type='matricule', date_iso='1771-03-09')
    assert 'missing classe' in verdict(c, None)[2] and 'missing matricule_no' in verdict(c, None)[2]
    assert verdict(card(type='matricule', classe='1791', matricule_no='12'), None)[1] == 'ok'


def test_a_matricule_card_is_matched_to_the_person_and_compares_no_event():
    c = card(type='matricule', classe='1791', matricule_no='12', date_iso='1771-03-26')
    r = verdict(c)
    assert r[1] == 'already as I1' and not r[3]


def test_an_unknown_type_is_still_rejected():
    assert 'type must be one of' in verdict(card(type='cartilla'), None)[2]


@pytest.mark.parametrize('source', ['decennial-table', 'margin'])
def test_zoom_of_a_table_or_margin_cannot_verify_an_act(source):
    r = verdict(card(source_kind=source), None)
    assert r[1] == 'rejected' and 'act body' in r[2] and r[3]
    assert verdict(card(source_kind=source, state='por-confirmar-acta'), None)[1] == 'ok'


def test_unknown_source_kind_is_not_silently_treated_as_a_body():
    assert 'source_kind must be' in verdict(card(source_kind='certain'), None)[2]
    assert verdict(card(source_kind='act-body'), None)[1] == 'ok'


@pytest.mark.parametrize('prefix', ['table', 'margin'])
@pytest.mark.parametrize('value', ['1777-03-09', '1771-03-19', '1771-01-09', 'abt 1771-03-09'])
def test_conflicting_source_dates_are_reported_without_mutation(prefix, value):
    c = card(source_kind='act-body', **{prefix + '_date_iso': value})
    before = json.loads(json.dumps(c))
    r = verdict(c, None)
    assert r[3] and f'CONFLICT {prefix} date:' in r[2]
    assert '1771-03-09' in r[2] and value in r[2]
    assert c == before


@pytest.mark.parametrize('prefix', ['table', 'margin'])
def test_source_name_conflicts_preserve_both_readings(prefix):
    r = verdict(card(**{prefix + '_name': 'Rosa Elise Marlot'}), None)
    assert r[3] and 'Rosa Maria Marlot' in r[2] and 'Rosa Elise Marlot' in r[2]


def test_matching_sources_add_no_conflict_and_do_not_require_new_fields():
    assert not verdict(card(table_date_iso='1771-03-09', table_name='ROSA MARIA MARLOT'), None)[3]
    assert not verdict(card(), None)[3]


@pytest.mark.parametrize('prefix', ['table', 'margin'])
@pytest.mark.parametrize('value', ['idem', '1771-02-30', '1771-13-01'])
def test_ambiguous_or_invalid_secondary_date_is_kept_out_of_iso(prefix, value):
    assert verdict(card(**{prefix + '_date_iso': value}), None)[1] == 'rejected'


def test_source_and_tree_conflicts_are_both_returned():
    r = verdict(card(date_iso='1771-03-10', table_date_iso='1771-03-11'))
    assert r[3] and 'CONFLICT I1 Birth' in r[2] and 'CONFLICT table date' in r[2]


def test_cli_exits_one_on_source_conflict_without_dump(tmp_path, capsys):
    path = tmp_path / 'cards.tsv'
    c = card(table_date_iso='1771-03-11')
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(c), delimiter='\t')
        w.writeheader()
        w.writerow(c)
    assert A.main(['check', str(path)]) == 1
    assert 'CONFLICT table date' in capsys.readouterr().out


def write_source_card(path, **fields):
    c = card(**fields)
    with path.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(c), delimiter='\t')
        w.writeheader()
        w.writerow(c)


@pytest.mark.parametrize('fields', [{}, {'source_kind': ''}, {'source_kind': '  '}],
                         ids=['absent-column', 'empty-cell', 'whitespace-only'])
def test_cli_require_act_body_rejects_missing_kind_only_when_requested(tmp_path, capsys, fields):
    path = tmp_path / 'cards.tsv'
    write_source_card(path, **fields)
    assert A.main(['check', str(path)]) == 0
    assert capsys.readouterr().out.splitlines()[1] == 'c1\tok\t'
    assert A.main(['check', str(path), '--require-act-body']) == 1
    row = capsys.readouterr().out.splitlines()[1]
    assert row.startswith('c1\trejected\t') and 'source_kind=act-body' in row


@pytest.mark.parametrize('fields, status, detail', [
    ({'source_kind': 'act-body'}, 0, ''),
    ({'source_kind': 'act-body', 'zoom': ''}, 1, 'needs a zoom'),
    ({'source_kind': 'decennial-table'}, 1, 'not a table or margin'),
    ({'source_kind': 'margin'}, 1, 'not a table or margin'),
    ({'source_kind': 'unknown'}, 1, 'source_kind must be'),
])
def test_cli_require_act_body_preserves_source_and_zoom_checks(tmp_path, capsys, fields, status, detail):
    path = tmp_path / 'cards.tsv'
    write_source_card(path, **fields)
    assert A.main(['check', str(path), '--require-act-body']) == status
    row = capsys.readouterr().out.splitlines()[1]
    assert row.startswith('c1\trejected\t' if status else 'c1\tok\t')
    assert detail in row


@pytest.mark.parametrize('state', ['dudoso', 'por-confirmar-acta'])
@pytest.mark.parametrize('kind', ['', 'act-body'])
def test_cli_require_act_body_does_not_promote_unverified_cards(tmp_path, capsys, state, kind):
    path = tmp_path / 'cards.tsv'
    write_source_card(path, state=state, source_kind=kind, father='Orel Vardem', zoom='')
    original = path.read_bytes()
    assert A.main(['check', str(path), '--require-act-body']) == 0
    assert 'read-only: the parents are not to be written' in capsys.readouterr().out
    assert path.read_bytes() == original


@pytest.mark.parametrize('kind,role,own', [
    ({'string': 'Birth'}, {'string': 'Primary'}, True),
    ('Birth', None, True),
    ('Birth', '', True),
    ('Birth', {'string': 'Witness'}, False),
    ('Birth', 'Godparent', False),
    ('Birth', {}, False),
    ('Birth', {'string': []}, False),
    ({'string': []}, 'Primary', False),
])
def test_tree_dates_respects_typed_event_and_own_role(kind, role, own):
    dump = {'people': [{'gramps_id': 'IZ1', 'event_ref_list': [{'ref': 'ev', 'role': role}]}],
            'events': [{'handle': 'ev', 'type': kind, 'date': {'dateval': [2, 1, 1751, False]}}]}
    assert A.tree_dates(dump) == ({'IZ1': {'Birth': ['1751-01-02']}} if own else {})


def test_bad_event_references_do_not_erase_valid_own_date():
    dump = {'people': [{'gramps_id': 'IZ1', 'event_ref_list': [
        None, 'evt', {'ref': []}, {'ref': {}}, {'ref': 'evt'}, {'ref': 'blank'}]}],
        'events': [{'handle': 'evt', 'type': {'string': 'Birth'}, 'date': {'dateval': [2, 1, 1751, False]}},
                   {'handle': 'blank', 'type': {}, 'date': {'dateval': [1, 2, 1752, False]}}]}
    assert A.tree_dates(dump) == {'IZ1': {'Birth': ['1751-01-02']}}
    dump['people'][0]['event_ref_list'] = 'not a reference list'
    assert A.tree_dates(dump) == {}
