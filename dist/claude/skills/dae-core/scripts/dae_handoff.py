#!/usr/bin/env python3
"""dae_handoff.py — audit handoff completeness against progress.md.

A checkpoint is "complete" only when its handoff exists, has status: complete,
and (if it carries an exit_criteria block) every criterion is met. This is the
enforcement helper for handoff-as-gate (DAE Foundation Design, Sections 5 + 8).

Usage:
  dae_handoff.py <feature-dir>               report; exit 0 if consistent
  dae_handoff.py <feature-dir> --through N   exit non-zero unless checkpoint N
                                             is complete and there are no gaps
  dae_handoff.py --status [START_DIR]        JSON: every feature's status,
                                             latest-complete checkpoint, gaps,
                                             and last handoff (project-wide)
"""
import datetime
import json
import os
import re
import subprocess
import sys

import dae_advise
import dae_delegable
import dae_resolve

# Checkpoints 0 (Onboard) and 1.5 (Ready) are human/feature-init gated — they
# carry no skill handoff, so they never count as a gate failure.
NON_SKILL_CHECKPOINTS = (0, 1.5)

# Features whose feature.md `created:` date is on or after this need real-app
# evidence at CP7. Older features (or ones with no `created:`) were already in
# flight when the gate shipped: they get a warning instead of a block.
REAL_RUN_CUTOFF = "2026-10-20"

# Same pattern for CP8: features created on or after this need checked
# harden_results; older ones get a warning.
HARDEN_CUTOFF = "2026-12-21"


def before_cutoff(stamp, cutoff):
    """True only for a valid YYYY-MM-DD (first 10 chars of `stamp`) earlier than `cutoff`.
    Missing or malformed is NOT before: fail closed, the full rules apply."""
    day = str(stamp or "")[:10]
    try:
        datetime.datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        return False
    return len(day) == 10 and day < cutoff


def _num(val):
    """Parse a checkpoint number ('2' -> 2, '1.5' -> 1.5); None if not numeric."""
    try:
        return float(val) if "." in val else int(val)
    except (ValueError, TypeError):
        return None


def parse_handoff(text):
    """Parse a handoff .md into {checkpoint, status, exit_criteria, skill, agent_id}.

    `met` is normalized to {True, False, "partial", None}. distbute saw a verify
    handoff with met: partial slip through because the parser silently dropped
    'partial' to None — the gate logic then treated it as "not true → fail",
    but feature.md still claimed status: done. Keeping 'partial' as a distinct
    value lets callers report it explicitly instead of confusing it with absent.
    """
    rec = {"checkpoint": None, "status": None, "exit_criteria": [],
           "skill": None, "agent_id": None, "real_run": None, "express": False,
           "harden_results": None, "crap_results": None}
    fm = dae_resolve.extract_frontmatter(text)
    if not fm:
        return rec
    try:
        data = dae_resolve.read_manifest(fm)
    except dae_resolve.ManifestError:
        return rec
    if not isinstance(data, dict):
        return rec
    cp = data.get("checkpoint")
    rec["express"] = cp == "express"  # the express lane's one handoff; gate() honours it only on that lane
    if cp is not None and cp not in ("", "null", "~"):
        rec["checkpoint"] = cp if isinstance(cp, (int, float)) else _num(str(cp))
    status = data.get("status")
    rec["status"] = status if isinstance(status, str) else None
    skill = data.get("skill")
    rec["skill"] = skill if isinstance(skill, str) else None
    agent_id = data.get("agent_id")
    rec["agent_id"] = agent_id if isinstance(agent_id, str) else None
    real_run = data.get("real_run")
    rec["real_run"] = real_run if isinstance(real_run, dict) else None
    rec["harden_results"] = data.get("harden_results")  # raw: harden_errors checks it
    rec["crap_results"] = data.get("crap_results")
    raw_criteria = data.get("exit_criteria")
    if isinstance(raw_criteria, list):
        for entry in raw_criteria:
            if isinstance(entry, dict):
                met_raw = entry.get("met")
                if met_raw is True:
                    met = True
                elif met_raw is False:
                    met = False
                elif isinstance(met_raw, str) and met_raw.lower() == "partial":
                    met = "partial"
                else:
                    met = None
                rec["exit_criteria"].append({"met": met})
    return rec


def read_progress(text):
    """Parse the progress.md Checkpoints table -> {checkpoint: done_bool}."""
    result = {}
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        cp = _num(cells[0])
        if cp is None:
            continue  # header or separator row
        result[cp] = "done" in cells[2].lower()
    return result


def _rec_complete(rec):
    """True if a handoff record means its checkpoint is genuinely done."""
    if rec["status"] != "complete":
        return False
    return all(c["met"] is True for c in rec["exit_criteria"])


def real_run_gap(feature_dir, rec):
    """None if this CP7 handoff cites real-app evidence, else the reason it doesn't.

    On an onboarded project CP7 must show the real app running: the handoff's
    `real_run: {skill, evidence: [paths]}` names the manifest's `verify_app`
    skill, and every evidence path (relative to the methodology root) exists
    and is non-empty. `verify_app: none` is the explicit, reviewable opt-out.
    No manifest -> not onboarded -> no requirement.
    """
    root, manifest_path = dae_resolve.find_methodology_root(feature_dir)
    if not root:
        return None
    try:
        with open(manifest_path, encoding="utf-8") as f:
            manifest = dae_resolve.read_manifest(f.read())
    except (OSError, dae_resolve.ManifestError):
        manifest = {}
    app = manifest.get("verify_app") if isinstance(manifest, dict) else None
    if app == "none":
        return None
    if not app:
        return "manifest has no verify_app -- run /engineer.onboard to generate the verify skill"
    if not os.path.isfile(os.path.join(root, ".claude", "skills", app, "SKILL.md")):
        return ".claude/skills/%s/SKILL.md is missing -- run /engineer.onboard" % app
    rr = rec["real_run"] or {}
    if rr.get("skill") != app:
        return "CP7 handoff has no real_run block citing skill %s" % app
    evidence = rr.get("evidence")
    if isinstance(evidence, str):
        evidence = [evidence]
    if not evidence:
        return "real_run.evidence is empty -- capture evidence by running the real app"
    for path in evidence:
        full = os.path.join(root, str(path))
        # ponytail: existence + non-empty only; a captured-after-CP5 timestamp
        # check would need git history, since checkout resets mtimes.
        if not os.path.isfile(full) or os.path.getsize(full) == 0:
            return "real_run evidence %s is missing or empty" % path
    return None


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _intro_errors(hr, root, manifest, row):
    v = hr.get("introversion")
    if isinstance(v, dict) and isinstance(v.get("status"), str) and "skipped" not in v:
        return []
    return ["harden_results.introversion: selected row introversion needs a result with a "
            "status (skipped is only for unselected rows)"]


def _formal_errors(tool):
    def check(hr, root, manifest, row):
        form = hr.get("formal")
        if isinstance(form, list) and any(
                isinstance(f, dict) and f.get("tool") == tool
                and f.get("verdict") in ("holds", "violated", "provisional") for f in form):
            return []
        return ["harden_results.formal has no verdict for selected %s" % tool]
    return check


# THE closed table of advisor row ids -> validator of a selected row's result (None: ran at an
# earlier checkpoint, leaves no harden result). Row ids match refinement-advisor's output.
# An id not here is an error. HARDEN_TOOLS must each have a row: every tool gets a verdict.
HARDEN_TOOLS = {"introversion": _intro_errors, "mutation": lambda *a: _mutation_errors(*a[:3]),
                "tlaplus": _formal_errors("tlaplus"), "lean": _formal_errors("lean")}
ROW_TOOLS = {**HARDEN_TOOLS, "refine": None, "crap": None, "arch": None}


def harden_errors(hr, rec, root, manifest, fix=False, legacy=False, crap=None):
    """(errors, warnings) for a harden_results block; no errors = every selected row has a checked result.

    Fails closed: anything malformed is an error naming its field. `rec` is the
    feature/fix frontmatter (for effective_autonomy), `manifest` None if invalid.
    `crap` is the CP7 crap_results (a forcing signal for expensive rows). `fix` adds the fix-only bug-line gate. `legacy` (a fix dated before HARDEN_CUTOFF): only the
    old floor (bug-line gate, mutation_score and arch_check recorded) is an error; the rest warns.
    """
    if legacy:
        hr = hr if isinstance(hr, dict) else {}
        floor = ["harden_results.%s must be recorded" % k for k in ("mutation_score", "arch_check")
                 if hr.get(k) is None]
        if hr.get("bug_line_mutation_confirmed") is not True:
            floor.append("harden_results.bug_line_mutation_confirmed must be true")
        return floor, harden_errors(hr, rec, root, manifest, fix, crap=crap)[0]
    return _harden_errors(hr, rec, root, manifest, fix, crap), []


def _harden_errors(hr, rec, root, manifest, fix, crap):
    if not isinstance(hr, dict):
        return ["harden_results is missing or not a mapping"]
    adv = hr.get("advisor")
    rows = adv.get("rows") if isinstance(adv, dict) else None
    if not isinstance(rows, list) or not rows:
        return ["harden_results.advisor.rows must be a non-empty list of {tool, verdict, selected}"]
    errs = []
    for i, r in enumerate(rows):
        if not (isinstance(r, dict) and isinstance(r.get("tool"), str)
                and r.get("verdict") in ("recommend", "consider", "skip") and isinstance(r.get("selected"), bool)):
            errs.append("harden_results.advisor.rows[%d] needs tool (str), verdict "
                        "(recommend|consider|skip), selected (bool)" % i)
        elif r["tool"] not in ROW_TOOLS:
            errs.append("harden_results.advisor.rows[%d].tool %r is not one of %s"
                        % (i, r["tool"], sorted(ROW_TOOLS)))
    if errs:
        return errs
    by = adv.get("decided_by")
    if by not in ("human", "advisor"):
        return ["harden_results.advisor.decided_by must be human or advisor"]
    seen = {r["tool"] for r in rows}
    errs += ["harden_results.advisor.rows has no row for %s" % t for t in HARDEN_TOOLS if t not in seen]
    level = dae_resolve.effective_autonomy(rec, manifest, dae_resolve.changed_paths(root))
    if by == "advisor" and level != "high":
        errs.append("harden_results.advisor.decided_by: advisor needs effective autonomy "
                    "high (is %s); the human must decide" % level)
    forced = dae_advise.forcing(rec, manifest, crap)
    done = dae_advise.scored(hr, root)  # mutation already scored on this commit
    for r in rows:
        exp = r["tool"] in dae_advise.EXPENSIVE
        if r["verdict"] == "recommend" and exp and not forced:
            errs.append("harden_results.advisor.rows: %s is recommend with no forcing signal "
                        "(size L/XL, charter_flagged, CRAP offenders, harden.required): "
                        "it must be consider" % r["tool"])
        reason = r.get("override_reason")
        if r["verdict"] != "recommend" and exp and forced and not (
                by == "human" and isinstance(reason, str) and reason.strip()):
            if r["tool"] == "mutation" and done:  # skipped because done: held to the same checks as a run
                errs += HARDEN_TOOLS["mutation"](hr, root, manifest, r) if not r["selected"] else []
            else:
                errs.append("harden_results.advisor.rows: %s is %s but forced (%s): it must be "
                            "recommend unless decided_by: human and the row has an override_reason"
                            % (r["tool"], r["verdict"], "; ".join(forced)))
        if r["verdict"] == "consider" and r["selected"] and by == "advisor":
            errs.append("harden_results.advisor.rows: consider %s is selected by the advisor; "
                        "only a human selects a consider row" % r["tool"])
        if r["verdict"] == "recommend" and not r["selected"] and (level == "high" or by != "human"):
            errs.append("harden_results.advisor.rows: recommended %s is not selected; only a "
                        "human may deselect it, and not at autonomy high" % r["tool"])
        check = ROW_TOOLS[r["tool"]]
        if r["selected"] and check:
            errs += check(hr, root, manifest, r)
    if not isinstance(hr.get("arch_check"), dict):
        errs.append("harden_results.arch_check must be recorded")
    if fix and hr.get("bug_line_mutation_confirmed") is not True:
        errs.append("harden_results.bug_line_mutation_confirmed must be true")
    return errs


def _commit_errors(hr, root):
    sha = hr.get("mutation_commit")
    if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{7,40}", sha)):
        return ["harden_results.mutation_commit must be the SHA the score was measured on"]
    r = subprocess.run(["git", "-C", root, "rev-parse", "--verify", "--quiet", sha + "^{commit}"],
                       capture_output=True, text=True)
    full = r.stdout.strip() if r.returncode == 0 else None
    verified = str(hr.get("mutation_commit_verified") or "")
    if full and verified != full:
        return ["harden_results.mutation_commit resolves: record mutation_commit_verified: %s" % full]
    if not full and verified != sha:
        return ["harden_results.mutation_commit %s is not a commit here and has no matching "
                "mutation_commit_verified" % sha]
    return []


def _mutation_errors(hr, root, manifest):
    import dae_mutbudget
    errs = []
    score = hr.get("mutation_score")
    if manifest is None:
        return ["manifest missing or invalid: cannot check mutation_score_min and the budget"]
    floor = (manifest.get("quality_thresholds") or {}).get("mutation_score_min")
    if not _is_num(score) or not 0 <= score <= 100:
        errs.append("harden_results.mutation_score must be a number 0-100")
    elif _is_num(floor) and score < floor:
        errs.append("harden_results.mutation_score %s is below mutation_score_min %s"
                    % (score, floor))
    errs += _commit_errors(hr, root)
    path = hr.get("mutation_budget")
    if not isinstance(path, str):
        return errs + ["harden_results.mutation_budget must be the ledger path"]
    try:
        with open(os.path.join(root, path), encoding="utf-8") as f:
            ledger = json.load(f)
        lim = dae_mutbudget.limits(root, manifest)
        if dae_mutbudget._bad_limits(lim):
            raise ValueError("manifest mutation limits invalid")
        if not (ledger["mutants_used"] <= lim["max_mutants"]
                and ledger["rounds_used"] <= lim["max_kill_rounds"]):
            errs.append("harden_results.mutation_budget ledger %s is over the manifest limits"
                        % path)
    except (OSError, ValueError, KeyError, TypeError) as e:
        errs.append("harden_results.mutation_budget ledger %s unreadable or invalid: %s"
                    % (path, e))
    return errs


def harden_gap(feature_dir, rec):
    """First harden_errors for a CP8 handoff, joined; None if clean."""
    res = dae_resolve.resolve(feature_dir)
    root = res["methodology_root"] if res else os.path.abspath(feature_dir)
    manifest = res["manifest"] if res and res["valid"] else None
    try:
        fm = dae_advise._frontmatter(os.path.join(feature_dir, "feature.md"))
        if not isinstance(fm, dict):
            raise dae_resolve.ManifestError("not a mapping")
    except (OSError, dae_resolve.ManifestError) as e:
        return "feature.md unreadable: %s" % e
    errs = harden_errors(rec["harden_results"], fm, root, manifest,
                         crap=dae_advise.handoff_results(feature_dir)[1])[0]
    return "; ".join(errs) or None


def _all_records(feature_dir):
    """Return [(filename, rec), ...] for all parsed handoffs in feature_dir/handoffs."""
    records = []
    hdir = os.path.join(feature_dir, "handoffs")
    if os.path.isdir(hdir):
        for name in sorted(os.listdir(hdir)):
            if not name.endswith(".md"):
                continue
            with open(os.path.join(hdir, name), encoding="utf-8") as f:
                records.append((name, parse_handoff(f.read())))
    return records


# Principle 7: who must not verify whose work. CP5 implements, CP6 refines
# (also authorship), CP7/CP8 verify. A checkpoint's handoff agent_id must
# differ from every author checkpoint listed against it.
_INDEPENDENT_OF = {6: (5,), 7: (5, 6), 8: (5, 6)}
_AUTHOR_CPS = {cp for authors in _INDEPENDENT_OF.values() for cp in authors}


def independence_violations(feature_dir):
    """Return [(handoff_filename, shared_agent_id, violator_cp, author_cp), ...]
    for every handoff whose agent_id matches an author checkpoint it must be
    independent of (_INDEPENDENT_OF): the refiner is not the implementer, the
    verifier is neither the implementer nor the refiner.

    A missing agent_id on either side is ignored (no comparison possible).
    """
    records = _all_records(feature_dir)
    authors = {}
    for _, rec in records:
        if rec["checkpoint"] in _AUTHOR_CPS and rec["agent_id"]:
            authors.setdefault(rec["checkpoint"], rec["agent_id"])
    violations = []
    for fname, rec in records:
        for author_cp in _INDEPENDENT_OF.get(rec["checkpoint"], ()):
            if rec["agent_id"] and rec["agent_id"] == authors.get(author_cp):
                violations.append((fname, rec["agent_id"], rec["checkpoint"], author_cp))
    return violations


def audit(feature_dir):
    """Audit one feature folder. Returns a dict with complete/claimed/gaps."""
    complete = set()
    real_run_gaps, real_run_warnings = [], []
    harden_gaps, harden_warnings = [], []
    created = _feature_field(feature_dir, "created")
    # feature-init has written `created:` since 0.35, so a feature with none is an old in-flight
    # one (warn). A `created:` that is present but malformed is strict (before_cutoff is False).
    legacy = created is None or before_cutoff(created, REAL_RUN_CUTOFF)
    harden_legacy = created is None or before_cutoff(created, HARDEN_CUTOFF)
    for fname, rec in _all_records(feature_dir):
        if rec["checkpoint"] is None or not _rec_complete(rec):
            continue
        if rec["checkpoint"] == 7:
            why = real_run_gap(feature_dir, rec)
            if why and legacy:
                real_run_warnings.append("%s: %s" % (fname, why))
            elif why:
                real_run_gaps.append("%s: %s" % (fname, why))
                continue
        if rec["checkpoint"] == 8:
            why = harden_gap(feature_dir, rec)
            if why and harden_legacy:
                harden_warnings.append("%s: %s" % (fname, why))
            elif why:
                harden_gaps.append("%s: %s" % (fname, why))
                continue
        complete.add(rec["checkpoint"])
    claimed_done = set()
    progress_path = os.path.join(feature_dir, "progress.md")
    if os.path.isfile(progress_path):
        with open(progress_path, encoding="utf-8") as f:
            for cp, done in read_progress(f.read()).items():
                if done:
                    claimed_done.add(cp)
    return {
        "complete": complete,
        "claimed_done": claimed_done,
        "gaps": sorted(claimed_done - complete),
        "latest_complete": max(complete) if complete else None,
        "independence_violations": independence_violations(feature_dir),
        "real_run_gaps": real_run_gaps,
        "real_run_warnings": real_run_warnings,
        "harden_gaps": harden_gaps,
        "harden_warnings": harden_warnings,
    }


def is_express(feature_dir):
    """True only when feature.md affirmatively says gate_profile.lane: express (unreadable = full)."""
    fm = dae_delegable.load_frontmatter(feature_dir)
    gp = fm.get("gate_profile") if isinstance(fm, dict) else None
    if isinstance(gp, str):  # the docs' flow form `{front: auto, lane: express}` reaches us as text
        return re.fullmatch(r"\{[^{}]*\blane:\s*express\s*(,[^{}]*)?\}", gp.strip()) is not None
    return isinstance(gp, dict) and gp.get("lane") == "express"


def _express_gate(feature_dir):
    """The express lane has no CP7/CP8: its single complete handoff (`checkpoint: express`) is the gate."""
    if any(r["express"] and _rec_complete(r) for _, r in _all_records(feature_dir)):
        return True, "ok -- express handoff complete"
    return False, "express lane: no complete handoff with `checkpoint: express`"


def gate(feature_dir, through=None):
    """Return (ok, message). ok is False if a checkpoint <= `through` is not
    backed by a complete handoff, or any claimed-done checkpoint has no handoff,
    or any verification handoff shares agent_id with an author (CP5/CP6) handoff.
    NON_SKILL_CHECKPOINTS never count as gaps — they carry no skill handoff.
    On the express lane, `through` 7 or 8 is met by the express handoff instead.
    """
    if through in (7, 8) and is_express(feature_dir):
        return _express_gate(feature_dir)
    a = audit(feature_dir)
    real_gaps = [g for g in a["gaps"] if g not in NON_SKILL_CHECKPOINTS]
    if real_gaps:
        return False, "checkpoints marked done with no complete handoff: %s" % real_gaps
    if a["independence_violations"]:
        v = a["independence_violations"][0]
        return False, ("verifier-independence violated: CP%s handoff %s "
                       "shares agent_id %s with the CP%s handoff "
                       "(Principle 7)") % (v[2], v[0], v[1], v[3])
    if through is not None and through not in NON_SKILL_CHECKPOINTS \
            and through not in a["complete"]:
        msg = "checkpoint %s is not complete -- cannot advance past it" % through
        if through == 7 and a["real_run_gaps"]:
            msg += "; no real-app evidence: " + "; ".join(a["real_run_gaps"])
        if through == 8 and a["harden_gaps"]:
            msg += "; harden_results: " + "; ".join(a["harden_gaps"])
        return False, msg
    msg = "ok -- latest complete checkpoint: %s" % a["latest_complete"]
    if a["real_run_warnings"]:
        msg += ("\nWARNING: CP7 passed without real-app evidence (feature created "
                "before %s): %s" % (REAL_RUN_CUTOFF, "; ".join(a["real_run_warnings"])))
    if a["harden_warnings"]:
        msg += ("\nWARNING: CP8 passed with unchecked harden_results (feature created "
                "before %s): %s" % (HARDEN_CUTOFF, "; ".join(a["harden_warnings"])))
    return True, msg


def _feature_field(feature_dir, key):
    """feature.md frontmatter `<key>:` (first token, quotes stripped), or None."""
    fm_path = os.path.join(feature_dir, "feature.md")
    if not os.path.isfile(fm_path):
        return None
    with open(fm_path, encoding="utf-8") as f:
        fm = dae_resolve.extract_frontmatter(f.read())
    if not fm:
        return None
    m = re.search(r"^%s:[ \t]*(\S+)" % re.escape(key), fm, re.MULTILINE)
    return m.group(1).strip("'\"") if m else None


def _last_handoff(feature_dir):
    """Newest handoff filename by mtime, or None."""
    hdir = os.path.join(feature_dir, "handoffs")
    if not os.path.isdir(hdir):
        return None
    files = [n for n in os.listdir(hdir) if n.endswith(".md")]
    if not files:
        return None
    files.sort(key=lambda n: os.path.getmtime(os.path.join(hdir, n)))
    return files[-1]


def project_status(start_dir="."):
    """Enumerate every feature under the resolved features_root. One dict per
    feature: status, latest-complete checkpoint, gaps, independence-violation
    count, last handoff. Replaces the fragile inline grep/ls pipeline agents
    hand-roll to survey pipeline state."""
    root, manifest_path = dae_resolve.find_methodology_root(start_dir)
    if not root:
        return []
    manifest = {}
    if manifest_path and os.path.isfile(manifest_path):
        with open(manifest_path, encoding="utf-8") as f:
            try:
                manifest = dae_resolve.read_manifest(f.read())
            except dae_resolve.ManifestError:
                manifest = {}
    features_root = manifest.get("features_root") or "features/"
    features_dir = os.path.join(root, features_root)
    if not os.path.isdir(features_dir):
        return []
    out = []
    for name in sorted(os.listdir(features_dir)):
        fdir = os.path.join(features_dir, name)
        if not os.path.isfile(os.path.join(fdir, "feature.md")):
            continue
        a = audit(fdir)
        out.append({
            "feature": name,
            "status": _feature_field(fdir, "status"),
            "latest_complete_cp": a["latest_complete"],
            "gaps": a["gaps"],
            "independence_violations": len(a["independence_violations"]),
            "last_handoff": _last_handoff(fdir),
        })
    return out


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if "--status" in argv:
        rest = [a for a in argv if a != "--status"]
        print(json.dumps(project_status(rest[0] if rest else "."), indent=1))
        return 0
    feature_dir = argv[0]
    through = None
    if "--through" in argv:
        through = _num(argv[argv.index("--through") + 1])
    ok, msg = gate(feature_dir, through)
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
