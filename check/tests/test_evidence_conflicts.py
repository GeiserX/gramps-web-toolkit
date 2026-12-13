import json
import os
import stat

import pytest

from gwt_check import cli
from gwt_check.evidence_conflicts import PacketError, compare, read_packet


def reading(event, value=None, *, role=None, fact="mother_name", source="original", state="literal", target=1, doc=1, occurrence=1):
    default_role = {"birth": "child", "baptism": "child", "marriage": "partner_a",
                    "death": "deceased", "burial": "deceased"}
    return dict(event=event, role=role or default_role.get(event, "unknown"), fact=fact, subject=target,
                document=doc, occurrence=occurrence, value=value, source=source, state=state)


def packet(*rows, recorded="Zorvalo", field="mother_name"):
    return {"version": 1, "claims": [{"field": field, "subject": 1, "occurrence": 1, "recorded": recorded, "readings": list(rows)}]}


def test_marriage_and_death_disagree_without_promoting_index():
    out, = compare(packet(reading("marriage", "Zorvalo", source="index"), reading("death", "Quirell", doc=2)))
    assert out["readings"] == [
        {"reading": 1, "source": "index", "event": "marriage", "outcome": "agreement"},
        {"reading": 2, "source": "original", "event": "death", "outcome": "contradiction"},
    ]
    assert out["readings_disagree"] and out["comparable_documents"] == 2
    assert "Quirell" not in json.dumps(out) and "Zorvalo" not in json.dumps(out)


@pytest.mark.parametrize("event,field,non_literal", [("baptism", "birth_date", None), ("burial", "death_date", None)])
def test_containing_act_date_is_not_the_attributed_date(event, field, non_literal):
    out, = compare(packet(reading(event, "1803", fact=non_literal), reading(event, "1800", fact=field),
                          recorded="1800", field=field))
    assert [r["outcome"] for r in out["readings"]] == ["unknown", "agreement"]
    assert not out["readings_disagree"]
    assert compare(packet(reading(event, "1803", fact=field), recorded="1800", field=field))[0]["counts"]["contradiction"] == 1


def test_person_and_role_have_to_match():
    out, = compare(packet(reading("marriage", "Quirell", role="partner_b", target=2),
                          reading("marriage", "Brineda", role="unknown"),
                          reading("death", "Brineda", role="mentioned", doc=2),
                          reading("death", "Brineda", target=3, doc=3),
                          reading("marriage", "Zorvalo", role="partner_a"),
                          reading("death", "Zorvalo", role="deceased", doc=2)))
    assert [r["outcome"] for r in out["readings"]] == ["unknown"] * 4 + ["agreement"] * 2
    assert not out["readings_disagree"]


def test_nonstatements_and_unknown_provenance_do_not_create_disagreements():
    out, = compare(packet(reading("death", state="silent"), reading("birth", state="unknown", doc=2),
                          reading("marriage", "Brineda", source="unknown", doc=3), reading("baptism", "Zorvalo", doc=4)))
    assert [r["outcome"] for r in out["readings"]] == ["silent", "unknown", "unknown", "agreement"]
    assert not out["readings_disagree"]


def test_two_readings_of_one_document_are_one_document_not_independent_evidence():
    out, = compare(packet(reading("marriage", "Zorvalo", source="index"),
                          reading("marriage", "Quirell"), recorded=None))
    assert out["counts"]["unknown"] == 2 and out["readings_disagree"]
    assert out["comparable_documents"] == 1


@pytest.mark.parametrize("row", [reading("death", "Quirell", state="silent"),
                                 reading("marriage", " "), reading("Brineda", "Quirell")])
def test_reject_malformed_readings_without_echo(row):
    with pytest.raises(PacketError):
        compare(packet(row))


def test_cli_private_details_are_opt_in_and_existing_output_is_preserved(tmp_path, capsys):
    p = tmp_path / "Brineda.json"
    private = tmp_path / "private.json"
    p.write_text(json.dumps(packet(reading("burial", "Quirell"))), encoding="utf-8")
    assert cli.main(["evidence-conflicts", str(p), "--private-report", str(private)]) == 1
    assert capsys.readouterr().out == "difference for review\n"
    assert json.loads(private.read_text())[0]["counts"]["contradiction"] == 1
    assert stat.S_IMODE(private.stat().st_mode) == 0o600
    assert cli.main(["evidence-conflicts", str(p), "--private-report", str(private)]) == 2
    assert json.loads(private.read_text())[0]["counts"]["contradiction"] == 1
    p.write_text(json.dumps(packet(reading("death", state="silent"))), encoding="utf-8")
    assert cli.main(["evidence-conflicts", str(p)]) == 3
    assert "insufficient" in capsys.readouterr().out
    p.write_text(json.dumps(packet(reading("birth", "Zorvalo"))), encoding="utf-8")
    assert cli.main(["evidence-conflicts", str(p)]) == 0
    p.write_text('{"version": 1, "version": 1, "claims": []}', encoding="utf-8")
    assert cli.main(["evidence-conflicts", str(p)]) == 2
    assert "Brineda" not in capsys.readouterr().err


def test_nonregular_packet_is_rejected(tmp_path):
    path = tmp_path / 'pipe'
    os.mkfifo(path)
    with pytest.raises(PacketError, match="regular file"):
        read_packet(path)


def test_duplicate_document_roles_do_not_allow_both_partners_to_be_same_person():
    with pytest.raises(PacketError, match="inconsistent principal or role"):
        compare(packet(reading("marriage", "Zorvalo", role="partner_a"),
                       reading("marriage", "Quirell", role="partner_b")))


@pytest.mark.parametrize("field,value_a,value_b", [("marriage_date", "1800", "1810"),
                                                    ("marriage_place", "Zorvalo", "Quirell")])
def test_distinct_marriages_are_not_conflicts_but_same_occurrence_can_disagree(field, value_a, value_b):
    first = reading("marriage", value_a, fact=field, doc=41)
    second = reading("marriage", value_b, fact=field, doc=42)
    out, = compare(packet(first, second | {"occurrence": 2}, second | {"occurrence": None},
                          recorded=value_a, field=field))
    assert [r["outcome"] for r in out["readings"]] == ["agreement", "unknown", "unknown"]
    assert out["comparable_documents"] == 1 and not out["readings_disagree"]
    out, = compare(packet(first, second, recorded=None, field=field))
    assert out["comparable_documents"] == 2 and out["readings_disagree"]


def test_conflicting_explicit_occurrences_of_one_act_are_ambiguous(tmp_path, capsys):
    first = reading("marriage", "1800", source="index", fact="marriage_date", doc=41)
    second = reading("marriage", "1810", fact="marriage_date", doc=41, occurrence=2)
    data = packet(first, second, recorded="1800", field="marriage_date")
    row, = compare(data)
    assert row["counts"]["ambiguous_attribution"] == 2 and row["comparable_documents"] == 0
    assert row["counts"]["agreement"] == 0
    p = tmp_path / "packet.json"
    p.write_text(json.dumps(data))
    assert cli.main(["evidence-conflicts", str(p)]) == 4
    assert capsys.readouterr().out == "ambiguous occurrence attribution; review required\n"
    row, = compare(packet(first, second | {"cited_separately": True}, recorded="1800", field="marriage_date"))
    assert row["counts"]["ambiguous_attribution"] == 0 and row["counts"]["agreement"] == 1


def test_birth_cited_in_marriage_does_not_assign_marriage_occurrence():
    main = packet(reading("marriage", "1800", fact="marriage_date", doc=41), recorded="1800", field="marriage_date")
    birth = packet(reading("marriage", "1775", fact="birth_date", doc=41, occurrence=2), recorded="1775", field="birth_date")
    birth["claims"][0]["occurrence"] = 2
    main["claims"].extend(birth["claims"])
    assert [r["counts"]["agreement"] for r in compare(main)] == [1, 1]


@pytest.mark.parametrize("source,state,occurrence,value,expected", [
    ("unknown", "unknown", None, None, "unknown"),
    ("original", "silent", 1, None, "silent"),
    ("original", "literal", None, "1800", "unknown"),
])
def test_explicit_attribution_conflict_leaves_third_reading_unchanged(tmp_path, capsys, source, state,
                                                                  occurrence, value, expected):
    first = reading("marriage", "1800", source="index", fact="marriage_date", doc=41)
    second = reading("marriage", "1810", fact="marriage_date", doc=41, occurrence=2)
    third = reading("marriage", value, source=source, state=state, fact="marriage_date", doc=41, occurrence=occurrence)
    data = packet(first, second, third, recorded="1800", field="marriage_date")
    row, = compare(data)
    assert [x["outcome"] for x in row["readings"]] == ["ambiguous_attribution", "ambiguous_attribution", expected]
    assert row["counts"]["agreement"] == 0 and row["comparable_documents"] == 0
    p = tmp_path / "packet.json"
    p.write_text(json.dumps(data))
    assert cli.main(["evidence-conflicts", str(p)]) == 4
    assert capsys.readouterr().out == "ambiguous occurrence attribution; review required\n"


def test_cli_reports_ambiguity_and_separate_difference_without_values(tmp_path, capsys):
    first = reading("marriage", "1800", source="index", fact="marriage_date", doc=41)
    second = reading("marriage", "1810", fact="marriage_date", doc=41, occurrence=2)
    data = packet(first, second, recorded="1800", field="marriage_date")
    other = packet(reading("death", "Quirell", doc=42), recorded="Zorvalo")
    data["claims"].extend(other["claims"])
    p = tmp_path / "packet.json"
    p.write_text(json.dumps(data))
    assert cli.main(["evidence-conflicts", str(p)]) == 4
    assert capsys.readouterr().out == "ambiguous occurrence attribution and a separate difference; review required\n"


def test_packet_size_is_checked_before_json_parsing(tmp_path):
    from gwt_check.evidence_conflicts import MAX_BYTES
    path = tmp_path / "readings.json"
    raw = json.dumps(packet(reading("death", "Quirell"))).encode()
    path.write_bytes(raw.ljust(MAX_BYTES, b" "))
    assert read_packet(path)["version"] == 1
    path.write_bytes(raw.ljust(MAX_BYTES + 1, b" "))
    with pytest.raises(PacketError, match="too large"):
        read_packet(path)


def test_document_number_has_one_event_type():
    with pytest.raises(PacketError, match="two event types"):
        compare(packet(reading("birth", "Zorvalo"), reading("death", "Zorvalo")))


@pytest.mark.parametrize("version", [True, 2])
def test_only_integer_version_one_is_supported(version):
    with pytest.raises(PacketError, match="version"):
        compare(dict(packet(reading("death", "Zorvalo")), version=version))


def test_assertion_length_limit():
    assert compare(packet(reading("death", "X" * 256)))
    with pytest.raises(PacketError, match="assertion"):
        compare(packet(reading("death", "X" * 257)))
