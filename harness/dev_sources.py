"""The sources a Developer run always gets in its input, so that none depends on the model opening a file (S-DEV-023). No model.

dev_bundle.py puts `sources()` under `developer.sources` of a ticket that is ready, from the checkout it runs on:
  product_core  knowledge/product-core.md
  agents_md     the AGENTS.md files that cover the area's `source`: the root's, and those inside or above it
  acs           the ticket's ACs in full. On a fix, the ACs it names as its target
  requirements  the intent, scope, terms and permissions of those ACs' requirements
  rules         the rules those ACs cite, in full. On a fix, also the rules it names and those they cite
  constraints   on a fix, the ADR constraints it names
  designs       the ADRs and interface versions the ticket names: ID, status and path, to open when a change needs them
A file's text is a list of its lines, because a tool that shows the input by line can cut a long one.

`decisions()` gives the operator decisions the ticket cites, through the ticket review's code. They are comments on the
tracker, so the model can't reach them, and they go under `untrusted`.

Nothing is cut (S-DEV-023): over the input limit the run ends before the model starts. An earlier draft has its own limit
(previous_draft.py), so it doesn't count.
"""
import glob
import json
import os

import review_selection as selection
from build_input import DEFAULT_MAX_BYTES, MAX_BYTES_BY_AGENT
from code_map import matches
from common import HarnessError, current_version
from dev_bundle import AC_RE, CONSTRAINT_RE, IF_RE, RULE_RE, live_acs

PRODUCT_CORE = "knowledge/product-core.md"
REQUIREMENT_FIELDS = ("id", "title", "intent", "scope", "terms", "permissions")
RULE_LEFT_OUT = ("sources", "accepted_by", "accepted")      # who accepted it and where it came from, as in a ticket review
MAX_BYTES = MAX_BYTES_BY_AGENT.get("developer", DEFAULT_MAX_BYTES)


def file_lines(product_dir, path):
    with open(os.path.join(product_dir, path), encoding="utf-8") as fh:
        return {"path": path, "lines": fh.read().splitlines()}


def agents_files(product_dir, source):
    """The AGENTS.md files whose folder holds, or lies in, a part of the area's source."""
    out = []
    for path in sorted(glob.glob(os.path.join(glob.escape(product_dir), "**", "AGENTS.md"), recursive=True)):
        rel = os.path.relpath(path, product_dir).replace(os.sep, "/")
        folder = os.path.dirname(rel)
        if "node_modules" not in rel.split("/") and (not folder or matches(rel, source) or any(g.startswith(folder + "/") for g in source)):
            out.append(rel)
    return out


def rules_named(value):
    return {i for i in selection.named_ids(value) if i.startswith("R-")}


def design_paths(product_dir):
    """{ID: path} of the records under architecture/. An ID is its file's name (S-ARCH-002)."""
    found = glob.glob(os.path.join(glob.escape(product_dir), "architecture", "**", "*.md"), recursive=True)
    return {os.path.basename(p)[:-3]: os.path.relpath(p, product_dir).replace(os.sep, "/") for p in found}


def designs(product_dir, records, text):
    paths, out = design_paths(product_dir), []
    for adr in sorted(i for i in selection.named_ids(text) if i.startswith("ADR-") and "/" not in i and i in records["arch"]):
        out.append({"id": adr, "status": records["arch"][adr].get("status"), "path": paths.get(adr)})
    for ref in sorted(set(IF_RE.findall(text))):
        iid, version = ref.split("@")
        entry = current_version(records["arch"], iid, version)           # a replaced version is read as its replacement
        if entry:
            found = {"id": f"{iid}@{entry['version']}", "status": entry.get("status"), "path": paths.get(iid), "spec": entry.get("spec")}
            out += [] if found in out else [found]
    return out


def sources(product_dir, kind, entry, title, body, readiness):
    """The always-loaded sources of a ready ticket. `readiness` is dev_bundle.readiness()'s result for it."""
    records = selection.load_records(product_dir)
    acs, rules, constraints = list(readiness["acs"]), set(), []
    if kind == "fix":
        acs = sorted({a for a in AC_RE.findall(body) if a in live_acs(records["reqs"].get(a.split("/")[0]) or {})})
        named = {r for r in RULE_RE.findall(body) if r in records["rules"]}
        rules = named | {i for r in named for i in rules_named(records["rules"][r].get("cites") or [])}
        for ref in sorted(set(CONSTRAINT_RE.findall(body))):
            option = selection.chosen(records["arch"].get(ref.split("/")[0]) or {}) or {}
            constraints += [{"id": ref, "statement": c.get("statement")} for c in option.get("constraints") or []
                            if isinstance(c, dict) and c.get("id") == ref]
    reqs = sorted({a.split("/")[0] for a in acs})
    full = [ac for r in reqs for ac in records["reqs"][r].get("acceptance_criteria") or [] if isinstance(ac, dict) and ac.get("id") in acs]
    rules |= rules_named(full)
    core = os.path.isfile(os.path.join(product_dir, PRODUCT_CORE))
    out = {
        "product_core": file_lines(product_dir, PRODUCT_CORE) if core else None,
        "agents_md": [file_lines(product_dir, p) for p in agents_files(product_dir, (entry or {}).get("source") or [])],
        "requirements": [{k: records["reqs"][r][k] for k in REQUIREMENT_FIELDS if records["reqs"][r].get(k)} for r in reqs],
        "acs": full,
        "rules": [{k: v for k, v in records["rules"][i].items() if k not in RULE_LEFT_OUT} for i in sorted(rules) if i in records["rules"]],
        "constraints": constraints,
        "designs": designs(product_dir, records, f"{title}\n{body}"),
    }
    return json.loads(json.dumps(out, default=str))         # YAML reads a date as a date, which JSON can't hold


def decisions(repo, number, text, operators, fetch_issue_comments=None, fetch_comment=None):
    """(the operator decisions the ticket cites on other tickets, the citations that led to none)."""
    from ticket_review import cited_decisions, gh_json
    base = f"repos/{repo}"
    found, missing = cited_decisions(
        repo, number, text, operators,
        fetch_issue_comments or (lambda n: gh_json(f"{base}/issues/{n}/comments?per_page=100", paginate=True)),
        fetch_comment or (lambda cid: gh_json(f"{base}/issues/comments/{cid}")))
    own = f"{repo}#{number} comment "                       # the ticket's own comments are in the input already
    return [d for d in found if not d["ref"].startswith(own)], missing


def check_size(data):
    """The input's size in bytes without the earlier draft; fails over the limit."""
    untrusted = {k: v for k, v in data["untrusted"].items() if k != "previous_draft"}
    size = len((json.dumps({**data, "untrusted": untrusted}, indent=1, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
    if size > MAX_BYTES:
        raise HarnessError("input_too_large", f"{size} bytes > {MAX_BYTES} with the ticket's sources; split the ticket")
    return size
