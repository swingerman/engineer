#!/usr/bin/env python3
"""dae_mutbudget.py — the mutation budget gate. The runner must call it; prose can't enforce it.

Limits come from manifest `mutation:` — scope (default changed_functions; `all` is the only
way to mutate everything), max_mutants (default 50), max_kill_rounds (default 3). Spend is
cumulative per harden run and kept in a ledger the script locates itself from <target>, the
feature dir (-> <dir>/mutation-budget.json) or the fix file (-> <file>.mutation-budget.json):
{"mutants_used", "rounds_used", "limits"}. The runner deletes it at CP8 start.

Usage:
  dae_mutbudget.py scope <root> [function-id ...]   ALL (scope: all), else the changed ids
  dae_mutbudget.py run   <root> <target> <mutants>   charge a mutation run's mutant count
  dae_mutbudget.py round <root> <target>             charge one kill round
Exit codes: 0 ok, 2 bad limit in the manifest, 3 usage error, 4 over budget -- stop, report the survivors, do not continue,
5 already scored: harden_results holds a verified mutation_commit equal to HEAD; mutation does not run twice,
6 the ledger or the history.yml holding it is unreadable -- stop, fix it
"""
import json
import os
import sys

import dae_resolve

DEFAULTS = {"scope": "changed_functions", "max_mutants": 50, "max_kill_rounds": 3}


def limits(root, manifest=None):
    import dae_mutool
    m = dae_mutool._manifest(root) if manifest is None else manifest
    cfg = m.get("mutation") if isinstance(m.get("mutation"), dict) else {}
    return {k: cfg.get(k, d) for k, d in DEFAULTS.items()}


def scope(root, changed, manifest=None):
    return "ALL" if limits(root, manifest)["scope"] == "all" else sorted(set(changed))


def _bad_limits(lim):
    return [k for k in ("max_mutants", "max_kill_rounds")
            if not (isinstance(lim[k], int) and not isinstance(lim[k], bool) and lim[k] > 0)]


def charge(lim, ledger, kind, n=1):
    """Return (ok, new_ledger). Over budget leaves the ledger unchanged."""
    used, cap = ("mutants_used", lim["max_mutants"]) if kind == "mutants" else (
        "rounds_used", lim["max_kill_rounds"])
    if ledger.get(used, 0) + n > cap:
        return False, ledger
    return True, {**ledger, used: ledger.get(used, 0) + n, "limits": lim}


def ledger_path(target):
    return target + ".mutation-budget.json" if target.endswith(".md") else os.path.join(
        target, "mutation-budget.json")


def _gate(root, target, kind, n):
    if kind == "mutants":
        import dae_advise
        head = dae_advise.scored(dae_advise._load(target)[1], root)
        if head:
            print("ALREADY SCORED: harden_results records a verified mutation_commit %s equal to "
                  "HEAD. Mutation does not run twice for one commit." % head, file=sys.stderr)
            return 5
    path = ledger_path(target)
    lim = limits(root)
    bad = _bad_limits(lim)
    if bad:
        print("mutation.%s must be a positive integer" % ", mutation.".join(bad), file=sys.stderr)
        return 2
    try:
        ledger = dae_resolve.read_ledger(path)  # disk, else the compacted history
    except FileNotFoundError:
        ledger = {}
    except (OSError, ValueError) as e:
        print("LEDGER UNREADABLE: %s. Fix it; the budget is never reset." % e, file=sys.stderr)
        return 6
    ok, ledger = charge(lim, ledger, kind, n)
    if not ok:
        print("OVER BUDGET: %s %d would exceed the limit. Stop and report the survivors."
              % (kind, n), file=sys.stderr)
        return 4
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
        json.dump(ledger, f, indent=1)
    print("ok", json.dumps(ledger))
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
