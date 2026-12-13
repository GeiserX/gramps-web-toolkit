"""gwt-report links, on small invented trees only."""
import argparse
import contextlib
import copy
import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_report as R  # noqa: E402
import gwt_report_links as L  # noqa: E402


def tree(people, families, tags=(), citations=(), notes=()):
    """A loaded tree from {handle: fields}. Each person gets gramps id I-<handle> and a name First-<handle> Sample."""
    T = {k: {} for k in R.CLASSES.values()}
    T['people'] = {h: dict({'handle': h, 'gramps_id': 'I-' + h,
                            'primary_name': {'first_name': 'First' + h, 'surname_list': [{'surname': 'Sample'}]}},
                           **v) for h, v in people.items()}
    T['families'] = {h: dict({'handle': h, 'gramps_id': 'F-' + h}, **v) for h, v in families.items()}
    T['tags'] = {h: {'handle': h, 'name': n} for h, n in tags}
    T['citations'] = {h: dict(handle=h, **v) for h, v in citations}
    T['notes'] = {h: dict(handle=h, **v) for h, v in notes}
    T['_by_id'] = R.ids_index(T)
    return T


def couple(father, mother, children=(), **extra):
    fam = {'father_handle': father, 'mother_handle': mother,
           'child_ref_list': [c if isinstance(c, dict) else {'ref': c, 'frel': 'Birth', 'mrel': 'Birth'}
                              for c in children]}
    fam.update(extra)
    return fam


def nuclear():
    """root and sib, children of fa and mo; root married to sp, whose parents are sfa and smo. All two-sided."""
    return tree({'fa': {'family_list': ['F1']}, 'mo': {'family_list': ['F1']},
                 'root': {'parent_family_list': ['F1'], 'family_list': ['F2']},
                 'sib': {'parent_family_list': ['F1']},
                 'sp': {'parent_family_list': ['F3'], 'family_list': ['F2']},
                 'sfa': {'family_list': ['F3']}, 'smo': {'family_list': ['F3']}},
                {'F1': couple('fa', 'mo', ['root', 'sib']), 'F2': couple('root', 'sp'),
                 'F3': couple('sfa', 'smo', ['sp'])})


def people_of(rep):
    return rep['people']


def outside(rep):
    return {h for g in rep['outside'] for h in g}


# ---- connections -----------------------------------------------------------------------------------------------

def test_reciprocal_siblings_connect_through_a_parent_never_a_shortcut():
    rep = L.links(nuclear(), 'root')
    sib = rep['people']['sib']
    assert sib['status'] == 'connected'
    assert sib['distance'] == 2
    assert [s['person'] for s in sib['path']] == ['fa', 'sib']
    assert [s['kind'] for s in sib['path']] == ['blood', 'blood']
    assert [s['roles'] for s in sib['path']] == [['parent'], ['child']]
    assert all(s['two_sided'] for s in sib['path'])


def test_in_laws_connect_through_the_marriage():
    rep = L.links(nuclear(), 'root')
    for h in ('sp', 'sfa', 'smo', 'sib', 'fa', 'mo'):
        assert rep['people'][h]['status'] == 'connected', h
    path = rep['people']['sfa']['path']
    assert (path[0]['person'], path[0]['kind'], path[0]['roles']) == ('sp', 'spouse', ['spouse'])
    assert rep['problems'] == []
    assert rep['counts'] == {'people': 7, 'connected': 7, 'one_sided': 0, 'outside': 0, 'outside_groups': 0,
                             'problems': 0}


def test_surname_witness_and_association_are_never_edges():
    T = nuclear()
    T['events']['ev'] = {'handle': 'ev', 'type': 'Baptism'}
    T['people']['root']['event_ref_list'] = [{'ref': 'ev', 'role': 'Primary'}]
    T['people']['hom'] = {'handle': 'hom', 'gramps_id': 'I-hom', 'event_ref_list': [{'ref': 'ev', 'role': 'Witness'}],
                          'person_ref_list': [{'ref': 'root', 'rel': 'Godfather'}],
                          'primary_name': {'first_name': 'Other', 'surname_list': [{'surname': 'Sample'}]}}
    rep = L.links(T, 'root')
    assert 'hom' in outside(rep)
    assert 'hom' not in rep['people']


def test_person_side_one_sided_parent_pointer_protects_without_repair():
    T = nuclear()
    T['people'].update({'ufa': {'handle': 'ufa', 'family_list': ['F9']}})
    T['families']['F9'] = couple('ufa', None)
    T['people']['sib']['parent_family_list'].append('F9')  # F9 does not list sib back
    before = copy.deepcopy(T)
    rep = L.links(T, 'root')
    assert rep['people']['ufa']['status'] == 'one_sided'
    assert rep['people']['ufa']['one_sided_steps'] == 1
    last = rep['people']['ufa']['path'][-1]
    assert (last['person'], last['roles'], last['two_sided'], last['kind']) == ('ufa', ['parent'], False, 'family')
    assert ('person_parent_family_without_family_child', 'sib', 'F9') in rep['problems']
    assert T == before


def test_family_side_one_sided_child_is_not_called_two_sided():
    """The fork counted a family record alone as a full connection; a child who does not list the family back is a
    one-sided reference the same as the other way round."""
    T = nuclear()
    T['people']['kid'] = {'handle': 'kid', 'gramps_id': 'I-kid'}
    T['families']['F2']['child_ref_list'] = [{'ref': 'kid', 'frel': 'Birth', 'mrel': 'Birth'}]
    rep = L.links(T, 'root')
    assert rep['people']['kid']['status'] == 'one_sided'
    assert rep['people']['kid']['path'][0]['kind'] == 'blood'
    assert ('family_child_without_person_parent_family', 'kid', 'F2') in rep['problems']


def test_family_side_one_sided_spouse_is_a_problem():
    T = tree({'root': {'family_list': ['F']}, 'sp': {}}, {'F': couple('root', 'sp')})
    rep = L.links(T, 'root')
    assert rep['people']['sp']['status'] == 'one_sided'
    assert ('family_spouse_without_person_family', 'sp', 'F') in rep['problems']
    assert not [p for p in rep['problems'] if p[1] == 'root']


def test_person_family_pointer_claims_a_parent_role_only():
    """A third person whose family_list names a couple's family becomes a one-sided spouse of each parent and a
    one-sided parent of the children, never a sibling."""
    T = tree({'root': {'family_list': ['F']}, 'sp': {'family_list': ['F']}, 'third': {'family_list': ['F']},
              'kid': {'parent_family_list': ['F']}},
             {'F': couple('root', 'sp', ['kid'])})
    rep = L.links(T, 'root')
    third = rep['people']['third']
    assert third['status'] == 'one_sided'
    assert third['path'][-1]['roles'] == ['spouse']
    assert ('person_family_without_family_spouse', 'third', 'F') in rep['problems']
    assert rep['people']['kid']['status'] == 'connected'


def test_a_strict_path_wins_over_a_shorter_one_sided_one():
    T = tree({'root': {'parent_family_list': ['F1']}, 'fa': {'family_list': ['F1', 'F2']},
              'half': {'parent_family_list': ['F2'], 'family_list': ['F3']},
              'x': {'family_list': ['F3']}},
             {'F1': couple('fa', None, ['root']), 'F2': couple('fa', None, ['half']), 'F3': couple('half', 'x')})
    T['people']['x']['family_list'].append('F1')  # x claims root's family too, but F1 does not record x
    rep = L.links(T, 'root')
    x = rep['people']['x']
    assert x['status'] == 'connected'
    assert [s['person'] for s in x['path']] == ['fa', 'half', 'x']
    assert x['one_sided_steps'] == 0


def test_parentless_family_makes_siblings():
    T = tree({'root': {'parent_family_list': ['F']}, 'kid': {'parent_family_list': ['F']}},
             {'F': {'child_ref_list': [{'ref': 'root'}, {'ref': 'kid'}]}})
    rep = L.links(T, 'root')
    step = rep['people']['kid']['path'][0]
    assert (step['kind'], step['roles'], step['two_sided']) == ('sibling', ['sibling'], True)
    assert rep['people']['kid']['status'] == 'connected'


def test_a_family_with_one_parent_makes_no_sibling_shortcut():
    T = tree({'root': {'parent_family_list': ['F']}, 'kid': {'parent_family_list': ['F']},
              'mo': {'family_list': ['F']}},
             {'F': couple(None, 'mo', ['root', 'kid'])})
    assert L.links(T, 'root')['people']['kid']['distance'] == 2


def test_a_parent_missing_from_the_tree_still_blocks_the_sibling_shortcut():
    T = tree({'root': {'parent_family_list': ['F']}, 'kid': {'parent_family_list': ['F']}},
             {'F': {'father_handle': 'gone', 'child_ref_list': [{'ref': 'root'}, {'ref': 'kid'}]}})
    rep = L.links(T, 'root')
    assert 'kid' not in rep['people'] and ['kid'] in rep['outside']
    assert ('family_parent_not_in_tree', None, 'F') in rep['problems']


@pytest.mark.parametrize(('rel', 'kind'), [('Birth', 'blood'), ('', 'family'), ('Unknown', 'family'),
                                           ('Adopted', 'family'), ('Foster', 'family-nonblood'),
                                           ('Stepchild', 'family-nonblood'), ('Sponsored', 'family-nonblood'),
                                           ({'string': 'Birth'}, 'blood')])
def test_only_a_recorded_birth_relation_is_blood(rel, kind):
    T = tree({'root': {'family_list': ['F']}, 'kid': {'parent_family_list': ['F']}},
             {'F': couple('root', None, [{'ref': 'kid', 'frel': rel, 'mrel': 'Birth'}])})
    assert L.links(T, 'root')['people']['kid']['path'][0]['kind'] == kind


def test_mother_slot_reads_mrel():
    T = tree({'root': {'family_list': ['F']}, 'kid': {'parent_family_list': ['F']}},
             {'F': couple(None, 'root', [{'ref': 'kid', 'frel': 'Birth', 'mrel': 'Foster'}])})
    assert L.links(T, 'root')['people']['kid']['path'][0]['kind'] == 'family-nonblood'


def test_a_parent_the_family_does_not_record_claims_no_blood():
    T = tree({'root': {'family_list': ['F']}, 'kid': {'parent_family_list': ['F']}},
             {'F': couple(None, None, [{'ref': 'kid', 'frel': 'Birth', 'mrel': 'Birth'}])})
    step = L.links(T, 'root')['people']['kid']['path'][0]
    assert (step['kind'], step['two_sided']) == ('family', False)


def test_parallel_records_take_the_least_claim_and_weakest_strength_in_any_order():
    def build(order):
        fams = {'F1': couple('root', None, [{'ref': 'kid', 'frel': 'Birth', 'citation_list': ['c']}]),
                'F2': couple('root', None, [{'ref': 'kid', 'frel': 'Foster'}], tag_list=['tw'])}
        return tree({'root': {'family_list': list(order)}, 'kid': {'parent_family_list': list(order)}},
                    {k: fams[k] for k in order}, tags=[('tw', 'Hipótesis')], citations=[('c', {'confidence': 4})])
    a = L.links(build(('F1', 'F2')), 'root')['people']['kid']
    b = L.links(build(('F2', 'F1')), 'root')['people']['kid']
    assert a == b
    assert (a['weakest'], a['path'][0]['kind']) == ('weak', 'family-nonblood')


@pytest.mark.parametrize('order', [('Birth', 'Foster'), ('Foster', 'Birth')])
def test_a_child_listed_twice_in_one_family_keeps_both_records(order):
    T = tree({'root': {'family_list': ['F']}, 'kid': {'parent_family_list': ['F']}},
             {'F': couple('root', None, [{'ref': 'kid', 'frel': rel, 'mrel': ''} for rel in order])})
    step = L.links(T, 'root')['people']['kid']['path'][0]
    assert step['kind'] == 'family-nonblood'
    assert sorted(R.text_of(o['ref']['frel']) for o in step['origins']) == ['Birth', 'Foster']


def test_strength_classes():
    T = tree({'root': {'family_list': ['F', 'G']}, 'kid': {'parent_family_list': ['F']},
              'kid2': {'parent_family_list': ['G']}, 'sp': {'family_list': ['G']}},
             {'F': couple('root', None, [{'ref': 'kid', 'frel': 'Birth', 'citation_list': ['c']}]),
              'G': couple('root', 'sp', [{'ref': 'kid2', 'frel': 'Birth', 'note_list': ['n']}], tag_list=['tw'])},
             tags=[('tw', 'custom-doubt')], citations=[('c', {'confidence': 3})],
             notes=[('n', {'text': {'string': '[probable] two readings'}})])
    rep = L.links(T, 'root')
    assert rep['people']['kid']['weakest'] == 'confirmed'
    assert rep['people']['kid2']['weakest'] == 'probable'
    assert rep['people']['sp']['weakest'] == 'unmarked'
    rep = L.links(T, 'root', ('custom',))
    assert rep['people']['sp']['weakest'] == 'weak'
    assert rep['people']['kid2']['weakest'] == 'weak'
    assert rep['people']['root']['weakest'] == 'confirmed'


def test_paths_do_not_depend_on_file_order():
    def build(order):
        people = {'root': {'parent_family_list': ['F']}, 'a': {'family_list': ['F']}, 'b': {'family_list': ['F']},
                  'kid': {'parent_family_list': ['F']}}
        return tree({k: people[k] for k in order}, {'F': couple('b', 'a', ['kid', 'root'])})
    one = L.links(build(('root', 'a', 'b', 'kid')), 'root')
    two = L.links(build(('kid', 'b', 'a', 'root')), 'root')
    assert one == two
    assert [s['person'] for s in one['people']['kid']['path']] == ['a', 'kid']


# ---- outside and problems ---------------------------------------------------------------------------------------

def test_missing_family_and_dangling_handles_are_problems_not_edges():
    T = nuclear()
    T['people']['orph'] = {'handle': 'orph', 'gramps_id': 'I-orph', 'parent_family_list': ['Fgone']}
    T['families']['F1']['child_ref_list'].append({'ref': 'ghost'})
    T['families']['F2']['mother_handle'] = 'ghost2'
    T['people']['sp']['family_list'] = []
    rep = L.links(T, 'root')
    assert ('missing_parent_family', 'orph', 'Fgone') in rep['problems']
    assert ('family_child_not_in_tree', None, 'F1') in rep['problems']
    assert ('family_parent_not_in_tree', None, 'F2') in rep['problems']
    assert 'orph' in outside(rep)
    assert 'sp' in outside(rep)  # F2 lost sp on both sides, so nothing reaches sp or sp's parents
    assert 'ghost' not in rep['people']


def test_outside_people_are_grouped_once_and_a_cycle_ends():
    T = tree({'root': {},
              'a': {'parent_family_list': ['G3'], 'family_list': ['G1']},
              'b': {'parent_family_list': ['G1'], 'family_list': ['G2']},
              'c': {'parent_family_list': ['G2'], 'family_list': ['G3']},
              'lone': {}, 'p': {'family_list': ['H']}, 'q': {'family_list': ['H']}},
             {'G1': couple('a', None, ['b']), 'G2': couple('b', None, ['c']), 'G3': couple('c', None, ['a']),
              'H': couple('p', 'q')})
    rep = L.links(T, 'root')
    assert rep['outside'] == [['a', 'b', 'c'], ['p', 'q'], ['lone']]  # largest first
    assert rep['counts']['outside'] == 6
    assert rep['counts']['outside_groups'] == 3
    c = rep['counts']
    assert c['connected'] + c['one_sided'] + c['outside'] == c['people'] == 7


def test_report_never_authorizes_deletion():
    assert L.links(nuclear(), 'root')['deletion_authorized'] is False
    assert L.report_json(nuclear(), L.links(nuclear(), 'root'))['deletion_authorized'] is False


# ---- privacy ----------------------------------------------------------------------------------------------------

def private_tree():
    T = nuclear()
    T['people']['sib']['private'] = True
    T['people']['fa']['primary_name']['private'] = True
    T['families']['F3']['private'] = True
    T['families']['F1']['child_ref_list'][1]['private'] = True
    T['people']['lost'] = {'handle': 'lost', 'gramps_id': 'I-lost', 'private': True,
                           'primary_name': {'first_name': 'Hidden', 'surname_list': [{'surname': 'Secret'}]}}
    return T


def dump_text(data):
    return json.dumps(data, ensure_ascii=False)


def test_ids_only_by_default_and_private_people_are_not_identified():
    T = private_tree()
    rep = L.links(T, 'root')
    data = L.report_json(T, rep)
    text = dump_text(data) + L.render_text(data)
    assert 'Sample' not in text and 'Hidden' not in text
    for gid in ('I-sib', 'I-fa', 'I-lost', 'F-F3'):
        assert gid not in text, gid
    assert data['counts']['people'] == 8
    assert rep['people']['sib']['status'] == 'connected'  # a private person still counts and still connects
    sfa_path = next(p for p in data['people'] if p['id'] == 'I-sfa')['path']
    assert sfa_path[-1]['origins'][0]['family'] is None
    sib = next(p for p in data['people'] if p['private'] and p['distance'] == 2)
    assert 'frel' not in sib['path'][-1]['origins'][0]
    assert (sib['path'][-1]['kind'], sib['path'][-1]['origins'][0]['kind']) == ('private', 'private')
    full = L.report_json(T, rep, include_private=True)
    sib = next(p for p in full['people'] if p['id'] == 'I-sib')
    assert sib['path'][-1]['kind'] != 'private' and sib['path'][-1]['origins'][0]['kind'] != 'private'


def test_names_never_name_private_people():
    T = private_tree()
    data = L.report_json(T, L.links(T, 'root'), names=True)
    text = dump_text(data)
    assert 'Firstroot Sample' in text and 'Firstsfa Sample' in text
    assert 'Firstsib' not in text and 'Firstfa' not in text and 'Hidden' not in text


def test_include_private_identifies_and_with_names_names():
    T = private_tree()
    data = L.report_json(T, L.links(T, 'root'), include_private=True)
    text = dump_text(data)
    assert 'I-sib' in text and 'I-lost' in text and 'F-F3' in text and 'Hidden' not in text
    text = dump_text(L.report_json(T, L.links(T, 'root'), names=True, include_private=True))
    assert 'Hidden Secret' in text and 'Firstsib Sample' in text


# ---- command line -----------------------------------------------------------------------------------------------

def parser():
    p = argparse.ArgumentParser(prog='gwt-report')
    L.add_arguments(p.add_subparsers(dest='cmd', required=True))
    return p


def write_dump(tmp_path, T):
    data = {k: list(T[k].values()) for k in R.CLASSES.values()}
    path = tmp_path / 'tree.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    return str(path)


def run_cli(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert L.run(parser().parse_args(argv)) == 0
    return out.getvalue()


def cli_tree():
    T = private_tree()
    T['people']['ufa'] = {'handle': 'ufa', 'gramps_id': 'I-ufa', 'family_list': ['F9']}
    T['families']['F9'] = dict(couple('ufa', None), handle='F9', gramps_id='F-F9')
    T['people']['root']['parent_family_list'].append('F9')
    return T


@pytest.mark.parametrize(('lang', 'word'), [('en', 'Summary'), ('es', 'Resumen'), ('fr', 'Résumé')])
def test_cli_text(tmp_path, lang, word):
    out = run_cli(['links', '--root', 'I-root', '--lang', lang, write_dump(tmp_path, cli_tree())])
    assert out.startswith(word + ': 9 ')
    assert 'I-ufa: 1' in out
    assert 'I-lost' not in out and 'Sample' not in out
    assert out.rstrip().endswith(L.TEXT[lang]['deletion'])


def test_cli_json_and_names(tmp_path):
    path = write_dump(tmp_path, cli_tree())
    data = json.loads(run_cli(['links', '--root', 'I-root', '--json', path]))
    assert data['counts'] == {'people': 9, 'connected': 7, 'one_sided': 1, 'outside': 1, 'outside_groups': 1,
                              'problems': 1}
    assert data['deletion_authorized'] is False
    assert 'Sample' in run_cli(['links', '--root', 'I-root', '--names', path])
    assert 'Firstroot' in run_cli(['links', '--root', 'I-root', '--weak-tag', 'x', '--names', '--json', path])


def test_cli_weak_tag_replaces_the_default_tags(tmp_path):
    T = nuclear()
    T['tags'] = {'tw': {'handle': 'tw', 'name': 'Custom-Doubt'}}
    T['families']['F2']['tag_list'] = ['tw']
    path = write_dump(tmp_path, T)
    weakest = lambda argv: {p['id']: p['weakest'] for p in json.loads(run_cli(argv))['people']}
    assert weakest(['links', '--root', 'I-root', '--json', path])['I-sp'] == 'unmarked'
    assert weakest(['links', '--root', 'I-root', '--json', '--weak-tag', 'DOUBT', path])['I-sp'] == 'weak'


def test_cli_unknown_root_is_bad_input(tmp_path):
    with pytest.raises(R.BadInput):
        L.run(parser().parse_args(['links', '--root', 'I-none', write_dump(tmp_path, nuclear())]))
