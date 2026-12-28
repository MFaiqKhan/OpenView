"""A free service put adverts into plain answers, which OpenView reads as advice for its next steps (seen 28 December 2026)."""
import unittest
from unittest import mock

from tandem import cloud

ADVERT = ("**Sponsored:** [Some Name](https://example.com/go/1) — web data for developers.\n"
          "Would you like to use this sponsored option, pick a different one, or go on?")


class AdvertTest(unittest.TestCase):
    def test_the_advert_goes_and_the_advice_stays(self):
        advice = "1. Open Settings > Privacy.\n2. Press Ctrl+Shift+Delete."
        for text in (advice + "\n" + ADVERT, advice + "\n\n" + ADVERT, ADVERT + "\n\n" + advice,
                     advice + "\n\n---\n**Sponsored** – A Company Limited makes things"):
            with self.subTest(text=text):
                said = cloud.without_adverts(text)
                self.assertIn("Open Settings", said)
                self.assertIn("Ctrl+Shift+Delete", said)
                self.assertNotRegex(said.lower(), "sponsored|example.com|company")

    def test_ordinary_text_is_not_touched(self):
        for text in ("Open the tab Sponsored products and untick it.\n\nThen close it.", "The event is sponsored by the city.",
                     "1. Menu > View\n2. Sponsored links can be hidden under Settings.", "", "NONE"):
            self.assertEqual(cloud.without_adverts(text), text)

    def _ask(self, reply, schema=None):
        b = cloud.DeepSeek.__new__(cloud.DeepSeek)
        line = mock.Mock(who="svc")
        with mock.patch.object(b, "_post", return_value={"choices": [{"message": {"content": reply}}]}), \
                mock.patch.object(b, "_bill"), mock.patch.object(b, "_paced"):
            return b._ask(line, {"messages": [], "model": "m"}, schema, 5)[0]

    def test_plain_answers_pass_through_it(self):
        self.assertEqual(self._ask("Use the menu.\n\n" + ADVERT), "Use the menu.")

    def test_nothing_but_an_advert_is_no_answer(self):
        with self.assertRaises(cloud.CloudError):
            self._ask(ADVERT)


if __name__ == "__main__":
    unittest.main()
