import hashlib
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

import dae_compact
import dae_evidence as de
import dae_handoff as dh
import dae_resolve
import test_dae_handoff
from test_dae_compact import git

SHOT = "features/001-a/evidence/shot.png"
PR = "https://github.com/o/r/pull/1#issuecomment-9"


class FakeGh:
    """Just enough of `gh` for upload(): one comment, one release."""
    def __init__(self):
        self.body, self.assets = "", []
        self.fail, self.old = None, False

    def __call__(self, root, *args):
        if args[:2] == self.fail:
            raise ValueError("gh %s %s failed" % args[:2])
        if args[:3] == ("pr", "comment", "--help"):
            return "" if self.old else "  --attach file"
        if args[:2] == ("pr", "comment"):
            self.body = args[args.index("--body") + 1] + "".join(
                "\n\nhttps://github.com/user-attachments/assets/a%d" % i
                for i in range(args.count("--attach")))
            return PR
        if args[:2] == ("release", "upload"):
            self.assets += [os.path.basename(p) for p in args[4:]]
        if args[:2] == ("release", "view") and args[-1] == "assets":
            return json.dumps({"assets": [{"name": n, "url":
                "https://github.com/o/r/releases/download/dae-evidence/" + n} for n in self.assets]})
        if args[0] == "api":
            if "PATCH" in args:
                self.body = args[-1][len("body="):]
            return self.body
        return ""


class EvidenceTest(unittest.TestCase):
    _project, _write = test_dae_handoff.RealRunGateTests._project, test_dae_handoff.RealRunGateTests._write

    def _media(self):
        fdir = self._project(created=de.MEDIA_CUTOFF)
        for name, data in (("shot.png", b"png"), ("big.log", b"x" * 300 * 1024)):
            with open(os.path.join(fdir, "evidence", name), "wb") as f:
                f.write(data)
        root = os.path.dirname(os.path.dirname(fdir))
        git(root, "init", "-q")
        git(root, "remote", "add", "origin", "git@github.com:o/r.git")
        return fdir, root

    def test_upload_block_passes_gate_and_survives_compaction(self):
        fdir, root = self._media()
        gh = FakeGh()
        with mock.patch.object(de, "_gh", gh):
            block = de.upload(fdir)
        self.assertIn("features/001-a/evidence/run.txt", block)
        self.assertIn("/releases/download/dae-evidence/", block)
        self.assertIn("| download | sha256 |", gh.body)
        for path in (SHOT, "features/001-a/evidence/big.log"):
            git(root, "check-ignore", "-q", path)
        with mock.patch.object(de, "_gh", gh):  # a re-run lists everything again
            self.assertIn("big.log", de.upload(fdir))

        self._write(fdir, block + "\n")
        self.assertTrue(dh.gate(fdir, 7)[0], dh.gate(fdir, 7)[1])
        with open(os.path.join(fdir, "feature.md"), "w") as f:
            f.write("---\nslug: 001-a\ncreated: 2026-12-22\nstatus: done\n---\n")
        dae_compact.compact(fdir)
        rows = dae_resolve.read_history(fdir)[0]["evidence"]
        shot = [r for r in rows if r["path"] == SHOT]
        self.assertIn("/user-attachments/", shot[0]["url"])
        self.assertEqual(len([r for r in rows if r["url"]]), 2)
        self.assertTrue(dh.gate(fdir, 7)[0], dh.gate(fdir, 7)[1])

    def test_symlinks_never_uploaded(self):
        fdir, root = self._media()
        os.symlink(os.path.join(fdir, "feature.md"), os.path.join(fdir, "evidence", "x.png"))
        with mock.patch.object(de, "_gh", side_effect=AssertionError("uploaded")):
            with self.assertRaisesRegex(ValueError, "symlink"):
                de.upload(fdir)
        os.rename(os.path.join(fdir, "evidence"), os.path.join(fdir, "real"))
        os.symlink("real", os.path.join(fdir, "evidence"))
        with self.assertRaisesRegex(ValueError, "symlink"):
            de.upload(fdir)

    def _done(self, fdir):
        with open(os.path.join(fdir, "feature.md"), "w") as f:
            f.write("---\nslug: 001-a\ncreated: 2026-12-22\nstatus: done\n---\n")

    def test_compaction_never_launders_unuploaded_media(self):
        for cited in (SHOT, "features/001-a/evidence/run.txt",
                      {"sha256": "0" * 64, "bytes": 3}):  # uncited media; a dict with no url
            fdir, root = self._media()
            entry = cited if isinstance(cited, str) else "url: null\n      sha256: x"
            self._write(fdir, "real_run:\n  skill: verify-web\n  evidence:\n    - %s\n" % entry)
            self._done(fdir)
            with self.assertRaisesRegex(ValueError, "refusing to compact"):
                dae_compact.compact(fdir)
            self.assertTrue(os.path.isfile(os.path.join(root, SHOT)))
            # run.txt is real evidence by itself; the uncited media still blocks compaction
            self.assertEqual(dh.gate(fdir, 7)[0], cited == "features/001-a/evidence/run.txt")

    def test_staged_media_blocked_unless_old(self):
        fdir, root = self._media()
        self._write(fdir, "real_run:\n  skill: verify-web\n  evidence:\n    - %s\n" % SHOT)
        self._done(fdir)
        git(root, "add", "-f", SHOT)
        self.assertIn("PR media", dh.gate(fdir, 7)[1])
        git(root, "commit", "-qm", "on master already")
        git(root, "update-ref", "refs/remotes/origin/master", "HEAD")
        self.assertTrue(dh.gate(fdir, 7)[0])

    def _cited(self, entry="    - %s\n" % SHOT, comment=""):
        fdir, root = self._media()
        self._write(fdir, "real_run:\n  skill: verify-web\n%s  evidence:\n%s" % (comment, entry))
        return fdir, root

    def _commit(self, root, *paths):
        git(root, "add", "-f", *paths or ["features/001-a/feature.md"])
        git(root, "commit", "-qm", "c")

    def test_only_readable_frontmatter_without_created_is_legacy(self):
        for head in ("---\ncreated: 2026-12-22\n", "---\nslug: a\n", "---\ncreated:\n---\n",
                     "---\ncreated: ~\n---\n", "---\ncreated: null\n---\n",
                     "---\ncreated: 12/22/2026\n---\n", "---\ncreated: [2026\n---\n", "# a\n", "",
                     "---\nslug: a\nCreated: 2026-01-01\n---\n", '---\nslug: a\n"created": 2026-01-01\n---\n'):
            fdir, _ = self._cited()
            with open(os.path.join(fdir, "feature.md"), "w") as f:
                f.write(head)
            self.assertFalse(dh.gate(fdir, 7)[0], repr(head))
        with open(os.path.join(fdir, "feature.md"), "w") as f:
            f.write("---\nslug: 001-a\n---\n")
        self.assertTrue(dh.gate(fdir, 7)[0])

    def test_compaction_checks_every_media_file_it_deletes(self):
        for rel in ("evidence/.shot.png", "handoffs/shot.png", "run.visual-check.png",
                    "x.visual-check/shot.png"):
            fdir, _ = self._cited("    - features/001-a/evidence/run.txt\n")
            os.remove(os.path.join(fdir, "evidence", "shot.png"))
            os.remove(os.path.join(fdir, "evidence", "big.log"))
            path = os.path.join(fdir, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"png")
            self._done(fdir)
            with self.assertRaisesRegex(ValueError, "refusing to compact", msg=rel):
                dae_compact.compact(fdir)
            self.assertTrue(os.path.isfile(path), rel)

    def test_no_origin_ref_fails_closed(self):
        fdir, root = self._cited()
        self._commit(root, SHOT)  # local master only: merge-base would be HEAD
        self.assertIn("PR media", dh.gate(fdir, 7)[1])

    def test_media_committed_or_changed_on_the_branch_blocked(self):
        for on_master in (False, True):
            fdir, root = self._cited()
            self._commit(root, *([SHOT] if on_master else []))
            git(root, "update-ref", "refs/remotes/origin/master", "HEAD")
            git(root, "checkout", "-qb", "feature")
            if on_master:
                with open(os.path.join(root, SHOT), "wb") as f:
                    f.write(b"changed")
            self._commit(root, SHOT)
            self.assertIn("PR media", dh.gate(fdir, 7)[1], on_master)

    def test_uploaded_media_also_tracked_in_git_blocked(self):
        url = "https://github.com/user-attachments/assets/a0"
        sha = hashlib.sha256(b"png").hexdigest()
        entry = "    - url: %s\n      sha256: \"%s\"\n      bytes: 3\n" % (url, sha)
        for cited in (entry, entry.replace("bytes: 3", "bytes: 4")):
            fdir, root = self._cited(cited, "  pr_comment: %s\n" % PR)
            self.assertTrue(dh.gate(fdir, 7)[0], dh.gate(fdir, 7)[1])
            git(root, "add", "-f", SHOT)
            self.assertIn("tracked in git", dh.gate(fdir, 7)[1])

    def test_upload_failures_delete_and_release_nothing(self):
        for fail, old, message in ((("pr", "view"), False, "pr view"), (None, True, "2.99"),
                                   (("pr", "comment"), False, "pr comment")):
            fdir, _ = self._media()
            gh = FakeGh()
            gh.fail, gh.old = fail, old
            with mock.patch.object(de, "_gh", gh), self.assertRaisesRegex(ValueError, message):
                de.upload(fdir)
            if message != "pr comment":
                self.assertEqual(gh.assets, [], message)
            self.assertTrue(os.path.isfile(os.path.join(fdir, "evidence", "big.log")))

    def test_dotfiles_skipped_ignore_idempotent_bad_limit(self):
        fdir, root = self._media()
        with open(os.path.join(fdir, "evidence", ".DS_Store"), "wb"):
            pass
        with mock.patch.object(de, "_gh", FakeGh()):
            self.assertNotIn(".DS_Store", de.upload(fdir))
        with open(os.path.join(root, ".gitignore")) as f:
            once = f.read()
        de.ignore(root)
        with open(os.path.join(root, ".gitignore")) as f:
            self.assertEqual(f.read(), once)
        for bad in (True, 1.5, 0, -1, "9"):
            self.assertEqual(de._limit({"evidence": {"max_inline_kb": bad}}), 200 * 1024, bad)
            self.assertTrue(any("max_inline_kb" in e for e in dae_resolve.validate_manifest(
                {"evidence": {"max_inline_kb": bad}})[0]), bad)

    def test_local_media_and_bad_entries_blocked(self):
        ok_url = "https://github.com/user-attachments/assets/a0"
        good = {"url": ok_url, "sha256": "0" * 64, "bytes": 3}
        cases = [("", SHOT)] + [(c, dict(good, **{k: v})) for c, k, v in (
            (PR, "url", "https://example.com/x.png"), (PR, "sha256", "abc"),
                                (PR, "bytes", 0), (PR, "bytes", True), ("", "bytes", 3),
                    (PR.replace("o/r", "x/y"), "bytes", 3), (PR + "x", "bytes", 3),
                    (PR, "url", ok_url + "?x=1"),
                    (PR, "url", "https://github.com/x/y/releases/download/dae-evidence/a.log"))]
        for comment, entry in cases:
            fdir, _ = self._media()
            rec = {"real_run": {"skill": "verify-web", "pr_comment": comment, "evidence": [entry]}}
            self.assertIsNotNone(dh.real_run_gap(fdir, rec), entry)

    def _url_row(self, root, fdir):
        with open(os.path.join(fdir, "history.yml"), "w") as f:
            json.dump({"evidence": [{"path": SHOT, "bytes": 3, "sha256": hashlib.sha256(b"png").hexdigest(),
                                     "url": "https://github.com/user-attachments/assets/a0"}]}, f)

    def test_path_entry_with_uploaded_bytes_also_tracked_blocked(self):
        for gone in (False, True):
            fdir, root = self._cited()
            self._url_row(root, fdir)
            self.assertTrue(dh.gate(fdir, 7)[0], dh.gate(fdir, 7)[1])
            git(root, "add", "-f", SHOT)
            if gone:
                os.remove(os.path.join(root, SHOT))
            self.assertIn("rm --cached -- " + SHOT, dh.gate(fdir, 7)[1], gone)

    def test_local_branch_named_like_origin_does_not_count(self):
        fdir, root = self._cited()
        self._commit(root, SHOT)
        git(root, "branch", "origin/master")
        self.assertIn("PR media", dh.gate(fdir, 7)[1])

    def test_whatever_blocks_compaction_upload_can_clear(self):
        fdir, root = self._cited("    - features/001-a/evidence/run.txt\n")
        big = "y" * 300 * 1024
        for rel, data in (("evidence/.shot.png", "a"), ("handoffs/shot.png", "b"),
                          ("run.visual-check.png", "c"), ("x.visual-check/shot.png", "d"),
                          ("session-log.md", big), ("evidence/.trace.log", big)):
            path = os.path.join(fdir, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(data)
        self._done(fdir)
        with self.assertRaisesRegex(ValueError, "dae_evidence.py upload "):
            dae_compact.compact(fdir)
        with mock.patch.object(de, "_gh", FakeGh()):
            block = de.upload(fdir)
        with open(os.path.join(fdir, "handoffs", "h9.md"), "w") as f:
            f.write("---\n%s\n---\n" % block)
        dae_compact.compact(fdir)
        files = dae_resolve.read_history(fdir)[0]["files"]
        self.assertEqual(sorted(files), ["features/001-a/evidence/.trace.log",
                                         "features/001-a/session-log.md"])
        self.assertEqual(files["features/001-a/session-log.md"], big)


    def test_symlinked_sidecar_dir_never_walked(self):
        for name in ("handoffs", "x.visual-check"):
            fdir, root = self._media()
            outside = os.path.join(root, "outside")
            os.makedirs(outside)
            with open(os.path.join(outside, "private.png"), "wb") as f:
                f.write(b"secret")
            if name == "handoffs":
                os.rmdir(os.path.join(fdir, name))
            os.symlink(outside, os.path.join(fdir, name))
            self._done(fdir)
            with mock.patch.object(de, "_gh", side_effect=AssertionError("uploaded")):
                with self.assertRaisesRegex(ValueError, "symlink"):
                    de.upload(fdir)
            with self.assertRaisesRegex(ValueError, "symlink"):
                dae_compact.compact(fdir)


    def test_symlinked_sidecar_file_never_read(self):
        for rel in ("run-graph.yml", "mutation-budget.json", "session-log.md", "handoffs/h1.md",
                    "evidence/.link"):
            fdir, root = self._media()
            os.remove(os.path.join(fdir, "evidence", "shot.png"))
            os.remove(os.path.join(fdir, "evidence", "big.log"))
            outside = os.path.join(root, "private.txt")
            with open(outside, "w") as f:
                f.write("---\nskill: x\n---\nsecret\n")
            os.symlink(outside, os.path.join(fdir, rel))
            self._done(fdir)
            with self.assertRaisesRegex(ValueError, "symlink", msg=rel):
                dae_compact.compact(fdir)
            self.assertFalse(os.path.exists(os.path.join(fdir, "history.yml")), rel)


    def test_legacy_unuploaded_large_file_keeps_its_content(self):
        fdir, _ = self._cited("    - features/001-a/evidence/run.txt\n")
        with open(os.path.join(fdir, "feature.md"), "w") as f:
            f.write("---\nslug: 001-a\ncreated: 2026-01-01\nstatus: done\n---\n")
        dae_compact.compact(fdir)
        files = dae_resolve.read_history(fdir)[0]["files"]
        self.assertEqual(files["features/001-a/evidence/big.log"], "x" * 300 * 1024)

    def test_cited_large_dotfile_can_be_cleared(self):
        fdir, _ = self._cited("    - features/001-a/evidence/.trace.log\n")
        dot = os.path.join(fdir, "evidence", ".trace.log")
        with open(dot, "w") as f:
            f.write("t" * 300 * 1024)
        self._done(fdir)
        self.assertIn("name without a leading dot", dh.gate(fdir, 7)[1])
        shutil.copy(dot, os.path.join(fdir, "evidence", "trace.log"))
        with mock.patch.object(de, "_gh", FakeGh()):
            block = de.upload(fdir)
        self._write(fdir, block + "\n")  # replaces the block that cited the dotfile
        self.assertTrue(dh.gate(fdir, 7)[0], dh.gate(fdir, 7)[1])
        dae_compact.compact(fdir)


if __name__ == "__main__":
    unittest.main()
