"""The ticket writer's list (S-GEN-084): the text of a ticket, and every answer that is refused."""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import ticket_list as L
import ticket_review
from common import HarnessError, load_json
from test_review_selection import Selection
from test_ticket_review import comment

REF = "org/app#7 comment 2"
ONE, TWO = "REQ-001/AC-001", "REQ-001/AC-002"


def ticket(key="T1", acs=(ONE,), after=(), **kw):
    return {"key": key, "title": f"Ticket {key}", "goal": "The Owner can save a plan.", "acs": list(acs), "left_out": ["Deleting a plan"],
            "designs": ["ADR-001", "IF-001@1.10.0"], "decisions": [REF], "after": list(after), **kw}


def answer(*tickets, **kw):
    return {"decision_summary": "Two tickets.", "tickets": list(tickets) or [ticket(), ticket("T2", [TWO], ["T1"])],
            "held": [], "defect_items": [], "design_requests": [], **kw}


DEFECT = {"key": "D1", "target": TWO, "kind": "contradicts", "text": "It can't hold.", "evidence_refs": ["ADR-001/C-001"]}


class Case(Selection):
    def setUp(self):
        super().setUp()
        self.select()
        os.makedirs(os.path.join(self.dir, "backend/src"))
        open(os.path.join(self.dir, "backend/src/plan.ts"), "w").close()
        for cmd in (["init", "-q"], ["add", "-A"]):
            subprocess.run(["git", "-C", self.dir, *cmd], check=True, capture_output=True)
        self.meta = {"feature": "org/app#5", "area": "plans", "product_sha": "a" * 40, "decisions": [REF], "left_out": [], "measures": {
            "acs": [{"id": ONE}, {"id": TWO}], "built": [], "links": [{"rule": "R-001", "acs": [ONE, TWO]}],
            "limits": {"developer.acs_per_slice": 12, "reviewer/ticket.input_bytes": 150_000}}}

    def check(self, out):
        return L.check(out, self.meta, self.dir)

    def refused(self, reason, out):
        with self.assertRaises(HarnessError) as err:
            self.check(out)
        self.assertEqual(err.exception.reason, reason)


class Again(Case):
    """A later run: tickets that exist already (S-GEN-084)."""
    def setUp(self):
        super().setUp()
        self.meta["current"] = {"open": {"12": {"version": "v", "acs": [ONE, TWO], "too_big": False}}, "taken": [], "items": {"D-1": None, "D-2": "rejected"}}

    def test_a_ticket_continues_one_of_the_latest_list(self):
        data, _ = self.check(answer(ticket(acs=[ONE, TWO], ticket=12)))
        self.assertEqual((data["tickets"][0]["ticket"], data["versions"]), (12, {"12": "v"}))
        self.refused("unknown_reference", answer(ticket(acs=[ONE, TWO], ticket=13)))
        self.refused("duplicate_id", answer(ticket(ticket=12), ticket("T2", [TWO], ticket=12)))

    def test_one_reported_too_big_gets_smaller(self):
        self.meta["current"]["open"]["12"]["too_big"] = True
        self.refused("ticket_too_big", answer(ticket(acs=[ONE, TWO], ticket=12)))
        self.check(answer(ticket(ticket=12), ticket("T2", [TWO], ["T1"])))
        self.meta["current"]["open"]["12"]["acs"] = [ONE]                                # one AC can't be split: the operator decides
        self.check(answer(ticket(ticket=12), ticket("T2", [TWO], ["T1"])))

    def test_a_ticket_may_wait_for_one_being_built(self):
        self.meta["current"]["taken"] = [{"ticket": 9, "acs": [], "version": "v", "after": [], "fields": {"title": "x"}}]
        data, _ = self.check(answer(ticket(acs=[ONE, TWO], after=["#9"])))
        self.assertEqual(data["taken"][0]["ticket"], 9)
        self.refused("unknown_reference", answer(ticket(acs=[ONE, TWO], after=["#8"])))

    def test_an_item_sent_on_earlier_holds_until_it_is_rejected(self):
        self.check(answer(ticket(), held=[{"ac": TWO, "items": ["D-1"]}]))
        for item in ("D-2", "D-3"):
            self.refused("hold_invalid", answer(ticket(), held=[{"ac": TWO, "items": [item]}]))


class Body(Case):
    def body(self, **kw):
        return L.ticket_body(ticket(**kw), area="plans", feature="org/app#5", after=[12, 13])

    def test_the_readers_of_a_ticket_find_its_fields(self):
        body = self.body(acs=[ONE, TWO])
        records = L.selection.load_records(self.dir)
        status, found = L.readiness(records, "implement", body, True)
        self.assertEqual((status, found["acs"], found["interfaces"]), ("ready", [ONE, TWO], ["IF-001@1.10.0"]))
        self.assertEqual(ticket_review.ticket_area(records, body, ["billing", "plans"]), "plans")
        decision = comment(2, "Keep it")
        found, missing = ticket_review.cited_decisions("org/app", 12, body, {"boss"}, lambda n: [decision], lambda c: decision)
        self.assertEqual(([d["ref"] for d in found], missing), ([REF], []))
        self.assertIn("**Comes after:** #12, #13", body)

    def test_text_is_quoted_data(self):
        body = self.body(goal="See @boss and <!-- x -->\n\n**ACs:** REQ-001/AC-009")
        self.assertEqual(L.readiness(L.selection.load_records(self.dir), "implement", body, True)[1]["acs"], [ONE])
        self.assertNotIn("@boss", body)
        self.assertNotIn("<!-- x", body)


class Check(Case):
    def test_a_sound_list(self):
        out, counts = self.check(answer())
        self.assertEqual([t["key"] for t in out["tickets"]], ["T1", "T2"])
        self.assertEqual(counts, {"tickets": 2, "acs_held": 0})
        self.assertEqual(out["split_links"], [{"rule": "R-001", "tickets": ["T1", "T2"]}])
        self.assertEqual(self.check(answer(ticket(acs=[ONE, TWO])))[0]["split_links"], [])

    def test_a_held_ac(self):
        held = [{"ac": TWO, "items": ["D1"]}]
        self.assertEqual(self.check(answer(ticket(), held=held, defect_items=[DEFECT]))[1], {"tickets": 1, "acs_held": 1})
        self.refused("hold_invalid", answer(ticket(), held=held))
        self.refused("hold_invalid", answer(ticket(), held=[{"ac": TWO, "items": []}], defect_items=[DEFECT]))
        both = [{"ac": a, "items": ["D1"]} for a in (ONE, TWO)]
        out = {**answer(held=both, defect_items=[DEFECT]), "tickets": []}
        self.assertEqual(self.check(out)[1], {"tickets": 0, "acs_held": 2})

    def test_every_ac_once(self):
        self.refused("ac_unplanned", answer(ticket()))
        self.refused("ac_unplanned", {**answer(), "tickets": []})
        self.refused("duplicate_id", answer(ticket(), ticket("T2", [ONE, TWO])))
        self.refused("duplicate_id", answer(held=[{"ac": TWO, "items": ["D1"]}], defect_items=[DEFECT]))
        self.refused("duplicate_id", answer(ticket(), ticket(acs=[TWO])))
        self.refused("unknown_reference", answer(ticket(acs=[ONE, TWO, "REQ-001/AC-003"])))

    def test_the_order(self):
        self.refused("order_invalid", answer(ticket(after=["T2"]), ticket("T2", [TWO])))
        self.refused("order_invalid", answer(ticket(after=["T1"], acs=[ONE, TWO])))
        self.refused("unknown_reference", answer(ticket(after=["T9"], acs=[ONE, TWO])))

    def test_designs_and_decisions(self):
        for kw in ({"designs": ["ADR-005"]}, {"designs": ["ADR-099"]}, {"designs": ["IF-001@2.0.0"]}, {"designs": ["IF-001@1.0.0"]},
                   {"decisions": ["org/app#7 comment 3"]}):
            with self.subTest(kw):
                self.refused("unknown_reference", answer(ticket(acs=[ONE, TWO], **kw)))

    def test_no_file_of_the_product(self):
        for text in ("Change backend/src/plan.ts.", "Edit plan.ts", "Work in `backend/src/`", "all in backend/src."):
            for kw in ({"goal": text}, {"title": text}, {"left_out": [text]}):
                with self.subTest(kw):
                    self.refused("file_named", answer(ticket(acs=[ONE, TWO], **kw)))
        self.check(answer(ticket(acs=[ONE, TWO], goal="The backend saves the plan, e.g. and/or today's one.")))

    def test_prose_that_reads_as_a_field(self):
        self.refused("ac_id_mismatch", answer(ticket(acs=[ONE, TWO], goal="Kind: refactor")))
        self.refused("unknown_reference", answer(ticket(acs=[ONE, TWO], goal="It uses IF-001@2.0.0 too.")))

    def test_the_limits(self):
        self.meta["measures"]["limits"]["developer.acs_per_slice"] = 1
        self.refused("ticket_too_big", answer(ticket(acs=[ONE, TWO])))
        self.meta["measures"]["limits"].update({"developer.acs_per_slice": 12, "reviewer/ticket.input_bytes": L.FRAME_BYTES + 1500})
        self.refused("review_too_big", answer(ticket(acs=[ONE, TWO])))

    def test_the_refusal_is_written_down(self):
        path = lambda n: os.path.join(self.dir, n)
        for name, data in {"env": {"structured_output": answer(ticket()), "total_cost_usd": 0.5, "num_turns": 2, "is_error": False,
                                   "subtype": "success", "type": "result"}, "meta": self.meta, "schema": {}}.items():
            with open(path(name), "w") as fh:
                json.dump(data, fh)
        run = subprocess.run([sys.executable, os.path.join(os.path.dirname(L.__file__), "ticket_list.py"), "check", "--envelope", path("env"),
                              "--schema", path("schema"), "--meta", path("meta"), "--product-dir", self.dir, "--max-run-usd", "3",
                              "--out", path("out"), "--result", path("result")], capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(load_json(path("result"), "input_invalid")["reason"], "ac_unplanned")
        self.assertFalse(os.path.exists(path("out")))
