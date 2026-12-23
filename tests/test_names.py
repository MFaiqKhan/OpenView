"""No name is given twice. Four times on 22 December 2026 something new had the name of something older: two functions in one file,
methods of two classes that Agent is mixed from, a variable and a method. Python says nothing about it; the older one is just gone."""
import ast
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
FILES = sorted((HERE / "tandem").rglob("*.py"))


def defined(body) -> list[str]:
    """The functions and classes that are defined right here; one per branch of an if or a try, and @overload, @x.setter are no doubles."""
    return [n.name for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not any(isinstance(d, ast.Attribute) and d.attr in ("setter", "deleter", "getter") for d in n.decorator_list)]


class NamesTest(unittest.TestCase):
    def test_no_function_replaces_another_one_in_its_file_or_class(self):
        self.assertGreater(len(FILES), 30)
        for f in FILES:
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for where, body in [("the file", tree.body)] + [(n.name, n.body) for n in ast.walk(tree) if isinstance(n, (ast.ClassDef, ast.FunctionDef))]:
                twice = [k for k, n in Counter(defined(body)).items() if n > 1 and k != "_"]
                self.assertEqual(twice, [], f"{f.relative_to(HERE)}, {where}")

    def test_the_parts_of_the_agent_do_not_replace_each_others_methods(self):
        """A method of one part that another part (or Agent itself) has, too: only the first one is ever called."""
        from tandem.agent import Agent
        owner, twice = {}, []
        for c in Agent.__mro__[:-1]:
            for name, what in vars(c).items():
                if callable(what) and not name.startswith("__") or isinstance(what, (staticmethod, classmethod, property)):
                    if name in owner:
                        twice.append(f"{name}: {owner[name]} and {c.__name__}")
                    owner.setdefault(name, c.__name__)
        self.assertEqual(twice, [])

    def test_no_variable_hides_a_method(self):
        """self.name = ... in one part, def name(self) in another: afterwards there is no such method any more."""
        from tandem.agent import Agent
        parts = {c.__name__: c for c in Agent.__mro__[:-1]}
        methods = {name for c in parts.values() for name, what in vars(c).items() if callable(what)}
        wrong = []
        for f in {Path(sys.modules[c.__module__].__file__) for c in parts.values()}:
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(n, ast.ClassDef) and n.name in parts:
                    wrong += [f"{n.name}.{x.attr} in {f.name}, line {x.lineno}" for x in ast.walk(n) if isinstance(x, ast.Attribute) and isinstance(x.ctx, ast.Store) and
                              isinstance(x.value, ast.Name) and x.value.id == "self" and x.attr in methods]
        self.assertEqual(wrong, [])


class LightIslandTest(unittest.TestCase):
    def test_the_island_loads_nothing_heavy(self):
        """Its process has to be there at once, and must not stand still when a question comes. From an old hard disk numpy alone took 14 s (22 December 2026)."""
        out = subprocess.run([sys.executable, "-W", "ignore", "-c", "import sys, tandem.overlay, tandem.app, tandem.draw; "
                              "print(*[m for m in ('numpy', 'PIL', 'onnxruntime', 'tandem.agent', 'tandem.brain') if m in sys.modules])"],
                             cwd=HERE, capture_output=True, text=True, timeout=60, check=True).stdout
        self.assertEqual(out.strip(), "")
        inside = {(n.module or "").lstrip(".") if isinstance(n, ast.ImportFrom) else a.name for n in ast.walk(ast.parse((HERE / "tandem/overlay.py").read_text(encoding="utf-8")))
                  if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        self.assertEqual(inside & {"numpy", "PIL", "island_art", "agent", "brain", "session", "vision", "voice"}, set())


if __name__ == "__main__":
    unittest.main()
