# Portability audit: which engineer parts work per harness

Input to the multi-harness distribution epic (every packaging task is blocked on this).
Scope: what in `engineer/` ports, what needs an adapter, what is Claude-only.
Harness-format claims come from the tracker items and are **not yet verified against current vendor docs**; each packaging task must verify its own.

`host-capabilities.md` (in `engineer/skills/dae-core/references/`) already defines the capability seam and the degraded mode for most gaps below. This audit maps the *files* onto it.

## Matrix

| Component | Count | Verdict | Why |
|---|---|---|---|
| Skills (`SKILL.md`) | 30 | **Portable** | Plain markdown, frontmatter is `name` + `description` (+ `metadata` on `dae-core`). See findings F1-F4 for what still needs fixing. |
| `dae_*.py`, `compute_crap.py`, `tlc.sh` | ~30 | **Portable** | Stdlib-only Python 3 and shell. Need `python3` on the host. Live inside skills, so they travel with them. |
| `dae-core` references | ~20 | **Portable** | Prose. Name Claude tools (Agent, TodoWrite, ...) as *current bindings*; the capability table is the contract. |
| Agents (`agents/*.md`) | 8 | **Needs adapter** | Claude frontmatter: `model: inherit`, `color`, `disallowedTools`, `maxTurns`. Body is portable prose. Tool limits and turn caps are lost where the host has no equivalent. |
| Commands (`commands/*.md`) | 3 | **Needs adapter** | `mutate`, `kill-mutants`, `spec-check`. Claude `arguments:` frontmatter. Gemini uses TOML. Cheapest fix: they already exist as skills (`engineer:mutate`, ...), so drop the command form outside Claude. |
| Shell hooks (`hooks.json` + 2 scripts) | 2 | **Needs adapter** | Claude event names and JSON stdout (`systemMessage`), `jq`, `CLAUDE_PROJECT_DIR`. Soft reminders only (specs/ exists, both test streams green). Other hosts' hook schemas differ. Safe to omit. |
| Mods (`hooks/register.tsx`, `dae.ts`) | 2 | **Claude-only** | Function-hook runtime: `$.ui`, `$.tool.register`, `agent.spawn` guards. No equivalent elsewhere. |
| `cost_ledger` MCP tool | 1 | **Claude-only** | Registered at runtime by the mod; there is no MCP server to ship via `mcp.json`. Coordinator already falls back when it is not listed. |
| `plugin.json` extras | 3 keys | **Claude-only** | `decarchy.lifecycles`, `userConfig`, `types`. Generators must strip them. |

## Degraded-mode story per harness

Tiers, not harnesses, because the answer follows what the host offers.

| Tier | Hosts (per tracker) | What works | What degrades |
|---|---|---|---|
| **Skills-only** | anything via `npx skills`: Windsurf, Kiro, Amp, Cline, Droid, Antigravity | Whole pipeline as prose + scripts. `${DAE_CORE}` falls back to `../dae-core`. | Role agents become general agents with the role body pasted (prose-enforced). No mods: guards are the skills' own steps, progress sync is dispatched by the coordinator. |
| **Skills + agents + manifests** | Codex, Gemini CLI, Cursor, Copilot/VS Code, OpenCode | Above, plus role agents via the host's agent format (adapter), plus a marketplace listing. | Per-host: agent tool limits, commands, hooks. Decide per host in its packaging task. |
| **Full** | Claude Code | Everything, including mods, band, cost ledger, deny guards. | n/a |

Guardrail loss is the main product risk off Claude: the mods *enforce* (frontier-model-on-loop deny, handoff validation); elsewhere those are doc-only. The README should say so plainly (listing-readiness task).

## Findings

**F1. Frontmatter is spec-clean.** All 30 skills: `name` equals folder name; descriptions 164-528 chars (1-1024 allowed; folded `>-` descriptions on `atdd-workflow`, `atdd-team`, `atdd-mutate` measure 393-465). Only extra key is `metadata.internal: "false"` on `dae-core` (string map, valid). No fix needed. Note: checked with a regex, not the official validator; run `skills-ref validate` in the compliance task.

**F2. `atdd` vs `atdd-workflow`: no name clash, but a trigger clash.** Distinct names and folders. `atdd` is a thin CP3 bridge that calls `atdd-workflow`; both descriptions fire on "write specs" / "/atdd". On hosts that match skills by description, the model may pick either. Fix: narrow `atdd-workflow`'s triggers (drop `/atdd`, "write specs") or fold the bridge into one skill. `atdd`'s description also still says "the atdd plugin's workflow", a plugin that was merged in 0.41.0.

**F3. Skill names are generic and un-namespaced off Claude.** On Claude they are `engineer:plan`, `engineer:next`, ... On `npx skills` / Codex / Cursor they are flat: `plan`, `next`, `fix`, `run`, `discuss`, `refine`, `express`, `lean`, `harden`, `prototype`, `clarify`. High collision odds with a user's other skills or the host's own, and skill bodies cross-reference `engineer:atdd-workflow` and `/engineer.x`, which do not resolve off Claude. Needs a decision: prefix on non-Claude builds, or accept the collision. (Generated at package time, so it costs nothing in the source tree.)

**F4. Skills reach outside their own folder.** `npx skills add` copies skill directories only. These references break there:
- `${CLAUDE_PLUGIN_ROOT}/agents/reviewer.md` (a skill reads an agent file)
- `${CLAUDE_PLUGIN_ROOT}/examples/session-start-reorient.md` and `pre-compact-session-summary.md`
- `${CLAUDE_PLUGIN_ROOT}/skills/tlaplus/scripts/tlc.sh` (2 hits, only breaks if `skills/` is renamed on install; `../` form would be safer)
- 29 skills use `${CLAUDE_PLUGIN_ROOT}/skills/dae-core`, but all have the `../dae-core` fallback in the preamble, so these are fine.

Fix by moving agent bodies and examples under a skill's `references/` (single copy, agents symlink or generate from it), so a skills-only install is self-contained.

**F5. Drift is already present in the tree.** Marketplace `metadata.version` 1.25.0 vs plugin 0.41.0. README says "25 skills, 8 role agents" in one place, "6 role agents" in another; actual is 30 skills, 8 agents. Both are the single-source-of-truth task's job: generate counts and versions, don't hand-edit them.

**F6. Marketplace description names only Claude Code** ("an agentic SDLC for Claude Code (and any harness via npx skills)"). Fine for the Claude directory; generated per-harness descriptions should differ.

## Decisions needed before packaging

1. **Commands off Claude:** drop (skills cover them) or convert? Recommend drop.
2. **Name collisions (F3):** prefix on non-Claude builds? Recommend yes, via the generator.
3. **Hooks/agents per Tier-2 host:** port or skills-only? Recommend skills-only first for all Tier-2 hosts, add agents where the host format is a trivial copy (Copilot `*.agent.md`, OpenCode), skip shell hooks everywhere (soft reminders).
4. **F4 restructure** lands before any packaging task (it changes what the generator copies).

## Unblocks

2866 skills compliance (needs F2, F4) · 2870 SSoT + CI (needs F3, F5) · 2861 Codex · 2863 Gemini · 2864 Cursor · 2865 Copilot · 2867 OpenCode · 2860 Claude directory.

## Status

F2, F4, F5 (version + marketplace) fixed in the same PR: examples moved into `session-summary/references` and `reorient/references`, `refine` and `tlaplus` no longer reach outside their folder, `atdd-workflow` triggers narrowed, and `scripts/sync_manifests.py` now generates `.claude-plugin/marketplace.json` from `plugin.json` (CI: `--check`, `--tag`). Still open: F3 name prefixing (generator target for the harness tasks), README skill/agent counts.

## Copilot / VS Code / Copilot CLI (task 2865)

Verified against current docs (VS Code agent-plugin reference, GitHub Copilot CLI plugin docs): no new manifest needed.
- VS Code auto-detects plugin format; Claude format = `.claude-plugin/plugin.json`. Copilot CLI marketplaces are read from `.github/plugin/marketplace.json` or `.claude-plugin/marketplace.json`. The existing generated `.claude-plugin/marketplace.json` already qualifies.
- Skills: `name` must equal folder name (already linted).
- Agents: Copilot documents `*.agent.md`; docs do not say Claude `agents/*.md` are read, and frontmatter (`model: inherit`, `disallowedTools`, `maxTurns`) has no documented mapping. Skipped (skills-only baseline). Untested.
- Commands and shell hooks: dropped, per the decisions above. Not tested in a live VS Code / Copilot CLI.
- Install: VS Code adds the repo via the `chat.plugins.marketplaces` setting; Copilot CLI via its marketplace-add command.

**F3 resolved:** `scripts/sync_manifests.py` generates `dist/engineer/` (skills renamed `engineer-<name>`, references rewritten, `dae-core` unchanged). Codex, Cursor and Gemini (via the root `skills` symlink) point at it; Claude Code and Copilot's Claude-layout read keep `engineer/skills`. `npx skills` finds both trees from the repo root, so its install URL targets `dist/engineer`. Limits: `.py`/`.sh` strings and the dropped commands are not rewritten.
