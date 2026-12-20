"""Internal ordering of already-admitted genealogy questions. No reads or writes."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re

from .components import _birth_index, _distances
from .tree import BadInput, Tree


TOKEN = re.compile(r'[A-Za-z0-9_.:-]{1,160}\Z')
KINDS = ('missing_parent', 'incompatible_reviewed', 'no_support', 'warning', 'reviewed_bridge')
ROLES = ('own_original', 'sibling_original', 'other_reviewed_original')
ACCESS = ('open_verified', 'blocked', 'unknown')
READINGS = ('unread', 'partial', 'unproven', 'found', 'firm_negative')


@dataclass(frozen=True, order=True)
class Act:
    source: str
    unit: str
    locator: str
    entry: str
    kind: str


@dataclass(frozen=True)
class Route:
    act: Act
    role: str
    access: str


@dataclass(frozen=True)
class Case:
    key: str
    subject: str
    kind: str
    disposition: str                # admitted, hold, insufficient
    privacy_cleared: bool
    options: tuple[Route, ...]
    bridge_basis: str | None = None  # specific_reviewed_target or shared_evidence_only


@dataclass(frozen=True)
class Receipt:
    case: str
    act: Act
    status: str                     # firm negative is adjudicated, not raw ledger `none`


def _valid_token(value):
    return isinstance(value, str) and bool(TOKEN.fullmatch(value))


def _validate_act(act):
    if not isinstance(act, Act) or not all(_valid_token(v) for v in
            (act.source, act.unit, act.locator, act.entry, act.kind)):
        raise BadInput('invalid exact document identity')


def _direct_scope(tree, root):
    matches = [h for h, row in tree.objs['people'].items() if row.get('gramps_id') == root]
    if tree.partial or not _valid_token(root) or len(matches) != 1:
        raise BadInput('document queue needs a complete tree and one exact root')
    candidates, _ = _birth_index(tree)
    distances = _distances(matches[0], candidates, conservative=True)
    # Give no priority to a duplicate Gramps ID, even if one matching handle is reachable.
    ids = defaultdict(list)
    for h, row in tree.objs['people'].items():
        if _valid_token(row.get('gramps_id')):
            ids[row['gramps_id']].append(h)
    return {ident: distances[hs[0]] for ident, hs in ids.items() if len(hs) == 1 and hs[0] in distances}


def _hold_reason(case, scope):
    if case.privacy_cleared is not True:
        return 'not_privacy_cleared'
    if case.disposition == 'hold':
        return 'manual_hold'
    if case.disposition != 'admitted':
        return 'insufficient_evidence'
    if case.bridge_basis == 'shared_evidence_only':
        return 'bridge_needs_reviewed_target'
    if case.kind == 'reviewed_bridge' and case.bridge_basis != 'specific_reviewed_target':
        return 'bridge_needs_reviewed_target'
    if case.kind != 'reviewed_bridge' and case.bridge_basis is not None:
        return 'bridge_basis_kind_mismatch'
    if case.subject not in scope:
        return 'outside_unambiguous_birth_scope'
    return None


def _choose(routes, statuses):
    if any('found' in statuses[act] for act in routes):
        return None, 'review_existing_reading'
    ranked = []
    for act, versions in routes.items():
        if len({access for access, _ in versions}) != 1 or 'firm_negative' in statuses[act]:
            continue
        access, role = min(versions, key=lambda x: ROLES.index(x[1]))
        if access == 'open_verified':
            ranked.append((ROLES.index(role), act, role))
    return (min(ranked), None) if ranked else (None, 'no_verified_open_unread_document')


def select(tree: Tree, root: str, cases: tuple[Case, ...], receipts: tuple[Receipt, ...]):
    """Return private tasks and opaque deferred case keys; only accepts trusted in-process inputs.

    Callers must reconcile evidence, privacy, holds and exact record equivalences first.
    This is not a manifest loader or an assignment, and does not infer missing relatives.
    """
    scope = _direct_scope(tree, root)
    keys, reads = set(), defaultdict(lambda: defaultdict(set))
    active, held = [], []
    for rec in receipts:
        _validate_act(rec.act)
        if not _valid_token(rec.case) or rec.status not in READINGS:
            raise BadInput('invalid reviewed reading')
        reads[rec.case][rec.act].add(rec.status)
    for case in cases:
        if (not _valid_token(case.key) or case.key in keys or not _valid_token(case.subject)
                or case.kind not in KINDS or case.disposition not in ('admitted', 'hold', 'insufficient')
                or case.bridge_basis not in (None, 'specific_reviewed_target', 'shared_evidence_only')):
            raise BadInput('invalid case admission')
        keys.add(case.key)
        reason = _hold_reason(case, scope)
        if reason:
            held.append((case.key, reason))
            continue
        routes = defaultdict(set)
        for route in case.options:
            _validate_act(route.act)
            if route.access not in ACCESS or route.role not in ROLES:
                raise BadInput('invalid document admission')
            routes[route.act].add((route.access, route.role))
        picked, reason = _choose(routes, reads[case.key])
        if reason:
            held.append((case.key, reason))
            continue
        tier, act, role = picked
        active.append(((scope[case.subject], tier, KINDS.index(case.kind), case.key), act, case.key, role))
    return [(key, act, role) for _, act, key, role in sorted(active)], sorted(held)
