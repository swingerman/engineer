#!/usr/bin/env python3
"""Tests for dae_resolve — the scoped manifest reader, root resolution, validation.

Run: python3 test_dae_resolve.py
"""

import os
import re
import tempfile
import unittest

import dae_resolve as dr


# A complete, valid manifest exercising every construct the reader supports.
VALID_MANIFEST = '''\
# DAE manifest — test fixture
methodology_version: "0.2"
methodology_root: ./
charter: CHARTER.md
features_root: features/

roadmap:
  type: notion
  url: https://www.notion.so/abc123
tracker:
  type: notion
  database_id: abc123

team:
  default_roles:
    - architect
    - implementer
    - reviewer
    - verifier

repos:
  - name: api
    path: ./api
    quality_thresholds:
      coverage_min: 90
  - name: web
    path: ./web

quality_thresholds:
  crap_max: 30
  coverage_min: 80
  mutation_score_min: 70

mutation:
  scope: changed_functions
  cadence: on_demand

harden:
  required: false

verification:
  enforce_independence: true
  apply_to_checkpoints: [7, 8]

autonomy:
  default_level: medium
  allowed_levels: [low, medium, high]
  path_overrides:
    - paths: ["src/payments/**"]
      max_level: low

agentic_summary:
  storage: handoffs/
  format: markdown
'''


class TestScalarParsing(unittest.TestCase):
    def test_types(self):
        self.assertEqual(dr._parse_scalar('"0.2"'), "0.2")
        self.assertEqual(dr._parse_scalar("30"), 30)
        self.assertEqual(dr._parse_scalar("true"), True)
        self.assertEqual(dr._parse_scalar("false"), False)
        self.assertEqual(dr._parse_scalar("null"), None)
        self.assertEqual(dr._parse_scalar("CHARTER.md"), "CHARTER.md")
        self.assertEqual(dr._parse_scalar("changed_files"), "changed_files")

    def test_inline_lists(self):
        self.assertEqual(dr._parse_scalar("[7, 8]"), [7, 8])
        self.assertEqual(dr._parse_scalar("[low, medium, high]"),
                         ["low", "medium", "high"])
        self.assertEqual(dr._parse_scalar('["src/payments/**"]'),
                         ["src/payments/**"])
        self.assertEqual(dr._parse_scalar("[]"), [])

    def test_url_scalar_kept_intact(self):
        self.assertEqual(dr._parse_scalar("https://www.notion.so/abc"),
                         "https://www.notion.so/abc")


class TestCommentStripping(unittest.TestCase):
    def test_whole_line_and_trailing(self):
        self.assertEqual(dr._strip_comment("# whole line").strip(), "")
        self.assertEqual(dr._strip_comment("key: value  # trailing").strip(),
                         "key: value")

    def test_hash_inside_quotes_kept(self):
        self.assertEqual(dr._strip_comment('k: "a#b"').strip(), 'k: "a#b"')


class TestManifestReader(unittest.TestCase):
    def setUp(self):
        self.m = dr.read_manifest(VALID_MANIFEST)

    def test_scalars(self):
        self.assertEqual(self.m["methodology_version"], "0.2")
        self.assertEqual(self.m["charter"], "CHARTER.md")

    def test_nested_map(self):
        self.assertEqual(self.m["roadmap"]["type"], "notion")
        self.assertEqual(self.m["tracker"]["database_id"], "abc123")

    def test_list_of_scalars(self):
        self.assertEqual(self.m["team"]["default_roles"],
                         ["architect", "implementer", "reviewer", "verifier"])

    def test_list_of_maps_with_nested_map(self):
        repos = self.m["repos"]
        self.assertEqual(len(repos), 2)
        self.assertEqual(repos[0]["name"], "api")
        self.assertEqual(repos[0]["path"], "./api")
        self.assertEqual(repos[0]["quality_thresholds"]["coverage_min"], 90)
        self.assertEqual(repos[1]["name"], "web")
        self.assertNotIn("quality_thresholds", repos[1])

    def test_inline_list_values(self):
        self.assertEqual(self.m["verification"]["apply_to_checkpoints"], [7, 8])
        self.assertEqual(self.m["autonomy"]["allowed_levels"],
                         ["low", "medium", "high"])

    def test_bool(self):
        self.assertEqual(self.m["verification"]["enforce_independence"], True)

    def test_path_overrides(self):
        ov = self.m["autonomy"]["path_overrides"]
        self.assertEqual(ov[0]["paths"], ["src/payments/**"])
        self.assertEqual(ov[0]["max_level"], "low")

    def test_numbers(self):
        self.assertEqual(self.m["quality_thresholds"]["crap_max"], 30)

    def test_empty_manifest(self):
        self.assertEqual(dr.read_manifest("# only a comment\n"), {})


class TestValidation(unittest.TestCase):
    def test_valid_manifest_passes(self):
        errors, warnings = dr.validate_manifest(dr.read_manifest(VALID_MANIFEST))
        self.assertEqual(errors, [])

    def test_missing_required_field(self):
        m = dr.read_manifest(VALID_MANIFEST)
        del m["methodology_version"]
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("methodology_version" in e for e in errors))

    def test_missing_tracker_type(self):
        m = dr.read_manifest(VALID_MANIFEST)
        del m["tracker"]["type"]
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("tracker.type" in e for e in errors))

    def test_bad_enum(self):
        m = dr.read_manifest(VALID_MANIFEST)
        m["tracker"]["type"] = "trello"
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("tracker.type" in e for e in errors))

    def test_bad_autonomy_level(self):
        m = dr.read_manifest(VALID_MANIFEST)
        m["autonomy"]["default_level"] = "extreme"
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("autonomy.default_level" in e for e in errors))

    def test_quality_threshold_out_of_range(self):
        m = dr.read_manifest(VALID_MANIFEST)
        m["quality_thresholds"]["coverage_min"] = 150
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("coverage_min" in e for e in errors))

    def test_verifier_role_required_when_independence_enforced(self):
        m = dr.read_manifest(VALID_MANIFEST)
        m["team"]["default_roles"] = ["architect", "implementer", "reviewer"]
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("verifier" in e for e in errors))

    def test_unknown_version_warns_not_errors(self):
        m = dr.read_manifest(VALID_MANIFEST)
        m["methodology_version"] = "9.9"
        errors, warnings = dr.validate_manifest(m)
        self.assertEqual(errors, [])
        self.assertTrue(any("9.9" in w for w in warnings))

    def test_harden_required_must_be_bool(self):
        m = dr.read_manifest(VALID_MANIFEST)
        m["harden"]["required"] = "yes"
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("harden.required" in e for e in errors))

    def test_mutation_tool_enum(self):
        for tool, ok in (("stryker", True), ("custom", True), ("bogus", False)):
            m = dr.read_manifest(VALID_MANIFEST)
            m["mutation"]["tool"] = tool
            errors, _ = dr.validate_manifest(m)
            self.assertEqual(any("mutation.tool" in e for e in errors), not ok, tool)

    def test_retired_mutation_default_warns(self):
        m = dr.read_manifest(VALID_MANIFEST)
        m["mutation"]["default_per_feature"] = "required"
        errors, warnings = dr.validate_manifest(m)
        self.assertEqual(errors, [])
        self.assertTrue(any("harden.required" in w for w in warnings))


class TestResolution(unittest.TestCase):
    def test_finds_manifest_walking_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".engineer"))
            with open(os.path.join(tmp, ".engineer", "manifest.yml"), "w") as fh:
                fh.write(VALID_MANIFEST)
            deep = os.path.join(tmp, "packages", "api", "src")
            os.makedirs(deep)
            root, path = dr.find_methodology_root(deep)
            self.assertEqual(os.path.realpath(root), os.path.realpath(tmp))
            self.assertTrue(path.endswith(".engineer/manifest.yml"))

    def test_no_manifest_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, path = dr.find_methodology_root(tmp)
            self.assertIsNone(root)
            self.assertIsNone(path)

    def test_resolve_full_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".engineer"))
            with open(os.path.join(tmp, ".engineer", "manifest.yml"), "w") as fh:
                fh.write(VALID_MANIFEST)
            result = dr.resolve(tmp)
            self.assertTrue(result["valid"])
            self.assertEqual(result["errors"], [])
            self.assertEqual(result["manifest"]["tracker"]["type"], "notion")


class TestExtractFrontmatter(unittest.TestCase):
    def test_extract(self):
        block = dr.extract_frontmatter("---\nslug: alpha\n---\n\n# Heading\n")
        self.assertIn("slug: alpha", block)
        self.assertNotIn("# Heading", block)

    def test_no_frontmatter(self):
        self.assertIsNone(dr.extract_frontmatter("# Just a heading\n"))

    def test_unterminated(self):
        self.assertIsNone(dr.extract_frontmatter("---\nslug: alpha\n"))


class TestArchitectureValidation(unittest.TestCase):
    def test_layer_missing_name(self):
        m = {"methodology_version": "0.2",
             "roadmap": {"type": "local"}, "tracker": {"type": "local"},
             "architecture": {"layers": [{"paths": ["src/**"]}]}}
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("architecture.layers" in e for e in errors))

    def test_bad_file_size(self):
        m = {"methodology_version": "0.2",
             "roadmap": {"type": "local"}, "tracker": {"type": "local"},
             "architecture": {"file_size": {"max_lines": -3}}}
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("file_size" in e for e in errors))

    def test_valid_architecture_ok(self):
        m = {"methodology_version": "0.2",
             "roadmap": {"type": "local"}, "tracker": {"type": "local"},
             "architecture": {
                 "layers": [{"name": "domain", "paths": ["src/domain/**"]}],
                 "file_size": {"max_lines": 400}}}
        errors, _ = dr.validate_manifest(m)
        self.assertEqual([e for e in errors if "architecture" in e], [])


class TestImpactAnalysisFlag(unittest.TestCase):
    def test_bad_value_rejected(self):
        m = {"methodology_version": "0.2",
             "roadmap": {"type": "local"}, "tracker": {"type": "local"},
             "acceptance": {"impact_analysis": "maybe"}}
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("impact_analysis" in e for e in errors))

    def test_valid_value_ok(self):
        m = {"methodology_version": "0.2",
             "roadmap": {"type": "local"}, "tracker": {"type": "local"},
             "acceptance": {"impact_analysis": "on"}}
        errors, _ = dr.validate_manifest(m)
        self.assertEqual([e for e in errors if "impact_analysis" in e], [])


class RoadmapValidationTests(unittest.TestCase):
    BASE = {"methodology_version": "0.2", "tracker": {"type": "local"}}

    def _validate(self, roadmap):
        m = dict(self.BASE, roadmap=roadmap)
        return dr.validate_manifest(m)[0]

    def test_native_and_reserved_types_valid(self):
        for t in ("local", "notion", "confluence", "gdoc",
                  "github-projects", "none"):
            errors = self._validate({"type": t})
            self.assertEqual([e for e in errors if "roadmap" in e], [],
                             "expected %s to be a valid roadmap type" % t)

    def test_unknown_type_rejected(self):
        errors = self._validate({"type": "trello"})
        self.assertTrue(any("roadmap" in e and "type" in e for e in errors))

    def test_other_requires_platform_url_and_access(self):
        errors = self._validate({"type": "other"})
        self.assertTrue(any("roadmap.platform" in e for e in errors))
        self.assertTrue(any("roadmap.url" in e for e in errors))
        self.assertTrue(any("roadmap.access" in e for e in errors))

    def test_other_fully_declared_is_valid(self):
        errors = self._validate({
            "type": "other", "platform": "Trello",
            "url": "https://trello.com/b/abc", "access": "mcp"})
        self.assertEqual([e for e in errors if "roadmap" in e], [])

    def test_other_bad_access_rejected(self):
        errors = self._validate({
            "type": "other", "platform": "Trello",
            "url": "https://trello.com/b/abc", "access": "carrier-pigeon"})
        self.assertTrue(any("roadmap.access" in e for e in errors))

    def test_missing_type_rejected(self):
        m = dict(self.BASE)
        errors = dr.validate_manifest(m)[0]
        self.assertTrue(any("roadmap.type" in e for e in errors))


class GitManualTests(unittest.TestCase):
    def test_true_is_valid(self):
        m = dr.read_manifest("git:\n  manual: true\n")
        errors, _ = dr.validate_manifest(m)
        self.assertFalse(any("git" in e for e in errors))

    def test_false_is_valid(self):
        m = dr.read_manifest("git:\n  manual: false\n")
        errors, _ = dr.validate_manifest(m)
        self.assertFalse(any("git" in e for e in errors))

    def test_invalid_value_is_rejected(self):
        m = dr.read_manifest("git:\n  manual: maybe\n")
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("git" in e and "manual" in e for e in errors))

    def test_absent_is_valid(self):
        m = dr.read_manifest("paths:\n  features: features\n")
        errors, _ = dr.validate_manifest(m)
        self.assertFalse(any("git" in e for e in errors))


class DuplicationTests(unittest.TestCase):
    def test_default_backend_is_valid(self):
        m = dr.read_manifest("duplication:\n  tool: jscpd\n")
        errors, _ = dr.validate_manifest(m)
        self.assertFalse(any("duplication" in e for e in errors))

    def test_other_known_backends_are_valid(self):
        for tool in ("pmd-cpd", "flay", "dupl"):
            m = dr.read_manifest(
                "duplication:\n  tool: %s\n" % tool)
            errors, _ = dr.validate_manifest(m)
            self.assertFalse(any("duplication" in e for e in errors),
                             "expected %s to be valid; got %r" % (tool, errors))

    def test_unknown_backend_is_rejected(self):
        m = dr.read_manifest("duplication:\n  tool: bogus\n")
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("duplication" in e and "tool" in e for e in errors))

    def test_skip_true_false_are_valid(self):
        for v in ("true", "false"):
            m = dr.read_manifest("duplication:\n  skip: %s\n" % v)
            errors, _ = dr.validate_manifest(m)
            self.assertFalse(any("duplication" in e for e in errors))

    def test_skip_invalid_value_is_rejected(self):
        m = dr.read_manifest("duplication:\n  skip: maybe\n")
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("duplication" in e and "skip" in e for e in errors))

    def test_absent_is_valid(self):
        m = dr.read_manifest("paths:\n  features: features\n")
        errors, _ = dr.validate_manifest(m)
        self.assertFalse(any("duplication" in e for e in errors))


class ValidationFeatureFlagsTests(unittest.TestCase):
    def test_known_tools_are_valid(self):
        for tool in ("launchdarkly", "unleash", "flagsmith", "growthbook", "other"):
            m = dr.read_manifest(
                "validation:\n  feature_flags:\n    tool: %s\n" % tool)
            errors, _ = dr.validate_manifest(m)
            self.assertFalse(any("validation" in e for e in errors),
                             "expected %s to be valid; got %r" % (tool, errors))

    def test_unknown_tool_is_rejected(self):
        m = dr.read_manifest(
            "validation:\n  feature_flags:\n    tool: bogus\n")
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("validation.feature_flags.tool" in e for e in errors))

    def test_absent_is_valid(self):
        m = dr.read_manifest("paths:\n  features: features\n")
        errors, _ = dr.validate_manifest(m)
        self.assertFalse(any("validation" in e for e in errors))

    def test_non_dict_feature_flags_does_not_crash(self):
        # A malformed manifest where feature_flags is a scalar.
        m = dr.read_manifest(
            "validation:\n  feature_flags: yes\n")
        # Should not raise; light validation tolerates the bad shape.
        dr.validate_manifest(m)


class ValidationClisTests(unittest.TestCase):
    def test_lists_of_strings_are_valid(self):
        m = dr.read_manifest(
            "validation:\n"
            "  clis:\n"
            "    available: [gh, kubectl, jq]\n"
            "    suggested: [terraform, gcloud]\n")
        errors, _ = dr.validate_manifest(m)
        self.assertFalse(any("validation.clis" in e for e in errors),
                         "expected to be valid; got %r" % (errors,))

    def test_non_list_available_is_rejected(self):
        m = dr.read_manifest(
            "validation:\n  clis:\n    available: gh\n")
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("validation.clis.available" in e for e in errors))

    def test_non_list_suggested_is_rejected(self):
        m = dr.read_manifest(
            "validation:\n  clis:\n    suggested: terraform\n")
        errors, _ = dr.validate_manifest(m)
        self.assertTrue(any("validation.clis.suggested" in e for e in errors))

    def test_absent_is_valid(self):
        m = dr.read_manifest("paths:\n  features: features\n")
        errors, _ = dr.validate_manifest(m)
        self.assertFalse(any("validation.clis" in e for e in errors))


class BlockScalarTests(unittest.TestCase):
    def test_literal_block_scalar(self):
        m = dr.read_manifest("key: |\n  line1\n  line2\n")
        self.assertEqual(m["key"], "line1\nline2")

    def test_folded_block_scalar(self):
        m = dr.read_manifest("key: >\n  line1\n  line2\n")
        self.assertEqual(m["key"], "line1 line2")

    def test_bullet_in_literal_block_scalar_is_text(self):
        # The bug reproducer: `- ` inside `|` is opaque text, NOT a list.
        m = dr.read_manifest("key: |\n  - one\n  - two\n")
        self.assertEqual(m["key"], "- one\n- two")

    def test_block_scalar_followed_by_sibling_key(self):
        m = dr.read_manifest("a: |\n  inner\nb: 2\n")
        self.assertEqual(m["a"], "inner")
        self.assertEqual(m["b"], 2)

    def test_hash_inside_block_scalar_is_content_not_comment(self):
        m = dr.read_manifest("note: |\n  TODO # follow up\n")
        self.assertEqual(m["note"], "TODO # follow up")

    def test_block_scalar_inside_a_list_entry(self):
        text = (
            "items:\n"
            "  - name: first\n"
            "    body: |\n"
            "      - bullet a\n"
            "      - bullet b\n"
            "  - name: second\n"
            "    body: |\n"
            "      hello world\n"
        )
        m = dr.read_manifest(text)
        self.assertEqual(len(m["items"]), 2)
        self.assertEqual(m["items"][0]["body"], "- bullet a\n- bullet b")
        self.assertEqual(m["items"][1]["body"], "hello world")

    def test_chomping_and_indent_indicators_are_accepted(self):
        # The bug reproducer: `>-` is what editors and agents write by default,
        # and the bare-`|`/`>` header regex rejected it. The header then parsed
        # as an ordinary scalar and its continuation lines raised
        # ManifestError, which tracked_feature() swallows — so one feature.md
        # went invisible to the tracker with no diagnostic anywhere.
        for header, expected in (
            ("|", "line1\nline2"),
            ("|-", "line1\nline2"),
            ("|+", "line1\nline2"),
            ("|2", "line1\nline2"),
            ("|2-", "line1\nline2"),
            (">", "line1 line2"),
            (">-", "line1 line2"),
            (">+", "line1 line2"),
            (">2", "line1 line2"),
            (">-2", "line1 line2"),
        ):
            m = dr.read_manifest("key: %s\n  line1\n  line2\n" % header)
            self.assertEqual(m["key"], expected,
                             "header %r parsed wrong" % header)

    def test_indicator_only_applies_to_a_block_header(self):
        # A value that merely starts with `>` or `|` is still a plain scalar.
        m = dr.read_manifest("a: >>\nb: '|-'\nc: 1\n")
        self.assertEqual(m["a"], ">>")
        self.assertEqual(m["b"], "|-")
        self.assertEqual(m["c"], 1)


class InfraValidationTests(unittest.TestCase):
    _BASE = "paths:\n  features: features\n"

    def _validate(self, infra_yaml):
        m = dr.read_manifest(self._BASE + infra_yaml)
        return dr.validate_manifest(m)

    def test_absent_infra_is_valid(self):
        errors, _ = dr.validate_manifest(dr.read_manifest(self._BASE))
        self.assertFalse(any("infra" in e for e in errors))

    def test_valid_http_entry(self):
        errors, _ = self._validate(
            "infra:\n"
            "  auth-emulator:\n"
            "    health:\n"
            "      type: http\n"
            "      url: http://localhost:9099\n"
            "    start:\n"
            "      command: firebase emulators:start --only auth\n"
        )
        self.assertFalse(any("infra" in e for e in errors), errors)

    def test_valid_tcp_entry_with_teardown(self):
        errors, _ = self._validate(
            "infra:\n"
            "  chromedriver:\n"
            "    health:\n"
            "      type: tcp\n"
            "      port: 9515\n"
            "    start:\n"
            "      command: chromedriver --port=9515\n"
            "    teardown: session-end\n"
        )
        self.assertFalse(any("infra" in e for e in errors), errors)

    def test_bad_health_type_rejected(self):
        errors, _ = self._validate(
            "infra:\n"
            "  bad:\n"
            "    health:\n"
            "      type: smoke-signal\n"
            "      url: http://x\n"
            "    start:\n"
            "      command: x\n"
        )
        self.assertTrue(any("infra.bad.health.type" in e for e in errors))

    def test_http_requires_url(self):
        errors, _ = self._validate(
            "infra:\n"
            "  noaddr:\n"
            "    health:\n"
            "      type: http\n"
            "    start:\n"
            "      command: x\n"
        )
        self.assertTrue(any("infra.noaddr.health.url" in e for e in errors))

    def test_tcp_requires_port(self):
        errors, _ = self._validate(
            "infra:\n"
            "  noport:\n"
            "    health:\n"
            "      type: tcp\n"
            "    start:\n"
            "      command: x\n"
        )
        self.assertTrue(any("infra.noport.health.port" in e for e in errors))

    def test_start_command_required(self):
        errors, _ = self._validate(
            "infra:\n"
            "  nostart:\n"
            "    health:\n"
            "      type: tcp\n"
            "      port: 9515\n"
            "    start:\n"
            "      background: true\n"
        )
        self.assertTrue(any("infra.nostart.start.command" in e for e in errors))

    def test_bad_teardown_rejected(self):
        errors, _ = self._validate(
            "infra:\n"
            "  bad:\n"
            "    health:\n"
            "      type: tcp\n"
            "      port: 1\n"
            "    start:\n"
            "      command: x\n"
            "    teardown: nuke-from-orbit\n"
        )
        self.assertTrue(any("infra.bad.teardown" in e for e in errors))

    def test_bad_default_teardown_rejected(self):
        errors, _ = self._validate(
            "infra:\n"
            "  default_teardown: maybe-later\n"
        )
        self.assertTrue(any("infra.default_teardown" in e for e in errors))


class InfraQuirksValidationTests(unittest.TestCase):
    _BASE = "paths:\n  features: features\n"

    def _validate(self, quirks_yaml):
        m = dr.read_manifest(self._BASE + quirks_yaml)
        return dr.validate_manifest(m)

    def test_absent_quirks_is_valid(self):
        errors, _ = dr.validate_manifest(dr.read_manifest(self._BASE))
        self.assertFalse(any("infra_quirks" in e for e in errors))

    def test_valid_quirks_block(self):
        errors, _ = self._validate(
            "infra_quirks:\n"
            "  runtime_pins:\n"
            "    java: '21'\n"
            "    node: '20.x'\n"
            "  port_map_file: ~/.proj-ports.md\n"
            "  framework_constraints:\n"
            "    - 'Flutter web has no hot-reload'\n"
            "  recovery_commands:\n"
            "    coresimulator_wedged: 'killall -9 com.apple.CoreSimulator.CoreSimulatorService'\n"
        )
        self.assertFalse(any("infra_quirks" in e for e in errors), errors)

    def test_quirks_not_mapping_rejected(self):
        errors, _ = self._validate("infra_quirks: hello\n")
        self.assertTrue(any("infra_quirks must be a mapping" in e for e in errors))

    def test_bad_port_map_file_rejected(self):
        errors, _ = self._validate("infra_quirks:\n  port_map_file: 42\n")
        self.assertTrue(any("port_map_file" in e for e in errors))

    def test_bad_framework_constraints_rejected(self):
        errors, _ = self._validate(
            "infra_quirks:\n"
            "  framework_constraints:\n"
            "    not_a_list_of_str: true\n"
        )
        self.assertTrue(any("framework_constraints" in e for e in errors))


class TestFixtureParity(unittest.TestCase):
    def _with(self, fixture_parity):
        m = dr.read_manifest(VALID_MANIFEST)
        m.setdefault("acceptance", {})["fixture_parity"] = fixture_parity
        return m

    def test_valid_fixture_parity_passes(self):
        errors, _ = dr.validate_manifest(self._with({"check": "make db-parity"}))
        self.assertEqual([e for e in errors if "fixture_parity" in e], [])

    def test_missing_check_is_error(self):
        errors, _ = dr.validate_manifest(self._with({"note": "oops"}))
        self.assertTrue(any("fixture_parity.check" in e for e in errors))

    def test_empty_check_is_error(self):
        errors, _ = dr.validate_manifest(self._with({"check": "   "}))
        self.assertTrue(any("fixture_parity.check" in e for e in errors))

    def test_absent_fixture_parity_is_fine(self):
        errors, _ = dr.validate_manifest(dr.read_manifest(VALID_MANIFEST))
        self.assertEqual([e for e in errors if "fixture_parity" in e], [])


class TestWorktreePreview(unittest.TestCase):
    def _with(self, wp):
        m = dr.read_manifest(VALID_MANIFEST)
        m["infra_quirks"] = {"worktree_preview": wp}
        return m

    def test_string_ok(self):
        errors, _ = dr.validate_manifest(self._with("set THEME_PATH; docker restart web"))
        self.assertEqual([e for e in errors if "worktree_preview" in e], [])

    def test_non_string_is_error(self):
        errors, _ = dr.validate_manifest(self._with(["a", "b"]))
        self.assertTrue(any("worktree_preview" in e for e in errors))


class TestQuotedColonListItems(unittest.TestCase):
    def test_quoted_list_items_with_colons_parse_as_strings(self):
        text = (
            "infra_quirks:\n"
            "  framework_constraints:\n"
            '    - "Flutter web has no hot-reload: full rebuild required"\n'
            '    - "Apache opcache: cold restart after schema change"\n'
        )
        m = dr.read_manifest(text)
        self.assertEqual(
            m["infra_quirks"]["framework_constraints"],
            [
                "Flutter web has no hot-reload: full rebuild required",
                "Apache opcache: cold restart after schema change",
            ],
        )
        errors = []
        dr._validate_infra_quirks(errors, m)
        self.assertEqual(errors, [])


class TestEffectiveAutonomy(unittest.TestCase):
    M = {"autonomy": {"default_level": "medium",
                      "path_overrides": [{"paths": ["src/payments/**"], "max_level": "low"}]}}

    def ea(self, rec, paths=("src/a.py",), m=None):
        return dr.effective_autonomy(rec, self.M if m is None else m, paths)

    def test_level_passes_through(self):
        self.assertEqual(self.ea({"autonomy_level": "high"}), "high")

    def test_missing_or_invalid_is_low(self):
        self.assertEqual(self.ea({}), "low")
        self.assertEqual(self.ea({"autonomy_level": "bogus"}), "low")

    def test_path_override_caps_only_matching_paths(self):
        rec = {"autonomy_level": "high"}
        self.assertEqual(self.ea(rec, ["src/payments/x.py"]), "low")
        self.assertEqual(self.ea(rec, ["src/a.py"]), "high")

    def test_unknown_paths_apply_every_cap(self):
        self.assertEqual(self.ea({"autonomy_level": "high"}, None), "low")

    def test_fix_starts_at_manifest_default(self):
        self.assertEqual(self.ea({"severity": "low", "blocks_user": False}), "medium")

    def test_blocks_user_fails_closed(self):
        for v in ("true", "True", "yes", "1", "maybe", True):
            self.assertEqual(self.ea({"severity": "low", "blocks_user": v}), "low", v)
        for v in ("false", "no", "0", False, None):
            self.assertEqual(self.ea({"severity": "low", "blocks_user": v}), "medium", v)

    def test_severity_casing(self):
        self.assertEqual(self.ea({"severity": " Critical "}), "low")

    def test_empty_diff_applies_every_cap(self):
        rec = {"autonomy_level": "high"}
        self.assertEqual(self.ea(rec, []), "low")
        self.assertIn("every cap applies", dr.autonomy_decision(rec, self.M, [])[1][0])

    def test_reasons(self):
        lvl, why = dr.autonomy_decision({"autonomy_level": "high"}, self.M, ["src/payments/x.py"])
        self.assertEqual((lvl, why), ("low", ["capped by path_override src/payments/**"]))
        self.assertEqual(dr.autonomy_decision({}, self.M, ["a"])[1], ["missing or invalid level"])

    def test_no_valid_manifest_is_low(self):
        self.assertEqual(dr.effective_autonomy({"autonomy_level": "high"}, None, ["a"]), "low")

    def _repo(self, d):
        import subprocess
        g = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
        g("init", "-q"); g("config", "user.email", "a@b"); g("config", "user.name", "a")
        os.makedirs(d + "/.engineer"); os.makedirs(d + "/f"); os.makedirs(d + "/src/payments")
        open(d + "/.engineer/manifest.yml", "w").write("methodology_version: 1\nroadmap:\n  type: local\ntracker:\n  type: local\nautonomy:\n  default_level: high\n")
        open(d + "/f/feature.md", "w").write("---\nautonomy_level: high\n---\n")
        open(d + "/fix.md", "w").write("---\nseverity: critical\n---\n")
        open(d + "/src/payments/x.py", "w").write("x = 1\n" * 20)
        g("add", "."); g("commit", "-qm", "i"); g("branch", "-M", "main")
        g("update-ref", "refs/remotes/origin/main", "HEAD")
        return g

    def test_changed_paths_lists_rename_sides_and_untracked(self):
        with tempfile.TemporaryDirectory() as d:
            g = self._repo(d)
            os.rename(d + "/src/payments/x.py", d + "/y.py")
            open(d + "/\u00e9.py", "w").write("")
            g("add", "-A", "y.py", "src")
            self.assertEqual(sorted(dr.changed_paths(d)),
                             sorted(["src/payments/x.py", "y.py", "\u00e9.py"]))

    def test_cli(self):
        import json, subprocess, sys
        with tempfile.TemporaryDirectory() as d:
            self._repo(d)
            open(d + "/new.py", "w").write("")
            run = lambda t: json.loads(subprocess.run(
                [sys.executable, dr.__file__, "--autonomy", t], capture_output=True, text=True).stdout)
            self.assertEqual(run(d + "/f")["level"], "high")
            self.assertEqual(run(d + "/fix.md"), {"level": "low", "reasons": ["fix record: manifest default_level", "critical fix"]})

    def test_critical_or_blocking_fix_is_low(self):
        self.assertEqual(self.ea({"severity": "critical"}), "low")
        self.assertEqual(self.ea({"severity": "low", "blocks_user": True}), "low")


class TestNoRawAutonomy(unittest.TestCase):
    """Every gate goes through effective_autonomy: no other source file names the raw field."""
    # resolve is the one reader; ontology validates the enum; tracker_local lists
    # frontmatter keys to sync; register.tsx only displays.
    ALLOWED = {"dae_resolve.py", "dae_ontology.py", "dae_tracker_local.py", "register.tsx"}

    def test_only_allowlisted_sources_name_autonomy_level(self):
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        bad = []
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in ("node_modules", "tests", "__pycache__")]
            for f in files:
                if (f.endswith((".py", ".ts", ".tsx")) and not f.startswith("test_")
                        and f not in self.ALLOWED
                        and "autonomy_level" in open(os.path.join(d, f), encoding="utf-8").read()):
                    bad.append(os.path.relpath(os.path.join(d, f), root))
        self.assertEqual(bad, [], "call dae_resolve.effective_autonomy / --autonomy instead")


class TestGatePolicy(unittest.TestCase):
    """gate_profile is read in one place; every script goes through dr.gate_profile."""

    def gp(self, front_matter):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "feature.md"), "w", encoding="utf-8") as fh:
                fh.write("---\n%s\n---\n" % front_matter)
            return dr.gate_profile(d)

    def test_block_and_flow_forms_agree(self):
        want = {"size": "XS", "front": "auto", "verify": "human", "lane": "express", "warnings": []}
        self.assertEqual(self.gp("size: XS\ngate_profile:\n  front: auto\n  verify: human\n  lane: express"), want)
        self.assertEqual(self.gp("size: XS\ngate_profile: {front: auto, verify: human, lane: express}"), want)

    def test_lane_text_inside_another_value_is_not_the_lane(self):
        self.assertEqual(self.gp("gate_profile: {lane: full, note: lane: express}")["lane"], "full")
        self.assertEqual(self.gp("gate_profile: {note: lane: express}")["lane"], "full")

    def test_top_level_lane_is_ignored(self):
        self.assertEqual(self.gp("lane: express")["lane"], "full")

    def test_fails_closed(self):
        for fm in ("", "gate_profile: [oops", "gate_profile: {lane: expres, verify: yes}", "gate_profile: auto"):
            got = self.gp(fm)
            self.assertEqual((got["lane"], got["verify"]), ("full", "human"), fm)
        with tempfile.TemporaryDirectory() as d:  # no feature.md at all
            self.assertEqual(dr.gate_profile(d)["lane"], "full")

    def test_non_utf8_feature_md_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "feature.md"), "wb") as fh:
                fh.write(b"\xff\xfe\x00")
            got = dr.gate_profile(d)
            self.assertEqual((got.lane, got.verify), ("full", "human"))

    def test_gate_profile_returns_the_legacy_warning(self):
        got = self.gp("gate_profile: {front: auto, verify: heavy}")
        self.assertEqual(got.verify, "human")
        self.assertEqual(len(got.warnings), 1)

    def test_migrate_verify_touches_frontmatter_only(self):
        body = "---\ngate_profile:\n  verify: light\n---\nOld docs said verify: light here.\n"
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "feature.md")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
            self.assertTrue(dr.migrate_verify(d))
            self.assertEqual(open(path, encoding="utf-8").read(), body.replace("verify: light\n---", "verify: human\n---"))
            self.assertFalse(dr.migrate_verify(d))

    def test_legacy_verify_warns_and_reads_human(self):
        for old in ("light", "standard", "heavy"):
            prof, problems = dr.gate_profile_check({"gate_profile": {"verify": old}})
            self.assertEqual(prof["verify"], "human")
            self.assertEqual([s for s, _ in problems], ["warning"])

    def test_unknown_value_or_key_is_an_error(self):
        _, problems = dr.gate_profile_check({"gate_profile": {"verify": "paranoid", "tier": "x"}})
        self.assertEqual([s for s, _ in problems], ["error", "error"])


def _offenders(root, allowed, needles):
    """Source files under root (not tests) holding any needle, outside the allowlist."""
    bad = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in ("node_modules", "tests", "__pycache__")]
        for f in files:
            if f.endswith((".py", ".ts", ".tsx")) and not f.startswith("test_") and f not in allowed:
                text = open(os.path.join(d, f), encoding="utf-8").read()
                if any(n in text for n in needles):
                    bad.append(os.path.relpath(os.path.join(d, f), root))
    return bad


_SRC_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


class TestNoRawGateProfile(unittest.TestCase):
    """No other source file reads the gate_profile or lane field: call dae_resolve.gate_profile."""
    ALLOWED = {"dae_resolve.py", "dae_ontology.py"}  # reader; validation findings
    RAW = ('"gate_profile"', "'gate_profile'", "gate_profile:", '"lane"', "'lane'")

    def test_only_allowlisted_sources_name_gate_profile_or_lane(self):
        self.assertEqual(_offenders(_SRC_ROOT, self.ALLOWED, self.RAW), [], "call dae_resolve.gate_profile instead")

    def test_every_raw_read_form_is_caught(self):
        for src in ('fm["lane"]', "fm['lane']", 'fm["gate_profile"]["lane"]', 'fm.get("lane")',
                    'fm.get("gate_profile")', "gate_profile: {lane: express}"):
            with tempfile.TemporaryDirectory() as d:
                with open(os.path.join(d, "rogue.py"), "w", encoding="utf-8") as fh:
                    fh.write("x = %s\n" % src)
                self.assertEqual(_offenders(d, self.ALLOWED, self.RAW), ["rogue.py"], src)


class TestNoRawFeatureMd(unittest.TestCase):
    """feature.md frontmatter is read in one place: dae_resolve.feature_frontmatter."""
    # reader; writers that flip status; the lead-time metric (lenient, advisory); compact only names it (kept set)
    ALLOWED = {"dae_resolve.py", "dae_ship.py", "dae_reconcile.py", "dae_metrics.py", "dae_compact.py"}
    RAW = ('"feature.md"', "'feature.md'", '/feature.md"', "/feature.md'")

    def test_only_allowlisted_sources_name_feature_md(self):
        self.assertEqual(_offenders(_SRC_ROOT, self.ALLOWED, self.RAW), [], "call dae_resolve.feature_frontmatter instead")

    def test_every_raw_read_form_is_caught(self):
        for src in ('open(os.path.join(d, "feature.md"))', "open(os.path.join(d, 'feature.md'))",
                    'Path(d, "feature.md").read_text()', '(Path(d) / "feature.md").read_text()',
                    'open(f"{d}/feature.md")', "open(f'{d}/feature.md')"):
            with tempfile.TemporaryDirectory() as d:
                with open(os.path.join(d, "rogue.py"), "w", encoding="utf-8") as fh:
                    fh.write("x = %s\n" % src)
                self.assertEqual(_offenders(d, self.ALLOWED, self.RAW), ["rogue.py"], src)


class TestFeatureFrontmatter(unittest.TestCase):
    def fm(self, data):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "feature.md"), "wb") as fh:
                fh.write(data)
            return dr.feature_frontmatter(d)

    def test_unreadable_and_unterminated_are_errors(self):
        for data in (b"\xff\xfe\x00", b"---\nsize: [M\n---\n", b"---\ngate_profile: {a: b\n---\n"):
            fm, err = self.fm(data)
            self.assertEqual(fm, {})
            self.assertTrue(err.startswith("feature.md unreadable"), data)

    def test_trailing_comment_after_a_flow_value_is_ignored(self):
        lines = {
            "child_features: []                    # Stripe SCA/3DS pulled in-scope \u2026": ("child_features", []),
            "child_features: [010-booking-grpc-server]   # spun out per ADR-001 \u2026": ("child_features", ["010-booking-grpc-server"]),
            "gate_profile: { front: bundled, verify: standard }   # size M default (was S: auto/heavy)":
                ("gate_profile", {"front": "bundled", "verify": "standard"}),
            "gate_profile: { front: auto, verify: standard, lane: full } # promoted from express \u2026":
                ("gate_profile", {"front": "auto", "verify": "standard", "lane": "full"}),
        }
        for line, (key, want) in lines.items():
            fm, err = self.fm(("---\nsize: M\n%s\n---\n" % line).encode())
            self.assertIsNone(err, line)
            self.assertEqual(fm[key], want, line)
            self.assertEqual(self.fm(("---\nsize: M\n%s\n---\n" % line.split("#")[0]).encode()), (fm, None))
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "feature.md"), "w").write(
                "---\nsize: M\ngate_profile: { front: auto, verify: standard, lane: full } # promoted\n---\n")
            got = dr.gate_profile(d)
            self.assertEqual((got.verify, got.lane, got.front), ("human", "full", "auto"))
            self.assertEqual(len(got.warnings), 1)

    def test_hash_inside_quotes_is_not_a_comment(self):
        fm, err = self.fm(b'---\ntitle: "a # b"   # real comment\ngate_profile: {lane: express}\n---\n')
        self.assertIsNone(err)
        self.assertEqual(fm["title"], "a # b")

    def test_flow_precision(self):
        self.assertEqual(self.fm(b"---\ntags: [a, b]\n---\n"), ({"tags": ["a", "b"]}, None))
        self.assertEqual(self.fm(b'---\ntitle: "[WIP] foo"\n---\n'), ({"title": "[WIP] foo"}, None))
        self.assertEqual(self.fm(b"---\ntitle: '{x'\n---\n")[1], None)
        self.assertIn("unreadable", self.fm(b"---\ntitle: [WIP] foo\n---\n")[1])  # invalid YAML

    def test_unterminated_fence_is_an_error(self):
        for data in (b"---\ncreated: 2026-12-22\n", b"\xef\xbb\xbf---\nsize: M\n"):
            self.assertIn("unterminated frontmatter", self.fm(data)[1] or "", data)

    def test_readable_and_missing(self):
        self.assertEqual(self.fm(b"---\nsize: M\ngate_profile: {lane: full}\n---\n"),
                         ({"size": "M", "gate_profile": {"lane": "full"}}, None))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(dr.feature_frontmatter(d), ({}, None))
            self.assertFalse(dr.feature_exists(d))


if __name__ == "__main__":
    unittest.main(verbosity=2)
