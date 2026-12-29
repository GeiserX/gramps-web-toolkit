"""The floor on the height of a text line: flag, environment, and the warning when there is none."""
import pytest

import gwt_acts


def test_the_flag_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv('GWT_MIN_LINE_PX', '30')
    assert gwt_acts.line_floor(None) == 30
    assert gwt_acts.line_floor(12) == 12
    assert gwt_acts.line_floor(0) == 0


def test_no_floor_anywhere_is_off_and_a_bad_one_is_refused(monkeypatch):
    monkeypatch.delenv('GWT_MIN_LINE_PX', raising=False)
    assert gwt_acts.line_floor(None) == 0
    monkeypatch.setenv('GWT_MIN_LINE_PX', 'many')
    with pytest.raises(ValueError):
        gwt_acts.line_floor(None)


@pytest.mark.parametrize('argv,warned', [([], True), (['--min-line-px', '20'], False)])
def test_an_unchecked_zoom_card_is_said(tmp_path, monkeypatch, capsys, argv, warned):
    monkeypatch.delenv('GWT_MIN_LINE_PX', raising=False)
    path = tmp_path / 'cards.tsv'
    path.write_text('card\tstate\tline_px\nDEMO-1\tverificado-zoom\t40\n', encoding='utf-8')
    gwt_acts.main(['check', str(path), *argv])
    assert ('no floor is set' in capsys.readouterr().err) is warned
