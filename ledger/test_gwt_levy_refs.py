from copy import deepcopy
import json
import pytest
import gwt_levy_refs as L

ORIGIN = dict(document_type='levy_file', evidence_kind='transcription', transmission=None)
FULL_TEXT = 'Según la partida de bautismo de la parroquia de Villa Azul, 12/03/1800, libro 4'
YEAR_TEXT = 'Consta en la partida de nacimiento de la parroquia de Villa Roja, 1801'


def record(n, literal, kind='transcribed_levy', calendar='gregorian'):
    return dict(origin=dict(ORIGIN, locator_literal=f'Expediente Inventado E-{n}, línea 3'), record_kind=kind,
                literal=literal, calendar=calendar, levy_date='1820-05-01')


def doc(records, reviews=()):
    return dict(schema_version=1, levy_records=records, reviews=list(reviews))


def test_levy_date_never_dates_the_birth():
    row = L.pointer_from(record(1, FULL_TEXT))
    assert row['target']['date'] == {'literal': '12/03/1800', 'precision': 'day', 'calendar': 'gregorian',
                                     'from': '1800-03-12', 'to': '1800-03-12', 'basis': 'literal'}
    assert row['target']['place_literal'] == 'Villa Azul' and row['target']['locator_literal'] == 'libro 4'
    assert row['target']['locator_kind'] == 'none' and row['target']['person_or_pair'] is None
    assert row['resolution']['locating'] == 'candidate' and row['resolution']['request'] == 'unchecked'
    assert row['comparison']['independence'] == 'undetermined'
    assert '1820' not in json.dumps(row['target'])


def test_no_citation_no_target():
    for literal in ['Nació en Villa Azul el 12 de marzo de 1800.',
                    'Se alistó en el reemplazo de 1820.',
                    'Solicitada la partida de bautismo de Villa Azul.',
                    'Según la partida de bautismo de la parroquia de Villa Ficticia no corresponde, 1800']:
        assert L.pointer_from(record(1, literal)) is None
    assert L.pointer_from(record(2, FULL_TEXT, kind='unknown')) is None


def test_year_only_keeps_full_year_and_homonymous_parish_stays_literal():
    row = L.pointer_from(record(1, YEAR_TEXT))
    assert row['target']['act_kind'] == 'birth' and row['target']['locator_kind'] == 'none'
    assert row['target']['date'] == {'literal': '1801', 'precision': 'year', 'calendar': 'gregorian',
                                     'from': '1801-01-01', 'to': '1801-12-31', 'basis': 'derived'}
    assert row['target']['place_literal'] == 'Villa Roja' and row['resolution']['locating'] == 'insufficient'
    unknown = L.pointer_from(record(2, YEAR_TEXT, calendar='unknown'))
    assert unknown['target']['date']['from'] is None and unknown['target']['date']['precision'] == 'year'
    with pytest.raises(ValueError, match='invalid date parts'):
        L.reference_date('29/02/1701', 'julian')


def test_reviewed_match_elevates_resolution_and_mismatch_fails_closed():
    raw = record(1, FULL_TEXT)
    review = dict(origin_locator=raw['origin']['locator_literal'], pointer_literal=FULL_TEXT,
                  act_kind='baptism', locator_kind='unit',
                  locator=dict(custodian='Archivo Inventado', series=None, unit='U-LEVY', position=None, uri=None),
                  person_or_pair=None,
                  resolution=dict(locating='located', target_reading='index_only', reconciliation='open',
                                  request='unchecked', reviewed_at='2026-01-02', basis_refs=['cotejo inventado']))
    result, counts = L.scan(doc([raw], [review]))
    row, = result['references']
    assert counts == dict(inputs=1, not_matched=0, references=1, needs_review=1, awaiting_reply=0, no_repeat=0)
    assert row['resolution']['locating'] == 'located' and row['target']['locator_kind'] == 'unit'
    assert row['target']['date']['from'] == '1800-03-12'  # review never rewrites the literal date
    review['pointer_literal'] = FULL_TEXT.replace('1800', '1802')
    with pytest.raises(ValueError, match='exact detected pointer'):
        L.scan(doc([raw], [review]))


def test_pending_request_stays_visible_and_cli_is_redacted_and_read_only(tmp_path, capsys):
    raw = record(1, FULL_TEXT)
    review = dict(origin_locator=raw['origin']['locator_literal'], pointer_literal=FULL_TEXT,
                  act_kind='baptism', locator_kind='none', locator=None, person_or_pair=None,
                  resolution=dict(locating='candidate', target_reading='unchecked', reconciliation='unchecked',
                                  request='already_requested', reviewed_at='2026-01-02', basis_refs=['REVIEW-DEMO']))
    _, counts = L.scan(doc([raw], [review]))
    assert counts['awaiting_reply'] == 1 and counts['no_repeat'] == 0
    review['resolution']['request'] = 'reply_recorded'
    _, counts = L.scan(doc([raw], [review]))
    assert counts['needs_review'] == 1 and counts['awaiting_reply'] == 0 and counts['no_repeat'] == 0
    p = tmp_path / 'private.json'; p.write_text(json.dumps(doc([raw])), encoding='utf-8')
    before = p.read_bytes(); assert L.main([str(p), '--private-local']) == 0
    got = capsys.readouterr(); assert not got.err and 'references' not in json.loads(got.out)
    assert 'Expediente Inventado' not in got.out and FULL_TEXT not in got.out
    assert L.main([str(p), '--private-local', '--show-references']) == 0
    assert json.loads(capsys.readouterr().out)['references'][0]['pointer']['literal'] == FULL_TEXT
    assert p.read_bytes() == before and list(tmp_path.iterdir()) == [p]
    p.write_text('{"levy_records":[],"levy_records":[]}', encoding='utf-8')
    assert L.main([str(p), '--private-local']) == 2
    got = capsys.readouterr(); assert not got.out and str(p) not in got.err


@pytest.mark.parametrize('qualification', ['(no identificado)', '[SIN respaldo]', '\u2014NUNCA comprobado', '«jamás cotejado»', '(no)'])
def test_negation_after_place_punctuation_does_not_create_a_candidate(qualification):
    literal = FULL_TEXT.replace('Villa Azul', 'Zorvalo Quirell ' + qualification)
    assert L.pointer_from(record(1, literal)) is None


@pytest.mark.parametrize('place', ['Zorvalo Quirell (sector Brineda)', 'Zorvalo Sinalmarzo', 'Zorvalo Nofarel'])
def test_neutral_parenthesis_and_negator_prefix_in_a_name_stay_literal(place):
    literal = FULL_TEXT.replace('Villa Azul', place)
    row = L.pointer_from(record(1, literal))
    assert row['target']['place_literal'] == place
    assert row['target']['locator_kind'] == 'none'
    assert row['target']['person_or_pair'] is None


def test_leading_dash_disavows_the_whole_place():
    literal = FULL_TEXT.replace('Villa Azul', '\u2014NO consta Zorvalo Quirell')
    assert L.pointer_from(record(1, literal)) is None


@pytest.mark.parametrize('place', ['Sin', 'Zorvalo-Sin', 'Zorvalo\u2011Sin', 'Sin de Quirell', 'Zorvalo-No (sector Brineda)'])
def test_place_named_like_a_negator_stays_literal(place):
    literal = FULL_TEXT.replace('Villa Azul', place)
    row = L.pointer_from(record(1, literal))
    assert row['target']['place_literal'] == place and row['target']['locator_kind'] == 'none'


@pytest.mark.parametrize('aside', ['(sin correspondencia con el asiento)', '\u2014sin nexo con la mención\u2014',
                                  '[sin certeza documental]'])
def test_context_of_editorial_negation_is_not_a_closed_wordlist(aside):
    literal = FULL_TEXT.replace('Villa Azul', 'Villa Brineda ' + aside)
    assert L.pointer_from(record(1, literal)) is None
