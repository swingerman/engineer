#!/usr/bin/env python3
"""dae_compact.py — fold a feature's in-flight sidecars into one history.yml at merge.

handoffs/, evidence/, run-graph.yml, session-log.md, *.visual-check.* and
mutation-budget.json only serve in-flight gates. This writes history.yml (one row per
handoff, a sha256 per deleted or cited evidence file) and then deletes them.
pipeline/, formal/, tla/ (executable, re-runnable) and every other file stay.
Refuses unless the feature is `status: done` (fix: `closed`): in-flight work needs
its sidecars. dae_ship.py sets done first, then calls this.

Of each handoff's body, the sections under a KEEP_HEADINGS heading are kept verbatim
(findings and decisions); narration is dropped. No such heading = the whole body is kept.

history.yml is JSON, which is valid YAML: no emitter, and it reads back exactly.
Readers go through dae_resolve (read_history, handoff_rows, read_ledger).
Idempotent: nothing left to fold = nothing written. Handoffs added after a
compaction are merged into the existing history.

Usage:
  dae_compact.py <feature-dir | fix.md>
Output: JSON {history, removed, other}. Exit 2 refused or bad target, 3 usage.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

import dae_mutbudget
import dae_resolve

SIDECAR_DIRS = ("handoffs", "evidence")
SIDECAR_FILES = ("run-graph.yml", "session-log.md", "mutation-budget.json")
KEPT = ("feature.md", "acs.md", "spec.md", "plan.md", "progress.md", "history.yml",
        "pipeline", "formal", "tla")
# THE list of handoff body headings that carry rationale worth keeping
KEEP_HEADINGS = re.compile(
    r"\b(findings?|decisions?|human action needed|recommended next( steps?)?|residuals?|risks?|gaps?|why"
    r"|open questions?|not checked|not done|graph did not expect|not expected by the graph)\b",
    re.IGNORECASE)


def kept_body(body):
    """The KEEP_HEADINGS sections of a handoff body, byte for byte, each with its subsections.
    No match = the whole body: never drop rationale we cannot classify.
    ponytail: ATX (#) headings only; a setext heading is not seen."""
    out, keep, fence = [], 0, None  # keep: level of the open kept section, 0 = none
    for line in body.splitlines(keepends=True):
        mark = re.match(r"\s*(```+|~~~+)", line)
        if mark:
            if fence is None:
                fence = mark.group(1)
            elif mark.group(1).startswith(fence):
                fence = None
        head = None if fence or mark else re.match(r" {0,3}(#{1,6})\s+(.*)", line)
        if head:
            level = len(head.group(1))
            if keep and level <= keep:
                keep = 0
            if not keep and KEEP_HEADINGS.search(head.group(2)):
                keep = level
        if keep:
            out.append(line)
    return "".join(out) or body


def pending(target):
    """Sidecar paths compaction would delete. Empty = compacted."""
    if os.path.isfile(target):
        ledger = dae_mutbudget.ledger_path(target)
        return [ledger] if os.path.isfile(ledger) else []
    return [os.path.join(target, n) for n in sorted(os.listdir(target))
            if n in SIDECAR_DIRS or n in SIDECAR_FILES or ".visual-check" in n]


def _files(path):
    if not os.path.isdir(path):
        return [path]
    return [os.path.join(r, f) for r, _, fs in os.walk(path) for f in fs]


def _evidence_row(path, root):
    with open(path, "rb") as f:
        data = f.read()
    # `url` is for evidence that lives in the PR instead of the tree
    return {"path": os.path.relpath(os.path.realpath(path), root), "url": None,
            "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def _text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _handoff_row(row):
    if row["lossy"]:
        raise ValueError(row["error"] + ": fix it before compacting")
    data, mtime = row["data"] or {}, row["mtime"]
    return {"file": row["file"], "mtime": mtime,
            **{k: data.get(k) for k in ("checkpoint", "skill", "agent_id", "status", "started")},
            "ended": data.get("ended") or datetime.datetime.fromtimestamp(
                mtime, datetime.timezone.utc).isoformat(timespec="seconds"),
            "gauntlet_cleared": row["gauntlet_cleared"],
            "frontmatter": row["raw"],  # verbatim; the columns above are for people
            "body": kept_body(row["body"])}


def compact(target):
    """Fold the sidecars of a feature dir or fix.md into its history file."""
    fix = os.path.isfile(target)
    if not (fix and target.endswith(".md")) and not dae_resolve.feature_exists(target):
        raise FileNotFoundError("not a feature dir or fix.md: %s" % target)
    fm, err = (dae_resolve.frontmatter_file(target) if fix
               else dae_resolve.feature_frontmatter(target))
    final = "closed" if fix else "done"
    if err or fm.get("status") != final:
        raise ValueError(err or "refusing to compact: status is %r, not %s" % (fm.get("status"), final))
    history_path = dae_resolve.history_path(target)
    doomed = pending(target)
    out = {"history": history_path, "removed": doomed, "other": [] if fix else [
        n for n in sorted(os.listdir(target))
        if n not in KEPT and os.path.join(target, n) not in doomed]}
    if not doomed:
        return out

    old, err = dae_resolve.read_history(target)
    if err:
        raise ValueError(err)  # never overwrite a history we cannot read
    base = os.path.dirname(os.path.abspath(target)) if fix else target
    root = os.path.realpath(dae_resolve.find_methodology_root(base)[0] or base)
    rows = [] if fix else [_handoff_row(r) for r in dae_resolve.handoff_rows(target)]
    hdir = os.path.join(target, "handoffs")
    evidence = {e.get("path") or e.get("url"): e for e in old.get("evidence") or []}
    for path in (f for d in doomed for f in _files(d)):
        if not (os.path.dirname(path) == hdir and path.endswith(".md")):
            row = _evidence_row(path, root)
            evidence[row["path"]] = row
    for r in [] if fix else dae_resolve.handoff_rows(target):
        for cited in _cited(r["data"]):  # may live outside the dir and be compacted away later
            full = os.path.join(root, cited)
            if os.path.isfile(full):
                row = _evidence_row(full, root)
                evidence[row["path"]] = row

    history = {**old, "version": 1, "handoffs": rows,
               "evidence": [evidence[k] for k in sorted(evidence)]}
    for key, path in (("run_graph", os.path.join(base, "run-graph.yml")),
                      ("mutation_budget", dae_mutbudget.ledger_path(target))):
        if path in doomed:
            history[key] = _text(path)
    with open(history_path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(history, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(history_path + ".tmp", history_path)
    for path in doomed:  # only after the history is on disk
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    return out


def _cited(frontmatter):
    rr = (frontmatter or {}).get("real_run")
    ev = rr.get("evidence") if isinstance(rr, dict) else None
    return [ev] if isinstance(ev, str) else [str(p) for p in ev or []]


def main(argv):
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if len(argv) != 1:
        sys.stderr.write("usage: dae_compact.py <feature-dir | fix.md>\n")
        return 3
    try:
        print(json.dumps(compact(argv[0])))
    except (OSError, ValueError) as e:
        sys.stderr.write("%s\n" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
