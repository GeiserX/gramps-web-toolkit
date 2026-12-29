"""A GEDCOM declared ANSI or IBMPC that is really Cyrillic. Names are invented."""
import pytest

from gwt_gedcom.parse import GedcomError, read

NAME = 'Иван /Иванов/'
PLACE = 'Заречье'


def _file(charset, name_bytes, place_bytes=b''):
    parts = [b'0 HEAD', b'1 CHAR ' + charset, b'0 @I1@ INDI', b'1 NAME ' + name_bytes]
    if place_bytes:
        parts += [b'1 BIRT', b'2 PLAC ' + place_bytes]
    return b'\r\n'.join(parts + [b'0 TRLR']) + b'\r\n'


@pytest.mark.parametrize('codec,declared', [('cp1251', b'ANSI'), ('koi8-r', b'ANSI'), ('cp866', b'IBMPC'),
                                             ('iso8859-5', b'ANSI')])
def test_cyrillic_file_with_a_western_header_reads_as_cyrillic_and_names_the_codec(codec, declared):
    g = read(_file(declared, NAME.encode(codec), PLACE.encode(codec)))
    assert g.individuals[0].val('NAME') == NAME
    assert {r['read_as'] for r in g.repairs} == {codec}
    assert len(g.repairs) == 2 and g.repairs[0]['declared'] == declared.decode()


def test_utf8_cyrillic_reads_the_same_with_no_repair():
    g = read(_file(b'UTF-8', NAME.encode()))
    assert g.individuals[0].val('NAME') == NAME and g.repairs == []


def test_cp1252_with_an_accent_stays_cp1252():
    g = read(_file(b'ANSI', 'José /Muñoz/'.encode('cp1252')))
    assert g.individuals[0].val('NAME') == 'José /Muñoz/' and g.repairs == []


def test_charset_argument_overrides_the_header_and_is_reported():
    g = read(_file(b'ANSI', NAME.encode('koi8-r')), charset='koi8-r')
    assert g.individuals[0].val('NAME') == NAME
    assert [r['read_as'] for r in g.repairs] == ['koi8-r']


def test_unknown_charset_is_an_error():
    with pytest.raises(GedcomError):
        read(_file(b'ANSI', b'x'), charset='no-such-codec')


def test_cli_charset_reads_the_file_in_the_named_codec(tmp_path, capsys):
    from gwt_gedcom.cli import main
    path = tmp_path / 'ru.ged'
    path.write_bytes(_file(b'UTF-8', NAME.encode('cp1251')))
    assert main(['audit', str(path), '--charset', 'cp1251', '--json']) == 0
    assert 'cp1251' in capsys.readouterr().out
