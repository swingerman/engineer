"""Tests for dae_mutbudget.py."""
import os
import tempfile
import unittest

import dae_mutbudget as mb


def _root(mutation=""):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, ".engineer"))
    with open(os.path.join(d, ".engineer", "manifest.yml"), "w") as f:
        f.write("mutation:\n" + mutation if mutation else "")
    return d


class BudgetTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(mb.limits(_root()), mb.DEFAULTS)

    def test_scope_defaults_to_changed_only_all_needs_opt_in(self):
        self.assertEqual(mb.scope(_root(), ["b", "a", "a"]), ["a", "b"])
        self.assertEqual(mb.scope(_root("  scope: all\n"), ["a"]), "ALL")

    def test_mutants_cumulative_cap(self):
        root = _root("  max_mutants: 10\n")
        st = os.path.join(root, "s.json")
        self.assertEqual(mb._gate(root, st, "mutants", 6), 0)
        self.assertEqual(mb._gate(root, st, "mutants", 5), 4)
        self.assertEqual(mb._gate(root, st, "mutants", 4), 0)

    def test_kill_rounds_cap(self):
        root = _root("  max_kill_rounds: 2\n")
        st = os.path.join(root, "s.json")
        codes = [mb._gate(root, st, "rounds", 1) for _ in range(3)]
        self.assertEqual(codes, [0, 0, 4])


if __name__ == "__main__":
    unittest.main()
