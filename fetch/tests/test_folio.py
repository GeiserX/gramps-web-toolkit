"""gwt-fetch folio: the folio a view holds, from the corner the series writes it in."""
import pytest

from gwt_fetch import cli, folio


def test_a_recto_corner_counts_the_leaves_from_the_first_view(capsys):
    """Esquina derecha: la primera vista es el recto del folio 1, la segunda su verso (misma hoja), la tercera el 2."""
    assert cli.main(["folio", "--views", "10-13", "--corner", "top-right", "--first-view", "10"]) == 0
    assert capsys.readouterr().out.split() == ["10", "1", "11", "1", "12", "2", "13", "2"]


def test_a_verso_corner_shifts_the_first_leaf_by_half(capsys):
    """Esquina izquierda: la primera vista es el verso de una hoja que empezo antes, asi que el folio va medio paso por detras."""
    assert cli.main(["folio", "--views", "1-4", "--corner", "top-left"]) == 0
    assert capsys.readouterr().out.split() == ["1", "1", "2", "2", "3", "2", "4", "3"]


def test_two_sides_in_one_view_advance_one_folio_per_view(capsys):
    """Dos caras por vista: cada vista es una hoja entera."""
    assert cli.main(["folio", "--views", "5-8", "--corner", "top-right", "--first-view", "5",
                     "--first-folio", "12", "--leaves", "2"]) == 0
    assert capsys.readouterr().out.split() == ["5", "12", "6", "13", "7", "14", "8", "15"]


def test_a_series_that_starts_at_folio_three_and_a_view_before_it():
    assert folio.folio_of(1, "top-right", first_view=1, first_folio=3) == 3
    assert folio.folio_of(2, "top-right", first_view=1, first_folio=3) == 3
    assert folio.folio_of(3, "top-right", first_view=1, first_folio=3) == 4
    with pytest.raises(SystemExit, match="is before the series starts"):
        folio.folio_of(2, "top-right", first_view=5)


def test_the_views_and_the_corner_are_checked():
    with pytest.raises(SystemExit, match="--views wants views or ranges"):
        cli.main(["folio", "--views", "doce", "--corner", "top-right"])
    with pytest.raises(SystemExit, match="runs backwards"):
        cli.main(["folio", "--views", "9-3", "--corner", "top-right"])
