"""A new interface version written as a change to its base version (S-ARCH-037, -055).

The Architect gives a new version of an interface that already has one as `base` (an approved or deprecated version
of the same interface on main) plus `change`, never as a full document. This code, never the model, reads the base's
spec file, applies the change all or nothing, and puts the result in `document`, where every existing spec check reads
it (validate_output.check_architect, the renderer, the eval). The version entry records its `base` (S-ARCH-008).

- Formats stored as JSON or YAML: `change` is a JSON Patch (RFC 6902) as JSON text. An operation that changes, moves
  or removes an existing list item by index, or anything inside one, comes directly after a `test` operation on the
  same item: on its identifying field (`name`, `$ref` or `url`) or on the whole item. Appending or inserting needs
  none. The result is written as the spec files are (YAML: safe_dump, keys in order, width 120; JSON: indent 2).
- Other formats (SDL, `.proto`): `change` is a unified diff, applied at the line numbers it states, with every context
  and removed line matching.

Refusals: `spec_base_invalid` (no or a wrong base, or a full document for an interface that has an approved or
deprecated version) and `spec_change_failed` (the change does not apply cleanly, or misses a required `test`).
Details name positions only, never text from the output, so blind eval logs stay clean.
"""
import copy
import json
import os
import re

import yaml

from common import HarnessError

KEPT = ("approved", "deprecated")
ID_FIELDS = ("name", "$ref", "url")
YAML_EXT = (".yaml", ".yml")
JSON_EXT = (".json",)
INDEX = re.compile(r"0|[1-9][0-9]*")
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class _Fail(Exception):
    """A change that doesn't apply; the caller adds where."""


# --- JSON Patch (RFC 6902) -------------------------------------------------------------------------------------------

def _tokens(pointer):
    if not isinstance(pointer, str):
        raise _Fail("a path is not a string")
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise _Fail("a path does not start with /")
    return [t.replace("~1", "/").replace("~0", "~") for t in pointer[1:].split("/")]


def _index(node, tok, *, end_ok=False):
    """The list index `tok` names in `node`; with end_ok, `-` or len(node) (an insert position) too."""
    if end_ok and tok == "-":
        return len(node)
    if not INDEX.fullmatch(tok):
        raise _Fail("a list index is not a number")
    i = int(tok)
    if i > len(node) or (i == len(node) and not end_ok):
        raise _Fail("a list index is out of range")
    return i


def _walk(doc, tokens):
    node = doc
    for tok in tokens:
        if isinstance(node, dict):
            if tok not in node:
                raise _Fail("a path names a member that does not exist")
            node = node[tok]
        elif isinstance(node, list):
            node = node[_index(node, tok)]
        else:
            raise _Fail("a path goes through a value that is not an object or a list")
    return node


def _same(a, b):
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def _add(doc, tokens, value):
    if not tokens:
        return value
    parent = _walk(doc, tokens[:-1])
    if isinstance(parent, dict):
        parent[tokens[-1]] = value
    elif isinstance(parent, list):
        parent.insert(_index(parent, tokens[-1], end_ok=True), value)
    else:
        raise _Fail("a path goes through a value that is not an object or a list")
    return doc


def _remove(doc, tokens):
    if not tokens:
        raise _Fail("the whole document cannot be removed")
    parent = _walk(doc, tokens[:-1])
    if isinstance(parent, dict):
        if tokens[-1] not in parent:
            raise _Fail("a path names a member that does not exist")
        return parent.pop(tokens[-1])
    if isinstance(parent, list):
        return parent.pop(_index(parent, tokens[-1]))
    raise _Fail("a path goes through a value that is not an object or a list")


def _items(doc, tokens, last_is_insert):
    """Paths (token lists) of the existing list items `tokens` goes through by index, outermost first."""
    found, node = [], doc
    for k, tok in enumerate(tokens):
        last = k == len(tokens) - 1
        if isinstance(node, list):
            if last and last_is_insert:
                break
            found.append(tokens[:k + 1])
            if last:
                break
            node = node[_index(node, tok)]
        elif isinstance(node, dict) and not last:
            if tok not in node:
                break   # _walk will refuse it with its own reason
            node = node[tok]
        else:
            break
    return found


def _guarded(prev, item):
    """Whether `prev` is a `test` on list item `item`: the whole item or its identifying field."""
    if not isinstance(prev, dict) or prev.get("op") != "test":
        return False
    try:
        t = _tokens(prev.get("path"))
    except _Fail:
        return False
    return t == item or (len(t) == len(item) + 1 and t[:-1] == item and t[-1] in ID_FIELDS)


def apply_patch(doc, ops):
    """`doc` with the JSON Patch `ops` applied, all or nothing. Raises _Fail."""
    if not isinstance(ops, list) or not ops:
        raise _Fail("the change is not a non-empty JSON Patch list")
    doc = copy.deepcopy(doc)
    prev = None
    for k, op in enumerate(ops):
        try:
            if not isinstance(op, dict) or op.get("op") not in ("add", "remove", "replace", "move", "copy", "test"):
                raise _Fail("not a JSON Patch operation")
            name, path = op["op"], _tokens(op.get("path"))
            if name in ("add", "replace", "test") and "value" not in op:
                raise _Fail("no value")
            if name != "test":
                touched = _items(doc, path, last_is_insert=name in ("add", "move", "copy"))
                if name == "move":
                    touched = _items(doc, _tokens(op.get("from")), last_is_insert=False) or touched
                if touched and not _guarded(prev, touched[-1]):
                    raise _Fail("it changes a list item by index without a test on that item directly before it")
            if name == "add":
                doc = _add(doc, path, copy.deepcopy(op["value"]))
            elif name == "remove":
                _remove(doc, path)
            elif name == "replace":
                _walk(doc, path)
                value = copy.deepcopy(op["value"])
                if not path:
                    doc = value
                else:   # in place, so an object member keeps its position in the file
                    parent = _walk(doc, path[:-1])
                    parent[path[-1] if isinstance(parent, dict) else _index(parent, path[-1])] = value
            elif name == "move":
                src = _tokens(op.get("from"))
                if path[:len(src)] == src and path != src:
                    raise _Fail("a value cannot move into itself")
                doc = _add(doc, path, _remove(doc, src))
            elif name == "copy":
                doc = _add(doc, path, copy.deepcopy(_walk(doc, _tokens(op.get("from")))))
            elif not _same(_walk(doc, path), op["value"]):
                raise _Fail("a test does not match")
        except _Fail as e:
            raise _Fail(f"operation {k}: {e}") from None
        except (KeyError, TypeError, IndexError):
            raise _Fail(f"operation {k}: malformed") from None
        prev = op
    return doc


# --- unified diff ----------------------------------------------------------------------------------------------------

def apply_diff(text, diff):
    """`text` with the unified diff applied at its stated lines, every context and removed line matching."""
    old = text.split("\n")
    trailing = old[-1] == ""
    if trailing:
        old = old[:-1]
    lines = diff.split("\n")
    out, at, k, hunks = [], 0, 0, 0
    while k < len(lines) and not lines[k].startswith("@@"):
        if lines[k] and not lines[k].startswith(("--- ", "+++ ", "diff ", "index ")):
            raise _Fail("the diff has text before its first hunk")
        k += 1
    while k < len(lines):
        m = HUNK.match(lines[k])
        if not m:
            if lines[k] == "" and k == len(lines) - 1:
                break
            raise _Fail("a hunk header is malformed")
        hunks += 1
        start, count = int(m.group(1)), int(m.group(2) or 1)
        new_count = int(m.group(4) or 1)
        begin = start - 1 if count else start
        if begin < at or begin > len(old):
            raise _Fail(f"hunk {hunks} starts outside the file or before the previous hunk")
        out += old[at:begin]
        at, seen_old, seen_new = begin, 0, 0
        k += 1
        while k < len(lines) and not lines[k].startswith("@@"):
            line = lines[k]
            if line.startswith("\\"):
                k += 1
                continue
            if line == "" and k == len(lines) - 1:
                break
            tag, body = (line[:1], line[1:]) if line else (" ", "")
            if tag in (" ", "-"):
                if at >= len(old) or old[at] != body:
                    raise _Fail(f"hunk {hunks}: a context or removed line does not match the base")
                if tag == " ":
                    out.append(body)
                    seen_new += 1
                at += 1
                seen_old += 1
            elif tag == "+":
                out.append(body)
                seen_new += 1
            else:
                raise _Fail(f"hunk {hunks}: a line has no diff prefix")
            k += 1
        if (seen_old, seen_new) != (count, new_count):
            raise _Fail(f"hunk {hunks}: its line counts do not match its header")
    if not hunks:
        raise _Fail("the diff has no hunk")
    out += old[at:]
    return "\n".join(out) + ("\n" if trailing else "")


# --- the spec ---------------------------------------------------------------------------------------------------------

def apply_change(base_text, ext, change):
    """The new spec file's text from its base's text, its file extension and the change. Raises _Fail."""
    if ext in YAML_EXT or ext in JSON_EXT:
        try:
            ops = json.loads(change)
        except ValueError:
            raise _Fail("the change is not JSON") from None
        try:
            doc = json.loads(base_text) if ext in JSON_EXT else yaml.safe_load(base_text)
        except (ValueError, yaml.YAMLError):
            raise _Fail("the base's spec file does not parse") from None
        new = apply_patch(doc, ops)
        if ext in JSON_EXT:
            return json.dumps(new, indent=2, ensure_ascii=False) + "\n"
        return yaml.safe_dump(new, sort_keys=False, allow_unicode=True, width=120)
    return apply_diff(base_text, change)


def _spec_file(product_dir, rel):
    root = os.path.realpath(product_dir)
    path = os.path.realpath(os.path.join(root, rel))
    if not rel.startswith("architecture/") or not path.startswith(root + os.sep) or not os.path.isfile(path):
        return None
    return path


def apply_spec_changes(out, truth, product_dir):
    """Applies each `spec_versions[]` change to its base on main, in place: `document` gets the new spec and the
    interface's version entry its `base`. A full document stays only for an interface's first version. Returns how
    many changes were applied. Raises HarnessError spec_base_invalid, spec_change_failed or schema_invalid."""
    applied = 0
    for i, s in enumerate(out.get("spec_versions") or []):
        rec = truth.get(s["if_id"])
        kept = [v for v in (rec.get("versions") or [] if isinstance(rec, dict) else [])
                if isinstance(v, dict) and v.get("status") in KEPT]
        base, change = s.get("base"), s.get("change")
        if base is None:
            if change is not None:
                raise HarnessError("schema_invalid", f"/spec_versions/{i} has a change but no base")
            if kept:
                raise HarnessError("spec_base_invalid", f"/spec_versions/{i} is a full document, but the interface "
                                   "has an approved or deprecated version: write a change to one of them")
            continue
        if s.get("document") is not None or change is None:
            raise HarnessError("schema_invalid", f"/spec_versions/{i} needs a change and no document with its base")
        entry = next((v for v in kept if str(v.get("version")) == base), None)
        if entry is None:
            raise HarnessError("spec_base_invalid", f"/spec_versions/{i}/base is not an approved or deprecated "
                               "version of this interface on main")
        path = _spec_file(product_dir, str(entry.get("spec") or "")) if product_dir else None
        if path is None:
            raise HarnessError("spec_base_invalid", f"/spec_versions/{i}/base has no spec file on main")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        try:
            s["document"] = apply_change(text, os.path.splitext(path)[1].lower(), change)
        except _Fail as e:
            raise HarnessError("spec_change_failed", f"/spec_versions/{i}/change: {e}") from None
        for a in out.get("artifacts") or []:
            if a.get("type") == "interface" and a.get("id") == s["if_id"]:
                for v in a.get("versions") or []:
                    if v.get("version") == s["version"]:
                        v["base"] = base
        applied += 1
    return applied
