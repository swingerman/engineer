#!/usr/bin/env python3
"""Generate every distribution manifest from engineer/.claude-plugin/plugin.json.

plugin.json is the only hand-edited manifest; the version lives there alone.
  sync_manifests.py          write generated manifests
  sync_manifests.py --check  fail if any differs, or a skill breaks the agentskills.io rules
  sync_manifests.py --tag vX fail unless the release tag equals the plugin version
New harness = one function added to TARGETS (its packaging task).
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "engineer/.claude-plugin/plugin.json"

# Marketplace-only listing data; everything else is derived from plugin.json.
CATEGORY = "development-workflows"
TAGS = ["methodology", "ai-development", "engineering-workflow", "spec-driven-design"]


def claude_marketplace(p):
    entry = {
        "name": p["name"], "source": "./engineer", "description": p["description"],
        "version": p["version"], "author": p["author"],
        "homepage": p["repository"], "repository": p["repository"],
        "license": p["license"], "keywords": p["keywords"],
        "category": CATEGORY, "tags": TAGS,
    }
    return {
        "name": p["name"],
        "owner": {"name": p["author"]["name"], "email": ""},
        "metadata": {"description": p["description"], "version": p["version"]},
        "plugins": [entry],
    }


def codex_plugin(p):
    """Skills-only: no hooks, mods, commands, agents; Claude-only keys dropped."""
    keep = ("name", "version", "description", "author", "repository", "license", "keywords")
    return {**{k: p[k] for k in keep}, "homepage": p["repository"], "skills": "./skills/"}


def codex_marketplace(p):
    return {
        "name": p["name"],
        "interface": {"displayName": p["name"]},
        "plugins": [{
            "name": p["name"],
            "source": {"source": "local", "path": "./engineer"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Coding",
        }],
    }


def cursor_plugin(p):
    # Skills only: Cursor agent frontmatter has no tool limits; commands and shell hooks are dropped.
    keep = ("name", "version", "description", "author", "repository", "license", "keywords")
    return {**{k: p[k] for k in keep}, "displayName": "Engineer", "homepage": p["repository"],
            "skills": "./skills/"}


def cursor_marketplace(p):
    return {
        "name": p["name"], "owner": {"name": p["author"]["name"]},
        "metadata": {"description": p["description"], "version": p["version"]},
        "plugins": [{"name": p["name"], "source": "engineer", "description": p["description"]}],
    }


def gemini_extension(p):
    # Skills-only: Gemini reads ./skills (a symlink to engineer/skills). Claude-only keys are not copied.
    return {"name": p["name"], "version": p["version"], "description": p["description"]}


TARGETS = {
    ".claude-plugin/marketplace.json": claude_marketplace,
    "engineer/.codex-plugin/plugin.json": codex_plugin,
    ".agents/plugins/marketplace.json": codex_marketplace,
    "engineer/.cursor-plugin/plugin.json": cursor_plugin,
    ".cursor-plugin/marketplace.json": cursor_marketplace,
    "gemini-extension.json": gemini_extension,
}


def skill_errors():
    errs = []
    for f in sorted((ROOT / "engineer/skills").glob("*/SKILL.md")):
        fm = re.match(r"---\n(.*?)\n---", f.read_text(), re.S)
        if not fm:
            errs.append(f"{f.parent.name}: no frontmatter"); continue
        name = re.search(r"^name:\s*(\S+)\s*$", fm[1], re.M)
        desc = re.search(r"^description:\s*(.*(?:\n[ \t]+.*)*)", fm[1], re.M)
        d = " ".join(desc[1].replace(">-", "").split()) if desc else ""
        if not name or name[1] != f.parent.name:
            errs.append(f"{f.parent.name}: name must equal folder")
        if not 1 <= len(d) <= 1024:
            errs.append(f"{f.parent.name}: description length {len(d)} not in 1..1024")
    # A skills-only install copies skill folders alone: no path may assume the repo or plugin layout.
    for f in sorted((ROOT / "engineer/skills").rglob("*.md")):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if re.search(r"engineer/(skills|agents|hooks|commands|examples)/|CLAUDE_PLUGIN_ROOT\}/(?!skills/dae-core)", line) \
                    and f.name != "host-capabilities.md":
                errs.append(f"{f.relative_to(ROOT)}:{n}: path outside the skill folder")
    return errs


def main(argv):
    p = json.loads(PLUGIN.read_text())
    if "--tag" in argv:
        tag = argv[argv.index("--tag") + 1].removeprefix("v")
        if tag != p["version"]:
            sys.exit(f"tag {tag} != plugin version {p['version']}")
    check = "--check" in argv
    bad = skill_errors() if check else []
    for rel, gen in TARGETS.items():
        out = json.dumps(gen(p), indent=2, ensure_ascii=False) + "\n"
        path = ROOT / rel
        if check:
            if not path.exists() or path.read_text() != out:
                bad.append(f"{rel} is stale: run scripts/sync_manifests.py")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(out)
    if bad:
        sys.exit("\n".join(bad))


if __name__ == "__main__":
    main(sys.argv[1:])
