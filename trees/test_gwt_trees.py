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
    assert 'BirthDate=1859' in url and 'DateOfBirth' not in url and 'IsLiving' in url


def test_wikitree_url_without_year(capsys, tmp_path):
    d = dump(person('I9', 'Tomas', 'Brin', death=1901))
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'I9', '--sites', 'wikitree'], d=d)
    assert 'BirthDate=' not in rows[0]['url'] and 'DateOfBirth' not in rows[0]['url']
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
    d = dump(person('IA', 'Maria', '', birth=1859, death=1901, surnames=['Binol', 'Gadro']),
             person('IB', 'Josefa', '', birth=1859, death=1901, surnames=['Binol Gadro']))
    for pid in ('IA', 'IB'):
        _, rows, _ = plan(capsys, tmp_path, ['--persons', pid, '--sites', 'wikitree', '--max-variants', '1'], d=d)
        assert [r['surname'] for r in rows] == ['Binol', 'Gadro']
        assert [r['variant'] for r in rows] == ['binol', 'gadro']


def test_particles_are_not_searched(capsys, tmp_path):
    d = dump(person('IC', 'Ana', '', birth=1859, death=1901, surnames=['de la Rosa']))
    _, rows, _ = plan(capsys, tmp_path, ['--persons', 'IC', '--sites', 'wikitree', '--max-variants', '1'], d=d)
    assert [r['surname'] for r in rows] == ['Rosa']


# --- verdict -----------------------------------------------------------------

def plan_file(tmp_path, *rows):
    path = os.path.join(tmp_path, 'plan.jsonl')
    with open(path, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r) + '\n')
    return path


def prow(pid, name, year=None, place='', given=None, surnames=None):
    # given/surnames default to a plain split for convenience; the tests that exercise particles or
    # compound given names pass the real tree values, as plan prints them
    parts = name.split()
    r = {'person': pid, 'name': name, 'site': 'geneanet', 'variant': parts[-1],
         'given': parts[0] if given is None else given,
         'surnames': parts[1:] if surnames is None else surnames}
    if year is not None:
        r['birth_year'] = year
    if place:
        r['place'] = place
    return r


def hits_file(tmp_path, *hits):
    path = os.path.join(tmp_path, 'hits.jsonl')
    with open(path, 'w', encoding='utf-8') as f:
        for h in hits:
            f.write(json.dumps(h) + '\n')
    return path


def verdict(capsys, tmp_path, rows, hits=None, wikitree=None):
    argv = ['verdict', '--plan', plan_file(tmp_path, *rows)]
    if hits is not None:
        argv += ['--hits', hits_file(tmp_path, *hits)]
    if wikitree:
        argv += ['--wikitree'] + wikitree
    return run(capsys, argv)


def test_verdict_no_input_exits_2(capsys, tmp_path):
    # without --hits or --wikitree there is nothing to judge; an empty answer says nobody searched,
    # not that nobody has the person
    code, rows, err = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)])
    assert code == 2 and rows == [] and 'nothing to judge' in err


def test_verdict_no_hits_for_a_person_is_nuevo(capsys, tmp_path):
    hit = {'person': 'I1', 'site': 'wikitree', 'name': 'Tomas Brin', 'birth_year': 1859, 'url': 'w1'}
    code, rows, err = verdict(capsys, tmp_path,
                              [prow('I1', 'Tomas Brin', 1859), prow('I2', 'Ana Soler', 1760)], hits=[hit])
    assert code == 0
    assert rows[1] == {'person': 'I2', 'name': 'Ana Soler', 'verdict': 'nuevo', 'same': [], 'doubtful': []}
    assert '1 nuevo' in err


def test_verdict_consta_same_name_and_year(capsys, tmp_path):
    hit = {'person': 'I1', 'site': 'wikitree', 'name': 'Tomas Brin', 'birth_year': 1861,
           'place': 'Villa Inventada', 'url': 'https://example.test/tree/1'}
    code, rows, err = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859, 'Villa Inventada')], hits=[hit])
    assert code == 0
    assert rows[0]['verdict'] == 'consta' and rows[0]['same'] == ['https://example.test/tree/1']
    assert '1 consta' in err


def test_verdict_name_subset_both_ways(capsys, tmp_path):
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Maria Dolores Binol', 'birth_year': 1880, 'url': 'g1'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Maria Binol', 1880)], hits=[hit])
    assert rows[0]['verdict'] == 'consta'
    hit2 = {'person': 'I2', 'site': 'geneanet', 'name': 'Ana Brin', 'birth_year': 1900, 'url': 'g2'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I2', 'Ana Maria Brin', 1900)], hits=[hit2])
    assert rows[0]['verdict'] == 'consta'


def test_verdict_different_name_ignored(capsys, tmp_path):
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Pedro Soler', 'birth_year': 1859, 'url': 'g1'}
    code, rows, err = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], hits=[hit])
    assert code == 0 and rows[0]['verdict'] == 'nuevo'


def test_verdict_year_slack_edge(capsys, tmp_path):
    for delta, want in ((2, 'consta'), (3, 'dudoso')):
        hit = {'person': 'I1', 'site': 'wikitree', 'name': 'Tomas Brin', 'birth_year': 1859 + delta, 'url': 'w'}
        code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], hits=[hit])
        assert rows[0]['verdict'] == want, (delta, rows)


def test_verdict_missing_year_is_doubtful(capsys, tmp_path):
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Tomas Brin', 'url': 'g1'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], hits=[hit])
    assert rows[0]['verdict'] == 'dudoso' and rows[0]['doubtful'] == ['g1']


def test_verdict_place_contradiction_downgrades(capsys, tmp_path):
    hit = {'person': 'I1', 'site': 'wikitree', 'name': 'Tomas Brin', 'birth_year': 1859,
           'place': 'Otra Villa', 'url': 'w1'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859, 'Villa Inventada')], hits=[hit])
    assert rows[0]['verdict'] == 'dudoso'
    ok = {'person': 'I2', 'site': 'wikitree', 'name': 'Ana Brin', 'birth_year': 1900,
          'place': 'Villa Inventada, Pais Inventado', 'url': 'w2'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I2', 'Ana Brin', 1900, 'Villa Inventada')], hits=[ok])
    assert rows[0]['verdict'] == 'consta'


def test_verdict_consta_beats_dudoso(capsys, tmp_path):
    hits = [
        {'person': 'I1', 'site': 'geneanet', 'name': 'Tomas Brin', 'url': 'doubt'},
        {'person': 'I1', 'site': 'wikitree', 'name': 'Tomas Brin', 'birth_year': 1859, 'url': 'sure'},
    ]
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], hits=hits)
    assert rows[0]['verdict'] == 'consta' and rows[0]['same'] == ['sure'] and rows[0]['doubtful'] == ['doubt']


def test_verdict_accents_fold(capsys, tmp_path):
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Tom\u00e1s Brin', 'birth_year': 1859, 'url': 'g1'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], hits=[hit])
    assert rows[0]['verdict'] == 'consta'


def test_verdict_unknown_person_exits_2(capsys, tmp_path):
    hit = {'person': 'I9', 'site': 'geneanet', 'name': 'Tomas Brin', 'birth_year': 1859}
    code, rows, err = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], hits=[hit])
    assert code == 2 and rows == [] and 'I9' in err


def test_verdict_bad_hit_line_exits_2(capsys, tmp_path):
    code, rows, err = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)],
                              hits=[{'person': 'I1', 'site': 'geneanet'}])
    assert code == 2 and 'line 1' in err


def test_verdict_wikitree_file(capsys, tmp_path):
    doc = [{'matches': [
        {'Name': 'Brin-42', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin',
         'BirthDate': '1859', 'BirthLocation': 'Villa Inventada', 'IsLiving': False},
        {'Name': 'Brin-99', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin',
         'BirthDate': '1990', 'IsLiving': True},
    ]}]
    path = os.path.join(tmp_path, 'I1-brin.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    code, rows, err = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859, 'Villa Inventada')],
                              wikitree=[path])
    assert code == 0
    assert rows[0]['verdict'] == 'consta' and rows[0]['same'] == ['https://www.wikitree.com/wiki/Brin-42']


def test_verdict_wikitree_bad_filename_exits_2(capsys, tmp_path):
    path = os.path.join(tmp_path, 'brin.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump([{'matches': []}], f)
    code, rows, err = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], wikitree=[path])
    assert code == 2 and '<person>-<variant>' in err


def test_verdict_wikitree_not_a_response_exits_2(capsys, tmp_path):
    path = os.path.join(tmp_path, 'I1-brin.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'error': 'nope'}, f)
    code, rows, err = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], wikitree=[path])
    assert code == 2 and 'matches' in err


def test_verdict_living_hit_never_same(capsys, tmp_path):
    # a perfect-name living WikiTree match must be dropped before any matching
    doc = [{'matches': [{'Name': 'Brin-7', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin',
                         'BirthDate': '1859', 'IsLiving': True}]}]
    path = os.path.join(tmp_path, 'I1-brin.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], wikitree=[path])
    assert rows[0]['verdict'] == 'nuevo'


def test_verdict_one_word_hit_never_consta(capsys, tmp_path):
    # a one-word hit fits anybody: a surname alone, or a given name alone, is weak and stays dudoso
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Binol', 'birth_year': 1850, 'url': 'g1'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Ana Binol Gadro', 1850)], hits=[hit])
    assert rows[0]['verdict'] == 'dudoso'
    hit2 = {'person': 'I2', 'site': 'geneanet', 'name': 'Tomas', 'birth_year': 1860,
            'place': 'Madrid', 'url': 'g2'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I2', 'Tomas Brin', 1859)], hits=[hit2])
    assert rows[0]['verdict'] == 'dudoso'


def test_verdict_given_and_surname_required(capsys, tmp_path):
    # given without a surname of the person: weak
    hit = {'person': 'I1', 'site': 'wikitree', 'name': 'Tomas Garcia', 'birth_year': 1859, 'url': 'w1'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], hits=[hit])
    assert rows[0]['verdict'] == 'dudoso'
    # surnames without the given name: weak
    hit2 = {'person': 'I2', 'site': 'geneanet', 'name': 'Binol Gadro', 'birth_year': 1850, 'url': 'g1'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I2', 'Ana Binol Gadro', 1850)], hits=[hit2])
    assert rows[0]['verdict'] == 'dudoso'
    # given and surname, with an extra word in the hit: strong
    hit3 = {'person': 'I3', 'site': 'wikitree', 'name': 'Tomas Brin Garcia', 'birth_year': 1859, 'url': 'w3'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I3', 'Tomas Brin', 1859)], hits=[hit3])
    assert rows[0]['verdict'] == 'consta' and rows[0]['same'] == ['w3']


def test_verdict_wikitree_living_values(capsys, tmp_path):
    # 0 and '0' keep the profile; 1, '1' and True drop it
    doc = [{'matches': [
        {'Name': 'B1', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin', 'BirthDate': '1859', 'IsLiving': 0},
        {'Name': 'B2', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin', 'BirthDate': '1859', 'IsLiving': '0'},
        {'Name': 'B3', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin', 'BirthDate': '1859', 'IsLiving': 1},
        {'Name': 'B4', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin', 'BirthDate': '1859', 'IsLiving': '1'},
        {'Name': 'B5', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin', 'BirthDate': '1859', 'IsLiving': True},
    ]}]
    path = os.path.join(tmp_path, 'I1-brin.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], wikitree=[path])
    assert rows[0]['same'] == ['https://www.wikitree.com/wiki/B1', 'https://www.wikitree.com/wiki/B2']


def test_plan_rows_carry_given_and_surnames(capsys, tmp_path):
    d = dump(person('I5', 'Ana', '', birth=1850, death=1900, surnames=['de la Cruz']),
             person('I6', 'Tomas', '', birth=1859, death=1901, surnames=['Binol', 'Gadro']))
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I5,I6', '--sites', 'wikitree', '--max-variants', '1'], d=d)
    assert code == 0
    i5 = [r for r in rows if r['person'] == 'I5']
    i6 = [r for r in rows if r['person'] == 'I6']
    assert all(r['given'] == 'Ana' and r['surnames'] == ['Cruz'] for r in i5)
    assert all(r['given'] == 'Tomas' and r['surnames'] == ['Binol', 'Gadro'] for r in i6)


def test_verdict_particle_never_counts_as_surname(capsys, tmp_path):
    # the surnames of the plan are the real tree surnames; "Ana de" shares no surname with "Ana de la Cruz"
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Ana de', 'birth_year': 1850, 'url': 'g1'}
    code, rows, _ = verdict(capsys, tmp_path,
                            [prow('I1', 'Ana de la Cruz', 1850, given='Ana', surnames=['Cruz'])], hits=[hit])
    assert rows[0]['verdict'] == 'dudoso'


def test_verdict_second_given_name_never_counts_as_surname(capsys, tmp_path):
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Ana Maria', 'birth_year': 1850, 'url': 'g1'}
    code, rows, _ = verdict(capsys, tmp_path,
                            [prow('I1', 'Ana Maria Gero', 1850, given='Ana Maria', surnames=['Gero'])], hits=[hit])
    assert rows[0]['verdict'] == 'dudoso'


def test_verdict_shared_particles_alone_is_different(capsys, tmp_path):
    # "de la" counts for nothing on either side: these two people share no word
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Pedro de la Rosa', 'birth_year': 1850, 'url': 'g1'}
    code, rows, _ = verdict(capsys, tmp_path,
                            [prow('I1', 'Ana de la Cruz', 1850, given='Ana', surnames=['Cruz'])], hits=[hit])
    assert rows[0]['verdict'] == 'nuevo'


def test_verdict_reviewer_cases_stand(capsys, tmp_path):
    person = prow('I1', 'Ana Binol Gadro', 1850, given='Ana', surnames=['Binol', 'Gadro'])
    for hit_name, want in (('Gadro Binol Ana', 'consta'), ('Binol Ana', 'consta')):
        hit = {'person': 'I1', 'site': 'wikitree', 'name': hit_name, 'birth_year': 1850, 'url': 'w'}
        code, rows, _ = verdict(capsys, tmp_path, [person], hits=[hit])
        assert rows[0]['verdict'] == want, (hit_name, rows)
    p2 = prow('I2', 'Maria Josefa Gero', 1880, given='Maria Josefa', surnames=['Gero'])
    hit = {'person': 'I2', 'site': 'geneanet', 'name': 'Josefa Gero', 'birth_year': 1880, 'url': 'g'}
    code, rows, _ = verdict(capsys, tmp_path, [p2], hits=[hit])
    assert rows[0]['verdict'] == 'dudoso'
    p3 = prow('I3', 'Ana Binol', 1850, given='Ana', surnames=['Binol'])
    hit = {'person': 'I3', 'site': 'geneanet', 'name': 'Ana Binol Marduz', 'birth_year': 1851, 'url': 'g'}
    code, rows, _ = verdict(capsys, tmp_path, [p3], hits=[hit])
    assert rows[0]['verdict'] == 'consta'
    hit = {'person': 'I3', 'site': 'geneanet', 'name': 'Ana Binol', 'birth_year': 1900, 'url': 'g'}
    code, rows, _ = verdict(capsys, tmp_path, [p3], hits=[hit])
    assert rows[0]['verdict'] == 'dudoso'


def test_verdict_old_plan_without_name_fields_exits_2(capsys, tmp_path):
    path = plan_file(tmp_path, {'person': 'I1', 'name': 'Tomas Brin', 'birth_year': 1859,
                                'given': 'Tomas', 'site': 'geneanet', 'variant': 'Brin'})
    hit = {'person': 'I1', 'site': 'geneanet', 'name': 'Tomas Brin', 'birth_year': 1859}
    argv = ['verdict', '--plan', path, '--hits', hits_file(tmp_path, hit)]
    code, rows, err = run(capsys, argv)
    assert code == 2 and 'given/surnames' in err


@pytest.mark.parametrize('kind', ['Death', 'Birth'])
def test_witness_does_not_own_a_vital_event(capsys, tmp_path, kind):
    p = person('I7', 'Test', 'Brin')
    p['event_ref_list'] = [{'ref': 'ev', 'role': {'string': 'Witness'}}]
    d = dump(p)
    d['objects']['events'] = [{'handle': 'ev', 'type': kind, 'date': {'dateval': [1, 1, 1800]}}]
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I7'], d=d)
    assert code == 0 and rows == [] and 'possibly living' in err


def test_cutoff_and_range_are_conservative(capsys, tmp_path):
    p = person('I8', 'Test', 'Brin')
    p['event_ref_list'] = [{'ref': 'ev', 'role': 'Primary'}]
    d = dump(p, person('I7', 'Test', 'Brin', birth=THIS_YEAR - T.LIVING_YEARS))
    d['objects']['events'] = [{'handle': 'ev', 'type': 'Birth',
                               'date': {'modifier': 4, 'dateval': [1, 1, 1800, False, 1, 1, 2000, False]}}]
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I7,I8'], d=d)
    assert code == 0 and rows == [] and '2 possibly living' in err


def test_private_name_never_leaves_the_dump(capsys, tmp_path):
    p = person('I7', 'Test', 'Brin', death=1900)
    p['primary_name']['private'] = True
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I7', '--include-possibly-living'], d=dump(p))
    assert code == 0 and rows == [] and 'private' in err


def test_living_manual_hit_is_dropped(capsys, tmp_path):
    hit = {'person': 'I1', 'name': 'Tomas Brin', 'birth_year': 1859, 'IsLiving': True, 'site': 'wikitree'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 1859)], hits=[hit])
    assert code == 0 and rows[0]['same'] == [] and rows[0]['doubtful'] == []


@pytest.mark.parametrize('hidden', ['event', 'reference', 'summary'])
def test_private_birth_stays_out_of_plans_even_with_display_summary(capsys, tmp_path, hidden):
    p = person('I1', 'Ana', 'Brin', birth=1800, place='Private place')
    p['birth']['private'] = hidden == 'summary'
    p['event_ref_list'] = [{'ref': 'ev', 'role': 'Primary', 'private': hidden == 'reference'}]
    d = dump(p)
    d['objects']['events'] = [{'handle': 'ev', 'type': {'string': 'Birth'}, 'private': hidden == 'event',
                               'date': {'dateval': [1, 1, 1800]}}]
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1', '--include-possibly-living'], d=d)
    assert code == 0 and not rows and 'private' in err


def test_open_ended_display_birth_is_undated(capsys, tmp_path):
    p = person('I1', 'Ana', 'Brin', birth='after 1800')
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1'], d=dump(p))
    assert code == 0 and not rows and 'possibly living' in err


def test_open_ended_death_is_a_recorded_death(capsys, tmp_path):
    p = person('I1', 'Ana', 'Brin', death='after 1900')
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1', '--sites', 'wikitree'], d=dump(p))
    assert code == 0 and rows and all(r['death_known'] is True for r in rows) and err == ''
    for date in ('', 'not a date'):
        p = person('I2', 'Ana', 'Brin')
        p['death'] = {'date': date}
        code, rows, err = plan(capsys, tmp_path, ['--persons', 'I2'], d=dump(p))
        assert code == 0 and not rows and 'possibly living' in err, date


def test_private_surname_entry_is_never_planned(capsys, tmp_path):
    p = person('I1', 'Ana', None, death=1900, surnames=['Brin', 'Gadro'])
    p['primary_name']['surname_list'][1]['private'] = True
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1', '--include-possibly-living'], d=dump(p))
    assert code == 0 and rows == [] and 'private' in err
    p['primary_name']['surname_list'][1]['private'] = False
    code, rows, err = plan(capsys, tmp_path, ['--persons', 'I1'], d=dump(p))
    assert code == 0 and rows


def test_three_digit_wikitree_year_survives_both_parses(capsys, tmp_path):
    doc = [{'matches': [{'Name': 'Brin-7', 'FirstName': 'Tomas', 'LastNameAtBirth': 'Brin',
                         'BirthDate': '0999-01-01', 'IsLiving': 0}]}]
    path = os.path.join(tmp_path, 'I1-brin.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    assert T.read_wikitree(path)[0]['birth_year'] == 999
    code, rows, _ = verdict(capsys, tmp_path, [prow('I1', 'Tomas Brin', 999)], wikitree=[path])
    assert code == 0 and rows[0]['verdict'] == 'consta'
    assert T._year_of(True) is None and T._year_of(0) is None


def test_one_word_never_stands_for_both_given_name_and_surname(capsys, tmp_path):
    person_row = prow('I1', 'Rosa Rosa', 1850, given='Rosa', surnames=['Rosa'])
    for hit_name, want in (('Rosa Soler', 'dudoso'), ('Rosa Rosa', 'consta')):
        hit = {'person': 'I1', 'site': 'geneanet', 'name': hit_name, 'birth_year': 1850, 'url': 'g'}
        code, rows, _ = verdict(capsys, tmp_path, [person_row], hits=[hit])
        assert rows[0]['verdict'] == want, hit_name
    hit = {'person': 'I2', 'site': 'geneanet', 'name': 'Brin Tomas', 'birth_year': 1859, 'url': 'g'}
    code, rows, _ = verdict(capsys, tmp_path, [prow('I2', 'Tomas Brin', 1859)], hits=[hit])
    assert rows[0]['verdict'] == 'consta'
