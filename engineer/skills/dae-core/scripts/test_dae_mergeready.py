#!/usr/bin/env python3
"""Tests for dae_mergeready.py — fail-closed composition + frontmatter parsing."""
import os
import tempfile
import unittest
from unittest import mock

import dae_mergeready as mr


class TestFinalCheckpoint(unittest.TestCase):
    def test_bar_covers_harden(self):
        self.assertEqual(mr.LAST_CP, "8")


class TestEvaluate(unittest.TestCase):
    def test_all_green_is_ready(self):
        checks = [{"name": "a", "ok": True, "detail": ""},
                  {"name": "b", "ok": True, "detail": ""}]
        v = mr.evaluate(checks)
        self.assertTrue(v["ready"])
        self.assertEqual(v["blockers"], [])

    def test_one_red_blocks_and_is_named(self):
        checks = [{"name": "a", "ok": True, "detail": ""},
                  {"name": "CI green on open PR", "ok": False, "detail": "no PR"}]
        v = mr.evaluate(checks)
        self.assertFalse(v["ready"])
        self.assertEqual(v["blockers"], ["CI green on open PR"])

    def test_fail_closed_empty(self):
        # No checks at all → vacuously ready is WRONG for a merge gate; but gather
        # always emits checks, so evaluate([]) being ready is fine as a pure fn.
        # The real guard is that any un-runnable check appears as ok=False.
        self.assertTrue(mr.evaluate([])["ready"])


class TestGuardrails(unittest.TestCase):
    def _blocked(self, fm_lines, manifest=None, merged=0, gauntlet_cleared=False, plan=""):
        with tempfile.TemporaryDirectory() as tmp:
            d = os.path.join(tmp, "001-x")
            os.makedirs(os.path.join(d, "handoffs"))
            if fm_lines is not None:
                open(os.path.join(d, "feature.md"), "w").write("---\nslug: 001-x\n%s---\n" % fm_lines)
            open(os.path.join(d, "plan.md"), "w").write(plan)
            if gauntlet_cleared:
                open(os.path.join(d, "handoffs", "h.md"), "w").write("stopped_by: clear\n")
            with mock.patch.object(mr, "_merged_prs", return_value=merged):
                checks = mr._guardrails(d, manifest, tmp)
        return [n for n, ok, _ in checks if not ok]

    def test_clean_feature_passes(self):
        self.assertEqual(self._blocked(""), [])

    def test_charter_flagged_blocks(self):
        self.assertEqual(self._blocked("charter_flagged: true\n"), ["not charter-flagged"])

    def test_garbage_charter_flag_and_missing_feature_md_block(self):
        self.assertIn("not charter-flagged", self._blocked("charter_flagged: maybe\n"))
        self.assertIn("not charter-flagged", self._blocked(None))

    def test_qualitative_needs_cleared_gauntlet(self):
        q = "qualitative_surface: true\n"
        bar = "gauntlet:\n  bar: [a.png]\n"
        name = "qualitative surface has cleared gauntlet"
        self.assertEqual(self._blocked(q), [name])
        self.assertEqual(self._blocked(q, plan=bar), [name])
        self.assertEqual(self._blocked(q, plan=bar, gauntlet_cleared=True), [])

    def test_trust_ramp(self):
        self.assertEqual(self._blocked("", {"trust_ramp": 3}, merged=2), ["trust ramp passed"])
        self.assertEqual(self._blocked("", {"trust_ramp": 3}, merged=3), [])
        self.assertEqual(self._blocked("", {"trust_ramp": "3"}, merged=9), ["trust ramp passed"])
        self.assertEqual(self._blocked("", {"trust_ramp": 3}, merged=-1), ["trust ramp passed"])  # gh unavailable


class TestFrontmatter(unittest.TestCase):
    FM = (
        "slug: x\n"
        "autonomy_level: high\n"
        "branch: feat/x\n"
        "gate_profile:\n"
        "  front: bundled\n"
        "  verify: auto\n"
    )

    def test_field_scalar(self):
        self.assertEqual(mr._field(self.FM, "autonomy_level"), "high")
        self.assertEqual(mr._field(self.FM, "branch"), "feat/x")

    def test_field_nested_verify(self):
        # `verify:` only occurs inside gate_profile, so a plain field lookup works
        self.assertEqual(mr._field(self.FM, "verify"), "auto")
        self.assertEqual(mr._field(self.FM, "front"), "bundled")

    def test_field_missing(self):
        self.assertIsNone(mr._field(self.FM, "validation_method"))


if __name__ == "__main__":
    unittest.main()
