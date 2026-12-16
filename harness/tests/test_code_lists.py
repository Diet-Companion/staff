"""Experience harvest code lists (S-GEN-074, S-GEN-075).

Every plugins/*/schemas/code-lists.json, and harness/schemas/code-lists.json for
staff-core's common harness checks when it exists, is valid against
harness/schemas/code-list.schema.json, and:
  - has no duplicate key anywhere, so no code is listed twice within a check or group;
  - names its own plugin, and lists every agent file its plugin ships;
  - never lists `other`, which stands for any unlisted value (S-GEN-074);
  - marks `signoff` only on check codes (S-GEN-075), never together with `pass_reason`;
  - gives every checklist item its classifications either per item or per checklist;
  - resolves every `defined_in` reference to a code the named plugin's list defines.
"""
import copy
import glob
import json
import os
import unittest

from jsonschema import Draft202012Validator

from helpers import HARNESS, STAFF

SCHEMA = os.path.join(HARNESS, "schemas", "code-list.schema.json")
CORE_LIST = os.path.join(HARNESS, "schemas", "code-lists.json")
PLUGINS = os.path.join(STAFF, "plugins")

# Plugins whose agents post harvested items: each must ship a list (S-BA-058, S-ARCH-055,
# S-DEV-046, S-QA-055, S-DEVOPS-063).
REQUIRED = {"staff-product", "staff-engineering", "staff-qa", "staff-review"}

# Group sections and the key that holds their codes.
GROUP_SECTIONS = {"refusals": "codes", "defect_kinds": "kinds", "design_request_needs": "needs",
                  "questions": "kinds"}


class DuplicateKey(ValueError):
    pass


def no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise DuplicateKey(key)
        out[key] = value
    return out


def parse(text):
    return json.loads(text, object_pairs_hook=no_duplicates)


def list_paths():
    paths = sorted(glob.glob(os.path.join(PLUGINS, "*", "schemas", "code-lists.json")))
    if os.path.exists(CORE_LIST):
        paths.append(CORE_LIST)
    return paths


def owner(path):
    """The plugin a list file belongs to: its plugins/<name> folder, or staff-core for harness/."""
    if os.path.dirname(path) == os.path.join(HARNESS, "schemas"):
        return "staff-core"
    return os.path.basename(os.path.dirname(os.path.dirname(path)))


def shipped_agents(plugin):
    """Agent eval units a plugin ships today. The shared reviewer is one file run per checklist type."""
    names = [os.path.splitext(os.path.basename(p))[0]
             for p in glob.glob(os.path.join(PLUGINS, plugin, "agents", "*.md"))]
    return {n for n in names if n != "reviewer"}


def walk(node, path=()):
    """Yield (path, key, value) for every key of every object in a parsed list."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield path, key, value
            yield from walk(value, path + (key,))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from walk(value, path + (i,))


def defined_codes(data):
    """section -> set of codes this list defines itself (no defined_in)."""
    out = {section: set() for section in GROUP_SECTIONS}
    for section, key in GROUP_SECTIONS.items():
        for group in data.get(section, {}).values():
            out[section] |= {code for code, entry in group[key].items() if "defined_in" not in entry}
    return out


def problems(data, plugin, all_lists):
    """Every rule the schema can't express. Returns a list of messages; empty means clean."""
    found = []
    if data.get("plugin") != plugin:
        found.append(f"plugin is {data.get('plugin')!r}, expected {plugin!r}")
    agents = set(data.get("agents", []))
    for name in sorted(shipped_agents(plugin) - agents):
        found.append(f"agent {name} ships in {plugin} but is not listed")
    for path, key, value in walk(data):
        if key == "other":
            found.append(f"`other` is listed at {'/'.join(map(str, path))}")
        if key == "signoff" and not (len(path) == 4 and path[0] == "checks" and path[2] == "codes"):
            found.append(f"signoff outside a check code at {'/'.join(map(str, path))}")
    for check, entry in data.get("checks", {}).items():
        for code, flags in entry["codes"].items():
            if flags.get("signoff") and flags.get("pass_reason"):
                found.append(f"{check} {code}: signoff and pass_reason together")
    for name, checklist in data.get("checklists", {}).items():
        if name not in agents:
            found.append(f"checklist {name} is not a listed agent")
        wide = "classifications" in checklist
        for item, entry in checklist["items"].items():
            if wide == ("classifications" in entry):
                found.append(f"{name} {item}: classifications must be per item or per checklist, not both or none")
    for section, key in GROUP_SECTIONS.items():
        for group_name, group in data.get(section, {}).items():
            for agent in group["agents"]:
                if agent != "*" and agent not in agents:
                    found.append(f"{section}/{group_name}: agent {agent} is not listed")
            for code, entry in group[key].items():
                ref = entry.get("defined_in")
                if ref is None:
                    continue
                if ref == plugin:
                    found.append(f"{section}/{group_name} {code}: defined_in names its own plugin")
                elif ref not in all_lists:
                    found.append(f"{section}/{group_name} {code}: no code list for {ref}")
                elif code not in defined_codes(all_lists[ref])[section]:
                    found.append(f"{section}/{group_name} {code}: {ref} does not define it")
    return found


def load():
    """The schema, its validator, and every list keyed by owning plugin."""
    with open(SCHEMA, encoding="utf-8") as fh:
        schema = parse(fh.read())
    Draft202012Validator.check_schema(schema)
    lists = {}
    for path in list_paths():
        with open(path, encoding="utf-8") as fh:
            lists[owner(path)] = parse(fh.read())
    return schema, Draft202012Validator(schema), lists


class CodeListTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema, cls.validator, cls.lists = load()

    def test_schema_has_no_top_level_combinators(self):
        for key in ("allOf", "anyOf", "oneOf", "if", "not"):
            self.assertNotIn(key, self.schema)

    def test_every_required_plugin_ships_a_list(self):
        self.assertTrue(REQUIRED <= set(self.lists), sorted(REQUIRED - set(self.lists)))

    def test_lists_parse_without_duplicate_keys(self):
        for path in list_paths():
            with self.subTest(path=os.path.relpath(path, STAFF)), open(path, encoding="utf-8") as fh:
                parse(fh.read())

    def test_lists_match_the_schema(self):
        for plugin, data in self.lists.items():
            with self.subTest(plugin=plugin):
                errors = sorted(self.validator.iter_errors(data), key=lambda e: list(e.absolute_path))
                self.assertEqual([], [f"{list(e.absolute_path)}: {e.message}" for e in errors])

    def test_lists_pass_the_cross_checks(self):
        for plugin, data in self.lists.items():
            with self.subTest(plugin=plugin):
                self.assertEqual([], problems(data, plugin, self.lists))

    def test_signoff_codes_follow_the_docs(self):
        """Spot checks of S-GEN-075 sign-off marks, one per role."""
        product = self.lists["staff-product"]["checks"]
        self.assertTrue(product["BA: Rule diff"]["codes"]["rule.checks_shrunk"]["signoff"])
        self.assertNotIn("signoff", product["BA: Rule diff"]["codes"]["rule.file_deleted"])
        eng = self.lists["staff-engineering"]["checks"]
        for code, flags in eng["staff/diff-check"]["codes"].items():
            self.assertEqual(code.startswith("flag_"), flags.get("signoff", False), code)
        self.assertTrue(eng["ARCH: Compatibility"]["codes"]["semantic_change_unsigned"]["signoff"])
        self.assertNotIn("signoff", eng["ARCH: Compatibility"]["codes"]["breaking_without_major"])
        for name, check in eng.items():
            if check["role"] == "DEVOPS":
                for code, flags in check["codes"].items():
                    self.assertEqual(code.startswith("flag_"), flags.get("signoff", False), f"{name} {code}")
        qa = self.lists["staff-qa"]["checks"]
        self.assertTrue(qa["QA: Quarantine check"]["codes"]["quarantine.entry_added"]["signoff"])
        self.assertNotIn("signoff", qa["QA: Quarantine check"]["codes"]["quarantine.no_owner"])

    def test_severities_are_per_checklist(self):
        """BA and QA: blocker | major | minor; ARCH, DEV and DEVOPS: major | minor (S-GEN-075)."""
        checklists = self.lists["staff-review"]["checklists"]
        want = {"reviewer/requirements": ["blocker", "major", "minor"], "reviewer/tests": ["blocker", "major", "minor"],
                "reviewer/architecture": ["major", "minor"], "reviewer/code": ["major", "minor"],
                "reviewer/pipeline": ["major", "minor"], "reviewer/ticket": ["blocker", "major", "minor"]}
        self.assertEqual(want, {k: list(v["severities"]) for k, v in checklists.items()})


class CrossCheckNegativeTest(unittest.TestCase):
    """The cross-checks catch what they claim to."""

    @classmethod
    def setUpClass(cls):
        _, cls.validator, cls.lists = load()

    def mutated(self, plugin, mutate):
        data = copy.deepcopy(self.lists[plugin])
        mutate(data)
        return data

    def broken(self, plugin, mutate):
        lists = copy.deepcopy(self.lists)
        mutate(lists[plugin])
        return problems(lists[plugin], plugin, lists)

    def test_duplicate_key_is_rejected(self):
        with self.assertRaises(DuplicateKey):
            parse('{"codes": {"check_error": {}, "check_error": {}}}')

    def test_other_is_rejected(self):
        def mutate(data):
            data["checks"]["staff/diff-check"]["codes"]["other"] = {}
        self.assertTrue(self.broken("staff-engineering", mutate))
        self.assertFalse(self.validator.is_valid(self.mutated("staff-engineering", mutate)))

    def test_signoff_outside_checks_is_rejected(self):
        def mutate(data):
            data["refusals"]["developer, dev-upkeep"]["codes"]["build_failed"]["signoff"] = True
        self.assertTrue(self.broken("staff-engineering", mutate))

    def test_dangling_defined_in_is_rejected(self):
        def mutate(data):
            data["defect_kinds"]["architect"]["kinds"]["not_a_kind"] = {"defined_in": "staff-product"}
        self.assertTrue(self.broken("staff-engineering", mutate))

    def test_unlisted_group_agent_is_rejected(self):
        def mutate(data):
            data["questions"]["developer"]["agents"].append("nobody")
        self.assertTrue(self.broken("staff-engineering", mutate))


if __name__ == "__main__":
    unittest.main()
