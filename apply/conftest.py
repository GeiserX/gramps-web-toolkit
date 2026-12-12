# keeps apply/ on sys.path so the tests import gwt_apply without installing it

import pytest


@pytest.fixture(autouse=True)
def no_readback_waits(monkeypatch):
    """A readback that never matches waits 0.4 + 1 + 2 seconds per write by default; tests do not wait."""
    from gwt_apply.client import Client
    init = Client.__init__

    def quick(self, *a, **kw):
        init(self, *a, **kw)
        self.readback_waits = (0.0, 0.0, 0.0)

    monkeypatch.setattr(Client, "__init__", quick)
