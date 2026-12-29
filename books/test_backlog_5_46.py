import pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gwt_book_queue as Q
import gwt_books as B


def test_per_person_keeps_the_first_folio_of_each():
    ready = [{'persona': 'I1,I2', 'vista': 1}, {'persona': 'I2,I3', 'vista': 2}]
    assert [(p, r['vista']) for p, r in Q.per_person(ready)] == [('I1', 1), ('I2', 1), ('I3', 2)]


def test_an_index_names_the_volume_it_describes(tmp_path):
    sheet = tmp_path / 'books.tsv'
    sheet.write_text('book\tdescribes\nDEMO-IDX\tDEMO-TOME\nDEMO-TOME\t\n', encoding='utf-8')
    for book in ('DEMO-IDX', 'DEMO-TOME'):
        assert B.index_links(str(sheet), book) == ['Index DEMO-IDX describes volume DEMO-TOME']
