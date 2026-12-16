"""The build-phase measures of a feature, for its ticket list (S-DEV-048, S-GEN-080, S-GEN-084). No model.

The ticket writer splits a feature by these, and its validator checks the list against them. They hold IDs and numbers
only, never text:
  acs      each ready AC the feature's ticket links that still has to be built, in the requirements' order, with its
           bytes, its requirement and the rules in its `cites`;
  built    the linked ACs left out, because a merged or open PR declares them `full`;
  links    the ACs that cite the same rule, for each rule with two or more of them. They go in one ticket, unless that
           is over the AC limit;
  sources  the bytes of each rule, ADR and interface version in the feature's scope;
  limits   the AC limit per ticket and the ticket review's input limit, read from their sources.

A PR declares ACs in its PR block (S-DEV-009). Only a block on a PR by the staff-engineering account or by an operator
counts. Withdrawing the declarations of a reverted PR (S-DEV-044) isn't built, so a reverted AC still reads as built.
A requirement that can't be read stops the run with `measures_unreadable`: no list is made without its links.
"""
import base64
import binascii
import json
import re

import review_selection as selection
from build_review_input import DEFAULT_MAX_BYTES
from common import HarnessError
from dev_contract_check import BLOCK_RE

ACS_PER_TICKET = 12                            # `developer.acs_per_slice`, the staff-engineering default (S-DEV-048)
AC_ID = re.compile(r"REQ-\d{3,}/AC-\d{3,}")
RULE_ID = re.compile(r"R-\d{3,}")


def declared(pulls, engineering_ids, operator_ids):
    """The ACs that a merged or open PR declares `full`."""
    out = set()
    for pr in pulls:
        author = (pr.get("user") or {}).get("id")
        if author not in engineering_ids | operator_ids or not (pr.get("merged_at") or pr.get("state") == "open"):
            continue
        for raw in BLOCK_RE.findall(pr.get("body") or ""):
            try:
                block = json.loads(base64.b64decode(raw, validate=True))
                out |= {a["ac"] for a in block["implements_acs"] if a["part"] == "full" and AC_ID.fullmatch(a["ac"])}
            except (binascii.Error, ValueError, KeyError, TypeError):
                continue                                                   # a block no check would accept declares nothing
    return out


def cited_rules(ac):
    """The rules in an AC's `cites`, and nowhere else."""
    cites = ac.get("cites") or []
    if not isinstance(cites, list) or not all(isinstance(c, str) for c in cites):
        raise HarnessError("measures_unreadable", "an AC's `cites` is not a list of IDs")
    return sorted({m.group() for c in cites for m in [RULE_ID.match(c)] if m})


def size(text):
    return len(selection.canonical(text).encode("utf-8"))


def measures(chosen, built):
    """`chosen`: review_selection.select() over the feature's own ticket. `built`: the ACs declared() gives."""
    scope = chosen["scope"]
    acs = [{"id": i["id"], "req": i["id"].split("/")[0], "bytes": size(i["text"]), "rules": cited_rules(i["text"])}
           for i in scope["acs"]]
    left = [a for a in acs if a["id"] not in built]
    by_rule = {}
    for a in left:
        for rule in a["rules"]:
            by_rule.setdefault(rule, []).append(a["id"])
    return {
        "acs": left,
        "built": [a["id"] for a in acs if a["id"] in built],
        "links": [{"rule": r, "acs": ids} for r, ids in sorted(by_rule.items()) if len(ids) > 1],
        "sources": {i["id"]: size(i["text"]) for kind in ("rules", "adrs", "interfaces") for i in scope[kind]},
        "limits": {"developer.acs_per_slice": ACS_PER_TICKET, "reviewer/ticket.input_bytes": DEFAULT_MAX_BYTES},
    }
