# Gate profile — human at the ends, agents in the middle

Where the human's **judgment** is required across a feature's pipeline, and how
that depth is **dialed by feature size**. The complaint this fixes: *"I'm asked
to decide things in the middle when I only need to decide at the start (specs +
architecture) and at verification."*

The direction: [Direction — Human at the Ends & the Control Surface](https://app.notion.com/p/3c35ecdee0e2814f9f4bcdd21c7f206d).

## Two gates, autonomous middle

A feature has **two** human decision gates, not one-per-checkpoint:

| Gate | Where | What the human owns |
|---|---|---|
| **Front** | after CP4 (plan) | ACs + spec + architecture, reviewed **together, once** |
| — middle — | CP5–6 (build / refine) | **nothing**: deterministic gates + the gauntlet loop; the human *watches*, does not approve round-to-round |
| **Back** | verify + harden (CP7/CP8) | did it actually work, and would the tests catch it breaking. CP8's check choice follows effective autonomy: at `high` the refinement-advisor decides alone |

The middle is already autonomous at `medium`/`high` autonomy (see
`handoff-dispatch.md`). This reference adds the **front-bundling**: today CP2
(AC approval) and CP4 (architecture confirmation) are **two** separate human
stops with CP3 between them. Under a bundled profile the agent drafts the whole
front — ACs → specs → architecture → plan — **without stopping**, then presents
`acs.md` + `spec.md` + `plan.md` as **one** approval before CP5.

**Architecture stays a human decision** — bundling changes *when* it's approved
(with the rest, once), never *who* decides it.

## The profile

Two dials, carried on `feature.md` as `gate_profile: { front, verify }`:

- **`front`** — `auto` (no front gate; agent runs CP2→CP4 and dispatches CP5) ·
  `bundled` (one human approval of ACs+spec+plan before CP5).
- **`verify`** — `human` · `auto`. `human` (the default): a human validates at
  the back gate; feeds `validation_method` and `plan`'s Test strategy. It never
  lowers the objective gates: acceptance + CRAP always run, and CP8's mutation
  and formal checks run wherever the refinement-advisor recommends them, with a
  recorded reason whenever one is skipped. `auto`: **no human back gate — merge
  when the deterministic merge-readiness bar is green, else fall back to
  human.** See "verify: auto" below; it is never a size default.

The profile is read in one place, `dae_resolve.gate_profile(feature_dir)` →
`{size, front, verify, lane, warnings}` (`lane`: `full` · `express`). It accepts block or
flow YAML and fails closed: unreadable input is lane `full`, verify `human`.
`dae_ontology` errors on an unknown value or key.

**Migrating:** `light`, `standard` and `heavy` were retired (nothing read them).
They read as `human` with an ontology warning for one release. Rewrite a project once (frontmatter only; body prose is left alone):

```
python3 ${DAE_CORE}/scripts/dae_resolve.py --migrate-verify features/*/
```

## Size sets the default

`size` (S/M/L/XL, from `feature-init`) picks the default profile — small
features earn trust cheaply; large features earn their upfront spec and lean on
the automated gates. `verify` is `human` at every size:

| `size` | `front` | `verify` | reading |
|---|---|---|---|
| **XS** | `auto` | `human` | the express lane — one pass, no chain, code-first (below) |
| **S** | `auto` | `human` | barely spec it, but look hard at the result |
| **M** | `bundled` | `human` | one front approval |
| **L** | `bundled` | `human` | real front spec+arch |
| **XL** | `bundled` | `human` | invest upfront; the gauntlet + tests carry the middle |

**XS is the express lane** (`gate_profile.lane: express`): one born-die agent
runs intake→implement→verify in a single context, no per-checkpoint handoff
chain, no `acs.md`/`spec.md`/`plan.md` — the acceptance test is the spec, docs
capped below code. Same tracker row + deterministic gates as any feature. It is
the small end of this dial and the weight a converged prototype lands at
`in-place` (`references/two-paths.md`). Full contract, guardrails, and the
one-way escalation ratchet: `${DAE_CORE}/references/express-lane.md`.

Defaults only — a feature may carry an explicit `gate_profile:` that overrides
the size default (e.g. a small but risky payment change → `front: bundled`).

## Composition with `autonomy_level` — the precedence rule

Two axes serving two masters:

- **`autonomy_level`** = *mechanical consent*, **capped by the charter** (a
  payment/auth path pins it `low`). Whether to ask before spawning the next
  agent. See `handoff-dispatch.md`.
- **`gate_profile`** = *decision depth*, dialed by **size/effort**. Which
  judgment stops the human owns.

They meet at one place, and **the safety axis wins**:

> **`autonomy_level: low` suppresses `gate_profile.front` — fall back to
> per-checkpoint decision gates** (review ACs at CP2, architecture at CP4,
> confirm each dispatch). `low` means "I'm reviewing everything anyway," so the
> front dial is moot by design. `front: auto`/`bundled` apply **only at
> `medium`/`high`**.

This turns the collision into the correct behavior: a *small* feature that
touches a charter-flagged path is size-small (→ `front: auto`) yet autonomy-
capped to `low` → it gets **full per-checkpoint review**, not `auto`. Effort
never overrides safety.

The `verify` dial is unaffected by autonomy — it is who owns the back gate, not
dispatch. But **`verify: auto` still yields to `low`**: a `low` feature is never
auto-merged (see below). And neither dial ever bypasses the **external-write
gate** (`handoff-dispatch.md`): outward/self-modifying writes always ask, except
the one narrow `verify: auto` merge carve-out defined next.

## `verify: auto` — auto-merge when the bar is green

The deterministic extension of the back gate: exactly what the gauntlet did at
CP5 (a bar-with-a-critic replacing a human-with-an-opinion), now at the merge. A
feature carrying `verify: auto` may **auto-merge its PR** — the one carve-out to
the "PR merge is always human" rule — **iff** `scripts/dae_mergeready.py` reports
`ready: true`. It aggregates the existing signals (all `exit_criteria` met
through the final gate, `dae_ontology` clean, `dae_arch` clean, the gauntlet
cleared if a bar was declared, the feature compacted and committed at the PR
head, CI green) and is **fail-closed**: any signal it
cannot affirmatively confirm is a blocker → human.

**Guardrails — these force human even on an all-green bar:**

- **Opt-in, default `human`.** `verify: auto` is a deliberate per-project trust
  decision; it is **never** a size default (the size table is `human` throughout).
- **`autonomy_level: low`** (incl. charter-capped) → human. Safety wins here too.
- A **qualitative surface with no cleared gauntlet bar** → human. You cannot
  auto-merge "does it feel right" without a bar. `feature.md` marks the surface
  with `qualitative_surface: true`; `dae_mergeready` then needs a declared bar
  that ended `stopped_by: clear`.
- A **charter-flagged / high-blast-radius path** (payments, auth, data
  migration, merge-triggers-prod-deploy) → human. `dae_mergeready` blocks on
  `charter_flagged` in `feature.md`, any value but `false`.
- A **non-default `validation_method`** (canary, manual smoke, timed soak) is
  inherently human/time-based → human.
- Optional **trust-ramp**: the first *K* merges on a project stay human before
  `auto` engages (Bob's spot-checks). Set `trust_ramp: K` in the manifest (a
  non-negative integer, default 0); `dae_mergeready` asks `gh` for merged PRs and
  blocks until there are at least *K* (no `gh`, no answer: blocked).

When it does auto-merge, it posts the readiness bar as the PR comment for the
audit trail, and the human can always revert after the fact. GitHub branch
protection requiring a review is a fine belt-and-suspenders backstop.

## Backward compatibility

**A feature with no `gate_profile:` keeps today's behavior** — CP2 stops for AC
approval and CP4 iterates architecture with the human, per-checkpoint. The
profile is opt-in via `size` (new features get it from `feature-init`) or an
explicit field; absence is not `auto`, it is "unchanged".

## Who reads it

- `feature-init` — derives the default from `size`, writes `gate_profile:`.
- `discover-acs` (CP2) — under `bundled`/`auto` **at `medium`/`high`**, drafts
  ACs and continues without a standalone approval stop; at `low`, per-checkpoint.
- `atdd` (CP3) — already has no human gate; unchanged.
- `plan` (CP4) — under `bundled` **at `medium`/`high`**, drafts the full plan
  without the mid-way architecture-confirm stop, then presents the **front
  bundle** (acs+spec+plan) for one approval; under `auto`, dispatches CP5
  directly; at `low`, per-checkpoint. Test strategy follows `verify`.
- the merge point (post-CP7 verification) — the back gate follows
  `verify`; under `verify: auto` it consults `dae_mergeready.py` and may
  auto-merge on a green bar (guardrails above), else hands to the human.

## References

- `${DAE_CORE}/references/handoff-dispatch.md` — autonomy + dispatch (the safety dial) + the `verify: auto` merge carve-out
- `${DAE_CORE}/references/gauntlet.md` — what makes the autonomous middle safe (the bar)
- `${DAE_CORE}/references/review-panel.md` — agent-vs-agent gates at CP2/CP4 (not human gates)
- `${DAE_CORE}/scripts/dae_mergeready.py` — the merge-readiness aggregator behind `verify: auto`
