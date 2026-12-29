"""Validate an agent's read-stage output (S-SEC-002, S-SEC-003).

Reads the `claude -p --output-format json` envelope, checks the run's cost and
status, extracts the structured result, validates it against the full
analyst-output schema, and runs the checks JSON Schema can't express. Writes the
validated JSON only when everything passes, and always writes a result file for
the run record. Messages name JSON paths and check names, never model text.

`--agent analyst` (the default) checks Analyst output. `--agent reviewer` checks the
shared reviewer's output against what the harness chose: the artifact type, the
target and the reviewed commit must match the input (S-BA-017 item 5).
"""
import argparse
import glob
import json
import os
import re
from collections import Counter

import yaml
from jsonschema import Draft202012Validator

from code_map import FLAGGED, classify, forbidden
from common import TOKEN_FIELDS, HarnessError, current_version, load_json, run_main, write_json
from contract import load_areas
from dev_bundle import live_acs, load_truth
from key_check import check_keys, glossary_terms
from ready_gate import COMMENT_REF, INT_REF, ISSUE_REF, LOCAL_REF, REQ_REF, RULE_REF
from spec_change import apply_spec_changes
from test_map import is_test_file, writable
from workspace import fill

SUBTYPE_REASONS = {"error_max_turns": "max_turns", "error_max_budget_usd": "budget_exceeded"}


def token_counts(env):
    """The run's token counts, from the CLI's own totals per model (`modelUsage`), which its cost is computed from. All
    None unless every model's four counts are whole numbers: a part of the total would pass for all of it."""
    keys = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
    models = env.get("modelUsage")
    rows = [[m.get(k) for k in keys] if isinstance(m, dict) else [None] for m in models.values()] \
        if isinstance(models, dict) else []
    if not rows or not all(type(v) is int and v >= 0 for row in rows for v in row):
        return dict.fromkeys(TOKEN_FIELDS)
    uncached, out, read, write = (sum(col) for col in zip(*rows))
    return dict(zip(TOKEN_FIELDS, (uncached + read + write, out, read, write)))


def metrics(env):
    return {
        "cost_usd": env.get("total_cost_usd"),
        **token_counts(env),
        "num_turns": env.get("num_turns"),
        "duration_ms": env.get("duration_ms"),
        "subtype": env.get("subtype") if re.fullmatch(r"[a-z_]{1,64}", str(env.get("subtype"))) else None,
        "is_error": env.get("is_error"),
    }


def turn_limit(env):
    """{num_turns, max_turns} when the run used every turn MAX_TURNS allows, else None. Such a run can end with an
    output that was cut short: fewer files than its summary describes. It is a warning, never a failure."""
    turns, limit = env.get("num_turns"), os.environ.get("MAX_TURNS", "")
    if not isinstance(turns, int) or isinstance(turns, bool) or not limit.isdigit() or int(limit) < 1:
        return None
    return {"num_turns": turns, "max_turns": int(limit)} if turns >= int(limit) else None


# The CLI's message when a subscription's usage window is spent ("You've hit your 5-hour limit ..."). Only
# matched on a run that cost nothing, so model text never reaches it.
USAGE_LIMIT_RE = re.compile(r"\b(hit your [\w -]{0,30}limit|usage limit)\b", re.I)


def check_run(env, max_usd):
    if not isinstance(env, dict) or env.get("type") != "result":
        raise HarnessError("envelope_invalid", "not a claude -p result envelope")
    cost = env.get("total_cost_usd")
    if not isinstance(cost, (int, float)) or isinstance(cost, bool):
        raise HarnessError("cost_unknown", "total_cost_usd missing")
    if cost > max_usd:
        raise HarnessError("cost_cap", f"cost {cost:.4f} USD > cap {max_usd} USD (S-BA-038)")
    subtype = metrics(env)["subtype"]
    if subtype in SUBTYPE_REASONS:
        raise HarnessError(SUBTYPE_REASONS[subtype], f"run ended with {subtype}")
    if env.get("is_error") and not cost and USAGE_LIMIT_RE.search(str(env.get("result", ""))):
        # The account ran out of usage before the model did any work: no agent output to judge.
        raise HarnessError("usage_limit", "the account's usage limit was reached before the model ran")
    if env.get("is_error") or subtype != "success":
        raise HarnessError("model_error", f"run ended with is_error={env.get('is_error')}, subtype={subtype}")


def extract(env):
    """The structured output (--json-schema), else the result text as one JSON object."""
    if isinstance(env.get("structured_output"), dict):
        return env["structured_output"]
    text = env.get("result")
    if not isinstance(text, str) or not text.strip():
        raise HarnessError("no_output", "envelope has no structured_output or result")
    try:
        out = json.loads(text.strip())
    except ValueError:
        raise HarnessError("output_not_json", "result is not one JSON object") from None
    if not isinstance(out, dict):
        raise HarnessError("output_not_json", "result is not a JSON object")
    return out


def check_schema(out, schema):
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    errors = sorted(validator.iter_errors(out), key=lambda e: list(map(str, e.absolute_path)))
    if errors:
        where = "; ".join(f"/{'/'.join(map(str, e.absolute_path))} ({e.validator})" for e in errors[:20])
        raise HarnessError("schema_invalid", f"{len(errors)} error(s): {where}")


def dupes(values):
    return sorted(v for v, n in Counter(values).items() if n > 1)


# Source refs the ready gate resolves (ready_gate.Gate.resolve, S-BA-012): ID and tracker forms, or a
# file under the two folders the gate's checkout holds. Anything else fails gate item 1 later.
SOURCE_REF_FORMS = (COMMENT_REF, ISSUE_REF, INT_REF, REQ_REF, RULE_REF, LOCAL_REF)
SOURCE_REF_DIRS = ("requirements/", "knowledge/")


def requirement_refs(r):
    """(JSON pointer suffix, ref) for every source ref of a requirement, as the ready gate reads them."""
    for k, ref in enumerate(r["intent"].get("cites", [])):
        yield f"intent/cites/{k}", ref
    for side in ("in", "out"):
        for j, item in enumerate(r["scope"].get(side, [])):
            for k, ref in enumerate(item.get("cites", [])):
                yield f"scope/{side}/{j}/cites/{k}", ref
    for j, ac in enumerate(r["acceptance_criteria"]):
        for k, ref in enumerate(ac["cites"]):
            yield f"acceptance_criteria/{j}/cites/{k}", ref
    for k, ref in enumerate(r["sources"]):
        yield f"sources/{k}", ref
    for k, rev in enumerate(r.get("revision") or []):
        yield f"revision/{k}/source_ref", rev["source_ref"]


def check_source_refs(reqs, product_dir=None):
    """Every source ref has a form the ready gate resolves, so a committed draft can pass it.

    A design ID (ADR-n, IF-n, CMP-n) is not one: design cites requirements, not the reverse
    (S-BA-020). A file path must be under requirements/ or knowledge/ and, given the product
    checkout, exist there. Whether an ID exists is left to the gate."""
    for i, r in enumerate(reqs):
        for where, ref in requirement_refs(r):
            ref = str(ref)
            if any(form.match(ref) for form in SOURCE_REF_FORMS):
                continue
            if ref.startswith(SOURCE_REF_DIRS) and ".." not in ref.split("/") and (
                    product_dir is None or os.path.isfile(os.path.join(product_dir, ref))):
                continue
            raise HarnessError("unknown_reference", f"/requirements/{i}/{where} {ref!r} is not a source ref the "
                               "ready gate resolves (S-BA-012, S-BA-020)")


def check_harness(out, areas, stage, truth=None, product_dir=None):
    """Checks JSON Schema can't express. Raises on the first failing check."""
    reqs, questions = out["requirements"], out["questions"]

    # Area keys come from the product's .staff/areas.yml (S-GEN-060).
    for path, area in [("/intake/area", out["intake"]["area"])] + [
            (f"/requirements/{i}/area", r["area"]) for i, r in enumerate(reqs)]:
        if area not in areas:
            raise HarnessError("unknown_area", f"{path} is not in .staff/areas.yml")

    # Unique IDs (S-BA-005).
    id_sets = {
        "requirements": [r["id"] for r in reqs],
        "acceptance criteria": [ac["id"] for r in reqs for ac in r["acceptance_criteria"]],
        "questions": [q["id"] for q in questions],
        "assumptions": [a["id"] for a in out["assumptions"]],
        "interview topics": [t["topic_id"] for t in (out.get("interview_guide") or {}).get("topics", [])],
        "test conditions": [t["id"] for t in out.get("test_conditions", [])],
    }
    for i, r in enumerate(reqs):
        id_sets[f"requirements/{i} questions"] = [q["id"] for q in r["questions"]]
        id_sets[f"requirements/{i} assumptions"] = [a["id"] for a in r["assumptions"]]
    for i, q in enumerate(questions):
        id_sets[f"questions/{i} options"] = [o["id"] for o in q["options"]]
    for name, ids in id_sets.items():
        if dupes(ids):
            raise HarnessError("duplicate_id", f"duplicate IDs in {name}: {', '.join(dupes(ids))}")

    # An AC belongs to its requirement: REQ-n/AC-m sits under REQ-n.
    for i, r in enumerate(reqs):
        for j, ac in enumerate(r["acceptance_criteria"]):
            if ac["id"].split("/")[0] != r["id"]:
                raise HarnessError("ac_id_mismatch", f"/requirements/{i}/acceptance_criteria/{j}/id")

    # Every story's parent is the run's epic (S-BA-006, S-BA-049).
    epics = [r["id"] for r in reqs if r["type"] == "epic"]
    stories = [(i, r) for i, r in enumerate(reqs) if r["type"] == "story"]
    if len(epics) > 1:
        raise HarnessError("multiple_epics", f"{len(epics)} epics in one run")
    parents = {r.get("parent") for _, r in stories}
    if epics:
        for i, r in stories:
            if r.get("parent") != epics[0]:
                raise HarnessError("parent_mismatch", f"/requirements/{i}/parent is not the run's epic {epics[0]}")
    elif len(parents) > 1:
        raise HarnessError("parent_mismatch", "stories in one run name different parent epics")

    # Blocking questions first, then priority 1..n in batch order (S-BA-014).
    seen_non_blocking = False
    for i, q in enumerate(questions):
        if q["blocking"] and seen_non_blocking:
            raise HarnessError("blocking_order", f"/questions/{i} is blocking but follows a non-blocking question")
        seen_non_blocking = seen_non_blocking or not q["blocking"]
        if q["priority"] != i + 1:
            raise HarnessError("blocking_order", f"/questions/{i}/priority is not {i + 1}")
        if q["recommended"] not in {o["id"] for o in q["options"]}:
            raise HarnessError("recommended_not_option", f"/questions/{i}/recommended")

    # Source refs the ready gate can resolve (S-BA-012, S-BA-020).
    check_source_refs(reqs, product_dir)

    # A requirement already on main keeps its revision history.
    for i, r in enumerate(reqs):
        check_revision_append_only(r, (truth or {}).get(r.get("id"), {}), f"/requirements/{i}")

    # Stage 1 is advisory: drafts only, no ready gate (S-BA-009, S-BA-042, S-GEN-052).
    if stage == 1:
        if out.get("ready_gate"):
            raise HarnessError("stage_violation", "/ready_gate is true at stage 1")
        for i, r in enumerate(reqs):
            if r["status"] != "draft":
                raise HarnessError("stage_violation", f"/requirements/{i}/status is not draft at stage 1")


SEVERITY_RANK = {"blocker": 0, "major": 1, "minor": 2}


# Stage-1 statuses for new drafts (S-ARCH-011): never moved forward by an agent. The one exception is an
# ADR decided by a cited operator answer, whose status follows decision.outcome (checked below).
ARCH_DRAFT_STATUS = {"adr": "proposed", "component": "proposed", "qas": "draft"}
# Human-owned fields (S-ARCH-020) that may be non-null only when answers_applied cites an operator comment.
ARCH_OWNER_FIELDS = {
    "adr": ["decision"],
    "component": ["provenance_confirmed_by"],
    "interface": ["compatibility_policy"],
    "qas": ["gap_accepted_by"],
}


def _applied(out, target, field):
    return any(a["target"] == target and a["field"].split(".")[0].split("[")[0] == field
               for a in out["answers_applied"])


def architecture_truth(product_dir):
    """ID -> front matter of each architecture file on the product's default branch (S-ARCH-004)."""
    return front_matter_truth(product_dir, os.path.join("architecture", "**", "*.md"))


def requirements_truth(product_dir):
    """ID -> front matter of each requirement on the product's default branch."""
    return front_matter_truth(product_dir, os.path.join("requirements", "**", "REQ-*.md"))


def front_matter_truth(product_dir, pattern):
    truth = {}
    for path in sorted(glob.glob(os.path.join(product_dir, pattern), recursive=True)):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if not text.startswith("---"):
            continue
        try:
            fm = yaml.safe_load(text.split("---", 2)[1])
        except yaml.YAMLError:
            continue
        if isinstance(fm, dict) and isinstance(fm.get("id"), str):
            truth[fm["id"]] = fm
    return truth


def _canonical(entries):
    return json.dumps(entries, sort_keys=True, default=str)


def check_revision_append_only(new, cur, where):
    """An element already on main keeps its revision history: the entries on main come back unchanged and
    in order, and new entries are only appended. The history is the record of who decided what, and when."""
    old = cur.get("revision") if isinstance(cur, dict) else None
    if not isinstance(old, list) or not old:
        return
    entries = new.get("revision")
    if not isinstance(entries, list) or len(entries) < len(old) or \
            _canonical(entries[:len(old)]) != _canonical(old):
        raise HarnessError("revision_rewritten", f"{where}/revision changes or drops entries that are on main")


def check_assumption_ids(out, truth):
    """Assumption IDs are one namespace across architecture/** (S-ARCH-005). An ID already on main keeps
    the key it has there (an older clash on main stays carried as it is); a new ID names one assumption."""
    on_main = {}
    for fm in truth.values():
        for a in fm.get("assumptions") or []:
            if isinstance(a, dict) and a.get("id"):
                on_main.setdefault(a["id"], {})[_canonical(a.get("key"))] = fm.get("id")
    found = [(f"/assumptions/{i}", a) for i, a in enumerate(out["assumptions"])]
    for i, art in enumerate(out["artifacts"]):
        found += [(f"/artifacts/{i}/assumptions/{j}", a) for j, a in enumerate(art.get("assumptions") or [])]
    new = {}
    for where, a in found:
        key = _canonical(a["key"])
        if a["id"] in on_main:
            if key not in on_main[a["id"]]:
                first = sorted(on_main[a["id"]].values())[0]
                raise HarnessError("assumption_id_used", f"{where}/id is already used by {first} on main for "
                                   "another assumption; number a new one after the highest ID in architecture/**")
        elif new.setdefault(a["id"], (key, where))[0] != key:
            raise HarnessError("assumption_id_used", f"{where}/id is used by {new[a['id']][1]} for another assumption")


# The statuses each type's schema allows: main's value is copied only when it is one of them.
ARCH_STATUSES = {"adr": {"proposed", "accepted", "rejected", "superseded", "deprecated"},
                 "component": {"proposed", "active", "deprecated", "retired"},
                 "qas": {"draft", "accepted", "retired"}}
ARCH_VERSION_STATUSES = {"draft", "approved", "deprecated", "replaced", "retired"}


def _plain(value):
    """Front matter as JSON values: YAML reads a date as a date object, the output carries its ISO text."""
    return json.loads(json.dumps(value, default=str))


def check_analyst_keys(out, truth, glossary):
    """The key check (S-BA-064) on an Analyst output, run with --key-v2 once the product's Analyst writes v2.

    The requirements on main are the base; the output's requirements replace theirs at the head. The run's
    own questions and assumptions are all new. A blocking finding refuses the output with key_invalid
    (code list ba.key_invalid); key.entity_pending only passes. The detail names codes and IDs, never the
    model's entity text. Returns the findings."""
    head = dict(truth or {})
    head.update({r["id"]: r for r in out["requirements"]})
    head[" run"] = {"questions": out.get("questions") or [], "assumptions": out.get("assumptions") or []}
    seen, findings = set(), []
    for f in check_keys(truth or {}, head, glossary):  # a requirement's question is also the run's
        if (f["code"], f["id"]) not in seen:
            seen.add((f["code"], f["id"]))
            findings.append(f)
    failing = [f for f in findings if f["blocking"]]
    if failing:
        raise HarnessError("key_invalid", "; ".join(f"{f['code']} at {f['id']}" for f in failing[:10])
                           + (f"; and {len(failing) - 10} more" if len(failing) > 10 else ""))
    return findings


def product_glossary(product_dir):
    """The product-core glossary terms (S-BA-064), or none when the product has no product core."""
    path = os.path.join(product_dir or "", "knowledge", "product-core.md")
    if not product_dir or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return glossary_terms(fh.read())


def normalise_analyst(out, truth, stage=1):
    """Sets each requirement's status and revision bookkeeping from main, in place, before check_harness.

    The Architect's rule (operator decision 2026-12-04), applied to the Analyst: the harness does this
    bookkeeping, so the model can't get it wrong.
    - Status (stage 1): every requirement is `draft`. A change to one that is ready on main goes back
      through the human ready gate (S-BA-009), so this only ever lowers a status.
    - Revision: a requirement whose file on main has revision entries gets those entries verbatim and in
      main's order, then the agent's new entries (those not equal to any entry on main) in its order.
    Returns how many fields it changed: {status: n, revision: n}."""
    counts = {"status": 0, "revision": 0}
    for r in out.get("requirements") or []:
        if stage == 1 and r.get("status") != "draft":
            r["status"] = "draft"
            counts["status"] += 1
        cur = (truth or {}).get(r.get("id"))
        old = cur.get("revision") if isinstance(cur, dict) else None
        if isinstance(old, list) and old:
            old = _plain(old)
            on_main = {_canonical(e) for e in old}
            new = [e for e in r.get("revision") or [] if _canonical(e) not in on_main]
            revision = old + new
            if _canonical(revision) != _canonical(r.get("revision")):
                r["revision"] = revision
                counts["revision"] += 1
    return counts


def normalise_architect(out, truth, stage=1):
    """Sets each artifact's status and revision bookkeeping from main, in place, before check_architect.

    Operator decision 2026-12-04: the harness does step 10's bookkeeping, so the model can't get it wrong.
    - Status (stage 1): an ID with a file on main gets main's status, else the stage-1 draft status. An
      ADR with no file and a decision keeps its status: check_architect holds it to decision.outcome and
      the decision to a cited operator answer. Each interface version: main's status, else draft. A version
      replaced on main keeps its `replacement` too (S-ARCH-062).
    - Revision: an ID whose file on main has revision entries gets those entries verbatim, then the
      agent's last new entry: the last one not equal to any entry on main. With none, main's entries only.
    It only ever copies main's value or lowers to the stage-1 status, never another value, so it can't
    set anything a human owns. Returns how many fields it changed: {status: n, revision: n}."""
    counts = {"status": 0, "revision": 0}

    def set_status(node, value):
        if node.get("status") != value:
            node["status"] = value
            counts["status"] += 1

    for a in out["artifacts"]:
        cur = truth.get(a["id"])
        cur = cur if isinstance(cur, dict) else {}
        if stage == 1 and a["type"] in ARCH_DRAFT_STATUS:
            if cur:
                if cur.get("status") in ARCH_STATUSES[a["type"]]:
                    set_status(a, cur["status"])
            elif not (a["type"] == "adr" and a.get("decision")):
                set_status(a, ARCH_DRAFT_STATUS[a["type"]])
        if stage == 1 and a["type"] == "interface":
            main_versions = {v.get("version"): v for v in cur.get("versions") or [] if isinstance(v, dict)}
            for v in a["versions"]:
                kept = main_versions.get(v["version"], {"status": "draft"})
                if kept.get("status") in ARCH_VERSION_STATUSES:
                    set_status(v, kept["status"])
                if kept.get("status") == "replaced" and v.get("replacement") != kept.get("replacement"):
                    v["replacement"] = kept.get("replacement")
                    counts["status"] += 1
        old = cur.get("revision")
        if isinstance(old, list) and old:
            old = _plain(old)
            on_main = {_canonical(e) for e in old}
            new = [e for e in a.get("revision") or [] if _canonical(e) not in on_main]
            revision = old + new[-1:]
            if _canonical(revision) != _canonical(a.get("revision")):
                a["revision"] = revision
                counts["revision"] += 1
    return counts


SHAPE_ID = re.compile(r"[A-Z]{2,6}-\d{1,5}")
SHAPE_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
SHAPE_WORD = re.compile(r"[a-z_]{1,20}")


def _shape_id(value):
    return value if isinstance(value, str) and SHAPE_ID.fullmatch(value) else "<other>"


def _shape_version(value):
    return value if isinstance(value, str) and SHAPE_VERSION.fullmatch(value) else "<other>"


def interface_shape(arts):
    """What an output drafted, IDs, versions and statuses only, for a refusal message: the model's text never reaches
    a log (S-SEC-003). Anything that isn't an ID, a version or a status word reads as <other>."""
    drafted = [f"{_shape_id(a.get('id'))}@{_shape_version(v.get('version'))}:"
               f"{v.get('status') if isinstance(v.get('status'), str) and SHAPE_WORD.fullmatch(v.get('status')) else '<other>'}"
               for a in arts if a.get("type") == "interface" for v in a.get("versions") or [] if isinstance(v, dict)]
    types = Counter(a.get("type") if isinstance(a.get("type"), str) and SHAPE_WORD.fullmatch(a.get("type")) else "<other>"
                    for a in arts)
    return (f"interface versions drafted: {', '.join(drafted) or 'none'}; "
            f"artifacts by type: {', '.join(f'{t} {n}' for t, n in sorted(types.items())) or 'none'}")


def check_architect(out, expect, stage=1, truth=None):
    """Architect checks JSON Schema can't express (S-ARCH-037). Raises on the first failing check.

    truth maps the IDs already on main to their front matter. An element there keeps its status, and a
    human-owned field equal to main's value is not newly set, so a redraft can carry accepted elements."""
    truth = truth or {}
    run, areas = expect["run"], expect["product"]["areas"]
    if out["trigger"]["kind"] != run["trigger"] or out["trigger"]["ref"] != run["intake_ref"]:
        raise HarnessError("trigger_mismatch", "/trigger is not the run's trigger kind and ref")
    if out["trigger"]["area"] not in areas:
        raise HarnessError("unknown_area", "/trigger/area is not in .staff/areas.yml")
    arts = out["artifacts"]
    for i, a in enumerate(arts):
        if a["area"] not in areas:
            raise HarnessError("unknown_area", f"/artifacts/{i}/area is not in .staff/areas.yml")

    # Unique IDs, and constraints numbered under their own ADR (S-ARCH-005).
    ids = {"artifacts": [a["id"] for a in arts], "questions": [q["id"] for q in out["questions"]],
           "assumptions": [a["id"] for a in out["assumptions"]]}
    adrs = {a["id"]: a for a in arts if a["type"] == "adr"}
    for aid, adr in adrs.items():
        ids[f"{aid} options"] = [o["key"] for o in adr["options"]]
        ids[f"{aid} constraints"] = [c["id"] for o in adr["options"] for c in o["constraints"]]
        for o in adr["options"]:
            for c in o["constraints"]:
                if not c["id"].startswith(aid + "/"):
                    raise HarnessError("constraint_id_mismatch", f"{aid} option {o['key']} has a constraint of another ADR")
        if adr["recommended"]["option"] not in ids[f"{aid} options"]:
            raise HarnessError("option_mismatch", f"{aid} recommends an option it doesn't have")
    for name, values in ids.items():
        if dupes(values):
            raise HarnessError("duplicate_id", f"duplicate IDs in {name}")
    check_assumption_ids(out, truth)

    # Stage 1: drafts only, and no human-owned field without a cited operator answer (S-ARCH-011, -020).
    operator_refs = {c["ref"] for c in expect["untrusted"]["comments"] if c["author_kind"] == "operator"}
    # An answer line resolved by base code (build_input.py `answers`): the letter the operator wrote, as an option key.
    picked = {(x["adr"], x["comment"]): x["option"] for x in (expect.get("answers") or {}).get("lines") or []
              if x.get("adr")}
    for i, a in enumerate(out["answers_applied"]):
        if a["comment_ref"] not in operator_refs:
            raise HarnessError("owner_field_set", f"/answers_applied/{i} does not cite an operator comment of this ticket")
    for i, a in enumerate(arts):
        cur = truth.get(a["id"], {})
        check_revision_append_only(a, cur, f"/artifacts/{i}")
        decision = a.get("decision") if a["type"] == "adr" else None
        if stage == 1 and cur and "status" in a:
            # Already on main: the agent never moves its status (S-ARCH-011).
            if a["status"] != cur.get("status"):
                raise HarnessError("stage_violation", f"/artifacts/{i}/status is not its status on main")
        elif stage == 1 and decision:
            # An answered ADR: its status follows decision.outcome, so the file the human commits passes the
            # lifecycle check, which fails an ADR merged as proposed (S-ARCH-011, -019 item 2).
            if a["status"] != decision["outcome"]:
                raise HarnessError("stage_violation", f"/artifacts/{i}/status is not its decision.outcome")
            if decision["decided_by"] not in operator_refs:
                raise HarnessError("owner_field_set", f"/artifacts/{i}/decision/decided_by is not an operator comment of this ticket")
            if decision["outcome"] == "accepted" and decision["chosen"] not in ids[f"{a['id']} options"]:
                raise HarnessError("option_mismatch", f"/artifacts/{i}/decision/chosen is not one of its options")
            want = picked.get((a["id"], decision["decided_by"]))
            if decision["outcome"] == "accepted" and want is not None and decision["chosen"] != want:
                raise HarnessError("option_mismatch",
                                   f"/artifacts/{i}/decision/chosen is not the option the operator's answer line picked")
        elif stage == 1 and a["type"] in ARCH_DRAFT_STATUS and a["status"] != ARCH_DRAFT_STATUS[a["type"]]:
            # Type and status are schema enums, so the detail stays harness text for blind eval logs.
            raise HarnessError("stage_violation", f"/artifacts/{i} ({a['type']}) has status {a['status']}, not "
                               f"{ARCH_DRAFT_STATUS[a['type']]} at stage 1; its ID has no file on main")
        if stage == 1 and a["type"] == "interface":
            # New versions are drafts; a version on main keeps its status there.
            kept = {v.get("version"): v.get("status") for v in cur.get("versions") or [] if isinstance(v, dict)}
            for v in a["versions"]:
                if v["status"] != kept.get(v["version"], "draft"):
                    raise HarnessError("stage_violation",
                                       f"/artifacts/{i} version {v['version']} is neither draft nor its status on main")
        for field in ARCH_OWNER_FIELDS.get(a["type"], []):
            if a.get(field) is not None and a.get(field) != cur.get(field) and not _applied(out, a["id"], field):
                raise HarnessError("owner_field_set", f"/artifacts/{i}/{field} is set without an operator answer")
        kept_gaps = {(t.get("item"), t.get("gap_accepted_by")) for t in cur.get("testability") or [] if isinstance(t, dict)}
        for item in a.get("testability", []):
            if item.get("gap_accepted_by") is not None and (item.get("item"), item["gap_accepted_by"]) not in kept_gaps \
                    and not _applied(out, a["id"], "testability"):
                raise HarnessError("owner_field_set", f"/artifacts/{i} accepts a testability gap without an operator answer")

    # Questions: blocking first, 1..n, a real recommended option; an ADR question offers that ADR's options.
    seen_non_blocking = False
    for i, q in enumerate(out["questions"]):
        if q["blocking"] and seen_non_blocking:
            raise HarnessError("blocking_order", f"/questions/{i} is blocking but follows a non-blocking question")
        seen_non_blocking = seen_non_blocking or not q["blocking"]
        if q["priority"] != i + 1:
            raise HarnessError("blocking_order", f"/questions/{i}/priority is not {i + 1}")
        if q["recommended"] not in {o["id"] for o in q["options"]}:
            raise HarnessError("recommended_not_option", f"/questions/{i}/recommended")
        if q.get("adr"):
            adr = adrs.get(q["adr"])
            if adr is None:
                raise HarnessError("unknown_reference", f"/questions/{i}/adr is not an ADR of this run")
            if [o["id"] for o in q["options"]] != [o["key"] for o in adr["options"]]:
                raise HarnessError("option_mismatch", f"/questions/{i} does not offer {q['adr']}'s options in order")

    for i, c in enumerate(out["conflicts"]):
        adr = adrs.get(c["adr"])
        if adr is None or c["option_key"] not in {o["key"] for o in adr["options"]}:
            raise HarnessError("unknown_reference", f"/conflicts/{i} names an ADR option not in this run")

    # Every spec belongs to a drafted interface version and parses (S-ARCH-021, -037). A replaced one has none (-062).
    versions = {(a["id"], v["version"]) for a in arts if a["type"] == "interface" for v in a["versions"] if v["status"] != "replaced"}
    for i, s in enumerate(out["spec_versions"]):
        if (s["if_id"], s["version"]) not in versions:
            raise HarnessError("unknown_reference", f"/spec_versions/{i} ({_shape_id(s['if_id'])}@{_shape_version(s['version'])}) "
                               f"is not a drafted interface version; {interface_shape(arts)}")
        try:
            doc = yaml.safe_load(s["document"])
        except Exception:
            raise HarnessError("spec_invalid", f"/spec_versions/{i}/document does not parse") from None
        if not isinstance(doc, dict):
            raise HarnessError("spec_invalid", f"/spec_versions/{i}/document is not a mapping")
        if s["format"].lower().startswith("openapi") and "openapi" not in doc:
            raise HarnessError("spec_invalid", f"/spec_versions/{i}/document has no openapi version")


def order_questions(out):
    """Blocking questions first, then priorities renumbered 1..n, keeping the model's order otherwise.

    Order and numbering are presentation, not content, so the harness fixes them instead of failing
    the run (live run 45371316724, as sort_findings for the reviewer). Returns True when anything changed."""
    before = [(q["id"], q["priority"]) for q in out["questions"]]
    out["questions"].sort(key=lambda q: (not q["blocking"], q["priority"]))
    for i, q in enumerate(out["questions"], start=1):
        q["priority"] = i
    return [(q["id"], q["priority"]) for q in out["questions"]] != before


def check_questions(questions):
    """Blocking first, priorities 1..n, a real recommended option (S-BA-014)."""
    seen_non_blocking = False
    for i, q in enumerate(questions):
        if q["blocking"] and seen_non_blocking:
            raise HarnessError("blocking_order", f"/questions/{i} is blocking but follows a non-blocking question")
        seen_non_blocking = seen_non_blocking or not q["blocking"]
        if q["priority"] != i + 1:
            raise HarnessError("blocking_order", f"/questions/{i}/priority is not {i + 1}")
        if q["recommended"] not in {o["id"] for o in q["options"]}:
            raise HarnessError("recommended_not_option", f"/questions/{i}/recommended")


DEPENDENCY_KEYS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")


def dependency_sets_change(f, base_dir):
    """True when a proposed dependency file changes what it depends on.

    A JSON manifest (package.json) is compared section by section with the base file, so a
    script or metadata edit isn't a dependency change (live run 45373601246). Anything that
    can't be compared counts as a change, failing towards asking for a dependencies entry."""
    if f["op"] != "modify" or not base_dir or not f["path"].endswith(".json"):
        return True
    try:
        with open(os.path.join(base_dir, f["path"]), encoding="utf-8") as fh:
            before = json.load(fh)
        after = json.loads("".join(f["content"]))
    except (OSError, ValueError):
        return True
    if not isinstance(before, dict) or not isinstance(after, dict):
        return True
    return any(before.get(k) != after.get(k) for k in DEPENDENCY_KEYS)


# A path is model text: the detail names it only when it holds plain path characters.
SAFE_PATH = re.compile(r"^[A-Za-z0-9_./-]{1,200}$")


def _module_key(path):
    """A file's directory and name without its extension, lower-cased: what a case-insensitive file
    system and an extensionless import ("./DishForm") both see."""
    d, name = os.path.split(path)
    return os.path.join(d.lower(), name.split(".", 1)[0].lower())


def check_case_clash(files, base_dir=None):
    """Refuses a change that leaves two files in one directory whose names, without the extension,
    differ only in letter case (dishForm.ts and DishForm.tsx). Linux CI accepts them, but on macOS or
    Windows an import resolves to the wrong file. Existing files in base_dir count too."""
    names = {}
    if base_dir:
        dirs = {os.path.dirname(f["path"]) for f in files}
        for d in dirs:
            full = os.path.join(base_dir, d)
            if os.path.isdir(full):
                for entry in os.listdir(full):
                    if os.path.isfile(os.path.join(full, entry)):
                        path = os.path.join(d, entry)
                        names.setdefault(_module_key(path), {}).setdefault(path.split(".", 1)[0], path)
    for i, f in enumerate(files):
        if f.get("op") == "delete":
            continue
        stem = f["path"].split(".", 1)[0]
        seen = names.setdefault(_module_key(f["path"]), {})
        seen.setdefault(stem, f["path"])
        if len(seen) > 1:
            other = next(path for s, path in seen.items() if s != stem)
            if SAFE_PATH.match(f["path"]) and SAFE_PATH.match(other):
                clash = f"{f['path']} differs from {other}"
            else:
                clash = "differs from another file in its folder"
            raise HarnessError("case_clash", f"/proposed_files/{i}/path: {clash} only in letter case; rename one")


HARNESS_PR_FIELDS = ("ticket_version", "left_out_acs")   # render_developer.py writes them into the block (S-DEV-009)


def check_too_big(report, dev):
    """A too-big report (S-DEV-008) splits a feature build's own ACs into groups, each AC once."""
    if dev.get("ticket_kind") != "implement" or dev.get("work") != "feature":
        raise HarnessError("kind_mismatch", "/too_big is for a ticket that links ACs (S-DEV-008)")
    linked, seen = set((dev.get("readiness") or {}).get("acs") or []), set()
    for i, group in enumerate(report["groups"]):
        for ac in group["acs"]:
            if ac not in linked:
                raise HarnessError("ac_not_ready", f"/too_big/groups/{i} names an AC that is not one of the ticket's "
                                   "ready ACs")
            if ac in seen:
                raise HarnessError("duplicate_id", f"/too_big/groups/{i} repeats an AC of the report")
            seen.add(ac)


def drop_too_big_code(out):
    """A too-big report beside a change (S-DEV-046 `too_big_with_code`): the change goes, the report stays.
    Returns the run's item refusal codes."""
    if out["too_big"] is None or out["pr"] is None:
        return []
    out["pr"], out["proposed_files"] = None, []
    return ["too_big_with_code"]


def check_developer(out, expect, base_dir=None):
    """Developer checks JSON Schema can't express (S-DEV-005, -007, -009, -021). Raises on the first failure.

    expect is the bundled input: `run` and the harness-made `developer` section. Changed
    lines are capped later, in the work sandbox, where the base exists to diff against."""
    run, dev = expect["run"], expect.get("developer") or {}
    kind, work, entry = dev.get("ticket_kind"), dev.get("work"), dev.get("code_map_entry")
    readiness = dev.get("readiness") or {}
    pr, files = out["pr"], out["proposed_files"]
    check_questions(out["questions"])
    if kind == "bootstrap":
        if out["code_map"] is None or files:
            raise HarnessError("kind_mismatch", "a dev:bootstrap run drafts code_map and proposes no files")
        if out["code_map"]["area"] != dev.get("area"):
            raise HarnessError("unknown_area", "/code_map/area is not the ticket's area")
    elif out["code_map"] is not None:
        raise HarnessError("kind_mismatch", "/code_map is set on a ticket that is not dev:bootstrap")
    for i, q in enumerate(out["questions"]):
        if q["kind"] == "defect_fields" and kind != "fix":
            raise HarnessError("kind_mismatch", f"/questions/{i}/kind defect_fields is for dev:fix tickets (S-DEV-017)")
    if out["too_big"] is not None:
        check_too_big(out["too_big"], dev)
    if pr is None:
        # A ready ticket with a scope gets code, or a reason someone can act on (S-DEV-008). A run
        # that proposes nothing and raises nothing is a silent no-op, not an answer. PR rounds may
        # decline a review point in the summary.
        raised = out["questions"] or out["too_big"]
        if (readiness.get("status") == "ready" and entry is not None and kind in ("implement", "fix")
                and not dev.get("round") and not raised):
            raise HarnessError("no_output", "a ready ticket got no code, no question and no too-big report")
        return
    if readiness.get("status") != "ready" or entry is None:
        raise HarnessError("not_ready", "code is proposed for a ticket that is not ready or has no code-map entry")
    if any(field in pr for field in HARNESS_PR_FIELDS):
        raise HarnessError("schema_invalid", f"/pr: {' and '.join(HARNESS_PR_FIELDS)} come from the harness")
    if pr["kind"] != {"implement": work, "fix": "fix"}.get(kind):
        raise HarnessError("kind_mismatch", "/pr/kind does not match the ticket")
    if pr["ticket"] != run["intake_ref"]:
        raise HarnessError("ticket_mismatch", "/pr/ticket is not this ticket")
    live = set(readiness.get("acs") or [])
    for i, a in enumerate(pr["implements_acs"]):
        if a["ac"] not in live:
            raise HarnessError("ac_not_ready", f"/pr/implements_acs/{i} is not one of the ticket's ready ACs")
    if pr["kind"] == "feature" and not pr["implements_acs"]:
        raise HarnessError("ac_not_ready", "a feature change declares no AC (S-DEV-009)")
    if pr["kind"] == "refactor" and pr["implements_acs"]:
        raise HarnessError("kind_mismatch", "a refactor declares no AC (S-DEV-007)")

    # Path scope (S-DEV-005): the area's source and unit tests; flagged classes need flags (S-DEV-018).
    seen, flagged, deps = set(), set(), False
    for i, f in enumerate(files):
        if f["path"] in seen:
            raise HarnessError("duplicate_id", f"/proposed_files/{i}/path is proposed twice")
        seen.add(f["path"])
        for p in [f["path"]] + ([f["from"]] if f.get("from") else []):
            cls = classify(p, entry)
            if forbidden(p) or "generated" in cls or not cls & {"source", "unit_tests", *FLAGGED}:
                raise HarnessError("path_out_of_scope", f"/proposed_files/{i} is outside the area's code-map scope")
            flagged |= cls & set(FLAGGED)
            deps |= "dependency_files" in cls and (p != f["path"] or dependency_sets_change(f, base_dir))
    if flagged and not pr["flags"]:
        raise HarnessError("flag_missing", f"{', '.join(sorted(flagged))} paths change without a /pr/flags entry")
    if deps and not pr["dependencies"]:
        raise HarnessError("flag_missing", "a dependency file changes without a /pr/dependencies entry")


CITE_RE = re.compile(r"\bcites:\s*([^\n]*)")
CITE_TOKEN = re.compile(r"^(REQ-\d{3,}/AC-\d{3,}|R-\d{3,}|IF-\d{3,}@\d+\.\d+\.\d+(#[^\s#,]{1,200})?|ADR-\d{3,}/C-\d{3,}|QAS-\d{3,})$")


def cite_live(cid, truth):
    """True when a test citation resolves to a live source on main (S-QA-010)."""
    if "/AC-" in cid:
        req = truth["reqs"].get(cid.split("/")[0]) or {}
        return req.get("status") == "ready" and cid in live_acs(req)
    if cid.startswith("R-"):
        return (truth["rules"].get(cid) or {}).get("status") == "active"
    if cid.startswith("IF-"):
        iid, rest = cid.split("@", 1)
        version = rest.split("#", 1)[0]
        return (current_version(truth["arch"], iid, version) or {}).get("status") in ("approved", "deprecated")
    if cid.startswith("ADR-"):
        return (truth["arch"].get(cid.split("/")[0]) or {}).get("status") == "accepted"
    return (truth["arch"].get(cid) or {}).get("status") == "accepted"  # QAS-n


def file_citations(text, test_decl):
    """(cited IDs, index of the first test declaration with no citation within 3 lines above, or None)."""
    lines = text.splitlines()
    cited, uncited = [], None
    for line in lines:
        for m in CITE_RE.finditer(line):
            cited += [c.strip().rstrip(".;") for c in m.group(1).split(",") if c.strip()]
    for i, line in enumerate(lines):
        if any(re.search(p, line) for p in test_decl):
            above = lines[max(0, i - 3):i]
            if not any("cites:" in a or "characterization" in a for a in above) and uncited is None:
                uncited = i + 1
    return cited, uncited


def check_test_gen(out, expect, truth):
    """test-gen checks JSON Schema can't express (S-QA-006, -007, -010, -014, -026). Raises on the first failure.

    expect is the bundled input: `run` and the harness-made `qa` section. truth is the product's
    requirements, rules and architecture on main (dev_bundle.load_truth)."""
    qa = expect.get("qa") or {}
    entry, readiness = qa.get("test_map_entry"), qa.get("readiness") or {}
    pr, files = out["pr"], out["proposed_files"]
    check_questions(out["questions"])
    if pr is None:
        return
    if readiness.get("status") != "ready" or entry is None:
        raise HarnessError("not_ready", "tests are proposed for a ticket that is not ready or has no test-map entry")
    if pr["layer"] != qa.get("layer"):
        raise HarnessError("kind_mismatch", "/pr/layer is not the ticket's layer")
    code_entry = qa.get("code_map_entry") or {}
    test_decl = [p for g in code_entry.get("guard_patterns") or [] if g.get("stack") == entry.get("stack")
                 for p in g.get("test_decl") or []]

    # Path scope (S-QA-014): the layer's writable globs only, never product code or a code-map class.
    seen, cited = set(), list(pr["cited_ids"])
    for i, f in enumerate(files):
        if f["path"] in seen:
            raise HarnessError("duplicate_id", f"/proposed_files/{i}/path is proposed twice")
        seen.add(f["path"])
        if f["op"] in ("delete", "rename"):
            raise HarnessError("path_out_of_scope", f"/proposed_files/{i} deletes or renames a file (tests are never removed)")
        if forbidden(f["path"]) or classify(f["path"], code_entry) or not writable(f["path"], entry):
            raise HarnessError("path_out_of_scope", f"/proposed_files/{i} is outside the layer's test-map scope")
        if is_test_file(f["path"], entry):
            found, uncited = file_citations("".join(f["content"]), test_decl)
            if uncited is not None:
                raise HarnessError("citation_missing", f"/proposed_files/{i} has a test at line {uncited} with no "
                                   "`cites:` or `characterization` comment above it (S-QA-007)")
            cited += found
    if not test_decl:
        raise HarnessError("citation_missing", "the code map has no test_decl pattern for the layer's stack")

    # Every citation resolves to a live source on main (S-QA-010).
    for c in sorted(set(cited)):
        if not CITE_TOKEN.match(c) or not cite_live(c, truth):
            raise HarnessError("cite_invalid", f"{c[:80]} is not a ready AC, active rule, approved version, "
                               "accepted ADR constraint or accepted QAS")

    # Expected failures and suspected issues pair up (S-QA-009).
    expected = {e["test_id"] for e in pr["expected_failures"]}
    suspected = {s["test_id"] for s in out["suspected_issues"]}
    if expected != suspected:
        raise HarnessError("unknown_reference", "each expected failure needs a suspected issue with the same test_id")


def sort_findings(out):
    """Order findings blocker first (S-BA-032), keeping the model's order within a severity.

    Ordering is presentation, not content, so the harness fixes it instead of failing
    the run (live run 45031393545). Returns True when the order changed.
    """
    before = [f["finding_id"] for f in out["findings"]]
    out["findings"].sort(key=lambda f: SEVERITY_RANK[f["severity"]])
    return [f["finding_id"] for f in out["findings"]] != before


def relativize(node, prefixes):
    """Rewrite known checkout prefixes in every string, in place: `/…/head/x` -> `head:x`.

    The reviewer reads files by absolute path, and sometimes cites them that way. A long
    absolute path trips the redaction check's entropy rule (live run 45032670952), and
    it says nothing the repo-relative path doesn't. Returns the number of rewrites.
    """
    count = 0

    def fix(s):
        nonlocal count
        for prefix, repl in prefixes:
            if prefix in s:
                count += s.count(prefix)
                s = s.replace(prefix, repl)
        return s

    def walk(n):
        items = n.items() if isinstance(n, dict) else enumerate(n) if isinstance(n, list) else ()
        for k, v in list(items):
            if isinstance(v, str):
                n[k] = fix(v)
            else:
                walk(v)

    walk(node)
    return count


def parse_prefixes(values):
    out = []
    for v in values:
        prefix, sep, repl = v.partition("=")
        if not sep or not prefix.startswith("/") or not prefix.endswith("/"):
            raise HarnessError("input_invalid", "--strip-prefix must be /absolute/dir/=replacement")
        out.append((prefix, repl))
    # Longest first, so a nested checkout is rewritten before its parent.
    return sorted(out, key=lambda p: -len(p[0]))


def check_review(out, expect_type, expect_target, expect_sha):
    """Reviewer checks JSON Schema can't express. Raises on the first failing check."""
    if out["artifact_type"] != expect_type:
        raise HarnessError("type_mismatch", "/artifact_type is not the type the harness chose")
    if out["target"] != {"kind": "pull_request", "ref": expect_target}:
        raise HarnessError("target_mismatch", "/target is not the pull request under review")
    if out["reviewed_sha"] != expect_sha:
        raise HarnessError("sha_mismatch", "/reviewed_sha is not the head commit under review")

    findings, questions = out["findings"], out["questions"]
    for name, values in [("findings", [f["finding_id"] for f in findings]),
                         ("questions", [q["id"] for q in questions]),
                         ("test conditions", [t["id"] for t in out.get("test_conditions", [])])]:
        if dupes(values):
            raise HarnessError("duplicate_id", f"duplicate IDs in {name}: {len(dupes(values))}")

    # A finding ID is derived: <checklist ID>|<location key>|<primary cited ID> (S-BA-032).
    for i, f in enumerate(findings):
        checklist_id, _, rest = f["finding_id"].partition("|")
        primary = rest.rpartition("|")[2]
        if checklist_id != f["checklist_id"]:
            raise HarnessError("finding_id_invalid", f"/findings/{i}/finding_id does not start with its checklist_id")
        if primary not in f["cited_ids"]:
            raise HarnessError("finding_id_invalid", f"/findings/{i}/finding_id names a primary ID missing from cited_ids")

    ids = {f["finding_id"] for f in findings}
    for i, c in enumerate(out.get("proposed_changes", [])):
        if c["finding_id"] not in ids:
            raise HarnessError("unknown_finding", f"/proposed_changes/{i}/finding_id is not a finding of this run")

    # Blocking questions first, then priority 1..n (S-BA-014).
    seen_non_blocking = False
    for i, q in enumerate(questions):
        if q["blocking"] and seen_non_blocking:
            raise HarnessError("blocking_order", f"/questions/{i} is blocking but follows a non-blocking question")
        seen_non_blocking = seen_non_blocking or not q["blocking"]
        if q["priority"] != i + 1:
            raise HarnessError("blocking_order", f"/questions/{i}/priority is not {i + 1}")
        if q["recommended"] not in {o["id"] for o in q["options"]}:
            raise HarnessError("recommended_not_option", f"/questions/{i}/recommended")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--envelope", required=True, help="stdout of claude -p --output-format json")
    ap.add_argument("--schema", required=True, help="the full read-stage schema")
    ap.add_argument("--agent", choices=["analyst", "reviewer", "architect", "developer", "test-gen-api"],
                    default="analyst")
    ap.add_argument("--areas", help="product .staff/areas.yml (analyst)")
    ap.add_argument("--input", help="the review input file, for the expected type, target and commit (reviewer)")
    ap.add_argument("--product-dir", help="product checkout at the base: the requirements on main (analyst), the "
                    "architecture on main (architect), the dependency files a change edits (developer), "
                    "the sources tests cite (test-gen)")
    ap.add_argument("--strip-prefix", action="append", default=[], metavar="/DIR/=REPL",
                    help="rewrite an absolute checkout prefix in the output, e.g. /w/head/=head: (reviewer)")
    ap.add_argument("--max-run-usd", type=float, required=True)
    ap.add_argument("--stage", type=int, default=1)
    ap.add_argument("--key-v2", action="store_true",
                    help="run the key check on the output (analyst; S-BA-064), once the product's Analyst writes v2")
    ap.add_argument("--workspace", help="the directory the model edited (developer; workspace.py): proposed_files is "
                    "derived from its difference with --product-dir, never taken from the output (S-DEV-021)")
    ap.add_argument("--out", required=True, help="validated output, written only on success")
    ap.add_argument("--result", required=True, help="validation result for the run record")
    args = ap.parse_args()

    result = {"ok": False, "reason": None, "detail": None}
    try:
        env = load_json(args.envelope, "envelope_invalid")
        if isinstance(env, dict):
            result.update(metrics(env))
        check_run(env, args.max_run_usd)
        out = extract(env)
        if args.workspace:
            if args.agent != "developer" or not args.product_dir:
                raise HarnessError("input_invalid", "--workspace needs --agent developer and --product-dir")
            out = fill(out, args.product_dir, args.workspace)
        schema = load_json(args.schema, "agent_invalid")
        check_schema(out, schema)
        if args.agent == "reviewer":
            if not args.input:
                raise HarnessError("input_invalid", "--input is required with --agent reviewer")
            expect = load_json(args.input, "input_invalid")
            check_review(out, expect["artifact_type"], expect["target"]["ref"], expect["reviewed_sha"])
            result["findings_reordered"] = sort_findings(out)
            result["paths_relativized"] = relativize(out, parse_prefixes(args.strip_prefix))
        elif args.agent == "architect":
            if not args.input:
                raise HarnessError("input_invalid", "--input is required with --agent architect")
            truth = architecture_truth(args.product_dir) if args.product_dir else {}
            result["questions_reordered"] = order_questions(out)
            # Status and revision come from main (step 10 of architect.md); the checks below stay as the net.
            result["normalised"] = normalise_architect(out, truth, args.stage)
            # A spec written as a change becomes the full new spec here, so every check below reads it (S-ARCH-037).
            result["spec_changes_applied"] = apply_spec_changes(out, truth, args.product_dir)
            check_schema(out, schema)  # entries copied from main still fit the schema
            check_architect(out, load_json(args.input, "input_invalid"), args.stage, truth)
        elif args.agent == "developer":
            if not args.input:
                raise HarnessError("input_invalid", "--input is required with --agent developer")
            result["questions_reordered"] = order_questions(out)
            check_developer(out, load_json(args.input, "input_invalid"), args.product_dir)
            check_case_clash(out["proposed_files"], args.product_dir)
            result["refusal_codes"] = drop_too_big_code(out)
        elif args.agent.startswith("test-gen"):
            if not args.input or not args.product_dir:
                raise HarnessError("input_invalid", "--input and --product-dir are required with --agent test-gen-*")
            result["questions_reordered"] = order_questions(out)
            check_test_gen(out, load_json(args.input, "input_invalid"), load_truth(args.product_dir))
            check_case_clash(out["proposed_files"], args.product_dir)
        else:
            if not args.areas:
                raise HarnessError("input_invalid", "--areas is required with --agent analyst")
            truth = requirements_truth(args.product_dir) if args.product_dir else {}
            # Status and revision come from main, as for the Architect; the checks below stay as the net.
            result["normalised"] = normalise_analyst(out, truth, args.stage)
            check_schema(out, schema)  # entries copied from main still fit the schema
            check_harness(out, load_areas(args.areas), args.stage, truth, args.product_dir)
            if args.key_v2:
                found = check_analyst_keys(out, truth, product_glossary(args.product_dir))
                result["key_pending"] = sum(1 for f in found if f["code"] == "key.entity_pending")
    except HarnessError as err:
        result.update(reason=err.reason, detail=err.detail)
        write_json(args.result, result)
        raise
    if args.agent == "architect":
        result.update(ok=True, outcome=out["outcome"])
        summary = (f"outcome={out['outcome']}, {len(out['artifacts'])} artifacts, "
                   f"{len(out['questions'])} questions, {len(out['defect_items'])} defect items")
    elif args.agent == "developer":
        # The repo is public: private reports never reach an artifact or a comment (S-DEV-019).
        out["private_reports_withheld"] = [{"id": r["id"], "kind": r["kind"]} for r in out["private_reports"]]
        out["private_reports"] = []
        limit = turn_limit(env)
        if limit:
            out["turn_limit_reached"] = limit
            result["turn_limit_reached"] = True
        outcome = "proposed" if out["pr"] else "code_map" if out["code_map"] else "too_big" if out["too_big"] else "no_code"
        result.update(ok=True, outcome=outcome)
        summary = (f"outcome={outcome}, {len(out['proposed_files'])} files, {len(out['questions'])} questions, "
                   f"{len(out['assumptions'])} assumptions")
    elif args.agent.startswith("test-gen"):
        # The repo is public: private reports never reach an artifact or a comment (S-SEC-011).
        out["private_reports_withheld"] = [{"id": r["id"], "kind": r["kind"]} for r in out["private_reports"]]
        out["private_reports"] = []
        outcome = "proposed" if out["pr"] else "no_tests"
        result.update(ok=True, outcome=outcome)
        summary = (f"outcome={outcome}, {len(out['proposed_files'])} files, {len(out['suspected_issues'])} suspected "
                   f"issues, {len(out['questions'])} questions, {len(out['defect_items'])} defect items")
    elif args.agent == "reviewer":
        result.update(ok=True, outcome=out["verdict"])
        summary = (f"verdict={out['verdict']}, {len(out['findings'])} findings, "
                   f"{len(out['questions'])} questions")
    else:
        result.update(ok=True, outcome=out["outcome"])
        summary = (f"outcome={out['outcome']}, {len(out['requirements'])} requirements, "
                   f"{len(out['questions'])} questions")
    write_json(args.result, result)
    write_json(args.out, out)
    print(f"output valid: {summary}, cost {result['cost_usd']} USD")


if __name__ == "__main__":
    run_main(main)
