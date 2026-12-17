from copy import deepcopy
import json

import pytest

import gwt_reconstructed_refs as C
import gwt_reference_contract as R


REBUILT = dict(document_type='reconstructed_register', locator_literal='REC-EJEMPLO f. 4',
               evidence_kind='reconstruction', transmission='DEMO-REC')
DERIVED = dict(document_type='transcription', locator_literal='COPIA-EJEMPLO f. 6',
               evidence_kind='transcription', transmission='DEMO-REC')
ORIGINAL = dict(document_type='register', locator_literal='VOL-EJEMPLO f. 7',
                evidence_kind='original_image', transmission='DEMO-ORIGINAL')


def review(kind='separate_original_chain'):
    return dict(kind=kind, reviewed_at='2026-01-02', origin_basis_ref='COTEJO-EJEMPLO A',
                counterpart_basis_ref='COTEJO-EJEMPLO B')


def pair(witness=ORIGINAL, checked=None):
    return dict(origin=REBUILT.copy(), counterpart=witness.copy(), literal=None, note='Nota privada de ejemplo',
                review=checked)


def doc(*pairs):
    return dict(schema_version=1, pairs=list(pairs))


def test_two_copies_of_one_transcription_do_not_make_an_independent_witness():
    p = doc(pair(DERIVED, review('shared_transmission')),
            pair(dict(DERIVED, locator_literal='OTRA-COPIA-EJEMPLO f. 6'), review('shared_transmission')))
    inputs = deepcopy(p)
    output, counts = C.scan(p)
    assert counts == dict(reconstructions=1, pairs=2, same_transmission=2, independent=0, undetermined=0,
                          reconstruction_chains_with_independent_counterpart=0)
    assert [x['target']['locator_literal'] for x in output['references']] == ['COPIA-EJEMPLO f. 6', 'OTRA-COPIA-EJEMPLO f. 6']
    for row in output['references']:
        assert row['comparison']['counterpart_origin']['transmission'] == 'DEMO-REC'
        assert row['comparison']['reviewed_at'] == '2026-01-02' and len(row['comparison']['basis_refs']) == 2
        assert row['pointer'] == dict(relation='reconstruction_to_counterpart', literal=None, reading='ambiguous',
                                      note='Nota privada de ejemplo')
        assert row['resolution']['target_reading'] == 'unchecked' and row['target']['person_or_pair'] is None
    assert p == inputs


@pytest.mark.parametrize('counterpart,checked', [(ORIGINAL, None),
    (dict(ORIGINAL, transmission='demo-rec'), review()),
    (dict(ORIGINAL, transmission=None), review()),
    (dict(ORIGINAL, evidence_kind='certified_copy'), review()),
    (ORIGINAL, dict(review(), counterpart_basis_ref='cotejo-ejemplo  a')),
    (ORIGINAL, review('shared_transmission'))])
def test_difference_of_name_medium_or_chain_without_bases_does_not_count(counterpart, checked):
    manifest, counts = C.scan(doc(pair(counterpart, checked)))
    assert manifest['references'][0]['comparison']['independence'] == 'undetermined'
    assert counts['independent'] == counts['reconstruction_chains_with_independent_counterpart'] == 0


def test_dated_distinct_originals_count_origin_chain_once_without_reading_or_attribution():
    output, counts = C.scan(doc(pair(ORIGINAL, review()),
                                pair(dict(ORIGINAL, locator_literal='VOL-EJEMPLO f. 8'), review())))
    assert counts['independent'] == 2  # two comparisons, not two independent witnesses
    assert counts['reconstruction_chains_with_independent_counterpart'] == 1
    for row in output['references']:
        assert row['comparison']['independence'] == 'independent'
        assert row['comparison']['basis_refs'] == ['COTEJO-EJEMPLO A', 'COTEJO-EJEMPLO B']
        assert row['comparison']['counterpart_origin']['locator_literal'] == row['target']['locator_literal']
        assert row['target']['locator_kind'] == 'none' and row['resolution']['target_reading'] == 'unchecked'


def test_nullable_literal_and_curatorial_note_are_narrowly_scoped():
    item = C.reference_from(pair())
    assert R.validate_reference(item) == item
    invalid = deepcopy(item)
    invalid['pointer']['reading'] = 'clear'
    with pytest.raises(ValueError, match='pointer literal'):
        R.validate_reference(invalid)
    invalid = deepcopy(item)
    invalid['pointer'] = dict(relation='margin_to_act', literal=None, reading='ambiguous')
    with pytest.raises(ValueError, match='pointer literal'):
        R.validate_reference(invalid)
    invalid = deepcopy(item)
    invalid['pointer']['note'] = 'x' * 1601
    with pytest.raises(ValueError, match='curatorial note'):
        R.validate_reference(invalid)
    assert R.validate_reference(C.reference_from(dict(pair(), literal='Cotejar el registro citado', note=None)))['pointer']['literal']


def test_review_metadata_is_validated_and_attached_to_the_correct_witness():
    wrong = pair(ORIGINAL, dict(review(), reviewed_at='2026-02-30'))
    with pytest.raises(ValueError):
        C.scan(doc(wrong))
    wrong = C.reference_from(pair(ORIGINAL, review()))
    wrong['comparison']['counterpart_origin']['locator_literal'] = 'OTRO-VOL-EJEMPLO'
    with pytest.raises(ValueError, match='counterpart provenance'):
        R.validate_reference(wrong)
    wrong = C.reference_from(pair(ORIGINAL, review()))
    del wrong['comparison']['reviewed_at']
    with pytest.raises(ValueError, match='dated review'):
        R.validate_reference(wrong)
    with pytest.raises(ValueError, match='documentary chain'):
        C.scan(doc(pair(dict(ORIGINAL, transmission='DEMO ORIGINAL'), review())))


def test_repeated_pair_and_self_comparison_fail_closed():
    with pytest.raises(ValueError, match='duplicate reconstruction pair'):
        C.scan(doc(pair(), pair(dict(ORIGINAL, locator_literal='  Vol-Ejemplo   f. 7'))))
    with pytest.raises(ValueError, match='with itself'):
        C.scan(doc(pair(dict(ORIGINAL, locator_literal='rec-ejemplo    f. 4'), review())))


def test_cli_defaults_to_counts_and_exposes_no_private_errors(tmp_path, capsys):
    path = tmp_path / 'PRIVATE-EJEMPLO.json'
    path.write_text(json.dumps(doc(pair(ORIGINAL, review()))), encoding='utf-8')
    initial = path.read_bytes()
    assert C.main([str(path), '--private-local']) == 0
    got = capsys.readouterr()
    assert not got.err and 'references' not in json.loads(got.out) and 'EJEMPLO' not in got.out
    assert C.main([str(path), '--private-local', '--show-references']) == 0
    assert json.loads(capsys.readouterr().out)['references'][0]['pointer']['literal'] is None
    assert path.read_bytes() == initial and list(tmp_path.iterdir()) == [path]
    path.write_text(json.dumps(doc(pair(), dict(pair(), origin=[]))), encoding='utf-8')
    assert C.main([str(path), '--private-local', '--show-references']) == 2
    got = capsys.readouterr()
    assert not got.out and 'EJEMPLO' not in got.err


@pytest.mark.parametrize('counterpart,checked', [
    (dict(DERIVED, transmission='DEMO-DISTINCT'), review()),
    (dict(ORIGINAL, transmission='demo-rec'), review()),
    (dict(ORIGINAL, transmission=None), review()),
    (ORIGINAL, dict(review(), counterpart_basis_ref='cotejo-ejemplo  a')),
])
def test_validator_refuses_attached_provenance_contradicting_the_independent_label(counterpart, checked):
    manifest, results = C.scan(doc(pair(counterpart, checked)))
    assert results['independent'] == 0
    assert R.validate_manifest(manifest) == manifest
    forged = deepcopy(manifest)
    forged['references'][0]['comparison']['independence'] = 'independent'
    with pytest.raises(ValueError, match='does not support'):
        R.validate_manifest(forged)


def test_structured_provenance_is_required_and_follows_the_declared_chain():
    row = C.reference_from(pair(ORIGINAL, review()))
    assert R.validate_reference(row) == row
    absent = deepcopy(row)
    absent['comparison'] = dict(independence='independent', basis_refs=['COTEJO-EJEMPLO A'])
    with pytest.raises(ValueError, match='reconstruction comparison'):
        R.validate_reference(absent)
    fabricated = deepcopy(row)
    fabricated['comparison']['independence'] = 'same_transmission'
    with pytest.raises(ValueError, match='does not support'):
        R.validate_reference(fabricated)
    malformed = deepcopy(row)
    malformed['comparison']['counterpart_origin']['transmission'] = 'DEMO ORIGINAL'
    with pytest.raises(ValueError, match='documentary chain'):
        R.validate_reference(malformed)
    unbound = deepcopy(row)
    unbound['comparison']['basis_refs'] = ['COTEJO-EJEMPLO A']
    with pytest.raises(ValueError, match='does not support'):
        R.validate_reference(unbound)


def test_transcription_is_not_a_located_original_in_a_reconstruction_comparison():
    row = C.reference_from(pair(DERIVED, review('shared_transmission')))
    row['target'].update(locator_kind='act', locator=dict(custodian='Fondo de ejemplo', series=None,
                         unit='UNIDAD-DEMO', position='folio inventado', uri=None))
    row['resolution'].update(locating='located', target_reading='original_read', reviewed_at='2026-01-02',
                             basis_refs=['Revisión inventada del texto'])
    with pytest.raises(ValueError, match='reconstruction comparison cannot locate'):
        R.validate_reference(row)


@pytest.mark.parametrize('reading', ['index_only', 'copy_read', 'illegible'])
def test_provenance_alone_does_not_credit_reading_even_for_a_distinct_original(reading):
    row = C.reference_from(pair(ORIGINAL, review()))
    assert row['comparison']['independence'] == 'independent' and R.validate_reference(row) == row
    row['resolution'].update(target_reading=reading, reviewed_at='2026-01-02', basis_refs=['Nota ficticia'])
    with pytest.raises(ValueError, match='reconstruction comparison cannot credit a reading'):
        R.validate_reference(row)


def test_provenance_alone_never_attaches_a_person_or_pair():
    row = C.reference_from(pair(ORIGINAL, review()))
    row['target']['person_or_pair'] = 'PAR-FICTICIO-9'
    with pytest.raises(ValueError, match='reconstruction comparison cannot locate'):
        R.validate_reference(row)


@pytest.mark.parametrize('different', [
    {'act_kind': 'burial'}, {'place_literal': 'Zorvalo Quirell'},
    {'date': {'literal': '1799-02-19', 'precision': 'day', 'calendar': 'gregorian', 'basis': 'literal',
              'from': '1799-02-19', 'to': '1799-02-19'}},
    {'date': {'literal': '1801', 'precision': 'year', 'calendar': 'unknown', 'basis': 'literal',
              'from': None, 'to': None}},
])
def test_a_provenance_comparison_keeps_only_the_literal_register_target(different):
    row = C.reference_from(pair(ORIGINAL, review()))
    assert R.validate_reference(row) == row
    row['target'].update(different)
    with pytest.raises(ValueError, match='only the literal register target'):
        R.validate_reference(row)


def test_a_provenance_review_cannot_resolve_a_request_about_the_counterpart():
    row = C.reference_from(pair(ORIGINAL, review()))
    row['resolution'].update(request='already_requested', reviewed_at='2026-01-02', basis_refs=['Nota ficticia'])
    with pytest.raises(ValueError, match='target resolution stays pending'):
        R.validate_reference(row)
