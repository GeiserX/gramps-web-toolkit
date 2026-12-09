#!/usr/bin/env python3
"""Tests for gwt-trees plan. Every person and place is invented."""
import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_trees as T


def person(pid, given, sur, birth=None, death=None, place='', private=False, private_key=True, surnames=None):
    p = {'gramps_id': pid, 'handle': 'h-' + pid,
         'primary_name': {'first_name': given,
                          'surname_list': [{'surname': x} for x in surnames] if surnames is not None
                          else ([{'surname': sur}] if sur else [])}}
    if private_key:
        p['private'] = private
    if birth:
        p['birth'] = {'date': str(birth), 'place': place}
    if death:
        p['death'] = {'date': str(death)}
    return p


def dump(*people):
    return {'objects': {'people': list(people), 'families': [], 'events': [], 'citations': [], 'notes': []}}


PEOPLE = dump(
    person('I1', 'Tomas', 'Brin', birth=1859, death=1901, place='Villa Inventada'),
    person('I2', 'Ana', 'Brin', birth=1930, private=True),
    person('I3', 'Sinapellido', '', death=1900),
    person('I4', 'Pepa', 'Dolores', birth=1880),
)


def write(tmp_path, d):
    path = os.path.join(tmp_path, 'dump.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(d, f)
    return path


def run(capsys, argv):
    code = T.main(argv)
    out, err = capsys.readouterr()
    return code, [json.loads(x) for x in out.splitlines() if x.strip()], err


def plan(capsys, tmp_path, args, d=None):
    path = write(tmp_path, PEOPLE if d is None else d)
    return run(capsys, ['plan', '--dump', path] + args)


def test_rows_per_site_and_variant(capsys, tmp_path):
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1'])
    assert code == 0 and err == ''
    sites = [r['site'] for r in rows]
    variants = [r['variant'] for r in rows if r['site'] == 'wikitree']
    assert len(variants) >= 2  # brin and the b/v swap vrin
    assert variants[0] == 'brin'
    assert 'vrin' in variants
    for site in T.SITES:
        assert [r['variant'] for r in rows if r['site'] == site] == variants
    assert all(r['person'] == 'I1' and r['name'] == 'Tomas Brin' for r in rows)
    assert all(r['birth_year'] == 1859 and r['death_known'] is True for r in rows)
    assert all(r['place'] == 'Villa Inventada' for r in rows)
    assert all(r['surname'] == 'Brin' for r in rows)


def test_wikitree_url_shape(capsys, tmp_path):
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'I1', '--sites', 'wikitree'])
    url = rows[0]['url']
    assert url.startswith('https://api.wikitree.com/api.php?')
    assert 'action=searchPerson' in url and 'FirstName=Tomas' in url and 'LastName=brin' in url
    assert 'DateOfBirth=1859' in url and 'IsLiving' in url


def test_wikitree_url_without_year(capsys, tmp_path):
    d = dump(person('I9', 'Tomas', 'Brin', death=1901))
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'I9', '--sites', 'wikitree'], d=d)
    assert 'DateOfBirth' not in rows[0]['url']
    assert rows[0]['birth_year'] is None


def test_myheritage_url_shape(capsys, tmp_path):
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'I1', '--sites', 'myheritage'])
    url = rows[0]['url']
    assert '/research' in url and 'qname=' in url and 'ey.1859' in url


def test_geneanet_and_familysearch_are_queries(capsys, tmp_path):
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'I1', '--sites', 'geneanet,familysearch'])
    for r in rows:
        assert 'url' not in r and r['note']
        assert r['query']['surname'] == r['variant'] and r['query']['given'] == 'Tomas'
    fs = [r for r in rows if r['site'] == 'familysearch'][0]
    assert fs['query']['birth_year'] == 1859 and fs['query']['place'] == 'Villa Inventada'
    assert 'robots' in fs['note']


def test_query_omits_an_empty_place(capsys, tmp_path):
    d = dump(person('I8', 'Tomas', 'Brin', birth=1859, death=1901))
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'I8', '--sites', 'geneanet,familysearch'], d=d)
    assert rows and all('place' not in r['query'] for r in rows)
    assert all('place' not in r for r in rows)


def test_death_known_false_without_death(capsys, tmp_path):
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'I4', '--sites', 'wikitree'])
    assert rows and all(r['death_known'] is False for r in rows)


THIS_YEAR = datetime.date.today().year


def test_possibly_living_is_skipped_by_default(capsys, tmp_path):
    d = dump(person('I5', 'Joven', 'Brin', birth=THIS_YEAR - 50),
             person('I6', 'Sinfecha', 'Brin'))
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I5,I6'], d=d)
    assert code == 0 and rows == [] and 'possibly living' in err


def test_include_possibly_living_plans_them(capsys, tmp_path):
    d = dump(person('I5', 'Joven', 'Brin', birth=THIS_YEAR - 50))
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I5', '--sites', 'wikitree',
                                              '--include-possibly-living'], d=d)
    assert code == 0 and rows and all(r['death_known'] is False for r in rows)


def test_old_enough_without_death_is_planned(capsys, tmp_path):
    d = dump(person('I7', 'Abuela', 'Brin', birth=THIS_YEAR - 120))
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I7', '--sites', 'wikitree'], d=d)
    assert code == 0 and rows and err == ''


def test_missing_private_key_counts_as_private(capsys, tmp_path):
    d = dump(person('I9', 'Dudoso', 'Brin', birth=1859, death=1901, private_key=False))
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I9'], d=d)
    assert code == 0 and rows == [] and 'private' in err


def test_private_person_is_never_planned(capsys, tmp_path):
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I2'])
    assert code == 0 and rows == [] and 'private' in err


def test_no_surname_is_skipped(capsys, tmp_path):
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I3'])
    assert code == 0 and rows == [] and 'no surname' in err


def test_unknown_person_exits_2(capsys, tmp_path):
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1,I77'])
    assert code == 2 and 'I77' in err
    assert rows == [] or all(r['person'] == 'I1' for r in rows)


def test_unknown_site_exits_2(capsys, tmp_path):
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1', '--sites', 'wikitree,ancestry'])
    assert code == 2 and 'ancestry' in err and rows == []


def test_sites_subset(capsys, tmp_path):
    code, rows, _ = plan(capsys, tmp_path, ['--persons', 'I1', '--sites', 'wikitree'])
    assert code == 0 and {r['site'] for r in rows} == {'wikitree'}


def test_bad_dump_exits_2(capsys, tmp_path):
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1'], d={'hello': 1})
    assert code == 2 and 'not a gwt-check dump' in err


def test_max_variants_caps_the_spellings(capsys, tmp_path):
    code, rows, _ = plan(capsys, tmp_path, ['--persons', 'I1', '--sites', 'wikitree', '--max-variants', '1'])
    assert code == 0 and [r['variant'] for r in rows] == ['brin']


def test_max_variants_zero_exits_2(capsys, tmp_path):
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1', '--max-variants', '0'])
    assert code == 2 and '--max-variants' in err and rows == []


def test_compound_surname_searches_each_surname(capsys, tmp_path):
    d = dump(person('IA', 'Maria', '', birth=1859, death=1901, surnames=['Tevar', 'Asensio']),
             person('IB', 'Josefa', '', birth=1859, death=1901, surnames=['Tevar Asensio']))
    for pid in ('IA', 'IB'):
        _, rows, _ = plan(capsys, tmp_path, ['--persons', pid, '--sites', 'wikitree', '--max-variants', '1'], d=d)
        assert [r['surname'] for r in rows] == ['Tevar', 'Asensio']
        assert [r['variant'] for r in rows] == ['tevar', 'asensio']


def test_particles_are_not_searched(capsys, tmp_path):
    d = dump(person('IC', 'Ana', '', birth=1859, death=1901, surnames=['de la Rosa']))
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'IC', '--sites', 'wikitree', '--max-variants', '1'], d=d)
    assert [r['surname'] for r in rows] == ['Rosa']
