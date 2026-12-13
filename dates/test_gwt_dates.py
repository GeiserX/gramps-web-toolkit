import copy, datetime, os, sys
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'check'))
import pytest
import gwt_dates as gd

D = datetime.date


@pytest.mark.parametrize('text,want', [
    ('1 vendemiaire an I', D(1792, 9, 22)),
    ('9 thermidor an II', D(1794, 7, 27)),
    ('18 Brumaire an VIII', D(1799, 11, 9)),
    ('14 germinal an 13', D(1805, 4, 4)),
    ('1er vendémiaire an XII', D(1803, 9, 24)),
    ('6 jour complementaire an III', D(1795, 9, 22)),
    ('5 jours complémentaires an II', D(1794, 9, 21)),
    ('10 nivose an XIV', D(1805, 12, 31)),
])
def test_known_days(text, want):
    assert gd.parse_republican(text) == want


def test_every_day_of_the_calendar_round_trips_and_years_have_the_right_length():
    day = D(1792, 9, 22)
    seen = 0
    while day <= gd.LAST_DAY:
        assert gd.to_gregorian(*gd.to_republican(day)) == day
        day += datetime.timedelta(days=1)
        seen += 1
    assert seen == sum(gd.year_length(y) for y in range(1, 14)) + 100  # an XIV ends on day 100
    assert [y for y in range(1, 15) if gd.year_length(y) == 366] == [3, 7, 11]


def test_the_sixth_complementary_day_exists_only_in_a_sextile_year():
    assert gd.to_gregorian(6, 13, 3) == D(1795, 9, 22)
    with pytest.raises(ValueError):
        gd.to_gregorian(6, 13, 4)


@pytest.mark.parametrize('day,month,year', [(0, 1, 1), (31, 1, 1), (6, 13, 1), (1, 1, 0), (1, 1, 15), (11, 4, 14)])
def test_impossible_or_out_of_range_dates_are_refused(day, month, year):
    with pytest.raises(ValueError):
        gd.to_gregorian(day, month, year)


def test_the_calendar_has_no_day_before_or_after_its_span():
    for bad in (D(1792, 9, 21), D(1806, 1, 1)):
        with pytest.raises(ValueError):
            gd.to_republican(bad)


@pytest.mark.parametrize('text,want', [
    ('30 7bre 1812', D(1812, 9, 30)), ('1 8bre 1700', D(1700, 10, 1)), ('2 9bre 1790', D(1790, 11, 2)),
    ('25 Xbre 1801', D(1801, 12, 25)), ('3 mars 1805', D(1805, 3, 3)), ('3 de marzo de 1805', D(1805, 3, 3)),
    ('12 août 1809', D(1809, 8, 12)),
])
def test_written_dates_and_old_style_months(text, want):
    assert gd.parse_gregorian_text(text) == want


@pytest.mark.parametrize('text', ['', '30 7bre', 'x 7bre 1812', '30 smarch 1812', '31 4 1812'])
def test_unreadable_written_dates_are_refused(text):
    with pytest.raises(ValueError):
        gd.parse_gregorian_text(text)


def test_a_day_that_does_not_exist_is_refused():
    with pytest.raises(ValueError):
        gd.parse_gregorian_text('31 septembre 1812')


def test_note_has_the_form_gwt_check_reads_back():
    assert gd.note(D(1805, 4, 4)) == '14 germinal an 13 = 04/04/1805'
    assert gd.note(D(1799, 11, 9)) == '18 brumaire an 8 = 09/11/1799'


def test_cli_prints_one_line_and_exits_2_on_a_bad_date(capsys):
    assert gd.main(['r2g', '14 germinal an XIII']) == 0
    assert capsys.readouterr().out == '1805-04-04\n'
    assert gd.main(['g2r', '1805-04-04']) == 0
    assert capsys.readouterr().out == '14 germinal an XIII\n'
    assert gd.main(['r2g', '31 germinal an XIII']) == 2
    assert 'gwt-dates:' in capsys.readouterr().err
    assert gd.main(['g2r', '1900-01-01']) == 2
    assert gd.main(['r2g', '14 germinal an XIII', '--as-note']) == 0
    assert capsys.readouterr().out == '14 germinal an 13 = 04/04/1805\n'


def test_roman_numerals_cover_every_year():
    assert [gd.roman(y) for y in (1, 4, 9, 14)] == ['I', 'IV', 'IX', 'XIV']
    assert all(gd.ROMAN[gd.roman(y).lower()] == y for y in range(1, 15))


@pytest.mark.parametrize('text', ['14 germinal an 1.3', '1 germinal an 0.1', '1.4 germinal an XIII', '14 germinal an X.III',
                                  '14. germinal an XIII', '14 germinal. an XIII', '14 germinal an XIII.', '14 germinal an'])
def test_dots_inside_the_day_or_the_year_are_refused(text):
    with pytest.raises(ValueError):
        gd.parse_republican(text)


def _check_tree(*notes):
    from gwt_check import selftest
    from gwt_check.tree import Tree
    d = copy.deepcopy(selftest.clean_tree())
    for i, t in enumerate(notes):
        d['notes'].append({**copy.deepcopy(d['notes'][0]), 'handle': f'hN90{i}', 'gramps_id': f'N90{i}',
                           'text': {'_class': 'StyledText', 'string': t, 'tags': []}})
    return Tree(d)


def test_gwt_check_verifies_the_notes_gwt_dates_writes_for_every_regular_day():
    from gwt_check.republican import republican_report
    notes = [
        gd.note(gd.to_gregorian(day, month, year))
        for year in range(1, 15)
        for month in range(1, 13)
        for day in (1, 15, 30)
        if (year, month, day) <= (14, 4, 10)
    ]
    rep = republican_report(_check_tree(*notes))
    assert (len(rep['rows']), rep['differs'], rep['unreadable']) == (len(notes), 0, 0) and len(notes) > 400
    wrong = republican_report(_check_tree('14 germinal an 13 = 05/04/1805'))
    assert wrong['differs'] == 1


def test_gwt_check_does_not_read_complementary_days_at_all():
    """The documented limit: a note for a complementary day is ignored by `gwt-check republican`."""
    from gwt_check.republican import republican_report
    note = gd.note(D(1795, 9, 22))
    assert note.startswith('6 jour complementaire an 3')
    assert republican_report(_check_tree(note))['rows'] == []


@pytest.mark.parametrize('text,want', [
    ('1805-04-04', 'bef 1805-04-04'),
    ('14 germinal an XIII', 'bef 1805-04-04'),
    ('30 7bre 1812', 'bef 1812-09-30'),
    ('3 de marzo de 1805', 'bef 1805-03-03'),
])
def test_bef_marks_an_issue_date_whatever_calendar_it_is_written_in(text, want):
    assert gd.before(text) == want


def test_bef_refuses_what_it_cannot_read():
    with pytest.raises(ValueError):
        gd.before('sometime in spring')
    assert gd.main(['bef', 'sometime in spring']) == 2


def test_age_in_years_gives_the_range_with_both_ends_included():
    # aged 63 on 1850-06-10: the 63rd birthday fell in the year before, so born 1786-06-11 .. 1787-06-10
    assert gd.birth_from_age(D(1850, 6, 10), 63) == 'between 1786-06-11 and 1787-06-10'


def test_age_in_years_months_and_days_gives_one_date_counted_in_that_order():
    assert gd.birth_from_age(D(1850, 6, 10), 63, 2, 5) == '1787-04-05'
    assert gd.birth_from_age(D(1850, 6, 10), 0, None, 3) == '1850-06-07'
    assert gd.birth_from_age(D(1850, 6, 10), 63, 2) == '1787-04-10'


def test_age_across_a_leap_day_is_exact_in_days():
    assert gd.birth_from_age(D(1800, 3, 1), 0, None, 1) == '1800-02-28'
    assert gd.birth_from_age(D(1804, 3, 1), 0, None, 1) == '1804-02-29'


@pytest.mark.parametrize('args', [(D(1804, 2, 29), 1), (D(1850, 3, 31), 0, 1), (D(1850, 6, 10), -1)])
def test_age_refuses_a_day_that_does_not_exist_or_a_negative_age(args):
    with pytest.raises(ValueError):
        gd.birth_from_age(*args)


def test_age_command_prints_and_exits(capsys):
    assert gd.main(['age', '1850-06-10', '--years', '63']) == 0
    assert capsys.readouterr().out.strip() == 'between 1786-06-11 and 1787-06-10'
    assert gd.main(['age', '1804-02-29', '--years', '1']) == 2


@pytest.mark.parametrize('argv', [
    ['age', '1850-06-10', '--years', '1', '--days', '9999999999'],
    ['age', '1850-06-10', '--years', '1', '--months', '9' * 34],
    ['age', '1850-06-10', '--years', '9' * 34],
    ['age', '1850-06-10', '--years', '1850'],
    ['age', '0001-01-05', '--years', '0', '--days', '5'],
    ['age', '1850-06-10', '--years', '0', '--months', '22200'],
])
def test_age_that_leaves_the_calendar_is_refused_with_exit_2_and_no_date(argv, capsys):
    assert gd.main(argv) == 2
    out = capsys.readouterr()
    assert out.out == '' and 'outside the years' in out.err


def test_age_reaching_year_1_is_still_given_and_one_more_year_is_refused():
    assert gd.birth_from_age(D(1850, 6, 10), 1848) == 'between 0001-06-11 and 0002-06-10'
    assert gd.birth_from_age(D(1, 1, 6), 0, None, 5) == '0001-01-01'
    with pytest.raises(ValueError):
        gd.birth_from_age(D(1850, 6, 10), 1849)


def test_fits_says_whether_a_baptism_and_a_stated_age_agree():
    # baptised 1751-01-25 (invented person), buried 1819-03-10 aged "about 68": born 1750-03-11 .. 1751-03-10
    ok, text = gd.fits_age(D(1751, 1, 25), D(1819, 3, 10), 68)
    assert ok and text.startswith('fits')
    ok, text = gd.fits_age(D(1751, 1, 25), D(1819, 3, 10), 60)
    assert not ok and 'days after the baptism' in text
    ok, text = gd.fits_age(D(1751, 1, 25), D(1819, 3, 10), 80)
    assert not ok and 'days before the earliest birth' in text


def test_fits_lags_decide_the_edges():
    # aged 68 on 1819-03-10 means born at the earliest 1750-03-11; a baptism on 1750-03-10 fits only through the death lag
    assert gd.fits_age(D(1750, 3, 10), D(1819, 3, 10), 68, death_lag=3)[0]
    assert gd.fits_age(D(1750, 3, 10), D(1819, 3, 10), 68, death_lag=0)[0] is False
    assert not gd.fits_age(D(1750, 3, 5), D(1819, 3, 10), 68, death_lag=0)[0]
    # a baptism 90 days after a birth that the age puts at the latest end is out with the default lag
    assert not gd.fits_age(D(1751, 6, 8), D(1819, 3, 10), 68)[0]
    assert gd.fits_age(D(1751, 6, 8), D(1819, 3, 10), 68, baptism_lag=120)[0]


def test_fits_with_months_and_days_uses_the_one_date():
    assert gd.fits_age(D(1787, 4, 6), D(1850, 6, 10), 63, 2, 5)[0]
    assert not gd.fits_age(D(1790, 4, 6), D(1850, 6, 10), 63, 2, 5)[0]


def test_fits_command_exit_codes(capsys):
    assert gd.main(['fits', '1751-01-25', '1819-03-10', '--years', '68']) == 0
    assert gd.main(['fits', '1751-01-25', '1819-03-10', '--years', '60']) == 1
    assert gd.main(['fits', '1751-01-25', '1819-03-10', '--years', '68', '--death-lag', '-1']) == 2
    assert gd.main(['fits', '1751-01-25', '1819-02-30', '--years', '68']) == 2


@pytest.mark.parametrize('text,want', [
    ('mars 1683', '1683-03'), ('auril 1683', '1683-04'), ('May 1683', '1683-05'), ('avril 1683', '1683-04'),
    ('1681', '1681'), ('  1682 ', '1682'), ('7bre 1683', '1683-09'), ('Juin, 1683', '1683-06'),
])
def test_page_headers(text, want):
    assert gd.parse_header(text) == want


@pytest.mark.parametrize('bad', ['', 'mars', 'mars 83', '12 mars 1683', 'mars 1683 156', 'foo 1683', 'mars juin 1683', '0999', '2101', 'mars 3000', '01683'])
def test_a_page_header_that_is_not_month_and_year_is_refused(bad):
    with pytest.raises(ValueError):
        gd.parse_header(bad)


def test_header_command(capsys):
    assert gd.main(['header', 'auril 1683']) == 0
    assert capsys.readouterr().out.strip() == '1683-04'
    assert gd.main(['header', '12 mars 1683']) == 2


@pytest.mark.parametrize('child,lag,want', [
    ('1881', '0-3', 'between 1878 and 1881'),
    ('1881-05-02', '0-3', 'between 1878 and 1881'),
    ('1881', '1-3', 'between 1878 and 1880'),
    ('1700', '2-2', 'between 1698 and 1698'),
])
def test_marriage_window(child, lag, want):
    assert gd.marriage_window(child, lag) == want


def test_marriage_window_default_lag_is_zero_to_three_years():
    assert gd.marriage_window('1881') == 'between 1878 and 1881'


@pytest.mark.parametrize('child', ['', '81', '0999', 'abcd', '1881/05', '18810502', '1881-W01-1'])
def test_marriage_window_refuses_what_is_not_a_year_or_iso_date(child):
    with pytest.raises(ValueError):
        gd.marriage_window(child)


@pytest.mark.parametrize('lag', ['3', '3-1', 'a-b', '0-21', '', '-3'])
def test_marriage_window_refuses_a_bad_lag(lag):
    with pytest.raises(ValueError):
        gd.marriage_window('1881', lag)


def test_marriage_command(capsys):
    assert gd.main(['marriage', '--first-child', '1881']) == 0
    assert capsys.readouterr().out.strip() == 'between 1878 and 1881'
    assert gd.main(['marriage', '--first-child', '1881', '--lag', '9-1']) == 2


def test_first_of_month_written_1er_or_1e():
    import datetime
    assert gd.parse_gregorian_text('1er mars 1805') == datetime.date(1805, 3, 1)
    assert gd.parse_gregorian_text('1e mai 1700') == datetime.date(1700, 5, 1)


def test_marriage_window_refuses_a_malformed_full_date():
    import pytest
    with pytest.raises(ValueError):
        gd.marriage_window('1812-13-01')
    with pytest.raises(ValueError):
        gd.marriage_window('1812x05')
    assert gd.marriage_window('1812-05-06') == gd.marriage_window('1812')


@pytest.mark.parametrize('opts', [
    ['--years', '-1'],
    ['--years', '2', '--baptism-lag', '10000000000'],
    ['--years', '2', '--death-lag', '9999999'],
])
def test_bad_ages_and_overflowing_lags_do_not_produce_matches(opts, capsys):
    assert gd.main(['fits', '1800-01-01', '1802-01-01', *opts]) == 2
    assert capsys.readouterr().out == ''


def test_page_header_normalizes_non_ascii_year_digits():
    assert gd.parse_header('mars ١٦٨٣') == '1683-03'
    assert gd.parse_header('١٦٨٣') == '1683'


def test_fits_applies_death_lag_before_month_subtraction_and_excludes_calendar_gaps():
    # Death up to 3 days before 1850-03-01 can be 1850-02-26..28 or 1850-03-01 -> births Jan 26..28 or Feb 1.
    assert gd.fits_age(D(1850, 1, 28), D(1850, 3, 1), 0, months=1, baptism_lag=0, death_lag=3)[0]
    assert not gd.fits_age(D(1850, 1, 28), D(1850, 3, 1), 0, months=1, baptism_lag=0, death_lag=0)[0]
    # Jan 29..31 fall in the gap between Feb 28 - 1 month (Jan 28) and Mar 1 - 1 month (Feb 1).
    assert not gd.fits_age(D(1850, 1, 29), D(1850, 3, 1), 0, months=1, baptism_lag=0, death_lag=3)[0]
    assert gd.main(['fits', '1850-01-28', '1850-03-01', '--years', '0', '--months', '1', '--baptism-lag', '0', '--death-lag', '3']) == 0
    assert gd.main(['fits', '1850-01-29', '1850-03-01', '--years', '0', '--months', '1', '--baptism-lag', '0', '--death-lag', '3']) == 1
