from copy import deepcopy
import json

import pytest

import gwt_file_refs as F
import gwt_reference_contract as R


CLAUSE = ('Se acompaña copia certificada de la partida de bautismo de fecha 12/03/1800 en EXP-EJEMPLO f. 9; '
          'consta el asiento en VOL-EJEMPLO f. 7')


def record(literal=CLAUSE):
    return dict(origin=dict(document_type='marriage_file', locator_literal='EXP-EJEMPLO f. 3',
                            evidence_kind='original_image', transmission='DEMO-EXP'),
                record_kind='transcribed_file', literal=literal, calendar='gregorian', file_date='1820')


def doc(*records, reviews=()):
    return dict(schema_version=1, file_records=list(records), reviews=list(reviews))


def copy_review(raw):
    return dict(origin_locator=raw['origin']['locator_literal'], pointer_literal=raw['literal'], act_kind='baptism',
                material='certified_copy', locator_literal='EXP-EJEMPLO f. 9', locator_kind='act',
                locator=dict(custodian='Archivo Ejemplo', series=None, unit='EXP-EJEMPLO', position='f. 9', uri=None),
                person_or_pair=None, resolution=dict(R.PENDING, locating='located', target_reading='copy_read',
                                                     reviewed_at='2026-01-02', basis_refs=['COTEJO-EJEMPLO']))


def test_one_pointer_two_destinations_with_independent_states():
    raw = record()
    inputs = doc(raw, reviews=[copy_review(raw)])
    initial = deepcopy(inputs)
    manifest, counts = F.scan(inputs)
    copy, book = manifest['references']
    assert copy['pointer'] == book['pointer'] and copy['origin'] == book['origin']
    assert [copy['target']['material'], book['target']['material']] == ['certified_copy', 'register_entry']
    assert [copy['target']['locator_literal'], book['target']['locator_literal']] == ['EXP-EJEMPLO f. 9', 'VOL-EJEMPLO f. 7']
    assert copy['resolution']['target_reading'] == 'copy_read' and copy['target']['locator_kind'] == 'act'
    assert book['resolution']['target_reading'] == 'unchecked' and book['target']['locator_kind'] == 'none'
    assert book['target']['person_or_pair'] is None and book['resolution']['request'] == 'unchecked'
    assert copy['target']['date']['from'] == book['target']['date']['from'] == '1800-03-12'
    assert '1820' not in json.dumps(manifest) and counts['references'] == counts['needs_review'] == 2
    assert inputs == initial


def test_reading_a_copy_cannot_be_marked_original_and_review_must_match_destination():
    raw = record()
    review = copy_review(raw)
    review['resolution']['target_reading'] = 'original_read'
    with pytest.raises(ValueError, match='certified copy'):
        F.scan(doc(raw, reviews=[review]))
    review['resolution']['target_reading'] = 'copy_read'
    review['locator_literal'] = 'VOL-EJEMPLO f. 7'
    with pytest.raises(ValueError, match='exact destination'):
        F.scan(doc(raw, reviews=[review]))


def test_same_pointer_and_destination_is_duplicate_and_unrelated_contract_stays_strict():
    outputs = F.references_from(record())
    matching = deepcopy(outputs[0])
    matching['resolution']['locating'] = 'unreviewed'
    with pytest.raises(ValueError, match='duplicate documentary pointer'):
        R.validate_manifest(dict(schema_version=1, references=[outputs[0], matching]))
    for row in outputs:
        del row['target']['material']
        row['pointer']['relation'] = 'margin_to_act'
    with pytest.raises(ValueError, match='duplicate documentary pointer'):
        R.validate_manifest(dict(schema_version=1, references=outputs))


def test_date_of_expedition_or_file_is_not_date_of_the_act():
    raw = record('Se acompaña copia certificada de la partida de bautismo en copia expedida 02/04/1800')
    copy, = F.references_from(raw)
    assert copy['target']['date']['literal'] is None and copy['target']['date']['from'] is None
    assert '02/04/1800' in copy['target']['locator_literal']
    assert copy['target']['locator_kind'] == 'none'
    with pytest.raises(ValueError):
        F.references_from(record(CLAUSE.replace('12/03/1800', '31/02/1800')))


@pytest.mark.parametrize('literal', ['No se acompaña copia certificada de la partida de bautismo',
    'Se acompaña copia certificada de la partida de bautismo; consta el asiento en libro no identificado',
    'Dice el declarante que consta la partida de bautismo en VOL-EJEMPLO f. 7',
    'Consta la partida de bautismo en VOL-EJEMPLO f. 7 [?]',
    'Se acompaña copia certificada de la partida de bautismo en EXP-EJEMPLO; consta el asiento en exp-ejemplo'])
def test_no_inference_from_disclaimed_narrative_or_ambiguous_routes(literal):
    assert F.references_from(record(literal)) == []


def test_book_only_copy_without_locators_and_unverified_input():
    book, = F.references_from(record('Consta la partida de matrimonio en VOL-EJEMPLO f. 7'))
    assert book['target']['material'] == 'register_entry' and book['target']['act_kind'] == 'marriage'
    copy, = F.references_from(record('Se acompaña copia certificada de la partida de bautismo'))
    assert copy['resolution']['locating'] == 'insufficient' and copy['target']['locator_literal'] is None
    assert F.references_from(dict(record(), record_kind='unknown')) == []


def test_cli_private_counts_and_fail_closed(tmp_path, capsys):
    private = tmp_path / 'SECRET-EJEMPLO.json'
    private.write_text(json.dumps(doc(record())), encoding='utf-8')
    original = private.read_bytes()
    assert F.main([str(private), '--private-local']) == 0
    result = capsys.readouterr()
    assert 'references' not in json.loads(result.out) and 'EXP-EJEMPLO' not in result.out and not result.err
    assert F.main([str(private), '--private-local', '--show-references']) == 0
    assert len(json.loads(capsys.readouterr().out)['references']) == 2
    assert private.read_bytes() == original and list(tmp_path.iterdir()) == [private]
    with pytest.raises(SystemExit):
        F.main([str(private)])
    capsys.readouterr()
    private.write_text('{"file_records":[],"file_records":[]}', encoding='utf-8')
    assert F.main([str(private), '--private-local', '--show-references']) == 2
    result = capsys.readouterr()
    assert not result.out and private.name not in result.err
