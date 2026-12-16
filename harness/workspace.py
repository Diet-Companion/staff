"""The Developer's editing workspace (S-DEV-021, S-DEV-042): the model edits files, the harness derives the change.

  prepare  Copies a checkout of the base, without its .git, to a new directory the model may edit. When the
           bundle holds a complete previous draft, its files are applied to the copy, and the bundle then names
           them without their content. `developer.workspace.draft` says what happened: applied, incomplete (files
           are missing from the draft, so none is applied and the bundle keeps what it has) or none.

`derive` compares the workspace with the untouched checkout and returns `proposed_files` in the shape of
developer-output.schema.json, so every later step (validation, sandbox, draft, publish) works as before. The
model returns only `deleted_files`, because it has no tool that deletes; a move is a new file plus a delete.

The workspace is untrusted: nothing in it is run here, and the comparison reads both trees without git, so an
edited git setting or hook has no effect. A symlink that isn't the base's own, a `.git` path, binary content and
an oversized file are refused, never skipped.
"""
import argparse
import os
import re
import shutil

from common import HarnessError, load_json, run_main, write_json

CHUNK = 2000        # the schema's chunk limit (S-DEV-021)
MAX_CHUNKS = 50     # the schema's chunks per file
SAFE_PATH = re.compile(r"^[A-Za-z0-9_./-]{1,200}$")
PATH_RE = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.?(?:/|$))(?!.*//)[^\x00-\x1f\\]+(?<!/)$")


def name(path):
    """A path for a message: only when it holds plain path characters, since the model chose it."""
    return path if SAFE_PATH.match(path) else "a file"


def in_git_dir(path):
    return any(part.lower() == ".git" for part in path.split("/"))


def chunks(text):
    """The text as ordered chunks of at most CHUNK characters, cut at a line end or a space when there is one
    in the second half, so a secret-like string isn't split out of the redaction check's sight."""
    out, at = [], 0
    while at < len(text):
        end = at + CHUNK
        if end < len(text):
            cut = text.rfind("\n", at + CHUNK // 2, end)
            if cut < 0:
                cut = text.rfind(" ", at + CHUNK // 2, end)
            end = cut + 1 if cut >= 0 else end
        out.append(text[at:end])
        at = end
    return out


def tree(root, skip_git):
    """{repo-relative path: full path} of every file and symlink under root. skip_git leaves out root/.git."""
    if not os.path.isdir(root):
        raise HarnessError("input_invalid", "the workspace or the base checkout is missing")

    def stop(err):
        raise HarnessError("input_invalid", f"cannot read a directory ({type(err).__name__})")

    found = {}
    for cur, dirs, files in os.walk(root, onerror=stop, followlinks=False):
        if skip_git and cur == root:
            dirs[:] = [d for d in dirs if d != ".git"]
            files = [f for f in files if f != ".git"]
        links = [d for d in dirs if os.path.islink(os.path.join(cur, d))]
        for entry in files + links:
            full = os.path.join(cur, entry)
            found[os.path.relpath(full, root).replace(os.sep, "/")] = full
    return found


def read(full):
    with open(full, "rb") as fh:
        return fh.read()


def same(a, b):
    """True when two tree entries are the same symlink or hold the same bytes."""
    if os.path.islink(a) or os.path.islink(b):
        return os.path.islink(a) and os.path.islink(b) and os.readlink(a) == os.readlink(b)
    return os.path.isfile(a) and os.path.isfile(b) and read(a) == read(b)


def content_of(path, full):
    """A changed file's chunks. Refuses what the change can't carry."""
    if in_git_dir(path):
        raise HarnessError("path_out_of_scope", "the workspace holds a .git path")
    if os.path.islink(full) or not os.path.isfile(full):
        raise HarnessError("path_out_of_scope", f"{name(path)} is a symlink or not a regular file")
    try:
        text = read(full).decode("utf-8")
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:
        raise HarnessError("schema_invalid", f"{name(path)} is not UTF-8 text")
    out = chunks(text)
    if len(out) > MAX_CHUNKS:
        raise HarnessError("schema_invalid", f"{name(path)} is larger than {MAX_CHUNKS} chunks of {CHUNK} characters")
    return out


def derive(base, workspace, deleted=()):
    """`proposed_files` from the difference between the base checkout and the workspace."""
    if not isinstance(deleted, (list, tuple)) or any(not isinstance(p, str) or not PATH_RE.match(p) for p in deleted):
        raise HarnessError("schema_invalid", "/deleted_files must list repo-relative paths")
    before, after = tree(base, skip_git=True), tree(workspace, skip_git=False)
    gone = set(deleted)
    for p in gone:
        if p not in before and p not in after:
            raise HarnessError("path_out_of_scope", "/deleted_files names a path that is not a file in the repo")
    files = []
    for p in sorted(set(before) | set(after)):
        if p in gone or p not in after:
            if p in before:
                files.append({"path": p, "op": "delete", "content": []})
        elif p not in before:
            files.append({"path": p, "op": "add", "content": content_of(p, after[p])})
        elif not same(before[p], after[p]):
            if os.path.islink(before[p]):
                raise HarnessError("path_out_of_scope", f"{name(p)} is a symlink in the repo")
            files.append({"path": p, "op": "modify", "content": content_of(p, after[p])})
    return files


def fill(out, base, workspace):
    """The model's output with `proposed_files` derived from the workspace and `deleted_files` taken out.

    Without a `pr` block nothing is proposed, whatever the workspace holds: a run that asks a question may
    have a draft applied, or edits it gave up on."""
    if "proposed_files" in out:
        raise HarnessError("schema_invalid", "/proposed_files comes from the workspace, never from the output")
    deleted = out.pop("deleted_files", [])
    files = derive(base, workspace, deleted)
    if out.get("pr") is None:
        if files:
            print(f"no change is proposed: {len(files)} file(s) that differ in the workspace are left out")
        files = []
    elif not files:
        raise HarnessError("no_output", "a pr block is set but no file in the workspace changed")
    out["proposed_files"] = files
    return out


def safe_target(repo, path):
    """repo/path, refusing anything that resolves outside repo or through a symlink."""
    root = os.path.realpath(repo)
    parts = path.split("/")
    cur = root
    for part in parts:
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            raise HarnessError("path_out_of_scope", "a proposed path goes through a symlink")
    full = os.path.realpath(os.path.join(root, path))
    if not full.startswith(root + os.sep):
        raise HarnessError("path_out_of_scope", "a proposed path resolves outside the repo")
    return full


def apply_files(repo, files):
    for f in files:
        target = safe_target(repo, f["path"])
        if f["op"] == "rename":
            src = safe_target(repo, f["from"])
            if os.path.isfile(src):
                os.remove(src)
        if f["op"] == "delete":
            if os.path.isfile(target):
                os.remove(target)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="") as fh:
            fh.write("".join(f["content"]))


def prepare(product, out, data=None):
    """Make the workspace; returns what happened to the previous draft: applied, incomplete or none."""
    if os.path.lexists(out):
        raise HarnessError("input_invalid", "the workspace already exists")
    root = os.path.realpath(product)
    shutil.copytree(root, out, symlinks=True,
                    ignore=lambda cur, names: {".git"} & set(names) if os.path.realpath(cur) == root else set())
    draft = ((data or {}).get("untrusted") or {}).get("previous_draft")
    files = (draft or {}).get("files") or []
    if not files:
        return "none"
    if draft.get("truncated") or any(f.get("op") != "delete" and not isinstance(f.get("content"), str)
                                     or f.get("op") == "rename" and not f.get("from") for f in files):
        return "incomplete"
    if any(in_git_dir(p) for f in files for p in (f["path"], f.get("from") or "")):
        raise HarnessError("path_out_of_scope", "the previous draft holds a .git path")
    apply_files(out, files)
    draft["files"] = [{k: f[k] for k in ("path", "op", "from") if f.get(k)} for f in files]
    return "applied"


def cmd_prepare(args):
    data = load_json(args.input, "input_invalid")
    if not isinstance(data.get("developer"), dict):
        raise HarnessError("input_invalid", "the input has no developer section (run dev_bundle.py first)")
    state = prepare(args.product_dir, args.out, data)
    data["developer"]["workspace"] = {"draft": state}
    write_json(args.input, data)
    print(f"workspace ready; previous draft: {state}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--product-dir", required=True, help="a clean checkout of the base; never edited")
    p.add_argument("--input", required=True, help="the bundle, after dev_bundle.py and the PR context")
    p.add_argument("--out", required=True, help="the workspace to create; must not exist")
    args = ap.parse_args()
    cmd_prepare(args)


if __name__ == "__main__":
    run_main(main)
