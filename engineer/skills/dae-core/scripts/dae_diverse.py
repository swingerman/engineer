#!/usr/bin/env python3
"""dae_diverse.py — does this feature get a second-family review?

Answers ONE question from feature.md, so no skill decides it by judgment:
should the CP2/CP4 advocate and a second CP7 verifier run on the `diverse`
model class (references/model-classes.md)?

  yes  size L/XL, or `charter_flagged: true`
  no   size XS/S or the express lane — always, flagged or not (cost rule)
  no   everything else (M, no size)

Usage:
    dae_diverse.py <feature-dir>

Output: JSON {diverse, reason}. Exit 0 (advisory), 2 if no feature.md.
"""

import json
import sys

import dae_resolve


def charter_flagged(fm):
    """False only when feature.md leaves `charter_flagged` unset or says false; anything else flags."""
    return str(fm.get("charter_flagged", "false")).lower() != "false"


def evaluate(fm):
    """Pure gate. fm: feature.md frontmatter dict → (bool, reason)."""
    gp = dae_resolve.gate_profile_check(fm)[0]
    size = gp.size or ""
    if gp.lane == "express":
        return False, "express lane — never diverse"
    if size in ("XS", "S"):
        return False, "size %s — never diverse" % size
    if size in ("L", "XL"):
        return True, "size %s" % size
    if charter_flagged(fm):
        return True, "charter-flagged"
    return False, "size %s, not charter-flagged" % (size or "unset")


def main(argv):
    if not argv:
        sys.stderr.write("usage: dae_diverse.py <feature-dir>\n")
        return 2
    if not dae_resolve.feature_exists(argv[0]):
        sys.stderr.write("no feature.md in %s\n" % argv[0])
        return 2
    fm, err = dae_resolve.feature_frontmatter(argv[0])
    if err:
        sys.stderr.write(err + "\n")
        return 2
    diverse, reason = evaluate(fm)
    print(json.dumps({"diverse": diverse, "reason": reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
