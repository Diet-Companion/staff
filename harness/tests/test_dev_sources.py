"""The sources a Developer run always gets in its input (S-DEV-023)."""
import json
import os
import tempfile
import unittest

from helpers import STAFF, run_cli
from test_developer_harness import ENTRY, MAP_SCHEMA, fm, product, write

import dev_sources as S
from common import HarnessError
from dev_bundle import load_truth, readiness

REPO = "example/shop"


def shop():
    """test_developer_harness.product() with a core, AGENTS.md files and records with text."""
    d = product()
    write(d, "knowledge/product-core.md", "# Core\n\nOne owner.\n")
    for path in ("AGENTS.md", "src/api/AGENTS.md", "docs/AGENTS.md", "src/node_modules/x/AGENTS.md"):
        write(d, path, f"{path}\n")
    write(d, "requirements/orders/REQ-012.md", "---\nid: REQ-012\ntype: story\nstatus: ready\ntitle: Orders\nintent: Order food\n"
          "scope: [one shop]\nquality: {none: No quality target applies.}\nrevision: [{change: added}]\nacceptance_criteria:\n"
          "  - {id: REQ-012/AC-001, then: total is 12, cites: [R-004], since: 2026-12-01}\n  - {id: REQ-012/AC-002, then: refused}\n"
          "  - {id: REQ-012/AC-003, status: retired}\n---\n")
    write(d, "knowledge/rules/orders/R-004.md", fm({"id": "R-004", "status": "active", "statement": "Round half up", "cites": ["R-005"],
                                                    "accepted_by": "someone"}))
    write(d, "knowledge/rules/orders/R-005.md", fm({"id": "R-005", "status": "active", "statement": "Two decimals"}))
    write(d, "architecture/system/adr/ADR-003.md", fm({"id": "ADR-003", "status": "accepted", "decision": {"chosen": "a"}, "options": [
        {"key": "a", "constraints": [{"id": "ADR-003/C-001", "statement": "One store"}, {"id": "ADR-003/C-002", "statement": "No cache"}]},
        {"key": "b", "constraints": [{"id": "ADR-003/C-003", "statement": "Not chosen"}]}]}))
    return d


def sources(body, kind="implement", entry=ENTRY):
    d = shop()
    return S.sources(d, kind, entry, "Order", body, readiness(load_truth(d), kind, body, True)[1])


class SourcesTest(unittest.TestCase):
    def test_a_build_gets_its_acs_and_their_rules_in_full(self):
        out = sources("Area: `system`\nACs: REQ-012/AC-001\n\nADR-003, IF-002@0.8.0 and IF-002@1.0.0")
        self.assertEqual(out["acs"], [{"id": "REQ-012/AC-001", "then": "total is 12", "cites": ["R-004"], "since": "2026-12-01"}])
        self.assertEqual(out["requirements"], [{"id": "REQ-012", "title": "Orders", "intent": "Order food", "scope": ["one shop"]}])
        self.assertEqual(out["rules"], [{"id": "R-004", "status": "active", "statement": "Round half up", "cites": ["R-005"]}])
        self.assertEqual(out["product_core"], {"path": "knowledge/product-core.md", "lines": ["# Core", "", "One owner."]})
        self.assertEqual([a["path"] for a in out["agents_md"]], ["AGENTS.md", "src/api/AGENTS.md"])
        self.assertEqual(out["designs"], [{"id": "ADR-003", "status": "accepted", "path": "architecture/system/adr/ADR-003.md"},
                                          {"id": "IF-002@1.0.0", "status": "approved", "path": "architecture/system/interfaces/IF-002.md", "spec": None}])
        self.assertEqual(out["constraints"], [])
        json.dumps(out)

    def test_a_fix_gets_its_target_and_the_rules_the_target_cites(self):
        out = sources("Target: R-004", "fix")
        self.assertEqual(([r["id"] for r in out["rules"]], out["acs"], out["requirements"]), (["R-004", "R-005"], [], []))
        out = sources("Target: REQ-012/AC-001, not REQ-012/AC-003 or REQ-099/AC-001", "fix")
        self.assertEqual(([a["id"] for a in out["acs"]], [r["id"] for r in out["rules"]]), (["REQ-012/AC-001"], ["R-004"]))
        out = sources("Target: ADR-003/C-002 and ADR-003/C-003", "fix")
        self.assertEqual(out["constraints"], [{"id": "ADR-003/C-002", "statement": "No cache"}])       # only the chosen option's

    def test_agents_files_above_and_inside_the_source(self):
        d = tempfile.mkdtemp()
        for path in ("AGENTS.md", "packages/AGENTS.md", "packages/a/AGENTS.md", "packages/b/AGENTS.md"):
            write(d, path, "x")
        self.assertEqual(S.agents_files(d, ["packages/a/**"]), ["AGENTS.md", "packages/AGENTS.md", "packages/a/AGENTS.md"])
        self.assertEqual(S.agents_files(d, []), ["AGENTS.md"])

    def test_a_product_without_a_core(self):
        d = product()
        self.assertIsNone(S.sources(d, "implement", None, "", "", {"acs": []})["product_core"])

    def test_cited_decisions(self):
        def comment(cid, body, login="boss", kind="User", number=7):
            return {"id": cid, "body": body, "user": {"login": login, "type": kind}, "created_at": "2026-12-01T00:00:00Z",
                    "issue_url": f"https://api.github.com/repos/{REPO}/issues/{number}"}
        threads = {7: [comment(71, "Show no warning."), comment(72, "A guest's wish", login="guest")], 21: [comment(211, "Mine", number=21)]}
        by_id = {str(c["id"]): c for t in threads.values() for c in t}
        text = "".join(f"- https://github.com/{REPO}/issues/{n}#issuecomment-{c}\n" for n, c in ((7, 71), (7, 72), (21, 211)))
        found, missing = S.decisions(REPO, 21, text, {"boss"}, lambda n: threads[int(n)], lambda cid: by_id[cid])
        self.assertEqual(([(d["ref"], d["body"]) for d in found], missing), ([(f"{REPO}#7 comment 71", "Show no warning.")], ["comment 72"]))

    def test_the_limit_leaves_an_earlier_draft_out(self):
        big = "x" * S.MAX_BYTES
        self.assertLess(S.check_size({"untrusted": {"previous_draft": {"files": big}}, "developer": {}}), 200)
        with self.assertRaises(HarnessError) as err:
            S.check_size({"untrusted": {"issue": {"body": big}}, "developer": {}})
        self.assertEqual(err.exception.reason, "input_too_large")


class CliTest(unittest.TestCase):
    def run_bundle(self, body, *args):
        d = shop()
        write(d, ".staff/code.yml", json.dumps({"version": 1, "areas": {"system": ENTRY}}))
        write(d, ".staff/areas.yml", "areas:\n  orders:\n    paths: [requirements/orders/**]\n  system:\n    paths: [src/**]\n")
        path = os.path.join(d, "input.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"run": {"ticket_kind": "implement"}, "untrusted": {"issue": {
                "ref": f"{REPO}#21", "title": "Order", "body": body, "author_is_operator": True}, "comments": []}}, fh)
        r = run_cli("dev_bundle.py", "--input", path, "--product-dir", d, "--code-map-schema", MAP_SCHEMA,
                    "--areas", os.path.join(d, ".staff", "areas.yml"), *args)
        with open(path, encoding="utf-8") as fh:
            return r, json.load(fh)

    def test_only_a_ready_ticket_gets_them(self):
        r, data = self.run_bundle("Area: `system`\nACs: REQ-012/AC-001")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([a["id"] for a in data["developer"]["sources"]["acs"]], ["REQ-012/AC-001"])
        self.assertNotIn("operator_decisions", data["untrusted"])                      # fetched only with --repo
        r, data = self.run_bundle("Area: `system`\nACs: REQ-013/AC-001")
        self.assertEqual((r.returncode, data["developer"]["readiness"]["status"]), (0, "waiting"))
        self.assertNotIn("sources", data["developer"])

    def test_a_repo_needs_the_operators(self):
        self.assertEqual(self.run_bundle("Area: `system`\nACs: REQ-012/AC-001", "--repo", REPO)[0].returncode, 2)
        operators = os.path.join(STAFF, "governance", "operators.yml")
        r, data = self.run_bundle("Area: `system`\nACs: REQ-012/AC-001", "--repo", REPO, "--operators", operators)
        self.assertEqual((r.returncode, data["untrusted"]["operator_decisions"], data["untrusted"]["decisions_not_found"]), (0, [], []), r.stderr)


if __name__ == "__main__":
    unittest.main()
