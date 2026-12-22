#!/usr/bin/env python3
"""A feature.md that is non-UTF-8 or has an unterminated flow value fails every gate CLI
cleanly: non-zero exit, "feature.md unreadable", no traceback."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = {"non-utf8": b"\xff\xfe\x00", "unterminated": b"---\nslug: x\nsize: [M\ngate_profile: {a: b\n---\n"}
CLIS = {
    "ship": ["dae_ship.py"],
    "handoff": ["dae_handoff.py", "--through", "8"],
    "mergeready": ["dae_mergeready.py"],
    "ontology": ["dae_ontology.py"],
    "delegable": ["dae_delegable.py"],
    "branch": ["dae_branch.py"],
    "reconcile": ["dae_reconcile.py"],
    "diverse": ["dae_diverse.py"],
    "advise": ["dae_advise.py"],
}


class TestUnreadableFeatureCli(unittest.TestCase):
    def test_every_gate_cli_fails_cleanly(self):
        for fixture, data in FIXTURES.items():
            with tempfile.TemporaryDirectory() as tmp:
                d = os.path.join(tmp, "042-x")
                os.makedirs(os.path.join(d, "handoffs"))
                with open(os.path.join(d, "feature.md"), "wb") as fh:
                    fh.write(data)
                for name, (script, *rest) in CLIS.items():
                    p = subprocess.run([sys.executable, os.path.join(HERE, script), d, *rest],
                                       capture_output=True, text=True)
                    out = p.stdout + p.stderr
                    label = "%s / %s" % (name, fixture)
                    self.assertNotIn("Traceback", out, label)
                    self.assertIn("feature.md unreadable", out, label)
                    if name != "advise":  # advise is advisory: it reports the problem as `forced`, exit 0
                        self.assertNotEqual(p.returncode, 0, label)


if __name__ == "__main__":
    unittest.main()
