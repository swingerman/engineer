# Real-install test checklist

Run these before submitting to any directory (tasks 2860, 2862, 2864, 2869). Each harness's manifest was written from its docs and has **not** been installed in the real host. Record the result in the table at the bottom.

Use a scratch git repo (`mkdir t && cd t && git init`). Python 3 must be on PATH.

## Same checks for every harness

| # | Check | Pass if |
|---|---|---|
| A | Skills listed | `onboard`, `plan`, `next`, `dae-core`, `atdd-workflow` all appear in the host's skill list |
| B | Count | 30 skills, none skipped (VS Code skips silently on a name/folder mismatch) |
| C | Invoke | Ask the agent "run /engineer.next" or type the host's skill command for `next`: it loads the skill and runs `dae_resolve.py` without a path error |
| D | Names | Non-Claude builds are prefixed (`engineer-plan`). Check the command works as `/engineer-plan` (or `$engineer-plan`) and that the skill's cross-references name real skills |
| E | `${DAE_CORE}` | In the skill's output the dae-core directory resolved (the `../dae-core` fallback), not `${CLAUDE_PLUGIN_ROOT}` |
| F | Script | `python3 <dae-core>/scripts/dae_resolve.py .` prints "no manifest found... run onboard", not a traceback |

## Per harness

**Claude Code** (baseline, already works): `/plugin install engineer --marketplace swingerman/engineer`. Extra: the mods load (`/dae` pane opens), `claude plugin validate engineer` passes.

**Cursor**: copy or symlink `engineer/` to `~/.cursor/plugins/local/engineer`, restart. Extra: do skills show in Settings *and* as `/` commands in Agent chat? Does the headless `cursor-agent` CLI see them (forum reports it does not for plugin skills)? Does it also load `agents/`, `commands/`, `hooks/` by convention although the manifest lists only skills?

**Codex**: `codex plugin marketplace add swingerman/engineer`, then install `engineer` from the plugin UI. Extra: works in the CLI, or only in the ChatGPT desktop app (the docs point there)? Invoke with `$next` or `/skills`.

**Gemini CLI**: `gemini extensions install https://github.com/swingerman/engineer` (trust the folder when asked). Extra: the root `skills` symlink survives the install (`ls -l ~/.gemini/extensions/engineer/skills`). If it is a broken or flattened link, skills are missing: fall back to a real `skills/` copy or moving skills to the repo root. Also set the GitHub topic `gemini-cli-extension`.

**Copilot / VS Code**: add `swingerman/engineer` to `chat.plugins.marketplaces`, install `engineer`. Extra: do the `agents/*.md` files load as agents? If not, a generated `*.agent.md` target is needed.

**OpenCode** (via `npx skills add https://github.com/swingerman/engineer/tree/master/dist/engineer -a opencode`): confirm where it writes (`.agents/skills` or `.opencode/skills`) and that OpenCode lists them.

## Results

| Harness | Date | A | B | C | D | E | F | Notes |
|---|---|---|---|---|---|---|---|---|
| Claude Code | | | | | | | | |
| Cursor | | | | | | | | |
| Codex | | | | | | | | |
| Gemini CLI | | | | | | | | |
| Copilot / VS Code | | | | | | | | |
| OpenCode | | | | | | | | |
