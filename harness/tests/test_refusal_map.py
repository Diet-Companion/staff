"""refusal_map.py: every whole-output refusal the harness raises reaches the run record as a code the
agent's code list defines (S-GEN-029, S-GEN-074, OD-GEN-11), so the report never counts it as `other`."""
import copy
import json
import os
import re
import unittest

from helpers import HARNESS, STAFF

import refusal_map
from common import OUTPUT_REFUSALS
from experience_report import OTHER, CodeLists

PLUGINS = os.path.join(STAFF, "plugins")
CORE_LIST = os.path.join(HARNESS, "schemas", "code-lists.json")
# Listed in OUTPUT_REFUSALS, but no validator raises it yet.
UNRAISED = {"severity_order"}


def raised_in_validator():
    with open(os.path.join(HARNESS, "validate_output.py"), encoding="utf-8") as fh:
        return set(re.findall(r'HarnessError\("([a-z_]+)"', fh.read())) & OUTPUT_REFUSALS


def record_agent(unit):
    """The run record's `agent` and review type for an eval unit."""
    agent, _, review_type = unit.partition("/")
    return agent, review_type or None


class RefusalMapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lists = CodeLists(PLUGINS)
        cls.listed_agents = set()
        for data in cls.lists.lists:
            cls.listed_agents |= set(data.get("agents") or [])

    def test_every_raised_refusal_belongs_to_a_unit(self):
        raised = set().union(*map(set, refusal_map.RAISES.values()))
        self.assertEqual(raised_in_validator() - raised, set())
        self.assertEqual(raised - OUTPUT_REFUSALS, set())
        self.assertEqual(OUTPUT_REFUSALS - raised, UNRAISED)

    def test_units_are_listed_agents(self):
        self.assertEqual(set(refusal_map.RAISES) - self.listed_agents, set())
        self.assertEqual(set(refusal_map.ROLE_CODES) - set(refusal_map.RAISES), set())

    def test_role_codes_rename_only_reasons_the_unit_raises(self):
        for unit, codes in refusal_map.ROLE_CODES.items():
            self.assertEqual(set(codes) - set(refusal_map.RAISES[unit]), set(), unit)

    def test_every_refusal_resolves_in_the_units_code_list(self):
        for unit, reasons in refusal_map.RAISES.items():
            agent, review_type = record_agent(unit)
            for reason in reasons:
                code = refusal_map.record_code(unit, reason)
                with self.subTest(unit=unit, reason=reason, code=code):
                    self.assertNotEqual(self.lists.refusal_code(agent, code, review_type), OTHER)
                    # A refused reviewer run has no type in its record: the code still resolves.
                    self.assertNotEqual(self.lists.refusal_code(agent, code), OTHER)

    def test_core_list_holds_exactly_what_no_role_list_covers(self):
        with open(CORE_LIST, encoding="utf-8") as fh:
            core = set(json.load(fh)["refusals"]["common"]["codes"])
        roles_only = copy.copy(self.lists)
        roles_only.lists = [d for d in self.lists.lists if d["plugin"] != "staff-core"]
        needed = set()
        for unit, reasons in refusal_map.RAISES.items():
            agent, review_type = record_agent(unit)
            for reason in reasons:
                code = refusal_map.record_code(unit, reason)
                if roles_only.refusal_code(agent, code, review_type) == OTHER:
                    needed.add(code)
        self.assertEqual(core, needed)

    def test_eval_unit(self):
        self.assertEqual(refusal_map.eval_unit("reviewer", "tests"), "reviewer/tests")
        self.assertEqual(refusal_map.eval_unit("reviewer", None), "reviewer")
        self.assertEqual(refusal_map.eval_unit("architect", "tests"), "architect")


if __name__ == "__main__":
    unittest.main()
