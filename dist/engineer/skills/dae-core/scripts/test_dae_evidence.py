import json
import os
import subprocess
import unittest
from unittest import mock

import dae_compact
import dae_evidence as de
import dae_handoff as dh
import dae_resolve
import test_dae_handoff

SHOT = "features/001-a/evidence/shot.png"
PR = "https://github.com/o/r/pull/1#issuecomment-9"


class FakeGh:
    """Just enough of `gh` for upload(): one comment, one release."""
    def __init__(self):
        self.body, self.assets = "", []

    def __call__(self, root, *args):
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
        fdir = self._project()
        for name, data in (("shot.png", b"png"), ("big.log", b"x" * 300 * 1024)):
            with open(os.path.join(fdir, "evidence", name), "wb") as f:
                f.write(data)
        return fdir, os.path.dirname(os.path.dirname(fdir))

    def test_upload_block_passes_gate_and_survives_compaction(self):
        fdir, root = self._media()
        gh = FakeGh()
        with mock.patch.object(de, "_gh", gh):
            block = de.upload(fdir)
        self.assertIn("features/001-a/evidence/run.txt", block)
        self.assertIn("/releases/download/dae-evidence/", block)
        self.assertIn("| download | sha256 |", gh.body)
        self.assertFalse(os.path.exists(os.path.join(fdir, "evidence", "big.log")))
        subprocess.run(["git", "init", "-q", root], check=True)
        ignored = subprocess.run(["git", "-C", root, "check-ignore", "-q", SHOT])
        self.assertEqual(ignored.returncode, 0)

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

    def test_local_media_and_bad_entries_blocked(self):
        ok_url = "https://github.com/user-attachments/assets/a0"
        good = {"url": ok_url, "sha256": "0" * 64, "bytes": 3}
        cases = [("", SHOT)] + [(c, dict(good, **{k: v})) for c, k, v in (
            (PR, "url", "https://example.com/x.png"), (PR, "sha256", "abc"),
            (PR, "bytes", 0), ("", "bytes", 3))]
        for comment, entry in cases:
            fdir, _ = self._media()
            rec = {"real_run": {"skill": "verify-web", "pr_comment": comment, "evidence": [entry]}}
            self.assertIsNotNone(dh.real_run_gap(fdir, rec), entry)

if __name__ == "__main__":
    unittest.main()
