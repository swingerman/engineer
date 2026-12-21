import json
import os
import shutil
import subprocess
import tempfile
import unittest

import dae_advise as da


class ForcingTests(unittest.TestCase):
    def test_signals(self):
        self.assertEqual(da.forcing({"size": "M"}, {}, None), [])
        self.assertEqual(da.forcing({"size": "S", "charter_flagged": True}, {}, None), [])
        self.assertTrue(da.forcing({"size": "XL"}, {}, None))
        self.assertTrue(da.forcing({"size": "M", "charter_flagged": True}, {}, None))
        self.assertTrue(da.forcing({"size": "M"}, {}, {"offenders": [{"symbol": "f"}]}))
        self.assertEqual(da.forcing({"size": "M"}, {}, {"max_crap": 3, "offenders": []}), [])
        self.assertTrue(da.forcing({"size": "M"}, {"harden": {"required": True}}, None))


class ScoredTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.git("init", "-q")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-m", "x")
        self.head = self.git("rev-parse", "HEAD")

    def git(self, *a):
        return subprocess.run(["git", "-C", self.root, *a], capture_output=True, text=True,
                              check=True).stdout.strip()

    def test_same_commit_is_scored(self):
        hr = {"mutation_score": 80, "mutation_commit": self.head[:7]}
        self.assertEqual(da.scored(hr, self.root), self.head)
        self.assertEqual(da.scored(dict(hr, mutation_commit="abcdef0"), self.root), None)

    def test_verified_full_sha_wins_and_no_score_is_unscored(self):
        hr = {"mutation_score": 0, "mutation_commit": "abcdef0",
              "mutation_commit_verified": self.head}
        self.assertEqual(da.scored(hr, self.root), self.head)
        self.assertIsNone(da.scored({"mutation_commit": self.head}, self.root))
        self.assertIsNone(da.scored({"mutation_score": {"skipped": "x"}, "mutation_commit": self.head},
                                    self.root))
        self.assertIsNone(da.scored(None, self.root))

    def test_cli_on_a_fix_record(self):
        os.makedirs(os.path.join(self.root, ".engineer"))
        with open(os.path.join(self.root, ".engineer", "manifest.yml"), "w") as f:
            f.write("methodology_version: 1\nharden:\n  required: true\n")
        fix = os.path.join(self.root, "fix.md")
        with open(fix, "w") as f:
            f.write("---\nmutation_placeholder: 1\nharden_results:\n  mutation_score: 90\n"
                    "  mutation_commit: %s\n---\n" % self.head)
        hr = da._load(fix)[1]
        self.assertEqual(da.scored(hr, self.root), self.head)


if __name__ == "__main__":
    unittest.main()
