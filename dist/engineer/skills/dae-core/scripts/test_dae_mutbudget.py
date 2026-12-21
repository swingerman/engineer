"""Tests for dae_mutbudget.py."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest

import dae_mutbudget as mb


def _root(mutation=""):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, ".engineer"))
    with open(os.path.join(d, ".engineer", "manifest.yml"), "w") as f:
        f.write("mutation:\n" + mutation if mutation else "")
    return d


class ScoredRefusalTests(unittest.TestCase):
    """`run` refuses when harden_results already holds a verified mutation_commit == HEAD."""

    def _run(self, hr_yaml):
        root = _root()
        git = lambda *a: subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@t",
                                         *a], capture_output=True, text=True, check=True).stdout.strip()
        git("init", "-q")
        git("commit", "--allow-empty", "-m", "x")
        head = git("rev-parse", "HEAD")
        fdir = os.path.join(root, "features", "001-a")
        os.makedirs(os.path.join(fdir, "handoffs"))
        with open(os.path.join(fdir, "feature.md"), "w") as f:
            f.write("---\nslug: 001-a\n---\n")
        with open(os.path.join(fdir, "handoffs", "h8.md"), "w") as f:
            f.write("---\ncheckpoint: 8\nharden_results:\n%s---\n" % hr_yaml.replace("HEAD", head))
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            return mb.main(["x", "run", root, fdir, "3"]), err.getvalue()

    def test_same_sha_refused(self):
        rc, msg = self._run("  mutation_score: 80\n  mutation_commit: HEAD\n"
                            "  mutation_commit_verified: HEAD\n")
        self.assertEqual(rc, 5)
        self.assertIn("ALREADY SCORED", msg)

    def test_other_sha_no_score_or_unverified_allowed(self):
        for hr in ("  mutation_score: 80\n  mutation_commit_verified: %s\n" % ("a" * 40),
                   "  mutation_commit: HEAD\n  mutation_commit_verified: HEAD\n",
                   "  mutation_score: 80\n  mutation_commit: HEAD\n"):
            self.assertEqual(self._run(hr)[0], 0, hr)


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
