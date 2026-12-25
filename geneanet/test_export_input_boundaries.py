import gzip
import json
import os

import pytest

import gwt_geneanet as g


def record(rid='example-1'):
    return dict(record_id=rid, structured=True, kind='birth', place='Villazul', date='1800-01-02',
                date_raw='2 janvier 1800', source='R1', url='https://example.org/1',
                person=dict(name='Ana Zorvalo', father='Luis Quirell'))


FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')


def run_export(tmp_path, records, verdict, capsys):
    rp = tmp_path / 'records.jsonl'; vp = tmp_path / 'verdicts.json'
    rp.write_text(''.join(json.dumps(item) + '\n' for item in records)); vp.write_text(json.dumps(verdict))
    rc = g.main(['export', '--records', str(rp), '--verdicts', str(vp)])
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.mark.parametrize('records, verdict', [
    ([record()], []),
    ([record()], {'results': {}}),
    ([record()], {'results': [None]}),
    ([record()], {'results': [{'record_id': []}]}),
    ([record()], {'results': [{'record_id':'example-1', 'verdict': 'new'},
                              {'record_id':'example-1', 'verdict': 'conflict'}]}),
    ([record(), None], {'results': []}),
    ([record(), {'structured': True}], {'results': []}),
    ([record(), record([])], {'results': []}),
    ([record(), dict(record('other'), person=[])], {'results': []}),
    ([record(), dict(record('other'), place=['Villazul'])], {'results': []}),
    ([record()], {'results': [{'record_id': 'example-1', 'verdict': 'invented'}]}),
    ([record()], {'results': [{'record_id': 'example-1'}]}),
    ([record()], {'results': [{'record_id': 'example-1', 'verdict': 'masked'}]}),
    ([dict(record(), date=[], date_raw='2 janvier 1800')], {'results': []}),
    ([dict(record(), person={'name':'Ana Zorvalo', 'father':[]})], {'results': []}),
])
def test_wrong_or_conflicting_input_never_prints_half_a_csv(tmp_path, records, verdict, capsys):
    rc, stdout, stderr = run_export(tmp_path, records, verdict, capsys)
    assert rc == 2 and stdout == '' and stderr.startswith('gwt-geneanet:')
    assert 'Ana Zorvalo' not in stderr


def test_valid_export_and_unmatched_rows_keep_existing_behavior(tmp_path, capsys):
    rc, out, err = run_export(tmp_path, [record(), {'structured': False}, record('example-2')],
                              {'results': [{'record_id': 'example-1', 'verdict': 'new'},
                                           {'record_id': '', 'verdict': 'masked'},
                                           {'record_id': '', 'verdict': 'unread'}]}, capsys)
    assert rc == 0 and err == ''
    lines = out.splitlines()
    assert len(lines) == 3 and lines[0].startswith('record_id,')
    assert lines[1].startswith('example-1,') and lines[1].endswith(',new,')
    assert lines[2].startswith('example-2,') and lines[2].endswith(',,')


@pytest.mark.parametrize('content', [gzip.compress(b'{}', mtime=0)[:-4], b'\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x00\xff' + b'\x00'*8])
def test_broken_local_gzip_returns_short_error_no_traceback(tmp_path, capsys, content):
    p = tmp_path / 'dump.json.gz'; p.write_bytes(content)
    rc = g.main(['gaps', '--dump', str(p), '--surnames', 'Zorvalo'])
    out = capsys.readouterr()
    assert rc == 2 and out.out == '' and out.err.count('\n') == 1 and 'gzip' in out.err


def test_structured_anonymous_extract_never_borrows_anonymous_verdict(tmp_path, capsys):
    for results in ([], [{'record_id': '', 'verdict': 'confirms', 'why': 'another anonymous extract'}]):
        rc, out, err = run_export(tmp_path, [record('')], {'results': results}, capsys)
        assert rc == 0 and not err
        assert out.splitlines()[1].startswith(',https://example.org/1,')
        assert out.splitlines()[1].endswith(',,')
    rc, out, err = run_export(tmp_path, [dict(record(''), url='')], {'results': []}, capsys)
    assert rc == 0 and not err and out.splitlines()[1].startswith(',,birth,')


def test_masked_structured_conflict_does_not_export_fields(tmp_path, capsys):
    rc, out, err = run_export(tmp_path, [dict(record(), masked=True)], {'results': []}, capsys)
    assert rc == 2 and not out and 'masked record cannot also be structured' in err
    rc, out, err = run_export(tmp_path, [{'structured':False, 'masked':True, 'record_id':''}], {'results': []}, capsys)
    assert rc == 0 and len(out.splitlines()) == 1 and not err


def test_english_marriage_extract_without_url_or_title_exports_without_verdict(tmp_path, capsys):
    with open(os.path.join(FIXTURES, 'marriage_en.txt'), encoding='utf-8') as handle:
        text = handle.read()
    body = '\n'.join(line for line in text.splitlines() if not line.startswith(('URL:', 'Título:')))
    parsed = g.parse_record(body)
    assert parsed['structured'] is True and parsed['masked'] is False and parsed['record_id'] == ''
    assert parsed['husband']['name'] == 'Basile Ormond Rouvel' and parsed['wife']['name'] == 'Albane Duperray'
    for results in ([], [{'record_id': '', 'verdict': 'confirms', 'why': 'anonymous verdict'}]):
        rc, out, err = run_export(tmp_path, [parsed], {'results': results}, capsys)
        assert rc == 0 and not err
        line = out.splitlines()[1]
        assert line.startswith(',,M,1912-09-03,Villeneuve/Exemple,6NUM8/1/012,Basile Ormond Rouvel,')
        assert 'Albane Duperray' in line and line.endswith(',,')
