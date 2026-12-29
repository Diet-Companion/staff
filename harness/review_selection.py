"""Selects what a ticket review compares a build ticket with (S-BA-068, S-GEN-085; S-DEVOPS-068). No model.

Every user of a ticket's review scope runs this one module: the review's input, the size check, the ticket writer's
projection and the Developer's start gate. The gate compares `hashes()` with a review's, so all must select alike.

The scope gates a review. Each item has an ID and the hash of its full text:
  ACs         the ticket's live ACs (dev_bundle.readiness);
  rules       the rules those ACs cite;
  ADRs        every accepted ADR that the ticket names, or that names one of those ACs or their requirements outside
              its rejected options: its chosen option and its exceptions;
  interfaces  those the ticket names, in that version, or whose `cites` names one of the requirements, in the latest
              approved version. The text is the list of all operations, and the linked ones in full.
Context gates nothing: the requirements' intent, scope, terms and permissions, every other accepted ADR's chosen
constraints in the area and in `system`, and the components tied to the ADRs and interfaces in scope.

An operation is linked to an AC when its own spec text, or a definition it reaches (its request and response schemas),
names the AC, when its own text names a rule the AC cites, or when its name is the AC's `target_id`; one the ticket names
counts for no AC. A spec often names its ACs only in a schema's description, so without the definitions an AC whose
operation names no ID would bring no operation and no reply shape. It is linked to the requirement when its text names that
requirement, or an accepted ADR that names the requirement or that the ticket names. Ranges count: REQ-025 to REQ-029.

fit() leaves parts out in S-BA-068's order until the rest fits, and lists them as `not_compared`.
"""
import glob
import hashlib
import json
import os
import re

import yaml

from common import HarnessError, current_version
from dev_bundle import IF_RE, readiness

METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
REQUIREMENT_FIELDS = ("id", "title", "type", "status", "intent", "scope", "terms", "permissions")
OPTION_FIELDS = ("key", "summary", "satisfies", "pros", "cons", "cost", "reversibility", "risks", "constraints")
COMPONENT_FIELDS = ("id", "name", "responsibility", "allowed_dependencies", "data", "code_paths")
ID_RE = re.compile(r"\b(REQ|ADR|R)-(\d{3,})(?:/(AC|C)-(\d{3,}))?\b")
RANGE_RE = re.compile(r"\b(REQ|ADR|R)-(\d{3,}) (?:to|through) (?:\1-)?(\d{3,})\b")
AC_LIST_RE = re.compile(r"\bREQ-(\d{3,})/AC-(\d{3,})((?:(?:, | and |, and | to )(?:REQ-\1/)?AC-\d{3,})+)")
MAX_RANGE = 200
LINE_CHARS = 1000                   # a part of the review's input goes on one line up to this length


def front(path):
    """The front matter of a record, or None. A record that can't be parsed fails the run: a design that silently
    drops out of the scope would let a conflict through."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if not text.startswith("---"):
        return None
    try:
        fm = yaml.safe_load(text.split("\n---", 1)[0][3:])
    except yaml.YAMLError:
        raise HarnessError("input_invalid", f"{os.path.basename(path)} can't be parsed") from None
    return fm if isinstance(fm, dict) else None


def load_records(product_dir):
    """{"reqs", "rules", "arch"}: front matter by ID, as dev_bundle.load_truth reads it, but failing closed."""
    out = {}
    for key, pattern in (("reqs", "requirements/**/REQ-*.md"), ("rules", "knowledge/rules/**/R-*.md"),
                         ("arch", "architecture/**/*.md")):
        records = {}
        for path in sorted(glob.glob(os.path.join(product_dir, pattern), recursive=True)):
            fm = front(path)
            if fm and isinstance(fm.get("id"), str):
                if fm["id"] in records:
                    raise HarnessError("input_invalid", f"{fm['id']} is in two files")
                records[fm["id"]] = fm
        out[key] = records
    return out


def canonical(value):
    """One text per value, whatever the key order or the YAML type of a date."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def ticket_version(title, body):
    """S-GEN-085: the hash of a ticket's title and body."""
    return digest({"title": title or "", "body": body or ""})


def named_ids(value):
    """Every requirement, AC, ADR, constraint and rule ID a value names, ranges and AC lists expanded."""
    text = value if isinstance(value, str) else canonical(value)
    out = set()
    for kind, num, sub, sub_num in ID_RE.findall(text):
        out.add(f"{kind}-{num}")
        if sub:
            out.add(f"{kind}-{num}/{sub}-{sub_num}")
    for kind, first, last in RANGE_RE.findall(text):
        if 0 < int(last) - int(first) <= MAX_RANGE:
            out |= {f"{kind}-{n:0{len(first)}d}" for n in range(int(first), int(last) + 1)}
    for req, first, rest in AC_LIST_RE.findall(text):
        previous = first
        for joiner, num in re.findall(r"(, and |, | and | to )(?:REQ-\d+/)?AC-(\d{3,})", rest):
            span = range(int(previous) + 1, int(num)) if joiner == " to " and int(num) - int(previous) <= MAX_RANGE else ()
            out |= {f"REQ-{req}/AC-{n:03d}" for n in span} | {f"REQ-{req}/AC-{num}"}
            previous = num
    return out


def chosen(adr):
    """The chosen option of an accepted ADR, or None."""
    key = (adr.get("decision") or {}).get("chosen")
    return next((o for o in adr.get("options") or [] if isinstance(o, dict) and o.get("key") == key), None)


def adr_text(adr):
    option = chosen(adr) or {}
    return {"id": adr["id"], "title": adr.get("title"), "area": adr.get("area"),
            "chosen": {k: option[k] for k in OPTION_FIELDS if option.get(k)},
            "exceptions": adr.get("exceptions") or []}


def accepted_adrs(records):
    return {i: a for i, a in records["arch"].items() if i.startswith("ADR-") and a.get("status") == "accepted"}


def adr_names(adr):
    """The IDs an ADR names outside its rejected options."""
    rest = {k: v for k, v in adr.items() if k not in ("id", "options", "revision")}
    return named_ids([rest, chosen(adr) or {}])


# ---- interfaces ---------------------------------------------------------------------------------

def load_spec(product_dir, entry, ref):
    path = entry.get("spec")
    if not isinstance(path, str) or not path.startswith("architecture/") or ".." in path.split("/"):
        raise HarnessError("input_invalid", f"{ref} names no spec file under architecture/")
    try:
        with open(os.path.join(product_dir, path), encoding="utf-8") as fh:
            spec = yaml.safe_load(fh)                                              # JSON is YAML too
    except (OSError, yaml.YAMLError):
        raise HarnessError("input_invalid", f"the spec of {ref} can't be read") from None
    if not isinstance(spec, dict) or not isinstance(spec.get("paths"), dict):
        raise HarnessError("input_invalid", f"the spec of {ref} has no operations")
    return spec


def spec_operations(spec):
    """{name: (listed entry, full operation)} in the spec's order."""
    out = {}
    for path, item in spec["paths"].items():
        for method in METHODS:
            op = item.get(method) if isinstance(item, dict) else None
            if isinstance(op, dict):
                name = op.get("operationId") or f"{method} {path}"
                summary = " ".join(str(op.get("summary") or op.get("description") or "").split())
                first = re.split(r"(?<=[.!?]) (?=[A-Z])", summary, maxsplit=1)[0]
                full = dict(op, parameters=(item.get("parameters") or []) + (op.get("parameters") or []))
                out[name] = ({"name": name, "path": f"{method.upper()} {path}", "summary": first}, full)
    return out


def reached(spec, values):
    """{reference: definition} of every local definition the values reach."""
    out, todo = {}, list(values)
    while todo:
        node = todo.pop()
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/") and ref not in out:
                target = spec
                for part in ref[2:].split("/"):
                    target = target.get(part.replace("~1", "/").replace("~0", "~")) if isinstance(target, dict) else None
                out[ref] = target
                todo.append(target)
            todo.extend(node.values())
        elif isinstance(node, list):
            todo.extend(node)
    return {k: out[k] for k in sorted(out)}


def latest_approved(record):
    entries = [v for v in record.get("versions") or [] if isinstance(v, dict) and v.get("status") == "approved"
               and re.fullmatch(r"\d+\.\d+\.\d+", str(v.get("version")))]
    return max(entries, key=lambda v: tuple(map(int, v["version"].split("."))), default=None)


def scope_versions(records, text, reqs):
    """{interface ID: version entry} in the review's scope."""
    out = {}
    for ref in sorted(set(IF_RE.findall(text)), key=lambda r: (r.split("@")[0], tuple(map(int, r.split("@")[1].split("."))))):
        iid, version = ref.split("@")
        entry = current_version(records["arch"], iid, version)
        if entry and entry.get("status") in ("approved", "deprecated"):
            out[iid] = entry                                             # the highest one, when a ticket names several
    for iid, record in records["arch"].items():
        if iid.startswith("IF-") and iid not in out and named_ids(record.get("cites") or []) & reqs:
            entry = latest_approved(record)
            if entry:
                out[iid] = entry
    return out


def interface_item(product_dir, iid, entry, ticket, acs, reqs, adrs):
    """One interface version: all its operations as a list, and the linked ones with how they are linked."""
    ref = f"{iid}@{entry['version']}"
    spec = load_spec(product_dir, entry, ref)
    ops, linked = spec_operations(spec), {}
    words = set(re.findall(r"[A-Za-z][A-Za-z0-9_]*", ticket))
    for name, (_, full) in ops.items():
        names = named_ids(full)
        # The definitions count for AC IDs only: a shared schema that names a requirement or a rule would link most operations.
        via = names | named_ids(list(reached(spec, [full]).values()))
        by_ac = sorted(a["id"] for a in acs if a["id"] in via or names & a["rules"] or a["target_id"] == name)
        if by_ac or name in words:
            linked[name] = {"link": "ac", "acs": by_ac}
        elif names & reqs or names & adrs:
            linked[name] = {"link": "requirement", "acs": []}
    full = {n: ops[n][1] for n in linked}
    text = {"operations": [listed for listed, _ in ops.values()], "linked": full, "definitions": reached(spec, full.values())}
    return {"id": ref, "text": text, "links": linked, "hash": digest(text)}, spec


# ---- the selection ------------------------------------------------------------------------------

def item(key, text):
    return {"id": key, "text": text, "hash": digest(text)}


def select(product_dir, area, title, body, records=None):
    """The scope and the context of a ticket's review, with nothing left out. `title` and `body` are the ticket's."""
    records = records or load_records(product_dir)
    ticket = f"{title}\n{body}"
    ac_ids = readiness(records, "implement", body, True)[1]["acs"]
    if not ac_ids:
        raise HarnessError("nothing_to_review", "the ticket links no live AC")
    reqs = sorted({a.split("/")[0] for a in ac_ids})
    acs = []
    for req in reqs:
        for ac in records["reqs"][req].get("acceptance_criteria") or []:
            if isinstance(ac, dict) and ac.get("id") in ac_ids:
                acs.append({"id": ac["id"], "ac": ac, "target_id": (ac.get("key") or {}).get("target_id"),
                            "rules": {i for i in named_ids(ac) if i.startswith("R-")}})
    rule_ids = sorted(i for i in set().union(*(a["rules"] for a in acs)) if i in records["rules"])
    accepted, named = accepted_adrs(records), named_ids(ticket)
    citing = {i for i, a in accepted.items() if adr_names(a) & (set(reqs) | set(ac_ids))}
    in_scope = sorted(citing | (named & set(accepted)))
    interfaces, specs = [], {}
    for iid, entry in sorted(scope_versions(records, ticket, set(reqs)).items()):
        found, specs[iid] = interface_item(product_dir, iid, entry, ticket, acs, set(reqs), set(in_scope))
        interfaces.append(found)
    areas = {area, "system"}
    constraints = [{"id": c["id"], "statement": c.get("statement")}
                   for i, a in sorted(accepted.items()) if i not in in_scope and a.get("area") in areas
                   for c in (chosen(a) or {}).get("constraints") or [] if isinstance(c, dict) and c.get("id")]
    tied = {c for i in in_scope for c in re.findall(r"\bCMP-\d{3,}\b", canonical(adr_text(accepted[i])))}
    tied |= {c for i in specs for c in [records["arch"][i].get("owner"), *(records["arch"][i].get("consumers") or [])]}
    return {
        "scope": {
            "acs": [item(a["id"], a["ac"]) for a in acs],
            "rules": [item(i, {k: v for k, v in records["rules"][i].items() if k not in ("sources", "accepted_by", "accepted")})
                      for i in rule_ids],
            "adrs": [item(i, adr_text(accepted[i])) for i in in_scope],
            "interfaces": interfaces,
        },
        "context": {
            "requirements": [{k: records["reqs"][r][k] for k in REQUIREMENT_FIELDS if records["reqs"][r].get(k)} for r in reqs],
            "constraints": constraints,
            "components": [{k: records["arch"][c][k] for k in COMPONENT_FIELDS if records["arch"][c].get(k)}
                           for c in sorted(i for i in tied if i in records["arch"])],
        },
        "not_compared": [],
        "specs": specs,
    }


def hashes(selection):
    """{item ID: hash} of the scope, which a review must cover at the same hashes to count (S-GEN-085)."""
    return {i["id"]: i["hash"] for group in selection["scope"].values() for i in group}


def layout(value, before=""):
    """JSON as the reviewer and the ticket writer read it: a part that fits in LINE_CHARS takes one line, a longer one opens up, with no
    indents. It holds what an indented file holds, in fewer bytes: every space and line number the model reads costs."""
    line = before + json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    if len(line) <= LINE_CHARS or not isinstance(value, (dict, list)) or not value:
        return line
    if isinstance(value, dict):
        # json.dumps names a key that isn't a string its own way, such as an ID read from YAML as a number.
        parts = [layout(v, json.dumps({k: 0}, ensure_ascii=False)[1:-2].rstrip()) for k, v in value.items()]
        return before + "{\n" + ",\n".join(parts) + "\n}"
    return before + "[\n" + ",\n".join(layout(v) for v in value) + "\n]"


def size(selection):
    return len(layout({k: v for k, v in selection.items() if k != "specs"}).encode("utf-8"))


def fit(selection, max_bytes, plan_block=None):
    """The selection as input, at most max_bytes (the ticket and its comments are the caller's). Hashes stay those of
    the full text. A ticket review keeps its scope whole, so only requirement-linked operations go, after the components
    and before the constraints of ADRs out of scope (S-BA-068, steps 1, 2 and 5)."""
    out = {"scope": {k: list(v) for k, v in selection["scope"].items()}, "context": dict(selection["context"]), "not_compared": []}
    if plan_block is not None:
        out["context"]["plan_block"] = plan_block

    def drop_context():
        gone = [c["id"] for c in out["context"]["components"]] + (["plan_block"] if "plan_block" in out["context"] else [])
        out["context"]["components"] = []
        out["context"].pop("plan_block", None)
        out["not_compared"] += gone

    def drop_requirement_linked():
        for n, i in enumerate(out["scope"]["interfaces"]):
            gone = [name for name, link in i["links"].items() if link["link"] == "requirement"]
            if not gone:
                continue
            kept = {k: v for k, v in i["text"]["linked"].items() if k not in gone}
            text = {"operations": i["text"]["operations"], "linked": kept,
                    "definitions": reached(selection["specs"][i["id"].split("@")[0]], kept.values())}
            out["scope"]["interfaces"][n] = dict(i, text=text)
            out["not_compared"] += [f"{i['id']}#{name}" for name in gone]

    for step in (drop_context, drop_requirement_linked):
        if size(out) > max_bytes:
            step()
    while size(out) > max_bytes and out["context"]["constraints"]:
        lowest = out["context"]["constraints"][0]["id"].split("/")[0]
        rest = [c for c in out["context"]["constraints"] if c["id"].split("/")[0] != lowest]
        out["not_compared"] += [c["id"] for c in out["context"]["constraints"] if c not in rest]
        out["context"]["constraints"] = rest
    if size(out) > max_bytes:
        raise HarnessError("input_too_large", f"the part that is never left out takes {size(out)} bytes > {max_bytes}")
    return out
