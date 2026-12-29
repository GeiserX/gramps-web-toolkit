from gwt_fetch import iiif


class NotFound(Exception):
    def __init__(self):
        self.response = type("R", (), {"status_code": 404})()


class Client:
    def json(self, url, **kw):
        raise NotFound()


class Empty:
    rows = {}

    def find(self, stem):
        return None


def test_a_unit_without_info_json_says_the_server_has_no_iiif_endpoint(capsys):
    assert not iiif._fetch_native(Client(), Empty(), "0001_a", "a", "https://archive.invalid/a", "s", "r")
    assert "no IIIF Image API endpoint" in capsys.readouterr().err
