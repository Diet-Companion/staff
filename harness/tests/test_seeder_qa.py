"""The seeding agent of test-gen-api's eval sets (S-GEN-067, S-QA-049): its prompt, harness contract and schema."""
import json
import os
import unittest

from jsonschema import Draft202012Validator

from helpers import STAFF
from prepare_agent import CONTRACTS, build_prompt, cli_schema

META = os.path.join(STAFF, "plugins", "staff-meta")
AGENT = os.path.join(META, "agents", "seeder-qa.md")
SCHEMA = os.path.join(META, "schemas", "seeder-qa-output.schema.json")
PATCH = "--- a/backend/src/a.ts\n+++ b/backend/src/a.ts\n@@ -1 +1 @@\n-x\n+y\n"


def output(**over):
    out = {"schema_version": 1, "agent": "seeder-qa", "kind": "api-op", "summary": "s",
           "ticket": {"label": "qa:tests", "title": "API tests: things", "body": "Area: `system`\nLayer: api\n"},
           "seed_patch": PATCH, "reference_test": {"name": "symptom.api.test.ts", "content": "test"},
           "spec": {"operation": "createThing", "ac": "REQ-001/AC-001",
                    "location": {"path": "backend/src/a.ts", "symbol": "createThing"},
                    "category": "boundary", "symptom": "x", "corrected": "y"}}
    out.update(over)
    return out


class SeederQaTest(unittest.TestCase):
    def setUp(self):
        with open(SCHEMA) as fh:
            self.schema = json.load(fh)
        Draft202012Validator.check_schema(self.schema)
        self.validator = Draft202012Validator(self.schema)

    def test_schema(self):
        self.assertEqual(list(self.validator.iter_errors(output())), [])
        spec = output()["spec"]
        bad = [output(extra=1), output(agent="seeder-developer"), output(kind="fix"),
               output(ticket={"label": "dev:fix", "title": "T", "body": "b"}),
               output(reference_test={"name": "symptom.ts", "content": "t"}),
               output(spec=dict(spec, ac="REQ-001")), output(spec=dict(spec, category="other")),
               output(spec=dict(spec, location={"path": "../a.ts", "symbol": "f"})), output(seed_patch="")]
        for out in bad:
            self.assertTrue(list(self.validator.iter_errors(out)), out)
        self.assertNotIn("$schema", json.dumps(cli_schema(self.schema)))

    def test_prompt_and_contract(self):
        prompt, tools = build_prompt(AGENT, os.path.join(STAFF, "plugins"), contract="seeder-qa")
        self.assertEqual(tools, ["Glob", "Grep", "Read"])                       # read-only (S-SEC-010)
        self.assertIn(CONTRACTS["seeder-qa"], prompt)
        self.assertIn("`plan.operation`", CONTRACTS["seeder-qa"])
        self.assertNotEqual(CONTRACTS["seeder-qa"], CONTRACTS["seeder-analyst"])
        with open(AGENT) as fh:
            agent = fh.read()
        for point in ("`Area:`", "`Layer: api`", "readiness check", "operationId", "40 lines", "telltale",
                      "both build", "existing API tests pass", "fails with an assertion"):
            self.assertIn(point, agent)                     # the prompt states every point of the validity check


if __name__ == "__main__":
    unittest.main()
