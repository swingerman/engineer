#!/usr/bin/env python3
"""dae_mergeready.py — is this feature's PR hardened enough to auto-merge?

The deterministic bar behind `verify: auto` (see
`references/gate-profile.md`). Aggregates signals the pipeline already produces —
plus the plain-prose check (`dae_prose.py`) — and is **fail-closed**: any signal it cannot
affirmatively confirm green is a blocker → human.

  dae_mergeready.py <feature-dir> [--json] [--final-cp N]

Exit 0 = ready to auto-merge, 1 = not ready (blockers), 2 = bad usage.
`--json` prints {ready, blockers, checks}. Reuses dae_resolve/handoff/ontology/arch.
"""
import json
import os
import re
import subprocess
import sys

import dae_compact
import dae_diverse
import dae_prose
import dae_resolve
from dae_progress import CHECKPOINTS

# The bar covers the whole pipeline, so a feature cannot auto-merge before its
# last checkpoint (CP8 Harden) has a complete handoff.
LAST_CP = str(CHECKPOINTS[-1][0])

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))


def _run(script, *args):
    """(returncode, stdout, stderr) for a sibling dae_ script; rc=127 if it blows up."""
    try:
        p = subprocess.run([sys.executable, os.path.join(_SCRIPTS, script), *args],
                           capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # fail-closed: a check that can't run is not green
        return 127, "", str(e)


def _has_gauntlet_bar(feature_dir):
    plan = os.path.join(feature_dir, "plan.md")
    try:
        with open(plan, encoding="utf-8", errors="replace") as fh:
            return re.search(r"(?m)^\s*gauntlet:\s*$", fh.read()) is not None
    except OSError:
        return False


def _gauntlet_cleared(feature_dir):
    """A declared gauntlet must have ended clean. ponytail: grep the handoffs for
    `stopped_by: clear`; upgrade to parsing gauntlet_rounds[] if a subtler
    verdict ever matters."""
    return any(r["gauntlet_cleared"] for r in dae_resolve.handoff_rows(feature_dir))


def _merged_prs(root, k):
    """How many PRs GitHub shows merged in this repo, capped at k; -1 if gh cannot say (fail-closed).
    VCS evidence, not feature.md status: a branch can edit those."""
    try:
        p = subprocess.run(["gh", "pr", "list", "--state", "merged", "--limit", str(max(k, 1)),
                            "--json", "number"], cwd=root, capture_output=True, text=True)
        return len(json.loads(p.stdout)) if p.returncode == 0 else -1
    except (OSError, ValueError):
        return -1


def _guardrails(feature_dir, manifest, root):
    """Rules that force a human on an all-green bar -> [(name, ok, detail)]. Fail-closed."""
    fm, why = dae_resolve.feature_frontmatter(feature_dir)
    why = why or (None if dae_resolve.feature_exists(feature_dir) else "feature.md missing")
    fm = None if why else fm
    out = []
    flagged = fm is None or dae_diverse.charter_flagged(fm)
    out.append(("not charter-flagged", not flagged, why if fm is None else "charter_flagged=%r" % fm.get("charter_flagged")))
    # ponytail: `qualitative_surface: true` in feature.md is the machine form of "qualitative surface"
    q = "true" if fm is None else str(fm.get("qualitative_surface", "false")).lower()
    covered = _has_gauntlet_bar(feature_dir) and _gauntlet_cleared(feature_dir)
    out.append(("qualitative surface has cleared gauntlet", q == "false" or covered,
                "qualitative_surface=%r, gauntlet cleared=%s" % (q, covered)))
    ramp = (manifest or {}).get("trust_ramp", 0)
    merged = _merged_prs(root, ramp) if isinstance(ramp, int) and ramp > 0 else 0
    out.append(("trust ramp passed", isinstance(ramp, int) and merged >= ramp,
                "%d merged PRs, manifest trust_ramp=%r" % (merged, ramp)))
    return out


def _pr_view(root, branch):
    """(data, error) from `gh pr view` for the branch; data is None on error."""
    if not branch:
        return None, "no branch on feature.md"
    try:
        p = subprocess.run(
            ["gh", "pr", "view", branch, "--json", "state,statusCheckRollup,body,headRefOid"],
            cwd=root, capture_output=True, text=True)
    except FileNotFoundError:
        return None, "gh CLI not available"
    if p.returncode != 0:
        return None, "no open PR for branch (%s)" % (p.stderr.strip()[:80] or "gh error")
    try:
        return json.loads(p.stdout), None
    except ValueError:
        return None, "unparseable gh output"


def _compacted(feature_dir, pr):
    """Compacted, committed, and that commit is the PR head: what merges is what was checked."""
    def git(*a):
        p = subprocess.run(["git", "-C", feature_dir, *a], capture_output=True, text=True)
        return p.stdout.strip() if p.returncode == 0 else None
    try:
        left = dae_compact.pending(feature_dir)
        history, err = dae_resolve.read_history(feature_dir)
        if err or left or not history:
            return False, err or "run dae_compact.py and commit: %s" % (
                ", ".join(os.path.basename(p) for p in left) or "no history.yml")
        if git("status", "--porcelain", "--", ".") != "":
            return False, "feature dir has uncommitted changes (or no git)"
        if not pr or pr.get("headRefOid") != git("rev-parse", "HEAD"):
            return False, "PR head is not the local HEAD: push first"
    except OSError as e:
        return False, str(e)
    return True, "history.yml committed at PR head"


def _prose_detail(hits):
    return "; ".join("%s:%d %s" % (os.path.basename(p), n, h) for p, n, _, h in hits[:5])


def _ci_green(data, err):
    """gh PR check rollup. Fail-closed: no gh / no PR / any non-SUCCESS → not green."""
    if data is None:
        return False, err
    if data.get("state") != "OPEN":
        return False, "PR state is %s" % data.get("state")
    rollup = data.get("statusCheckRollup") or []
    bad = [c.get("name", "?") for c in rollup
           if (c.get("conclusion") or c.get("state")) not in ("SUCCESS", "NEUTRAL", "SKIPPED")]
    if bad:
        return False, "CI not green: %s" % ", ".join(bad[:5])
    return True, "CI green (%d checks)" % len(rollup)


def gather(feature_dir, final_cp=LAST_CP):
    """Run every check → list of {name, ok, detail}. I/O lives here."""
    fm, fm_err = dae_resolve.feature_frontmatter(feature_dir)
    result = dae_resolve.resolve(feature_dir)
    root = result["methodology_root"] if result else os.path.abspath(feature_dir)
    checks = []

    # Eligibility + guardrails (from feature.md)
    checks.append(("feature.md readable", fm_err is None, fm_err or "ok"))
    verify = dae_resolve.gate_profile(feature_dir).verify
    checks.append(("verify:auto set", verify == "auto",
                   "verify=%r" % verify))
    autonomy = dae_resolve.effective_autonomy(
        fm,
        result["manifest"] if result and result["valid"] else None,
        dae_resolve.changed_paths(root))
    checks.append(("autonomy not low", autonomy != "low",
                   "effective autonomy=%r" % autonomy))
    checks += _guardrails(feature_dir, result["manifest"] if result and result["valid"] else None, root)
    vm = fm.get("validation_method")
    checks.append(("validation_method default", not vm,
                   "non-default: %r" % vm if vm else "default"))

    # Objective gates (reuse existing tools; exit 0 == green)
    rc, _, err = _run("dae_handoff.py", feature_dir, "--through", str(final_cp))
    checks.append(("checkpoints met through CP%s" % final_cp, rc == 0,
                   "dae_handoff rc=%d %s" % (rc, err.strip()[:80])))
    rc, _, err = _run("dae_ontology.py", feature_dir)
    checks.append(("ontology clean", rc == 0,
                   "dae_ontology rc=%d %s" % (rc, err.strip()[:80])))
    rc, _, err = _run("dae_arch.py", "--full", root)
    checks.append(("architecture clean", rc == 0,
                   "dae_arch rc=%d %s" % (rc, err.strip()[:80])))

    # Gauntlet: cleared iff declared
    if _has_gauntlet_bar(feature_dir):
        ok = _gauntlet_cleared(feature_dir)
        checks.append(("gauntlet cleared", ok,
                       "declared bar; stopped_by:clear %s" % ("found" if ok else "NOT found")))

    # Plain prose (references/plain-prose.md): changed artifacts + PR body
    hits = dae_prose.check_files(dae_prose.changed_md(feature_dir))
    checks.append(("artifact prose clean", not hits, _prose_detail(hits) or "clean"))
    pr, pr_err = _pr_view(root, fm.get("branch"))
    if pr is None:
        checks.append(("PR body prose clean", False, pr_err))
    else:
        hits = [("PR body", n, r, h) for n, r, h in dae_prose.check_text(pr.get("body") or "")]
        checks.append(("PR body prose clean", not hits, _prose_detail(hits) or "clean"))

    # CI / open PR
    checks.append(("feature compacted", *_compacted(feature_dir, pr)))
    ci_ok, ci_detail = _ci_green(pr, pr_err)
    checks.append(("CI green on open PR", ci_ok, ci_detail))

    return [{"name": n, "ok": bool(o), "detail": d} for n, o, d in checks]


def evaluate(checks):
    """Pure, fail-closed: ready iff every check passed. Blockers name the fails."""
    blockers = [c["name"] for c in checks if not c["ok"]]
    return {"ready": len(blockers) == 0, "blockers": blockers}


def main(argv):
    args = list(argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if args else 2
    as_json = "--json" in args
    if as_json:
        args.remove("--json")
    final_cp = LAST_CP
    if "--final-cp" in args:
        i = args.index("--final-cp")
        final_cp = args[i + 1] if i + 1 < len(args) else LAST_CP
        del args[i:i + 2]
    feature_dir = args[0]
    if not os.path.isdir(feature_dir):
        sys.stderr.write("not a feature dir: %s\n" % feature_dir)
        return 2

    checks = gather(feature_dir, final_cp)
    verdict = evaluate(checks)
    if as_json:
        json.dump({**verdict, "checks": checks}, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        sys.stdout.write("merge-ready: %s\n" % ("YES" if verdict["ready"] else "NO"))
        for c in checks:
            sys.stdout.write("  [%s] %s — %s\n"
                             % ("✓" if c["ok"] else "✗", c["name"], c["detail"]))
        if verdict["blockers"]:
            sys.stdout.write("\nblockers: %s\n" % ", ".join(verdict["blockers"]))
    return 0 if verdict["ready"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
