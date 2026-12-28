import pytest

import gwt_gate as G


def gate(tmp_path, clock):
    return G.Gate(str(tmp_path), start=1, floor=1, clock=lambda: clock[0],
                  sleep=lambda s: clock.__setitem__(0, clock[0] + s))


def test_budget_is_shared_by_account_and_returns_after_a_day(tmp_path):
    clock = [1000.0]
    gate(tmp_path, clock).wait('a', account='demo', budget=2)
    gate(tmp_path, clock).wait('b', account='demo', budget=2)
    assert gate(tmp_path, clock).budget('demo', 2)['left'] == 0
    with pytest.raises(G.Paused):
        gate(tmp_path, clock).wait('c', account='demo', budget=2)
    clock[0] += G.DAY
    gate(tmp_path, clock).wait('c', account='demo', budget=2)


def test_a_parked_lane_waits_a_day_and_the_others_go_on(tmp_path):
    clock = [1000.0]
    g = gate(tmp_path, clock)
    g.park('a', 'block page')
    with pytest.raises(G.Paused):
        g.wait('a')
    g.wait('b')
    clock[0] += G.DAY + 1
    g.wait('a')


def test_clearing_a_pause_also_lifts_the_parked_lanes(tmp_path):
    # un aparcamiento por bloqueo no puede sobrevivir a un clear: quien lo levanta dice que el sitio ya responde
    clock = [1000.0]
    g = gate(tmp_path, clock)
    g.park('a', 'block page')
    with pytest.raises(G.Paused):
        g.wait('a')
    g.clear('el sitio responde')
    g.wait('a')
