from copy import deepcopy
import json
import pytest
import gwt_notarial_refs as N

ORIGIN = dict(document_type='burial_register', evidence_kind='transcription', transmission=None)
CLAUSE = 'Testó ante el escribano don Nombre Inventado, en Villa Azul'


def record(n, literal, kind='transcribed_burial', calendar='gregorian'):
    return dict(origin=dict(ORIGIN, locator_literal=f'Libro Inventado de entierros, f. {n}v'), record_kind=kind,
                literal=literal, calendar=calendar, burial_date='1800-12-01')


def doc(records, reviews=()):
    return dict(schema_version=1, burial_records=records, reviews=list(reviews))


def test_named_notary_is_orientation_not_an_identified_protocol():
    row = N.pointer_from(record(1, CLAUSE))
    assert row['target']['act_kind'] == 'notarial_protocol' and row['pointer']['relation'] == 'burial_to_notarial_protocol'
    assert row['target']['locator_kind'] == 'none' and row['target']['locator'] is None
    assert row['target']['locator_literal'] is None  # no locator promoted from the honorific
    assert row['pointer']['literal'] == CLAUSE  # the mention stays conserved as text for review
    assert row['target']['place_literal'] is None and row['target']['person_or_pair'] is None
    assert row['target']['date'] == {'literal': None, 'precision': 'unknown', 'calendar': 'gregorian',
                                     'from': None, 'to': None, 'basis': 'unknown'}
    assert row['resolution']['locating'] == 'insufficient' and row['resolution']['request'] == 'unchecked'
    assert '1800-12-01' not in json.dumps(row['target'])  # the burial date never dates the protocol


def test_negations_and_narrative_mentions_are_not_referrals():
    for literal in ['No testó.',
                    'No testó ante escribano alguno.',
                    'Dejó bienes a sus hijos.',
                    'Testó.',
                    'Testó ante su escribano, en Villa Azul',
                    'Su testamento se menciona en otro asiento.']:
        assert N.pointer_from(record(1, literal)) is None
    assert N.pointer_from(record(2, CLAUSE, kind='unknown')) is None


def test_review_can_locate_protocol_without_attributing_identity():
    raw = record(1, CLAUSE)
    review = dict(origin_locator=raw['origin']['locator_literal'], pointer_literal=CLAUSE,
                  act_kind='notarial_protocol', locator_kind='act',
                  locator=dict(custodian='Archivo de Protocolos Inventado', series=None, unit='PROT-DEMO',
                               position='protocolo 12, f. 30', uri=None),
                  person_or_pair=None,
                  resolution=dict(locating='located', target_reading='original_read', reconciliation='open',
                                  request='unchecked', reviewed_at='2026-01-02', basis_refs=['cotejo inventado']))
    result, counts = N.scan(doc([raw], [review]))
    row, = result['references']
    assert counts == dict(inputs=1, not_matched=0, references=1, needs_review=0, awaiting_reply=0, no_repeat=1)
    assert row['resolution']['locating'] == 'located' and row['target']['person_or_pair'] is None
    assert row['target']['place_literal'] is None  # review does not promote an undelimited place
    review['pointer_literal'] = CLAUSE.replace('Villa Azul', 'Villa Roja')
    with pytest.raises(ValueError, match='exact detected pointer'):
        N.scan(doc([raw], [review]))


def test_unnamed_notary_stays_an_unattributed_clue_for_review():
    for literal in ['Testó ante el escribano', 'Testó ante el escribano no consta',
                    'Testó ante el escribano No consta', 'Testó ante el escribano de la villa']:
        row = N.pointer_from(record(1, literal))
        assert row is not None and row['target']['locator_literal'] is None
        assert row['target']['locator_kind'] == 'none' and row['target']['person_or_pair'] is None
        assert row['resolution']['locating'] == 'insufficient'
        assert row['pointer']['literal'] == literal  # the clause is conserved for review


def test_awaiting_reply_stays_visible_and_disavowal_place_rejected():
    raw = record(1, CLAUSE)
    review = dict(origin_locator=raw['origin']['locator_literal'], pointer_literal=CLAUSE,
                  act_kind='notarial_protocol', locator_kind='none', locator=None, person_or_pair=None,
                  resolution=dict(locating='candidate', target_reading='unchecked', reconciliation='unchecked',
                                  request='already_requested', reviewed_at='2026-01-02', basis_refs=['REVIEW-DEMO']))
    _, counts = N.scan(doc([raw], [review]))
    assert counts['awaiting_reply'] == 1 and counts['no_repeat'] == 0
    review['resolution']['request'] = 'reply_recorded'
    _, counts = N.scan(doc([raw], [review]))
    assert counts['needs_review'] == 1 and counts['awaiting_reply'] == 0 and counts['no_repeat'] == 0
    assert N.pointer_from(record(2, 'Testó ante el escribano don Nombre Inventado, en no corresponde a esta villa')) is None


def test_cli_counts_default_is_redacted_and_read_only(tmp_path, capsys):
    p = tmp_path / 'private.json'; p.write_text(json.dumps(doc([record(1, CLAUSE)])), encoding='utf-8')
    before = p.read_bytes(); assert N.main([str(p), '--private-local']) == 0
    got = capsys.readouterr(); assert not got.err and 'references' not in json.loads(got.out)
    assert 'Libro Inventado' not in got.out and CLAUSE not in got.out
    assert N.main([str(p), '--private-local', '--show-references']) == 0
    rows = json.loads(capsys.readouterr().out)['references']
    assert rows[0]['pointer']['literal'] == CLAUSE and rows[0]['target']['act_kind'] == 'notarial_protocol'
    assert p.read_bytes() == before and list(tmp_path.iterdir()) == [p]
    p.write_text('{"burial_records":[],"burial_records":[]}', encoding='utf-8')
    assert N.main([str(p), '--private-local']) == 2
    got = capsys.readouterr(); assert not got.out and str(p) not in got.err


@pytest.mark.parametrize('place', ['Sin', 'Zorvalo-Sin', 'Zorvalo\u2011Sin', 'Sin de Quirell', 'Zorvalo-No (sector Brineda)'])
def test_place_named_like_a_negator_stays_literal(place):
    literal = CLAUSE.replace('Villa Azul', place)
    row = N.pointer_from(record(1, literal))
    assert row['target']['place_literal'] is None and row['pointer']['literal'] == literal
    marked = N.pointer_from(record(1, CLAUSE.replace('Villa Azul', f'«{place}»')))
    assert marked['target']['place_literal'] == place and marked['target']['locator_kind'] == 'none'


@pytest.mark.parametrize('qualifier', ['(no identificado)', '[sin respaldo]', '\u2014NUNCA confirmado', '\u2014no corresponde'])
def test_disavowal_after_punctuation_is_not_a_notarial_clue(qualifier):
    assert N.pointer_from(record(1, CLAUSE.replace('Villa Azul', 'Zorvalo Quirell ' + qualifier))) is None
    assert N.pointer_from(record(1, CLAUSE.replace('Villa Azul', qualifier))) is None


@pytest.mark.parametrize('tail,place', [
    ('según consta en la lectura', None), ('bajo juramento', None),
    ('en presencia de los testigos', None), ('en PRESENCIA DE TESTIGOS', None),
    ('en VIRTUD DE LA NOTA', None), ('en ATENCIÓN A LA COPIA', None), ('en Villa Azul', None),
    ('en Villa Azul (sector Brineda)', None),
    ('en la villa de Zorvalo Quirell, según dice la anotación', None),
    ('en LA VILLA DE BRINEDA A INSTANCIA DE SU HIJO', None),
    ('en VILLA BRINEDA POR ENCARGO DE SU JUNTA', None),
    ('en VILLA BRINEDA EL CUATRO DE ABRIL', None),
    ('en «Villa Azul»', 'Villa Azul'), ('en «VILLA DEL ALMARZO»', 'VILLA DEL ALMARZO'),
    ('en la villa de «Zorvalo Quirell», por petición de su hijo', 'Zorvalo Quirell'),
    ('en «Villa Azul', None), ('en «»', None), ('tomo IV, folio noveno', None),
])
def test_only_an_explicit_locative_tail_supplies_place_but_all_prose_stays_literal(tail, place):
    literal = 'Testó ante el escribano don Zorvalo Quirell, ' + tail
    row = N.pointer_from(record(1, literal))
    assert row['pointer']['literal'] == literal and row['target']['place_literal'] == place
    assert row['resolution']['locating'] == 'insufficient' and row['target']['locator_literal'] is None


@pytest.mark.parametrize('place_phrase', [
    'Zorvalo Quirell a 8 de abril de 1801', 'ZORVALO QUIRELL SEGÚN LA NOTA',
    'la villa de Brineda a instancia de su hijo', 'Zorvalo Quirell \u2014sin indicar jurisdicción',
    'Brineda [nota editorial]', 'Villa Brineda (referencia editorial)',
])
def test_ambiguous_unseparated_locative_suffix_preserves_pointer_without_a_place(place_phrase):
    literal = CLAUSE.replace('Villa Azul', place_phrase)
    row = N.pointer_from(record(1, literal))
    assert row['target']['place_literal'] is None and row['pointer']['literal'] == literal
    assert row['resolution']['locating'] == 'insufficient'
    assert row['target']['locator_kind'] == 'none' and row['target']['date']['literal'] is None


@pytest.mark.parametrize('place', ['Zorvalo-Sin', 'Villa del Almarzo', 'ZORVALO DE QUIRELL',
                                 'Villa Brineda (sector Almarzo)', 'la parroquia de Almarzo', 'zorvalo quirell'])
def test_unambiguous_place_within_locative_clause_is_preserved_literally(place):
    literal = CLAUSE.replace('Villa Azul', f'«{place}»')
    row = N.pointer_from(record(1, literal))
    assert row['target']['place_literal'] == place and row['pointer']['literal'] == literal
    unmarked = N.pointer_from(record(1, CLAUSE.replace('Villa Azul', place)))
    assert unmarked['target']['place_literal'] is None


def test_parish_label_is_explicit_when_double_quoted_and_not_when_editorial():
    for text, expected in [('en la parroquia de "Sin"', 'Sin'), ('en «Brineda» continuación textual', None),
                           ('según «Zorvalo Quirell»', None), ('«Zorvalo Quirell»', None)]:
        row = N.pointer_from(record(1, 'Testó ante el escribano don Zorvalo Quirell, ' + text))
        assert row['target']['place_literal'] == expected


@pytest.mark.parametrize('suffix', ['(sin correspondencia con el registro)', '[sin certeza sobre el vínculo]',
                                  '\u2014sin nexo con el asiento\u2014'])
def test_an_explicit_place_does_not_override_a_disavowal_in_the_following_clause(suffix):
    literal = CLAUSE.replace('Villa Azul', '«Zorvalo Quirell», ' + suffix)
    assert N.pointer_from(record(1, literal)) is None


@pytest.mark.parametrize('place', ['Sin', 'Zorvalo-Sin', 'Zorvalo\u2011Sin', 'Sin de Quirell'])
def test_sin_with_explicit_place_boundary_and_neutral_suffix_is_not_a_disavowal(place):
    literal = CLAUSE.replace('Villa Azul', f'«{place}», según la anotación')
    row = N.pointer_from(record(1, literal))
    assert row['target']['place_literal'] == place and row['pointer']['literal'] == literal
