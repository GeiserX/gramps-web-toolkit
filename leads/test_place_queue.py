"""Real commands on an invented dump, reviewed route and temporary queue."""
import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

from test_gwt_leads import as_dump, event, person

HERE = Path(__file__).parent
LEADS = HERE / 'gwt-leads'
QUEUE = HERE.parent / 'queue' / 'gwt_queue.py'
BASE_ACTS = {'birth': 'Birth', 'baptism': 'Baptism', 'death': 'Death', 'burial': 'Burial'}
SOURCE = 'archivo-inventado'


def cli(tool, *args, **kwargs):
    return subprocess.run([sys.executable, str(tool), *map(str, args)], capture_output=True, text=True, **kwargs)


def route_fixture(act='birth'):
    typ = BASE_ACTS[act]
    gap = ('birth' if act in ('birth', 'baptism') else 'death') + '-place'
    p = person('person1', 'I1', 'Zorvalo', 'Brineda', ['event1', 'knownbirth'] if gap == 'death-place' else ['event1'])
    e = event('event1', typ, 1840, place='', dateval=[19, 2, 1840, False])
    T = dict(people={'person1': p}, families={}, events={'event1': e, 'knownbirth': event('knownbirth', 'Birth', 1800)},
             places={'place1': {'handle': 'place1', 'gramps_id': 'P1', 'name': {'value': 'Villa Quirell'}}})
    m = dict(schema_version=1, target={'target_key': f'{act}:I1', 'act_kind': act, 'direct_status': 'confirmed',
             'prior_places': ['P2']}, signals=[{'rule': 'historic-street-parish', 'source_kind': 'historical-boundary',
             'place_relation': 'dated-jurisdiction', 'evidence_id': 'EV-SECRET', 'observed_on': '1840-02-19',
             'place_ids': ['P1'], 'identity_status': 'confirmed', 'linked_to_target': True, 'time_fit': 'verified',
             'literal': 'invented source prose not for outputs'}], queue_review=dict(gap=gap, place_id='P1',
             search_on='1840-02-19', source=SOURCE, route_checked=True))
    return T, m


def produce(tmp, T, m, *more, root='I1', source=SOURCE):
    dump, manifest = tmp / 'invented-dump.json', tmp / 'invented-review.json'
    dump.write_text(json.dumps(as_dump(T)), encoding='utf-8')
    manifest.write_text(json.dumps(m), encoding='utf-8')
    proc = cli(LEADS, dump, '--root', root, '--format', 'queue', '--per-gap', '--source', source,
               '--place-hints', manifest, *more)
    assert json.loads(dump.read_text(encoding='utf-8')) == as_dump(T)
    assert json.loads(manifest.read_text(encoding='utf-8')) == m
    return proc


@pytest.mark.parametrize('act', BASE_ACTS)
def test_exact_gap_becomes_one_claimable_task_and_reseed_does_not_duplicate(tmp_path, act):
    T, m = route_fixture(act)
    proc = produce(tmp_path, T, m)
    assert (proc.returncode, proc.stderr) == (0, '')
    payload = json.loads(proc.stdout)
    gap = m['queue_review']['gap']
    assert payload == dict(person='I1', label='Zorvalo Brineda', kind='search', source=SOURCE,
                           query=f'Zorvalo Brineda {BASE_ACTS[act]} 1840-02-19 Villa Quirell', priority=100,
                           note=f'gap={gap} act={act} search_on=1840-02-19 place_id=P1 | reviewed place route',
                           dedupe_key=f'i1:search:{SOURCE}:{gap}')
    assert 'EV-SECRET' not in proc.stdout and 'invented source prose' not in proc.stdout
    q = tmp_path / 'queue.tsv'
    assert not q.exists()
    for _ in range(2):
        added = cli(QUEUE, '--queue', q, 'add', '--jsonl', '-', '--dedupe', '--keep-existing', input=proc.stdout)
        assert added.returncode == 0, added.stderr
    with q.open(encoding='utf-8') as fh:
        rows = list(csv.DictReader(fh, delimiter='\t'))
    assert [(r['id'], r['status'], r['source']) for r in rows] == [('q1', 'open', SOURCE)]
    assert rows[0]['query'] == f'zorvalo brineda {act} 1840 02 19 villa quirell'
    claim = cli(QUEUE, '--queue', q, 'claim', '--source', SOURCE, '--lane', 'test')
    assert claim.returncode == 0, claim.stderr
    assert claim.stdout.startswith('q1\t') and 'search_on=1840-02-19 place_id=P1' in claim.stdout
    added = cli(QUEUE, '--queue', q, 'add', '--jsonl', '-', '--dedupe', '--keep-existing', input=proc.stdout)
    assert added.returncode == 0
    with q.open(encoding='utf-8') as fh:
        assert [(r['id'], r['status']) for r in csv.DictReader(fh, delimiter='\t')] == [('q1', 'claimed')]


@pytest.mark.parametrize('case', ['split', 'ambiguous', 'held', 'prior', 'alternative', 'other-place', 'gap-filled',
                                  'wrong-kind', 'date-conflict', 'date-unknown-private', 'missing-person', 'duplicate-id',
                                  'wrong-place-id', 'private-place', 'private-name', 'private-surname',
                                  'private-person', 'living', 'weak', 'collateral', 'private-link', 'private-event', 'private-place-label',
                                  'uncertain-date', 'private-proof'])
def test_nonapproved_nonexact_or_incompatible_input_does_not_seed(tmp_path, case):
    T, m = route_fixture()
    s, p, e, place = m['signals'][0], T['people']['person1'], T['events']['event1'], T['places']['place1']
    root = 'I1'
    if case == 'split': m['signals'].append(dict(s, evidence_id='EV-2', place_ids=['P2']))
    if case == 'ambiguous': s['place_ids'] = ['P1', 'P2']
    if case == 'held': s['identity_status'] = 'unresolved'
    if case == 'prior': m['target']['prior_places'].append('P1')
    if case == 'alternative': s.update(rule='witness-locality', source_kind='witness-act', place_relation='presence')
    if case == 'other-place':
        m['queue_review']['place_id'] = 'P2'; m['target']['prior_places'] = []
        T['places']['other'] = {'handle':'other','gramps_id':'P2','name':{'value':'Villa Almarzo'}}
    if case == 'gap-filled': e['place'] = 'place1'
    if case == 'wrong-kind': e['type']['string'] = 'Baptism'
    if case == 'date-conflict': m['queue_review']['search_on'] = '1840-02-18'
    if case == 'date-unknown-private': e['date']['private'] = True
    if case == 'missing-person': m['target']['target_key'] = 'birth:I2'
    if case == 'duplicate-id': T['people']['other'] = person('other', 'i1', 'Almarzo', 'Quirell', ['event1']); root = 'I2'; T['people']['root'] = person('root','I2','Almarzo','Brineda')
    if case == 'wrong-place-id': place['gramps_id'] = 'p1'
    if case == 'private-place': place['private'] = True
    if case == 'private-place-label': place['name']['private'] = True
    if case == 'private-link': p['event_ref_list'][0]['private'] = True
    if case == 'private-event': e['private'] = True
    if case == 'uncertain-date': e['date'] = {}
    if case == 'private-proof':
        T['events']['knownbirth']['private'] = True
        p['event_ref_list'].append({'ref':'knownbirth','role':'Primary'})
    if case == 'private-name': p['primary_name']['private'] = True
    if case == 'private-surname': p['primary_name']['surname_list'][0]['private'] = True
    if case == 'private-person': p['private'] = True
    if case == 'living': p['living'] = True
    if case == 'weak': p['primary_name']['surname_list'] = []
    if case == 'collateral': root = 'I2'; T['people']['root'] = person('root','I2','Almarzo','Brineda')
    out = produce(tmp_path, T, m, root=root)
    assert (out.returncode, out.stdout, out.stderr) == (0, '', '')
    assert not (tmp_path / 'queue.tsv').exists()


@pytest.mark.parametrize('case', ['unreviewed', 'mixed-source', 'purpose', 'mismatched-act', 'recent-date',
                                  'include-living', 'bad-slug', 'duplicate-handle', 'raw-report', 'recent-cutoff', 'ignored-route-option'])
def test_invalid_review_or_unsafe_flags_refuse_before_any_queue_output(tmp_path, case):
    T,m = route_fixture()
    source, extra = SOURCE, []
    if case == 'unreviewed': m['queue_review']['route_checked'] = 'yes'
    if case == 'mixed-source': m['queue_review']['source'] = 'otro-archivo'
    if case == 'purpose': m['queue_review']['gap'] = 'death-place'
    if case == 'mismatched-act': m['target']['target_key'] = 'baptism:I1'
    if case == 'recent-date': m['queue_review']['search_on'] = '2010'
    if case == 'include-living': extra += ['--include-living']
    if case == 'ignored-route-option': extra += ['--archives', 'does-not-exist.tsv']
    if case == 'recent-cutoff':
        m['queue_review']['search_on'] = '2010'
        extra += ['--living-after','2099']
    if case == 'bad-slug': source = 'A B'; m['queue_review']['source'] = source
    if case == 'duplicate-handle': T['places']['place2'] = dict(T['places']['place1'], gramps_id='P2')
    if case == 'raw-report': m = {'schema_version': 1, 'routes': [{'status': 'may-prioritise'}]}
    out = produce(tmp_path, T, m, *extra, source=source)
    assert out.returncode == 2 and out.stdout == ''
    assert 'EV-SECRET' not in out.stderr and 'Villa Quirell' not in out.stderr


def test_separately_reviewed_duplicate_observations_still_yield_one_task(tmp_path):
    T, m = route_fixture()
    m['signals'] += [dict(m['signals'][0]), dict(m['signals'][0], evidence_id='EV-2')]
    out = produce(tmp_path, T, m)
    assert out.returncode == 0 and len(out.stdout.splitlines()) == 1


def test_research_already_open_remains_exactly_as_it_was(tmp_path):
    T,m = route_fixture()
    proc = produce(tmp_path, T, m)
    assert proc.returncode == 0 and proc.stdout
    already = json.loads(proc.stdout)
    already.update(query='other verified parish 1839', note='keep original route', priority=61)
    q = tmp_path / 'queue.tsv'
    args = ['--queue', q, 'add', '--jsonl', '-', '--dedupe', '--keep-existing']
    assert cli(QUEUE, *args, input=json.dumps(already)+'\n').returncode == 0
    original = q.read_bytes()
    assert cli(QUEUE, *args, input=proc.stdout).returncode == 0
    assert q.read_bytes() == original
    assert b'other verified parish 1839' in original and b'keep original route' in original


def test_keep_existing_requires_deduplication_before_queue_is_created(tmp_path):
    q = tmp_path/'queue.tsv'
    proc = cli(QUEUE, '--queue', q, 'add', '--person', 'I1', '--keep-existing')
    assert proc.returncode == 2 and 'requires --dedupe' in proc.stderr and not q.exists()


def set_birth_family(T, child, father, mother=None, tag='one'):
    fh = 'family-' + tag
    f = {'handle': fh, 'gramps_id': 'F' + str(len(T['families'])+1), 'father_handle': father,
         'mother_handle': mother, 'child_ref_list': [dict(ref=child, frel={'string':'Birth'},
                                                        mrel={'string':'Birth'} if mother else '')],
         'event_ref_list': []}
    T['families'][fh] = f
    T['people'][child]['parent_family_list'].append(fh)
    for h in (father,mother):
        if h:
            T['people'][h]['family_list'].append(fh)
    return f


def ancestral_fixture():
    T,m = route_fixture()
    T['people']['root'] = person('root','I2','Almarzo','Quirell')
    T['people']['intermediate'] = person('intermediate','I3','Brineda','Quirell')
    set_birth_family(T,'intermediate','person1',tag='upper')
    set_birth_family(T,'root','intermediate',tag='lower')
    return T,m


def test_reviewed_ancestor_has_a_visible_reciprocal_birth_path_and_exact_priority(tmp_path):
    T,m = ancestral_fixture()
    out = produce(tmp_path,T,m,root='I2')
    assert (out.returncode,out.stderr)==(0,'')
    assert json.loads(out.stdout)['priority']==98
    assert json.loads(out.stdout)['person']=='I1'


@pytest.mark.parametrize('case', ['hypothetical','unknown-visible','private-birth-childref','private-relation',
                                  'private-intermediate','private-root','private-target','private-family','private-other-slot','no-parent-backlink',
                                  'no-child-backlink','missing-family-childref','duplicated-parent-backlink',
                                  'duplicated-child-backlink','duplicated-childref','competing-private-claim',
                                  'absent-birth-attestation','malformed-privacy','duplicate-intermediate-id'])
def test_direct_manifest_claim_cannot_replace_the_visible_birth_path(tmp_path,case):
    T,m=ancestral_fixture()
    upper=T['families']['family-upper']
    edge=upper['child_ref_list'][0]
    if case=='hypothetical': edge.update(frel={'string':'Unknown'},private=True)
    if case=='unknown-visible': edge['frel']={'string':'Unknown'}
    if case=='private-birth-childref': edge['private']=True
    if case=='private-relation': edge['frel']['private']=True
    if case=='private-intermediate': T['people']['intermediate']['private']=True
    if case=='private-root': T['people']['root']['private']=True
    if case=='private-target': T['people']['person1']['private']=True
    if case=='private-family': upper['private']=True
    if case=='private-other-slot':
        T['people']['other']=dict(person('other','I4','Almarzo','Zorvalo',fam=['family-upper']),private=True)
        upper['mother_handle']='other'
        edge['mrel']={'string':'Birth'}
    if case=='no-parent-backlink': T['people']['person1']['family_list']=[]
    if case=='no-child-backlink': T['people']['intermediate']['parent_family_list']=[]
    if case=='missing-family-childref': upper['child_ref_list']=[]
    if case=='duplicated-parent-backlink': T['people']['person1']['family_list'].append('family-upper')
    if case=='duplicated-child-backlink': T['people']['intermediate']['parent_family_list'].append('family-upper')
    if case=='duplicated-childref': upper['child_ref_list'].append(dict(edge))
    if case=='competing-private-claim':
        T['families']['competitor']=dict(upper,handle='competitor',gramps_id='F9',private=True)
    if case=='absent-birth-attestation': del edge['frel']
    if case=='malformed-privacy': edge['private']=0
    if case=='duplicate-intermediate-id': T['people']['other']=person('other','i3','Zorvalo','Almarzo')
    out=produce(tmp_path,T,m,root='I2')
    assert (out.returncode,out.stdout,out.stderr)==(0,'','')


def test_verified_priority_ignores_a_shorter_unknown_branch(tmp_path):
    T,m=ancestral_fixture()
    rootfam=T['families']['family-lower']
    rootfam['mother_handle']='shortcut'
    rootfam['child_ref_list'][0]['mrel']={'string':'Birth'}
    for tag,gid in [('shortcut','I4'),('extended','I5')]:
        T['people'][tag]=person(tag,gid,'Almarzo','Quirell')
    T['people']['shortcut']['family_list']=['family-lower']
    shortcut=set_birth_family(T,'shortcut','person1',tag='shortcut')
    shortcut['child_ref_list'][0]['frel']={'string':'Unknown'}
    T['families']['family-upper']['father_handle']='extended'
    T['people']['person1']['family_list'].remove('family-upper')
    T['people']['extended']['family_list'].append('family-upper')
    set_birth_family(T,'extended','person1',tag='long')
    out=produce(tmp_path,T,m,root='I2')
    assert out.returncode==0 and json.loads(out.stdout)['priority']==97


@pytest.mark.parametrize('container,mark', [('manifest',True),('target',True),('signal',True),('review',True),
                                           ('competing',True),('nested',True),('signal',None),('signal',0),
                                           ('signal','false'),('target',False),('review',False)])
def test_private_or_invalid_manifest_marks_fail_without_leaking_identifiers(tmp_path,container,mark):
    T,m=route_fixture()
    if container=='competing':
        m['signals'].append(dict(m['signals'][0],evidence_id='EV-SECOND',place_ids=['P3']))
    if container=='nested': m['signals'][0]['annotations']=[{'unused':{'private':mark}}]
    else:
        scopes={'manifest':m,'target':m['target'],'signal':m['signals'][0],
               'review':m['queue_review'],'competing':m['signals'][-1]}
        scopes[container]['private']=mark
    out=produce(tmp_path,T,m)
    if mark is False:
        assert out.returncode==0 and json.loads(out.stdout)['person']=='I1'
    else:
        assert out.returncode==2 and out.stdout==''
        assert not any(v in out.stderr for v in ('EV-SECRET','EV-SECOND','I1','Villa Quirell'))


def test_a_reciprocal_cycle_is_not_a_direct_line(tmp_path):
    T,m=ancestral_fixture()
    set_birth_family(T,'person1','root',tag='cycle')
    out=produce(tmp_path,T,m,root='I2')
    assert out.returncode==2 and not out.stdout and 'I1' not in out.stderr
