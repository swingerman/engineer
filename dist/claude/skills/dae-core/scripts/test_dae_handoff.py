#!/usr/bin/env python3
"""Tests for dae_handoff — handoff completeness audit.

Run: python3 -m unittest test_dae_handoff -v
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

import dae_handoff as dh

HANDOFF_COMPLETE = """---
skill: discover-acs
agent_id: subagent-1
checkpoint: 2
artifacts:
  - features/001-x/acs.md
exit_criteria:
  - criterion: "acs.md exists"
    met: true
    evidence: "written"
  - criterion: "human approved"
    met: true
    evidence: "approved in review"
status: complete
---

# discover-acs — handoff summary
"""

HANDOFF_UNMET = HANDOFF_COMPLETE.replace(
    'met: true\n    evidence: "approved in review"',
    'met: false\n    evidence: "awaiting review"')

HANDOFF_INTERRUPTED = HANDOFF_COMPLETE.replace(
    "status: complete", "status: interrupted")

HANDOFF_NULL_CP = HANDOFF_COMPLETE.replace("checkpoint: 2", "checkpoint: null")


class TestParseHandoff(unittest.TestCase):
    def test_scalar_fields(self):
        rec = dh.parse_handoff(HANDOFF_COMPLETE)
        self.assertEqual(rec["checkpoint"], 2)
        self.assertEqual(rec["status"], "complete")

    def test_null_checkpoint(self):
        rec = dh.parse_handoff(HANDOFF_NULL_CP)
        self.assertIsNone(rec["checkpoint"])

    def test_exit_criteria_all_met(self):
        rec = dh.parse_handoff(HANDOFF_COMPLETE)
        self.assertEqual(len(rec["exit_criteria"]), 2)
        self.assertTrue(all(c["met"] for c in rec["exit_criteria"]))

    def test_exit_criteria_one_unmet(self):
        rec = dh.parse_handoff(HANDOFF_UNMET)
        self.assertFalse(all(c["met"] for c in rec["exit_criteria"]))


PROGRESS = """# Feature 001: x — Progress

> ▶ CP2 ACs — 2/2 criteria met | NEXT: spec | BLOCKED: none

## Checkpoints
| # | Stage | Status | Artifact |
|---|-------|--------|----------|
| 1.5 | Ready | ✅ done | feature.md |
| 2 | ACs | ✅ done | acs.md |
| 3 | Spec | 🟡 in progress | — |
| 4 | Plan | ⏳ pending | — |
"""


class TestReadProgress(unittest.TestCase):
    def test_done_and_pending(self):
        cps = dh.read_progress(PROGRESS)
        self.assertTrue(cps[1.5])
        self.assertTrue(cps[2])
        self.assertFalse(cps[3])
        self.assertFalse(cps[4])

    def test_header_and_separator_skipped(self):
        cps = dh.read_progress(PROGRESS)
        self.assertEqual(set(cps), {1.5, 2, 3, 4})


class TestRecComplete(unittest.TestCase):
    def test_complete(self):
        self.assertTrue(dh._rec_complete(dh.parse_handoff(HANDOFF_COMPLETE)))

    def test_unmet_criterion_blocks(self):
        self.assertFalse(dh._rec_complete(dh.parse_handoff(HANDOFF_UNMET)))

    def test_interrupted_blocks(self):
        self.assertFalse(dh._rec_complete(dh.parse_handoff(HANDOFF_INTERRUPTED)))

    def test_no_criteria_complete_on_status(self):
        legacy = """---
skill: x
checkpoint: 4
status: complete
---
"""
        self.assertTrue(dh._rec_complete(dh.parse_handoff(legacy)))


def _make_feature(handoffs, progress):
    """Create a temp feature dir; return its path. Caller cleans up."""
    d = tempfile.mkdtemp()
    hd = os.path.join(d, "handoffs")
    os.makedirs(hd)
    for i, text in enumerate(handoffs):
        with open(os.path.join(hd, "h%d.md" % i), "w", encoding="utf-8") as f:
            f.write(text)
    with open(os.path.join(d, "progress.md"), "w", encoding="utf-8") as f:
        f.write(progress)
    return d


class TestAudit(unittest.TestCase):
    def test_clean(self):
        # progress claims 2 done; handoff covers 2 (1.5 is human/feature-init)
        prog = PROGRESS.replace("| 1.5 | Ready | ✅ done", "| 1.5 | Ready | ⏳ pending")
        d = _make_feature([HANDOFF_COMPLETE], prog)
        self.addCleanup(shutil.rmtree, d)
        res = dh.audit(d)
        self.assertEqual(res["gaps"], [])
        self.assertEqual(res["latest_complete"], 2)

    def test_gap_detected(self):
        # progress claims 2 done but the only handoff has an unmet criterion
        d = _make_feature([HANDOFF_UNMET], PROGRESS)
        self.addCleanup(shutil.rmtree, d)
        res = dh.audit(d)
        self.assertIn(2, res["gaps"])


class TestGate(unittest.TestCase):
    def test_through_passes(self):
        prog = PROGRESS.replace("| 1.5 | Ready | ✅ done", "| 1.5 | Ready | ⏳ pending")
        d = _make_feature([HANDOFF_COMPLETE], prog)
        self.addCleanup(shutil.rmtree, d)
        ok, _ = dh.gate(d, through=2)
        self.assertTrue(ok)

    def test_through_fails_when_incomplete(self):
        prog = PROGRESS.replace("| 1.5 | Ready | ✅ done", "| 1.5 | Ready | ⏳ pending")
        d = _make_feature([HANDOFF_COMPLETE], prog)
        self.addCleanup(shutil.rmtree, d)
        ok, msg = dh.gate(d, through=3)
        self.assertFalse(ok)
        self.assertIn("3", msg)


class BlockScalarEvidenceTests(unittest.TestCase):
    def test_six_criteria_with_bullet_evidence_blocks_all_count(self):
        # Reproducer for the image-titler CP8 handoff bug: each criterion's
        # `evidence: |` block contains `- ` bullets. The parser must count
        # exactly six criteria, all met: true.
        text = """---
skill: atdd-mutate
checkpoint: 8
status: complete
exit_criteria:
  - criterion: "Mutation testing tooling installed"
    verified_by: tool
    met: true
    evidence: |
      - jscpd 4.x installed via npm
      - configured against src/
  - criterion: "Two test streams green before mutating"
    verified_by: tool
    met: true
    evidence: |
      - acceptance: 14/14 passing
      - unit: 47/47 passing
  - criterion: "Mutation score >= 70%"
    verified_by: tool
    met: true
    evidence: |
      - score: 88%
      - killed: 132 / survived: 18
  - criterion: "Surviving mutants triaged"
    verified_by: human
    met: true
    evidence: |
      - 12 equivalent (no behavior change)
      - 6 documented in handoff
  - criterion: "Mutation report written"
    verified_by: tool
    met: true
    evidence: |
      - features/015/handoffs/2026-05-22-mutate.md
  - criterion: "agent_id differs from implementer"
    verified_by: tool
    met: true
    evidence: |
      - implementer: aXX; this run: bYY
---

body text
"""
        rec = dh.parse_handoff(text)
        self.assertEqual(rec["checkpoint"], 8)
        self.assertEqual(rec["status"], "complete")
        self.assertEqual(len(rec["exit_criteria"]), 6,
                         "expected exactly 6 criteria; got %r" % (rec["exit_criteria"],))
        self.assertTrue(all(c["met"] is True for c in rec["exit_criteria"]))
        self.assertTrue(dh._rec_complete(rec))

    def test_list_valued_evidence_does_not_create_phantom_criteria(self):
        # Variant: evidence as a real nested list (no | block scalar). Should
        # also parse as a single criterion with a list-valued evidence.
        text = """---
checkpoint: 7
status: complete
exit_criteria:
  - criterion: "first"
    met: true
    evidence:
      - bullet a
      - bullet b
---
body
"""
        rec = dh.parse_handoff(text)
        self.assertEqual(len(rec["exit_criteria"]), 1)
        self.assertTrue(rec["exit_criteria"][0]["met"])


def _handoff(skill, agent_id, checkpoint, met=True):
    """Build a minimal handoff text with given skill/agent_id/checkpoint."""
    met_str = "true" if met is True else "false" if met is False else "partial"
    return ("---\n"
            "skill: %s\n"
            "agent_id: %s\n"
            "checkpoint: %s\n"
            "exit_criteria:\n"
            "  - criterion: \"work done\"\n"
            "    met: %s\n"
            "    evidence: \"yes\"\n"
            "status: complete\n"
            "---\n") % (skill, agent_id, checkpoint, met_str)


class MetPartialTests(unittest.TestCase):
    def test_partial_parsed_distinct_from_true(self):
        text = _handoff("verify", "subagent-7", 7, met="partial")
        rec = dh.parse_handoff(text)
        self.assertEqual(rec["exit_criteria"][0]["met"], "partial")

    def test_partial_blocks_completeness(self):
        text = _handoff("verify", "subagent-7", 7, met="partial")
        self.assertFalse(dh._rec_complete(dh.parse_handoff(text)))


class IndependenceViolationTests(unittest.TestCase):
    def test_no_violation_when_agents_differ(self):
        d = _make_feature([
            _handoff("atdd", "subagent-A", 5),
            _handoff("verify", "subagent-B", 7),
        ], PROGRESS)
        self.addCleanup(shutil.rmtree, d)
        self.assertEqual(dh.independence_violations(d), [])

    def test_violation_when_verifier_is_implementer(self):
        d = _make_feature([
            _handoff("atdd", "subagent-A", 5),
            _handoff("verify", "subagent-A", 7),
        ], PROGRESS)
        self.addCleanup(shutil.rmtree, d)
        v = dh.independence_violations(d)
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0][1], "subagent-A")
        self.assertEqual(v[0][2], 7)

    def test_violation_blocks_gate(self):
        # Use an empty progress.md so the only failure mode is independence.
        d = _make_feature([
            _handoff("atdd", "main", 5),
            _handoff("verify", "main", 7),
        ], "# stub\n")
        self.addCleanup(shutil.rmtree, d)
        ok, msg = dh.gate(d, through=7)
        self.assertFalse(ok)
        self.assertIn("Principle 7", msg)

    def test_violation_when_verifier_is_refiner(self):
        d = _make_feature([
            _handoff("atdd", "subagent-A", 5),
            _handoff("refine", "subagent-B", 6),
            _handoff("verify", "subagent-B", 7),
        ], PROGRESS)
        self.addCleanup(shutil.rmtree, d)
        self.assertEqual([v[2:] for v in dh.independence_violations(d)], [(7, 6)])

    def test_no_cp5_no_violation(self):
        # If there's no implement handoff at CP5, independence is vacuous.
        d = _make_feature([
            _handoff("verify", "subagent-X", 7),
        ], PROGRESS)
        self.addCleanup(shutil.rmtree, d)
        self.assertEqual(dh.independence_violations(d), [])

    def test_missing_agent_id_skips_comparison(self):
        # If CP5 agent_id is missing, no comparison can be made.
        no_agent_cp5 = ("---\n"
                        "skill: atdd\n"
                        "checkpoint: 5\n"
                        "exit_criteria:\n"
                        "  - criterion: \"x\"\n"
                        "    met: true\n"
                        "status: complete\n"
                        "---\n")
        d = _make_feature([
            no_agent_cp5,
            _handoff("verify", "main", 7),
        ], PROGRESS)
        self.addCleanup(shutil.rmtree, d)
        self.assertEqual(dh.independence_violations(d), [])


class TestProjectStatus(unittest.TestCase):
    def _root(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        os.makedirs(os.path.join(root, ".engineer"))
        with open(os.path.join(root, ".engineer", "manifest.yml"), "w") as f:
            f.write('methodology_version: "0.2"\nfeatures_root: features/\n')
        return root

    def test_enumerates_features(self):
        root = self._root()
        fa = os.path.join(root, "features", "001-alpha", "handoffs")
        os.makedirs(fa)
        with open(os.path.join(root, "features", "001-alpha", "feature.md"), "w") as f:
            f.write("---\nslug: 001-alpha\nstatus: in-progress\n---\n# a\n")
        with open(os.path.join(fa, "h.md"), "w") as f:
            f.write(HANDOFF_COMPLETE)
        with open(os.path.join(root, "features", "001-alpha", "progress.md"), "w") as f:
            f.write(PROGRESS)
        fb = os.path.join(root, "features", "002-beta")
        os.makedirs(fb)
        with open(os.path.join(fb, "feature.md"), "w") as f:
            f.write("---\nslug: 002-beta\nstatus: done\n---\n# b\n")
        os.makedirs(os.path.join(root, "features", ".build"))  # skipped (no feature.md)

        rows = dh.project_status(root)
        self.assertEqual([r["feature"] for r in rows], ["001-alpha", "002-beta"])
        self.assertEqual(rows[0]["status"], "in-progress")
        self.assertEqual(rows[0]["latest_complete_cp"], 2)
        self.assertEqual(rows[0]["last_handoff"], "h.md")
        self.assertEqual(rows[1]["status"], "done")
        self.assertIsNone(rows[1]["last_handoff"])

    def test_no_manifest_returns_empty(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty)
        self.assertEqual(dh.project_status(empty), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)


class RealRunGateTests(unittest.TestCase):
    """CP7 on an onboarded project needs evidence from the real app."""

    def _project(self, verify_app="verify-web", evidence=b"HTTP 200",
                 created=dh.REAL_RUN_CUTOFF):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        os.makedirs(os.path.join(root, ".engineer"))
        with open(os.path.join(root, ".engineer", "manifest.yml"), "w") as f:
            f.write("verify_app: %s\n" % verify_app)
        os.makedirs(os.path.join(root, ".claude", "skills", "verify-web"))
        open(os.path.join(root, ".claude", "skills", "verify-web", "SKILL.md"), "w").close()
        fdir = os.path.join(root, "features", "001-a")
        os.makedirs(os.path.join(fdir, "handoffs"))
        with open(os.path.join(fdir, "feature.md"), "w") as f:
            f.write("---\nslug: 001-a\ncreated: %s\n---\n" % created)
        if evidence is not None:
            os.makedirs(os.path.join(fdir, "evidence"))
            with open(os.path.join(fdir, "evidence", "run.txt"), "wb") as f:
                f.write(evidence)
        return fdir

    def _write(self, fdir, real_run):
        with open(os.path.join(fdir, "handoffs", "h7.md"), "w") as f:
            f.write(_handoff("arch-check", "v", 7).replace(
                "status: complete\n", real_run + "status: complete\n"))

    RR = ("real_run:\n  skill: verify-web\n  evidence:\n"
          "    - features/001-a/evidence/run.txt\n")

    def test_passes_with_evidence(self):
        fdir = self._project()
        self._write(fdir, self.RR)
        self.assertTrue(dh.gate(fdir, 7)[0])

    def test_tests_only_handoff_blocked(self):
        fdir = self._project()
        self._write(fdir, "")
        ok, msg = dh.gate(fdir, 7)
        self.assertFalse(ok)
        self.assertIn("real_run", msg)

    def test_missing_or_empty_evidence_blocked(self):
        for ev in (None, b""):
            fdir = self._project(evidence=ev)
            self._write(fdir, self.RR)
            self.assertFalse(dh.gate(fdir, 7)[0])

    def test_explicit_opt_out(self):
        fdir = self._project(verify_app="none")
        self._write(fdir, "")
        self.assertTrue(dh.gate(fdir, 7)[0])

    def test_in_flight_feature_warns_but_passes(self):
        fdir = self._project(created="2026-10-19")
        self._write(fdir, "")
        ok, msg = dh.gate(fdir, 7)
        self.assertTrue(ok)
        self.assertIn("WARNING", msg)

    def test_created_absent_warns_garbage_blocks(self):
        fdir = self._project(created="garbage")
        self._write(fdir, "")
        self.assertFalse(dh.gate(fdir, 7)[0])
        with open(os.path.join(fdir, "feature.md"), "w") as f:  # no created: at all
            f.write("---\nslug: 001-a\n---\n")
        ok, msg = dh.gate(fdir, 7)
        self.assertTrue(ok)
        self.assertIn("WARNING", msg)


def _yaml(v, depth):
    """Block YAML for the subset read_manifest parses (maps, lists of maps, scalars)."""
    pad = "  " * depth
    if isinstance(v, dict):
        return "".join("%s%s:%s" % (pad, k, _yaml_val(x, depth)) for k, x in v.items())
    return "".join(pad + "- " + _yaml(x, depth + 1).lstrip() for x in v)


def _yaml_val(x, depth):
    if isinstance(x, (dict, list)):
        return "\n" + _yaml(x, depth + 1)
    return " %s\n" % ("null" if x is None else str(x).lower() if isinstance(x, bool) else x)


def _git(root, *args):
    return subprocess.run(["git", "-C", root, "-c", "user.email=t@t", "-c", "user.name=t", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


class HardenGateTests(unittest.TestCase):
    """CP8 can't be complete without code-checked results for the selected rows."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        _git(self.root, "init", "-q")
        _git(self.root, "commit", "--allow-empty", "-m", "x")
        self.sha = _git(self.root, "rev-parse", "HEAD")

    def _project(self, created=dh.HARDEN_CUTOFF, used=1, level="low"):
        root = self.root
        os.makedirs(os.path.join(root, ".engineer"), exist_ok=True)
        with open(os.path.join(root, ".engineer", "manifest.yml"), "w") as f:
            f.write("methodology_version: 1\nroadmap:\n  type: local\ntracker:\n  type: local\n"
                    "verify_app: none\nquality_thresholds:\n  mutation_score_min: 70\n"
                    "autonomy:\n  default_level: %s\n" % level)
        fdir = os.path.join(root, "features", "001-a")
        os.makedirs(os.path.join(fdir, "handoffs"), exist_ok=True)
        with open(os.path.join(fdir, "feature.md"), "w") as f:
            f.write("---\nslug: 001-a\nsize: L\ncreated: %s\nautonomy_level: %s\n---\n" % (created, level))
        with open(os.path.join(fdir, "mutation-budget.json"), "w") as f:
            json.dump({"mutants_used": used, "rounds_used": 0}, f)
        return fdir

    def _hr(self, rows=None, **over):
        """A clean block: mutation recommended+selected, the other CP8 tools skipped."""
        rows = rows if rows is not None else [{"tool": "mutation", "verdict": "recommend", "selected": True}] + [
            {"tool": t, "verdict": "skip", "selected": False, "override_reason": "no fit"}
            for t in ("introversion", "tlaplus", "lean")]
        hr = {"advisor": {"decided_by": "human", "rows": rows},
              "mutation_score": 80, "mutation_commit": self.sha,
              "mutation_commit_verified": self.sha,
              "mutation_budget": "features/001-a/mutation-budget.json",
              "arch_check": {"status": "clean"}}
        hr.update(over)
        return hr

    def _rows(self, **verdicts):
        """Rows for the four CP8 tools: tool=(verdict, selected)."""
        d = {"introversion": ("skip", False), "mutation": ("skip", False),
             "tlaplus": ("skip", False), "lean": ("skip", False), **verdicts}
        return [{"tool": t, "verdict": v, "selected": sel, "override_reason": "no fit"}
                for t, (v, sel) in d.items()]

    def _gate(self, fdir, hr):
        text = _handoff("harden", "v", 8).replace(
            "status: complete\n", "harden_results:\n%sstatus: complete\n" % _yaml(hr, 1))
        with open(os.path.join(fdir, "handoffs", "h8.md"), "w") as f:
            f.write(text)
        return dh.gate(fdir, 8)

    def _blocked(self, field, hr, **project):
        ok, msg = self._gate(self._project(**project), hr)
        self.assertFalse(ok, field)
        self.assertIn(field, msg)

    def test_clean_passes(self):
        self.assertTrue(self._gate(self._project(), self._hr())[0])

    def test_blocked(self):
        for field, over in {
            "is below mutation_score_min": dict(mutation_score=40),
            "mutation_score must be": dict(mutation_score=None),
            "mutation_score must be ": dict(mutation_score={"skipped": "meh"}),
            "mutation_budget": dict(mutation_budget="nope.json"),
            "arch_check": dict(arch_check=None),
            "decided_by": dict(advisor={"decided_by": "advisor", "rows": self._hr()["advisor"]["rows"]}),
        }.items():
            self._blocked(field, self._hr(**over))

    def test_introversion_selected_needs_a_result(self):
        rows = self._rows(introversion=("recommend", True))
        for intro in ({"skipped": "meh"}, {}, None):
            self._blocked("harden_results.introversion", self._hr(rows=rows, introversion=intro))
        ok, _ = self._gate(self._project(), self._hr(rows=rows, introversion={"status": "ok"}))
        self.assertTrue(ok)

    def test_formal_selected_needs_a_verdict(self):
        rows = self._rows(lean=("recommend", True))
        self._blocked("harden_results.formal", self._hr(rows=rows))
        self._blocked("harden_results.formal", self._hr(rows=rows, formal=[{"tool": "tlaplus", "verdict": "holds"}]))
        ok, _ = self._gate(self._project(), self._hr(
            rows=rows, formal=[{"tool": "lean", "verdict": "holds"}]))
        self.assertTrue(ok)

    def test_unknown_tool_named(self):
        rows = self._hr()["advisor"]["rows"] + [{"tool": "frobnicate", "verdict": "skip", "selected": False}]
        self._blocked("frobnicate", self._hr(rows=rows))

    def test_rows_must_be_non_empty_and_cover_hardening_tools(self):
        self._blocked("advisor.rows", self._hr(advisor={"decided_by": "human"}))
        self._blocked("non-empty", self._hr(rows=[]))
        self._blocked("no row for introversion", self._hr(rows=[
            {"tool": "mutation", "verdict": "recommend", "selected": True},
            {"tool": "crap", "verdict": "skip", "selected": False}]))

    def test_recommended_rows_selected_at_high(self):
        rows = self._rows(mutation=("recommend", False))
        self._blocked("recommended mutation is not selected", self._hr(rows=rows), level="high")
        adv = {"decided_by": "advisor", "rows": rows}
        self._blocked("recommended mutation is not selected", self._hr(advisor=adv), level="high")

    def test_expensive_recommend_needs_a_forcing_signal(self):
        fdir = self._project()
        with open(os.path.join(fdir, "feature.md"), "w") as f:
            f.write("---\nslug: 001-a\nsize: M\ncreated: %s\nautonomy_level: low\n---\n"
                    % dh.HARDEN_CUTOFF)
        ok, msg = self._gate(fdir, self._hr())
        self.assertFalse(ok)
        self.assertIn("mutation is recommend with no forcing signal", msg)
        rows = self._rows(mutation=("consider", False))
        self.assertTrue(self._gate(fdir, self._hr(rows=rows, mutation_score=None))[0])

    def test_forced_expensive_row_cannot_be_dodged(self):
        """size L forces mutation/tlaplus/lean: consider or skip needs a human and a reason."""
        fdir = self._project()
        rows = self._rows(mutation=("recommend", True))
        for r in rows:
            r.pop("override_reason")
        ok, msg = self._gate(fdir, self._hr(rows=rows))
        self.assertFalse(ok)
        self.assertIn("tlaplus is skip but forced", msg)
        for r in rows:
            r["override_reason"] = "  "
        self.assertFalse(self._gate(fdir, self._hr(rows=rows))[0])
        for r in rows:
            r["override_reason"] = "no concurrency here"
        self.assertTrue(self._gate(fdir, self._hr(rows=rows))[0])
        adv = {"decided_by": "advisor", "rows": rows}
        self._blocked("tlaplus is skip but forced", self._hr(advisor=adv), level="high")

    def test_forced_mutation_may_skip_when_already_scored_at_head(self):
        rows = self._rows()
        for r in rows:
            r.pop("override_reason")
            if r["tool"] != "mutation":
                r["override_reason"] = "no fit"
        self.assertTrue(self._gate(self._project(), self._hr(rows=rows))[0])  # score at HEAD
        for field, over in {"mutation_score": dict(mutation_score=1),
                            "mutation_budget": dict(mutation_budget="nope.json")}.items():
            self._blocked(field, self._hr(rows=rows, **over))  # same checks as a run

    def test_advisor_never_selects_a_consider_row(self):
        rows = self._rows(mutation=("consider", True))
        self._blocked("only a human selects a consider row", self._hr(
            advisor={"decided_by": "advisor", "rows": rows}), level="high")
        self.assertTrue(self._gate(self._project(level="medium"), self._hr(rows=rows))[0])

    def test_human_may_deselect_below_high(self):
        rows = self._rows(mutation=("recommend", False))
        ok, _ = self._gate(self._project(level="medium"), self._hr(rows=rows, mutation_score=None))
        self.assertTrue(ok)

    def test_commit_must_resolve_or_be_verified(self):
        self._blocked("deadbee", self._hr(mutation_commit="deadbee", mutation_commit_verified=None))
        self._blocked("mutation_commit_verified", self._hr(mutation_commit_verified=None))
        ok, _ = self._gate(self._project(), self._hr(mutation_commit="deadbee",
                                                     mutation_commit_verified="deadbee"))
        self.assertTrue(ok)  # squash-merged: the recorded check stands in

    def test_missing_harden_results_blocked(self):
        fdir = self._project()
        with open(os.path.join(fdir, "handoffs", "h8.md"), "w") as f:
            f.write(_handoff("harden", "v", 8))
        self.assertIn("harden_results", dh.gate(fdir, 8)[1])

    def test_over_budget_blocked(self):
        self._blocked("over the manifest limits", self._hr(), used=999)

    def test_old_feature_warns(self):
        ok, msg = self._gate(self._project(created="2026-12-20"), self._hr(mutation_score=40))
        self.assertTrue(ok)
        self.assertIn("WARNING", msg)

    def test_fix_close_uses_same_check(self):
        import dae_fix
        self._project(level="high")
        fixes = os.path.join(self.root, "fixes")
        os.makedirs(fixes)
        rec = {"slug": "2026-12-22-x", "title": "X", "status": "closed", "severity": "high",
               "blocks_user": False, "charter_flagged": True, "harden_results": self._hr(bug_line_mutation_confirmed=True)}
        harden = lambda r: [e for e in dae_fix.validate(r, fixes)[0] if "harden_results" in e]  # noqa: E731
        self.assertEqual(harden(rec), [])
        self.assertTrue(harden(dict(rec, harden_results=self._hr())))  # bug-line gate
        self.assertTrue(harden(dict(rec, harden_results=self._hr(
            rows=self._rows(introversion=("recommend", True)), bug_line_mutation_confirmed=True))))
        self.assertFalse(hasattr(dae_fix, "is_hardened"))

    def test_close_ready_and_validate_agree(self):
        import dae_fix
        self._project(level="high")
        fixes = os.path.join(self.root, "fixes")
        os.makedirs(fixes)
        rec = {"slug": "2026-12-22-x", "title": "X", "status": "gap-analyzed", "severity": "high",
               "blocks_user": False, "charter_flagged": True, "feature_refs": ["f"], "gap_analysis": [{"category": "none"}],
               "pin_confirmation": {"feature_refs": [{"feature": "f", "red_run": {"result": "red"}}]},
               "followups": []}
        for hr, ready in ((None, False), (self._hr(), False),
                          (self._hr(bug_line_mutation_confirmed=True), True)):
            r = dict(rec, harden_results=hr)
            errs = dae_fix.validate(dict(r, status="closed"), fixes)[0]
            self.assertEqual(dae_fix.close_ready(r, fixes), ready)
            self.assertEqual(not any("harden_results" in e for e in errs), ready)

    def test_close_ready_ignores_cwd(self):
        """Score 40 fails the fix's own project (min 70) even when the cwd project's min is 10."""
        import dae_fix
        self._project()
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other)
        os.makedirs(os.path.join(other, ".engineer"))
        with open(os.path.join(other, ".engineer", "manifest.yml"), "w") as f:
            f.write("methodology_version: 1\nroadmap:\n  type: local\ntracker:\n  type: local\n"
                    "quality_thresholds:\n  mutation_score_min: 10\n")
        fixes = os.path.join(self.root, "fixes")
        os.makedirs(fixes)
        rec = {"slug": "2026-12-22-x", "title": "X", "status": "gap-analyzed", "severity": "high",
               "blocks_user": False, "charter_flagged": True, "feature_refs": ["f"], "gap_analysis": [{"category": "none"}],
               "pin_confirmation": {"feature_refs": [{"feature": "f", "red_run": {"result": "red"}}]},
               "followups": [], "harden_results": self._hr(mutation_score=40,
                                                          bug_line_mutation_confirmed=True)}
        cwd = os.getcwd()
        os.chdir(other)
        self.addCleanup(os.chdir, cwd)
        self.assertFalse(dae_fix.close_ready(rec, os.path.join(fixes, "x.md")))
        rec["harden_results"]["mutation_score"] = 80
        self.assertTrue(dae_fix.close_ready(rec, os.path.join(fixes, "x.md")))

    def test_bad_dates_are_not_legacy(self):
        import dae_fix
        for bad in ("", None, "1-x", "2026-13-45-x", "abcd-ef-gh"):
            self.assertFalse(dh.before_cutoff(bad, dh.HARDEN_CUTOFF), bad)
        self.assertTrue(dh.before_cutoff("2026-05-15-x", dh.HARDEN_CUTOFF))
        self.assertFalse(dh.before_cutoff("2026-12-21", dh.HARDEN_CUTOFF))
        self._project()
        fixes = os.path.join(self.root, "fixes")
        os.makedirs(fixes)
        for slug in ("", "1-x"):  # full rules: the bare floor block is not enough
            rec = {"slug": slug, "title": "X", "status": "closed", "severity": "high",
                   "blocks_user": False, "harden_results": {
                       "bug_line_mutation_confirmed": True, "mutation_score": 90, "arch_check": "ok"}}
            errs, _ = dae_fix.validate(rec, fixes)
            self.assertTrue([e for e in errs if "advisor.rows" in e], slug)

    def test_feature_created_absent_warns_garbage_strict_valid_compares(self):
        bad = self._hr(mutation_score=40)
        fdir = self._project()
        path = os.path.join(fdir, "feature.md")
        for created, ok in (("garbage", False), ("2026-12-20", True), ("2026-12-21", False)):
            fdir = self._project(created=created)
            self.assertEqual(self._gate(fdir, bad)[0], ok, created)
        with open(path, "w") as f:  # no created: field at all
            f.write("---\nslug: 001-a\n---\n")
        ok, msg = dh.gate(fdir, 8)
        self.assertTrue(ok)
        self.assertIn("WARNING", msg)

    def test_old_fix_keeps_floor_and_warns_on_new_rules(self):
        import dae_fix
        self._project()
        fixes = os.path.join(self.root, "fixes")
        os.makedirs(fixes)
        rec = {"slug": "2026-12-20-x", "title": "X", "status": "closed", "severity": "high",
               "blocks_user": False}
        floor = {"bug_line_mutation_confirmed": True, "mutation_score": 90, "arch_check": "ok"}
        errs, warns = dae_fix.validate(dict(rec, harden_results=floor), fixes)
        self.assertFalse([e for e in errs if "harden_results" in e])
        self.assertTrue([w for w in warns if "advisor.rows" in w])
        for k in floor:
            errs, _ = dae_fix.validate(dict(rec, harden_results=dict(floor, **{k: None})), fixes)
            self.assertTrue([e for e in errs if k in e], k)
