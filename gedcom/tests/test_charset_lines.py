"""Encoding headers with real GEDCOM line breaks. Names are invented."""
import pytest

from gwt_gedcom.parse import read


NAME = 'Nílo /Zõrval/'
NAME_BYTES = {'UTF-8':NAME.encode(), 'ANSI':NAME.encode('cp1252'), 'ANSEL':b'N\xe2ilo /Z\xe4orval/',
              'MACINTOSH':NAME.encode('mac_roman')}


@pytest.mark.parametrize('line_end',[b'\r',b'\n',b'\r\n'],ids=['CR','LF','CRLF'])
@pytest.mark.parametrize('charset',list(NAME_BYTES))
def test_reads_declared_encodings_and_correct_accents_for_each_line_end(line_end,charset):
    parts = [b'0 HEAD',b'1 GEDC',b'2 VERS 5.5.1',b'  1\tCHAR\t' + charset.encode() + b' ',
             b'0 @I901@ INDI', b'1 NAME '+NAME_BYTES[charset], b'0 TRLR']
    g=read(line_end.join(parts)+line_end)
    assert g.declared==charset
    assert g.individuals[0].val('NAME')==NAME
    assert g.repairs==[]


def test_inline_and_broken_char_strings_are_not_the_header():
    g=read(b'0 HEAD\r1 NOTE see 1 CHAR ANSEL in the manual\r1 CHAR\r ANSEL\r1 CHAR UTF-8\r0 TRLR\r')
    assert g.declared=='UTF-8'


@pytest.mark.parametrize('blank',[b'1 CHAR  ',b'1 CHAR\t \t',b'1 CHAR  \xa0 '])
def test_blank_declaration_cannot_shadow_a_later_valid_header_value(blank):
    g = read(b'\r'.join([b'0 HEAD',blank,b'1 CHAR MACINTOSH',b'0 @I901@ INDI',
                         b'1 NAME '+NAME_BYTES['MACINTOSH'],b'0 TRLR']))
    assert (g.declared,g.individuals[0].val('NAME'),g.repairs)==('MACINTOSH',NAME,[])


@pytest.mark.parametrize('parts',[
    [b'0 HEAD',b'1 GEDC',b'2 VERS 5.5.1',b'0 @I901@ INDI',b'1 CHAR MACINTOSH'],
    [b'0 HEAD',b'2 CHAR MACINTOSH',b'0 @I901@ INDI'],
    [b'0 @I901@ INDI',b'1 CHAR MACINTOSH'],
])
def test_only_header_level_one_can_declare_charset(parts):
    g = read(b'\r'.join(parts+[b'1 NAME '+NAME_BYTES['ANSI'],b'0 TRLR']))
    assert (g.declared,g.individuals[0].val('NAME'))==('(none)',NAME)


def test_mislabeled_unicode_diagnostic_points_to_the_selected_declaration():
    g=read(b'0 HEAD\r1 CHAR  \r1 CHAR UNICODE\r0 TRLR\r')
    assert g.declared=='UNICODE'
    assert [(r['line'],r['declared']) for r in g.repairs]==[(3,'UNICODE')]
