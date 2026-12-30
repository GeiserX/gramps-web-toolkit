# keeps apply/ on sys.path so the tests import gwt_apply without installing it, and check/ because the loose
# gate uses gwt_check: the two packages ship in the same wheel, and a source run has to see both

import sys
from pathlib import Path

import pytest

_CHECK = Path(__file__).resolve().parent.parent / "check"
if str(_CHECK) not in sys.path:
    sys.path.insert(0, str(_CHECK))


@pytest.fixture(autouse=True)
def no_readback_waits(monkeypatch):
    """A readback that never matches waits 0.4 + 1 + 2 seconds per write by default; tests do not wait."""
    from gwt_apply.client import Client
    init = Client.__init__

    def quick(self, *a, **kw):
        init(self, *a, **kw)
        self.readback_waits = (0.0, 0.0, 0.0)

    monkeypatch.setattr(Client, "__init__", quick)
