---
name: engineer-harden
description: Use after a feature passes Light Verify (CP7), to prove the tests actually catch bugs and, where the code warrants it, to formally check its invariants — Checkpoint 8. Runs the refinement-advisor, then the picked tools — introversion scan, mutation testing, and opt-in TLA+ / Lean verification. Triggers — "/engineer-harden", "harden this feature", "Checkpoint 8", "which hardening does this need", "formally verify the feature".
---

> `${DAE_CORE}` = the `dae-core` skill directory: `../dae-core` next to this skill, or `${CLAUDE_PLUGIN_ROOT}/skills/dae-core` on Claude Code (see `dae-core/SKILL.md`).

# harden

Checkpoint 8. Acceptance tests show the feature works. Harden checks whether
the tests would notice if it stopped working, and, for code with a real
invariant, whether that invariant can be broken at all.

Tool choice comes from `/engineer-refinement-advisor`, not from a fixed list.
Formal verification is worth its cost on a retry loop, and a waste on a CRUD
endpoint.

## Modes

- **feature** (default): scope = the feature branch's changed code. Entry gate
  applies. Writes a CP8 handoff.
- **fix**: called from `/engineer-fix` Step 7. Scope = the fix diff. Skip the
  Step 0 feature gate, write results into the fix record's `harden_results`, and
  write no CP8 handoff (fix owns its own close).

## Workflow

**Step 0 — Entry gate** (feature mode). Run
`${DAE_CORE}/scripts/dae_handoff.py <feature-dir> --through 7`. On a
non-zero exit, stop and show the gap to the human. Then run
`${DAE_CORE}/scripts/dae_branch.py <feature-dir>`. On a non-zero exit,
stop. After both pass, show the breadcrumb
(`${DAE_CORE}/scripts/dae_progress.py <feature-dir>`, advisory) and
create one TodoWrite todo per step. See
`${DAE_CORE}/references/progress-indicator.md`.

**Verification independence:** CP8 runs on a non-implementer agent
(`agent_id` ≠ CP5's and CP6's; enforced by `dae_handoff.py gate()`).

1. **Resolve + scope.** Resolve the root and manifest via
   `${DAE_CORE}/scripts/dae_resolve.py`. Scope = changed code. Load
   `acs.md`, `spec.md`, `CHARTER.md`, and the CP7 handoff's `crap_results`
   block (arch-check records crap-analyzer's output there). In fix mode, or if
   the block is missing, run `crap-analyzer` on the scope first.
2. **Advise.** Run `/engineer-refinement-advisor` with `stage: harden` over the
   scope, passing it `crap_results`. Effective autonomy (`${DAE_CORE}/scripts/dae_resolve.py --autonomy <feature_dir | fix.md>`; never read `autonomy_level` yourself) decides who picks the
   checks (see the advisor's *Who decides: autonomy*):
   - the advisor runs `${DAE_CORE}/scripts/dae_advise.py <feature_dir | fix.md>` first: expensive rows are `recommend` only with a forcing signal, and mutation is `skip` when its `scored` is set
   - at `high`, the advisor decides alone about `recommend` rows; `consider` rows still ask
   - below `high`, it asks
   - `manifest.harden.required: true` makes every recommended check mandatory
   - Steps 3–5 each run only if their tool was selected. An unselected step
     records `{skipped: <the advisor's reason, or "not selected">}` in its
     `harden_results` field, so the decision is visible, not silent.

   Record the table, what was selected, and who decided (`decided_by: advisor |
   human`) in `harden_results.advisor`.
3. **Introversion pre-scan** (if selected). Run
   `${DAE_CORE}/scripts/dae_introvert.py <methodology-root>`. It flags
   tests that can pass without asserting on SUT output. The script defers to
   `manifest.introversion.backend` when set. Any non-`ok` status is advisory.
   Dispatch an agent to confirm each finding. For each confirmed vacuous test,
   write a real assertion and re-run. Record `harden_results.introversion`.
4. **Mutation** (if selected; this is the only place mutation runs, and never when `dae_advise.py` printed `scored`, so carry the earlier `mutation_*` fields forward). Delete the ledger (`<feature-dir>/mutation-budget.json`, or `<fix-file>.mutation-budget.json` in fix mode). Get the scope from
   `dae_mutbudget.py scope <root> <changed functions from the diff>` (`ALL` only when
   `mutation.scope: all`). Run `engineer-atdd-mutate` on exactly that scope, then
   `engineer:kill-mutants` on the survivors. Both call `dae_mutbudget.py` (exit 5 = this commit is already scored: do not run mutation; exit 4 = over
   budget: stop, report the survivors, do not continue; exit 6 = the ledger or history.yml is unreadable: stop and fix it) with the feature dir (fix mode: the fix file); the script derives the ledger path. Dispatch the
   mutation runs and re-runs at `model_class: economy`; only the agent writing kill tests
   stays on inherit. Record the ledger path (see above) as `harden_results.mutation_budget`. The tool is the `tool` that
   `dae_mutool.py resolve <root>` prints; record it as `harden_results.mutation_tool`. If a test was flagged in Step 3 **and**
   carries a surviving mutant, it is almost certainly vacuous. Record
   `harden_results.mutation_score`.
5. **Formal checks** (selected TLA+/Lean rows only). Dispatch one **plain subagent**
   (default isolation, **not a fork**) per pick, `subagent_type:
   engineer:formal-verifier` (or the project override): `/engineer-tlaplus` for
   interleaving/state-machine targets, `/engineer-lean` for all-inputs targets. Each
   brief gives:
   - the target function (file:line)
   - the confirmed invariant
   - "follow the skill's *Verifying real code* workflow; model the code as
     written"
   - "**do not open a PR**; return the verdict, and any counterexample
     reproduced against the real code"

   Picks for different targets are independent, so dispatch them in parallel.
   Handle each result as follows:
   - **Holds.** Record the verdict and its limit. TLC's "no error up to N" is not
     a proof; Lean with no `sorry` and clean `#print axioms` is.
   - **Confirmed counterexample.** Treat it like a surviving mutant. Pin it as a
     failing test (red), fix, go green, and re-run both test streams. If the fix
     would change AC-observable behavior, stop and route to
     `/engineer-feature-edit`. Harden does not rewrite the contract.
   - **Doesn't reproduce.** The model diverged from the code. Record it as
     `provisional` and do not fix the code.
   - **Side findings** (dead code, an unreachable branch). Record them as
     advisory, and don't block on them.

   Record `harden_results.formal[]`:
   `{tool, target, invariant, verdict: holds|violated|provisional, bound_or_proof, finding}`.
6. **Arch re-check.** Harden may have changed code, so re-run
   `${DAE_CORE}/scripts/dae_arch.py <methodology-root>`. Record
   `harden_results.arch_check`.
7. **Handoff** (feature mode). Emit per
   `${DAE_CORE}/references/handoff-summary.md` with `checkpoint: 8`.
   The `exit_criteria` block asserts:
   - the advisor ran, and every tool has a recorded verdict (selected, or
     skipped with a reason)
   - if mutation was selected: score ≥ `quality_thresholds.mutation_score_min`
     (`verified_by: tool`). Both are percentages, 0–100.
   - if introversion was selected: no unresolved confirmed vacuous tests
   - every selected formal check is `holds`, or its counterexample is fixed and
     pinned by a test that fails on the old code
   - arch-check clean

   `recommended_next`: "open PR / `/engineer-progress-log`".
8. **Ship commit** (feature mode, once the exit criteria above pass). Make the
   done state the branch's LAST commit before the PR opens, so `status: done`
   reaches main exactly when the PR merges (a PR closed unmerged leaves main
   untouched). Run `${DAE_CORE}/scripts/dae_ship.py <feature-dir>`; it
   refuses without complete CP7 and CP8 handoffs (the merged-unverified check now
   happens here, not after merge) and writes `feature.md status: done`,
   `progress.md` (CP8 row done + CURRENT header "awaiting merge"; run
   `/engineer-progress-log` first for the rest of the handoff-derived rows) and the
   local roadmap `shipped` mark. It ends by compacting the feature
   (`dae_compact.py`: handoffs, evidence and other in-flight sidecars become
   `history.yml`). Also stage the verify-app feature-map row
   (`references/verify-app-skill.md`, if the feature added a user-facing
   surface). Commit them together as `ship: <slug>`, with
   `git add -A <feature-dir>` so the deletions are in it. Never write `merged_at` here (unknown
   before merge; the external tracker sync adds it). Review follow-up commits
   after this one are fine; do not squash it away or revert it in a rebase.

## harden_results shape

```yaml
harden_results:
  advisor:
    decided_by: advisor         # human | advisor; advisor only at effective autonomy high
    rows:                       # every row: tool, verdict, selected (bool); plus target, why, invariant
      - tool: mutation          # exact ids: refine crap arch introversion mutation tlaplus lean; verdict: recommend | consider | skip
        verdict: recommend
        selected: true
  introversion:                 # selected introversion row: {status, flagged, confirmed_vacuous, fixed}
    status: ok
  mutation_tool: stryker        # from dae_mutool.py resolve
  mutation_budget: features/<slug>/mutation-budget.json   # fix mode: <fix-file>.mutation-budget.json; ledger written by dae_mutbudget.py
  mutation_score: 87            # percent, 0–100
  mutation_commit: 3f9c2ab      # SHA the score was measured on; must resolve in git
  mutation_commit_verified: 3f9c2abd41e7...   # full SHA, written while it resolved; stands in after a squash merge
  formal:                       # one entry per selected tlaplus/lean row
    - tool: tlaplus
      target: "ResidentialProxyHttpClient::get"
      invariant: "attempt ≤ 3; every path exits"
      verdict: holds            # holds | violated | provisional
      bound_or_proof: "TLC exhaustive, 16 states"
      finding: "post-loop throw unreachable (advisory)"
  arch_check:
    status: clean
```

Block YAML only: the handoff parser reads no `{...}` flow maps. A feature
created on/after 2026-12-21 (`dae_handoff.py` `HARDEN_CUTOFF`) can't pass CP8,
and a fix can't close, unless `harden_errors()` finds all of this: `advisor.rows` is non-empty, every `tool` is a known id and
each of introversion, mutation, tlaplus, lean has a row; at effective autonomy `high` every `recommend` row is
selected (below high only `decided_by: human` may deselect one); a mutation, tlaplus or lean row is `recommend` exactly when `dae_advise.py` reports a forcing signal (a human may override with a row `override_reason`), and only a human selects a `consider` row; a selected
row has a result (`{skipped: …}` only for unselected rows); `mutation_score` ≥
`quality_thresholds.mutation_score_min` with a `mutation_commit`; the
`mutation_budget` ledger exists and is within the manifest limits;
`decided_by: advisor` only at effective autonomy `high`. Malformed fields fail
with the field named; older features get a warning.

`fix` mode adds `bug_line_mutation_confirmed` in fix's own Step 7. That
bug-line gate always runs, whatever the advisor picked. It is how `fix` proves
its regression test is tied to the bug. A skipped `mutation_score`
(`{skipped: …}`, unselected rows only) counts as recorded for `dae_fix.py`'s close check.

## Fork safety

Formal subagents run toolchains and re-run their own output, which is not
fork-safe. Use plain subagents, and no detached/background Bash runs inside
them. See `${DAE_CORE}/references/parallelism.md` (Fork safety).

## References

- `/engineer-refinement-advisor`: picks the tools
- `/engineer-tlaplus`, `/engineer-lean`: the formal-verification skills; each has a "Verifying real code" workflow
- `engineer-atdd-mutate`, `engineer:kill-mutants`: mutation testing
- `${DAE_CORE}/references/handoff-dispatch.md`: autonomy keying and brief template
