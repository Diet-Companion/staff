"""The ticket writer's plugin (S-GEN-084): its prompt builds with no tool but Read, and its schema fits the check's answers."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from common import HarnessError, load_json
from helpers import STAFF
from prepare_agent import build_prompt, cli_schema
from test_ticket_list import DEFECT, TWO, answer, ticket
from validate_output import check_schema

PLUGIN = os.path.join(STAFF, "plugins", "staff-planning")
SCHEMA = load_json(os.path.join(PLUGIN, "schemas", "ticket-list-output.schema.json"), "agent_invalid")
REQUEST = {"key": "R1", "target": "IF-001@1.10.0", "need": "element", "missing": "No field for it.", "evidence_refs": [TWO]}


class Plugin(unittest.TestCase):
    def test_the_prompt(self):
        prompt, tools = build_prompt(os.path.join(PLUGIN, "agents", "ticket-writer.md"), os.path.join(STAFF, "plugins"), contract="ticket-writer")
        self.assertEqual(tools, ["Read"])
        for part in ("You are the **ticket writer**", "# Preloaded skill `staff-core:strategy-shared`",
                     "# Preloaded skill `staff-planning:ticket-writing`", "# Harness contract"):
            self.assertIn(part, prompt)

    def test_the_schema_takes_the_answers_the_check_takes(self):
        check_schema(answer(), SCHEMA)
        check_schema({**answer(ticket(), held=[{"ac": TWO, "items": ["D1", "R1"]}], defect_items=[DEFECT], design_requests=[REQUEST])}, SCHEMA)
        later = answer(ticket(ticket=12, after=["#9"]), held=[{"ac": TWO, "items": ["D-1", "DR-2"]}])          # a later run
        check_schema(later, SCHEMA)
        self.assertEqual(cli_schema(SCHEMA)["required"], SCHEMA["required"])

    def test_the_schema_refuses(self):
        for name, bad in {"no AC": ticket(acs=[]), "an AC twice": ticket(acs=[TWO, TWO]), "a design without version": ticket(designs=["IF-001"]),
                          "an extra field": {**ticket(), "files": []}, "a link as decision": ticket(decisions=["https://example.com"]),
                          "a number as key": ticket(after=["9"]), "ticket zero": ticket(ticket=0)}.items():
            with self.subTest(name), self.assertRaises(HarnessError):
                check_schema(answer(bad), SCHEMA)


if __name__ == "__main__":
    unittest.main()
