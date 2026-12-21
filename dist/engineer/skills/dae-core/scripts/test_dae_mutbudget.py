"""Tests for dae_mutbudget.py."""
import json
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
        st = root
        self.assertEqual(mb._gate(root, st, "mutants", 6), 0)
        self.assertEqual(mb._gate(root, st, "mutants", 5), 4)
        self.assertEqual(mb._gate(root, st, "mutants", 4), 0)

    def test_ledger_records_usage_and_limits(self):
        root = _root("  max_mutants: 10\n")
        st = root
        mb._gate(root, st, "mutants", 3)
        mb._gate(root, st, "rounds", 1)
        led = json.load(open(mb.ledger_path(st)))
        self.assertEqual((led["mutants_used"], led["rounds_used"], led["limits"]["max_mutants"]),
                         (3, 1, 10))

    def test_ledger_path_per_fix_file(self):
        self.assertEqual(mb.ledger_path("f/2026-01-01-a.md"), "f/2026-01-01-a.md.mutation-budget.json")
        self.assertEqual(mb.ledger_path("features/x"), "features/x/mutation-budget.json")
        self.assertNotEqual(mb.ledger_path("f/a.md"), mb.ledger_path("f/b.md"))

    def test_non_int_limit_exits_2(self):
        for key in ("max_mutants", "max_kill_rounds"):
            root = _root("  %s: lots\n" % key)
            self.assertEqual(mb._gate(root, root, "mutants", 1), 2)

    def test_kill_rounds_cap(self):
        root = _root("  max_kill_rounds: 2\n")
        st = root
        codes = [mb._gate(root, st, "rounds", 1) for _ in range(3)]
        self.assertEqual(codes, [0, 0, 4])


if __name__ == "__main__":
    unittest.main()
