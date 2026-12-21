#!/usr/bin/env python3
"""Generate every distribution manifest from engineer/.claude-plugin/plugin.json.

plugin.json is the only hand-edited manifest; the version lives there alone.
  sync_manifests.py          write generated manifests
  sync_manifests.py --check  fail if any differs, or a skill breaks the agentskills.io rules
  sync_manifests.py --tag vX fail unless the release tag equals the plugin version
  sync_manifests.py --zip F  also write the OpenAI plugin-portal ZIP to F
New harness = one function added to TARGETS (its packaging task).

Non-Claude hosts have no `engineer:` namespace, so bare skill names (`plan`, `next`, `fix`) would collide
with the user's own. They get dist/engineer/skills: the same skills renamed `engineer-<name>` with every
cross-reference rewritten. Claude Code keeps engineer/skills untouched.

The Claude directory accepts mods and other code that runs on the user's machine only from Verified
organizations, so dist/claude is the same skills, agents and commands with no hooks, no mods and no
lifecycle launcher. The full plugin (engineer/) stays available through this repo's own marketplace.
"""
import json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "engineer/.claude-plugin/plugin.json"

# Marketplace-only listing data; everything else is derived from plugin.json.
DIST = "dist/engineer"
SKILLS = ROOT / "engineer/skills"
KEEP = {"dae-core"}  # already distinctive, and the `../dae-core` fallback path stays valid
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
    return {**{k: p[k] for k in keep}, "homepage": p["repository"], "skills": "./skills/", "interface": {
        # Limits are OpenAI's public-submission limits: displayName and shortDescription <= 30 characters.
        "displayName": "Engineer (DAE)",
        "shortDescription": "Spec-driven agentic SDLC",
        "longDescription": (
            "Disciplined Agentic Engineering: an agentic SDLC as 30 skills, from idea to hardened PR. "
            "A checkpoint pipeline (acceptance criteria, spec, plan, implement, verify, harden), ATDD with "
            "mutation testing, and CRAP change-risk analysis, backed by stdlib-only Python guardrail scripts. "
            "Skills only on Codex: the Claude Code mods and role agents are not included. Needs python3."),
        "developerName": p["author"]["name"],
        "category": "Developer Tools",
        "capabilities": ["Plan features", "Write specs", "Run quality gates"],
        "websiteURL": p["repository"],
        "defaultPrompt": ["Onboard this project with engineer-onboard.", "What should I work on next? Use engineer-next."],
        "composerIcon": "./assets/composer-icon.png",
        "logo": "./assets/logo.png",
    }}


def openai_assets():
    """{path under ROOT: (bytes, mode)}: the icons the Codex manifest points at, copied from assets/icon/."""
    return {f"{DIST}/assets/{name}.png": ((ROOT / f"assets/icon/icon-{size}.png").read_bytes(), 0o644)
            for name, size in (("composer-icon", 256), ("logo", 512))}


def openai_zip(out):
    """The OpenAI plugin-portal upload: the Codex layout of dist/engineer, no other harness's manifests."""
    import zipfile
    base = ROOT / DIST
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(base.rglob("*")):
            rel = f.relative_to(base)
            if f.is_file() and rel.parts[0] != ".cursor-plugin" and not f.name.startswith("test_"):
                z.write(f, rel.as_posix())


def codex_marketplace(p):
    return {
        "name": p["name"],
        "interface": {"displayName": p["name"]},
        "plugins": [{
            "name": p["name"],
            "source": {"source": "local", "path": "./dist/engineer"},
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
        "plugins": [{"name": p["name"], "source": DIST, "description": p["description"]}],
    }


def gemini_extension(p):
    # Skills-only: Gemini reads ./skills (a symlink to engineer/skills). Claude-only keys are not copied.
    return {"name": p["name"], "version": p["version"], "description": p["description"]}


TARGETS = {
    ".claude-plugin/marketplace.json": claude_marketplace,
    f"{DIST}/.codex-plugin/plugin.json": codex_plugin,
    ".agents/plugins/marketplace.json": codex_marketplace,
    f"{DIST}/.cursor-plugin/plugin.json": cursor_plugin,
    ".cursor-plugin/marketplace.json": cursor_marketplace,
    "gemini-extension.json": gemini_extension,
}


def prefixed_tree():
    """{path under ROOT: (bytes, mode)} for dist/engineer/skills: renamed skills, references rewritten."""
    names = sorted((d.name for d in SKILLS.iterdir() if d.is_dir()), key=len, reverse=True)
    new = lambda n: n if n in KEEP else f"engineer-{n}"
    alt = "|".join(map(re.escape, names))
    tail = r"(?![\w-])"
    rules = [  # /engineer.plan, engineer:plan, ../plan/, skills/plan/, `name: plan`
        (re.compile(rf"/engineer\.({alt}){tail}"), lambda m: "/" + new(m[1])),
        (re.compile(rf"(?<![\w.-])engineer:({alt}){tail}"), lambda m: new(m[1])),
        (re.compile(rf"(\.\./|(?<![\w-])skills/)({alt})/"), lambda m: m[1] + new(m[2]) + "/"),
        (re.compile(rf"^name: ({alt})$", re.M), lambda m: "name: " + new(m[1])),
    ]
    out = {}
    for f in sorted(SKILLS.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(SKILLS)
        dest = f"{DIST}/skills/{new(rel.parts[0])}/{Path(*rel.parts[1:])}"
        data = f.read_bytes()
        if f.suffix == ".md":
            s = data.decode()
            for rx, fn in rules:
                s = rx.sub(fn, s)
            data = s.encode()
        out[dest] = (data, f.stat().st_mode & 0o777)
    return out


def claude_directory_tree(p):
    """{path under ROOT: (bytes, mode)} for dist/claude: engineer/ minus hooks, mods and the lifecycle launcher."""
    keep = ("name", "version", "description", "author", "repository", "license", "keywords")
    manifest = {**{k: p[k] for k in keep}, "homepage": p["repository"], "icon": "./.claude-plugin/icon.png"}
    out = {"dist/claude/.claude-plugin/plugin.json":
           ((json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode(), 0o644)}
    src = ROOT / "engineer"
    for sub in ("skills", "agents", "commands"):
        for f in sorted((src / sub).rglob("*")):
            if f.is_file():
                out[f"dist/claude/{f.relative_to(src)}"] = (f.read_bytes(), f.stat().st_mode & 0o777)
    icon = src / ".claude-plugin/icon.png"
    out["dist/claude/.claude-plugin/icon.png"] = (icon.read_bytes(), 0o644)
    return out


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
    tree = {**prefixed_tree(), **claude_directory_tree(p), **openai_assets()}
    roots = [ROOT / DIST / "skills", ROOT / DIST / "assets", ROOT / "dist/claude"]
    if check:
        have = {str(f.relative_to(ROOT)) for r in roots if r.exists() for f in r.rglob("*") if f.is_file()}
        bad += [f"{r} is stale: run scripts/sync_manifests.py" for r, b in tree.items()
                if r not in have or (ROOT / r).read_bytes() != b[0]]
        bad += [f"{r} should not exist: run scripts/sync_manifests.py" for r in sorted(have - tree.keys())]
    else:
        for r in roots:
            shutil.rmtree(r, ignore_errors=True)
        for r, (b, mode) in tree.items():
            (ROOT / r).parent.mkdir(parents=True, exist_ok=True)
            (ROOT / r).write_bytes(b)
            (ROOT / r).chmod(mode)
    if "--zip" in argv:
        openai_zip(argv[argv.index("--zip") + 1])
    if bad:
        sys.exit("\n".join(bad))


if __name__ == "__main__":
    main(sys.argv[1:])
