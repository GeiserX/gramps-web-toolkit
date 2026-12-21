import unittest
from gwt_gate import challenge


class AnubisDetectionTest(unittest.TestCase):
    def test_identifies_vendor_without_mistaking_plain_words_for_wall(self):
        self.assertEqual(challenge('<script id="anubis_challenge">fixture</script>'), 'anubis')
        self.assertEqual(challenge(b'<script src="/.within.website/x/cmd/anubis/fixture"></script>'), 'anubis')
        self.assertIsNone(challenge('<p>Anubis and its anubis_challenge are described here.</p>'))
