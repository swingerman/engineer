---
name: dae-core
description: Shared core of the DAE (Disciplined Agentic Engineering) kit — the dae_*.py guardrail scripts and the reference contracts every DAE skill reads. Not invoked directly; installed alongside the other DAE skills.
metadata:
  internal: "false"
---

# dae-core

Holds `scripts/` (stdlib-only Python 3 guardrails, `python3 scripts/dae_*.py`) and `references/` (the shared contracts). No workflow of its own.

**`${DAE_CORE}`** in other DAE skills means this directory:

- sibling of the invoking skill's folder (`npx skills add` layout, any harness): `../dae-core`
- Claude Code plugin: `${CLAUDE_PLUGIN_ROOT}/skills/dae-core`

Resolve it once per session, then reuse. Host differences: `references/host-capabilities.md`.
