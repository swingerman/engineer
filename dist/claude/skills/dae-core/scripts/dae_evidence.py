#!/usr/bin/env python3
"""dae_evidence.py — real-run evidence media goes into the PR; git keeps only hashes.

A file is PR media when it has a media extension or is larger than manifest
`evidence.max_inline_kb` (default 200). Small text logs stay in the tree until
compaction.

  ignore  appends the media patterns to the methodology root's .gitignore, so
          media cannot be committed. Run it before capturing evidence.
  upload  posts one comment on the current branch's PR. Images and videos are
          attached with `gh pr comment --attach` (gh >= 2.99): they render inline
          and download from their link. GitHub accepts no other file type
          there, so an oversized text file becomes an asset of the
          `dae-evidence` prerelease, linked from the same comment, and its local
          copy is deleted. Prints the handoff's `real_run` block.

Usage:
  dae_evidence.py ignore [dir]
  dae_evidence.py upload <dir holding evidence/>
Exit 2 nothing uploaded or upload failed, 3 usage.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import dae_resolve

MEDIA_EXTS = ("png", "jpg", "jpeg", "gif", "webp", "mp4", "webm", "mov")
DEFAULT_MAX_KB = 200
RELEASE = "dae-evidence"


def _manifest(start):
    root, path = dae_resolve.find_methodology_root(start)
    if not root:
        return os.path.abspath(start), {}
    try:
        with open(path, encoding="utf-8") as f:
            return root, dae_resolve.read_manifest(f.read())
    except (OSError, dae_resolve.ManifestError):
        return root, {}


def is_media(path):
    return path.rsplit(".", 1)[-1].lower() in MEDIA_EXTS


def is_pr_media(path, manifest):
    """True if this file belongs in the PR, never in git."""
    block = manifest.get("evidence")
    kb = block.get("max_inline_kb") if isinstance(block, dict) else None
    limit = (kb if isinstance(kb, int) else DEFAULT_MAX_KB) * 1024
    return is_media(path) or (os.path.isfile(path) and os.path.getsize(path) > limit)


def ignore(start):
    root, manifest = _manifest(start)
    features = (manifest.get("features_root") or "features/").strip("/")
    path = os.path.join(root, ".gitignore")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        text = ""
    have = set(text.splitlines())
    new = [line for line in (
        "%s/**/evidence/**/*.%s" % (top, "".join("[%s%s]" % (c, c.upper()) if c.isalpha() else c
                                                for c in ext))
        for top in (features, ".engineer") for ext in MEDIA_EXTS) if line not in have]
    if new:
        with open(path, "a", encoding="utf-8") as f:
            f.write(("\n" if text and not text.endswith("\n") else "") + "\n".join(new) + "\n")


def _gh(root, *args):
    p = subprocess.run(["gh", *args], cwd=root, capture_output=True, text=True)
    if p.returncode != 0:
        raise ValueError("gh %s failed: %s" % (" ".join(args[:2]), p.stderr.strip()))
    return p.stdout.strip()


def _release_assets(root, items):
    """Upload oversized text files to the evidence prerelease; fill in item['url']."""
    try:
        _gh(root, "release", "view", RELEASE, "--json", "tagName")
    except ValueError:
        _gh(root, "release", "create", RELEASE, "--prerelease", "--latest=false",
            "--title", RELEASE, "--notes", "Oversized real-run evidence, linked from PR comments.")
    with tempfile.TemporaryDirectory() as tmp:
        for it in items:  # the hash in the name keeps features from overwriting each other
            it["asset"] = "%s-%s" % (it["sha256"][:12], re.sub(r"[^\w.-]", "-", it["name"]))
            shutil.copy(it["file"], os.path.join(tmp, it["asset"]))
        _gh(root, "release", "upload", RELEASE, "--clobber",
            *[os.path.join(tmp, it["asset"]) for it in items])
    urls = {a["name"]: a["url"] for a in
            json.loads(_gh(root, "release", "view", RELEASE, "--json", "assets"))["assets"]}
    for it in items:
        it["url"] = urls[it["asset"]]


def upload(target):
    """Put target/evidence's PR media in the PR; return the real_run block."""
    root, manifest = _manifest(target)
    evidence_dir = os.path.join(target, "evidence")
    inline, items = [], []
    if os.path.islink(evidence_dir):  # a link would publish whatever it points at
        raise ValueError("%s is a symlink: not uploading" % evidence_dir)
    for base, _, names in sorted(os.walk(evidence_dir)):
        for name in sorted(names):
            path = os.path.join(base, name)
            if os.path.islink(path):
                raise ValueError("%s is a symlink: not uploading" % path)
            if os.path.getsize(path) == 0:
                raise ValueError("%s is empty: the run failed, capture it again" % path)
            if not is_pr_media(path, manifest):
                inline.append(os.path.relpath(os.path.realpath(path), os.path.realpath(root)))
                continue
            with open(path, "rb") as f:
                data = f.read()
            items.append({"file": os.path.abspath(path), "name": os.path.relpath(path, evidence_dir),
                          "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    if not inline and not items:
        raise ValueError("no evidence files under %s" % evidence_dir)
    ignore(root)
    comment = None
    if items:
        _gh(root, "pr", "view", "--json", "number")  # fail before any upload if there is no PR
        media = [it for it in items if is_media(it["file"])]
        large = [it for it in items if not is_media(it["file"])]
        if large:
            _release_assets(root, large)
        title = "### Real-run evidence: %s" % os.path.basename(os.path.abspath(target))
        attach = [a for it in media for a in ("--attach", it["file"])]
        comment = _gh(root, "pr", "comment", "--body", title, *attach).splitlines()[-1]
        api = "repos/{owner}/{repo}/issues/comments/%s" % comment.rsplit("-", 1)[-1]
        body = _gh(root, "api", api, "--jq", ".body")
        urls = re.findall(r"https://[^\s)\"]+/user-attachments/assets/[\w-]+", body)
        if len(urls) != len(media):
            raise ValueError("%s has %d attachments, expected %d" % (comment, len(urls), len(media)))
        for it, url in zip(media, urls):  # gh appends attachments in the order given
            it["url"] = url
        rows = "".join("| [`%s`](%s) | `%s` |\n" % (it["name"], it["url"], it["sha256"])
                       for it in items)
        _gh(root, "api", "-X", "PATCH", api, "-f",
            "body=%s\n\n| download | sha256 |\n|---|---|\n%s" % (body, rows))
        for it in large:
            os.remove(it["file"])
    out = ["real_run:", "  skill: %s" % manifest.get("verify_app")]
    if comment:
        out.append("  pr_comment: %s" % comment)
    out.append("  evidence:")
    out += ["    - %s" % p for p in inline]
    out += ["    - url: %s\n      sha256: \"%s\"\n      bytes: %d"
            % (it["url"], it["sha256"], it["bytes"]) for it in items]
    return "\n".join(out)


def main(argv):
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    try:
        if argv[:1] == ["ignore"] and len(argv) <= 2:
            ignore(argv[1] if len(argv) == 2 else ".")
        elif argv[:1] == ["upload"] and len(argv) == 2:
            print(upload(argv[1]))
        else:
            sys.stderr.write("usage: dae_evidence.py ignore [dir] | upload <dir>\n")
            return 3
    except (OSError, ValueError, KeyError) as e:
        sys.stderr.write("%s\n" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
