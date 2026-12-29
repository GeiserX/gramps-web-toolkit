"""A quote or a byte order mark in a card sheet must not hide cards. Invented data."""
import gwt_acts


def test_every_card_is_read_and_the_first_column_is_named(tmp_path):
    path = tmp_path / 'cards.tsv'
    path.write_text('\ufefftype\tnote\nbautismo\t"dit Demo\nbautismo\t\n', encoding='utf-8')
    cards = gwt_acts.read_cards(str(path))
    assert [c['type'] for c in cards] == ['bautismo', 'bautismo']
