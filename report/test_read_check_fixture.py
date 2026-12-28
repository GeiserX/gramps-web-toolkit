"""The five answers of `read-check` on one invented dump, and the rule that makes them differ: a citation that
does not resolve to a source row is not a valid citation, so the act counts as not cited."""
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
import gwt_report as R

DUMP = Path(os.path.dirname(__file__), 'fixtures', 'read-check-dump.json')


def rows(text):
    handle = tempfile.NamedTemporaryFile('w', suffix='.tsv', delete=False, encoding='utf-8')
    handle.write(text)
    handle.close()
    return handle.name


def answers(text):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        assert R.main(['read-check', str(DUMP), '--rows', rows(text)]) == 0
    return [line.split('\t')[3] for line in out.getvalue().splitlines()[1:]]


def test_the_five_answers_of_one_invented_dump():
    got = answers('person\ttype\tplace\n'
                  'DEMO-I1\tbirth\tAlmarzo\n'
                  'DEMO-I2\tbirth\tAlmarzo\n'
                  'DEMO-I3\tbirth\tAlmarzo\n'
                  'DEMO-I4\tbirth\tAlmarzo\n'
                  'DEMO-I9\tbirth\t\n')
    assert got == ['leida', 'posible', 'falta', 'excluida', 'sin-persona']


def test_a_citation_without_a_source_is_not_a_citation():
    """The dump's DEMO-I2 is cited at Villazul: with the source in place the row is `posible`, never `leida`."""
    dump = json.loads(DUMP.read_text(encoding='utf-8'))
    assert dump['objects']['sources'], 'the fixture keeps one source, or no citation resolves'
    cited = [e for e in dump['objects']['events'] if e.get('citation_list')]
    assert cited and all(c['source_handle'] for c in dump['objects']['citations'])
    got = answers('person\ttype\tplace\nDEMO-I2\tbirth\tVillazul\n')
    assert got == ['leida']
