#!/usr/bin/env python3
"""dae_mutool.py — pick the mutation tool: a real framework by default, custom only by opt-in.

Order: manifest.mutation.tool (a framework name, or `custom`) > the framework
detected from project files > `custom` (language has no framework).
`custom` is built once into <root>/mutation-tool/ and committed; `build` is
true only while that directory is missing, so a run never rebuilds it.

The manifest value is the single source: every consumer runs `resolve`, and
`record` is the only writer (set once from `detect`; it never overwrites a value).

Usage:
  dae_mutool.py detect  <root>     prints the detected framework, or "custom"
  dae_mutool.py record  <root>     writes mutation.tool into .engineer/manifest.yml if unset
  dae_mutool.py resolve <root>     prints {"tool": ..., "build": bool} from the manifest
Exit codes: 0 ok, 3 usage error
"""
import json
import os
import sys

# project marker file -> framework (first match wins)
MARKERS = [
    ("package.json", "stryker"),
    ("pyproject.toml", "mutmut"), ("setup.py", "mutmut"), ("requirements.txt", "mutmut"),
    ("pom.xml", "pit"), ("build.gradle", "pit"), ("build.gradle.kts", "pit"),
    ("Cargo.toml", "cargo-mutants"),
    ("go.mod", "go-mutesting"),
]
FRAMEWORKS = {f for _, f in MARKERS}
MUTATION_TOOLS = FRAMEWORKS | {"custom"}
CUSTOM_DIR = "mutation-tool"


def detect(root):
    for marker, framework in MARKERS:
        if os.path.exists(os.path.join(root, marker)):
            return framework
    return "custom"


def _manifest_path(root):
    return os.path.join(root, ".engineer", "manifest.yml")


def _manifest(root):
    import dae_resolve  # lazy: dae_resolve imports this module
    try:
        with open(_manifest_path(root)) as f:
            return dae_resolve.read_manifest(f.read())
    except FileNotFoundError:
        return {}


def record(root):
    """Write detected tool under `mutation:` unless the manifest already sets one."""
    if _manifest(root).get("mutation", {}).get("tool"):
        return
    path = _manifest_path(root)
    try:
        with open(path) as f:
            lines = f.read().split("\n")
    except FileNotFoundError:
        raise SystemExit("%s not found -- run /engineer.onboard first" % path)
    line = "  tool: " + detect(root)
    for i, l in enumerate(lines):
        if l.rstrip() == "mutation:":
            lines.insert(i + 1, line)
            break
    else:
        lines += ["", "mutation:", line, ""]
    with open(path, "w") as f:
        f.write("\n".join(lines))


def resolve(root, manifest=None):
    manifest = _manifest(root) if manifest is None else manifest
    mutation = manifest.get("mutation")
    tool = mutation.get("tool") if isinstance(mutation, dict) else None
    tool = tool if tool in MUTATION_TOOLS else detect(root)
    build = tool == "custom" and not os.path.isdir(os.path.join(root, CUSTOM_DIR))
    return {"tool": tool, "build": build}


def main(argv):
    if len(argv) >= 3 and argv[1] == "detect":
        print(detect(argv[2]))
    elif len(argv) == 3 and argv[1] == "record":
        record(argv[2])
    elif len(argv) == 3 and argv[1] == "resolve":
        print(json.dumps(resolve(argv[2])))
    else:
        print(__doc__, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
