# Handoff Dispatch — when to keep going, when to stop

After a skill writes its handoff, the next checkpoint often needs a **fresh agent** (e.g. charter §6 separates implementer from verifier). The fresh-agent rule is structural — it means "a different agent context than the one that just ran" — and a **subagent dispatched via the Agent tool satisfies it**, just as well as a brand-new human-initiated session.

**Do not bounce mechanical dispatch decisions back to the human.** The pause where the implementing agent says "want me to dispatch the verify subagent?" is friction with no upside — the user will say yes every time, and the answer was deterministic from the handoff.

## The rule

**Stop ONLY when:**

1. Something is **genuinely ambiguous** about what to do next (multiple plausible directions, no clear winner).
2. The charter or feature explicitly requires **human verification or acceptance** at this checkpoint (e.g. a `plan_status: pending-approval` gate; a high-risk migration the charter flags).
3. The active feature's effective `autonomy_level` is **`low`** — the lowest level is explicitly the "ask first" mode.

**Otherwise: DISPATCH** the next agent automatically via the Agent tool. Brief it with the feature slug, the relevant handoff, and the next-checkpoint instructions.

**Offer the coordinated path at every checkpoint.** A standalone skill finishing CP1.5–CP7 on a non-express feature always names `/engineer.run <slug>` as the alternative way to continue. It resumes from this checkpoint and drives the rest with only the front and back gates as stops (`coordinator.md`). Put the offer where the skill already talks to the human. At a stop or a `low` confirm, it is the second option of the choice point. At `medium`, it goes in the one-line dispatch announcement ("dispatching CP4 plan, or `/engineer.run <slug>` to coordinate the rest"). At `high`, it goes in the reported outcome. In the handoff, `recommended_next` names the next skill and adds "or /engineer.run <slug>". The offer never adds a stop of its own. A `coordinated: true` node skips it, since it is already coordinated.

## Coordinated nodes — `coordinated: true` in the brief

Under `/engineer.run` a coordinator owns the graph (`coordinator.md`). Any skill
whose brief says `coordinated: true` changes exactly three things, and nothing
else about its workflow:

1. **No auto-dispatch.** Write the handoff, then return its path. Skip this
   file's dispatch rule entirely: the coordinator dispatches the next node.
2. **No human stops.** Do not present a gate or ask the human anything. Where
   the skill would ask, take the coordinated default from the table below, or
   return `DECISION` followed by the question and wait. The coordinator either
   holds the question for the next gate or, when per-checkpoint gates apply
   (`autonomy_level: low` or no `gate_profile`), asks right away and continues
   you with the answer.
3. **Yield instead of spawning.** A subagent cannot spawn its own subagents. At a
   step that dispatches (a review panel, refine lenses, a gauntlet critic,
   formal checks), stop and return `YIELD` followed by the briefs you would have
   sent, built from the template below. Then wait. The coordinator runs them and
   continues you with their replies. Count yielded loop rounds against the cap in
   your brief.

Also write the `agent_id` the brief assigns into your handoff, exactly as given.
The infra-ensure rule below still applies to you: it is part of running your
work, not of dispatching.

Coordinated defaults where a skill would normally ask:

| Skill | Standalone, it asks… | Coordinated, instead… |
|---|---|---|
| `discover-acs` | the four-pass interview; confirm each step-3b checklist item | drafts from feature.md, the code and the checklist; each unconfirmed item becomes an **open question** in the handoff, answered at the front gate |
| `plan` | confirm the architecture before drafting the rest | drafts the full plan; the architecture goes to the front gate with the bundle. At per-checkpoint gates it returns `DECISION` with the architecture |
| `engineer:atdd-team` | runs Phases 1–6 and asks about the next feature | runs **Phase 4 only** (implement + gauntlet), because CP3 and CP6–8 are separate nodes. No "next feature" question |
| `refine` | the human picks which proposals to apply | applies charter-compliant **internal-only** proposals. Consumer-facing breaking changes go into the handoff as open decisions for the back gate |
| `harden` | below `high`, the refinement-advisor's pick is offered | uses the advisor's pick and records it; the back gate shows it |

Without `coordinated: true` (the skill invoked directly), nothing here applies
and the skill behaves as it always has.

## Autonomy decision table

| Effective `autonomy_level` | Default dispatch behavior |
|---|---|
| `low` | Confirm with the user before dispatching ("ready to spawn the verify subagent?"). One-line confirm, then go. |
| `medium` | Auto-dispatch. Surface the dispatch in a single line ("dispatching verify subagent for `<feature>`"); no question. |
| `high` | Auto-dispatch silently. Report only the subagent's outcome. |

Effective autonomy = `dae_resolve.effective_autonomy(feature_or_fix, manifest, changed_paths)`: the feature's `autonomy_level` (a fix record starts at `manifest.autonomy.default_level`), capped by `manifest.autonomy.path_overrides` for the changed paths; a missing level is `low`; a `critical` or `blocks_user: true` fix is `low`. Agents get it from `${DAE_CORE}/scripts/dae_resolve.py --autonomy <feature_dir | fix.md>` (prints `{level, reasons}`); gates call the function. Nobody reads the raw `autonomy_level` (a test enforces this).

## External-write gate — some actions are never auto

`autonomy_level` governs *dispatching the next checkpoint*. It does NOT authorize
**outward-facing or self-modifying writes**. These require **explicit human
authorization every time, regardless of autonomy** — even at `high`:

- merging a PR, or posting a PR/issue comment;
- self-modifying agent config (`.claude/settings.json`, hooks, this manifest);
- any write to a live external system (prod, tracker rows a human owns, deploys).

At `high` autonomy a vague prompt ("pick up where we left off", "merged") must
**not** be read as consent to any of the above. Do the local pipeline work
automatically; for an external/self write, ask first with the specific action
named. (This is why the auto-mode safety classifier kept blocking these — the
skill should ask proactively instead of relying on the net.)

Where the engineer mods load, a hook nets one of these, `gh pr merge`: it puts
the call to the person as a permission prompt (no rule or classifier settles it)
and denies without a yes or with nobody to ask. Ask anyway; the hook is the
net, not the plan.

Pushing (to main, or by force) and opening a PR need no ask: branch protection
guards `main`, and a PR is cheap to close.

**The one carve-out — `verify: auto` merge.** A feature whose
`gate_profile.verify` is `auto` may **auto-merge its own PR without asking** —
but only when `${DAE_CORE}/scripts/dae_mergeready.py <feature-dir>`
returns `ready: true` (fail-closed) and no guardrail forces human (opt-in,
`autonomy_level` not `low`, no uncovered qualitative surface, no charter-flagged
path, default `validation_method` — see `${DAE_CORE}/references/gate-profile.md`).
That includes compaction: `dae_compact.py <feature-dir>` is the last commit
before merge (`dae_ship.py` runs it; run it again if a later round wrote new
handoffs), pushed, or the bar is red. Run it before a human merge too.
It posts the readiness bar as the PR comment. This is the **sole** exception to
"merging a PR always asks"; every other item above — comments, self-modifying
config, deploys, other external writes — still always asks, even under `verify: auto`.

## Channel — cloud-first, local fallback

The autonomy table decides *whether* to dispatch. This decides *where*. Once a DISPATCH decision is made, prefer a **cloud agent** and fall back to a **local subagent** only when the environment requires it.

1. Run `${DAE_CORE}/scripts/dae_delegable.py <feature-dir>` → `{channel, cloud_blockers}`.
2. **`channel: cloud`** and the project is remote-ready (`manifest.remote.ready: true`) → dispatch to the cloud: call the **Agent tool with `isolation: "remote"`** (fresh clone, runs in the background, opens a `claude/*` PR; its result returns to this pipeline). Use the same brief template below.
   - If `isolation: "remote"` is unavailable in this environment **and** the feature is `assignee: cloud` with a routine configured, fire the routine instead via the **`RemoteTrigger` `run` action** (fire-and-forget; the human reviews in claude.ai/code). Otherwise fall back to local.
3. **`channel: local`** (any blocker), or `manifest.remote.ready` is false/unset → dispatch a **local** subagent via the Agent tool (default isolation). The `cloud_blockers` list says why; surface it in one line at `medium`/`high`.

`assignee: cloud` is a *request*, not an override — a hard blocker (stdio MCP, unpushed branch, local infra) still routes local. `dae_delegable.py` is the source of truth; never hand-wave past a blocker.

When a cloud dispatch opens a PR, record `cloud_session_url` and the PR link in the feature's handoff so `progress-log` projects them and `next` can show the feature as **DISPATCHED — awaiting cloud PR**.

## Special case — the next agent needs infrastructure (emulators, drivers, services)

If the next checkpoint's work needs running infrastructure, **do not** write a "start this manually" command and stop. Instead:

1. Read `manifest.yml`'s `infra:` section.
2. Call `${DAE_CORE}/scripts/dae_infra.py ensure <name> [<name> …]` for each dependency.
3. If `ensure` returns success → proceed with the dispatch.
4. If `ensure` returns a `start-failed` failure → surface the structured diagnosis to the user (`diagnosis`, `detail`, `suggested_fix`) and stop. This is one of the legitimate stop reasons.
5. If the required infra is not declared in `manifest.yml` → stop with: "declare `<name>` in manifest.yml `infra:` section per the DAE infra schema, or pre-start the service." Do NOT fall back to grep-the-README reasoning; the declaration discipline is the contract.

The old escape "I can't access live emulators / prod creds / hardware" is now narrowly: the script tried, the script failed, here's exactly what failed and how to fix it.

## Fork safety

When dispatching via the Agent tool, a **fork** (context-inheriting subagent) is
NOT a safe vehicle for browser or iterative-capture work (screenshots, Playwright
drives, anything that re-runs on its own output): a fork re-wakes on every
detached-child completion and can self-perpetuate (a capture fork once looped
~300k tokens and clobbered committed screenshots). Route such work to a **plain
subagent (default isolation)** or a **workflow**, and never launch detached/
background Bash runs inside a fork. See `${DAE_CORE}/references/parallelism.md` (Fork safety).

## Subagent brief template

When you do dispatch via the Agent tool, use this shape:

```
description: <Checkpoint N for <feature-slug>>
subagent_type: <a DAE role agent when one fits — engineer:reviewer,
        engineer:verifier, … (see host-capabilities.md, "role agents") — else
        omit for a general-purpose agent>
model: <economy | inherit | frontier — a class, not a product name;
        resolve against the Agent tool's live `model` enum at dispatch time.
        See references/model-classes.md>
prompt:
  You are running Checkpoint <N> for feature <slug> in a DAE methodology project.

  Context:
  - Working dir: <abs path>
  - Branch: <branch>
  - Previous checkpoint's handoff: <path to handoff .md>
  - Feature artifacts: features/<slug>/{feature.md, acs.md, spec.md, plan.md, progress.md}

  Your job: <one-paragraph charge from the next-checkpoint's skill description>.

  Constraints:
  - You are the fresh agent the charter §6 calls for; do NOT relax independence.
  - Honour the effective autonomy_level: <low|medium|high>.
  - Code lookup: <LSP is available — use it for find-references / definitions / call-hierarchy | LSP is unavailable — fall back to grep + Read>. See references/code-lookup.md.

  Report on completion: <what the parent skill expects back>.
  <the reporting contract — see below>
```

The brief is **self-contained** — the subagent doesn't see the parent skill's conversation.

**`model:`** carries a **class**, never a product name — model names are retired
and replaced, and one pinned into a skill becomes a silent bug the day it is
deprecated. Defaults to `inherit` (omit the field). Use `economy` when the
charge is mechanical (a fixed rubric, a schema check, codegen from an IR, a
script wrapper) and `frontier` for a bounded one-shot judgment call. Resolve the
class to an actual model by reading the Agent tool's own `model` enum at dispatch
time — that list is current by construction. Decide the class per dispatch from
the actual charge; never hardcode either a class or a model into a skill. Full
rules: `${DAE_CORE}/references/model-classes.md`.

## The reporting contract — every dispatch, no exceptions

A dispatched agent's plain text is a **return value**, not a message to a human,
and depending on the channel it may be invisible outside its own session. Agents
have gone idle with completed findings stranded. Close the brief with the
delivery instruction spelled out:

    Your final text is the return value, not a message to a human. It is not
    visible to the parent session unless you deliver it through the channel
    named here: <SendMessage to "<parent-id>" | your final text (Agent-tool
    subagent)>. Deliver before you finish, even if brief or partial. Keep it
    under ~1,500 tokens: findings and verdicts, not narration. If you wrote a
    handoff or report file, put the detail there and return its path. If you did
    not actually do the work described, say so plainly rather than
    reconstructing something plausible — downstream artifacts will be edited
    based on what you report.

The size cap follows Anthropic's context-engineering guidance: a subagent hands
back a condensed summary (typically 1,000–2,000 tokens), and the detail lives in
a file. Without the cap, one fan-out of reviewers can fill the orchestrator's
context with transcripts.

The last sentence matters as much as the first: a plausible reconstruction from
an agent that never ran the investigation is worse than an empty report, because
it is acted on.

## What this rule replaces

Previously, every implementing skill ended with a passive handoff and the human had to manually invoke the next checkpoint. That bounced ten mechanical decisions per feature back to the human. The rule above keeps the human in the loop for the decisions that matter (ambiguity, charter-required acceptance, low autonomy) and removes them from the ones that don't.

## References

- `${DAE_CORE}/scripts/dae_infra.py` — probe + auto-start + teardown of declared infra
