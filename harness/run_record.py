"""Write and update the run record (S-GEN-029, BA fields per S-BA-039).

The record holds IDs, hashes, counts and fixed codes only, never free text from
the model or the tracker (S-SEC-004).

`refusal_codes` (S-GEN-029) comes only from the harness's validation result (`--result`, written
by validate_output.py), never from the model's output or a sandbox's output directory
(S-DEVOPS-060):
  - whole output refused: the result's `reason`, when it is one of common.OUTPUT_REFUSALS and is
    the reason the run failed, as the code the agent's code list gives it (refusal_map.py). The run
    is then `crashed`;
  - items refused with a role fallback: the result's own `refusal_codes` list, from the harness step
    that dropped or replaced the items. These are code-list codes already. The run keeps its status.
`ended_at` (S-GEN-029) is when the run ended, set here and never by the model. `write` runs in the
producing job once the agent and its validation are done, so by default it is that job's clock at
write time. A caller that knows an earlier end, such as a hand-off for a session that ended
before it (S-DEVOPS-024, S-BA-056), passes `--ended-at`. A value that isn't a UTC timestamp, or that
lies after the write time, is not a valid end time: the record then has no `ended_at`, and
readers fall back to its append time (S-GEN-075).
The experience report counts a code outside the agent's code-list `refusals` as `other`. `skill_version` and `eval_set` are not written: the harness has no per-skill
version (the report falls back to the plugin version), and live runs have no eval set.

CLI:
  run_record.py write  --out run-record.json ...   (read stage, always runs)
  run_record.py update --record run-record.json --comment-url URL ...   (write stage)
  run_record.py seal   --record run-record.json [--github-output F]   (producer's hand-off to `record`)

`seal` encrypts the record to the hand-off public key (handoff.py, S-DEVOPS-060) and writes
the job outputs `ciphertext` and `count` to $GITHUB_OUTPUT. The producing job exposes both as
job outputs; the `record` job decrypts them. The record itself never reaches an output, a log
or a step summary.
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import re

import handoff
import refusal_map
from common import OUTPUT_REFUSALS, TOKEN_FIELDS, HarnessError, load_json, run_main, tokens_of, write_json

# Run status per S-GEN-029.
STATUS_BY_REASON = {
    "claude_timeout": "timeout",
    "cost_cap": "cap_hit", "budget_exceeded": "cap_hit", "max_turns": "cap_hit",
    "state_too_large": "cap_hit",  # the state comment is over its register cap (S-GEN-082)
    "redaction_hit": "redaction_dropped", "input_redaction": "redaction_dropped",
}
# A whole-output refusal always ends the run `crashed` (S-GEN-029).
assert not OUTPUT_REFUSALS & set(STATUS_BY_REASON)
# The code-list code shape (code-list.schema.json), and the run-log schema's cap.
REFUSAL_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}(\.[a-z][a-z0-9_]{0,38})?$")
MAX_REFUSAL_CODES = 50



def finding_key(finding_id):
    """The ledger key of a reviewer finding: the first 16 hex digits of the SHA-256 of its ID."""
    return hashlib.sha256(finding_id.encode("utf-8")).hexdigest()[:16]

def sha256(path):
    if not path or not os.path.exists(path):
        return None
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def plugin_versions(plugins_root):
    out = {}
    for path in sorted(glob.glob(os.path.join(plugins_root, "*", ".claude-plugin", "plugin.json"))):
        manifest = load_json(path, "record_failed")
        out[manifest["name"]] = manifest.get("version")
    return out


def dev_outcome(validated):
    """The Developer's output has no outcome field; derive it as validate_output.py does."""
    if not validated:
        return None
    if str(validated.get("agent", "")).startswith("test-gen"):
        return "proposed" if validated["pr"] else "no_tests"
    if validated.get("agent") == "ticket-writer":
        return "list" if validated["tickets"] else "hand_offs"
    if validated.get("agent") != "developer":
        return None
    return ("proposed" if validated["pr"] else "code_map" if validated["code_map"]
            else "too_big" if validated["too_big"] else "no_code")


def refusal_codes(result, reason, ok, unit):
    """S-GEN-029 `refusal_codes` from the validation result only; see the module docstring.
    `unit` is the agent's eval unit, whose code list names the whole-output refusal."""
    items = result.get("refusal_codes")
    codes = {c for c in (items if isinstance(items, list) else [])
             if isinstance(c, str) and REFUSAL_CODE_RE.match(c)}
    if not ok and result.get("reason") in OUTPUT_REFUSALS and result.get("reason") == reason:
        codes.add(refusal_map.record_code(unit, result["reason"]))
    return sorted(codes)[:MAX_REFUSAL_CODES]


def role_fields(validated):
    """Role fields from the validated output; IDs, counts and fixed codes only.

    Analyst: the BA fields (S-BA-039). Reviewer: the readiness verdict and the
    finding IDs with their classifications (S-BA-032), as the gate check reads them.
    """
    if not validated:
        return {}
    if validated.get("agent") == "architect":
        arts = validated["artifacts"]
        by = lambda kind: [a["id"] for a in arts if a["type"] == kind]
        adrs = [a for a in arts if a["type"] == "adr"]
        return {  # S-ARCH-040
            "req_ids": sorted({r for a in arts for r in (a.get("drivers") or ([a["req"]] if a.get("req") else []))
                               if str(r).startswith("REQ-")}),
            "adr_ids": by("adr"), "cmp_ids": by("component"), "qas_ids": by("qas"),
            "if_versions": [f"{a['id']}@{v['version']}" for a in arts if a["type"] == "interface" for v in a["versions"]],
            "options_count": {a["id"]: len(a["options"]) for a in adrs},
            "recommended_option": {a["id"]: a["recommended"]["option"] for a in adrs},
            "compat_class": None,  # set by the compatibility check, not the agent (S-ARCH-022)
            "defect_items_raised": len(validated["defect_items"]),
            "drift_ids": [q["drift_id"] for q in validated["questions"] if q.get("drift_id")],
            "question_ids": [q["id"] for q in validated["questions"]],
        }
    if validated.get("agent") == "developer":
        pr = validated["pr"] or {}
        return {
            "kind": pr.get("kind"),
            "ac_ids": [a["ac"] for a in pr.get("implements_acs") or []],
            "if_versions": list(pr.get("implements") or []),
            "files": len(validated["proposed_files"]),
            "flags": len(pr.get("flags") or []),
            "dependencies": len(pr.get("dependencies") or []),
            "code_map_area": (validated["code_map"] or {}).get("area"),
            "too_big_groups": len((validated["too_big"] or {}).get("groups") or []),
            "assumptions": len(validated["assumptions"]),
            "private_reports": len(validated.get("private_reports_withheld") or []),
            "question_ids": [q["id"] for q in validated["questions"]],
            "question_kinds": sorted({q["kind"] for q in validated["questions"]}),
        }
    if str(validated.get("agent", "")).startswith("test-gen"):
        pr = validated["pr"] or {}
        test_files = len(validated["proposed_files"])
        return {  # S-QA-046, stage-1 subset
            "layer": pr.get("layer"),
            "product_pr": pr.get("product_pr"),
            "cited_ids": list(pr.get("cited_ids") or []),
            "files": test_files,
            "characterization_tests": len(pr.get("characterization") or []),
            "expected_failures": len(pr.get("expected_failures") or []),
            "suspected_issues": len(validated["suspected_issues"]),
            "defect_items_raised": len(validated["defect_items"]),
            "private_reports": len(validated.get("private_reports_withheld") or []),
            "question_ids": [q["id"] for q in validated["questions"]],
        }
    if validated.get("agent") == "ticket-writer":
        return {  # S-GEN-084
            "feature": validated["feature"],
            "tickets": len(validated["tickets"]),
            "acs_per_ticket": [len(t["acs"]) for t in validated["tickets"]],
            "ac_ids": [a for t in validated["tickets"] for a in t["acs"]],
            "ac_ids_held": [h["ac"] for h in validated["held"]],
            "rules_split": len(validated["split_links"]),
            "defect_items_raised": len(validated["defect_items"]),
            "design_requests_raised": len(validated["design_requests"]),
            "sources_left_out": len(validated["left_out_sources"]),
        }
    if validated.get("agent") == "reviewer":
        return {
            "artifact_type": validated["artifact_type"],
            "target_ref": validated["target"]["ref"],
            "reviewed_sha": validated["reviewed_sha"],
            "readiness_verdict": validated["verdict"],
            # A finding ID is `<checklist>|<location>|<cited ID>` (S-BA-032), and its location key may hold
            # characters a ledger role ID can't, such as `|`, `[` or `]`. The record keeps the checklist ID and a
            # short hash of the whole ID instead: still stable across re-reviews, and no free text (S-GEN-029).
            "findings": [{"checklist_id": f["checklist_id"], "key": finding_key(f["finding_id"]),
                          "severity": f["severity"], "classification": f["classification"]}
                         for f in validated["findings"]],
            "question_ids": [q["id"] for q in validated["questions"]],
            "blocking_questions": sum(1 for q in validated["questions"] if q["blocking"]),
            "proposed_changes": len(validated.get("proposed_changes", [])),
            "test_conditions": len(validated.get("test_conditions", [])),
            # The ticket review (S-GEN-085): the version it reviewed, and whether it covered its whole scope.
            **({"ticket_version": validated["ticket_version"], "complete": not validated["missing"],
                "not_compared": len(validated["not_compared"])} if validated["artifact_type"] == "ticket" else {}),
        }
    reqs = validated["requirements"]
    return {
        "req_ids": [r["id"] for r in reqs],
        "ac_ids": [ac["id"] for r in reqs for ac in r["acceptance_criteria"]],
        "rule_ids_changed": sorted({c["rule"] for r in reqs for c in r["changes"]}),
        "questions_asked": len(validated["questions"]),
        "assumptions_open": len(validated["assumptions"]),
        "question_ids": [q["id"] for q in validated["questions"]],
        "batch_number": validated["intake"]["batch_number"],
        "is_kickoff": validated["intake"]["is_kickoff"],
    }


def review_type(agent, input_path):
    """The shared reviewer's checklist type, from its input (chosen by the harness, not the model)."""
    if agent != "reviewer" or not input_path or not os.path.exists(input_path):
        return None
    try:
        with open(input_path, encoding="utf-8") as fh:
            kind = json.load(fh).get("artifact_type")
    except (OSError, ValueError, AttributeError):
        return None
    return kind if kind in ("requirements", "architecture", "code", "tests", "pipeline", "ticket") else None


TIMESTAMP = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def ended_at(given, now):
    """The run's end time: `given` if it is a valid UTC timestamp no later than `now`, `now` when
    none is given, else None (no valid end time; the record goes without one)."""
    if given is None:
        return iso(now)
    if not isinstance(given, str) or not TIMESTAMP.match(given):
        return None
    try:
        moment = datetime.datetime.strptime(given, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None
    return given if moment <= now else None


def run_area(validated):
    if not validated:
        return None
    if validated.get("artifact_type") == "ticket" or validated.get("agent") == "ticket-writer":
        return validated["area"]
    return validated["intake"]["area"] if "intake" in validated else None


def build(args, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    result = load_json(args.result, "record_failed") if args.result and os.path.exists(args.result) else {}
    validated = load_json(args.validated, "record_failed") if args.validated and os.path.exists(args.validated) else None
    reason = args.reason or result.get("reason")
    ok = bool(result.get("ok")) and validated is not None and not args.reason
    duration_ms = result.get("duration_ms")
    unit = refusal_map.eval_unit(args.agent, review_type(args.agent, args.input))
    end = ended_at(getattr(args, "ended_at", None), now)
    record = {
        "record_kind": "agent_run",
        "run_id": args.run_id,
        "run_attempt": args.attempt,
        "identity": args.identity,
        "plugin": args.plugin,
        "agent": args.agent,
        "stage": args.stage,
        "area": run_area(validated),
        "status": "completed" if ok else STATUS_BY_REASON.get(reason, "crashed"),
        "refusal_codes": refusal_codes(result, reason, ok, unit),
        "outcome": (validated.get("outcome") or validated.get("verdict") or dev_outcome(validated)) if ok else "failed",
        "validation": {"ok": ok, "reason": None if ok else (reason or "read_job_failed")},
        "read_schema_version": validated["schema_version"] if validated else None,
        "plugin_versions": plugin_versions(args.plugins_root) if args.plugins_root else {},
        "model": args.model,
        "staff_sha": args.staff_sha,
        "product_sha": args.product_sha,
        "trigger": {"type": args.trigger_type, "ref": args.trigger_ref},
        "input_refs": [args.trigger_ref],
        "input_sha256": sha256(args.input),
        "output_refs": [],
        "comment_urls": [],
        "cost_usd": result.get("cost_usd"),
        **tokens_of(result),
        "num_turns": result.get("num_turns"),
        "duration_s": round(duration_ms / 1000, 1) if isinstance(duration_ms, (int, float)) else None,
        "created_at": iso(now),
        "role": role_fields(validated if ok else None),
    }
    if end is not None:
        record["ended_at"] = end
    return record


def update(record_path, urls):
    record = load_json(record_path, "record_failed")
    record["comment_urls"] = record.get("comment_urls", []) + urls
    record["output_refs"] = record.get("output_refs", []) + urls
    write_json(record_path, record)


def seal(record_path, public_key_path, github_output):
    """Seal one run record as a hand-off; write `ciphertext` and `count` to $GITHUB_OUTPUT."""
    if not os.path.exists(record_path):
        raise HarnessError("record_failed", "no run record to seal")
    record = load_json(record_path, "record_failed")
    if not isinstance(record, dict) or record.get("record_kind") != "agent_run":
        raise HarnessError("record_failed", "the run record is not an agent_run object")
    if not github_output:
        raise HarnessError("record_failed", "no GITHUB_OUTPUT to write the hand-off to")
    ciphertext, count = handoff.seal([record], handoff.load_public_key(public_key_path))
    handoff.write_outputs(ciphertext, count, github_output)
    print(f"run record sealed for the record job: {count} record, {len(ciphertext)} characters of ciphertext")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("--out", required=True)
    w.add_argument("--run-id", required=True)
    w.add_argument("--attempt", type=int, required=True)
    w.add_argument("--identity", required=True, help="the App that posts, e.g. diet-companion-analyst")
    w.add_argument("--plugin", required=True)
    w.add_argument("--agent", required=True)
    w.add_argument("--stage", type=int, default=1)
    w.add_argument("--model", required=True)
    w.add_argument("--staff-sha", required=True)
    w.add_argument("--product-sha", required=True)
    w.add_argument("--trigger-type", required=True, choices=["label", "comment", "pull_request", "dispatch"])
    w.add_argument("--trigger-ref", required=True)
    w.add_argument("--input", help="the input file, hashed")
    w.add_argument("--result", help="validate_output.py result file; the only source of refusal_codes")
    w.add_argument("--validated", help="validated output, if it passed every check")
    w.add_argument("--reason", help="failure reason from an earlier step; overrides the result")
    w.add_argument("--plugins-root", help="staff plugins/ directory, for plugin_versions")
    w.add_argument("--ended-at", help="the run's end, YYYY-MM-DDTHH:MM:SSZ, when it ended before this write "
                   "(a session end, S-DEVOPS-024); default: now")
    u = sub.add_parser("update")
    u.add_argument("--record", required=True)
    u.add_argument("--comment-url", action="append", default=[])
    s = sub.add_parser("seal")
    s.add_argument("--record", required=True)
    s.add_argument("--public-key", default=handoff.PUBLIC_KEY_PATH)
    s.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT"))
    args = ap.parse_args()
    if args.cmd == "write":
        record = build(args)
        write_json(args.out, record)
        print(json.dumps({k: record.get(k) for k in ("run_id", "status", "outcome", "refusal_codes", "cost_usd", "num_turns",
                                                     *TOKEN_FIELDS, "ended_at")}))
    elif args.cmd == "seal":
        seal(args.record, args.public_key, args.github_output)
    else:
        if not os.path.exists(args.record):
            raise HarnessError("record_failed", "no run record to update")
        update(args.record, args.comment_url)
        print(f"run record: {len(args.comment_url)} comment URL(s) added")


if __name__ == "__main__":
    run_main(main)
