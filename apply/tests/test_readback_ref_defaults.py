"""The server fills the empty lists of a reference we wrote bare; that is not a readback mismatch."""
import pytest
from fake_api import FakeGrampsWeb
from gwt_apply.client import Client, ApiError

DEFAULTS = {'event_ref_list': {'attribute_list': [], 'citation_list': [], 'note_list': [], 'private': False},
            'child_ref_list': {'citation_list': [], 'note_list': [], 'private': False}}


def setup(tmp_path, kind):
    f = FakeGrampsWeb()
    if kind == 'person':
        f.add('people', {'handle': 'pp', 'event_ref_list': []})
    else:
        f.add('people', {'handle': 'c1', 'family_list': [], 'parent_family_list': []})
        f.add('families', {'handle': 'ff', 'child_ref_list': [], 'type': 'Unknown'})
    c = Client('https://gw.example', 'u', 'pw', tree='tree-test', dry_run=False, session=f, log_path=str(tmp_path / 'log.jsonl'))
    c.login()
    c.readback_waits = (0, 0)
    return f, c


def fill_like_the_server(f, ns, handle, key):
    obj = f.store[ns][handle]
    obj[key] = [{**DEFAULTS[key], **r} for r in obj[key]]


@pytest.mark.parametrize('kind', ['person', 'family'])
def test_defaults_the_server_adds_to_a_new_reference_still_verify(tmp_path, kind):
    f, c = setup(tmp_path, kind)
    real = f.request
    cls, ns, handle, key, ref = (('Person', 'people', 'pp', 'event_ref_list', {'_class': 'EventRef', 'ref': 'e1', 'role': 'Primary'})
                                 if kind == 'person' else
                                 ('Family', 'families', 'ff', 'child_ref_list', {'_class': 'ChildRef', 'ref': 'c1', 'frel': 'Birth', 'mrel': 'Birth'}))
    obj = c.get_live(cls, handle)
    obj['_class'] = cls
    obj[key] = [ref]

    def request(method, url, **kw):
        out = real(method, url, **kw)
        if method == 'PUT':
            fill_like_the_server(f, ns, handle, key)
        return out
    f.request = request
    c.update(obj)
    assert len(f.writes()) == 1


def test_a_changed_reference_is_still_a_mismatch(tmp_path):
    f, c = setup(tmp_path, 'person')
    real = f.request
    obj = c.get_live('Person', 'pp')
    obj['_class'] = 'Person'
    obj['event_ref_list'] = [{'_class': 'EventRef', 'ref': 'e1', 'role': 'Primary'}]

    def request(method, url, **kw):
        out = real(method, url, **kw)
        if method == 'PUT':
            fill_like_the_server(f, 'people', 'pp', 'event_ref_list')
            f.store['people']['pp']['event_ref_list'][0]['role'] = 'Witness'
        return out
    f.request = request
    with pytest.raises(ApiError, match='readback differs'):
        c.update(obj)


def test_a_reference_the_server_marked_private_is_a_mismatch(tmp_path):
    f, c = setup(tmp_path, 'person')
    real = f.request
    obj = c.get_live('Person', 'pp')
    obj['_class'] = 'Person'
    obj['event_ref_list'] = [{'_class': 'EventRef', 'ref': 'e1', 'role': 'Primary'}]

    def request(method, url, **kw):
        out = real(method, url, **kw)
        if method == 'PUT':
            fill_like_the_server(f, 'people', 'pp', 'event_ref_list')
            f.store['people']['pp']['event_ref_list'][0]['private'] = True
        return out
    f.request = request
    with pytest.raises(ApiError, match='readback differs'):
        c.update(obj)


@pytest.mark.parametrize('key,empty,nonempty', [
    ('placeref_list', {'date': None}, {'date': {'dateval': [0, 0, 1850, False]}}),
    ('reporef_list', {'private': False, 'note_list': []}, {'note_list': ['n1']}),
    ('media_list', {'private': False, 'attribute_list': [], 'citation_list': [], 'note_list': [], 'rect': None},
     {'rect': [1, 2, 3, 4]}),
    ('alternate_names', {'private': False, 'date': None, 'citation_list': [], 'note_list': [],
                         'call': '', 'nick': '', 'suffix': '', 'title': ''}, {'private': True}),
    ('alt_names', {'date': None}, {'date': {'dateval': [1, 1, 1800, False]}}),
])
def test_optional_reference_metadata_must_stay_empty(key, empty, nonempty):
    ref = {'value': 'Example'} if key == 'alt_names' else (
        {'first_name': 'Example'} if key == 'alternate_names' else {'ref': 'e1'})
    intended = Client._update_state({key: [ref]})
    assert Client._update_state({key: [{**ref, **empty}]}) == intended
    assert Client._update_state({key: [{**ref, **empty, **nonempty}]}) != intended
    assert Client._update_state({key: [{**ref, 'unexpected': False}]}) != intended
