import contextlib
import io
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

    def test_only_a_verified_head_sha_is_scored(self):
        hr = {"mutation_score": 80, "mutation_commit": self.head[:7],
              "mutation_commit_verified": self.head}
        self.assertEqual(da.scored(hr, self.root), self.head)
        self.assertIsNone(da.scored(dict(hr, mutation_commit_verified="a" * 40), self.root))
        self.assertIsNone(da.scored(dict(hr, mutation_commit_verified=None), self.root))
        self.assertIsNone(da.scored(dict(hr, mutation_score=None), self.root))
        self.assertIsNone(da.scored({"mutation_score": {"skipped": "x"},
                                     "mutation_commit_verified": self.head}, self.root))
        self.assertIsNone(da.scored(None, self.root))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        os.makedirs(os.path.join(self.root, ".engineer"))
        with open(os.path.join(self.root, ".engineer", "manifest.yml"), "w") as f:
            f.write("methodology_version: 1\nroadmap:\n  type: local\ntracker:\n  type: local\n"
                    "verify_app: none\n")
        self.fdir = os.path.join(self.root, "features", "001-a")
        os.makedirs(os.path.join(self.fdir, "handoffs"))

    def write(self, rel, text):
        with open(os.path.join(self.fdir, rel), "w") as f:
            f.write(text)

    def forced(self, target=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(da.main([target or self.fdir]), 0)
        return json.loads(out.getvalue())["forced"]

    def test_clean_feature_is_not_forced(self):
        self.write("feature.md", "---\nslug: a\nsize: M\n---\n")
        self.assertEqual(self.forced(), [])

    def test_signals(self):
        self.write("feature.md", "---\nslug: a\nsize: L\n---\n")
        self.assertTrue(self.forced())

    def test_unreadable_input_forces(self):
        self.write("feature.md", "---\nslug: a\nsize: [M\n---\n")  # unterminated list
        self.assertIn("unreadable feature.md", self.forced()[0])
        self.assertIn("unreadable", self.forced(os.path.join(self.root, "nope"))[0])
        self.write("feature.md", "---\nslug: a\nsize: M\n---\n")
        self.write("handoffs/h7.md", "---\ncheckpoint: 7\ncrap_results: [oops\n---\n")
        self.assertIn("unreadable handoffs/h7.md", self.forced()[0])
        self.write("handoffs/h7.md", "---\ncheckpoint: 7\ncrap_results: broken\n---\n")
        self.assertIn("unreadable crap_results", self.forced()[0])

    def test_later_empty_crap_results_do_not_hide_offenders(self):
        self.write("feature.md", "---\nslug: a\nsize: M\n---\n")
        self.write("handoffs/h7a.md", "---\ncheckpoint: 7\ncrap_results:\n  offenders:\n    - symbol: f\n---\n")
        self.write("handoffs/h7b.md", "---\ncheckpoint: 7\ncrap_results:\n  max_crap: 1\n  offenders: []\n---\n")
        self.assertEqual(self.forced(), ["CRAP over threshold on changed functions"])

    def test_fix_record_with_offenders(self):
        fix = os.path.join(self.root, "fix.md")
        with open(fix, "w") as f:
            f.write("---\nslug: x\ncrap_results:\n  offenders:\n    - symbol: f\n---\n")
        self.assertEqual(self.forced(fix), ["CRAP over threshold on changed functions"])


if __name__ == "__main__":
    unittest.main()
