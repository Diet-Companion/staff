"""A new interface version written as a change to its base (spec_change.py; S-ARCH-037, -055)."""
import copy
import json
import os
import tempfile
import unittest

import yaml
from helpers import FIXTURES, STAFF, run_cli

from common import HarnessError
from spec_change import _Fail, apply_change, apply_diff, apply_patch, apply_spec_changes

SCHEMA = os.path.join(STAFF, "plugins", "staff-engineering", "schemas", "architect-output.schema.json")
BASE = {
    "openapi": "3.1.0",
    "info": {"title": "order-status", "version": "1.0.0"},
    "paths": {"/orders/{id}": {"get": {
        "operationId": "getOrder",
        "parameters": [{"name": "id", "in": "path", "required": True}, {"name": "lang", "in": "query"}],
        "responses": {"200": {"description": "The order."}}}}},
    "components": {"schemas": {"Status": {"type": "string", "enum": ["open", "paid"]}}},
}
PARAMS = "/paths/~1orders~1{id}/get/parameters"


def fails(ops, doc=None):
    with unittest.TestCase().assertRaises(_Fail) as ctx:
        apply_patch(doc or BASE, ops)
    return str(ctx.exception)


class PatchTest(unittest.TestCase):
    def test_append_and_add_need_no_test(self):
        new = apply_patch(BASE, [{"op": "add", "path": "/components/schemas/Status/enum/-", "value": "refunded"},
                                 {"op": "add", "path": "/components/schemas/Reason", "value": {"type": "string"}},
                                 {"op": "replace", "path": "/info/version", "value": "1.1.0"}])
        self.assertEqual(new["components"]["schemas"]["Status"]["enum"], ["open", "paid", "refunded"])
        self.assertEqual(list(new["components"]["schemas"]), ["Status", "Reason"])
        self.assertEqual(new["info"], {"title": "order-status", "version": "1.1.0"})
        self.assertEqual(BASE["info"]["version"], "1.0.0")   # the input is never changed

    def test_replace_keeps_member_order(self):
        new = apply_patch(BASE, [{"op": "replace", "path": "/info/title", "value": "orders"}])
        self.assertEqual(list(new["info"]), ["title", "version"])

    def test_list_item_needs_a_test_directly_before(self):
        edit = {"op": "replace", "path": f"{PARAMS}/1/in", "value": "header"}
        self.assertIn("without a test", fails([edit]))
        new = apply_patch(BASE, [{"op": "test", "path": f"{PARAMS}/1/name", "value": "lang"}, edit])
        self.assertEqual(new["paths"]["/orders/{id}"]["get"]["parameters"][1]["in"], "header")
        self.assertIn("does not match", fails([{"op": "test", "path": f"{PARAMS}/1/name", "value": "id"}, edit]))
        # The whole item works as a test too; a test on another field of it doesn't.
        whole = {"op": "test", "path": f"{PARAMS}/1", "value": {"name": "lang", "in": "query"}}
        apply_patch(BASE, [whole, edit])
        self.assertIn("without a test", fails([{"op": "test", "path": f"{PARAMS}/1/in", "value": "query"}, edit]))

    def test_an_insert_between_test_and_edit_is_refused(self):
        # The test saw index 1 before the insert shifted it (round 31 of roles/architect).
        ops = [{"op": "test", "path": f"{PARAMS}/1/name", "value": "lang"},
               {"op": "add", "path": f"{PARAMS}/0", "value": {"name": "x", "in": "query"}},
               {"op": "replace", "path": f"{PARAMS}/1/in", "value": "header"}]
        self.assertIn("operation 2", fails(ops))

    def test_remove_and_move_of_items_need_a_test(self):
        self.assertIn("without a test", fails([{"op": "remove", "path": f"{PARAMS}/0"}]))
        new = apply_patch(BASE, [{"op": "test", "path": f"{PARAMS}/0/name", "value": "id"},
                                 {"op": "remove", "path": f"{PARAMS}/0"}])
        self.assertEqual([p["name"] for p in new["paths"]["/orders/{id}"]["get"]["parameters"]], ["lang"])
        self.assertIn("without a test", fails([{"op": "move", "from": f"{PARAMS}/1", "path": "/x"}]))
        # An insert at an index, or anything added inside an existing item, is guarded the same way.
        apply_patch(BASE, [{"op": "add", "path": f"{PARAMS}/0", "value": {"name": "y", "in": "query"}}])
        self.assertIn("without a test", fails([{"op": "add", "path": f"{PARAMS}/0/schema", "value": {}}]))

    def test_malformed_changes(self):
        for ops, why in (([], "non-empty"), ({"op": "add"}, "non-empty"), ([{"op": "patch", "path": "/x"}], "not a JSON Patch"),
                         ([{"op": "add", "path": "/x"}], "no value"), ([{"op": "remove", "path": "x"}], "start with /"),
                         ([{"op": "remove", "path": "/nope"}], "does not exist"),
                         ([{"op": "add", "path": "/components/schemas/Status/enum/7", "value": "x"}], "out of range"),
                         ([{"op": "replace", "path": "/info/version/x", "value": 1}], "not an object or a list"),
                         ([{"op": "move", "from": "/info", "path": "/info/x"}], "into itself")):
            self.assertIn(why, fails(ops), ops)

    def test_all_or_nothing(self):
        doc = copy.deepcopy(BASE)
        fails([{"op": "replace", "path": "/info/version", "value": "2.0.0"}, {"op": "remove", "path": "/nope"}], doc)
        self.assertEqual(doc, BASE)


class DiffTest(unittest.TestCase):
    TEXT = "type Query {\n  order(id: ID!): Order\n}\n\ntype Order {\n  id: ID!\n}\n"

    def test_applies_at_its_lines(self):
        diff = "--- a\n+++ b\n@@ -5,3 +5,4 @@\n type Order {\n   id: ID!\n+  status: String\n }\n"
        self.assertEqual(apply_diff(self.TEXT, diff), self.TEXT.replace("  id: ID!\n}", "  id: ID!\n  status: String\n}"))

    def test_strict(self):
        for diff in ("@@ -4,3 +4,4 @@\n type Order {\n   id: ID!\n+  s: S\n }\n",      # one line off
                     "@@ -5,3 +5,4 @@\n type Order {\n   ID: ID!\n+  s: S\n }\n",      # context differs
                     "@@ -5,2 +5,4 @@\n type Order {\n   id: ID!\n+  s: S\n }\n",      # counts differ
                     "--- a\n+++ b\n", "junk\n@@ -1 +1 @@\n-x\n+y\n"):
            with self.assertRaises(_Fail):
                apply_diff(self.TEXT, diff)


class SpecTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        folder = os.path.join(self.d, "architecture", "orders", "interfaces")
        os.makedirs(os.path.join(folder, "IF-003"))
        with open(os.path.join(folder, "IF-003", "1.0.0.yaml"), "w") as fh:
            fh.write(yaml.safe_dump(BASE, sort_keys=False, allow_unicode=True, width=120))
        self.truth = {"IF-003": {"id": "IF-003", "versions": [
            {"version": "0.9.0", "status": "replaced", "spec": "architecture/orders/interfaces/IF-003/0.9.0.yaml"},
            {"version": "1.0.0", "status": "approved", "spec": "architecture/orders/interfaces/IF-003/1.0.0.yaml"},
            {"version": "1.1.0", "status": "draft", "spec": "architecture/orders/interfaces/IF-003/1.1.0.yaml"}]}}

    def out(self, **spec):
        s = dict({"if_id": "IF-003", "version": "1.1.0", "format": "openapi", "document": None, "base": "1.0.0",
                  "change": json.dumps([{"op": "replace", "path": "/info/version", "value": "1.1.0"}])}, **spec)
        return {"spec_versions": [s], "artifacts": [{"type": "interface", "id": "IF-003", "versions": [
            {"version": "1.0.0", "status": "approved"}, {"version": "1.1.0", "status": "draft"}]}]}

    def reason(self, out, truth=None):
        with self.assertRaises(HarnessError) as ctx:
            apply_spec_changes(out, self.truth if truth is None else truth, self.d)
        return ctx.exception.reason

    def test_applies_and_records_base(self):
        out = self.out()
        self.assertEqual(apply_spec_changes(out, self.truth, self.d), 1)
        s = out["spec_versions"][0]
        self.assertEqual(yaml.safe_load(s["document"])["info"]["version"], "1.1.0")
        self.assertEqual(s["document"].splitlines()[0], "openapi: 3.1.0")
        self.assertEqual(out["artifacts"][0]["versions"][1]["base"], "1.0.0")
        self.assertNotIn("base", out["artifacts"][0]["versions"][0])

    def test_a_first_version_stays_a_full_document(self):
        out = self.out(document="openapi: 3.1.0\n", base=None, change=None)
        self.assertEqual(apply_spec_changes(out, {}, self.d), 0)
        self.assertEqual(self.reason(out), "spec_base_invalid")   # but not once a version is approved

    def test_wrong_bases(self):
        self.assertEqual(self.reason(self.out(base="1.1.0")), "spec_base_invalid")   # a draft
        self.assertEqual(self.reason(self.out(base="0.9.0")), "spec_base_invalid")   # replaced, file gone
        self.assertEqual(self.reason(self.out(base="2.0.0")), "spec_base_invalid")   # unknown
        os.remove(os.path.join(self.d, "architecture", "orders", "interfaces", "IF-003", "1.0.0.yaml"))
        self.assertEqual(self.reason(self.out()), "spec_base_invalid")               # approved, file missing
        escape = copy.deepcopy(self.truth)
        escape["IF-003"]["versions"][1]["spec"] = "architecture/../../etc/passwd"
        self.assertEqual(self.reason(self.out(), escape), "spec_base_invalid")

    def test_shapes_and_failures(self):
        self.assertEqual(self.reason(self.out(base=None)), "schema_invalid")
        self.assertEqual(self.reason(self.out(document="openapi: 3.1.0\n")), "schema_invalid")
        self.assertEqual(self.reason(self.out(change=None)), "schema_invalid")
        self.assertEqual(self.reason(self.out(change="not json")), "spec_change_failed")
        self.assertEqual(self.reason(self.out(change=json.dumps([{"op": "remove", "path": f"{PARAMS}/0"}]))),
                         "spec_change_failed")

    def test_json_spec_files(self):
        text = json.dumps(BASE, indent=2) + "\n"
        new = apply_change(text, ".json", json.dumps([{"op": "replace", "path": "/info/version", "value": "1.1.0"}]))
        self.assertEqual(json.loads(new)["info"]["version"], "1.1.0")
        self.assertEqual(new, text.replace('"version": "1.0.0"', '"version": "1.1.0"'))

    def test_cli_applies_before_the_checks(self):
        with open(os.path.join(FIXTURES, "architect", "architect-design.json")) as fh:
            doc = json.load(fh)
        iface = next(a for a in doc["artifacts"] if a["type"] == "interface")
        spec = "architecture/orders/interfaces/IF-003/"
        iface["versions"] = [dict(iface["versions"][0], status="approved", spec=spec + "1.0.0.yaml"),
                             dict(iface["versions"][0], version="1.1.0", spec=spec + "1.1.0.yaml")]
        doc["spec_versions"] = [{"if_id": "IF-003", "version": "1.1.0", "format": "openapi", "document": None,
                                 "base": "1.0.0", "change": json.dumps([
                                     {"op": "replace", "path": "/info/version", "value": "1.1.0"},
                                     {"op": "add", "path": "/components/schemas/Status/enum/-", "value": "refunded"}])}]
        with open(os.path.join(self.d, "architecture", "orders", "interfaces", "IF-003.md"), "w") as fh:
            fh.write("---\n" + yaml.safe_dump({"id": "IF-003", "versions": [
                {"version": "1.0.0", "status": "approved", "spec": spec + "1.0.0.yaml"}]}) + "---\n")
        work = tempfile.mkdtemp()
        paths = {k: os.path.join(work, f"{k}.json") for k in ("envelope", "input", "out", "result")}
        env = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 6, "duration_ms": 1,
               "total_cost_usd": 0.42, "result": "", "structured_output": doc}
        expect = {"run": {"trigger": doc["trigger"]["kind"], "intake_ref": doc["trigger"]["ref"]},
                  "product": {"areas": ["orders", "billing", "catalog", "system"]},
                  "untrusted": {"comments": [{"ref": r["comment_ref"], "author_kind": "operator"}
                                             for r in doc["answers_applied"]]}}
        for k, v in (("envelope", env), ("input", expect)):
            with open(paths[k], "w") as fh:
                json.dump(v, fh)
        args = ["validate_output.py", "--agent", "architect", "--envelope", paths["envelope"], "--schema", SCHEMA,
                "--input", paths["input"], "--product-dir", self.d, "--max-run-usd", "4",
                "--out", paths["out"], "--result", paths["result"]]
        res = run_cli(*args)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(paths["result"]) as fh:
            self.assertEqual(json.load(fh)["spec_changes_applied"], 1)
        with open(paths["out"]) as fh:
            out = json.load(fh)
        new = yaml.safe_load(out["spec_versions"][0]["document"])
        self.assertEqual((new["info"]["version"], new["components"]["schemas"]["Status"]["enum"][-1]), ("1.1.0", "refunded"))
        self.assertEqual(next(a for a in out["artifacts"] if a["type"] == "interface")["versions"][1]["base"], "1.0.0")
        # A change that misses its list-item test refuses the run.
        doc["spec_versions"][0]["change"] = json.dumps([{"op": "remove", "path": f"{PARAMS}/0"}])
        with open(paths["envelope"], "w") as fh:
            json.dump(dict(env, structured_output=doc), fh)
        res = run_cli(*args)
        self.assertNotEqual(res.returncode, 0)
        with open(paths["result"]) as fh:
            self.assertEqual(json.load(fh)["reason"], "spec_change_failed")


if __name__ == "__main__":
    unittest.main()
