"""Lines typed into a box that writes the beginning of the next line by itself (GitHub's editor, code editors)."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandem import lines_typed as lt  # noqa: E402

TEXT = "Notes\n\n**Faster**\n- one\n- two\n- three\n**Next**\n1. a\n2. b\n\nthe end\n  - deep\n  - er\nlast"


class Box:
    """helps: what a Return does. "list": as on GitHub (an empty item ends the list); "indent": as in a code editor."""

    def __init__(self, helps="list", old="", at=None, tells=True):
        self.s, self.helps, self.tells = old, helps, tells
        self.at = len(old) if at is None else at

    def add(self, t):
        self.s, self.at = self.s[:self.at] + t + self.s[self.at:], self.at + len(t)

    def write(self, text):
        for c in text:
            if c != "\n" or not self.helps:
                self.add(c)
                continue
            line = self.s[:self.at].rsplit("\n", 1)[-1]
            m = re.match(r"(\s*)([-*]|(\d+)\.)( )(.*)", line)
            if self.helps == "list" and m:
                if not m[5].strip():
                    self.s, self.at = self.s[:self.at - len(line)] + self.s[self.at:], self.at - len(line)
                    continue
                self.add("\n" + m[1] + (f"{int(m[3]) + 1}." if m[3] else m[2]) + " ")
            else:
                self.add("\n" + (re.match(r"[ \t]*", line)[0] if self.helps == "indent" else ""))
        return len(text)

    def key(self, k):
        assert k == "BackSpace"
        self.s, self.at = self.s[:self.at - 1] + self.s[self.at:], self.at - 1

    def read(self):
        return self.s if self.tells else None

    def put(self, text):
        return lt.put(text, self.write, self.read, self.key)


class LinesTest(unittest.TestCase):
    def test_typed_as_it_stands_the_marks_come_twice(self):
        b = Box()
        b.write(TEXT)
        self.assertIn("- - two", b.s)
        self.assertIn("- two", lt.wrong(TEXT, b.s))

    def test_every_line_once_in_every_kind_of_box(self):
        code = "def f():\n    a = 1\n    if a:\n        b = 2\n    return b\n\nf()\n"
        for text in (TEXT, code, "- a\n- b\n", "- [ ] tea\n- [ ] milk\nend", "no list\nat all", "- one", "* x\n\n\n* y"):
            for helps in ("list", "indent", ""):
                for old, at in (("", 0), ("before\n", 7), ("before\n\nafter", 7), ("a\n- one\nb", 2)):
                    b = Box(helps, old, at)
                    n = b.put(text)
                    self.assertEqual(n, len(text))
                    want = old[:at] + text + old[at:]
                    # an editor may leave its own beginning on the last, empty line
                    self.assertEqual([x.rstrip() for x in b.s.split("\n")], [x.rstrip() for x in want.split("\n")], (helps, old, text))
                    self.assertEqual(lt.wrong(text, b.s), "")

    def test_a_box_that_does_not_tell_gets_the_text_as_it_is(self):
        b = Box("", tells=False)
        self.assertEqual(b.put(TEXT), len(TEXT))
        self.assertEqual(b.s, TEXT)

    def test_it_lets_go_in_the_middle(self):
        b = Box()
        left = [2]

        def write(t):
            left[0] -= 1
            return b.write(t if left[0] else t[:3]) if left[0] >= 0 else self.fail("went on")
        self.assertEqual(lt.put("- one\n- two\n- three", write, b.read, b.key), len("- one\n- t") + 2)

    def test_which_line_is_wrong(self):
        self.assertIn("is missing", lt.wrong("a b\nc d", "a b"))
        self.assertEqual(lt.wrong("a  b\nc", "x\na b\n\nc\ny"), "")
        self.assertEqual(lt.wrong("a\nb", None), "")


if __name__ == "__main__":
    unittest.main()
