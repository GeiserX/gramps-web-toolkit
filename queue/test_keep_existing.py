"""Admission uses the queue's existing lock and preserves matched rows when requested."""
import json
from pathlib import Path
import subprocess
import sys

import pytest


QUEUE = Path(__file__).with_name('gwt_queue.py')


def command(q, *args, stdin=None):
    return subprocess.run([sys.executable, str(QUEUE), '--queue', str(q), 'add', *args],
                          input=stdin, capture_output=True, text=True)


def test_keep_existing_leaves_a_matching_open_row_unchanged(tmp_path):
    q = tmp_path/'invented-queue.tsv'
    key = 'i1:search:invented:birth-place'
    first = command(q, '--person', 'I1', '--dedupe-key', key, '--source', 'invented',
                    '--query', 'original query', '--note', 'original route', '--priority', '61')
    assert first.returncode == 0, first.stderr
    before = q.read_bytes()
    seed = json.dumps(dict(person='I1', label='Zorvalo Brineda', dedupe_key=key, source='invented',
                           query='new query', note='new route', priority=80))+'\n'
    second = command(q, '--jsonl', '-', '--dedupe', '--keep-existing', stdin=seed)
    assert second.returncode == 0 and q.read_bytes() == before, second.stderr
    assert 'old query' not in second.stdout and 'original query' in second.stdout
    refresh = command(q, '--jsonl', '-', '--dedupe', stdin=seed)
    assert refresh.returncode == 0 and q.read_bytes() != before
    assert 'new query' in refresh.stdout


def test_keep_existing_is_refused_without_a_dedupe_gate(tmp_path):
    q = tmp_path/'invented-queue.tsv'
    result = command(q, '--person', 'I1', '--keep-existing')
    assert result.returncode == 2 and 'requires --dedupe' in result.stderr and not q.exists()


@pytest.mark.parametrize('legacy_key,legacy_query', [
    ('i1:search:invented', 'collapsed multisource lookup'),
    ('old-key-other-shape', 'Zorvalo, Brineda 1840'),
    ('', 'Zorvalo Brineda 1840'),
])
def test_keep_existing_does_not_duplicate_grouped_work_or_the_same_search(tmp_path,legacy_key,legacy_query):
    q = tmp_path/'invented-queue.tsv'
    old = command(q, '--person', 'I1', '--source', 'invented', '--dedupe-key', legacy_key,
                  '--query', legacy_query, '--note', 'do not replace')
    assert old.returncode == 0, old.stderr
    before = q.read_bytes()
    seed = json.dumps(dict(person='I1', dedupe_key='i1:search:invented:birth-place', source='invented',
                           query='Zorvalo Brineda 1840', note='separate route'))+'\n'
    same = command(q, '--jsonl', '-', '--dedupe', '--keep-existing', stdin=seed)
    assert same.returncode == 0 and q.read_bytes() == before, same.stderr
    assert 'do not replace' in same.stdout


def test_keep_existing_accepts_another_gap_with_a_distinct_query(tmp_path):
    q = tmp_path/'invented-queue.tsv'
    old = command(q, '--person', 'I1', '--source', 'invented', '--dedupe-key', 'i1:search:invented:death-place',
                  '--query', 'Zorvalo Brineda 1900', '--note', 'do not replace')
    assert old.returncode == 0, old.stderr
    seed = json.dumps(dict(person='I1', dedupe_key='i1:search:invented:birth-place', source='invented',
                           query='Zorvalo Brineda 1840', note='separate route'))+'\n'
    other = command(q, '--jsonl', '-', '--dedupe', '--keep-existing', stdin=seed)
    assert other.returncode == 0 and 'separate route' in other.stdout
    assert b'do not replace' in q.read_bytes() and b'separate route' in q.read_bytes()
