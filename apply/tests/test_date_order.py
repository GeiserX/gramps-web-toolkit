"""No year 0, and no range or span that ends before it starts, reaches the tree."""

import pytest

from gwt_apply.dates import CAL_FRENCH, MOD_RANGE, MOD_SPAN, DateError, parse_date
from gwt_apply.ops import validate


@pytest.mark.parametrize("text", ["0", "0000", "0-05", "0000-05-12", "abt 0", "est 0", "julian 0", "bet 0 and 1800",
                                  "from 1800 to 0"])
def test_there_is_no_year_zero(text):
    with pytest.raises(DateError, match="there is no year 0"):
        parse_date(text)


@pytest.mark.parametrize("text", ["fr 0", "french 0", "french 0-01", "french 0-01-01", "french bet 0 and 2"])
def test_the_french_calendar_starts_in_year_1(text):
    with pytest.raises(DateError, match="the French Republican calendar starts in year 1"):
        parse_date(text)


@pytest.mark.parametrize("text", [
    "bet 1850 and 1800", "between 1850 and 1800", "from 1850 to 1800", "est bet 1850 and 1849",
    "bet 1850-06 and 1850-05", "from 1850-06-02 to 1850-06-01", "bet 1850-03-12 and 1850-02", "from 1850-01 to 1849",
    "julian from 1700-03-01 to 1700-02-29",
    "french from 4-01 to 3-13", "french from an III-13-06 to an III-13-05", "french bet 3-13-01 and 3-12-30",
])
def test_a_range_or_span_that_ends_before_it_starts_is_refused(text):
    with pytest.raises(DateError, match="^the range ends before it starts$"):
        parse_date(text)


@pytest.mark.parametrize("text, dateval", [
    ("bet 1850 and 1850", [0, 0, 1850, False, 0, 0, 1850, False]),
    ("bet 1850-04-12 and 1850-04-12", [12, 4, 1850, False, 12, 4, 1850, False]),
    ("bet 1850-06-20 and 1851-05-10", [20, 6, 1850, False, 10, 5, 1851, False]),  # an earlier month of a later year
    ("bet 1850-03-12 and 1850-03", [12, 3, 1850, False, 0, 3, 1850, False]),      # the end covers all of March
    ("bet 1850-03 and 1850-03-01", [0, 3, 1850, False, 1, 3, 1850, False]),
    ("bet 1850-12-31 and 1850", [31, 12, 1850, False, 0, 0, 1850, False]),
    ("bet 1850 and 1850-01-01", [0, 0, 1850, False, 1, 1, 1850, False]),
])
def test_a_range_in_order_keeps_its_two_ends(text, dateval):
    d = parse_date(text)
    assert (d["modifier"], d["dateval"]) == (MOD_RANGE, dateval)


@pytest.mark.parametrize("text, dateval", [
    ("french from 3-12-30 to 3-13-06", [30, 12, 3, False, 6, 13, 3, False]),  # an III has six extra days
    ("french from 4-13-01 to 4-13-05", [1, 13, 4, False, 5, 13, 4, False]),   # an IV has five
    ("french from 3-13 to 4-01", [0, 13, 3, False, 0, 1, 4, False]),
    ("french from an III-13-06 to an III", [6, 13, 3, False, 0, 0, 3, False]),
])
def test_the_extra_days_of_a_french_year_come_after_its_twelfth_month(text, dateval):
    d = parse_date(text)
    assert (d["calendar"], d["modifier"], d["dateval"]) == (CAL_FRENCH, MOD_SPAN, dateval)


def test_a_day_that_is_not_there_is_named_before_the_order_of_the_range():
    for text in ("bet 1850-02-31 and 1800", "french from 4-13-06 to 3-01"):
        with pytest.raises(DateError, match="that month has no day"):
            parse_date(text)


@pytest.mark.parametrize("date, why", [("0", "there is no year 0"), ("bet 1850 and 1800", "the range ends before it starts")])
def test_a_list_with_such_a_date_is_refused_before_any_request(date, why):
    errors = validate([{"op": "add_event", "key": "e", "ruling": "r", "type": "Birth", "person": "I0001", "date": date}])
    assert len(errors) == 1 and why in errors[0] and "'e'" in errors[0]
