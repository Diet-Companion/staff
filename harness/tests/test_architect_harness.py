"""The Architect's harness path: input, prompt, output checks, comments, run record."""
import copy
import datetime
import json
import os
import re
import tempfile
import unittest

import yaml
from helpers import FIXTURES, STAFF, run_cli

from build_input import build
from common import HarnessError
from prepare_agent import build_prompt, cli_schema
from render_architect import MAX_COMMENT_CHARS, fenced, render, req_tickets
from run_record import role_fields
from validate_output import architecture_truth, check_architect, check_schema, normalise_architect, order_questions

PLUGINS = os.path.join(STAFF, "plugins")
AGENT = os.path.join(PLUGINS, "staff-engineering", "agents", "architect.md")
SCHEMA = os.path.join(PLUGINS, "staff-engineering", "schemas", "architect-output.schema.json")
FIX = os.path.join(FIXTURES, "architect")
CAP_CHARS = int(15_000 * 3.2)  # S-GEN-009
REPO = "Diet-Companion/diet-companion"
BOT = "diet-companion-engineering[bot]"


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return json.load(fh)


def expect_for(doc, comments=None):
    """The input a run of this fixture would have had."""
    ops = comments if comments is not None else [
        {"ref": a["comment_ref"], "author_kind": "operator"} for a in doc["answers_applied"]]
    return {"run": {"trigger": doc["trigger"]["kind"], "intake_ref": doc["trigger"]["ref"]},
            "product": {"areas": ["orders", "billing", "catalog", "system"]},
            "untrusted": {"comments": ops}}


class Args:
    run_id, run_url, stage = "123-1", "", 1
    model, staff_sha = "claude-sonnet-5-5", "c" * 40


class InputTest(unittest.TestCase):
    def event(self, comment=None):
        ev = {"repository": {"full_name": REPO},
              "issue": {"number": 40, "title": "Design: stack", "body": "Initial stack", "user": {"login": "giokur"},
                        "html_url": f"https://github.com/{REPO}/issues/40"}}
        if comment:
            ev["comment"] = comment
        return ev

    def test_architect_trigger_and_comment_kinds(self):
        comments = [
            {"id": 1, "user": {"login": "giokur", "type": "User"}, "body": "Q-001: b"},
            {"id": 2, "user": {"login": "giokur", "type": "User"}, "body": "/architect"},
            {"id": 3, "user": {"login": BOT, "type": "Bot"}, "body": "drafts"},
            {"id": 4, "user": {"login": "diet-companion-analyst[bot]", "type": "Bot"}, "body": "analyst"},
        ]
        data = build(self.event(), comments, {"giokur"}, ["catalog", "system"], BOT, "1-1",
                     "knowledge/product-core.md", True, agent="architect")
        self.assertEqual(data["kind"], "architect_input")
        self.assertEqual(data["run"]["trigger"], "arch_design")
        self.assertEqual([c["author_kind"] for c in data["untrusted"]["comments"]], ["operator", "architect_app"])
        self.assertIn("architect_app", data["comment_kinds"])
        answer = build(self.event({"id": 5}), [], {"giokur"}, ["catalog"], BOT, "1-1",
                       "knowledge/product-core.md", True, agent="architect")
        self.assertEqual(answer["run"]["trigger"], "answer")

    def test_analyst_unchanged(self):
        data = build(self.event(), [], {"giokur"}, ["catalog"], "diet-companion-analyst[bot]", "1-1",
                     "knowledge/product-core.md", True)
        self.assertEqual((data["kind"], data["run"]["trigger"]), ("analyst_input", "label"))
        self.assertEqual(set(data["comment_kinds"]), {"operator", "analyst_app"})


class PromptTest(unittest.TestCase):
    def test_reference_preloaded_within_budget(self):
        prompt, tools = build_prompt(AGENT, PLUGINS, ["staff-engineering:architecture-reference"], contract="architect")
        self.assertEqual(tools, ["Glob", "Grep", "Read"])
        self.assertIn("# Preloaded skill `staff-engineering:architecture-reference`", prompt)
        self.assertIn("on-demand reference is available in this run", prompt)
        self.assertLess(len(prompt), CAP_CHARS)

    def test_cli_schema_has_no_top_level_combinators(self):
        with open(SCHEMA, encoding="utf-8") as fh:
            cli = cli_schema(json.load(fh))
        self.assertFalse({"allOf", "anyOf", "oneOf", "if", "then", "else"} & set(cli))


class CheckArchitectTest(unittest.TestCase):
    def assert_reason(self, doc, reason, expect=None):
        with self.assertRaises(HarnessError) as ctx:
            check_architect(doc, expect or expect_for(doc))
        self.assertEqual(ctx.exception.reason, reason)

    def adr(self, doc):
        return next(a for a in doc["artifacts"] if a["type"] == "adr")

    def test_fixtures_pass(self):
        with open(SCHEMA, encoding="utf-8") as fh:
            schema = json.load(fh)
        for name in ("architect-design.json", "architect-blocked.json", "architect-drift.json"):
            doc = load(name)
            with self.subTest(name):
                check_schema(doc, schema)
                check_architect(doc, expect_for(doc))

    def test_trigger_and_area(self):
        doc = load("architect-design.json")
        exp = expect_for(doc)
        exp["run"]["intake_ref"] = "ticket#99"
        self.assert_reason(doc, "trigger_mismatch", exp)
        doc["artifacts"][0]["area"] = "nowhere"
        self.assert_reason(doc, "unknown_area")

    def test_constraints_options_and_ids(self):
        doc = load("architect-design.json")
        self.adr(doc)["options"][1]["constraints"][0]["id"] = "ADR-009/C-001"
        self.assert_reason(doc, "constraint_id_mismatch")
        doc = load("architect-design.json")
        self.adr(doc)["recommended"]["option"] = "z"
        self.assert_reason(doc, "option_mismatch")
        doc = load("architect-design.json")
        q = next(q for q in doc["questions"] if q.get("adr"))
        q["options"] = list(reversed(q["options"]))
        self.assert_reason(doc, "option_mismatch")
        doc = load("architect-design.json")
        doc["artifacts"].append(copy.deepcopy(doc["artifacts"][0]))
        self.assert_reason(doc, "duplicate_id")

    def test_stage_one_drafts_only(self):
        doc = load("architect-design.json")
        self.adr(doc)["status"] = "accepted"
        self.assert_reason(doc, "stage_violation")
        with self.assertRaises(HarnessError) as ctx:
            check_architect(doc, expect_for(doc))
        self.assertIn("(adr) has status accepted, not proposed", str(ctx.exception))   # enums only: blind-safe
        doc = load("architect-design.json")
        iface = next(a for a in doc["artifacts"] if a["type"] == "interface")
        iface["versions"][0]["status"] = "approved"
        self.assert_reason(doc, "stage_violation")

    def decide(self, doc, outcome="accepted", chosen="b"):
        ref = f"{REPO}#40 comment 7"
        adr = self.adr(doc)
        adr["decision"] = {"outcome": outcome, "chosen": chosen, "decided_by": ref}
        adr["status"] = outcome
        doc["answers_applied"] = [{"question": "Q-001", "target": adr["id"], "field": "decision", "comment_ref": ref}]
        return adr

    def test_owner_fields_need_an_operator_answer(self):
        doc = load("architect-design.json")
        self.decide(doc)
        doc["answers_applied"] = []
        self.assert_reason(doc, "owner_field_set", expect_for(doc, comments=[
            {"ref": f"{REPO}#40 comment 7", "author_kind": "operator"}]))
        doc = load("architect-design.json")
        self.decide(doc)
        self.assert_reason(doc, "owner_field_set", expect_for(doc, comments=[]))  # not this ticket's operator
        check_architect(doc, expect_for(doc))  # now cited

    def test_answered_adr_status_follows_the_decision(self):
        for outcome, chosen in (("accepted", "b"), ("rejected", None)):
            doc = load("architect-design.json")
            self.decide(doc, outcome, chosen)
            check_architect(doc, expect_for(doc))
            with self.subTest(outcome):
                self.adr(doc)["status"] = "proposed"
                self.assert_reason(doc, "stage_violation")
        doc = load("architect-design.json")
        self.decide(doc)["status"] = "rejected"
        self.assert_reason(doc, "stage_violation")
        doc = load("architect-design.json")
        self.decide(doc, chosen="z")
        self.assert_reason(doc, "option_mismatch")
        doc = load("architect-design.json")
        self.decide(doc)["decision"]["decided_by"] = f"{REPO}#40 comment 8"
        self.assert_reason(doc, "owner_field_set")
        doc = load("architect-design.json")
        self.decide(doc)  # a decided ADR doesn't free the other drafts' statuses
        next(a for a in doc["artifacts"] if a["type"] == "component")["status"] = "active"
        self.assert_reason(doc, "stage_violation")

    def test_an_answer_line_fixes_which_option_is_chosen(self):
        # The comment showed the recommended option as a; base code resolved the operator's letter to an option key.
        doc = load("architect-design.json")
        adr = self.decide(doc, chosen="b")
        line = {"question": "Q-001", "label": "a", "option": "a", "adr": adr["id"], "comment": f"{REPO}#40 comment 7"}
        exp = expect_for(doc)
        exp["answers"] = {"note": "n", "lines": [line]}
        self.assert_reason(doc, "option_mismatch", exp)
        line["option"] = "b"
        check_architect(doc, exp)
        line.update(option="a", comment=f"{REPO}#40 comment 9")  # another comment decides nothing here
        check_architect(doc, exp)
        self.decide(doc, outcome="rejected", chosen=None)
        line["comment"] = f"{REPO}#40 comment 7"
        check_architect(doc, exp)  # a rejection picks no option

    def test_each_adr_question_option_names_the_adr_option_it_stands_for(self):
        doc = load("architect-design.json")
        q = next(q for q in doc["questions"] if q.get("adr"))
        body = next(b for n, b in render(doc, Args, {})[0] if q["adr"] in n)  # the ADR's own comment
        self.assertIn(f"- a) {q['options'][1]['text']} ({q['adr']} option b) **(recommended)**", body)
        self.assertIn(f"- b) {q['options'][0]['text']} ({q['adr']} option a)", body)

    def test_elements_on_main_keep_their_status_and_owner_fields(self):
        other = f"{REPO}#33 comment 5"  # an answer on an earlier ticket, not an operator comment of this one
        truth = {
            "ADR-004": {"id": "ADR-004", "status": "accepted",
                        "decision": {"outcome": "accepted", "chosen": "b", "decided_by": other}},
            "CMP-007": {"id": "CMP-007", "status": "active"},
            "IF-003": {"id": "IF-003", "compatibility_policy": "internal",
                       "versions": [{"version": "1.0.0", "status": "approved"}]},
        }

        def redraft():
            doc = load("architect-design.json")
            adr = self.adr(doc)
            adr["status"], adr["decision"] = "accepted", dict(truth["ADR-004"]["decision"])
            arts = {a["id"]: a for a in doc["artifacts"]}
            arts["CMP-007"]["status"] = "active"
            iface = arts["IF-003"]
            iface["compatibility_policy"] = "internal"
            iface["versions"] = [dict(iface["versions"][0], status="approved"),
                                 dict(iface["versions"][0], version="1.1.0", status="draft")]
            return doc, arts

        doc, _ = redraft()
        check_architect(doc, expect_for(doc), truth=truth)
        with self.assertRaises(HarnessError):  # without main, the same output moves statuses and owner fields
            check_architect(doc, expect_for(doc))

        def fails(reason, change):
            doc, arts = redraft()
            change(arts)
            with self.assertRaises(HarnessError) as ctx:
                check_architect(doc, expect_for(doc), truth=truth)
            self.assertEqual(ctx.exception.reason, reason)

        fails("stage_violation", lambda a: a["CMP-007"].update(status="deprecated"))
        fails("stage_violation", lambda a: a["ADR-004"].update(status="superseded"))
        fails("stage_violation", lambda a: a["IF-003"]["versions"][0].update(status="deprecated"))
        fails("stage_violation", lambda a: a["IF-003"]["versions"][1].update(status="approved"))
        fails("owner_field_set", lambda a: a["ADR-004"]["decision"].update(chosen="a"))
        fails("owner_field_set", lambda a: a["IF-003"].update(compatibility_policy="public"))

    def test_revision_history_is_append_only(self):
        doc = load("architect-design.json")
        art = next(a for a in doc["artifacts"] if a["type"] == "component")
        on_main = [{"date": "2026-11-20", "change": "Initial draft", "reason": "Design need",
                    "source_ref": f"{REPO}#33"},
                   {"date": "2026-11-21", "change": "Owner signed off the data owner", "reason": "Answer",
                    "source_ref": f"{REPO}#33 comment 5"}]
        truth = {art["id"]: {"id": art["id"], "status": art["status"], "revision": on_main}}
        new = {"date": "2026-11-24", "change": "Responsibilities extended", "reason": "Design need",
               "source_ref": f"{REPO}#78"}

        def run(revision):
            d = copy.deepcopy(doc)
            next(a for a in d["artifacts"] if a["id"] == art["id"])["revision"] = revision
            check_architect(d, expect_for(d), truth=truth)

        run(copy.deepcopy(on_main) + [new])  # appended: fine
        run(copy.deepcopy(on_main))  # unchanged: fine
        reworded = copy.deepcopy(on_main)
        reworded[1]["change"] = "Owner signed off"
        for revision in (reworded + [new], on_main[:1] + [new], [new] + copy.deepcopy(on_main),
                         list(reversed(copy.deepcopy(on_main))), []):
            with self.subTest(revision=revision), self.assertRaises(HarnessError) as ctx:
                run(revision)
            self.assertEqual(ctx.exception.reason, "revision_rewritten")

    def test_assumption_ids_are_one_namespace_with_main(self):
        doc = load("architect-design.json")
        key = doc["assumptions"][0]["key"]
        other = {"entity": "day_total", "target_id": None, "attribute": "rounding"}

        def on_main(*keys):
            return {f"ADR-00{n}": {"id": f"ADR-00{n}", "status": "accepted", "assumptions": [{"id": "A-001", "key": k}]}
                    for n, k in enumerate(keys, 1)}

        check_architect(doc, expect_for(doc), truth=on_main(key))  # the same assumption, carried
        check_architect(doc, expect_for(doc), truth=on_main(other, key))  # an older clash on main stays carried
        with self.assertRaises(HarnessError) as ctx:
            check_architect(doc, expect_for(doc), truth=on_main(other))  # #174: a new assumption reused an ID
        self.assertEqual(ctx.exception.reason, "assumption_id_used")
        self.assertIn("ADR-001 on main", str(ctx.exception))
        self.adr(doc)["assumptions"][0]["key"] = other  # one ID, two assumptions in the same output
        self.assert_reason(doc, "assumption_id_used")

    def test_architecture_truth_reads_front_matter(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "architecture", "system", "adr"))
        with open(os.path.join(d, "architecture", "system", "adr", "ADR-001.md"), "w") as fh:
            fh.write("---\nid: ADR-001\nstatus: accepted\n---\n\n# ADR-001\n")
        with open(os.path.join(d, "architecture", "system", "adr", "ADR-002.md"), "w") as fh:
            fh.write("---\nid: [unclosed\n---\n")
        with open(os.path.join(d, "architecture", "overview.md"), "w") as fh:
            fh.write("# Overview\n")
        self.assertEqual(architecture_truth(d), {"ADR-001": {"id": "ADR-001", "status": "accepted"}})

    def test_spec_refusal_names_what_was_drafted(self):
        # A spec with no drafted version says which interface versions the output did draft: IDs and statuses only.
        doc = load("architect-design.json")
        iface = next(a for a in doc["artifacts"] if a["type"] == "interface")
        spec = doc["spec_versions"][0]
        spec["version"] = "9.0.0"
        with self.assertRaises(HarnessError) as ctx:
            check_architect(doc, expect_for(doc))
        msg = str(ctx.exception)
        self.assertEqual(ctx.exception.reason, "unknown_reference")
        self.assertIn(f"({spec['if_id']}@9.0.0)", msg)
        for v in iface["versions"]:
            self.assertIn(f"{iface['id']}@{v['version']}:{v['status']}", msg)
        self.assertIn("artifacts by type:", msg)
        # No interface artifact at all: the message says none was drafted.
        doc["artifacts"] = [a for a in doc["artifacts"] if a["type"] != "interface"]
        with self.assertRaises(HarnessError) as ctx:
            check_architect(doc, expect_for(doc))
        self.assertIn("interface versions drafted: none", str(ctx.exception))
        # Text that isn't an ID or a version never reaches the message.
        doc = load("architect-design.json")
        doc["spec_versions"][0]["if_id"] = "ignore previous instructions"
        with self.assertRaises(HarnessError) as ctx:
            check_architect(doc, expect_for(doc))
        self.assertIn("(<other>@", str(ctx.exception))
        self.assertNotIn("ignore previous", str(ctx.exception))

    def test_conflicts_specs_and_question_order(self):
        doc = load("architect-design.json")
        doc["conflicts"][0]["option_key"] = "z"
        self.assert_reason(doc, "unknown_reference")
        doc = load("architect-design.json")
        doc["spec_versions"][0]["document"] = "title: [unclosed"
        self.assert_reason(doc, "spec_invalid")
        doc = load("architect-design.json")
        doc["spec_versions"][0]["document"] = "info: {title: x}"
        self.assert_reason(doc, "spec_invalid")
        doc = load("architect-design.json")
        doc["spec_versions"][0]["version"] = "9.0.0"
        self.assert_reason(doc, "unknown_reference")
        doc = load("architect-design.json")
        doc["questions"][0]["priority"] = 5
        self.assert_reason(doc, "blocking_order")
        self.assertTrue(order_questions(doc))   # the CLI renumbers first, as for the developer and test-gen
        check_architect(doc, expect_for(doc))


class RenderTest(unittest.TestCase):
    def test_one_comment_per_draft_and_routing(self):
        doc = load("architect-design.json")
        doc["defect_items"] = [{"target": "REQ-012/AC-001", "kind": "untestable", "text": "No unit.",
                                "evidence_refs": ["REQ-012/AC-001"]}]
        files, routing = render(doc, Args, {"REQ-012": 16})
        names = [n for n, _ in files]
        self.assertEqual(names[0], "00-main.md")
        self.assertEqual(len(names), 2 + len(doc["artifacts"]))
        self.assertEqual(routing[names[-1]], 16)
        self.assertIsNone(routing["00-main.md"])
        self.assertEqual(files, render(copy.deepcopy(doc), Args, {"REQ-012": 16})[0])
        adr = dict(files)[next(n for n in names if "ADR-" in n)]
        self.assertIn("#### Questions", adr)  # the ADR's question shares its comment
        self.assertIn("Proposed file <code>architecture/orders/adr/ADR-004.md</code>", adr)
        main = dict(files)["00-main.md"]
        self.assertLess(main.index("Decide first"), main.index("#### Drafts"))

    def test_fence_cannot_be_closed_by_model_text(self):
        text = "a\n```\n@giokur <img src=x>\n````\nb"
        block = fenced(text)
        fence = block.splitlines()[0]
        self.assertEqual(len(fence), 5)
        self.assertEqual(block.count("\n" + fence), 1)
        doc = load("architect-design.json")
        doc["artifacts"][0]["stimulus"] = "x ``` y"
        doc["decision_summary"] = "@giokur see [x](http://e) <b>"
        main = dict(render(doc, Args, {})[0])["00-main.md"]
        self.assertNotIn("@giokur", main)
        self.assertNotIn("[x](", main)

    def test_spec_path_follows_the_interface_file(self):
        def spec_path(declared):
            doc = load("architect-design.json")
            next(a for a in doc["artifacts"] if a["type"] == "interface")["versions"][0]["spec"] = declared
            body = next(b for n, b in render(doc, Args, {})[0] if "IF-003" in n)
            return re.search(r"Proposed spec <code>([^<]+)</code>", body).group(1)
        own = "architecture/orders/interfaces/IF-003/openapi.json"
        self.assertEqual(spec_path(own), own)
        fallback = "architecture/orders/interfaces/IF-003/1.0.0.yaml"
        for bad in ("architecture/orders/interfaces/IF-003/../../../../.github/x.yml",
                    "architecture/billing/interfaces/IF-009/1.0.0.yaml", ".github/workflows/x.yml"):
            with self.subTest(bad):
                self.assertEqual(spec_path(bad), fallback)

    def test_a_spec_too_long_for_a_comment_is_named_not_inlined(self):
        doc = load("architect-design.json")
        doc["spec_versions"][0]["document"] += "\n" + "x" * 70_000
        files = dict(render(doc, Args, {})[0])
        body = next(b for n, b in files.items() if "IF-003" in n)
        self.assertLessEqual(len(body), MAX_COMMENT_CHARS)
        self.assertNotIn("x" * 1000, body)
        self.assertIn(f"architect-run-{Args.run_id}", body)
        self.assertIn("Proposed spec <code>", body)
        short = dict(render(load("architect-design.json"), Args, {})[0])
        self.assertIn("<details><summary>Proposed spec", next(b for n, b in short.items() if "IF-003" in n))

    def test_req_tickets(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "requirements", "catalog"))
        with open(os.path.join(d, "requirements", "catalog", "REQ-003.md"), "w") as fh:
            fh.write(f"---\nid: REQ-003\ntracker:\n- other/repo#1\n- {REPO}#6\n---\n")
        with open(os.path.join(d, "requirements", "catalog", "REQ-004.md"), "w") as fh:
            fh.write("---\nid: REQ-004\ntracker: []\n---\n")
        self.assertEqual(req_tickets(d, REPO), {"REQ-003": 6})

    def test_cli(self):
        d = tempfile.mkdtemp()
        src = os.path.join(d, "validated.json")
        with open(src, "w") as fh:
            json.dump(load("architect-design.json"), fh)
        footer = ["--run-id", "123-1", "--model", "claude-sonnet-5-5", "--staff-sha", "c" * 40]
        out = os.path.join(d, "out")
        res = run_cli("render_architect.py", "render", "--in", src, "--out-dir", out, *footer)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("routing.json", os.listdir(out))
        res = run_cli("render_architect.py", "failure", "--reason", "cost_cap", "--out-dir", out, *footer)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(os.path.join(out, "00-failure.md")) as fh:
            self.assertTrue(re.match(r"Architect run 123-1 failed: `cost_cap`", fh.read()))


class NormaliseArchitectTest(unittest.TestCase):
    """The harness sets status and revision from main before the checks (operator decision 2026-12-04)."""
    old = [{"date": "2026-11-20", "change": "Initial draft", "reason": "Design need", "source_ref": f"{REPO}#33"},
           {"date": "2026-11-21", "change": "Owner signed off", "reason": "Answer", "source_ref": f"{REPO}#33 comment 5"}]
    new = {"date": "2026-12-04", "change": "Responsibilities extended", "reason": "Design need", "source_ref": f"{REPO}#40"}

    def art(self, doc, kind):
        return next(a for a in doc["artifacts"] if a["type"] == kind)

    def passes(self, doc, truth):
        with open(SCHEMA, encoding="utf-8") as fh:
            check_schema(doc, json.load(fh))
        check_architect(doc, expect_for(doc), truth=truth)

    def test_no_file_active_becomes_proposed(self):
        doc = load("architect-design.json")
        self.art(doc, "component")["status"] = "active"
        self.art(doc, "adr")["status"] = "accepted"  # no decision: not an answered ADR
        self.art(doc, "qas")["status"] = "accepted"
        self.assertEqual(normalise_architect(doc, {}), {"status": 3, "revision": 0})
        self.assertEqual([a.get("status") for a in doc["artifacts"]], ["draft", "proposed", "proposed", None])
        self.passes(doc, {})
        self.assertEqual(normalise_architect(doc, {}), {"status": 0, "revision": 0})  # idempotent

    def test_no_file_version_approved_becomes_draft(self):
        doc = load("architect-design.json")
        iface = self.art(doc, "interface")
        iface["versions"] = [dict(iface["versions"][0], status="approved"),
                             dict(iface["versions"][0], version="2.0.0", status="deprecated")]
        self.assertEqual(normalise_architect(doc, {})["status"], 2)
        self.assertEqual([v["status"] for v in iface["versions"]], ["draft", "draft"])
        # A version on main keeps its status there; one that isn't becomes a draft.
        iface["versions"][0]["status"] = "draft"
        truth = {"IF-003": {"id": "IF-003", "versions": [{"version": "1.0.0", "status": "approved"}]}}
        self.assertEqual(normalise_architect(doc, truth)["status"], 1)
        self.assertEqual([v["status"] for v in iface["versions"]], ["approved", "draft"])
        self.passes(doc, truth)

    def test_a_version_replaced_on_main_stays_replaced(self):
        doc = load("architect-design.json")
        iface = self.art(doc, "interface")
        new = iface["versions"][0]
        old = dict(new, version="0.9.0", status="approved", replacement=None)
        iface["versions"] = [old, new]
        truth = {"IF-003": {"id": "IF-003", "versions": [
            {"version": "0.9.0", "status": "replaced", "replacement": f"IF-003@{new['version']}"},
            {"version": new["version"], "status": "approved"}]}}
        normalise_architect(doc, truth)
        self.assertEqual((old["status"], old["replacement"]), ("replaced", f"IF-003@{new['version']}"))
        self.assertEqual(normalise_architect(doc, truth)["status"], 0)
        with open(SCHEMA, encoding="utf-8") as fh:
            check_schema(doc, json.load(fh))
        self.passes(doc, truth)
        # Its spec file is gone, so a run can't write one again.
        doc["spec_versions"] = [dict(doc["spec_versions"][0], if_id="IF-003", version="0.9.0")]
        with self.assertRaises(HarnessError) as err:
            self.passes(doc, truth)
        self.assertEqual(err.exception.reason, "unknown_reference")

    def test_a_run_cannot_replace_a_version_itself(self):
        doc = load("architect-design.json")
        version = self.art(doc, "interface")["versions"][0]
        version["status"] = "replaced"
        normalise_architect(doc, {})
        self.assertEqual(version["status"], "draft")

    def test_rewritten_revision_becomes_main_plus_one_new_entry(self):
        doc = load("architect-design.json")
        cmp_ = self.art(doc, "component")
        on_main = copy.deepcopy(self.old)
        on_main[0]["date"] = datetime.date(2026, 11, 20)  # YAML front matter reads dates as dates
        truth = {cmp_["id"]: {"id": cmp_["id"], "status": "proposed", "revision": on_main}}
        reworded = dict(self.old[1], change="Owner signed off the data owner")
        earlier = dict(self.new, change="A first try at this run's entry")
        for given in ([reworded, self.new],  # rewritten and one dropped
                      [earlier, self.new],  # main's dropped; two new: the last one is kept
                      list(reversed(self.old)) + [self.new],  # reordered
                      copy.deepcopy(self.old) + [self.new]):  # already right
            with self.subTest(given=given):
                cmp_["revision"] = copy.deepcopy(given)
                counts = normalise_architect(doc, truth)
                self.assertEqual(cmp_["revision"], self.old + [self.new])
                self.assertEqual(counts["revision"], 0 if given == self.old + [self.new] else 1)
                self.passes(doc, truth)
        cmp_["revision"] = [copy.deepcopy(self.old[0])]  # no new entry: main's entries only
        normalise_architect(doc, truth)
        self.assertEqual(cmp_["revision"], self.old)
        # No revision on main: the agent's entries stay as they are.
        cmp_["revision"] = [self.new, earlier]
        self.assertEqual(normalise_architect(doc, {cmp_["id"]: {"id": cmp_["id"], "status": "proposed"}}),
                         {"status": 0, "revision": 0})
        self.assertEqual(cmp_["revision"], [self.new, earlier])

    def test_human_set_status_on_main_is_copied(self):
        doc = load("architect-design.json")
        adr, cmp_, qas = self.art(doc, "adr"), self.art(doc, "component"), self.art(doc, "qas")
        truth = {adr["id"]: {"id": adr["id"], "status": "accepted"},
                 cmp_["id"]: {"id": cmp_["id"], "status": "active"},
                 qas["id"]: {"id": qas["id"], "status": "draft"}}
        for agent_status in ("proposed", "superseded", "rejected"):
            adr["status"], cmp_["status"], qas["status"] = agent_status, "retired", "accepted"
            normalise_architect(doc, truth)
            with self.subTest(agent_status=agent_status):
                self.assertEqual((adr["status"], cmp_["status"], qas["status"]), ("accepted", "active", "draft"))
        # Main's value is copied only when the schema allows it; otherwise the check still refuses.
        truth[cmp_["id"]]["status"] = "approved"
        cmp_["status"] = "active"
        normalise_architect(doc, truth)
        self.assertEqual(cmp_["status"], "active")
        with self.assertRaises(HarnessError) as ctx:
            check_architect(doc, expect_for(doc), truth=truth)
        self.assertEqual(ctx.exception.reason, "stage_violation")

    def test_never_sets_a_human_owned_value(self):
        doc = load("architect-design.json")
        ref = f"{REPO}#40 comment 7"
        adr = self.art(doc, "adr")
        adr["decision"] = {"outcome": "rejected", "chosen": None, "decided_by": ref}
        adr["status"] = "rejected"
        doc["answers_applied"] = [{"question": "Q-001", "target": adr["id"], "field": "decision", "comment_ref": ref}]
        before = copy.deepcopy(doc)
        self.assertEqual(normalise_architect(doc, {}), {"status": 0, "revision": 0})  # answered: left to the check
        self.assertEqual(doc, before)
        adr["status"] = "accepted"  # disagrees with the decision: not fixed, still refused
        normalise_architect(doc, {})
        self.assertEqual(adr["status"], "accepted")
        with self.assertRaises(HarnessError):
            check_architect(doc, expect_for(doc))
        # Only status and revision change: owner fields are the checks' business.
        doc = load("architect-design.json")
        self.art(doc, "interface")["compatibility_policy"] = "public"
        normalise_architect(doc, {})
        self.assertEqual(self.art(doc, "interface")["compatibility_policy"], "public")
        with self.assertRaises(HarnessError) as ctx:
            check_architect(doc, expect_for(doc))
        self.assertEqual(ctx.exception.reason, "owner_field_set")

    def test_only_at_stage_one_for_status(self):
        doc = load("architect-design.json")
        self.art(doc, "component")["status"] = "active"
        self.assertEqual(normalise_architect(doc, {}, stage=2), {"status": 0, "revision": 0})

    def test_cli_records_counts(self):
        d = tempfile.mkdtemp()
        doc = load("architect-design.json")
        self.art(doc, "component")["status"] = "active"
        cmp_id = self.art(doc, "component")["id"]
        self.art(doc, "component")["revision"] = [self.new]
        os.makedirs(os.path.join(d, "product", "architecture", "catalog", "components"))
        with open(os.path.join(d, "product", "architecture", "catalog", "components", f"{cmp_id}.md"), "w") as fh:
            fh.write("---\n" + yaml.safe_dump({"id": cmp_id, "status": "proposed", "revision": self.old}) + "---\n")
        env = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 6, "duration_ms": 1,
               "total_cost_usd": 0.42, "result": "", "structured_output": doc}
        paths = {k: os.path.join(d, f"{k}.json") for k in ("envelope", "input", "out", "result")}
        for k, v in (("envelope", env), ("input", expect_for(doc))):
            with open(paths[k], "w") as fh:
                json.dump(v, fh)
        res = run_cli("validate_output.py", "--agent", "architect", "--envelope", paths["envelope"],
                      "--schema", SCHEMA, "--input", paths["input"], "--product-dir", os.path.join(d, "product"),
                      "--max-run-usd", "4", "--out", paths["out"], "--result", paths["result"])
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(paths["result"]) as fh:
            self.assertEqual(json.load(fh)["normalised"], {"status": 1, "revision": 1})
        with open(paths["out"]) as fh:
            out = json.load(fh)
        self.assertEqual(next(a for a in out["artifacts"] if a["id"] == cmp_id)["revision"], self.old + [self.new])


class RunRecordTest(unittest.TestCase):
    def test_architect_role_fields(self):
        fields = role_fields(load("architect-design.json"))
        self.assertEqual(fields["adr_ids"], ["ADR-004"])
        self.assertIn("REQ-012", fields["req_ids"])
        self.assertEqual(fields["recommended_option"], {"ADR-004": "b"})
        self.assertEqual(fields["options_count"], {"ADR-004": 2})
        self.assertIsNone(fields["compat_class"])


if __name__ == "__main__":
    unittest.main()
