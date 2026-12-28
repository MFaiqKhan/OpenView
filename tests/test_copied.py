"""A sentence that was to be copied and came out a little different is told."""
import unittest

from tandem.copied import note, slips

PAGE = ("The heron (/ˈhɛrən/; Ardea cinerea) is a long-legged wading bird of the river banks.[1] It is about the size of a goose. "
        "It hunts alone at dawn and stands without moving for a long time.")
ASK = "Copy the first sentence of the article into Documents/heron.txt, and below it the link."


class Copied(unittest.TestCase):
    def test_a_word_put_in_or_left_out_is_told(self):
        said = note(ASK, "The heron (/ˈhɛrən/; Ardea cinerea) is a tall long-legged wading bird of the river banks.\nhttps://example.org/heron", [PAGE])
        self.assertIn("tall long-legged", said)
        self.assertIn("put it right", said)
        self.assertTrue(note(ASK, "It hunts alone at dawn and stands without moving for a time.", [PAGE]))

    def test_a_true_copy_is_quiet(self):
        for text in ("The heron (/ˈhɛrən/; Ardea cinerea) is a long-legged wading bird of the river banks.", "The heron is a long-legged wading bird of the river banks.[1]",
                     "the heron is a long‑legged wading bird of the river banks", "It is about the size of a goose. It hunts alone at dawn and stands without moving for a long time.",
                     "stands without moving for a long time"):
            self.assertEqual(note(ASK, text, [PAGE]), "", text)

    def test_other_text_is_quiet(self):
        self.assertEqual(note(ASK, "My own remark about this bird is that I saw it near our house last week.", [PAGE]), "")
        self.assertEqual(slips("", [PAGE]), [])
        self.assertEqual(slips("The heron is a tall long-legged wading bird of the river banks.", []), [])

    def test_only_if_something_was_to_be_copied(self):
        text = "The heron is a tall long-legged wading bird of the river banks."
        self.assertEqual(note("Write two lines about herons into a file", text, [PAGE]), "")
        self.assertEqual(note("Copy the text to new.txt and correct the mistakes in it", text, [PAGE]), "")

    def test_the_agent_looks_at_what_it_read(self):
        from types import SimpleNamespace as N

        from tandem.agent import Agent
        a = Agent.__new__(Agent)
        a._shelf, a._seen_text, a.ledger, a._abs_path = N(papers={}), {}, N(text=ASK), lambda p: p
        page = [N(role="paragraph", name="", value=PAGE, states=set())]
        act = {"action": "write_file", "path": "/x/heron.txt", "text": "The heron is a tall long-legged wading bird of the river banks."}
        self.assertIn("NOT THE SAME WORDS", a._not_the_same(act, page))
        a._shelf.papers["/x/heron.txt"] = N(path="/x/heron.txt", text=act["text"])       # its own file is no source
        self.assertIn("NOT THE SAME WORDS", a._not_the_same(act, page))
        self.assertEqual(a._not_the_same({**act, "text": "The heron is a long-legged wading bird of the river banks."}, page), "")
        self.assertEqual(a._not_the_same({**act, "action": "click"}, page), "")


if __name__ == "__main__":
    unittest.main()
