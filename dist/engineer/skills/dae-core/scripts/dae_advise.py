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
    """Reasons an EXPENSIVE row must be `recommend`; [] = it may be `consider`.

    Fails closed: an unreadable input (not a mapping, no valid manifest) is itself a reason.
    """
    if not isinstance(fm, dict):
        return ["unreadable feature/fix record"]
    if not isinstance(manifest, dict):
        return ["unreadable manifest"]
    out = []
    diverse, why = dae_diverse.evaluate(fm)
    if diverse:
        out.append(why)
    if crap is not None and not isinstance(crap, dict):
        out.append("unreadable crap_results: %s" % (crap if isinstance(crap, str) else "not a mapping"))
    elif crap and crap.get("offenders"):
        out.append("CRAP over threshold on changed functions")
    if (manifest.get("harden") or {}).get("required") is True:
        out.append("harden.required")
    return out


def scored(hr, root):
    """HEAD's SHA if hr verifiably scored mutation on it (score + verified full SHA), else None."""
    score = hr.get("mutation_score") if isinstance(hr, dict) else None
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return None
    p = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True)
    head = p.stdout.strip() if p.returncode == 0 else ""
    return head if head and hr.get("mutation_commit_verified") == head else None


def _unparsed(v):
    """The first scalar that is an unterminated flow list/map: read_manifest keeps it as text."""
    if isinstance(v, str):
        return v if v[:1] in "[{" else None
    kids = v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()
    return next((u for u in map(_unparsed, kids) if u), None)


def _frontmatter(path):
    with open(path, encoding="utf-8") as f:
        data = dae_resolve.read_manifest(dae_resolve.extract_frontmatter(f.read()) or "")
    bad = _unparsed(data)
    if bad:
        raise dae_resolve.ManifestError("unterminated value %r" % bad)
    return data


def handoff_results(feature_dir):
    """(harden_results of the latest CP8 handoff, crap_results of the latest CP7 one).

    A value is None when none is recorded, or an error string when a handoff is unreadable."""
    hdir = os.path.join(feature_dir, "handoffs")
    out = {7: None, 8: None}
    for name in sorted(os.listdir(hdir)) if os.path.isdir(hdir) else []:
        if not name.endswith(".md"):
            continue
        try:
            data = _frontmatter(os.path.join(hdir, name))
        except (OSError, dae_resolve.ManifestError) as e:
            return ("unreadable handoffs/%s: %s" % (name, e),) * 2
        if isinstance(data, dict) and str(data.get("checkpoint")) in ("7", "8"):
            key, field = (7, "crap_results") if str(data["checkpoint"]) == "7" else (8, "harden_results")
            old = out[key]
            # CP7 signals are sticky: a later, emptier crap_results never hides offenders or garbage
            sticky = key == 7 and old is not None and not (isinstance(old, dict) and not old.get("offenders"))
            if data.get(field) is not None and not sticky:
                out[key] = data[field]
    return out[8], out[7]


def _load(target):
    """(fm, harden_results, crap_results, root, manifest) for a feature dir or fix.md.

    fm is an error string when feature.md / the fix is unreadable (forcing then forces)."""
    fix = os.path.isfile(target)
    d = os.path.dirname(os.path.abspath(target)) if fix else target
    try:
        fm = _frontmatter(target if fix else os.path.join(target, "feature.md"))
        if not isinstance(fm, dict):
            raise dae_resolve.ManifestError("not a mapping")
    except (OSError, dae_resolve.ManifestError) as e:
        fm = "unreadable %s: %s" % (os.path.basename(target) if fix else "feature.md", e)
    res = dae_resolve.resolve(d) if os.path.isdir(d) else None
    root = res["methodology_root"] if res else os.path.abspath(d)
    manifest = res["manifest"] if res and res["valid"] else None
    if fix:
        hr, crap = (fm.get("harden_results"), fm.get("crap_results")) if isinstance(fm, dict) else (None, None)
    else:
        hr, crap = handoff_results(target)
    return fm, hr, crap, root, manifest


def main(argv):
    if len(argv) != 1:
        sys.stderr.write("usage: dae_advise.py <feature-dir | fix.md>\n")
        return 2
    fm, hr, crap, root, manifest = _load(argv[0])
    forced = forcing(fm, manifest, crap)
    if isinstance(fm, str):
        forced = [fm] + forced
    if isinstance(hr, str):
        forced.append(hr)
    print(json.dumps({"forced": forced, "scored": scored(hr, root)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
