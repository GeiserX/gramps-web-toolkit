from copy import deepcopy
import json
import pytest
import gwt_marginal_refs as M

ORIGIN = dict(document_type='original_register', evidence_kind='transcription', transmission=None)
DAY_TEXT = 'Nota marginal: véase partida de matrimonio, 12/05/1800, en Villa Azul, acta 8'
YEAR_TEXT = 'Al margen: remite a matrimonio 1801, en Villa Roja'


def note(n, literal, kind='transcribed_note', calendar='gregorian'):
    return dict(origin=dict(ORIGIN, locator_literal=f'Libro Inventado, margen f. {n}'), note_kind=kind,
                literal=literal, calendar=calendar, host_date='1799-02-03')


def checked(n, literal, cited=False):
    return dict(origin_locator=note(n, literal)['origin']['locator_literal'], pointer_literal=literal,
                act_kind='marriage', locator_kind='act',
                locator=dict(custodian='Archivo Inventado', series=None, unit='U-DEMO', position='asiento 8', uri=None),
                person_or_pair='PAR-DEMO' if cited else None,
                resolution=dict(locating='located', target_reading='unchecked' if cited else 'original_read',
                                reconciliation='already_cited' if cited else 'open', request='unchecked',
                                reviewed_at='2026-01-02', basis_refs=['cotejo local inventado']))


def doc(notes, reviews=()):
    return dict(schema_version=1, notes=notes, reviews=list(reviews))


def test_four_synthetic_screening_cases_preserve_literal_and_separate_states():
    notes = [note(1, 'Nota marginal: no consta mención de matrimonio'),
             note(2, DAY_TEXT, kind='request'), note(3, DAY_TEXT), note(4, YEAR_TEXT)]
    before = deepcopy(notes)
    result, counts = M.scan(doc(notes, [checked(3, DAY_TEXT), checked(4, YEAR_TEXT, cited=True)]))
    assert notes == before
    assert counts == dict(inputs=4, not_matched=2, references=2, needs_review=0, awaiting_reply=0, no_repeat=2)
    exact, annual = result['references']
    assert exact['pointer']['literal'] == DAY_TEXT and exact['target']['date']['from'] == '1800-05-12'
    assert exact['target']['date']['to'] == '1800-05-12' and exact['target']['locator_literal'] == 'acta 8'
    assert exact['resolution']['target_reading'] == 'original_read' and exact['resolution']['reconciliation'] == 'open'
    assert annual['resolution']['reconciliation'] == 'already_cited'
    assert annual['target']['date'] == {'literal':'1801','precision':'year','calendar':'gregorian','from':'1801-01-01',
                                      'to':'1801-12-31','basis':'derived'}
    assert annual['comparison']['independence'] == 'undetermined'


def test_explicit_reference_remains_unverified_without_local_review():
    raw = note(1, DAY_TEXT)
    result, counts = M.scan(doc([raw]))
    row, = result['references']
    assert counts['needs_review'] == 1
    assert row['target']['locator_kind'] == 'none' and row['target']['locator'] is None
    assert row['target']['locator_literal'] == 'acta 8' and row['resolution']['request'] == 'unchecked'
    wrong = checked(1, DAY_TEXT.replace('1800', '1802'))
    with pytest.raises(ValueError, match='exact detected pointer'):
        M.scan(doc([raw], [wrong]))


def test_partial_month_crosses_whole_month_only_with_comparable_calendar():
    text = 'Al margen: remite a defunción 1800-02, en Villa Azul'
    given = M.pointer_from(note(1, text))['target']['date']
    assert (given['precision'], given['from'], given['to']) == ('month', '1800-02-01', '1800-02-28')
    unknown = M.pointer_from(note(2, text, calendar='unknown'))['target']['date']
    assert (unknown['precision'], unknown['from'], unknown['to']) == ('month', None, None)
    with pytest.raises(ValueError):
        M.pointer_from(note(3, text.replace('1800-02', '1800-02-29')))


def test_not_a_free_text_search_or_approval():
    for literal in ['Este asiento lleva fecha de matrimonio en 1800.',
                    'Nota marginal: se solicitó el certificado de defunción en 1800.',
                    'Nota marginal: no remite a matrimonio 1800',
                    DAY_TEXT + '; no corresponde a este contrayente']:
        assert M.pointer_from(note(1, literal)) is None


def test_cli_counts_default_is_redacted_and_explicit_rows_read_only(tmp_path, capsys):
    p = tmp_path / 'private.json'; p.write_text(json.dumps(doc([note(1, DAY_TEXT)])), encoding='utf-8')
    before = p.read_bytes(); assert M.main([str(p), '--private-local']) == 0
    got = capsys.readouterr(); assert not got.err and 'references' not in json.loads(got.out)
    assert 'Libro Inventado' not in got.out and DAY_TEXT not in got.out
    assert M.main([str(p), '--private-local', '--show-references']) == 0
    assert json.loads(capsys.readouterr().out)['references'][0]['pointer']['literal'] == DAY_TEXT
    assert p.read_bytes() == before and list(tmp_path.iterdir()) == [p]
    p.write_text('{"notes":[],"notes":[]}', encoding='utf-8')
    assert M.main([str(p), '--private-local']) == 2
    got = capsys.readouterr(); assert not got.out and 'invalid or unreadable' in got.err and str(p) not in got.err


def test_pending_request_stays_visible_in_counts():
    literal = 'Nota marginal: véase matrimonio 1800-03-14, en VILLA-FICTICIA, acta 8'
    raw = note(1, literal)
    review = dict(origin_locator=raw['origin']['locator_literal'], pointer_literal=literal,
                  act_kind='marriage', locator_kind='none', locator=None, person_or_pair=None,
                  resolution=dict(locating='candidate', target_reading='unchecked', reconciliation='unchecked',
                                  request='already_requested', reviewed_at='2026-01-02', basis_refs=['REVIEW-DEMO']))
    manifest, counts = M.scan(doc([raw], [review]))
    assert manifest['references'][0]['resolution']['target_reading'] == 'unchecked'
    assert counts['needs_review'] == 0 and counts['awaiting_reply'] == 1 and counts['no_repeat'] == 0
    review['resolution']['request'] = 'reply_recorded'
    _, counts = M.scan(doc([raw], [review]))
    assert counts['needs_review'] == 1 and counts['awaiting_reply'] == 0 and counts['no_repeat'] == 0


def test_disavowal_inside_place_is_not_a_candidate():
    for neg in ['Nota marginal: véase matrimonio 1800, en Villa Ficticia no corresponde a esta persona, acta 8',
                'Nota marginal: véase matrimonio 1800, en Villa Ficticia sin relación con esta persona, acta 8']:
        assert M.pointer_from(note(1, neg)) is None
    result, counts = M.scan(doc([note(1, neg)]))
    assert counts['not_matched'] == 1 and counts['references'] == 0


def test_julian_impossible_day_rejected_and_leap_day_kept_literal():
    with pytest.raises(ValueError, match='invalid date parts'):
        M.note_date('1701-02-29', 'julian')
    leap = M.note_date('1700-02-29', 'julian')
    assert leap['precision'] == 'day' and leap['from'] is None and leap['to'] is None


@pytest.mark.parametrize('qualification', ['(no identificado)', '[SIN respaldo]', '\u2014NUNCA comprobado', '«jamás cotejado»', '(no)'])
def test_negation_after_place_punctuation_does_not_create_a_candidate(qualification):
    literal = DAY_TEXT.replace('Villa Azul', 'Zorvalo Quirell ' + qualification)
    assert M.pointer_from(note(1, literal)) is None


@pytest.mark.parametrize('place', ['Zorvalo Quirell (sector Brineda)', 'Zorvalo Sinalmarzo', 'Zorvalo Nofarel'])
def test_neutral_parenthesis_and_negator_prefix_in_a_name_stay_literal(place):
    literal = DAY_TEXT.replace('Villa Azul', place)
    row = M.pointer_from(note(1, literal))
    assert row['target']['place_literal'] == place
    assert row['target']['locator_kind'] == 'none'
    assert row['target']['person_or_pair'] is None


def test_leading_dash_disavows_the_whole_place():
    literal = DAY_TEXT.replace('Villa Azul', '\u2014NO consta Zorvalo Quirell')
    assert M.pointer_from(note(1, literal)) is None


@pytest.mark.parametrize('place', ['Sin', 'Zorvalo-Sin', 'Zorvalo\u2011Sin', 'Sin de Quirell', 'Zorvalo-No (sector Brineda)'])
def test_place_named_like_a_negator_stays_literal(place):
    literal = DAY_TEXT.replace('Villa Azul', place)
    row = M.pointer_from(note(1, literal))
    assert row['target']['place_literal'] == place and row['target']['locator_kind'] == 'none'


@pytest.mark.parametrize('aside', ['(sin correspondencia con el asiento)', '\u2014sin nexo con la mención\u2014',
                                  '[sin certeza documental]'])
def test_context_of_editorial_negation_is_not_a_closed_wordlist(aside):
    literal = DAY_TEXT.replace('Villa Azul', 'Villa Brineda ' + aside)
    assert M.pointer_from(note(1, literal)) is None
