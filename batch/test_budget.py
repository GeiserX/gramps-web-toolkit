"""budget: a run stops cleanly at the views, bytes or minutes it was given, and says what it left."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_batch as B


class FakePolite:
    """A source that answers every URL with a page of a fixed size, and counts the requests."""

    def __init__(self, size=1000):
        self.size = size
        self.asked = []

    def fetch(self, url, delay):
        self.asked.append(url)
        return 'ok', b'x' * self.size


class Clock:
    def __init__(self, step=0.0):
        self.now = 0.0
        self.step = step

    def __call__(self):
        value = self.now
        self.now += self.step
        return value


def _args(tmp, **kw):
    base = {"out": tmp, "mark": False, "resume": False}
    base.update(kw)
    return type("A", (), base)()


def _todo(n):
    return [({"id": f"t{i}", "source": "demo", "person_label": f"persona {i}"},
             {"delay": 0.0}, f"https://example.test/{i}") for i in range(1, n + 1)]


class BudgetTest(unittest.TestCase):
    def tmp(self):
        path = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__('shutil').rmtree(path, True))
        return path

    def run_batch(self, tmp, todo, polite, budget):
        args = _args(tmp, budget=budget)
        quiet = io.StringIO()
        with redirect_stdout(quiet), redirect_stderr(quiet):
            B._fetch_all(args, todo, polite)
        return quiet.getvalue()

    def test_the_views_budget_stops_the_run_cleanly(self):
        tmp = self.tmp()
        polite = FakePolite()
        said = self.run_batch(tmp, _todo(4), polite, B.Budget(views=2))
        self.assertEqual(len(polite.asked), 2)  # dos paginas, no cuatro
        self.assertIn("budget of views spent", said)
        self.assertIn("2 task(s) left for the next run", said)
        with open(os.path.join(tmp, "outcomes.tsv"), encoding="utf-8") as f:
            self.assertEqual(len(f.read().strip().splitlines()), 3)  # cabecera y dos resultados

    def test_the_bytes_budget_stops_after_the_page_that_passed_it(self):
        tmp = self.tmp()
        polite = FakePolite(size=1000)
        said = self.run_batch(tmp, _todo(5), polite, B.Budget(total_bytes=2500))
        self.assertEqual(len(polite.asked), 3)  # 1000, 2000, 3000: la ultima pasa el techo y la siguiente no se pide
        self.assertIn("budget of bytes spent", said)

    def test_the_minutes_budget_stops_the_run(self):
        tmp = self.tmp()
        polite = FakePolite()
        clock = Clock(step=600.0)  # diez minutos por consulta del reloj
        said = self.run_batch(tmp, _todo(5), polite, B.Budget(minutes=15, clock=clock))
        self.assertLess(len(polite.asked), 5)
        self.assertIn("budget of minutes spent", said)

    def test_no_budget_fetches_everything(self):
        tmp = self.tmp()
        polite = FakePolite()
        said = self.run_batch(tmp, _todo(3), polite, B.Budget())
        self.assertEqual(len(polite.asked), 3)
        self.assertNotIn("budget", said)

    def test_a_budget_is_not_spent_until_it_is_reached(self):
        budget = B.Budget(views=3, total_bytes=5000, minutes=10, clock=lambda: 0.0)
        self.assertIsNone(budget.stopped())
        budget.fetched = 2
        budget.saved = 4000
        self.assertIsNone(budget.stopped())
        budget.fetched = 3
        self.assertEqual(budget.stopped(), "views")


if __name__ == "__main__":
    unittest.main()
