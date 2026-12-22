#!/usr/bin/env python3
"""dae_compact.py — fold a feature's in-flight sidecars into one history.yml at merge.

handoffs/, evidence/, run-graph.yml, session-log.md, *.visual-check.* and
mutation-budget.json only serve in-flight gates. This writes history.yml (one row per
handoff, a sha256 per deleted or cited evidence file) and then deletes them.
pipeline/, formal/, tla/ (executable, re-runnable) and every other file stay.
Refuses unless the feature is `status: done` (fix: `closed`): in-flight work needs
its sidecars. Also refuses, before deleting anything, when PR media was never
uploaded (compaction_gap: everything in dae_evidence.media_to_publish passes
dae_evidence.entry_gap): that would destroy the only copy. dae_ship.py sets done
first, then calls this. Any other non-media file over evidence.max_inline_kb keeps
its content in history.yml (`files`), so it never blocks.

Each handoff's body is kept verbatim minus its procedural narration (DROP_HEADINGS:
"What I did" and the like). A heading that is not listed is kept.

history.yml is JSON, which is valid YAML: no emitter, and it reads back exactly.
Readers go through dae_resolve (read_history, handoff_rows, read_ledger).
Idempotent: nothing left to fold = nothing written. Handoffs added after a
compaction are merged into the existing history.

Usage:
  dae_compact.py <feature-dir | fix.md>
Output: JSON {history, removed, other}. Exit 2 refused or bad target, 3 usage.
"""
import base64
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

import dae_evidence
import dae_mutbudget
import dae_resolve

KEPT = ("feature.md", "acs.md", "spec.md", "plan.md", "progress.md", "history.yml",
        "pipeline", "formal", "tla")
# THE list of handoff body headings that are procedural narration. Everything else is kept.
DROP_HEADINGS = re.compile(
    r"(what i (did|ran)|artifacts( produced)?|tracker update|steps taken|commands( run)?"
    r"|process|session log|timeline)\s*(\([^)]*\))?\s*", re.IGNORECASE)


def kept_body(body):
    """The handoff body minus its DROP_HEADINGS sections; every other line byte for byte.
    A section ends at the next heading of any level, so a subsection under narration is judged
    by its own heading: rationale is never dropped for a heading nobody listed.
    A fence that never closes makes the headings unreadable: the whole body is kept.
    ponytail: ATX (#) headings only; a setext heading under narration goes with it."""
    out, drop, fence = [], False, None
    for line in body.splitlines(keepends=True):
        mark = re.match(r"\s*(```+|~~~+)(.*)", line)
        if mark and fence is None:
            if mark.group(1)[0] == "`" and "`" in mark.group(2):
                mark = None  # inline ```code```, not a fence
            else:
                fence = mark.group(1)
        elif mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
            fence = None
        head = None if fence or mark else re.match(r" {0,3}#{1,6}\s+(.*)", line)
        if head:
            drop = bool(DROP_HEADINGS.fullmatch(head.group(1).strip()))
        if not drop:
            out.append(line)
    return body if fence else "".join(out)


pending = dae_evidence.pending


def compaction_gap(feature_dir):
    """(why compaction must not delete anything yet | None, {sha256: url} of uploaded media)."""
    runs = [r["data"]["real_run"] for r in dae_resolve.handoff_rows(feature_dir)
            if r["data"] and isinstance(r["data"].get("real_run"), dict)]
    ctx = dae_evidence.context(feature_dir, runs)
    root = ctx["root"]
    todo = [(e, rr.get("pr_comment")) for rr in runs for e in dae_evidence.entries(rr)
            if isinstance(e, dict) or os.path.isfile(os.path.join(root, e))]
    todo += [(os.path.relpath(os.path.realpath(p), os.path.realpath(root)), None)
             for p in dae_evidence.media_to_publish(feature_dir, ctx["manifest"])]
    why = next(filter(None, (dae_evidence.entry_gap(ctx, e, c) for e, c in todo)), None)
    return why, ctx["uploaded"]


def _evidence_row(path, root):
    with open(path, "rb") as f:
        data = f.read()
    # `url` is for evidence that lives in the PR instead of the tree
    return {"path": os.path.relpath(os.path.realpath(path), root), "url": None,
            "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def _text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _content(path):
    with open(path, "rb") as f:
        data = f.read()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return {"base64": base64.b64encode(data).decode("ascii")}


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
    why, uploaded = (None, {}) if fix else compaction_gap(target)
    if why:
        raise ValueError("refusing to compact: %s" % why)

    old, err = dae_resolve.read_history(target)
    if err:
        raise ValueError(err)  # never overwrite a history we cannot read
    base = os.path.dirname(os.path.abspath(target)) if fix else target
    root = os.path.realpath(dae_resolve.find_methodology_root(base)[0] or base)
    rows = [] if fix else [_handoff_row(r) for r in dae_resolve.handoff_rows(target)]
    hdir = os.path.join(target, "handoffs")
    evidence = {e.get("path") or e.get("url"): e for e in old.get("evidence") or []}
    manifest = dae_evidence._manifest(base)[1]
    published = set() if fix else set(dae_evidence.media_to_publish(target, manifest))
    folded = (os.path.join(base, "run-graph.yml"), dae_mutbudget.ledger_path(target))
    files = dict(old.get("files") or {})
    for path in (f for d in doomed for f in dae_evidence.files_under(d)):
        if os.path.dirname(path) == hdir and path.endswith(".md"):
            continue
        row = _evidence_row(path, root)
        evidence[row["path"]] = row
        if (path not in published and path not in folded and not os.path.islink(path)
                and not dae_evidence.is_media(path) and dae_evidence.is_pr_media(path, manifest)):
            files[row["path"]] = _content(path)
    for r in [] if fix else dae_resolve.handoff_rows(target):
        for cited in dae_evidence.entries((r["data"] or {}).get("real_run")):
            if isinstance(cited, dict):  # PR media: the URL and hash are all git keeps
                evidence[cited["url"]] = {"path": None, "url": cited["url"],
                                          "sha256": cited["sha256"], "bytes": cited["bytes"]}
                continue
            full = os.path.join(root, cited)  # may live outside the dir and be compacted away later
            if os.path.isfile(full):
                row = _evidence_row(full, root)
                evidence[row["path"]] = row
    local = {e["sha256"] for e in evidence.values() if e.get("path")}
    for key, e in list(evidence.items()):
        if not e.get("path") and e.get("sha256") in local:
            del evidence[key]  # the path row below carries the url
        elif not e.get("url") and e.get("sha256") in uploaded:
            e["url"] = uploaded[e["sha256"]]

    history = {**old, "version": 1, "handoffs": rows,
               "evidence": [evidence[k] for k in sorted(evidence)]}
    if files:
        history["files"] = files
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
