"""The measures a ticket list is made from (S-DEV-048): what still has to be built, what belongs together, and the sizes."""
import base64
import copy
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import ticket_measures as M
from common import HarnessError
from test_review_selection import Selection

APP, BOSS, OTHER = 1, 2, 3
FULL = [{"ac": "REQ-001/AC-001", "part": "full"}]


def pull(acs=FULL, user=APP, **kw):
    block = base64.b64encode(json.dumps({"implements_acs": acs}).encode()).decode()
    return {"user": {"id": user}, "state": "closed", "merged_at": "2026-01-01T00:00:00Z",
            "body": f"#### Decide first\n<!-- staff-pr-block:v1 {block} -->", **kw}


class Declared(Selection):
    def declared(self, *pulls):
        return M.declared(pulls, {APP}, {BOSS})

    def test_a_merged_or_open_pr_by_the_app_or_the_operator(self):
        for pr in (pull(), pull(user=BOSS), pull(merged_at=None, state="open")):
            self.assertEqual(self.declared(pr), {"REQ-001/AC-001"})

    def test_what_declares_nothing(self):
        for name, pr in {"closed unmerged": pull(merged_at=None), "another account": pull(user=OTHER),
                         "partial": pull([{"ac": "REQ-001/AC-001", "part": "partial"}]), "no body": pull(body=None),
                         "not base64": pull(body="<!-- staff-pr-block:v1 abc -->"),
                         "not an object": pull(body=f"<!-- staff-pr-block:v1 {base64.b64encode(b'[1]').decode()} -->"),
                         "not an AC": pull([{"ac": "REQ-001", "part": "full"}])}.items():
            with self.subTest(name):
                self.assertEqual(self.declared(pr), set())


class Measures(Selection):
    def measures(self, built=()):
        return M.measures(self.select(), set(built))

    def test_ids_and_numbers_only(self):
        m = self.measures()
        self.assertEqual([(a["id"], a["req"], a["rules"]) for a in m["acs"]],
                         [("REQ-001/AC-001", "REQ-001", ["R-001"]), ("REQ-001/AC-002", "REQ-001", [])])
        self.assertEqual(sorted(m["sources"]), ["ADR-001", "ADR-006", "IF-001@1.10.0", "R-001"])
        self.assertTrue(all(n > 0 for n in [*m["sources"].values(), *(a["bytes"] for a in m["acs"])]))
        self.assertEqual(m["limits"], {"developer.acs_per_slice": 12, "reviewer/ticket.input_bytes": 150_000})
        self.assertNotIn("saved", json.dumps(m))

    def test_acs_that_cite_one_rule_are_linked(self):
        acs = self.md["requirements/plans/REQ-001.md"]["acceptance_criteria"]
        acs[1]["cites"] = ["A-001", "R-001"]
        self.assertEqual(self.measures()["links"], [{"rule": "R-001", "acs": ["REQ-001/AC-001", "REQ-001/AC-002"]}])
        self.assertEqual(self.measures(["REQ-001/AC-001"])["links"], [])              # what is built links nothing

    def test_only_cites_links(self):
        acs = self.md["requirements/plans/REQ-001.md"]["acceptance_criteria"]
        acs[1]["then"] = ["It follows R-001"]
        self.assertEqual(self.measures()["links"], [])

    def test_a_built_ac_is_listed_apart(self):
        m = self.measures(["REQ-001/AC-001", "REQ-009/AC-001"])
        self.assertEqual(([a["id"] for a in m["acs"]], m["built"]), (["REQ-001/AC-002"], ["REQ-001/AC-001"]))

    def test_unreadable_cites_stop_the_run(self):
        for cites in ("R-001", [{"id": "R-001"}]):
            acs = copy.deepcopy(self.md["requirements/plans/REQ-001.md"]["acceptance_criteria"])
            acs[0]["cites"] = cites
            self.md["requirements/plans/REQ-001.md"]["acceptance_criteria"] = acs
            with self.subTest(cites=cites), self.assertRaises(HarnessError) as err:
                self.measures()
            self.assertEqual(err.exception.reason, "measures_unreadable")
