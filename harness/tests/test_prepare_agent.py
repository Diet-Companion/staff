import os
import tempfile
import unittest

from helpers import SCHEMA, STAFF, load

from common import HarnessError
from prepare_agent import build_prompt, cli_schema

AGENT = os.path.join(STAFF, "plugins", "staff-product", "agents", "analyst.md")
PLUGINS = os.path.join(STAFF, "plugins")


class PrepareAgentTest(unittest.TestCase):
    def test_prompt_has_agent_body_skills_and_contract(self):
        prompt, tools = build_prompt(AGENT, PLUGINS)
        self.assertEqual(tools, ["Glob", "Grep", "Read"])
        self.assertFalse(prompt.startswith("---"))
        for marker in ("You are the **Analyst**", "# Preloaded skill `staff-core:strategy-shared`",
                       "# Preloaded skill `staff-product:requirements`",
                       "# Preloaded skill `staff-product:elicitation`", "# Harness contract"):
            self.assertIn(marker, prompt)
        self.assertLess(prompt.index("strategy-shared`"), prompt.index("requirements`"))

    def test_write_tools_fail_closed(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "bad.md")
        with open(path, "w") as fh:
            fh.write("---\nname: bad\ntools: Read, Bash\n---\nbody\n")
        with self.assertRaises(HarnessError):
            build_prompt(path, PLUGINS)

    def test_cli_schema_drops_unsupported_keywords_only(self):
        full = load(os.path.relpath(SCHEMA, os.path.join(STAFF, "harness", "tests", "fixtures")))
        cli = cli_schema(full)
        text = repr(cli)
        for kw in ("$schema", "minContains", "maxContains"):
            self.assertNotIn(f"'{kw}'", text)
        self.assertEqual(cli["required"], full["required"])
        self.assertEqual(cli["$defs"]["text"], full["$defs"]["text"])

    def test_cli_schema_has_no_top_level_combinators(self):
        # The API rejects allOf/anyOf/oneOf at the top level of a tool input schema
        # (live run 44932111796). The full schema keeps them for validate_output.py.
        full = load(os.path.relpath(SCHEMA, os.path.join(STAFF, "harness", "tests", "fixtures")))
        self.assertIn("allOf", full)
        cli = cli_schema(full)
        for kw in ("allOf", "anyOf", "oneOf", "if", "then", "else", "not"):
            self.assertNotIn(kw, cli)
        self.assertEqual(cli["properties"].keys(), full["properties"].keys())
        self.assertEqual(cli["type"], "object")


class NarrowToTypeTest(unittest.TestCase):
    """--artifact-type: the type branch's required list and its question rules bind the CLI schema."""
    SCHEMA = {
        "type": "object", "additionalProperties": False, "required": ["artifact_type", "questions"],
        "properties": {
            "artifact_type": {"enum": ["requirements", "tests", "code"]},
            "questions": {"type": "array", "items": {"$ref": "#/$defs/question"}},
            "findings": {"type": "array"}, "extra": {"type": "string"}},
        "$defs": {"question": {"type": "object", "properties": {"id": {"type": "string"},
                                                                "kind": {"enum": ["scope", "rules"]}}}},
        "allOf": [
            {"if": {"properties": {"artifact_type": {"const": "requirements"}}},
             "then": {"required": ["extra"], "properties": {"questions": {"items": {"required": ["kind"]}},
                                                             "findings": {"items": {"required": ["x"]}}}}},
            {"if": {"properties": {"artifact_type": {"const": "tests"}}},
             "then": {"properties": {"questions": {"items": {"properties": {"kind": {"enum": ["oracle"]}}}}}}},
        ],
    }

    def validate(self, cli, doc):
        import jsonschema
        return [e.message for e in jsonschema.Draft7Validator(cli).iter_errors(doc)]

    def test_requirements_branch_rules_are_lifted(self):
        cli = cli_schema(self.SCHEMA, "requirements")
        self.assertNotIn("allOf", cli)
        self.assertEqual(cli["properties"]["artifact_type"], {"const": "requirements"})
        self.assertEqual(cli["required"], ["artifact_type", "questions", "extra"])
        self.assertEqual(cli["properties"]["questions"], {"allOf": [
            {"type": "array", "items": {"$ref": "#/$defs/question"}}, {"items": {"required": ["kind"]}}]})
        # Only question rules are lifted; other per-type property rules stay validate_output.py's.
        self.assertEqual(cli["properties"]["findings"], {"type": "array"})
        base = {"artifact_type": "requirements", "extra": "x"}
        self.assertEqual(self.validate(cli, {**base, "questions": [{"id": "Q-001", "kind": "scope"}]}), [])
        self.assertTrue(self.validate(cli, {**base, "questions": [{"id": "Q-001"}]}))

    def test_each_type_gets_only_its_own_branch(self):
        tests = cli_schema(self.SCHEMA, "tests")
        self.assertEqual(tests["required"], ["artifact_type", "questions"])
        self.assertEqual(tests["properties"]["questions"]["allOf"][1],
                         {"items": {"properties": {"kind": {"enum": ["oracle"]}}}})
        code = cli_schema(self.SCHEMA, "code")
        self.assertEqual(code["properties"]["questions"], self.SCHEMA["properties"]["questions"])
        self.assertEqual(cli_schema(self.SCHEMA)["properties"]["questions"], self.SCHEMA["properties"]["questions"])

    def test_real_review_schema_still_narrows(self):
        with open(os.path.join(PLUGINS, "staff-review", "schemas", "review-output.schema.json")) as fh:
            import json
            full = json.load(fh)
        for t in full["properties"]["artifact_type"]["enum"]:
            cli = cli_schema(full, t)
            for kw in ("allOf", "anyOf", "oneOf", "if", "then", "else", "not"):
                self.assertNotIn(kw, cli, t)
        with self.assertRaises(HarnessError):
            cli_schema(full, "poetry")


if __name__ == "__main__":
    unittest.main()
