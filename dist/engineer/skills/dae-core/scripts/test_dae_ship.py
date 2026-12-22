#!/usr/bin/env python3
"""Tests for dae_ship. Run: python3 test_dae_ship.py"""
import os
import tempfile
import unittest

import dae_reconcile as dr
import dae_ship as ds

FEATURE = "---\nslug: 042-x\nbranch: 042-x\nstatus: in-progress\n---\nbody\n"
PROGRESS = "> ▶ CP8 Harden — 2/3 criteria met | NEXT: x | BLOCKED: none\n\n| 7 | Verify | done |\n| 8 | Harden | in-progress |\n"


EXPRESS = FEATURE.replace("---\nbody", "gate_profile: {front: auto, verify: human, lane: express}\n---\nbody")
HANDOFF = "---\nskill: express\ncheckpoint: %s\nstatus: complete\nexit_criteria:\n  - met: true\n---\n"


def _mk(tmp, progress=PROGRESS, feature=FEATURE, handoff=None):
    d = os.path.join(tmp, "042-x")
    os.makedirs(os.path.join(d, "handoffs"))
    open(os.path.join(d, "feature.md"), "w").write(feature)
    if handoff:
        open(os.path.join(d, "handoffs", "x.md"), "w").write(handoff)
    open(os.path.join(d, "progress.md"), "w").write(progress)
    return d


class TestUnreadableFeature(unittest.TestCase):
    """A non-UTF-8 feature.md fails every gate cleanly: a failing result, never a traceback."""

    def _bad(self, tmp):
        d = _mk(tmp)
        open(os.path.join(d, "feature.md"), "wb").write(b"\xff\xfe\x00")
        return d

    def test_ship_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(ds.main([self._bad(tmp)]), 1)

    def test_handoff_gate_fails(self):
        import dae_handoff
        with tempfile.TemporaryDirectory() as tmp:
            ok, msg = dae_handoff.gate(self._bad(tmp), through=8)
            self.assertFalse(ok)
            self.assertIn("feature.md unreadable", msg)

    def test_handoff_cli_exits_cleanly(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "dae_handoff.py"),
                                self._bad(tmp), "--through", "8"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 1)
            self.assertNotIn("Traceback", p.stderr)


class TestShip(unittest.TestCase):
    def test_full_lane_refuses_without_handoffs(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _mk(tmp)
            with self.assertRaises(ds.ShipRefused):
                ds.ship(d)
            self.assertEqual(dr.feature_status(d), "in-progress")  # nothing written

    def test_full_feature_cannot_use_express_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _mk(tmp, handoff=HANDOFF % "express")
            with self.assertRaises(ds.ShipRefused):
                ds.ship(d)

    def test_express_refuses_without_its_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _mk(tmp, feature=EXPRESS, handoff=HANDOFF % "null")
            with self.assertRaises(ds.ShipRefused):
                ds.ship(d)

    def test_lane_flag_is_rejected(self):
        self.assertEqual(ds.main(["x", "--lane", "express"]), 3)

    def test_express_writes_done_and_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _mk(tmp, feature=EXPRESS, handoff=HANDOFF % "express")
            ds.ship(d)
            self.assertEqual(dr.feature_status(d), "done")
            text = open(os.path.join(d, "progress.md")).read()
            self.assertIn("awaiting merge", text)
            self.assertNotIn("merged_at", text)

    def test_set_progress_marks_cp8_row(self):
        out = ds.set_progress(PROGRESS)
        self.assertIn("| 8 | Harden | done |", out)
        self.assertEqual(out.count("▶"), 1)


if __name__ == "__main__":
    unittest.main()
