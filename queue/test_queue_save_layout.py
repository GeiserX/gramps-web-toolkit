import pytest

import gwt_queue as queue


HEADER = '\t'.join(queue.COLUMNS)


def task_cells():
    return ['q1' if c == 'id' else 'open' if c == 'status' else '' for c in queue.COLUMNS]


def state(path):
    s = path.stat()
    return path.read_bytes(), s.st_ino, s.st_mtime_ns, s.st_mode


@pytest.mark.parametrize('command', [('stats',), ('report',), ('claim', '--lane', 'right'),
                                     ('add', '--person', 'I901')])
@pytest.mark.parametrize('kind', ['foreign', 'partial-header', 'overwide'])
def test_save_refuses_nonqueue_or_nonempty_extra_cells_without_a_write(tmp_path, capsys, command, kind):
    path = tmp_path / 'queue.tsv'
    text = {'foreign': 'title\tvalue\nExample\tKeep this\n',
            'partial-header': 'id\tlabel\nq1\tKeep this\n',
            'overwide': HEADER+'\n'+'\t'.join(task_cells())+'\tkeep this\n'}[kind]
    path.write_text(text)
    before = state(path)
    assert queue.main(['--queue', str(path), *command]) == 2
    c = capsys.readouterr()
    assert c.out == '' and state(path) == before
    reason = 'more columns' if kind == 'overwide' else 'queue header'
    assert reason in c.err and 'Keep this' not in c.err and 'keep this' not in c.err


def test_layout_check_runs_before_callback_but_does_not_change_read_only_path(tmp_path):
    path = tmp_path / 'queue.tsv'
    path.write_text('title\tvalue\nAnything\tNo change\n')
    before = state(path)
    read = []
    assert queue.with_queue(str(path), lambda rows: (read.extend(rows), 0), write=False) == 0
    assert read and state(path) == before
    with pytest.raises(ValueError):
        queue.with_queue(str(path), lambda rows: pytest.fail('invalid file reached a write callback'))
    assert state(path) == before


def test_blank_padding_and_bom_do_not_prevent_normal_save(tmp_path, capsys):
    path = tmp_path / 'queue.tsv'
    path.write_text('\n'+HEADER+'\t \n'+'\t'.join(task_cells())+'\t\t \n', encoding='utf-8-sig')
    assert queue.main(['--queue', str(path), 'claim', '--lane', 'right']) == 0
    assert capsys.readouterr().out.startswith('q1\t')
    assert queue.read_file(str(path))[0]['status'] == 'claimed'


def test_unreadable_queue_is_not_saved_and_error_omits_file_contents(tmp_path, capsys):
    path = tmp_path / 'queue.tsv'
    path.write_bytes(b'invented test bytes\xff')
    before = state(path)
    assert queue.main(['--queue', str(path), 'claim', '--lane', 'right']) == 2
    c = capsys.readouterr()
    assert c.out == '' and 'cannot read the queue for saving' in c.err
    assert 'invented test' not in c.err and str(path) not in c.err and state(path) == before
