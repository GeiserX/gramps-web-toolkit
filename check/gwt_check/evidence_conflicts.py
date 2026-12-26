"""Compare typed readings on a local packet without printing its contents."""
from __future__ import annotations

import json
import os
import stat
from collections import Counter

FIELDS = {"birth_date", "birth_place", "death_date", "death_place", "person_name",
          "father_name", "mother_name", "marriage_date", "marriage_place"}
EVENTS = {"birth", "baptism", "marriage", "death", "burial"}
ROLES = {"birth": {"child"}, "baptism": {"child"}, "marriage": {"partner_a", "partner_b"},
         "death": {"deceased"}, "burial": {"deceased"}}
SOURCES = {"original", "index", "unknown"}
OUTCOMES = ("agreement", "contradiction", "silent", "unknown", "ambiguous_attribution")
MAX_BYTES = 2 * 1024 * 1024


class PacketError(ValueError):
    """Fixed diagnostics only. Input data is never part of the message."""


def _object(value, keys):
    if type(value) is not dict or set(value) != keys:
        raise PacketError("unexpected fields in evidence packet")


def _choice(value, choices):
    if type(value) is not str or value not in choices:
        raise PacketError("unknown evidence category")


def _text(value):
    if type(value) is not str or not value.strip() or len(value) > 256 or not value.isprintable():
        raise PacketError("invalid assertion value")
    # Trim only. Spelling, date precision and place equivalence must be settled by the reader.
    return value.strip()


def _items(value):
    if type(value) is not list or len(value) > 10_000:
        raise PacketError("invalid evidence list")
    return value


def _ordinal(value):
    if type(value) is not int or not 1 <= value <= 10_000:
        raise PacketError("invalid local subject, fact or document number")


def compare(packet):
    """Compare explicitly attributed assertions, without inferring identity or agreement."""
    _object(packet, {"version", "claims"})
    if type(packet["version"]) is not int or packet["version"] != 1:
        raise PacketError("unknown evidence packet version")
    report = []
    document_events = {}
    role_targets = {}
    target_roles = {}
    own_marriages = {}
    prepared = []
    for number, claim in enumerate(_items(packet["claims"]), 1):
        _object(claim, {"field", "subject", "occurrence", "recorded", "readings"})
        field, subject = claim["field"], claim["subject"]
        _choice(field, FIELDS)
        _ordinal(subject)
        occurrence = claim["occurrence"]
        _ordinal(occurrence)
        recorded = claim["recorded"]
        if recorded is not None:
            recorded = _text(recorded)
        validated = []
        for position, reading in enumerate(_items(claim["readings"]), 1):
            keys = {"document", "source", "event", "subject", "role", "fact", "occurrence", "state", "value"}
            _object(reading, keys | ({"cited_separately"} if isinstance(reading, dict) and "cited_separately" in reading else set()))
            cited = reading.get("cited_separately", False)
            if type(cited) is not bool:
                raise PacketError("invalid separate citation marker")
            source, event, role = reading["source"], reading["event"], reading["role"]
            state, fact, target = reading["state"], reading["fact"], reading["subject"]
            _choice(source, SOURCES)
            _choice(event, EVENTS)
            _choice(role, ROLES[event] | {"mentioned", "unknown"})
            _choice(state, {"literal", "silent", "unknown"})
            if fact is not None:
                _choice(fact, FIELDS)
            if target is not None:
                _ordinal(target)
            document = reading["document"]
            _ordinal(document)
            if document_events.setdefault(document, event) != event:
                raise PacketError("the same document cannot have two event types")
            if target is not None and role in ROLES[event]:
                if (role_targets.setdefault((document, role), target) != target
                        or target_roles.setdefault((document, target), role) != role):
                    raise PacketError("inconsistent principal or role in the same document")
            value = reading["value"]
            if state == "literal":
                value = _text(value)
            elif value is not None:
                raise PacketError("an unread or silent reading cannot assert a value")
            attributed = reading["occurrence"]
            if attributed is not None:
                _ordinal(attributed)
            own = event == "marriage" and fact in {"marriage_date", "marriage_place"} and role in ROLES[event] and not cited
            if own and target is not None and source != "unknown" and state == "literal" and attributed is not None:
                own_marriages.setdefault(document, set()).add(attributed)
            validated.append((position, source, event, role, state, fact, target, document, value, attributed, own))
        prepared.append((number, field, subject, occurrence, recorded, validated))
    ambiguous = {document for document, occurrences in own_marriages.items() if len(occurrences) > 1}
    for number, field, subject, occurrence, recorded, validated in prepared:
        values, documents, readings, counts = set(), set(), [], Counter()
        for position, source, event, role, state, fact, target, document, value, attributed, own in validated:
            same_occurrence = attributed == occurrence
            comparable = target == subject and role in ROLES[event] and fact == field and same_occurrence
            if source == "unknown" or state == "unknown":
                outcome = "unknown"
            elif state == "silent":
                outcome = "silent" if comparable else "unknown"
            elif own and document in ambiguous and target == subject and fact == field and attributed is not None:
                outcome = "ambiguous_attribution"
            elif not comparable:
                outcome = "unknown"
            else:
                values.add(value)
                documents.add(document)
                outcome = "unknown" if recorded is None else ("agreement" if recorded == value else "contradiction")
            readings.append({"reading": position, "source": source, "event": event, "outcome": outcome})
            counts[outcome] += 1
        report.append({"claim": number, "field": field, "comparable_documents": len(documents),
                       "readings_disagree": len(values) > 1,
                       "readings": readings, "counts": {key: counts[key] for key in OUTCOMES}})
    return report


def _unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise PacketError("duplicate field in evidence packet")
        obj[key] = value
    return obj


def read_packet(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise PacketError("evidence packet must be a regular file")
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise PacketError("evidence packet is too large")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
    except (ValueError, RecursionError) as exc:
        raise PacketError("evidence packet is not valid unambiguous UTF-8 JSON") from exc


def command(args):
    import sys

    try:
        report = compare(read_packet(args.packet))
        if args.private_report is not None:
            fd = os.open(args.private_report, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                json.dump(report, output)
                output.write("\n")
    except (PacketError, OSError) as exc:
        reason = str(exc) if isinstance(exc, PacketError) else "cannot read packet or create private report"
        print(f"gwt-check evidence-conflicts: {reason}", file=sys.stderr)
        return 2
    difference = any(row["readings_disagree"] or row["counts"]["contradiction"] for row in report)
    if any(row["counts"]["ambiguous_attribution"] for row in report):
        print("ambiguous occurrence attribution and a separate difference; review required" if difference
              else "ambiguous occurrence attribution; review required")
        return 4
    if difference:
        print("difference for review")
        return 1
    if not report or any(not row["counts"]["agreement"] for row in report):
        print("insufficient comparable evidence")
        return 3
    print("no detected difference; not proof")
    return 0
