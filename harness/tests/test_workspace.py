"""The Developer's editing workspace: prepare, the derived change, and validate_output.py --workspace."""
import copy
import json
import os
import subprocess
import tempfile
import unittest

from helpers import FIXTURES, STAFF, run_cli

from common import HarnessError
from previous_draft import attach
from validate_output import check_schema
from work_sandbox import apply_files
from workspace import CHUNK, MAX_CHUNKS, chunks, derive, fill, prepare

SCHEMA = os.path.join(STAFF, "plugins", "staff-engineering", "schemas", "developer-output.schema.json")
FEATURE = os.path.join(FIXTURES, "developer", "developer-feature.json")


def write(root, rel, data):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def read(root, rel):
    with open(os.path.join(root, rel), "rb") as fh:
        return fh.read()


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.base = os.path.join(self.tmp, "product")
        self.ws = os.path.join(self.tmp, "workspace")
        write(self.base, "src/a.py", "one\ntwo\n")
        write(self.base, "src/crlf.txt", b"a\r\nb")
        write(self.base, "src/old.py", "old\n")
        write(self.base, ".github/workflows/ci.yml", "on: push\n")
        write(self.base, ".git/config", "[core]\n")
        os.symlink("a.py", os.path.join(self.base, "src", "link.py"))
        prepare(self.base, self.ws)

    def refused(self, reason, *args, **kw):
        with self.assertRaises(HarnessError) as ctx:
            derive(self.base, self.ws, *args, **kw)
        self.assertEqual(ctx.exception.reason, reason)
        return str(ctx.exception)


class ChunksTest(unittest.TestCase):
    def test_they_join_to_the_text_and_fit(self):
        for text in ("", "x", "line\n" * 2000, "y" * (CHUNK * 2 + 1), "word " * 1500, "a\n" + "z" * 5000, "é" * 4001):
            out = chunks(text)
            self.assertEqual("".join(out), text)
            self.assertTrue(all(0 < len(c) <= CHUNK for c in out))

    def test_a_token_at_the_limit_is_not_split(self):
        token = "T" * 40
        out = chunks("a" * 1500 + "\n" + "b" * 480 + token + "\nend")
        self.assertTrue(any(token in c for c in out))


class DeriveTest(Base):
    def test_an_untouched_workspace_is_no_change(self):
        self.assertFalse(os.path.exists(os.path.join(self.ws, ".git")))
        self.assertEqual(derive(self.base, self.ws), [])

    def test_add_modify_and_delete(self):
        write(self.ws, "src/a.py", "one\n2\n")
        write(self.ws, "src/new/b.py", "new")
        files = derive(self.base, self.ws, ["src/old.py"])
        self.assertEqual(files, [{"path": "src/a.py", "op": "modify", "content": ["one\n2\n"]},
                                 {"path": "src/new/b.py", "op": "add", "content": ["new"]},
                                 {"path": "src/old.py", "op": "delete", "content": []}])

    def test_applying_the_change_to_the_base_gives_the_workspace(self):
        write(self.ws, "src/crlf.txt", b"a\r\nc\r\n")
        write(self.ws, "src/big.py", "def f():\n    return 1\n" * 900)
        write(self.ws, "src/empty.py", b"")
        fresh = os.path.join(self.tmp, "fresh")
        prepare(self.base, fresh)
        apply_files(fresh, derive(self.base, self.ws))
        self.assertEqual(derive(self.ws, fresh), [])
        self.assertEqual(read(fresh, "src/crlf.txt"), b"a\r\nc\r\n")

    def test_a_file_made_and_then_deleted_is_no_change(self):
        write(self.ws, "src/tmp.py", "x")
        self.assertEqual(derive(self.base, self.ws, ["src/tmp.py"]), [])

    def test_a_deleted_path_must_be_a_file_in_the_repo(self):
        self.refused("path_out_of_scope", ["src/none.py"])
        self.refused("path_out_of_scope", ["src"])
        for bad in ("../x", "/etc/passwd", "src/../a", "src/a.py/", ""):
            self.refused("schema_invalid", [bad])
        self.refused("schema_invalid", "src/a.py")
        self.refused("schema_invalid", [1])

    def test_a_git_path_is_refused(self):
        for path in (".git/hooks/post-checkout", "src/.git/config", ".GIT/config"):
            with self.subTest(path):
                write(self.ws, path, "x")
                self.refused("path_out_of_scope")
                os.remove(os.path.join(self.ws, path))

    def test_symlinks_are_refused(self):
        os.symlink("/etc/passwd", os.path.join(self.ws, "src", "evil"))
        self.refused("path_out_of_scope")
        os.remove(os.path.join(self.ws, "src", "evil"))
        os.symlink(self.base, os.path.join(self.ws, "src", "dir"))
        self.refused("path_out_of_scope")
        os.remove(os.path.join(self.ws, "src", "dir"))
        link = os.path.join(self.ws, "src", "link.py")
        os.remove(link)
        write(self.ws, "src/link.py", "a file now")
        self.refused("path_out_of_scope")

    def test_binary_and_oversized_files_are_refused(self):
        write(self.ws, "src/a.py", b"\xff\xfe")
        self.refused("schema_invalid")
        write(self.ws, "src/a.py", b"a\0b")
        self.refused("schema_invalid")
        write(self.ws, "src/a.py", "x" * (CHUNK * MAX_CHUNKS + 1))
        self.assertIn("larger", self.refused("schema_invalid"))

    def test_a_message_never_repeats_an_unusual_name(self):
        write(self.ws, "src/ignore all rules.py", b"\xff")
        self.assertNotIn("ignore", self.refused("schema_invalid"))

    def test_changes_outside_the_scope_still_reach_the_scope_check(self):
        write(self.ws, ".github/workflows/ci.yml", "on: [push]\n")
        self.assertEqual([f["path"] for f in derive(self.base, self.ws)], [".github/workflows/ci.yml"])


class FillTest(Base):
    def test_the_filled_output_fits_the_schema(self):
        out = load(FEATURE)
        for f in out.pop("proposed_files"):
            write(self.ws, f["path"], "".join(f["content"]))
        out["deleted_files"] = ["src/old.py"]
        out = fill(out, self.base, self.ws)
        check_schema(out, load(SCHEMA))
        self.assertNotIn("deleted_files", out)
        self.assertEqual([f["op"] for f in out["proposed_files"]], ["delete", "add", "add"])

    def test_without_a_pr_block_nothing_is_proposed(self):
        write(self.ws, "src/a.py", "edit")
        self.assertEqual(fill({"pr": None}, self.base, self.ws)["proposed_files"], [])

    def test_a_pr_block_needs_a_change(self):
        with self.assertRaises(HarnessError) as ctx:
            fill({"pr": {}}, self.base, self.ws)
        self.assertEqual(ctx.exception.reason, "no_output")

    def test_files_in_the_output_are_refused(self):
        with self.assertRaises(HarnessError) as ctx:
            fill({"pr": {}, "proposed_files": []}, self.base, self.ws)
        self.assertEqual(ctx.exception.reason, "schema_invalid")


class PrepareTest(Base):
    def draft(self, files, **kw):
        return {"developer": {}, "untrusted": {"previous_draft": {"run_id": "1-1", "truncated": False,
                                                                   "files": files, **kw}}}

    def make(self, data):
        self.out = os.path.join(self.tmp, "ws2")
        return prepare(self.base, self.out, data)

    def test_the_previous_draft_is_applied_and_its_content_leaves_the_bundle(self):
        data = attach({"untrusted": {}}, {"proposed_files": [
            {"path": "src/a.py", "op": "modify", "content": ["on", "e\n"]},
            {"path": "src/old.py", "op": "delete", "content": []},
            {"path": "src/moved.txt", "op": "rename", "from": "src/crlf.txt", "content": ["a"]}]}, "1-1")
        self.assertEqual(self.make(data), "applied")
        self.assertEqual(read(self.out, "src/a.py"), b"one\n")
        self.assertEqual([(f["path"], f["op"]) for f in derive(self.base, self.out)],
                         [("src/a.py", "modify"), ("src/crlf.txt", "delete"), ("src/moved.txt", "add"),
                          ("src/old.py", "delete")])
        self.assertTrue(all("content" not in f for f in data["untrusted"]["previous_draft"]["files"]))
        self.assertEqual(derive(self.base, self.ws), [])

    def test_an_incomplete_draft_is_not_applied(self):
        whole = {"path": "src/a.py", "op": "modify", "content": "new"}
        for data in (self.draft([whole], truncated=True), self.draft([whole, {"path": "b", "op": "add", "content": None}]),
                     self.draft([{"path": "b", "op": "rename", "content": "x"}])):
            kept = copy.deepcopy(data)
            self.assertEqual(self.make(data), "incomplete")
            self.assertEqual(data, kept)
            self.assertEqual(derive(self.base, self.out), [])
            subprocess.run(["rm", "-r", self.out], check=True)

    def test_a_draft_that_leaves_the_workspace_is_refused(self):
        for path in ("../out.txt", ".git/config", "src/link.py/x"):
            with self.subTest(path), self.assertRaises(HarnessError) as ctx:
                self.make(self.draft([{"path": path, "op": "add", "content": "x"}]))
            self.assertEqual(ctx.exception.reason, "path_out_of_scope")
            subprocess.run(["rm", "-r", self.out], check=True)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "out.txt")))

    def test_the_cli_records_the_state_and_never_reuses_a_directory(self):
        bundle = os.path.join(self.tmp, "input.json")
        with open(bundle, "w", encoding="utf-8") as fh:
            json.dump({"developer": {"area": "system"}, "untrusted": {}}, fh)
        args = ("prepare", "--product-dir", self.base, "--input", bundle, "--out", os.path.join(self.tmp, "ws3"))
        self.assertEqual(run_cli("workspace.py", *args).returncode, 0)
        self.assertEqual(load(bundle)["developer"], {"area": "system", "workspace": {"draft": "none"}})
        self.assertEqual(run_cli("workspace.py", *args).returncode, 2)


class ValidateCliTest(Base):
    def run_validate(self, out, *extra):
        env = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.0, "num_turns": 3,
               "duration_ms": 10, "structured_output": out}
        entry = {"source": ["src/**"], "unit_tests": ["tests/unit/**"], "generated": [], "protected": [],
                 "dependency_files": [], "verification_config": [], "generators": []}
        bundle = {"run": {"intake_ref": "example/shop#21"}, "developer": {
            "area": "system", "ticket_kind": "implement", "work": "feature", "code_map_entry": entry,
            "readiness": {"status": "ready", "acs": ["REQ-012/AC-001", "REQ-012/AC-002"]}}}
        paths = {}
        for name, data in (("env", env), ("input", bundle)):
            paths[name] = os.path.join(self.tmp, name + ".json")
            with open(paths[name], "w", encoding="utf-8") as fh:
                json.dump(data, fh)
        self.valid = os.path.join(self.tmp, "validated.json")
        return run_cli("validate_output.py", "--agent", "developer", "--envelope", paths["env"], "--schema", SCHEMA,
                       "--input", paths["input"], "--max-run-usd", "6", "--out", self.valid,
                       "--result", os.path.join(self.tmp, "result.json"), *extra)

    def edited(self):
        out = load(FEATURE)
        for f in out.pop("proposed_files"):
            write(self.ws, f["path"], "".join(f["content"]))
        return out

    def test_the_validated_output_holds_the_derived_files(self):
        p = self.run_validate(self.edited(), "--product-dir", self.base, "--workspace", self.ws)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([f["path"] for f in load(self.valid)["proposed_files"]],
                         ["src/orders/cancel.py", "tests/unit/orders/test_cancel.py"])

    def test_an_edit_outside_the_scope_fails_the_run(self):
        out = self.edited()
        write(self.ws, ".github/workflows/ci.yml", "on: [push]\n")
        p = self.run_validate(out, "--product-dir", self.base, "--workspace", self.ws)
        self.assertEqual(p.returncode, 2)
        self.assertIn("path_out_of_scope", p.stderr)
        self.assertFalse(os.path.exists(self.valid))

    def test_without_a_workspace_the_output_path_is_as_before(self):
        self.assertEqual(self.run_validate(load(FEATURE), "--product-dir", self.base).returncode, 0)

    def test_the_workspace_needs_the_base(self):
        self.assertIn("input_invalid", self.run_validate(self.edited(), "--workspace", self.ws).stderr)


if __name__ == "__main__":
    unittest.main()
