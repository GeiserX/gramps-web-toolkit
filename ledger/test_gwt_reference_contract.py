from copy import deepcopy
import json
import pytest

import gwt_reference_contract as R


def example():
    return dict(origin=dict(document_type='register', locator_literal='Archivo Inventado, U-1, p. 8',
                            evidence_kind='transcription', transmission=None),
                pointer=dict(relation='margin_to_act', literal='Lugar: Villa Azul; mes de marzo de 1800', reading='partial'),
                target=dict(act_kind='marriage', date={'literal': 'marzo de 1800', 'precision': 'month',
                            'calendar': 'gregorian', 'from': '1800-03-01', 'to': '1800-03-31', 'basis': 'derived'},
                            place_literal='Villa Azul', locator_literal='acta 7 (mención)', locator_kind='none',
                            locator=None, person_or_pair=None),
                resolution=deepcopy(R.PENDING), comparison=dict(independence='undetermined', basis_refs=[]))


def test_unchecked_is_not_resolved_and_literal_is_not_a_locator():
    row = example(); before = deepcopy(row)
    assert R.validate_manifest(dict(schema_version=1, references=[row]))['references'] == [before]
    assert row == before
    row['target']['locator'] = {'custodian': 'Archivo Inventado'}
    with pytest.raises(ValueError, match='locator must stay literal'):
        R.validate_reference(row)


def test_annual_interval_cannot_borrow_a_day():
    row = example(); obj = row['target']['date']
    obj.update(literal='1800', precision='year', basis='derived')
    with pytest.raises(ValueError, match='must match the literal year'):
        R.validate_reference(row)
    obj.update({'from': '1800-01-01', 'to': '1800-12-31'})
    R.validate_reference(row)
    obj['calendar'] = 'julian'
    with pytest.raises(ValueError, match='comparable gregorian'):
        R.validate_reference(row)
    obj.update({'from': None, 'to': None})
    R.validate_reference(row)


def test_reconciliation_and_request_require_dated_evidence_but_can_coexist():
    row = example(); review, target = row['resolution'], row['target']
    review.update(request='already_requested', reconciliation='already_cited')
    with pytest.raises(ValueError, match='dated evidence'):
        R.validate_reference(row)
    review.update(reviewed_at='2026-01-02', basis_refs=['Cotejo inventado'])
    with pytest.raises(ValueError, match='exact person or pair and act locator'):
        R.validate_reference(row)
    target.update(locator_kind='act', person_or_pair='PAR-FICTICIO-1',
                  locator=dict(custodian='Archivo Inventado', series=None, unit='U-2', position='p. 4 acta 7', uri=None))
    R.validate_reference(row)


def test_claimed_independence_needs_basis_even_if_two_formats():
    row = example(); row['comparison']['independence'] = 'independent'
    with pytest.raises(ValueError, match='needs evidence'):
        R.validate_reference(row)
    row['comparison'].update(independence='same_transmission', basis_refs=['Copia declara el ejemplar inventado de origen'])
    R.validate_reference(row)


def test_duplicate_rows_or_json_keys_fail_without_inventing_a_list(tmp_path):
    row = example()
    with pytest.raises(ValueError, match='duplicate documentary pointer'):
        R.validate_manifest(dict(schema_version=1, references=[row, deepcopy(row)]))
    path = tmp_path / 'manifest.json'; path.write_text('{"schema_version":1,"schema_version":2}', encoding='utf-8')
    with pytest.raises(ValueError, match='duplicate JSON member'):
        R.load_local(path)
    path.write_text(json.dumps(dict(schema_version=True, references=[row])), encoding='utf-8')
    with pytest.raises(ValueError, match='schema version'):
        R.validate_manifest(R.load_local(path))


def test_iso_literal_and_bounds_cannot_contradict():
    row = example(); obj = row['target']['date']
    obj.update(literal='1800-03-14', precision='day', basis='literal', **{'from': '1800-03-14', 'to': '1800-03-14'})
    R.validate_reference(row)
    obj.update({'from': '1799-02-03', 'to': '1799-02-03'})
    with pytest.raises(ValueError, match='must match the literal day'):
        R.validate_reference(row)


def test_iso_month_and_year_literals_pin_their_bounds():
    row = example(); obj = row['target']['date']
    obj.update(literal='1800-03')
    R.validate_reference(row)
    obj.update({'from': '1800-03-02'})
    with pytest.raises(ValueError, match='literal month'):
        R.validate_reference(row)
    obj.update(literal='1800', precision='year', **{'from': '1800-01-01', 'to': '1800-12-31'})
    R.validate_reference(row)


def test_julian_literal_day_validated_without_normalizing():
    row = example(); obj = row['target']['date']
    obj.update(literal='1700-02-29', precision='day', calendar='julian', basis='literal', **{'from': None, 'to': None})
    R.validate_reference(row)
    obj['literal'] = '1701-02-29'
    with pytest.raises(ValueError, match='impossible literal day'):
        R.validate_reference(row)


def test_prose_or_interval_literals_keep_no_credited_bounds():
    row = example(); obj = row['target']['date']
    for literal in ['año 1800', 'hacia la primavera de 1800', 'después del 14/03/1800', 'entre 1800 y 1802']:
        obj.update(literal=literal, precision='year', basis='derived', **{'from': '1800-01-01', 'to': '1800-12-31'})
        with pytest.raises(ValueError, match='unambiguous literal date grammar'):
            R.validate_reference(row)
        obj.update(**{'from': None, 'to': None})
        R.validate_reference(row)  # conserved as literal without credited bounds


def test_slash_day_literal_pins_its_bounds():
    row = example(); obj = row['target']['date']
    obj.update(literal='14/03/1800', precision='day', basis='literal', **{'from': '1800-03-14', 'to': '1800-03-14'})
    R.validate_reference(row)
    obj.update({'from': '1800-03-15', 'to': '1800-03-15'})
    with pytest.raises(ValueError, match='must match the literal day'):
        R.validate_reference(row)
    obj.update(literal='31/02/1800', **{'from': '1800-02-28', 'to': '1800-02-28'})
    with pytest.raises(ValueError):
        R.validate_reference(row)


def test_month_in_words_cannot_contradict_bounds_within_the_year():
    row = example(); obj = row['target']['date']
    obj.update(literal='14 de marzo de 1800', precision='day', basis='literal',
               **{'from': '1800-03-14', 'to': '1800-03-14'})
    R.validate_reference(row)
    obj.update(literal='marzo de 1800', precision='month', basis='derived', **{'from': '1800-04-01', 'to': '1800-04-30'})
    with pytest.raises(ValueError, match='must match the literal month'):
        R.validate_reference(row)
    obj.update(**{'from': '1800-03-01', 'to': '1800-03-31'})
    R.validate_reference(row)


@pytest.mark.parametrize('literal,precision,calendar_name', [
    ('1701-02-29', 'day', 'unknown'), ('29/02/1701', 'day', 'unknown'),
    ('29 de febrero de 1701', 'day', 'unknown'), ('1700-02-29', 'day', 'gregorian'),
    ('31/02/1800', 'day', 'julian'), ('31 de febrero de 1800', 'day', 'unknown'),
    ('1800-04-31', 'day', 'unknown'), ('32/12/1800', 'day', 'gregorian'),
    ('0 de marzo de 1800', 'day', 'gregorian'), ('01/00/1700', 'day', 'julian'),
    ('0000-02-29', 'day', 'gregorian'), ('0000-01-01', 'day', 'julian'),
    ('1 de enero de 0000', 'day', 'unknown'), ('1800-15', 'month', 'unknown'),
    ('1800-00', 'month', 'julian'), ('enero de 0000', 'month', 'gregorian'),
    ('0000-03', 'month', 'unknown'), ('0000', 'year', 'unknown'),
])
def test_impossible_exact_literal_rejected_even_without_comparable_bounds(literal, precision, calendar_name):
    row = example()
    row['target']['date'] = dict(literal=literal, precision=precision, calendar=calendar_name,
                                 basis='literal', **{'from': None, 'to': None})
    with pytest.raises(ValueError, match=r'impossible literal (day|month|year)'):
        R.validate_reference(row)


@pytest.mark.parametrize('literal,precision,calendar_name', [
    ('1700-02-29', 'day', 'unknown'), ('29/02/1700', 'day', 'julian'),
    ('29 de febrero de 1700', 'day', 'unknown'), ('1600-02-29', 'day', 'gregorian'),
    ('28/02/1701', 'day', 'unknown'), ('30 de abril de 1800', 'day', 'unknown'),
    ('1800-12', 'month', 'julian'), ('  setiembre de 1800  ', 'month', 'unknown'),
    ('1800', 'year', 'unknown'), ('hacia el 31 de febrero de 1800', 'unknown', 'unknown'),
    ('después de 31/02/1800, lectura incierta', 'unknown', 'unknown'),
])
def test_plausible_exact_and_ambiguous_literals_keep_their_original_text_without_bounds(literal, precision, calendar_name):
    row = example()
    row['target']['date'] = dict(literal=literal, precision=precision, calendar=calendar_name,
                                 basis='unknown', **{'from': None, 'to': None})
    before = deepcopy(row)
    assert R.validate_reference(row) == before and row == before


@pytest.mark.parametrize('literal,precision,lo,hi', [
    ('1 de ſeptiembre de 1800', 'day', '1800-09-01', '1800-09-01'),
    ('14 de abrİl de 1800', 'day', '1800-04-14', '1800-04-14'),
    ('dıcıembre de 1800', 'month', '1800-12-01', '1800-12-31'),
    ('ſetiembre de 1800', 'month', '1800-09-01', '1800-09-30'),
])
def test_unicode_month_spellings_outside_the_grammar_are_literal_only(literal, precision, lo, hi):
    row = example()
    date = row['target']['date']
    date.update(literal=literal, precision=precision, basis='derived', **{'from': None, 'to': None})
    before = deepcopy(row)
    assert R.validate_reference(row) == before and row == before
    date.update({'from': lo, 'to': hi})
    with pytest.raises(ValueError, match='unambiguous literal date grammar'):
        R.validate_reference(row)


@pytest.mark.parametrize('literal,precision,lo,hi', [
    ('SETIEMBRE DE 1800', 'month', '1800-09-01', '1800-09-30'),
    ('14\u00a0DE\u00a0ABRIL\u00a0DE\u00a01800', 'day', '1800-04-14', '1800-04-14'),
])
def test_known_months_allow_ascii_capitals_and_unicode_spacing(literal, precision, lo, hi):
    row = example()
    row['target']['date'].update(literal=literal, precision=precision, basis='derived', **{'from': lo, 'to': hi})
    before = deepcopy(row)
    assert R.validate_reference(row) == before and row == before
