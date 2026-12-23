from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from gwt_check.next_documents import Act
from gwt_check.register_reconcile import Decision, Link, Notice, RegisterReceipt, reconcile
from gwt_check.tree import BadInput


def at(hhmm):
    return datetime.fromisoformat(f'2087-04-19T{hhmm}:00+00:00')


ACT = Act('Archive-Zeta', 'Volume-X', 'leaf-7L', 'entry-17', 'death')
LINK = Link('Person-X', 'Citation-X', 'Media-X')
NOTICE = Notice('notice-X', ACT, 'target-parent-role', 'claim-X', LINK, at('09:00'))
RECEIPT = RegisterReceipt('receipt-X', ACT, NOTICE.scope, NOTICE.identity, LINK, at('09:05'), 'original_cotejado')


def decide(*receipts, notice=NOTICE):
    return reconcile([notice], receipts, as_of=at('09:15'))[0]


def test_exact_match_stale_only_after_notice_cut_and_before_snapshot():
    assert decide(RECEIPT) == Decision(NOTICE.key, 'stale_notice', (RECEIPT.key,))
    for stamp in (at('08:59'), at('09:00'), datetime.fromisoformat('2087-04-19T10:00:00+01:00')):
        assert decide(replace(RECEIPT, evidence_at=stamp)).status == 'already_reconciled'
    assert decide(replace(RECEIPT, evidence_at=at('09:15'))).status == 'stale_notice'
    assert decide(replace(RECEIPT, evidence_at=at('09:16'))) == Decision(NOTICE.key, 'outside_cut')
    future_conflict = replace(RECEIPT, key='future-X', identity='claim-Y', evidence_at=at('09:16'))
    assert decide(RECEIPT, future_conflict).status == 'stale_notice'


@pytest.mark.parametrize(('field', 'value'), list(zip(
    ('source', 'unit', 'locator', 'entry', 'kind'),
    ('Archive-Y', 'Volume-Y', 'leaf-7R', 'entry-18', 'burial'), strict=True)))
def test_shared_view_does_not_hide_different_act(field, value):
    different = replace(RECEIPT, key='other-act-X', act=replace(ACT, **{field: value}), identity='claim-Y')
    # The real subject and all links can match, yet the other act remains unmatched.
    assert decide(different) == Decision(NOTICE.key, 'no_matching_act')
    assert decide(RECEIPT, different).status == 'stale_notice'


def test_unknown_or_different_scope_is_not_a_duplicate():
    different = replace(RECEIPT, scope='whole-entry', identity='claim-Y')
    assert decide(different).status == 'scope_review'
    assert decide(different, notice=replace(NOTICE, scope=None)).status == 'target_review'
    assert decide(RECEIPT, notice=replace(NOTICE, act=None)).status == 'target_review'


@pytest.mark.parametrize('field', ['person', 'citation', 'media'])
def test_exact_link_requires_each_field_even_with_same_identity(field):
    missing_edge = replace(RECEIPT, link=replace(LINK, **{field: 'Edge-other'}))
    assert decide(missing_edge).status == 'link_review'
    assert decide(missing_edge, replace(RECEIPT, key='receipt-Y')).status == 'link_review'


def test_unknown_link_or_identity_stays_in_review():
    for field in ('identity', 'link'):
        assert decide(replace(RECEIPT, **{field: None}), notice=replace(NOTICE, **{field: None})).status == 'link_review'
        assert decide(replace(RECEIPT, **{field: None})).status == 'link_review'
        assert decide(RECEIPT, notice=replace(NOTICE, **{field: None})).status == 'link_review'


def test_competing_same_scope_claims_override_even_exact_match():
    alternative = replace(RECEIPT, key='receipt-Y', identity='claim-Y')
    flagged = replace(RECEIPT, key='flag-X', level='identidad_en_conflicto')
    assert decide(alternative).status == 'identity_conflict'
    assert decide(RECEIPT, alternative).status == 'identity_conflict'
    assert decide(RECEIPT, alternative, notice=replace(NOTICE, identity=None)).status == 'identity_conflict'
    assert decide(RECEIPT, flagged).status == 'identity_conflict'
    assert decide(RECEIPT, replace(alternative, scope='other-role')).status == 'stale_notice'


@pytest.mark.parametrize('level', ['indice', 'pista', 'parcial', 'negativo'])
def test_incomplete_or_nonoriginal_receipt_cannot_stale_notice(level):
    assert decide(replace(RECEIPT, level=level)).status == 'evidence_review'


def test_retracted_receipt_cannot_stale_or_transmit_conflict():
    retracted = replace(RECEIPT, level='retraido', identity='claim-Y')
    assert decide(retracted) == Decision(NOTICE.key, 'no_matching_act')
    assert decide(replace(RECEIPT, key='active-X'), retracted).status == 'stale_notice'


def test_repeatable_and_no_input_changes():
    earlier = replace(RECEIPT, key='receipt-A', evidence_at=at('08:30'))
    other = replace(NOTICE, key='notice-Y', act=replace(ACT, entry='entry-Y'))
    notices, receipts = [NOTICE, other], [RECEIPT, earlier]
    expected = (Decision('notice-X', 'stale_notice', ('receipt-A', 'receipt-X')),
                Decision('notice-Y', 'no_matching_act'))
    assert reconcile(notices, receipts, as_of=at('09:15')) == expected
    assert reconcile(notices, reversed(receipts), as_of=at('09:15')) == expected
    assert notices == [NOTICE, other] and receipts == [RECEIPT, earlier]


def test_invalid_projection_not_silently_used():
    with pytest.raises(ValueError):
        decide(RECEIPT, RECEIPT)
    with pytest.raises(ValueError):
        reconcile([NOTICE, NOTICE], [], as_of=at('09:15'))
    with pytest.raises(ValueError):
        decide(RECEIPT, notice=replace(NOTICE, evidence_cut=at('09:16')))
    with pytest.raises(ValueError):
        decide(replace(RECEIPT, evidence_at=at('09:03').replace(tzinfo=None)))
    with pytest.raises(ValueError):
        decide(replace(RECEIPT, level='hit'))
    with pytest.raises(ValueError):
        decide(replace(RECEIPT, link=replace(LINK, citation='')))
    with pytest.raises(BadInput):
        decide(replace(RECEIPT, act=replace(ACT, locator='')))


def test_no_external_reads_writes_or_connections(monkeypatch):
    def external(*args, **kwargs):
        raise AssertionError('unexpected external operation')

    with monkeypatch.context() as guard:
        for name in ('builtins.open', 'os.open', 'socket.socket', 'subprocess.Popen'):
            guard.setattr(name, external)
        assert decide(RECEIPT).status == 'stale_notice'


def canary_fold(utc_hhmm):
    utc = datetime.fromisoformat(f'2026-10-25T{utc_hhmm}:00+00:00')
    return utc.astimezone(ZoneInfo('Atlantic/Canary'))


def test_fall_back_receipt_later_than_snapshot_despite_earlier_wall_time():
    early, late = canary_fold('00:50'), canary_fold('01:20')
    assert (early.fold, late.fold) == (0, 1)
    assert (early.hour, late.hour, early.minute, late.minute) == (1, 1, 50, 20)
    n = replace(NOTICE, evidence_cut=canary_fold('00:05'))
    r = replace(RECEIPT, evidence_at=late)
    assert reconcile([n], [r], as_of=early) == (Decision(n.key, 'outside_cut'),)


def test_fall_back_receipt_stales_notice_from_first_fold():
    n = replace(NOTICE, evidence_cut=canary_fold('00:50'))
    r = replace(RECEIPT, evidence_at=canary_fold('01:20'))
    assert reconcile([n], [r], as_of=canary_fold('01:30')) == (
        Decision(n.key, 'stale_notice', (r.key,)),)


def test_fall_back_notice_with_future_cut_rejected():
    n = replace(NOTICE, evidence_cut=canary_fold('01:20'))
    with pytest.raises(ValueError, match='notice cut outside snapshot'):
        reconcile([n], [], as_of=canary_fold('00:50'))
