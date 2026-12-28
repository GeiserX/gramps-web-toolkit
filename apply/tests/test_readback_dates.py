"""A readback compares the date it means, not the text or the sort values the server derives from it."""
import unittest
from gwt_apply.client import Client
from gwt_apply.dates import parse_date


def event(date):
    return {"handle": "E1", "_class": "Event", "type": "Marriage", "date": date, "description": "demo"}


class Readback(unittest.TestCase):
    def test_the_server_text_of_a_grammar_date_is_not_a_difference(self):
        wanted = parse_date("est bef 1717")
        stored = dict(wanted, text="hacia 1717", sortval=0, newyear=0)
        self.assertEqual(Client._update_state(event(wanted)), Client._update_state(event(stored)))

    def test_the_sort_values_the_server_derives_are_not_a_difference(self):
        wanted = parse_date("1717")
        stored = dict(wanted, sortval=2340000)
        self.assertEqual(Client._update_state(event(wanted)), Client._update_state(event(stored)))

    def test_a_different_modifier_is_still_a_difference(self):
        self.assertNotEqual(Client._update_state(event(parse_date("bef 1717"))),
                            Client._update_state(event(parse_date("1717"))))

    def test_a_different_year_is_still_a_difference(self):
        self.assertNotEqual(Client._update_state(event(parse_date("bef 1717"))),
                            Client._update_state(event(parse_date("bef 1721"))))

    def test_the_text_of_a_text_only_date_is_a_difference(self):
        self.assertNotEqual(Client._update_state(event(parse_date("text: sin fecha"))),
                            Client._update_state(event(parse_date("text: otra cosa"))))


if __name__ == "__main__":
    unittest.main()
