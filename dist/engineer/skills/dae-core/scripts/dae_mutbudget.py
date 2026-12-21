#!/usr/bin/env python3
"""dae_mutbudget.py — the mutation budget gate. The runner must call it; prose can't enforce it.

Limits come from manifest `mutation:` — scope (default changed_functions; `all` is the only
way to mutate everything), max_mutants (default 50), max_kill_rounds (default 3). Spend is
cumulative per harden run and kept in <state>, a JSON file the runner deletes at CP8 start.

Usage:
  dae_mutbudget.py scope <root> [function-id ...]   ALL (scope: all), else the changed ids
  dae_mutbudget.py run   <root> <state> <mutants>   charge a mutation run's mutant count
  dae_mutbudget.py round <root> <state>             charge one kill round
Exit codes: 0 ok, 3 usage error, 4 over budget -- stop, report the survivors, do not continue
"""
import json
import os
import sys

DEFAULTS = {"scope": "changed_functions", "max_mutants": 50, "max_kill_rounds": 3}


def limits(root, manifest=None):
    import dae_mutool
    m = dae_mutool._manifest(root) if manifest is None else manifest
    cfg = m.get("mutation") if isinstance(m.get("mutation"), dict) else {}
    return {k: cfg.get(k, d) for k, d in DEFAULTS.items()}


def scope(root, changed, manifest=None):
    return "ALL" if limits(root, manifest)["scope"] == "all" else sorted(set(changed))


def charge(lim, spent, kind, n=1):
    """Return (ok, new_spent). Over budget leaves spend unchanged."""
    cap = lim["max_mutants"] if kind == "mutants" else lim["max_kill_rounds"]
    if spent.get(kind, 0) + n > cap:
        return False, spent
    return True, {**spent, kind: spent.get(kind, 0) + n}


def _gate(root, state, kind, n):
    try:
        with open(state) as f:
            spent = json.load(f)
    except FileNotFoundError:
        spent = {}
    lim = limits(root)
    ok, spent = charge(lim, spent, kind, n)
    if not ok:
        cap = lim["max_mutants" if kind == "mutants" else "max_kill_rounds"]
        print("OVER BUDGET: %s %d would exceed max %d. Stop and report the survivors."
              % (kind, n, cap), file=sys.stderr)
        return 4
    os.makedirs(os.path.dirname(os.path.abspath(state)), exist_ok=True)
    with open(state, "w") as f:
        json.dump(spent, f)
    print("ok %s %d/%d" % (kind, spent[kind], lim["max_mutants" if kind == "mutants" else "max_kill_rounds"]))
    return 0


def main(argv):
    a = argv[1:]
    if len(a) >= 2 and a[0] == "scope":
        r = scope(a[1], a[2:])
        print("ALL" if r == "ALL" else "\n".join(r))
    elif len(a) == 4 and a[0] == "run" and a[3].isdigit():
        return _gate(a[1], a[2], "mutants", int(a[3]))
    elif len(a) == 3 and a[0] == "round":
        return _gate(a[1], a[2], "rounds", 1)
    else:
        print(__doc__, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
