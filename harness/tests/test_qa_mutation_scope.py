"""What the mutation report breaks (S-QA-060): the ticket's line, the operations, the groups and the 50 mutants."""
import json
import os
import shutil
import tempfile
import unittest

from test_qa_diff_check import CODE_MAP, QaDiffCase

import mutation
import qa_mutation_scope as S
from common import HarnessError
from test_map import load_test_map

STAFF = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENTRY = CODE_MAP["areas"]["system"]
OPERATOR = 7


def facts(body, editor=OPERATOR):
    return S.ticket_facts(body, editor, {OPERATOR})


class Line(unittest.TestCase):
    def test_a_usable_line(self):
        for body in ("Operations under test: getPlan, startPlan", "Area: `system`\r\n\r\nOperations under test:getPlan ,startPlan \r\nMore text.",
                     "Operations under test: getPlan, startPlan, getPlan"):
            self.assertEqual(S.parse_line(body), (["getPlan", "startPlan"], None), body)

    def test_every_unusable_line(self):
        cases = {"missing": ("", "The operations under test: getPlan", "## Operations under test\n- getPlan", "Cover: `getPlan`"),
                 "empty": ("Operations under test:", "Operations under test:  \t"),
                 "malformed": ("Operations under test: `getPlan`", "**Operations under test:** getPlan", "Operations under test: getPlan.",
                               "Operations under test: getPlan startPlan", "Operations under test: getPlan,", "operations under test: getPlan",
                               "- Operations under test: getPlan", "Operations under test: getPlan (and setup)", "Operations under test: IF-001@1.0.0#getPlan",
                               "Operations under test: " + ", ".join(f"op{n}" for n in range(51)), "Operations under test: " + "a" * 81),
                 "repeated": ("Operations under test: getPlan\nOperations under test: getPlan", "Operations under test: getPlan\n> operations under test: x")}
        for reason, bodies in cases.items():
            for body in bodies:
                self.assertEqual(S.parse_line(body), ([], reason), body)

    def test_only_an_operators_text_counts(self):
        body = "Operations under test: getPlan\nIF-001@2.0.0"
        self.assertEqual(facts(body), {"version": 2, "operations": ["getPlan"], "reason": None, "interfaces": ["IF-001@2.0.0"], "acs": []})
        for editor in (8, None, "7"):
            self.assertEqual(facts(body, editor), {"version": 2, "operations": [], "reason": "other_account", "interfaces": [], "acs": []})

    def test_the_highest_cited_version_per_interface(self):
        self.assertEqual(facts("IF-001@2.9.0, IF-002@1.0.0. (IF-001@2.10.0). IF-001@2.1.0#getPlan")["interfaces"], ["IF-001@2.10.0", "IF-002@1.0.0"])

    def test_the_acs_of_an_operators_ticket(self):
        body = "REQ-002/AC-010, (REQ-001/AC-002) and REQ-001/AC-002/TC-003. Not AC-004, REQ-1/AC-001 or XREQ-003/AC-001."
        self.assertEqual(facts(body)["acs"], ["REQ-001/AC-002", "REQ-002/AC-010"])
        self.assertEqual(facts(body, 8)["acs"], [])

    def test_facts_of_another_shape_are_refused(self):
        good = facts("Operations under test: getPlan")
        self.assertEqual(S.checked_ticket(good), good)
        self.assertEqual(S.checked_ticket(S.NO_TICKET), S.NO_TICKET)
        for bad in ([], {**good, "extra": 1}, {**good, "version": 1}, {**good, "operations": ["a b"]}, {**good, "operations": []},
                    {**good, "reason": "missing"}, {**good, "reason": "x", "operations": []}, {**good, "interfaces": ["IF-001"]},
                    {**good, "acs": ["REQ-001"]}, {**good, "reason": "no_change", "operations": []}):
            with self.subTest(bad=bad), self.assertRaises(HarnessError):
                S.checked_ticket(bad)


def interface(iid, *versions):
    """The files of one interface: versions are (version, status, {operation: (method, path)})."""
    files = {f"architecture/system/interfaces/{iid}.md": "---\n" + json.dumps({"id": iid, "versions": [
        {"version": v, "status": s, "spec": f"architecture/{iid}-{v}.json"} for v, s, _ in versions]}) + "\n---\n"}
    for v, _, ops in versions:
        paths = {}
        for op, (method, path) in ops.items():
            paths.setdefault(path, {})[method] = {"operationId": op}
        files[f"architecture/{iid}-{v}.json"] = json.dumps({"paths": paths})
    return files


PLAN, START, ADD = ("get", "/plan"), ("post", "/plan"), ("post", "/meals")


class Operations(QaDiffCase):
    def setUp(self):
        super().setUp()
        self.commit({**interface("IF-001", ("1.9.0", "approved", {"getPlan": PLAN}), ("1.10.0", "approved", {"getPlan": PLAN, "startPlan": START}),
                                 ("2.0.0", "draft", {"getPlan": PLAN, "later": START})),
                     **interface("IF-002", ("1.0.0", "approved", {"addMeal": ADD, "ping": ("get", "/ping")}), ("1.1.0", "deprecated", {"gone": ADD}))})

    def ops(self, line, cites=(), **kw):
        return S.operations(self.repo, {"version": 2, "operations": line, "reason": None, "interfaces": [], "acs": [], **kw}, set(cites))

    def test_the_latest_approved_version_when_the_ticket_cites_none(self):
        r = self.ops(["startPlan", "addMeal", "later", "gone"], ["IF-001@1.10.0#startPlan", "IF-002@1.0.0#addMeal"])
        self.assertEqual((r["source"], r["why"], r["routes"], r["unknown"]), ("ticket", None, {"startPlan": START, "addMeal": ADD}, ["gone", "later"]))

    def test_the_version_the_ticket_cites(self):
        r = self.ops(["startPlan", "getPlan", "addMeal"], interfaces=["IF-001@1.9.0"])
        self.assertEqual((sorted(r["routes"]), r["unknown"]), (["getPlan"], ["addMeal", "startPlan"]))

    def test_a_replaced_version_is_read_from_its_replacements_spec(self):
        self.commit({"architecture/system/interfaces/IF-005.md": "---\n" + json.dumps({"id": "IF-005", "versions": [
            {"version": "1.0.0", "status": "replaced", "replacement": "IF-005@2.0.0", "spec": "architecture/gone.json"},
            {"version": "2.0.0", "status": "approved", "spec": "architecture/IF-005-2.0.0.json"}]}) + "\n---\n",
            "architecture/IF-005-2.0.0.json": json.dumps({"paths": {"/new": {"get": {"operationId": "newOp"}}}})})
        r = self.ops(["newOp"], ["IF-005@1.0.0#newOp"], interfaces=["IF-005@1.0.0"])
        self.assertEqual((r["routes"], r["not_cited"]), ({"newOp": ("get", "/new")}, []))

    def test_an_id_in_two_interfaces_is_unknown(self):
        self.commit(interface("IF-003", ("1.0.0", "approved", {"ping": PLAN})))
        r = self.ops(["ping", "getPlan"])
        self.assertEqual((sorted(r["routes"]), r["unknown"]), (["getPlan"], ["ping"]))

    def test_mismatches(self):
        # getPlan is named but not cited: still broken. addMeal is cited but not named: setup.
        r = self.ops(["getPlan", "startPlan"], ["IF-001@1.9.0#startPlan", "IF-002@1.0.0#addMeal", "REQ-001/AC-001"])
        self.assertEqual((sorted(r["routes"]), r["not_cited"], r["setup"]), (["getPlan", "startPlan"], ["getPlan"], ["addMeal"]))

    def test_without_a_usable_line_the_citations_count(self):
        cites = ["IF-001@1.10.0#getPlan", "IF-002@1.0.0#addMeal", "IF-009@1.0.0#lost", "REQ-001/AC-001"]
        for reason in ("missing", "no_ticket", "other_account"):
            r = S.operations(self.repo, {**S.NO_TICKET, "reason": reason}, set(cites))
            self.assertEqual((r["source"], r["why"], r["routes"]), ("citations", reason, {"getPlan": PLAN, "addMeal": ADD, "lost": None}))
        r = self.ops(["nope"], cites)
        self.assertEqual((r["source"], r["why"], r["unknown"], sorted(r["routes"])), ("citations", "unknown", ["nope"], ["addMeal", "getPlan", "lost"]))

    def test_a_spec_outside_the_architecture_folder_is_not_read(self):
        self.commit({"architecture/IF-004.md": '---\n{"versions": [{"version": "1.0.0", "status": "approved", "spec": "architecture/../x.json"}]}\n---\n',
                     "x.json": json.dumps({"paths": {"/x": {"get": {"operationId": "x"}}}})})
        self.assertEqual(S.spec_routes(self.repo, "IF-004", "1.0.0"), {})


SRC, UNIT = "backend/src/a.ts", "backend/src/a.test.ts"


class Changes(QaDiffCase):
    """The changes that built an AC, and the lines they wrote."""
    def merge(self, files, side=None):
        """A change merged like a pull request: one commit on a branch and a merge commit. `side` lands on main meanwhile."""
        self.git("checkout", "-q", "-b", "change")
        self.commit(files)
        self.git("checkout", "-q", "main")
        if side:
            self.commit(side)
        self.git("merge", "-q", "--no-ff", "-m", "merge", "change")
        self.git("branch", "-q", "-D", "change")
        return self.git("rev-parse", "HEAD")

    def built(self, *acs):
        return S.built_by(self.repo, "HEAD", acs, ENTRY)

    def lines(self, changes, routes=({"file": SRC},), plumbing=((), ())):
        return {f: sorted(n) for f, n in S.changed_lines(self.repo, "HEAD", changes, ENTRY, {"routes": list(routes)}, plumbing).items()}

    def test_a_unit_test_that_cites_the_ac_links_the_change(self):
        one = self.merge({SRC: "1;\n", UNIT: "// cites: REQ-001/AC-001, REQ-001/AC-002/TC-001\n"}, side={"docs/x.md": "cites: REQ-001/AC-003\n"})
        two = self.merge({UNIT: "// cites: REQ-001/AC-001, REQ-001/AC-002/TC-001\n// cites: REQ-001/AC-001\n"})
        self.commit({"tests/api/z.api.test.ts": "// cites: REQ-001/AC-003\n", "backend/src/b.ts": "// cites: REQ-001/AC-003\n",
                     UNIT: "// REQ-001/AC-003 without the keyword\n"})                     # removed lines don't count either
        self.assertEqual(self.built("REQ-001/AC-001", "REQ-001/AC-002", "REQ-001/AC-003"), {"REQ-001/AC-001": [two, one], "REQ-001/AC-002": [one]})
        self.assertEqual(self.built(), {})

    def test_only_lines_that_are_still_the_changes_own(self):
        self.commit({SRC: "a;\nb;\nc;\n"})
        one = self.merge({SRC: "a;\nb1;\nb2;\nb3;\nc;\n"})
        two = self.merge({SRC: "new;\na;\nb1;\nother;\n  b3;\nc;\n"})                  # a new indent leaves a line its writer's
        self.assertEqual((self.lines([one]), self.lines([two]), self.lines([one, two])), ({SRC: [3, 5]}, {SRC: [1, 4]}, {SRC: [1, 3, 4, 5]}))
        self.assertEqual(set(S.changed_lines(self.repo, "HEAD", [one], ENTRY, {"routes": [{"file": SRC}]}, ((), ()))[SRC].values()), {one})

    def test_what_is_left_out(self):
        sha = self.merge({p: "1;\n" for p in (SRC, UNIT, "client/src/page.ts", "backend/src/auth/x.ts", "backend/src/pg.ts", "backend/notes.md", "docs/x.ts")})
        self.assertEqual(self.lines([sha], plumbing=(("backend/src/pg.ts",), ())), {SRC: [1]})
        self.commit({SRC: None})
        self.assertEqual(self.lines([sha], plumbing=(("backend/src/pg.ts",), ())), {})

    def test_the_functions_and_the_rest_of_the_file(self):
        graph = {"routes": [route("get", "/a", [0])], "functions": [fn("used", line=10), fn("badRequest", line=20), fn("other", line=30)]}
        units, left = S.changed_units(graph, {SRC: {2: "x", 12: "x", 21: "x"}}, ((), ("badRequest",)))
        self.assertEqual([(u["name"], u["group"], u["routes"]) for u in units], [("used", "changed", 1), (None, "changed", 0)])
        self.assertEqual([u["name"] for u in left], ["badRequest"])
        made = [(SRC, n, 1, n, 5, "X", "") for n in (2, 12, 21)]
        self.assertEqual(S.assign(made, units, left), {0: [made[1]], 1: [made[0]]})
        self.assertEqual(S.line_ranges({SRC: {5: "x", 1: "x", 2: "x"}}), {SRC: [(1, 2), (5, 5)]})

    def test_all_slots_go_to_the_changed_code(self):
        units = [{"group": "changed", "name": "f", "file": SRC, "line": 1, "spans": [], "routes": 0}]
        made = [(SRC, 1, n, 1, n + 1, "X", "") for n in range(80)]
        self.assertEqual({g: len(k) for g, k in S.choose({0: made}, units, S.CHANGED_SLOTS).items()}, {"handlers": 0, "own": 0, "shared": 0, "changed": 50})


def fn(name, calls=(), file="backend/src/a.ts", line=100):
    return {"name": name, "file": file, "start": [line, 1], "end": [line + 5, 2], "calls": list(calls)}


def route(method, path, calls=(), line=1, handler=None, resolved=True, file="backend/src/a.ts"):
    return {"method": method, "path": path, "file": file, "start": [line, 3], "end": [line + 9, 5], "handler": handler, "resolved": resolved, "calls": list(calls)}


class Groups(unittest.TestCase):
    def groups(self, graph, routes=None, plumbing=((), ())):
        units, left, found, missing = S.groups(graph, routes or {"getPlan": PLAN}, ENTRY, (list(plumbing[0]), set(plumbing[1])))
        return {u["name"]: (u["group"], u["routes"]) for u in units}, {f["name"]: f["reason"] for f in left}, found, missing

    def test_own_and_shared_at_most_three_steps_away(self):
        graph = {"routes": [route("get", "/plan", [0, 4]), route("post", "/plan", [5], line=20)],
                 "functions": [fn("one", [1]), fn("two", [2]), fn("three", [3]), fn("four"), fn("total"), fn("a", [6]), fn("b", [7]), fn("c", [8]), fn("d", [4])]}
        # `total` is one step from the route under test and five from the other one: reach has no limit.
        got = self.groups(graph)
        self.assertEqual(got[0], {"getPlan": ("handlers", 1), "one": ("own", 1), "two": ("own", 1), "three": ("own", 1), "total": ("shared", 2)})
        both = self.groups(graph, {"getPlan": PLAN, "startPlan": START})[0]
        self.assertEqual((both["total"], both["c"]), (("own", 2), ("own", 1)))
        self.assertNotIn("d", both)

    def test_a_function_that_calls_back_ends(self):
        graph = {"routes": [route("get", "/plan", [0])], "functions": [fn("a", [1]), fn("b", [0, 1])]}
        self.assertEqual(set(self.groups(graph)[0]), {"getPlan", "a", "b"})

    def test_what_is_left_out(self):
        graph = {"routes": [route("get", "/plan", range(6))],
                 "functions": [fn("gen", file="backend/src/generated/x.ts"), fn("hash", [6], file="backend/src/auth/auth.ts"), fn("sendError"),
                               fn("Store.save"), fn("pg", file="backend/src/pg-store.ts"), fn("kept"), fn("behind")]}
        units, left, _, _ = self.groups(graph, plumbing=(["backend/src/*-store.ts"], ["sendError", "save"]))
        self.assertEqual(left, {"gen": "generated", "hash": "protected", "sendError": "plumbing", "Store.save": "plumbing", "pg": "plumbing"})
        self.assertEqual(set(units), {"getPlan", "kept", "behind"})

    def test_a_protected_file_counts_when_its_handler_is_under_test(self):
        auth = "backend/src/auth/auth.ts"
        graph = {"routes": [route("get", "/plan", [0, 1], file=auth)], "functions": [fn("cookie", file=auth), fn("derive", file="backend/src/auth/password.ts")]}
        units, left, _, _ = self.groups(graph)
        self.assertEqual((set(units), left), ({"getPlan", "cookie"}, {"derive": "protected"}))

    def test_a_named_handler_is_the_handler(self):
        graph = {"routes": [route("get", "/plan", [0], handler=0)], "functions": [fn("show", [1], line=50), fn("a", [2]), fn("b", [3]), fn("c", [4]), fn("d")]}
        units, _, _, _ = S.groups(graph, {"getPlan": PLAN}, ENTRY, ([], set()))
        self.assertEqual([u["name"] for u in units], ["getPlan", "a", "b", "c"])
        self.assertEqual([s[1] for s in units[0]["spans"]], [[1, 3], [50, 1]])

    def test_operations_without_one_handler(self):
        graph = {"routes": [route("get", "/plan", [0]), route("get", "/plan", line=20), route("post", "/plan", line=40, resolved=False),
                            route("delete", "/plan/:id", [0], line=60), route("get", None, [0], line=80, resolved=False)], "functions": [fn("a")]}
        units, _, found, missing = self.groups(graph, {"getPlan": PLAN, "startPlan": START, "removePlan": ("delete", "/plan/{planId}"), "lost": None})
        self.assertEqual((found, missing), (["removePlan"], ["getPlan", "lost", "startPlan"]))
        self.assertEqual(units["a"], ("shared", 3))     # an unresolved route is a route that isn't under test
        self.assertEqual(S.unresolved(graph), [{"file": "backend/src/a.ts", "line": 40}, {"file": "backend/src/a.ts", "line": 80}])


def key(line, col=1, last=None, file="a.ts"):
    return (file, line, col, last or line, col + 4, "BooleanLiteral", "false")


def unit(group, first, last, file="a.ts"):
    return {"group": group, "spans": [(file, [first, 1], [last, 99])]}


class Choice(unittest.TestCase):
    def test_the_slots_and_where_unused_ones_go(self):
        def taken(**sizes):
            units = [unit(g, 1, 9) for g in S.SLOTS]
            picked = S.choose({n: [key(1, c, file=g) for c in range(sizes[g])] for n, g in enumerate(S.SLOTS) if sizes[g]}, units)
            return tuple(len(picked[g]) for g in S.SLOTS)
        for sizes, want in (((90, 90, 90), (20, 20, 10)), ((90, 0, 90), (40, 0, 10)), ((25, 5, 90), (25, 5, 20)), ((5, 90, 90), (5, 35, 10)),
                            ((0, 3, 90), (0, 3, 47)), ((3, 3, 3), (3, 3, 3)), ((0, 0, 0), (0, 0, 0))):
            self.assertEqual(taken(handlers=sizes[0], own=sizes[1], shared=sizes[2]), want, sizes)

    def test_each_function_gives_one_in_turn(self):
        units = [unit("own", 1, 100), unit("own", 200, 201), unit("own", 300, 300)]
        keys = [key(n, c) for n in range(1, 101) for c in (1, 10)] + [key(200), key(201), key(300)]
        assigned = S.assign(keys, units)
        self.assertEqual({i: len(v) for i, v in assigned.items()}, {0: 200, 1: 2, 2: 1})
        picked = S.choose(assigned, units, {"handlers": 0, "own": 5, "shared": 0})["own"]
        self.assertEqual({S.owner(k, units) for k in picked[:3]}, {0, 1, 2})
        self.assertEqual([sum(S.owner(k, units) == i for k in picked) for i in range(3)], [2, 2, 1])
        self.assertEqual(picked, S.choose(S.assign(keys[::-1], units), units, {"handlers": 0, "own": 5, "shared": 0})["own"])

    def test_a_mutant_belongs_to_the_smallest_code_that_holds_it(self):
        units = [unit("handlers", 1, 50), unit("own", 10, 20)]
        self.assertEqual([S.owner(k, units) for k in (key(5), key(12), key(5, last=15), key(60), key(5, file="b.ts"))], [0, 1, 0, None, None])
        # Code left out stays out, also inside a handler.
        self.assertEqual(S.assign([key(5), key(31)], units, [unit(None, 30, 32)]), {0: [key(5)]})


class Plumbing(unittest.TestCase):
    def test_the_layer_entry(self):
        self.assertEqual(S.plumbing_of({"mutation": "none"}), ([], set()))
        self.assertEqual(S.plumbing_of({}), ([], set()))
        self.assertEqual(S.plumbing_of({"mutation": {"plumbing": {"paths": ["a/**"], "functions": ["f"]}}}), (["a/**"], {"f"}))

    def test_the_schema(self):
        schema = os.path.join(STAFF, "plugins", "staff-qa", "schemas", "test-map.schema.json")

        def load(value):
            layer = {"paths": ["t/**"], "stack": "typescript", "mutation": value, "sandbox": {"setup": [], "build": [], "test": "t", "report": "r"}}
            with tempfile.NamedTemporaryFile("w", suffix=".yml") as fh:
                json.dump({"version": 1, "areas": {"system": {"api": layer}}}, fh)
                fh.flush()
                return load_test_map(fh.name, schema)
        for good in ("none", {}, {"plumbing": {}}, {"plumbing": {"paths": ["src/**/pg-*.ts"], "functions": ["sendError", "Store.save"]}}):
            load(good)
        for bad in ("some", {"plumbing": ["sendError"]}, {"plumbing": {"names": []}}, {"plumbing": {"functions": ["a b"]}}, {"plumbing": {"paths": ["/etc"]}}):
            with self.subTest(bad=bad), self.assertRaises(HarnessError):
                load(bad)


SOURCE = {
    "src/routes.ts": '''import { total as sum } from "./index.js";
import { Store } from "./store.js";
import * as views from "./views.js";
const PATH = "/fixed";
function sendError(reply: any) { return reply.send(1); }
export function routes(app: any, deps: { load(): number; hook: () => void }) {
  const answer = (reply: any) => reply.send(views.show());
  app.get("/plan", async (request: any, reply: any) => {
    const twice = (n: number) => n * 2;
    if (!request.ok) return sendError(reply);
    deps.load();
    return [1].map(sum).map(twice);
  });
  app.post<{ Body: string }>("/plan", { config: 1 }, async (_: any, reply: any) => answer(reply));
  app.put(PATH, show);
  app.get(`/days/${deps.load()}`, show);
  app.delete("/x", deps.hook);
  app.patch("/wrapped", guard(async () => new Store().save()));
  app.route({ method: ["GET", "HEAD"], url: "/multi", handler: show });
  const map = new Map<string, number>();
  map.get("/plan");
  app.post("/client", { body: 1 });
}
function show() { return new Store(); }
function guard(f: () => unknown) { return f; }
''',
    "src/other.ts": "export function sendError() { return 2; }\nexport const sort = (xs: number[]) => xs.sort(compare);\nfunction compare(a: number, b: number) { return a - b; }\n",
    "src/index.ts": 'export { total } from "./total.js";\n',
    "src/total.ts": 'import { sort } from "./other.js";\nexport const total = (n: number) => sort([n]).length;\n',
    "src/views.ts": "export function show() { return 1; }\n",
    "src/store.ts": "export class Store {\n  constructor() { this.save(); }\n  save() { return this.#key(); }\n  #key() { return 1; }\n}\n",
}


@unittest.skipUnless(shutil.which("node") and os.path.exists(os.path.join(mutation.TOOL, "node_modules", "typescript")),
                     "needs node and `npm ci --prefix harness/mutation --ignore-scripts`")
class CallGraph(QaDiffCase):
    """The static analysis itself, with the pinned TypeScript parser."""

    def setUp(self):
        super().setUp()
        self.commit({**SOURCE, "src/routes.test.ts": 'app.get("/test", () => 1);\n'})
        with tempfile.TemporaryDirectory() as work:
            self.graph = S.call_graph(self.repo, {"source": ["src/**"]}, work, dict(os.environ))

    def calls(self, method, path):
        r = next(r for r in self.graph["routes"] if (r["method"], r["path"]) == (method, path))
        return {(self.graph["functions"][i]["name"], self.graph["functions"][i]["file"]) for i in r["calls"]}

    def test_the_routes(self):
        self.assertEqual([(r["method"], r["path"], r["start"][0], r["end"][0], r["resolved"]) for r in self.graph["routes"]],
                         [("get", "/plan", 8, 13, True), ("post", "/plan", 14, 14, True), ("put", "/fixed", 15, 15, True), ("get", None, 16, 16, False),
                          ("delete", "/x", 17, 17, False), ("patch", "/wrapped", 18, 18, True), ("get", "/multi", 19, 19, True), ("head", "/multi", 19, 19, True)])
        handler = next(r for r in self.graph["routes"] if r["path"] == "/fixed")["handler"]
        self.assertEqual(self.graph["functions"][handler]["name"], "show")

    def test_calls_go_through_imports_and_never_by_name(self):
        # sendError is this file's own; `total` comes through another file and a new name; deps.load() arrives as a value.
        self.assertEqual(self.calls("get", "/plan"), {("sendError", "src/routes.ts"), ("total", "src/total.ts")})
        self.assertEqual(self.calls("post", "/plan"), {("answer", "src/routes.ts")})
        self.assertEqual(self.calls("patch", "/wrapped"), {("guard", "src/routes.ts"), ("Store.constructor", "src/store.ts"), ("Store.save", "src/store.ts")})

    def test_functions_behind_functions(self):
        by = {(f["name"], f["file"]): {self.graph["functions"][i]["name"] for i in f["calls"]} for f in self.graph["functions"]}
        self.assertEqual(by["total", "src/total.ts"], {"sort"})
        self.assertEqual(by["sort", "src/other.ts"], {"compare"})          # named as a callback
        self.assertEqual(by["answer", "src/routes.ts"], {"show"})
        self.assertEqual(by["Store.save", "src/store.ts"], {"Store.#key"})
        self.assertNotIn(("sendError", "src/other.ts"), by)                # no route reaches it
        self.assertEqual(S.steps_from(self.graph["routes"][0], self.graph["functions"]),
                         {i: n for i, f in enumerate(self.graph["functions"]) for name, n in (("sendError", 1), ("total", 1), ("sort", 2), ("compare", 3)) if f["name"] == name})


if __name__ == "__main__":
    unittest.main()
