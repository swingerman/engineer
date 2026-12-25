#!/usr/bin/env python3
"""Tests for dae_compact.py — every reader says the same before and after compaction.

Fixture shapes are trimmed from decarchy/app features/125-roadmap-blockers and wipist
(handoff frontmatter, run-graph.yml, evidence files, a fix-note handoff with no
`checkpoint`, a mutation ledger, a fix record with a ledger sidecar)."""
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import dae_advise
import dae_compact
import dae_handoff
import dae_mergeready
import dae_metrics
import dae_mutbudget
import dae_progress
import dae_resolve
import dae_ship

SLUG = "125-roadmap-blockers"
REL = "features/" + SLUG


def handoff(cp, skill, extra="", status="complete"):
    return ("---\nskill: %s\nagent_id: run-%s-1\ncheckpoint: %s\nstatus: %s\n"
            "exit_criteria:\n  - criterion: arch-check clean\n    verified_by: tool\n"
            "    met: true\n    evidence: \"Violations: 0 layering, 0 naming\"\n"
            "started: '2026-12-14T19:00:00Z'\n%s---\n# CP%s\n\nbody\n"
            % (skill, skill, cp, status, extra, cp))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def git(root, *args):
    return subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def project(root):
    """A shipped-shape, fully gated feature. Returns its dir."""
    d = os.path.join(root, REL)
    write(os.path.join(root, ".engineer/manifest.yml"),
          "methodology_version: '0.2'\nroadmap:\n  type: local\ntracker:\n  type: local\n"
          "verify_app: verify-app\nquality_thresholds:\n  mutation_score_min: 80\n")
    write(os.path.join(root, ".claude/skills/verify-app/SKILL.md"), "x\n")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    sha = git(root, "rev-parse", "HEAD")
    write(os.path.join(d, "feature.md"),
          "---\nslug: roadmap-blockers\nstatus: done\ncreated: 2026-12-22\nbranch: b\n"
          "size: S\ngate_profile: { front: bundled, verify: auto, lane: full }\n---\n")
    write(os.path.join(d, "progress.md"),
          "> ▶ CP8 Harden — 5/5 criteria met | NEXT: merge | BLOCKED: none\n\n"
          "| CP | Stage | Status |\n|---|---|---|\n| 2 | ACs | done |\n| 7 | Verify | done |\n"
          "| 8 | Harden | done |\n")
    for name in ("acs.md", "spec.md", "plan.md", "frames.md"):
        write(os.path.join(d, name), "x\n")
    ev = REL + "/evidence/"
    write(os.path.join(root, ev, "shots-after.log"), "Engine 1 is blocked\n")
    write(os.path.join(root, ev, "after-light.png"), "png")
    git(root, "add", "--", ev)  # media committed before PR uploads stays valid evidence
    git(root, "commit", "-qm", "evidence")
    git(root, "update-ref", "refs/remotes/origin/master", "HEAD")
    rows = "".join("      - tool: %s\n        verdict: %s\n        selected: %s\n" % r for r in (
        ("introversion", "skip", "false"), ("mutation", "consider", "true"),
        ("tlaplus", "skip", "false"), ("lean", "skip", "false")))
    harden = ("harden_results:\n  advisor:\n    decided_by: human\n    rows:\n" + rows +
              "  mutation_score: 91.5\n  mutation_commit: %s\n  mutation_commit_verified: %s\n"
              "  mutation_budget: %s/mutation-budget.json\n  arch_check: { violations: 0 }\n"
              % (sha, sha, REL))
    hd = os.path.join(d, "handoffs")
    for i, (name, text) in enumerate((
            ("2026-12-14T1345-discover-acs.md", handoff(2, "discover-acs")),
            ("2026-12-14T1900-verify.md", handoff(7, "verify",
             "real_run:\n  skill: verify-app\n  evidence:\n    - %sshots-after.log\n"
             "    - %safter-light.png\ncrap_results:\n  offenders: []\n" % (ev, ev))),
            ("2026-12-14T2000-harden.md", handoff(8, "harden", harden)),
            # wipist shape: a fix note with no checkpoint, gauntlet verdict in the body
            ("2026-12-16T2255-fix.md", "---\nskill: fix\nstatus: complete\n---\nstopped_by: clear\n"))):
        write(os.path.join(hd, name), text)
        os.utime(os.path.join(hd, name), (1798000000 + i * 3600.25,) * 2)
    write(os.path.join(d, "run-graph.yml"),
          "segments:\n  - name: back\n    checkpoints: [7, 8]\n")
    write(os.path.join(d, "mutation-budget.json"), '{"mutants_used": 12, "rounds_used": 1}')
    write(os.path.join(d, "session-log.md"), "log\n")
    write(os.path.join(d, "plan-architecture.visual-check.html"), "<p>\n")
    write(os.path.join(d, "formal/PeerD4.tla"), "x\n")
    write(os.path.join(d, "tla/Scratch.tla"), "x\n")
    write(os.path.join(d, "pipeline/run.sh"), "x\n")
    return d


def snapshot(root, d):
    """Everything dae_handoff, dae_metrics, dae_progress and dae_advise report."""
    with mock.patch("time.time", return_value=1799000000):
        metrics = dae_metrics.compute(root)
    return {
        "audit": dae_handoff.audit(d),
        "gates": [dae_handoff.gate(d, cp) for cp in (2, 7, 8)],
        "status": dae_handoff.project_status(root),
        "metrics": metrics,
        "progress": dae_progress.state(d),
        "advise": dae_advise._load(d)[1:3],
        "gauntlet": dae_mergeready._gauntlet_cleared(d),
    }


class RoundTrip(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.d = project(self.root)

    def test_readers_report_the_same_before_and_after(self):
        before = snapshot(self.root, self.d)
        self.assertEqual(before["audit"]["complete"], {2, 7, 8})
        self.assertEqual([ok for ok, _ in before["gates"]], [True] * 3, before["gates"])
        self.assertEqual(before["metrics"]["dora"]["lead_time_days"]["n"], 1)
        self.assertEqual(before["progress"]["segment"], "back")
        self.assertTrue(before["gauntlet"])
        dae_compact.compact(self.d)
        self.assertEqual(snapshot(self.root, self.d), before)

    def test_gates_still_pass_once_the_deletion_is_on_the_default_branch(self):
        before = dae_handoff.audit(self.d)
        dae_compact.compact(self.d)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "compact")
        git(self.root, "update-ref", "refs/remotes/origin/master", "HEAD")
        self.assertEqual(dae_handoff.audit(self.d), before)

    def test_backfill_dry_run_writes_nothing_and_apply_skips_unfinished(self):
        other = os.path.join(self.root, "features/200-live")
        write(os.path.join(other, "feature.md"), "---\nstatus: ready\n---\n")
        write(os.path.join(other, "session-log.md"), "x")
        left = sorted(os.listdir(self.d))
        report, ok = dae_compact.backfill(self.root)
        self.assertTrue(ok, report)
        self.assertIn(REL, report)
        self.assertNotIn("200-live", report)
        self.assertEqual(sorted(os.listdir(self.d)), left)
        self.assertTrue(dae_compact.backfill(self.root, apply=True)[1])
        self.assertEqual(dae_compact.pending(self.d), [])
        self.assertTrue(os.path.exists(os.path.join(other, "session-log.md")))
        # the handoff's time is its commit's, not the checkout's
        committed = int(git(self.root, "log", "-1", "--format=%ct"))
        self.assertTrue(all(r["mtime"] <= committed for r in dae_resolve.handoff_rows(self.d)))

    def test_a_prose_evidence_line_with_a_colon_does_not_block(self):
        write(os.path.join(self.d, "handoffs/a.md"), handoff(
            5, "x", "real_run:\n  evidence:\n    - run log kept off the branch (brief: no files)\n"))
        dae_compact.compact(self.d)
        self.assertEqual(dae_compact.pending(self.d), [])

    def test_an_unparseable_handoff_blocks_the_same_way_after(self):
        write(os.path.join(self.d, "handoffs/2026-12-17T0000-broken.md"), "---\n\tnot: [yaml\n---\n")
        before = snapshot(self.root, self.d)
        self.assertFalse(before["gates"][2][0])
        dae_compact.compact(self.d)
        after = snapshot(self.root, self.d)
        for key in ("audit", "gates", "advise", "status"):
            self.assertEqual(after[key], before[key], key)

    def test_keeps_only_the_kept_set_and_hashes_the_evidence(self):
        out = dae_compact.compact(self.d)
        self.assertEqual(sorted(os.listdir(self.d)), [
            "acs.md", "feature.md", "formal", "frames.md", "history.yml", "pipeline", "plan.md",
            "progress.md", "spec.md", "tla"])
        self.assertEqual(out["other"], ["frames.md"])
        history = dae_resolve.read_history(self.d)[0]
        rows = {e["path"]: e for e in history["evidence"]}
        self.assertEqual(rows[REL + "/evidence/after-light.png"]["bytes"], 3)
        self.assertEqual(len(rows[REL + "/evidence/shots-after.log"]["sha256"]), 64)
        first = dae_resolve.handoff_rows(self.d)[0]["data"]
        self.assertEqual(first["exit_criteria"][0]["evidence"], "Violations: 0 layering, 0 naming")

    def test_idempotent_then_merges_a_later_handoff(self):
        dae_compact.compact(self.d)
        path = os.path.join(self.d, "history.yml")
        once, stamp = dae_resolve.read_history(self.d), os.path.getmtime(path)
        self.assertEqual(dae_compact.compact(self.d)["removed"], [])
        self.assertEqual((os.path.getmtime(path), dae_resolve.read_history(self.d)), (stamp, once))
        write(os.path.join(self.d, "handoffs/2026-12-20T0000-refine.md"), handoff(6, "refine"))
        dae_compact.compact(self.d)
        self.assertIn(6, dae_handoff.audit(self.d)["complete"])
        self.assertEqual(len(dae_resolve.read_history(self.d)[0]["handoffs"]), 5)
        self.assertEqual(len(dae_resolve.read_history(self.d)[0]["evidence"]), 6)

    def test_unreadable_history_is_never_overwritten_and_blocks(self):
        dae_compact.compact(self.d)
        write(os.path.join(self.d, "history.yml"), "{")
        write(os.path.join(self.d, "session-log.md"), "x")
        with self.assertRaises(ValueError):
            dae_compact.compact(self.d)
        self.assertFalse(dae_handoff.gate(self.d, 8)[0])

    def test_refuses_a_dir_that_is_no_feature(self):
        with self.assertRaises(FileNotFoundError):
            dae_compact.compact(os.path.join(self.root, "server"))

    def test_fix_ledger_sidecar(self):
        fix = os.path.join(self.root, ".engineer/fixes/2026-06-04-x.md")
        write(fix, "---\nslug: 2026-06-04-x\nstatus: closed\n---\n")
        write(fix + ".mutation-budget.json", '{"mutants_used": 3}')
        dae_compact.compact(fix)
        self.assertFalse(os.path.exists(fix + ".mutation-budget.json"))
        self.assertEqual(dae_resolve.read_ledger(dae_mutbudget.ledger_path(fix)), {"mutants_used": 3})

    def test_flow_map_criteria_are_stored_verbatim(self):
        text = ("---\ncheckpoint: 5\nstatus: complete\nexit_criteria:\n"
                "  - { criterion: \"a, b: c\", met: true, evidence: 'x {y}' }\n"
                "  - {criterion: d, met: false}\n---\n")
        name = "2026-12-14T1700-atdd-team.md"
        write(os.path.join(self.d, "handoffs", name), text)
        before = snapshot(self.root, self.d)
        dae_compact.compact(self.d)
        row = next(r for r in dae_resolve.read_history(self.d)[0]["handoffs"] if r["file"] == name)
        self.assertEqual(row["frontmatter"], dae_resolve.extract_frontmatter(text))
        self.assertEqual(snapshot(self.root, self.d), before)

    def test_only_narration_is_dropped_the_rest_is_byte_identical(self):
        # headings trimmed from decarchy 125's verify handoff
        head = "# CP7 verify\r\n\r\npreamble — `a → b`  \r\n"
        narration = ("## Commands (all run in this worktree)\n- `npm test`\n```sh\n# not a heading\n```\n",
                     "## What I did\nread the code\n")
        defects = "## Defects / gaps (not fixed)\r\n1. staging checks only batch rows\r\n"
        nested = "### A heading nobody listed\nchose X because Y\n"
        lookalike = "## Decisions in the process\nkept\n## What I did not do\nAC-11 by hand\n"
        text = ("---\ncheckpoint: 7\nstatus: complete\n---\n" + head + narration[0] + defects
                + narration[1] + nested + lookalike)
        with open(os.path.join(self.d, "handoffs", "a.md"), "wb") as f:
            f.write(text.encode())
        dae_compact.compact(self.d)
        write(os.path.join(self.d, "session-log.md"), "x")
        dae_compact.compact(self.d)  # a second pass keeps it as it is
        rows = {r["file"]: r["body"] for r in dae_resolve.read_history(self.d)[0]["handoffs"]}
        self.assertEqual(rows["a.md"], head + defects + nested + lookalike)

    def test_fences_never_swallow_rationale(self):
        kept = "## Findings\nx\n"
        unclosed = "## What I did\n```\nran it\n" + kept
        self.assertEqual(dae_compact.kept_body(unclosed), unclosed)
        for code in ("```npm test``` passed\n", "```\n```sh\n```\n", "~~~ `a`\n~~~\n"):
            self.assertEqual(dae_compact.kept_body("## What I did\n" + code + kept), kept, code)

    def test_only_one_trailing_parenthetical_marks_narration(self):
        body = "## Process (old) and risks (2)\nx\n"
        self.assertEqual(dae_compact.kept_body(body), body)
        self.assertEqual(dae_compact.kept_body("## Process (old)\nx\n"), "")

    def test_refuses_in_flight(self):
        fm = os.path.join(self.d, "feature.md")
        with open(fm, encoding="utf-8") as f:
            text = f.read()
        write(fm, text.replace("status: done", "status: ready"))
        left = sorted(os.listdir(self.d))
        with self.assertRaises(ValueError):
            dae_compact.compact(self.d)
        self.assertEqual(sorted(os.listdir(self.d)), left)
        fix = os.path.join(self.root, ".engineer/fixes/2026-06-04-y.md")
        write(fix, "---\nstatus: fixed\n---\n")
        with self.assertRaises(ValueError):
            dae_compact.compact(fix)

    def test_budget_survives_compaction(self):
        ledger = dae_mutbudget.ledger_path(self.d)
        write(ledger, '{"mutants_used": 1, "rounds_used": 3}')
        gate = lambda: dae_mutbudget.main(["x", "round", self.root, self.d])
        self.assertEqual(gate(), 4)
        dae_compact.compact(self.d)
        self.assertEqual(gate(), 4)
        write(os.path.join(self.d, "history.yml"), "{")
        self.assertEqual(gate(), 6)
        self.assertFalse(os.path.exists(ledger))

    def test_ship_compacts(self):
        out = dae_ship.ship(self.d)
        self.assertEqual(dae_compact.pending(self.d), [])
        self.assertIn(os.path.join(self.d, "handoffs"), out["written"])

    def test_mergeready_needs_compaction_committed_at_the_pr_head(self):
        check = dae_mergeready._compacted
        self.assertIn("dae_compact", check(self.d, {})[1])
        dae_compact.compact(self.d)
        self.assertIn("uncommitted", check(self.d, {})[1])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "ship")
        self.assertIn("push first", check(self.d, {"headRefOid": "0" * 40})[1])
        self.assertTrue(check(self.d, {"headRefOid": git(self.root, "rev-parse", "HEAD")})[0])


if __name__ == "__main__":
    unittest.main()
