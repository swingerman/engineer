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


if __name__ == "__main__":
    unittest.main()
