"""The selection of a ticket review's scope (S-BA-068): what is in it, what moves a hash, and what is left out first."""
import copy
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import review_selection as R
from common import HarnessError

REQ = {"id": "REQ-001", "type": "story", "title": "Plan a day", "status": "ready", "quality": {"none": "none applies"},
       "intent": {"need": "plan"}, "scope": {"in": []}, "revision": [{"change": "first"}],
       "acceptance_criteria": [
           {"id": "REQ-001/AC-001", "key": {"target_id": "plan"}, "then": ["It is saved"], "cites": ["R-001"]},
           {"id": "REQ-001/AC-002", "key": {"target_id": "showPlan"}, "then": ["It is shown"], "cites": ["A-001"]},
           {"id": "REQ-001/AC-003", "status": "retired", "then": ["old"]}]}


def adr(num, *, status="accepted", area="plans", drivers=(), rejected="", **kw):
    return {"id": f"ADR-{num}", "title": f"Decision {num}", "status": status, "area": area, "drivers": list(drivers),
            "decision": {"chosen": "a"}, "options": [
                {"key": "a", "summary": f"Option a of {num}", "constraints": [{"id": f"ADR-{num}/C-001", "statement": f"Rule of {num}"}]},
                {"key": "b", "summary": f"Rejected {rejected}", "constraints": [{"id": f"ADR-{num}/C-002", "statement": "never"}]}], **kw}


SPEC = {"paths": {
    "/plan": {"parameters": [{"$ref": "#/components/parameters/Day"}],
              "post": {"operationId": "savePlan", "summary": "Save a plan. It obeys R-001.", "requestBody": {"$ref": "#/components/schemas/Plan"}},
              "get": {"operationId": "showPlan", "summary": "Show it."}},
    "/all": {"get": {"operationId": "listAll", "summary": "For REQ-000 to REQ-003.", "x": {"$ref": "#/components/schemas/Other"}}},
    "/ping": {"get": {"operationId": "ping", "summary": "Is it up? Yes."}}},
    "components": {"parameters": {"Day": {"name": "day"}}, "schemas": {
        "Plan": {"items": {"$ref": "#/components/schemas/Line"}}, "Line": {"type": "object", "x": {"$ref": "#/components/schemas/Plan"}},
        "Other": {"type": "string"}, "Unused": {"type": "number"}}}}
IF_001 = {"id": "IF-001", "owner": "CMP-001", "cites": ["REQ-001"], "versions": [
    {"version": "1.0.0", "status": "replaced", "replacement": "IF-001@1.9.0"},
    {"version": "1.9.0", "status": "approved", "spec": "architecture/old.json"},
    {"version": "1.10.0", "status": "approved", "spec": "architecture/new.json"},
    {"version": "2.0.0", "status": "draft", "spec": "architecture/draft.json"}]}


def base_files():
    md = {"requirements/plans/REQ-001.md": REQ,
          "knowledge/rules/plans/R-001.md": {"id": "R-001", "statement": "Only today", "status": "active", "accepted": "2026-01-01"},
          "architecture/system/interfaces/IF-001.md": IF_001,
          "architecture/plans/components/CMP-001.md": {"id": "CMP-001", "name": "backend"},
          "architecture/plans/components/CMP-002.md": {"id": "CMP-002", "name": "unrelated"}}
    for record in (adr("001", drivers=["REQ-001"]), adr("002", rejected="because of REQ-001"), adr("003", area="system"),
                   adr("004", area="billing"), adr("005", status="proposed", drivers=["REQ-001"]),
                   adr("006", context={"text": "REQ-000 to REQ-004 need it"})):
        md[f"architecture/{record['area']}/adr/{record['id']}.md"] = record
    return md, {"architecture/new.json": SPEC, "architecture/old.json": {"paths": {"/plan": {"get": {"operationId": "showPlan"}}}}}


BODY = "Area: `plans`\n\n**ACs:**\nREQ-001/AC-001, REQ-001/AC-002\n"


class Selection(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.md, self.specs = base_files()
        self.md, self.specs = copy.deepcopy(self.md), copy.deepcopy(self.specs)

    def select(self, body=BODY, title="Plan"):
        for rel, text in [(p, f"---\n{yaml.safe_dump(v)}---\nProse\n") for p, v in self.md.items()] + [(p, json.dumps(v)) for p, v in self.specs.items()]:
            path = os.path.join(self.dir, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        return R.select(self.dir, "plans", title, body)

    def ids(self, selection, group):
        return [i["id"] for i in selection["scope"][group]]

    def links(self, selection):
        return {k: (v["link"], v["acs"]) for k, v in selection["scope"]["interfaces"][0]["links"].items()}


class Scope(Selection):
    def test_what_is_in_it(self):
        s = self.select()
        self.assertEqual(self.ids(s, "acs"), ["REQ-001/AC-001", "REQ-001/AC-002"])
        self.assertEqual(self.ids(s, "rules"), ["R-001"])
        # 001 drives the requirement, 006 names it in a range. 002 names it only in a rejected option, 005 isn't accepted.
        self.assertEqual(self.ids(s, "adrs"), ["ADR-001", "ADR-006"])
        self.assertEqual(self.ids(s, "interfaces"), ["IF-001@1.10.0"])
        self.assertEqual([c["id"] for c in s["context"]["constraints"]], ["ADR-002/C-001", "ADR-003/C-001"])
        self.assertEqual([c["id"] for c in s["context"]["components"]], ["CMP-001"])
        self.assertEqual(set(s["context"]["requirements"][0]), {"id", "title", "type", "status", "intent", "scope"})
        self.assertNotIn("Rejected", json.dumps(s["scope"]))

    def test_what_the_ticket_names_joins(self):
        s = self.select(BODY + "ADR-004 and ADR-005 apply, against IF-001@1.0.0.")
        self.assertEqual(self.ids(s, "adrs"), ["ADR-001", "ADR-004", "ADR-006"])
        self.assertEqual(self.ids(s, "interfaces"), ["IF-001@1.9.0"])  # what replaced 1.0.0

    def test_one_ac_brings_only_its_own_sources(self):
        s = self.select("ACs: REQ-001/AC-002")
        self.assertEqual((self.ids(s, "acs"), self.ids(s, "rules")), (["REQ-001/AC-002"], []))

    def test_nothing_to_review(self):
        for body in ("no AC here", "ACs: REQ-001/AC-003", "ACs: REQ-009/AC-001"):
            with self.subTest(body=body), self.assertRaises(HarnessError) as err:
                self.select(body)
            self.assertEqual(err.exception.reason, "nothing_to_review")

    def test_a_record_or_spec_that_cannot_be_read_fails(self):
        def twice():
            self.md["architecture/plans/adr/copy.md"] = adr("001")

        def no_spec():
            self.md["architecture/system/interfaces/IF-001.md"]["versions"][2]["spec"] = "architecture/../x.json"

        def broken():
            path = os.path.join(self.dir, "architecture/plans/adr/ADR-009.md")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("---\nid: ADR-009\n  status: [accepted\n---\n")
        for change in (twice, no_spec, broken):
            with self.subTest(change=change.__name__):
                self.setUp()
                change()
                with self.assertRaises(HarnessError) as err:
                    self.select()
                self.assertEqual(err.exception.reason, "input_invalid")


class Interfaces(Selection):
    def test_links(self):
        s = self.select()
        self.assertEqual(self.links(s), {"savePlan": ("ac", ["REQ-001/AC-001"]),  # its rule
                                         "showPlan": ("ac", ["REQ-001/AC-002"]),  # its target_id
                                         "listAll": ("requirement", [])})         # a range
        text = s["scope"]["interfaces"][0]["text"]
        self.assertEqual([o["name"] for o in text["operations"]], ["showPlan", "savePlan", "listAll", "ping"])
        self.assertEqual(text["operations"][3], {"name": "ping", "path": "GET /ping", "summary": "Is it up?"})
        self.assertEqual([d.rsplit("/", 1)[1] for d in text["definitions"]], ["Day", "Line", "Other", "Plan"])

    def test_an_ac_named_in_a_reached_definition_links_the_operation(self):
        schemas = self.specs["architecture/new.json"]["components"]["schemas"]
        schemas["Other"]["description"] = "Filled for REQ-001/AC-001."
        self.specs["architecture/new.json"]["paths"]["/ping"]["get"]["x"] = {"$ref": "#/components/schemas/Pong"}
        schemas["Pong"] = {"description": "REQ-001 and R-001 apply; REQ-001/AC-009 is no AC of the ticket."}
        s = self.select()
        self.assertEqual(self.links(s)["listAll"], ("ac", ["REQ-001/AC-001"]))  # through Other
        self.assertNotIn("ping", self.links(s))  # a requirement, a rule or another AC in a definition links nothing
        self.assertIn("#/components/schemas/Other", s["scope"]["interfaces"][0]["text"]["definitions"])

    def test_an_operation_the_ticket_names_counts_for_no_ac(self):
        self.assertEqual(self.links(self.select(BODY + "Use `ping` first."))["ping"], ("ac", []))


class NamedIds(unittest.TestCase):
    def test_ranges_and_lists(self):
        for text, want in (("REQ-009 to REQ-011", {"REQ-009", "REQ-010", "REQ-011"}), ("ADR-001 to 003", {"ADR-001", "ADR-002", "ADR-003"}),
                           ("REQ-001 to REQ-999", {"REQ-001", "REQ-999"}),  # too wide to be meant
                           ("REQ-002/AC-001 to AC-003", {"REQ-002", "REQ-002/AC-001", "REQ-002/AC-002", "REQ-002/AC-003"}),
                           ("REQ-002/AC-001, AC-004 and AC-006", {"REQ-002", "REQ-002/AC-001", "REQ-002/AC-004", "REQ-002/AC-006"}),
                           ("ADR-004/C-002, XR-12 and R-003", {"ADR-004", "ADR-004/C-002", "R-003"})):
            with self.subTest(text=text):
                self.assertEqual(R.named_ids(text), want)


class Hashes(Selection):
    def changed(self, change):
        self.setUp()
        before = R.hashes(self.select())
        change()
        after = R.hashes(self.select())
        return sorted(k for k in {**before, **after} if before.get(k) != after.get(k))

    def test_only_what_the_review_compares_moves_a_hash(self):
        req = lambda: self.md["requirements/plans/REQ-001.md"]
        record = lambda n: self.md[f"architecture/plans/adr/ADR-{n}.md"]
        paths = lambda: self.specs["architecture/new.json"]["paths"]
        schemas = lambda: self.specs["architecture/new.json"]["components"]["schemas"]
        cases = [
            (lambda: req()["acceptance_criteria"][0].update(then=["It is kept"]), ["REQ-001/AC-001"]),
            (lambda: req()["revision"].append({"change": "second"}), []),
            (lambda: self.md["knowledge/rules/plans/R-001.md"].update(statement="Any day"), ["R-001"]),
            (lambda: self.md["knowledge/rules/plans/R-001.md"].update(accepted="2026-02-02"), []),
            (lambda: record("001")["options"][0]["constraints"][0].update(statement="New"), ["ADR-001"]),
            (lambda: record("001")["options"][1].update(summary="Other"), []),
            (lambda: record("001").update(exceptions=[{"id": "x"}]), ["ADR-001"]),
            (lambda: record("005").update(status="accepted"), ["ADR-005"]),           # a design accepted later
            (lambda: record("001").update(status="superseded"), ["ADR-001"]),
            (lambda: paths()["/plan"]["post"].update(description="More"), ["IF-001@1.10.0"]),
            (lambda: schemas()["Line"].update(type="array"), ["IF-001@1.10.0"]),      # reached through Plan
            (lambda: schemas()["Unused"].update(type="string"), []),
            (lambda: paths()["/ping"]["get"].update(description="Elsewhere"), []),
            (lambda: paths().update({"/new": {"get": {"operationId": "added"}}}), ["IF-001@1.10.0"])]  # the list changes
        for n, (change, want) in enumerate(cases):
            with self.subTest(n=n):
                self.assertEqual(self.changed(change), want)

    def test_key_order_does_not_matter(self):
        self.assertEqual(R.digest({"a": 1, "b": [2]}), R.digest({"b": [2], "a": 1}))


class Fit(Selection):
    def setUp(self):
        super().setUp()
        self.specs["architecture/new.json"]["paths"]["/all"]["get"]["description"] = "y" * 3000
        for n in ("002", "003"):
            self.md[f"architecture/{'plans' if n == '002' else 'system'}/adr/ADR-{n}.md"]["options"][0]["constraints"][0]["statement"] = "z" * 2000

    def test_everything_fits(self):
        s = self.select()
        out = R.fit(s, 100_000, plan_block={"steps": []})
        self.assertEqual((out["not_compared"], out["scope"], "specs" in out), ([], s["scope"], False))
        self.assertIn("plan_block", out["context"])

    def test_the_order_in_which_parts_go(self):
        s = self.select()
        before, whole, steps, limit = copy.deepcopy(s), R.hashes(s), [], R.size(s)
        while True:
            try:
                out = R.fit(s, limit, plan_block={"steps": ["x" * 500]})
            except HarnessError as err:
                self.assertEqual(err.reason, "input_too_large")
                break
            if out["not_compared"] not in steps:
                steps.append(out["not_compared"])
            self.assertLessEqual(R.size(out), limit)
            self.assertEqual(R.hashes(out), whole)  # the hash stays that of the full text
            limit = R.size(out) - 1
        self.assertEqual(steps[-1], ["CMP-001", "plan_block", "IF-001@1.10.0#listAll", "ADR-002/C-001", "ADR-003/C-001"])
        self.assertTrue(all(b[:len(a)] == a for a, b in zip(steps, steps[1:])))
        self.assertEqual(s, before)

    def test_the_layout_holds_everything_in_fewer_bytes(self):
        def same(value):
            self.assertEqual(json.loads(R.layout(value)), json.loads(json.dumps(value, default=str)))
        s = {k: v for k, v in self.select().items() if k != "specs"}
        same(s)
        self.assertLess(len(R.layout(s)), len(json.dumps(s, indent=1, ensure_ascii=False)))
        long = "x" * (R.LINE_CHARS + 1)
        for value in (None, "", long, [], {}, [[]], {"a": {}}, {"a": [long, 'q"\n\\', "\u2028 é"], "b": {"c": long, "d: e": [1, 2.5, True, None]}},
                      {200: long, True: [long], None: 1}, {"200": {"when": datetime.date(2026, 12, 29), "x": long}}):
            with self.subTest(value=str(value)[:40]):
                same(value)
        # One line per part that fits; only a single text that is longer than that goes over.
        lines = R.layout({"items": [{"id": f"ADR-{n}/C-001", "statement": "y" * 400} for n in range(9)], "one": long}).split("\n")
        self.assertEqual([sum("ADR-" in x for x in lines), max(len(x) for x in lines if long not in x) <= R.LINE_CHARS], [9, True])

    def test_a_left_out_operation_stays_in_the_list(self):
        s = self.select()
        out = R.fit(s, R.size(s) - 2500)
        text = out["scope"]["interfaces"][0]["text"]
        self.assertIn("listAll", [o["name"] for o in text["operations"]])
        self.assertEqual(sorted(text["linked"]), ["savePlan", "showPlan"])
        self.assertNotIn("#/components/schemas/Other", text["definitions"])


if __name__ == "__main__":
    unittest.main()
