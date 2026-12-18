"""Harness refusal reasons -> code-list refusal codes (S-GEN-029 `refusal_codes`, S-GEN-074, OD-GEN-11).

validate_output.py refuses a whole output with one of common.OUTPUT_REFUSALS. Those reasons stay
as they are: the eval scorers read them. The run record carries instead the code the agent's code
list defines for the same refusal, so the experience report can count it:
  - a reason in ROLE_CODES for the agent's eval unit becomes that role code (S-BA-058, S-ARCH-055,
    S-DEV-046, S-QA-055, S-DEVOPS-063);
  - any other reason keeps its name, and staff-core's common list (harness/schemas/code-lists.json,
    S-SEC-003) defines it: the schema and write-action refusals the roles leave to staff-core.
Item codes that a role fallback lists are already code-list codes and pass unchanged.

The shared reviewer is one agent run per checklist type; its eval unit is `reviewer/<type>`.
"""

# The whole-output refusals each eval unit's validation can raise (validate_output.py --agent).
_ENVELOPE = ("no_output", "output_not_json", "schema_invalid")
_QUESTIONS = ("blocking_order", "recommended_not_option")
_REVIEWER = _ENVELOPE + _QUESTIONS + (
    "type_mismatch", "target_mismatch", "sha_mismatch", "duplicate_id", "finding_id_invalid", "unknown_finding")
RAISES = {
    "analyst": _ENVELOPE + _QUESTIONS + (
        "unknown_area", "duplicate_id", "ac_id_mismatch", "multiple_epics", "parent_mismatch", "stage_violation",
        "revision_rewritten", "unknown_reference", "key_invalid"),
    "architect": _ENVELOPE + _QUESTIONS + (
        "trigger_mismatch", "unknown_area", "constraint_id_mismatch", "option_mismatch", "duplicate_id",
        "assumption_id_used", "owner_field_set", "revision_rewritten", "stage_violation", "unknown_reference",
        "spec_invalid", "spec_base_invalid", "spec_change_failed"),
    "developer": _ENVELOPE + _QUESTIONS + (
        "kind_mismatch", "unknown_area", "not_ready", "ticket_mismatch", "ac_not_ready", "duplicate_id",
        "path_out_of_scope", "flag_missing", "case_clash"),
    "test-gen-api": _ENVELOPE + _QUESTIONS + (
        "not_ready", "kind_mismatch", "duplicate_id", "path_out_of_scope", "citation_missing", "cite_invalid",
        "unknown_reference", "case_clash"),
    **{f"reviewer/{t}": _REVIEWER for t in ("requirements", "architecture", "code", "tests", "pipeline")},
    "reviewer/ticket": _ENVELOPE + ("unknown_reference",),                      # ticket_review.py check
    "ticket-writer": _ENVELOPE + (                                              # ticket_list.py check
        "duplicate_id", "unknown_reference", "ac_id_mismatch", "ac_unplanned", "hold_invalid", "ticket_too_big",
        "order_invalid", "file_named", "review_too_big"),
}

# Reasons a role's code list names differently. Everything else is staff-core's common code.
ROLE_CODES = {
    # S-BA-058: one epic per run is a run-dependent limit (S-BA-037, -049). S-BA-064: a key the key
    # check fails.
    "analyst": {"multiple_epics": "ba.over_limit", "key_invalid": "ba.key_invalid"},
    # S-ARCH-055: an allocated ID that already exists; a cited ID missing at the base; a state the
    # agent can't set (S-ARCH-011).
    "architect": {"duplicate_id": "id_duplicate", "assumption_id_used": "id_duplicate",
                  "unknown_reference": "ref_unknown", "stage_violation": "status_invalid"},
    # S-QA-055: staff-qa cross-field rules (citations S-QA-007, -010; expected failures S-QA-009).
    "test-gen-api": {"citation_missing": "qa.output_rule", "cite_invalid": "qa.output_rule",
                     "unknown_reference": "qa.output_rule"},
    # S-ARCH-055 (finding ID not derived as in S-ARCH-033); S-DEVOPS-063 (S-DEVOPS-048).
    "reviewer/architecture": {"finding_id_invalid": "finding_invalid"},
    "reviewer/pipeline": {"finding_id_invalid": "finding_id_not_derived"},
}


def eval_unit(agent, review_type=None):
    """The eval unit (S-GEN-030) whose code list applies: `reviewer/<type>` for the shared reviewer."""
    if agent == "reviewer" and review_type:
        return f"reviewer/{review_type}"
    return agent


def record_code(unit, reason):
    """The code-list code for a whole-output refusal `reason` of eval unit `unit`."""
    return ROLE_CODES.get(unit, {}).get(reason, reason)
