#!/usr/bin/env python3
"""dae_mutool.py — pick the mutation tool: a real framework by default, custom only by opt-in.

Order: manifest.mutation.tool (a framework name, or `custom`) > the framework
detected from project files > `custom` (language has no framework).
`custom` is built once into <root>/mutation-tool/ and committed; `build` is
true only while that directory is missing, so a run never rebuilds it.

Usage:
  dae_mutool.py detect  <root>                     prints the detected framework, or "custom"
  dae_mutool.py resolve <root> [manifest.json]     prints {"tool": ..., "build": bool}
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


def resolve(root, manifest=None):
    mutation = (manifest or {}).get("mutation")
    tool = mutation.get("tool") if isinstance(mutation, dict) else None
    tool = tool if tool in MUTATION_TOOLS else detect(root)
    build = tool == "custom" and not os.path.isdir(os.path.join(root, CUSTOM_DIR))
    return {"tool": tool, "build": build}


def main(argv):
    if len(argv) >= 3 and argv[1] == "detect":
        print(detect(argv[2]))
    elif len(argv) in (3, 4) and argv[1] == "resolve":
        manifest = json.load(open(argv[3])) if len(argv) == 4 else None
        print(json.dumps(resolve(argv[2], manifest)))
    else:
        print(__doc__, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
