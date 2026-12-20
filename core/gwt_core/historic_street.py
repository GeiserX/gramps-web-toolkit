"""Offline adapter for dated street-to-parish clues, before the place-lead union.

The caller resolves locality/street IDs, verifies the document's relationship to
its target, and transcribes historical demarcations. Nothing here geocodes, reads
an archive or a tree, or turns a residence clue into an event location.
"""
import re
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Iterable, Literal


ActKind = Literal['birth', 'baptism', 'marriage', 'death', 'burial']
LinkStatus = Literal['confirmed', 'unresolved']
Extent = Literal['whole-street', 'part-of-street']


def _require_id(value: str, field: str) -> None:
    def initial(c: str) -> bool:
        return c.isalnum() or c == '_'

    if (not isinstance(value, str) or not 1 <= len(value) <= 96 or not initial(value[0])
            or any(not (initial(c) or c in '.:+-') for c in value[1:])):
        raise ValueError(f'{field} must be a valid opaque identifier')


def _observed_window(value: str | None) -> tuple[date, date] | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?', value):
        raise ValueError('observed_on must be YYYY, YYYY-MM, YYYY-MM-DD or None')
    parts = tuple(map(int, value.split('-')))
    if len(parts) == 1:
        return date(parts[0], 1, 1), date(parts[0], 12, 31)
    if len(parts) == 2:
        year, month = parts
        return date(year, month, 1), date(year, month, monthrange(year, month)[1])
    day = date(*parts)
    return day, day


@dataclass(frozen=True, slots=True)
class Demarcation:
    """One documented allocation; the inclusive dates must not be guessed.

    Even a source that names only one parish is not whole-street evidence unless
    it explicitly establishes that scope. Use part-of-street for a segment or a
    description that does not establish coverage of the whole street.
    """

    locality_id: str
    street_id: str
    parish_id: str
    valid_from: date
    valid_to: date
    extent: Extent
    evidence_id: str

    def __post_init__(self) -> None:
        for key in ('locality_id', 'street_id', 'parish_id', 'evidence_id'):
            _require_id(getattr(self, key), key)
        if type(self.valid_from) is not date or type(self.valid_to) is not date or self.valid_from > self.valid_to:
            raise ValueError('demarcation requires an inclusive ordered interval of civil dates')
        if self.extent not in ('whole-street', 'part-of-street'):
            raise ValueError('invalid demarcation extent')


@dataclass(frozen=True, slots=True)
class StreetObservation:
    """Keep the date supported for the street distinct from the sought period.

    ``observed_on`` does not date the historical demarcation source. ``search_on``
    is the prospective search interval, never an inferred date of the act.
    """

    target_key: str
    act_kind: ActKind
    direct_status: LinkStatus
    identity_status: LinkStatus
    locality_id: str
    street_id: str
    observed_on: str | None
    evidence_id: str
    linked_to_target: bool
    search_on: str | None
    prior_places: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for key in ('target_key', 'locality_id', 'street_id', 'evidence_id'):
            _require_id(getattr(self, key), key)
        if self.act_kind not in ('birth', 'baptism', 'marriage', 'death', 'burial'):
            raise ValueError('invalid act kind')
        if self.direct_status not in ('confirmed', 'unresolved') or self.identity_status not in ('confirmed', 'unresolved'):
            raise ValueError('invalid target or identity status')
        _observed_window(self.observed_on)
        _observed_window(self.search_on)
        if type(self.linked_to_target) is not bool:
            raise ValueError('linked_to_target must be a boolean')
        if type(self.prior_places) is not tuple:
            raise ValueError('prior_places must be a tuple of exact identifiers')
        for place in self.prior_places:
            _require_id(place, 'prior_places')
        if len(set(self.prior_places)) != len(self.prior_places):
            raise ValueError('prior_places must not contain duplicates')


def _covers_window(rows: list[Demarcation], low: date, high: date) -> bool:
    """Require a continuous documented union of whole-street periods."""
    cursor, end = low.toordinal(), high.toordinal()
    for row in sorted(rows, key=lambda r: (r.valid_from, r.valid_to)):
        if row.extent != 'whole-street':
            continue
        if row.valid_from.toordinal() > cursor:
            return False
        cursor = max(cursor, row.valid_to.toordinal() + 1)
        if cursor > end:
            return True
    return False


def street_parish_clues(observation: StreetObservation, table: Iterable[Demarcation]) -> dict:
    """Return L-shaped local evidence and a disposition for each parish.

    Match both identifiers literally. If the sought period lies inside the
    documented street date, keep every allocation intersecting that observed
    year, month or day, including conflicting allocations. Otherwise keep all
    documented options without priority. A separate valid-from/to interval on
    the map, not the date on its cover, establishes whole-street time fit.
    A documented whole-street union can verify the period across several
    conflicting or successive parishes, but cannot choose one parish. The L input
    needs that distinction to retain a contemporary conflict, and preserves
    prior routes without free text or date expansion. Demarcation IDs are
    retained separately per parish in the audit result.
    """
    bounds = _observed_window(observation.observed_on)
    sought = _observed_window(observation.search_on)
    same_period = bounds is not None and sought is not None and bounds[0] <= sought[0] <= sought[1] <= bounds[1]
    groups: dict[str, list[Demarcation]] = defaultdict(list)
    for row in table:
        if (row.locality_id, row.street_id) != (observation.locality_id, observation.street_id):
            continue
        if same_period and bounds is not None and (row.valid_to < bounds[0] or row.valid_from > bounds[1]):
            continue
        groups[row.parish_id].append(row)

    linked = (observation.direct_status == 'confirmed' and observation.identity_status == 'confirmed'
              and observation.linked_to_target)
    time_verified = (same_period and bounds is not None
                     and _covers_window([r for rows in groups.values() for r in rows], *bounds))
    place_ids = sorted(groups)
    if not groups:
        status, reason = 'held', 'no-documented-allocation'
    elif not linked:
        status, reason = 'held', 'target-link-unresolved'
    elif bounds is None:
        status, reason = 'held', 'observation-date-unknown'
    elif not same_period:
        status, reason = 'alternative', 'sought-period-not-supported-by-observation'
    elif len(groups) > 1:
        status, reason = 'alternative', 'multiple-documented-parishes'
    elif not time_verified:
        status, reason = 'alternative', 'whole-street-period-not-established'
    else:
        status, reason = 'may-prioritise', 'single-parish-throughout-observed-period'

    target = {'target_key': observation.target_key, 'act_kind': observation.act_kind,
              'direct_status': observation.direct_status, 'prior_places': list(observation.prior_places)}
    signal = {
        'rule': 'historic-street-parish',
        'source_kind': 'historical-boundary',
        'place_relation': 'dated-jurisdiction',
        'evidence_id': observation.evidence_id,
        'observed_on': observation.observed_on,
        'place_ids': place_ids,
        'identity_status': observation.identity_status,
        'linked_to_target': observation.linked_to_target,
        'time_fit': 'verified' if time_verified else 'unverified',
    }
    return {
        'l_input': {'schema_version': 1, 'target': target, 'signals': [signal] if place_ids else []},
        'status': status,
        'reason': reason,
        'search_on': observation.search_on,
        'candidates': [
            {
                'target_key': observation.target_key,
                'place_id': parish,
                'reason': reason,
                'evidence_ids': list(dict.fromkeys([
                    observation.evidence_id, *sorted({row.evidence_id for row in groups[parish]}),
                ])),
                'status': status,
            }
            for parish in place_ids
        ],
    }
