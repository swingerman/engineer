#!/usr/bin/env python3
"""dae_evidence.py — real-run evidence media goes into the PR; git keeps only hashes.

A file is PR media when it has a media extension or is larger than manifest
`evidence.max_inline_kb` (default 200). Small text logs stay in the tree until
compaction. CP7 (dae_handoff), compaction (dae_compact) and dae_ship all judge
evidence with the validator here. Media cited by path counts only when it is old
(dae_resolve.feature_is_legacy at MEDIA_CUTOFF, or the same bytes already at
the merge-base with origin's default branch; no origin ref = not old); otherwise
it needs a url and sha256. Uploaded media must not also be in the git index.

  ignore  appends the media patterns to the methodology root's .gitignore, so
          media cannot be committed. Run it before capturing evidence.
  upload  posts one comment on the current branch's PR. Images and videos are
          attached with `gh pr comment --attach` (gh >= 2.99): they render inline
          and download from their link. GitHub accepts no other file type
          there, so an oversized text file becomes an asset of the
          `dae-evidence` prerelease, linked from the same comment, and its path is
          gitignored. Deletes nothing, so a re-run lists every file again.
          Dotfiles are skipped. Prints the handoff's `real_run` block.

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
MEDIA_CUTOFF = "2026-12-22"
_HOST = r"https://(?:github\.com|[\w-]+\.ghe\.com)/"
_REPO = r"([\w.-]+/[\w.-]+)"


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
    return is_media(path) or (os.path.isfile(path) and os.path.getsize(path) > _limit(manifest))


def _limit(manifest):
    block = manifest.get("evidence")
    kb = block.get("max_inline_kb") if isinstance(block, dict) else None
    return (kb if type(kb) is int and kb > 0 else DEFAULT_MAX_KB) * 1024


def entries(real_run):
    """The evidence entries of a real_run block: path strings and {url, sha256, bytes} maps."""
    ev = real_run.get("evidence") if isinstance(real_run, dict) else None
    ev = [ev] if isinstance(ev, (str, dict)) else ev if isinstance(ev, list) else []
    return [e if isinstance(e, dict) else str(e) for e in ev]


def _git(root, *args, stdin=None):
    p = subprocess.run(["git", "-C", root, *args], capture_output=True, input=stdin)
    return p.stdout if p.returncode == 0 else None


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _uploaded_gap(root, entry, comment):
    """None if a PR-media entry is a URL, sha256 and size in a comment on this repo's PR."""
    url, size = str(entry.get("url")), entry.get("bytes")
    remotes = (_git(root, "remote", "-v") or b"").decode("utf-8", "replace")
    repos = {r.lower() for r in re.findall(r"[:/]%s?(?:\.git)?/?\s+\(" % _REPO.replace("+)", "+?)"), remotes)}
    release = re.fullmatch(_HOST + _REPO + r"/releases/download/%s/[\w.-]+" % RELEASE, url)
    if release:
        if release.group(1).lower() not in repos:
            return "real_run evidence %s is not in this repo" % url
    elif not re.fullmatch(_HOST + r"user-attachments/assets/[\w-]+", url):
        return "real_run evidence url %s is not a GitHub attachment or release asset" % url
    if not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256"))):
        return "real_run evidence %s has no sha256" % url
    if type(size) is not int or size <= 0:
        return "real_run evidence %s is empty (bytes)" % url
    pr = re.fullmatch(_HOST + _REPO + r"/pull/\d+#issuecomment-\d+", str(comment))
    if not pr or pr.group(1).lower() not in repos:
        return "real_run.pr_comment must be the URL of the comment on this repo's PR"
    return None


def _at_merge_base(root, path, sha):
    """True if these exact bytes were already at `path` at the merge-base with origin's default
    branch. Local branches never count: on local master the merge-base is HEAD itself."""
    for ref in ("origin/HEAD", "origin/master", "origin/main"):
        base = _git(root, "merge-base", "HEAD", ref)
        if base:
            blob = _git(root, "show", "%s:./%s" % (base.decode().strip(), path))
            return blob is not None and hashlib.sha256(blob).hexdigest() == sha
    return False


def _tracked_gap(ctx, sha, size):
    """None unless these bytes are in the git index, under any path.
    ponytail: compares raw blobs, so media behind an LFS or clean filter is not seen."""
    root = ctx["root"]
    if ctx["index"] is None:  # {size: blob ids}, read once
        listed = _git(root, "ls-files", "-s", "-z", "--", ":/")
        ids = b"".join(r.split()[1] + b"\n" for r in (listed or b"").split(b"\0") if r)
        sizes = _git(root, "cat-file", "--batch-check", stdin=ids)
        if listed is None or sizes is None:
            return "cannot read the git index to check uploaded evidence"
        ctx["index"] = {}
        for line in sizes.split(b"\n"):
            part = line.split()
            if len(part) == 3 and part[1] == b"blob":  # not a submodule or a missing object
                ctx["index"].setdefault(int(part[2]), set()).add(part[0].decode())
    for blob in ctx["index"].get(size, ()):
        data = _git(root, "cat-file", "blob", blob)
        if data is None or hashlib.sha256(data).hexdigest() == sha:
            return ("real_run evidence with sha256 %s is uploaded but also tracked in git: "
                    "git rm --cached it, git keeps only hashes" % sha)
    return None


def context(feature_dir, real_runs):
    """What entry_gap needs to know about one feature and its real_run blocks."""
    root, manifest = _manifest(feature_dir)
    rows = dae_resolve.read_history(feature_dir)[0].get("evidence") or []
    uploaded = {r.get("sha256"): r["url"] for r in rows if r.get("url")}
    for rr in real_runs:
        for e in entries(rr):
            if isinstance(e, dict) and not _uploaded_gap(root, e, rr.get("pr_comment")):
                uploaded[e["sha256"]] = e["url"]
    return {"root": root, "manifest": manifest, "rows": rows, "uploaded": uploaded,
            "index": None, "legacy": dae_resolve.feature_is_legacy(feature_dir, MEDIA_CUTOFF)}


def entry_gap(ctx, entry, comment=None):
    """None if this entry is real evidence, else why not. The one validator."""
    root = ctx["root"]
    if isinstance(entry, dict):
        return (_uploaded_gap(root, entry, comment)
                or _tracked_gap(ctx, entry["sha256"], entry["bytes"]))
    full = os.path.join(root, entry)
    if os.path.exists(full):
        if not os.path.isfile(full) or os.path.getsize(full) == 0:
            return "real_run evidence %s is missing or empty" % entry
        sha, media = _sha(full), is_pr_media(full, ctx["manifest"])
    else:  # compaction removed it: history.yml answers for it
        row = next((r for r in ctx["rows"] if r.get("path") == os.path.normpath(entry)
                    or r.get("url") == entry), None)
        if not row or not row.get("bytes"):
            return "real_run evidence %s is missing or empty" % entry
        if row.get("url"):
            return None
        sha, media = row.get("sha256"), is_media(entry) or row["bytes"] > _limit(ctx["manifest"])
    # ponytail: existence only; a captured-after-CP5 check would need git history
    if not media or _at_merge_base(root, entry, sha):
        return None
    if sha in ctx["uploaded"]:
        return _tracked_gap(ctx, sha, os.path.getsize(full) if os.path.isfile(full) else row["bytes"])
    if not ctx["legacy"]:
        return ("real_run evidence %s is PR media: run dae_evidence.py upload and cite "
                "its url + sha256" % entry)
    return None


def ignore(start, extra=()):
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
    new += [line for line in extra if line not in have]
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
            if any(part.startswith(".") for part in
                   os.path.relpath(path, evidence_dir).split(os.sep)):
                continue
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
    # oversized text has no pattern to match, so its own path is ignored
    ignore(root, ["/" + re.sub(r"([\\\[\]*?])", r"\\\1", os.path.relpath(
        os.path.realpath(it["file"]), os.path.realpath(root))) for it in items
        if not is_media(it["file"])])
    comment = None
    if items:
        _gh(root, "pr", "view", "--json", "number")  # fail before any upload if there is no PR
        media = [it for it in items if is_media(it["file"])]
        large = [it for it in items if not is_media(it["file"])]
        if media and "--attach" not in _gh(root, "pr", "comment", "--help"):
            raise ValueError("this gh has no `pr comment --attach`: upgrade to gh 2.99 or newer")
        if large:
            _release_assets(root, large)
        title = "### Real-run evidence: %s" % os.path.basename(os.path.abspath(target))
        attach = [a for it in media for a in ("--attach", it["file"])]
        lines = _gh(root, "pr", "comment", "--body", title, *attach).splitlines()
        if not lines or "#issuecomment-" not in lines[-1]:
            raise ValueError("gh pr comment printed no comment URL: check the PR, then re-run")
        comment = lines[-1]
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
