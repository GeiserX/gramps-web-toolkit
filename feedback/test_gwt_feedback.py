"""Tests for the friction log: the note, its id, the per-agent store and the dump without duplicates."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import gwt_feedback as fb


def nota(**over):
    base = dict(command='gwt-fetch ad37-units demo-ark --out /tmp/x',
                expected='la lista de vistas', got='403 con el cuerpo vacío')
    base.update(over)
    return fb.make_note(base.pop('command'), base.pop('expected'), base.pop('got'), **base)


def test_fingerprint_ignores_spacing_and_case():
    uno = fb.fingerprint('gwt-fetch  X', 'la   lista', '403\ncon el cuerpo vacío')
    dos = fb.fingerprint('GWT-FETCH X', 'la lista', '403 con el cuerpo vacío')
    assert uno == dos
    assert uno != fb.fingerprint('gwt-fetch X', 'la lista', '404')


def test_make_note_carries_the_fields_and_a_utc_stamp():
    row = nota(agent='lane-2', kind='hueco', cost='M', case='DEMO-AD37 DEMO-259/7')
    assert row['id'] == fb.fingerprint(row['command'], row['expected'], row['got'])
    assert row['ts'].endswith('+00:00') and 'T' in row['ts']
    assert (row['agent'], row['kind'], row['cost'], row['case']) == ('lane-2', 'hueco', 'M', 'DEMO-AD37 DEMO-259/7')


@pytest.mark.parametrize('field,valor,trozo', [
    ('command', '  ', 'command'),
    ('expected', '', 'expected'),
    ('got', '', 'happened'),
])
def test_make_note_rejects_a_note_without_its_three_parts(field, valor, trozo):
    with pytest.raises(fb.FeedbackError) as error:
        nota(**{field: valor})
    assert trozo in str(error.value)


def test_make_note_rejects_unknown_kind_and_cost():
    with pytest.raises(fb.FeedbackError):
        nota(kind='capricho')
    with pytest.raises(fb.FeedbackError):
        nota(cost='XL')
    assert nota(cost='')['cost'] == ''


def test_agent_file_never_escapes_the_store(tmp_path):
    path = fb.agent_file(tmp_path, '../../etc/passwd')
    assert path.parent == tmp_path
    assert path.name == 'etc-passwd.jsonl'


def test_add_note_writes_one_private_line_and_refuses_the_same_note(tmp_path):
    row = nota(agent='lane-1')
    assert fb.add_note(tmp_path, row) is True
    path = fb.agent_file(tmp_path, 'lane-1')
    lines = path.read_text(encoding='utf-8').splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])['id'] == row['id']
    assert oct(os.stat(path).st_mode & 0o777) == '0o600'
    assert oct(os.stat(tmp_path).st_mode & 0o777) == '0o700'
    # the same words again, with extra spaces: the same note, not a second one
    again = nota(agent='lane-1', got='403  con el cuerpo vacío ')
    assert fb.add_note(tmp_path, again) is False
    assert len(path.read_text(encoding='utf-8').splitlines()) == 1


def test_collect_merges_the_agents_and_reports_bad_lines(tmp_path):
    fb.add_note(tmp_path, nota(agent='lane-1'))
    fb.add_note(tmp_path, nota(agent='lane-2'))
    fb.add_note(tmp_path, nota(agent='lane-2', command='gwt-check dump', expected='el árbol', got='sin fichero'))
    with open(fb.agent_file(tmp_path, 'lane-3'), 'w', encoding='utf-8') as handle:
        handle.write('no es json\n{"id": "abc", "ts": "x"}\n')
    notes, bad = fb.collect(tmp_path)
    assert len(notes) == 2
    assert len(bad) == 2
    shared = [note for note in notes if note['command'].startswith('gwt-fetch')][0]
    assert sorted(shared['agents']) == ['lane-1', 'lane-2']


def test_merge_appends_after_the_last_number_and_is_idempotent():
    page = '# Backlog\n\n## 1. Uno\n\n**Qué pasa.** x\n\n## 7. Siete\n\n**Qué pasa.** y\n'
    row = nota()
    text, added, skipped = fb.merge(page, [row])
    assert (len(added), skipped) == (1, [])
    assert '## 8. gwt-fetch ad37-units demo-ark --out /tmp/x: la lista de vistas' in text
    assert fb.MARKER % row['id'] in text
    assert '**Cost.** S' in text
    otra = nota(command='gwt-check dump', expected='el árbol', got='sin fichero')
    dos, added_dos, _ = fb.merge(page, [row, otra])
    assert '(fallo).\n\n## 9. gwt-check dump' in dos  # one entry does not run into the next
    assert len(added_dos) == 2
    again, added2, skipped2 = fb.merge(text, [row])
    assert added2 == [] and skipped2 == [row]
    assert again == text


def test_merge_skips_a_note_another_page_run_already_wrote():
    row = nota()
    page = '# Backlog\n\n' + fb.section(row, 3)
    text, added, skipped = fb.merge(page, [row])
    assert (added, len(skipped)) == ([], 1)
    assert text == page.rstrip('\n') + '\n'


def test_merge_recognises_an_entry_written_by_hand_without_a_marker():
    row = nota()
    page = ('# Backlog\n\n## 4. `gwt-fetch ad37-units demo-ark --out /tmp/x`: la lista de vistas\n\n'
            '**Qué pasa.**  403 con el cuerpo vacío\n\n**Coste.** S\n')
    text, added, skipped = fb.merge(page, [row])
    assert (added, skipped) == ([], [row])
    assert text == page.rstrip('\n') + '\n'


def test_merge_still_skips_an_entry_written_in_the_old_spanish_template():
    """A page dumped before the translation keeps deduplicating: same command, same story, no marker."""
    row = nota()
    page = ('# Backlog\n\n## 4. `gwt-fetch ad37-units demo-ark --out /tmp/x`: la lista de vistas\n\n'
            '**Qué pasa.** 403 con el cuerpo vacío\n\n'
            '**Cómo comprobarlo.** `gwt-fetch ad37-units demo-ark --out /tmp/x`\n\n'
            '**Coste.** S\n\n'
            '**Origen.** Nota de lane-1, 2026-12-27 (fallo).\n')
    text, added, skipped = fb.merge(page, [row])
    assert (added, skipped) == ([], [row])
    assert text == page.rstrip('\n') + '\n'


def test_section_renders_the_english_template():
    block = fb.section(nota(agent='lane-1'), 5)
    assert block.startswith('## 5. gwt-fetch ad37-units demo-ark --out /tmp/x: la lista de vistas\n')
    assert fb.MARKER % nota()['id'] in block
    for label in ('**What happens.**', '**How to check it.**', '**Cost.**', '**Source.** Note from lane-1'):
        assert label in block


def test_merge_still_honours_the_marker_of_an_entry_edited_by_hand():
    row = nota()
    page = '# Backlog\n\n' + fb.section(row, 3).replace('403 con el cuerpo vacío', '403, y el fichero no se escribe')
    text, added, skipped = fb.merge(page, [row])
    assert (added, skipped) == ([], [row])
    assert text == page.rstrip('\n') + '\n'


def test_merge_still_writes_a_note_whose_command_is_on_the_page_but_not_its_story():
    row = nota()
    page = ('# Backlog\n\n## 4. `gwt-fetch ad37-units demo-ark --out /tmp/x`: la lista de vistas\n\n'
            '**Qué pasa.** 404 y el fichero no se escribe\n')
    text, added, skipped = fb.merge(page, [row])
    assert (len(added), skipped) == (1, [])
    assert fb.MARKER % row['id'] in text


def test_merge_recognises_the_same_hand_written_entry_twice_without_growing_the_page():
    row = nota()
    page = ('# Backlog\n\n## 4. `gwt-fetch ad37-units demo-ark --out /tmp/x`: la lista de vistas\n\n'
            '**Qué pasa.** 403 con el cuerpo vacío\n')
    once, _, _ = fb.merge(page, [row])
    twice, added, skipped = fb.merge(once, [row])
    assert (added, skipped) == ([], [row])
    assert twice == once


def test_dump_writes_new_notes_and_leaves_the_page_alone_when_nothing_is_new(tmp_path, capsys):
    store = tmp_path / 'store'
    page = tmp_path / 'backlog.md'
    page.write_text('# Backlog\n\n## 1. Uno\n', encoding='utf-8')
    fb.add_note(store, nota())
    assert fb.main(['--store', str(store), 'dump', '--page', str(page)]) == 0
    written = page.read_text(encoding='utf-8')
    assert '## 2. gwt-fetch ad37-units' in written
    assert fb.main(['--store', str(store), 'dump', '--page', str(page)]) == 0
    assert page.read_text(encoding='utf-8') == written
    assert '1 already there' in capsys.readouterr().out


def test_dump_refuses_to_touch_the_page_when_the_store_has_a_bad_line(tmp_path, capsys):
    store = tmp_path / 'store'
    store.mkdir()
    page = tmp_path / 'backlog.md'
    page.write_text('# Backlog\n', encoding='utf-8')
    fb.add_note(store, nota())
    with open(fb.agent_file(store, 'roto'), 'w', encoding='utf-8') as handle:
        handle.write('{no}\n')
    assert fb.main(['--store', str(store), 'dump', '--page', str(page)]) == 2
    assert page.read_text(encoding='utf-8') == '# Backlog\n'
    assert 'the page is left alone' in capsys.readouterr().err


def test_dry_run_shows_the_entry_without_writing(tmp_path, capsys):
    store = tmp_path / 'store'
    page = tmp_path / 'backlog.md'
    page.write_text('# Backlog\n\n## 4. Cuatro\n', encoding='utf-8')
    fb.add_note(store, nota())
    assert fb.main(['--store', str(store), 'dump', '--page', str(page), '--dry-run']) == 0
    out = capsys.readouterr()
    assert '## 5. gwt-fetch ad37-units' in out.out
    assert '1 new note(s)' in out.err
    assert page.read_text(encoding='utf-8') == '# Backlog\n\n## 4. Cuatro\n'


def test_add_and_list_through_the_cli(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv('GWT_FEEDBACK_DIR', str(tmp_path / 'state'))
    monkeypatch.setenv('GWT_AGENT', 'lane-9')
    assert fb.main(['add', '--command', 'gwt-fetch ad37-units demo-ark',
                    '--expected', 'la lista', '--got', '403 sin cuerpo', '--kind', 'hueco']) == 0
    first = capsys.readouterr().out
    assert 'note ' in first and 'lane-9.jsonl' in first
    assert fb.main(['add', '--command', 'gwt-fetch ad37-units demo-ark',
                    '--expected', 'la lista', '--got', '403 sin cuerpo']) == 0
    assert 'already there' in capsys.readouterr().out
    assert fb.main(['list', '--json']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['count'] == 1
    assert payload['notes'][0]['agent'] == 'lane-9'
    assert payload['notes'][0]['kind'] == 'hueco'


def test_list_text_names_the_command_and_what_was_expected(tmp_path, capsys):
    store = tmp_path / 'store'
    fb.add_note(store, nota(agent='lane-1'))
    assert fb.main(['--store', str(store), 'list']) == 0
    out = capsys.readouterr().out
    assert 'lane-1' in out and 'la lista de vistas' in out
    empty = tmp_path / 'vacio'
    assert fb.main(['--store', str(empty), 'list']) == 0
    assert 'no notes' in capsys.readouterr().out


def test_a_bad_note_exits_two_with_the_reason(tmp_path, capsys):
    assert fb.main(['--store', str(tmp_path), 'add', '--command', 'gwt-fetch', '--expected', '',
                    '--got', 'nada']) == 2
    assert 'expected' in capsys.readouterr().err
    with pytest.raises(SystemExit) as salida:
        fb.main(['--store', str(tmp_path), 'add', '--command', 'gwt-fetch', '--expected', 'x',
                 '--got', 'y', '--kind', 'capricho'])
    assert salida.value.code == 2


def test_list_limit_keeps_the_newest(tmp_path, capsys):
    store = tmp_path / 'store'
    vieja = dict(nota(agent='lane-1'), ts='2026-12-27T10:00:00+00:00')
    nueva = dict(nota(agent='lane-1', command='gwt-check dump'), ts='2026-12-27T11:00:00+00:00')
    fb.add_note(store, vieja)
    fb.add_note(store, nueva)
    assert fb.main(['--store', str(store), 'list', '--limit', '1', '--json']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['count'] == 1
    assert payload['notes'][0]['command'] == 'gwt-check dump'


def test_list_filters_by_agent_only_when_asked(tmp_path, capsys):
    store = tmp_path / 'store'
    fb.add_note(store, nota(agent='lane-1'))
    fb.add_note(store, nota(agent='lane-2', command='gwt-check dump'))
    assert fb.main(['--store', str(store), 'list', '--agent', 'lane-2', '--json']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['count'] == 1
    assert payload['notes'][0]['agents'] == ['lane-2']
    assert fb.main(['--store', str(store), 'list', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['count'] == 2


def test_skip_keeps_a_note_out_of_the_page(tmp_path, capsys):
    store = tmp_path / 'store'
    page = tmp_path / 'backlog.md'
    page.write_text('# Backlog\n\n## 1. Uno\n', encoding='utf-8')
    row = nota()
    fb.add_note(store, row)
    assert fb.main(['--store', str(store), 'skip', row['id'], '--porque', 'ya está en la lista de 72']) == 0
    assert 'skipped %s' % row['id'] in capsys.readouterr().out
    assert fb.main(['--store', str(store), 'dump', '--page', str(page)]) == 0
    out = capsys.readouterr().out
    assert '0 new note(s)' in out and '1 skipped' in out
    assert page.read_text(encoding='utf-8') == '# Backlog\n\n## 1. Uno\n'
    assert fb.main(['--store', str(store), 'list', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['count'] == 0


def test_skip_twice_says_it_was_already_skipped(tmp_path, capsys):
    store = tmp_path / 'store'
    row = nota()
    fb.add_note(store, row)
    assert fb.main(['--store', str(store), 'skip', row['id'], '--porque', 'cubierta']) == 0
    assert fb.main(['--store', str(store), 'skip', row['id'], '--porque', 'otra vez']) == 0
    assert 'already skipped' in capsys.readouterr().out
    assert len((store / fb.SKIPPED_FILE).read_text(encoding='utf-8').splitlines()) == 1


def test_skip_needs_a_real_id_and_a_reason(tmp_path, capsys):
    assert fb.main(['--store', str(tmp_path), 'skip', 'no-es-un-id', '--porque', 'x']) == 2
    assert '12 hex digits' in capsys.readouterr().err
    assert fb.main(['--store', str(tmp_path), 'skip', '0123456789ab', '--porque', ' ']) == 2
    assert 'say why it is skipped' in capsys.readouterr().err


def test_skip_an_id_the_store_does_not_have_says_so(tmp_path, capsys):
    assert fb.main(['--store', str(tmp_path), 'skip', '0123456789ab', '--porque', 'cubierta']) == 0
    assert 'not in the store' in capsys.readouterr().out


def test_a_broken_skipped_file_stops_the_dump(tmp_path, capsys):
    store = tmp_path / 'store'
    fb.add_note(store, nota())
    page = tmp_path / 'backlog.md'
    page.write_text('# Backlog\n', encoding='utf-8')
    (store / fb.SKIPPED_FILE).write_text('{roto}\n', encoding='utf-8')
    assert fb.main(['--store', str(store), 'dump', '--page', str(page)]) == 2
    assert page.read_text(encoding='utf-8') == '# Backlog\n'
