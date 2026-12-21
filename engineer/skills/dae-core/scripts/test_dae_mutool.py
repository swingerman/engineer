"""Tests for dae_mutool.py."""
import os
import tempfile
import unittest

import dae_mutool


def _root(*files):
    d = tempfile.mkdtemp()
    for f in files:
        path = os.path.join(d, f)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").close()
    return d


class ResolveTests(unittest.TestCase):
    def test_supported_language_uses_framework_without_build(self):
        self.assertEqual(dae_mutool.resolve(_root("Cargo.toml")),
                         {"tool": "cargo-mutants", "build": False})

    def test_unsupported_language_is_custom_and_built(self):
        self.assertEqual(dae_mutool.resolve(_root("project.clj")),
                         {"tool": "custom", "build": True})

    def test_custom_built_once(self):
        root = _root("project.clj", dae_mutool.CUSTOM_DIR + "/core.clj")
        self.assertFalse(dae_mutool.resolve(root)["build"])

    def test_custom_only_through_manifest(self):
        root = _root("package.json")
        self.assertEqual(dae_mutool.resolve(root)["tool"], "stryker")
        got = dae_mutool.resolve(root, {"mutation": {"tool": "custom"}})
        self.assertEqual(got, {"tool": "custom", "build": True})

    def test_manifest_framework_wins_over_detection(self):
        got = dae_mutool.resolve(_root("package.json"), {"mutation": {"tool": "mutmut"}})
        self.assertEqual(got["tool"], "mutmut")

    def test_invalid_manifest_tool_falls_back_to_detection(self):
        got = dae_mutool.resolve(_root("go.mod"), {"mutation": {"tool": "bogus"}})
        self.assertEqual(got["tool"], "go-mutesting")


class RecordTests(unittest.TestCase):
    def _project(self, manifest, *files):
        root = _root(".engineer/manifest.yml", *files)
        open(os.path.join(root, ".engineer/manifest.yml"), "w").write(manifest)
        return root

    def test_record_writes_detected_tool_and_resolve_reads_it(self):
        root = self._project("mutation:\n  scope: full\n", "Cargo.toml")
        dae_mutool.record(root)
        self.assertEqual(dae_mutool.resolve(root), {"tool": "cargo-mutants", "build": False})

    def test_record_without_manifest_fails_clearly(self):
        with self.assertRaises(SystemExit) as c:
            dae_mutool.record(_root("Cargo.toml"))
        self.assertIn("onboard", str(c.exception))

    def test_record_adds_section_when_missing(self):
        root = self._project("tracker:\n  type: local\n", "go.mod")
        dae_mutool.record(root)
        self.assertEqual(dae_mutool._manifest(root)["mutation"]["tool"], "go-mutesting")

    def test_polyglot_manifest_wins_and_record_never_overwrites(self):
        root = self._project("mutation:\n  tool: mutmut\n", "package.json", "pyproject.toml")
        dae_mutool.record(root)
        self.assertEqual(dae_mutool.resolve(root)["tool"], "mutmut")


if __name__ == "__main__":
    unittest.main()
