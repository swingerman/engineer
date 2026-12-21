# DAE on OpenCode

Disciplined Agentic Engineering (DAE) runs on [OpenCode](https://opencode.ai) as 30 skills: the checkpoint pipeline, ATDD and CRAP, plus the `dae-core` guardrail scripts. OpenCode gets the skills only; the Claude Code mods, role agents and commands are not part of this build (the skills state those guards as prose rules).

Tested with OpenCode 1.18.18 (skills discovery via `opencode debug skill`). Needs `python3` on the PATH.

## Install

In your project:

```shell
npx skills add https://github.com/swingerman/engineer/tree/master/dist/engineer -a opencode --skill '*' -y
```

This copies the skills to `.agents/skills/`, one of the folders OpenCode scans (also `.opencode/skills/` and, with `-g`, `~/.agents/skills/`). Skills are named `engineer-<name>` (`engineer-plan`, `engineer-next`, ...) so they don't collide with your own; `dae-core` keeps its name.

Check that OpenCode sees them:

```shell
opencode debug skill | grep '"name": "engineer-'
```

## Start

Ask the agent to run `engineer-onboard` once per project (it writes `.engineer/manifest.yml` and the charter), then `engineer-next`. Each checkpoint runs a gate script from `dae-core`; a non-zero exit means stop.

## What differs from Claude Code

- No role agents: skills that dispatch `engineer:reviewer` and the like fall back to a general agent with the role brief, as `host-capabilities.md` describes.
- No mods: the deny guards (frontier model on a loop, uncapped loops, unconfirmed merges), the pipeline band and the cost ledger are Claude Code only. Without them the guards are the skills' own steps.
- Some script messages and the Claude-only commands (`mutate`, `kill-mutants`) still say `/engineer.<name>`; read those as `engineer-<name>`.

Problems: [open an issue](https://github.com/swingerman/engineer/issues).
