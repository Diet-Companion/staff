"""The key check and the `acs` replacement-record comparison (S-BA-064), alone and inside the ready gate."""
import json
import os
import subprocess
import tempfile
import unittest

import yaml

from helpers import SCHEMA
from key_check import check_acs, check_keys, glossary_terms, replacement_for
from qa_bundle import replacements
from ready_gate import load_merge_base
from test_ready_gate import GateCase, requirement

PATH = "requirements/catalog/REQ-003.md"
GLOSSARY = ["Product", "Label", "Closed day"]
CORE = """# Product core

## Glossary
- **Product**: a food with its nutrient values.
- **Label**: the nutrient panel on a package.
- **Closed day**: a day the Owner has confirmed as finished.

## Not in scope
- **Recipes**: not a glossary term.
"""


def ac(n, key, cites=("INT-001#T1/T2",), kind="positive", status=None):
    out = {"id": f"REQ-003/AC-{n:03d}", "key": key, "given": ["g"], "when": "w", "then": ["t"],
           "cites": list(cites), "kind": kind}
    if status:
        out["status"] = status
    return out


V1 = {"entity": "product", "target_id": None, "attribute": "name"}


def v2(entity="product", aspect="validation", **more):
    return {"entity": entity, "aspect": aspect, **more}


def rev(acs=None, change="c"):
    r = {"date": "2026-12-14", "change": change, "reason": "r", "source_ref": "x/y#1"}
    if acs is not None:
        r["acs"] = acs
    return r


def codes(findings):
    return sorted(f["code"] for f in findings)


class GlossaryTest(unittest.TestCase):
    def test_terms_of_the_glossary_section_only(self):
        self.assertEqual(glossary_terms(CORE), ["Product", "Label", "Closed day"])
        self.assertEqual(glossary_terms("# no glossary"), [])


class KeyCheckTest(unittest.TestCase):
    def run_check(self, base_acs, head_acs, **head_over):
        base = {PATH: {"id": "REQ-003", "status": "draft", "acceptance_criteria": base_acs}}
        head = {PATH: {"id": "REQ-003", "status": "draft", "acceptance_criteria": head_acs, **head_over}}
        return check_keys(base, head, GLOSSARY)

    def test_existing_v1_items_are_not_checked(self):
        self.assertEqual(self.run_check([ac(1, V1)], [ac(1, V1)]), [])

    def test_added_v1_key_fails(self):
        self.assertEqual(codes(self.run_check([ac(1, V1)], [ac(1, V1), ac(2, V1)])), ["key.v1_added"])

    def test_added_v2_key_with_glossary_entity_passes(self):
        # plural and case folded, as the eval scorer folds them
        self.assertEqual(self.run_check([], [ac(1, v2("Products")), ac(2, v2("closed-days", "refusal"))]), [])

    def test_unknown_entity_fails_for_an_ac(self):
        self.assertEqual(codes(self.run_check([], [ac(1, v2("recipe"))])), ["key.unknown_entity"])

    def test_terms_of_live_requirements_count(self):
        terms = [{"term": "Recipe", "definition": "d", "cites": ["INT-001#T1/T2"]}]
        self.assertEqual(self.run_check([], [ac(1, v2("recipes"))], terms=terms), [])

    def test_terms_of_a_retired_requirement_do_not_count(self):
        base = {}
        head = {PATH: {"id": "REQ-003", "status": "draft", "acceptance_criteria": [ac(1, v2("recipe"))]},
                "requirements/catalog/REQ-009.md": {"id": "REQ-009", "status": "retired",
                                                    "terms": [{"term": "Recipe"}]}}
        self.assertEqual(codes(check_keys(base, head, GLOSSARY)), ["key.unknown_entity"])

    def test_pending_entity_on_a_question_or_open_assumption_passes(self):
        res = self.run_check([], [], questions=[{"id": "Q-001", "key": {"entity": "recipe"}, "status": "open",
                                                 "blocking": True}],
                             assumptions=[{"id": "A-001", "key": v2("recipe"), "text": "t", "status": "open",
                                           "blocking": False},
                                          {"id": "A-002", "key": v2("recipe"), "text": "t", "status": "confirmed",
                                           "blocking": False}])
        self.assertEqual([(f["id"], f["code"], f["blocking"]) for f in res],
                         [("Q-001", "key.entity_pending", False), ("A-001", "key.entity_pending", False),
                          ("A-002", "key.unknown_entity", True)])

    def test_rule_must_be_cited(self):
        self.assertEqual(codes(self.run_check([], [ac(1, v2(rule="R-002"))])), ["key.rule_uncited"])
        self.assertEqual(self.run_check([], [ac(1, v2(rule="R-002"), cites=("INT-001#T1/T2", "R-002"))]), [])

    def test_a_new_file_counts_every_item_as_added(self):
        res = check_keys({}, {PATH: {"id": "REQ-003", "acceptance_criteria": [ac(1, V1)]}}, GLOSSARY)
        self.assertEqual(codes(res), ["key.v1_added"])


class AcsTest(unittest.TestCase):
    def run_check(self, base_acs, head_acs, head_revision, base_revision=None):
        base_revision = base_revision if base_revision is not None else [rev(change="initial")]
        base = {PATH: {"id": "REQ-003", "acceptance_criteria": base_acs, "revision": base_revision}}
        head = {PATH: {"id": "REQ-003", "acceptance_criteria": head_acs,
                       "revision": base_revision + head_revision}}
        return check_acs(base, head)

    def test_no_ac_change_needs_no_record(self):
        self.assertEqual(self.run_check([ac(1, V1)], [ac(1, V1)], []), [])

    def test_matching_record_passes(self):
        res = self.run_check([ac(1, V1)], [ac(1, V1, status="retired"), ac(2, v2())],
                             [rev({"retired": ["REQ-003/AC-001"], "added": ["REQ-003/AC-002"]})])
        self.assertEqual(res, [])

    def test_union_of_the_new_entries_is_compared(self):
        res = self.run_check([ac(1, V1)], [ac(1, V1, status="retired"), ac(2, v2())],
                             [rev({"retired": ["REQ-003/AC-001"], "added": []}),
                              rev({"retired": [], "added": ["REQ-003/AC-002"]}, change="second")])
        self.assertEqual(res, [])

    def test_missing_record_fails(self):
        res = self.run_check([ac(1, V1)], [ac(1, V1), ac(2, v2())], [rev()])
        self.assertEqual(codes(res), ["lifecycle.acs_mismatch"])

    def test_wrong_record_fails(self):
        res = self.run_check([ac(1, V1), ac(2, V1)], [ac(1, V1, status="retired"), ac(2, V1), ac(3, v2())],
                             [rev({"retired": ["REQ-003/AC-002"], "added": ["REQ-003/AC-003"]})])
        self.assertEqual(codes(res), ["lifecycle.acs_mismatch"])
        self.assertIn("acs.retired", res[0]["message"])

    def test_record_without_any_change_fails(self):
        res = self.run_check([ac(1, V1)], [ac(1, V1)], [rev({"retired": [], "added": ["REQ-003/AC-009"]})])
        self.assertEqual(codes(res), ["lifecycle.acs_mismatch"])

    def test_old_entries_are_never_read(self):
        old = [rev({"retired": ["REQ-003/AC-001"], "added": []}, change="old")]
        self.assertEqual(self.run_check([ac(1, V1)], [ac(1, V1)], [], base_revision=old), [])


class ReplacementTest(unittest.TestCase):
    """S-QA-059: a retired AC's replacement comes from the one revision entry that retires it."""
    def req(self, acs_list, kinds):
        return {"id": "REQ-003",
                "acceptance_criteria": [{"id": f"REQ-003/AC-{n:03d}", "kind": k, "status": s}
                                        for n, (k, s) in kinds.items()],
                "revision": [rev(change="initial")] + [rev(a, change=f"c{i}") for i, a in enumerate(acs_list)]}

    def test_one_for_one(self):
        r = self.req([{"retired": ["REQ-003/AC-001"], "added": ["REQ-003/AC-002"]}],
                     {1: ("negative", "retired"), 2: ("boundary", "active")})
        self.assertEqual(replacement_for(r, "REQ-003/AC-001"), "REQ-003/AC-002")

    def test_by_kind_when_several(self):
        r = self.req([{"retired": ["REQ-003/AC-001", "REQ-003/AC-002"], "added": ["REQ-003/AC-003", "REQ-003/AC-004"]}],
                     {1: ("positive", "retired"), 2: ("negative", "retired"),
                      3: ("negative", "active"), 4: ("positive", "active")})
        self.assertEqual(replacement_for(r, "REQ-003/AC-001"), "REQ-003/AC-004")
        self.assertEqual(replacement_for(r, "REQ-003/AC-002"), "REQ-003/AC-003")

    def test_fail_safe(self):
        kinds = {1: ("positive", "retired"), 2: ("positive", "retired"), 3: ("positive", "active"),
                 4: ("positive", "active")}
        cases = {
            "two retired of one kind": [{"retired": ["REQ-003/AC-001", "REQ-003/AC-002"], "added": ["REQ-003/AC-003"]}],
            "two added of its kind": [{"retired": ["REQ-003/AC-001"], "added": ["REQ-003/AC-003", "REQ-003/AC-004"]}],
            "two entries retire it": [{"retired": ["REQ-003/AC-001"], "added": ["REQ-003/AC-003"]},
                                      {"retired": ["REQ-003/AC-001"], "added": ["REQ-003/AC-004"]}],
            "no entry retires it": [{"retired": [], "added": ["REQ-003/AC-003"]}],
            "retired, nothing added": [{"retired": ["REQ-003/AC-001"], "added": []}],
        }
        for name, acs_list in cases.items():
            with self.subTest(name):
                self.assertIsNone(replacement_for(self.req(acs_list, kinds), "REQ-003/AC-001"))
        no_acs = self.req([], kinds)
        no_acs["revision"].append(rev(change="before key v2"))
        self.assertIsNone(replacement_for(no_acs, "REQ-003/AC-001"))

    def test_qa_bundle_names_replacements_of_retired_acs_only(self):
        r = self.req([{"retired": ["REQ-003/AC-001"], "added": ["REQ-003/AC-002"]}],
                     {1: ("negative", "retired"), 2: ("negative", "active"), 3: ("positive", "retired")})
        truth = {"reqs": {"REQ-003": r}}
        body = "Regenerate REQ-003/AC-001, REQ-003/AC-002 and REQ-003/AC-003; REQ-009/AC-001 is unknown."
        self.assertEqual(replacements(truth, body), {"REQ-003/AC-001": "REQ-003/AC-002", "REQ-003/AC-003": None})


class GateKeyV2Test(GateCase):
    def _with_key_v2(self, base_reqs, head_reqs, merge_base_reqs):
        import ready_gate
        from test_ready_gate import write_repo
        d = tempfile.mkdtemp()
        base = ready_gate.load_tree(write_repo(os.path.join(d, "base"), base_reqs))
        head = ready_gate.load_tree(write_repo(os.path.join(d, "head"), head_reqs))
        mb = (ready_gate.load_tree(write_repo(os.path.join(d, "mb"), merge_base_reqs))
              if merge_base_reqs is not None else None)
        with open(SCHEMA, encoding="utf-8") as fh:
            schema = json.load(fh)
        return ready_gate.Gate(repo="Diet-Companion/diet-companion", pr=40, base=base, head=head, head_dir="unused",
                               schema=schema, operators={"giokur"}, reviewer_login="bot", comments=[],
                               commits=[], lookup_comment=lambda _c: None, key_v2=True, merge_base=mb,
                               glossary=GLOSSARY).run()

    def test_off_by_default(self):
        added = requirement()
        added["acceptance_criteria"] = added["acceptance_criteria"] + [ac(3, V1)]
        res = self.gate([requirement()], [added])
        self.assertTrue(res["ok"])
        self.assertEqual(res["key_findings"], [])

    def test_v1_added_fails_the_gate(self):
        added = requirement()
        added["acceptance_criteria"] = added["acceptance_criteria"] + [ac(3, V1)]
        res = self._with_key_v2([requirement()], [added], None)
        self.assertFalse(res["ok"])
        self.assertEqual(codes(res["key_findings"]), ["key.v1_added"])
        self.assertTrue(any(p.startswith("lifecycle.acs_mismatch") for p in res["lifecycle_problems"]))

    def test_v2_with_record_passes(self):
        added = requirement()
        added["acceptance_criteria"] = added["acceptance_criteria"] + [ac(3, v2("label", "create"))]
        added["revision"] = added["revision"] + [rev({"retired": [], "added": ["REQ-003/AC-003"]})]
        res = self._with_key_v2([requirement()], [added], None)
        self.assertEqual((res["key_findings"], res["lifecycle_problems"]), ([], []))
        self.assertTrue(res["ok"])

    def test_merge_base_not_base_tip(self):
        # AC-003 was merged to main after the PR branched: it is at the base tip, not at the merge base,
        # and the PR's head (rebased content aside) doesn't touch it. Compared with the merge base it is
        # added, compared with the base tip it is not; the check uses the merge base it is given.
        merged_later = requirement()
        merged_later["acceptance_criteria"] = merged_later["acceptance_criteria"] + [ac(3, v2("label", "create"))]
        res = self._with_key_v2([merged_later], [requirement(title="Renamed")], [requirement()])
        self.assertEqual(res["key_findings"], [])
        self.assertEqual(res["lifecycle_problems"], [])


class MergeBaseTest(unittest.TestCase):
    def git(self, d, *args):
        subprocess.run(["git", "-C", d, *args], check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})

    def put(self, d, req):
        path = os.path.join(d, PATH)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("---\n" + yaml.safe_dump(req, sort_keys=False) + "---\n")

    def test_reads_requirements_at_the_merge_base(self):
        d = tempfile.mkdtemp()
        head = os.path.join(d, "head")
        os.makedirs(head)
        self.git(head, "init", "-q", "-b", "main")
        self.put(head, {"id": "REQ-003", "title": "at merge base"})
        self.git(head, "add", "-A")
        self.git(head, "commit", "-q", "-m", "mb")
        self.git(head, "checkout", "-q", "-b", "pr")
        self.put(head, {"id": "REQ-003", "title": "on the PR"})
        self.git(head, "commit", "-q", "-am", "pr")
        self.git(head, "checkout", "-q", "main")
        self.put(head, {"id": "REQ-003", "title": "main moved on"})
        self.git(head, "commit", "-q", "-am", "main")
        base = os.path.join(d, "base")
        self.git(d, "clone", "-q", head, base)
        self.git(head, "checkout", "-q", "pr")
        tree = load_merge_base(head, base)
        self.assertEqual(tree["reqs"][PATH]["title"], "at merge base")


if __name__ == "__main__":
    unittest.main()
