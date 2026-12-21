#!/usr/bin/env python3
"""dae_advise.py — the machine-checkable inputs to refinement-advisor's CP8 verdicts.

  forced  reasons an expensive tool (mutation, tlaplus, lean) may be `recommend`: size L/XL or
          charter_flagged (dae_diverse), CRAP offenders in CP7's crap_results, manifest
          harden.required. Empty: those rows are `consider`, never `recommend`.
  scored  the HEAD SHA when harden_results already holds a mutation_score measured on it, else
          null. Set: the mutation row is `skip`, so one change never runs mutation twice.

Usage: dae_advise.py <feature-dir | fix.md>      Output: JSON {forced, scored}. Exit 0.
"""

import json
import os
import subprocess
import sys

import dae_diverse
import dae_resolve

EXPENSIVE = ("mutation", "tlaplus", "lean")


def forcing(fm, manifest, crap):
    """Reasons an EXPENSIVE row may be `recommend`; [] = it must be `consider`."""
    out = []
    diverse, why = dae_diverse.evaluate(fm if isinstance(fm, dict) else {})
    if diverse:
        out.append(why)
    if isinstance(crap, dict) and crap.get("offenders"):
        out.append("CRAP over threshold on changed functions")
    if ((manifest or {}).get("harden") or {}).get("required") is True:
        out.append("harden.required")
    return out


def scored(hr, root):
    """HEAD's SHA if hr's mutation_score was measured on it, else None."""
    score = hr.get("mutation_score") if isinstance(hr, dict) else None
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return None
    p = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True)
    head = p.stdout.strip() if p.returncode == 0 else ""
    rec = str(hr.get("mutation_commit_verified") or hr.get("mutation_commit") or "")
    return head if head and len(rec) >= 7 and head.startswith(rec) else None


def _load(target):
    """(fm, harden_results, crap_results, root, manifest) for a feature dir or fix.md."""
    import dae_handoff
    fix = os.path.isfile(target)
    d = os.path.dirname(os.path.abspath(target)) if fix else target
    path = target if fix else os.path.join(target, "feature.md")
    try:
        with open(path, encoding="utf-8") as f:
            fm = dae_resolve.read_manifest(dae_resolve.extract_frontmatter(f.read()) or "")
    except (OSError, dae_resolve.ManifestError):
        fm = {}
    res = dae_resolve.resolve(d)
    root = res["methodology_root"] if res else os.path.abspath(d)
    manifest = res["manifest"] if res and res["valid"] else None
    recs = [dict(fm, checkpoint=8)] if fix else [r for _, r in dae_handoff._all_records(target)]
    last = lambda cp, key: next((r[key] for r in reversed(recs)  # noqa: E731
                                 if r.get("checkpoint") == cp and r.get(key)), None)
    return fm, last(8, "harden_results"), last(8 if fix else 7, "crap_results"), root, manifest


def main(argv):
    if len(argv) != 1:
        sys.stderr.write("usage: dae_advise.py <feature-dir | fix.md>\n")
        return 2
    fm, hr, crap, root, manifest = _load(argv[0])
    print(json.dumps({"forced": forcing(fm, manifest, crap), "scored": scored(hr, root)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
