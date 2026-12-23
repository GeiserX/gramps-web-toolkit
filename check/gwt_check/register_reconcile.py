"""Offline comparison of a search-register projection and adjudicated receipts."""
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from .next_documents import Act, _valid_token, _validate_act

LEVELS = ('original_cotejado', 'indice', 'pista', 'parcial', 'negativo', 'retraido', 'identidad_en_conflicto')


@dataclass(frozen=True)
class Link:
    person: str
    citation: str
    media: str


@dataclass(frozen=True)
class Notice:
    key: str
    act: Act | None
    scope: str | None
    identity: str | None
    link: Link | None
    evidence_cut: datetime


@dataclass(frozen=True)
class RegisterReceipt:
    key: str
    act: Act
    scope: str
    identity: str | None
    link: Link | None
    evidence_at: datetime
    level: str


@dataclass(frozen=True)
class Decision:
    notice: str
    status: str
    receipts: tuple[str, ...] = ()


def _validate(row, cls, stamp):
    if not isinstance(row, cls) or not _valid_token(row.key):
        raise ValueError('invalid register row')
    if row.scope is not None or cls is RegisterReceipt:
        if not _valid_token(row.scope):
            raise ValueError('invalid scope key')
    if row.act is not None or cls is RegisterReceipt:
        _validate_act(row.act)
    if row.identity is not None and not _valid_token(row.identity):
        raise ValueError('invalid identity key')
    if row.link is not None and (not isinstance(row.link, Link) or not all(
            _valid_token(v) for v in (row.link.person, row.link.citation, row.link.media))):
        raise ValueError('invalid person/citation/media link')
    return _timestamp(getattr(row, stamp))


def _timestamp(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError('reconciliation timestamps need a timezone')
    # Comparing two zoned datetimes directly can ignore fold if they share tzinfo.
    return value.astimezone(timezone.utc)


def _reconcile_one(notice, records, as_of):
    evidence = tuple(r for r in records if r.level != 'retraido')
    eligible = tuple(r for r in evidence if r.evidence_at <= as_of)
    scoped = tuple(r for r in eligible if r.scope == notice.scope)

    def result(status, matched):
        return Decision(notice.key, status, tuple(sorted(r.key for r in matched)))

    if any(r.level == 'identidad_en_conflicto' for r in scoped):
        return result('identity_conflict', scoped)
    originals = tuple(r for r in scoped if r.level == 'original_cotejado')
    identities = {r.identity for r in originals if r.identity is not None}
    if len(identities) > 1 or (notice.identity is not None and identities - {notice.identity}):
        return result('identity_conflict', scoped)
    if not evidence:
        return result('no_matching_act', ())
    if not eligible:
        return result('outside_cut', ())
    if not scoped:
        return result('scope_review', eligible)
    if not originals:
        return result('evidence_review', scoped)
    if notice.identity is None or notice.link is None:
        return result('link_review', scoped)
    exact = tuple(r for r in originals if r.identity == notice.identity and r.link == notice.link)
    if len(exact) != len(originals):
        return result('link_review', scoped)
    if any(r.evidence_at > notice.evidence_cut for r in exact):
        return result('stale_notice', exact)
    return result('already_reconciled', exact)


def reconcile(notices, receipts, *, as_of: datetime) -> tuple[Decision, ...]:
    """Compare trusted projections; do not open an archive, mutate a register or route work.

    An Act and a question scope must be exact. The identity key describes the intended
    role in that scope; it is not derived from names, dates or links. An uncovered case
    remains visible. Even a stale notice is advisory, not permission to close it.
    """
    as_of = _timestamp(as_of)
    by_act, keys = defaultdict(list), set()
    for row in receipts:
        stamp = _validate(row, RegisterReceipt, 'evidence_at')
        if row.key in keys or row.level not in LEVELS:
            raise ValueError('duplicate or invalid register receipt')
        keys.add(row.key)
        by_act[row.act].append(replace(row, evidence_at=stamp))
    seen, decisions = set(), []
    for notice in notices:
        cut = _validate(notice, Notice, 'evidence_cut')
        if notice.key in seen or cut > as_of:
            raise ValueError('duplicate notice or notice cut outside snapshot')
        seen.add(notice.key)
        if notice.act is None or notice.scope is None:
            decisions.append(Decision(notice.key, 'target_review'))
        else:
            decisions.append(_reconcile_one(replace(notice, evidence_cut=cut), by_act.get(notice.act, ()), as_of))
    return tuple(decisions)
