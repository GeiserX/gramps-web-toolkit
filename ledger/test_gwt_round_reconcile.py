"""Independent synthetic clocks, manifests, guards and parentage projections."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

import gwt_round_reconcile as R


def tm(minute):
    return f'2031-01-10T00:{minute:02}:00Z'


def cut(data, start, end, as_of=None):
    return R.report(data, R.stamp(tm(start)), R.stamp(tm(end)), R.stamp(tm(end if as_of is None else as_of)))


def act(entry='3'):
    return dict(archive='archive-demo', unit='book-a', folio='17', face='verso', entry=entry, kind='baptism')


def review(key, at, state='distinct-reviewed', canonical=None):
    return dict(reading=key, reviewed_at=tm(at), status=state, canonical_act=canonical, evidence='proof-' + key)


def reopened(package, key, at, effect='private', person=None, direct=False):
    return dict(package=package, reading=key, tree_scope='tree-demo', custodian='custodian-demo', effect=effect, at=tm(at), reported_at=tm(at),
                proof='proof-' + package, person=person, identity=direct, filiation=direct, direct=direct)


@pytest.fixture
def timeline():
    def session(key, reader, opened, closed, route='route-a'):
        return dict(key=key, reader=reader, route=route, opened_at=tm(opened), open_reported_at=tm(opened),
                    closed_at=tm(closed), close_reported_at=tm(closed), body_evidence='open-proof-' + key)

    def read(key, session, at, route='route-a', portal='portal-a', unit='book-a', folio='17', face='verso', entry='3', quality='full-body'):
        return dict(key=key, session=session, observed_at=tm(at), reported_at=tm(at), quality=quality,
                    manifestation=dict(route=route, portal=portal, repository='archive-demo', unit=unit, view='42',
                                       folio=folio, face=face, entry=entry, kind='baptism'))

    private = reopened('private-1', 'a', 32)
    return {'version': 1, 'tree_scope': 'tree-demo', 'custodian': 'custodian-demo',
            'sessions': [session('first', 'reader-1', 8, 11), session('follow', 'reader-2', 13, 23),
                         session('compare', 'reader-3', 17, 20, 'route-b'), session('late', 'reader-4', 30, 33)],
            'readings': [read('a', 'follow', 18),
                         read('copy-a', 'compare', 19, 'route-b', 'portal-b', 'book-g', '19', 'recto', '4', 'full-copy'),
                         read('same-page-other-entry', 'follow', 21, entry='4'),
                         read('third', 'late', 31, entry='5'),
                         read('index-only', 'follow', 22, entry='99', quality='index')],
            'reviews': [review('a', 18, 'same-leaf-reviewed', act()),
                        review('copy-a', 19, 'other-exemplar-reviewed', act()),
                        review('same-page-other-entry', 22, 'possible-duplicate'),
                        review('same-page-other-entry', 34, 'distinct-reviewed', act('4')),
                        review('third', 31, 'distinct-reviewed', act('5')),
                        review('index-only', 22, 'unreviewed')],
            'reopened': [private, dict(private, reported_at=tm(33)),
                         reopened('link-third', 'third', 36, 'link', 'person-demo', True),
                         reopened('link-third-later', 'third', 41, 'link', 'person-demo', True)]}


def test_assignment_and_catalogue_not_counted_and_half_open_boundary(timeline):
    assert (cut(timeline, 0, 8)['readers_with_body_access_in_window'], cut(timeline, 0, 8)['body_access_open_before_end']) == (0, 0)
    assert (cut(timeline, 0, 9)['readers_with_body_access_in_window'], cut(timeline, 0, 9)['body_access_open_before_end']) == (1, 1)
    assert (cut(timeline, 0, 12)['readers_with_body_access_in_window'], cut(timeline, 0, 12)['body_access_open_before_end']) == (1, 0)
    assert (cut(timeline, 0, 14)['readers_with_body_access_in_window'], cut(timeline, 0, 14)['body_access_open_before_end']) == (2, 1)
    assert cut(timeline, 23, 30)['readers_with_body_access_in_window'] == 0
    assert cut(timeline, 30, 31)['body_access_open_before_end'] == 1
    assert cut(timeline, 30, 31)['distinct_originals_in_read_window'] == 0


def test_reopened_guard_late_peer_and_different_entry_are_attributed_to_correct_cut(timeline):
    first = cut(timeline, 0, 30)
    assert (first['distinct_originals_in_read_window'], first['verified_manifestations_in_read_window']) == (1, 2)
    assert first['unresolved_possible_duplicates_in_read_window'] == 1 and first['reopened_saves']['private'] == 0
    later = cut(timeline, 30, 40)
    assert later['distinct_originals_in_read_window'] == 1  # actually read by reader-4 after 30
    assert later['readers_in_window'] == 1
    assert later['late_reviews_correcting_a_prior_read_window'] == 1  # other entry read BEFORE 30
    assert later['reopened_saves'] == dict(private=1, link=1, create=0)
    assert later['new_proven_reopened_direct_people'] == 1
    revised = cut(timeline, 0, 30, 40)
    assert revised['distinct_originals_in_read_window'] == 2 and revised['readers_in_window'] == 2
    assert revised['reopened_saves'] == dict(private=0, link=0, create=0)
    no_body = cut(timeline, 34, 35)
    assert no_body['readers_in_window'] == no_body['distinct_originals_in_read_window'] == 0
    assert no_body['late_reviews_correcting_a_prior_read_window'] == 1
    next_link = cut(timeline, 40, 45)
    assert next_link['reopened_saves']['link'] == 1 and next_link['new_proven_reopened_direct_people'] == 0


def test_reopening_same_package_again_counts_first_verified_time_only(timeline):
    later = reopened('private-1', 'a', 39)
    for order in ([later, *timeline['reopened']], [*timeline['reopened'], later]):
        data = dict(timeline, reopened=order)
        assert cut(data, 30, 40)['reopened_saves']['private'] == 1
        assert cut(data, 38, 40)['reopened_saves']['private'] == 0
        assert cut(data, 32, 34, 40)['reopened_saves']['private'] == 1


def test_late_earlier_exemplar_of_already_counted_act_is_not_a_correction(timeline):
    data = deepcopy(timeline)
    data['reviews'][0]['reviewed_at'] = tm(34)  # body at 18; other exemplar admitted at 19
    data['reviews'][3]['reviewed_at'] = tm(35)  # actually distinct act, read at 21
    before, after = cut(data, 0, 30, 33), cut(data, 0, 30, 34)
    assert before['distinct_originals_in_read_window'] == after['distinct_originals_in_read_window'] == 1
    assert cut(data, 34, 35)['late_reviews_correcting_a_prior_read_window'] == 0
    truly_new = cut(data, 35, 36)
    assert (truly_new['readers_in_window'], truly_new['distinct_originals_in_read_window'],
            truly_new['late_reviews_correcting_a_prior_read_window']) == (0, 0, 1)
    assert cut(data, 0, 30, 36)['distinct_originals_in_read_window'] == 2


@pytest.mark.parametrize('reverse', (False, True))
def test_late_reconfirmation_preserves_the_first_admission_of_the_same_reading(timeline, reverse):
    # No accepted alternative to hide any loss of the first admission timestamp.
    timeline['reviews'][1] = review('copy-a', 19, 'unreviewed')
    timeline['reviews'][3]['reviewed_at'] = tm(35)
    timeline['reviews'].append(review('a', 34, 'same-leaf-reviewed', act()))
    if reverse:
        timeline['reviews'].reverse()
    assert cut(timeline, 0, 30, 33)['distinct_originals_in_read_window'] == 1
    assert cut(timeline, 0, 30, 34)['distinct_originals_in_read_window'] == 1
    confirmation = cut(timeline, 34, 35)
    assert (confirmation['readers_in_window'], confirmation['distinct_originals_in_read_window'],
            confirmation['late_reviews_correcting_a_prior_read_window']) == (0, 0, 0)
    assert cut(timeline, 35, 36)['late_reviews_correcting_a_prior_read_window'] == 1
    assert cut(timeline, 0, 30, 36)['distinct_originals_in_read_window'] == 2


def test_withdrawal_disqualifies_latest_until_explicit_readmission(timeline):
    timeline['reviews'][1] = review('copy-a', 19, 'unreviewed')
    timeline['reviews'][3]['reviewed_at'] = tm(35)
    # Out of input order: only the review timestamp fixes which decision is current.
    timeline['reviews'].extend([review('a', 34, 'same-leaf-reviewed', act()), review('a', 29, 'withdrawn')])
    assert cut(timeline, 0, 28, 28)['distinct_originals_in_read_window'] == 1
    inactive = cut(timeline, 0, 30, 33)
    assert inactive['distinct_originals_in_read_window'] == inactive['verified_manifestations_in_read_window'] == 0
    assert cut(timeline, 32, 34, 34)['reopened_saves']['private'] == 1  # re-admitted as of 34
    assert cut(timeline, 0, 30, 34)['distinct_originals_in_read_window'] == 1
    assert cut(timeline, 34, 35)['late_reviews_correcting_a_prior_read_window'] == 1


def test_private_save_does_not_authorize_link_by_homonym(timeline):
    only = cut(timeline, 32, 34)
    assert only['distinct_originals_in_read_window'] == only['new_proven_reopened_direct_people'] == 0
    assert only['reopened_saves'] == dict(private=1, link=0, create=0)
    assert 'proof-private-1' not in json.dumps(only) and 'reader-4' not in json.dumps(only)


@pytest.mark.parametrize('case', ('out-of-session', 'wrong-route', 'index-as-act', 'unreviewed-as-act',
                                  'conflicting-canonical', 'retargeted-read', 'early-report', 'wrong-custodian',
                                  'duplicate-save-conflict', 'private-with-person', 'direct-without-filiation', 'wrong-kind',
                                  'wrong-tree-scope', 'wrong-leaf', 'wrong-entry'))
def test_refuses_invented_or_conflicting_attestations(timeline, case):
    d = deepcopy(timeline)
    if case == 'out-of-session':
        d['readings'][0].update(observed_at=tm(23), reported_at=tm(23))
        d['reviews'][0]['reviewed_at'] = tm(23)
    if case == 'wrong-route': d['readings'][0]['manifestation']['route'] = 'other-route'
    if case == 'index-as-act': d['reviews'][-1] = review('index-only', 22, 'same-leaf-reviewed', act('99'))
    if case == 'unreviewed-as-act': d['reviews'][2]['canonical_act'] = act()
    if case == 'conflicting-canonical': d['reviews'][1]['canonical_act'] = act('4'); d['readings'][1]['manifestation'].update(unit='book-a', folio='17', face='verso', entry='3')
    if case == 'retargeted-read': d['reviews'].append(review('a', 38, 'distinct-reviewed', act('9')))
    if case == 'early-report': d['readings'][0]['reported_at'] = tm(17)
    if case == 'wrong-custodian': d['reopened'][0]['custodian'] = 'other'
    if case == 'duplicate-save-conflict': d['reopened'][1]['proof'] = 'not-the-same-proof'
    if case == 'private-with-person': d['reopened'][0]['person'] = 'invented-person'
    if case == 'direct-without-filiation': d['reopened'][2]['filiation'] = False
    if case == 'wrong-kind': d['reviews'][0]['canonical_act'] = dict(act(), kind='death')
    if case == 'wrong-tree-scope': d['reopened'][0]['tree_scope'] = 'other-tree'
    if case == 'wrong-leaf': d['reviews'][0]['canonical_act'] = dict(act(), folio='18')
    if case == 'wrong-entry': d['reviews'][0]['canonical_act'] = act('4')
    with pytest.raises(ValueError):
        cut(d, 0, 45)


def test_cli_refuses_invalid_projection_without_printing_ids_or_paths(timeline, tmp_path):
    path = tmp_path / 'private-projection.json'
    path.write_text(json.dumps(timeline), encoding='utf-8')
    before = path.read_bytes()
    cmd = [sys.executable, str(Path(R.__file__)), str(path), '--start', tm(0), '--end', tm(30), '--as-of', tm(40)]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True)
    assert json.loads(out.stdout)['distinct_originals_in_read_window'] == 2 and path.read_bytes() == before
    path.write_text('{"version":1,"version":2,"secret":"no-echo"}', encoding='utf-8')
    bad = subprocess.run(cmd, capture_output=True, text=True)
    assert bad.returncode == 2 and not bad.stdout and 'no-echo' not in bad.stderr and str(path) not in bad.stderr


def test_access_and_crop_do_not_count_as_confirmed_readers(timeline):
    data = deepcopy(timeline)
    data['readings'] = [dict(data['readings'][0], quality='crop')]
    data['reviews'] = data['reopened'] = []
    with_crop = cut(data, 13, 20)
    assert (with_crop['readers_in_window'], with_crop['active_before_end']) == (0, 0)
    assert (with_crop['readers_with_body_access_in_window'], with_crop['body_access_open_before_end']) == (2, 2)
    data['readings'] = []
    assert cut(data, 13, 20) == with_crop


def test_verified_reading_interval_is_separate_from_original_and_no_open_until_infinity(timeline):
    data = deepcopy(timeline)
    data['readings'] = data['reviews'] = data['reopened'] = []
    evidence=dict(key='read-demo', session='follow', started_at=tm(15), confirmed_through=tm(20),
                  reported_at=tm(21), attested_by='reviewer-demo', attestation_kind='body-reading-interval',
                  body_read_evidence='reviewed-negative-pass')
    data['reading_spans'] = [evidence]
    exact = cut(data, 13, 20, 21)
    assert (exact['readers_in_window'], exact['active_before_end'], exact['distinct_originals_in_read_window']) == (1, 1, 0)
    assert cut(data, 13, 20, 20)['readers_in_window'] == 0
    assert cut(data, 20, 21, 22)['readers_in_window'] == 0
    assert cut(data, 13, 21, 22)['active_before_end'] == 0
    data['reading_spans'][0] = dict(evidence, confirmed_through=tm(25), reported_at=tm(25))
    with pytest.raises(ValueError): cut(data, 13, 20, 25)


@pytest.mark.parametrize('bad_proof', ('same-access','other-access','session-id','crop','rubric','missing-attester','empty-attester'))
def test_interval_requires_distinguishable_body_evidence_and_attribution(timeline, bad_proof):
    data = deepcopy(timeline)
    data['readings'] = [dict(data['readings'][0], quality='crop')]
    data['reviews'] = data['reopened'] = []
    interval = dict(key='work', session='follow', started_at=tm(15), confirmed_through=tm(20), reported_at=tm(21),
                    attested_by='reviewer-demo', attestation_kind='body-reading-interval', body_read_evidence='separate-proof')
    data['reading_spans'] = [interval]
    assert cut(data, 13, 20, 21)['active_before_end'] == 1
    if bad_proof == 'same-access': interval['body_read_evidence'] = data['sessions'][1]['body_evidence']
    elif bad_proof == 'other-access': interval['body_read_evidence'] = data['sessions'][0]['body_evidence']
    elif bad_proof == 'session-id': interval['body_read_evidence'] = data['sessions'][1]['key']
    elif bad_proof == 'crop': interval['body_read_evidence'] = data['readings'][0]['key']
    elif bad_proof == 'rubric': interval['attestation_kind'] = 'rubric'
    elif bad_proof == 'missing-attester': interval.pop('attested_by')
    else: interval['attested_by'] = ''
    with pytest.raises(ValueError): cut(data, 13, 20, 21)


@pytest.mark.parametrize('quality', ('crop', 'index', 'certificate-summary', 'candidate'))
@pytest.mark.parametrize('which', ('record-id', 'review-ref', 'earlier-review-ref'))
def test_no_partial_read_id_or_evidence_reference_can_attest_to_interval(timeline, quality, which):
    data = deepcopy(timeline)
    data['readings'] = [dict(data['readings'][0], quality=quality)]
    use = data['readings'][0]['key']
    data['reviews'] = [dict(review(use, 18, 'unreviewed'), evidence='partial-earlier'),
                       dict(review(use, 19, 'withdrawn'), evidence='partial-later')]
    data['reopened'] = []
    interval = dict(key='work', session='follow', started_at=tm(15), confirmed_through=tm(20), reported_at=tm(21),
                    attested_by='reviewer-demo', attestation_kind='body-reading-interval',
                    body_read_evidence='distinct-audited-body-interval')
    data['reading_spans'] = [interval]
    out = cut(data, 13, 20, 21)
    assert (out['readers_in_window'], out['active_before_end'], out['distinct_originals_in_read_window']) == (1, 1, 0)
    assert 'distinct-audited-body-interval' not in json.dumps(out)
    interval['body_read_evidence'] = {'record-id':use, 'review-ref':'partial-later', 'earlier-review-ref':'partial-earlier'}[which]
    with pytest.raises(ValueError): cut(data, 13, 20, 21)


def two_span_receipts(timeline):
    data = deepcopy(timeline)
    data['readings'] = data['reviews'] = data['reopened'] = []
    first = dict(key='work-a', session='follow', started_at=tm(17), confirmed_through=tm(20),
                 reported_at=tm(20), attested_by='reviewer-demo', attestation_kind='body-reading-interval',
                 body_read_evidence='work-proof-a')
    second = dict(first, key='work-b', session='compare', reported_at=tm(21))
    data['reading_spans'] = [first, second]
    return data


def test_one_interval_receipt_cannot_attest_two_readers(timeline):
    data = two_span_receipts(timeline)
    # Before the second acuse there is still one independently reported reader.
    assert cut(data, 17, 20, 20)['readers_in_window'] == 1
    with pytest.raises(ValueError):
        cut(data, 17, 20, 21)
    data['reading_spans'].reverse()
    with pytest.raises(ValueError):
        cut(data, 17, 20, 21)
    data['reading_spans'][0]['body_read_evidence'] = 'work-proof-b'
    out = cut(data, 17, 20, 21)
    assert (out['readers_in_window'], out['active_before_end'], out['distinct_originals_in_read_window']) == (2, 2, 0)


@pytest.mark.parametrize('changed', ({'started_at': tm(18)}, {'confirmed_through': tm(19)},
                                     {'attested_by': 'other-reviewer'}))
def test_exact_repeat_is_harmless_but_same_receipt_cannot_change_scope(timeline, changed):
    data = two_span_receipts(timeline)
    first = data['reading_spans'][0]
    data['reading_spans'][1] = dict(first, key='repeat', reported_at=tm(21))
    assert cut(data, 17, 20, 21)['readers_in_window'] == 1
    data['reading_spans'][1].update(changed)
    with pytest.raises(ValueError):
        cut(data, 17, 20, 21)


@pytest.mark.parametrize('different', ({'entry':'4'}, {'folio':'18'}, {'face':'recto'}))
def test_another_portal_cannot_relabel_a_distinct_entry_in_same_exemplar(timeline, different):
    data = deepcopy(timeline)
    a, b = data['readings'][:2]
    canonical = act()
    b['manifestation'].update(unit='book-a', folio='17', face='verso', entry='3')
    data['readings'] = [a,b]
    data['reviews'] = data['reviews'][:2]
    data['reopened'] = []
    assert cut(data, 13, 22)['distinct_originals_in_read_window'] == 1
    b['manifestation'].update(different)
    with pytest.raises(ValueError):
        cut(data, 13, 22)
    data['reviews'][1].update(status='distinct-reviewed',canonical_act=canonical | different)
    out = cut(data, 13, 22)
    assert (out['distinct_originals_in_read_window'], out['verified_manifestations_in_read_window']) == (2, 2)


def test_one_other_exemplar_cannot_point_to_two_canonical_entries(timeline):
    data = deepcopy(timeline)
    first = data['readings'][1]
    duplicate = dict(first, key='same-copy-other-route-label')
    data['readings'] = [first, duplicate]
    data['reviews'] = [review('copy-a', 19, 'other-exemplar-reviewed', act()),
                       review(duplicate['key'], 20, 'other-exemplar-reviewed', act())]
    data['reopened'] = []
    assert cut(data, 13, 22)['distinct_originals_in_read_window'] == 1
    data['reviews'][1]['canonical_act'] = act('4')
    with pytest.raises(ValueError):
        cut(data, 13, 22)


@pytest.mark.parametrize('entry', (None, '4'))
@pytest.mark.parametrize('status', ('unreviewed','possible-duplicate'))
def test_a_body_without_visible_folio_is_pending_and_preserves_other_original(timeline, entry, status):
    data = deepcopy(timeline)
    a, b = data['readings'][:2]
    b['manifestation'].update(folio=None, face=None, entry=entry)
    data['readings'] = [a,b]
    data['reviews'] = [data['reviews'][0], review('copy-a', 19, status)]
    data['reopened'] = [reopened('later-citation','copy-a',21)]
    out = cut(data, 13, 22)
    assert (out['readers_in_window'],out['distinct_originals_in_read_window']) == (2,1)
    assert out['verified_manifestations_in_read_window'] == 1
    assert out['body_readings_pending_physical_locator_in_read_window'] == 1
    assert out['reopened_saves']['private'] == 0
    assert 'body_readings_pending_physical_locator_in_read_window' not in cut(data, 13, 19, 22)
    data['reviews'][1] = review('copy-a',19,'other-exemplar-reviewed',act())
    with pytest.raises(ValueError):
        cut(data, 13, 22)


@pytest.mark.parametrize('missing', ({'folio': None}, {'face': None}, {'entry': None}))
def test_partial_physical_labels_are_not_treated_as_exact(timeline, missing):
    data = deepcopy(timeline)
    data['readings'][0]['manifestation'].update(missing)
    with pytest.raises(ValueError):
        cut(data, 13, 22)


def test_absent_folio_counts_received_body_observations_not_portals_or_people(timeline):
    data = deepcopy(timeline)
    a, b, c = data['readings'][:3]
    for row in (a, b, c):
        row['manifestation'].update(folio=None, face=None, entry=None)
    a['quality'] = 'crop'
    c.update(session=b['session'], observed_at=b['observed_at'], reported_at=tm(24))
    c['manifestation']['route'] = b['manifestation']['route']
    data.update(readings=[a, b, c], reviews=[], reopened=[])
    key = 'body_readings_pending_physical_locator_in_read_window'
    assert key not in cut(data, 13, 19, 24)
    known = cut(data, 13, 22, 23)
    assert (known[key], known['readers_in_window']) == (1, 1)
    after = cut(data, 13, 22, 24)
    assert (after[key], after['readers_in_window']) == (2, 1)
    assert after['distinct_originals_in_read_window'] == 0
