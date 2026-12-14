"""The requirement key check (S-BA-064) and the `acs` replacement-record comparison. No model.

Both compare requirement files at a PR's head with its merge base, never the base tip, so ACs merged
elsewhere after the PR branched never look added or retired (S-DEVOPS-020). Only requirements/** is
read (S-BA-011): ARCH's own two-part keys are never checked here.

Key check, for each AC, question and assumption the PR adds (an ID absent at the merge base):
  key.v1_added          the key is v1 ({entity, target_id, attribute}); everything added is v2
  key.unknown_entity    an AC's (or a confirmed or rejected assumption's) entity is not a term of
                        the product-core glossary or of the `terms` of a live requirement at the head
  key.entity_pending    the same for a question or an open assumption: reported, passes
  key.rule_uncited      an AC's key.rule is not in its cites
Names are compared after eval_keys.fold (case, separators, plurals), the one fold the eval scorer uses.

Replacement record (S-BA-064), per requirement file: the union of the `acs` of the revision entries
the PR adds must equal the ACs the PR retires (active at the merge base, retired at the head) and the
AC IDs it adds. A mismatch, or no `acs` on a PR that retires or adds ACs, is lifecycle.acs_mismatch.
A file the PR creates counts every AC as added.

  check_keys(base_reqs, head_reqs, glossary_terms)   -> [finding]
  check_acs(base_reqs, head_reqs)                     -> [finding]
  glossary_terms(product_core_text)                   -> [term]
  replacement_for(req, old_ac_id)                     -> new AC ID or None (S-QA-059 pairing)
A finding is {"code", "path", "id", "message", "blocking"}.
"""
import re

from eval_keys import fold

GLOSSARY_HEADING = re.compile(r"(?m)^##\s+Glossary\s*$")
GLOSSARY_TERM = re.compile(r"(?m)^\s*[-*]\s+\*\*(.+?)\*\*")
PENDING_OK = {"question", "open assumption"}


def glossary_terms(text):
    """The bold terms of the product-core glossary section: `- **Term**: definition`."""
    m = GLOSSARY_HEADING.search(text or "")
    if not m:
        return []
    rest = text[m.end():]
    nxt = re.search(r"(?m)^##\s", rest)
    return GLOSSARY_TERM.findall(rest[:nxt.start()] if nxt else rest)


def is_v1(key):
    return isinstance(key, dict) and "attribute" in key


def vocabulary(head_reqs, glossary):
    """Folded names an entity may use: the glossary and the `terms` of every live requirement."""
    names = {fold(t) for t in glossary}
    for req in head_reqs.values():
        if req.get("status") == "retired":
            continue
        names |= {fold(t.get("term")) for t in req.get("terms") or [] if isinstance(t, dict)}
    names.discard("")
    return names


def _items(req):
    """(kind, item) for every AC, question and assumption of a requirement."""
    for ac in req.get("acceptance_criteria") or []:
        yield "AC", ac
    for q in req.get("questions") or []:
        yield "question", q
    for a in req.get("assumptions") or []:
        yield ("open assumption" if a.get("status", "open") == "open" else "assumption"), a


def _ids(req):
    return {item.get("id") for _, item in _items(req)}


def finding(code, path, item_id, message, blocking=True):
    return {"code": code, "path": path, "id": item_id, "message": message, "blocking": blocking}


def check_keys(base_reqs, head_reqs, glossary):
    names = vocabulary(head_reqs, glossary)
    out = []
    for path in sorted(head_reqs):
        req = head_reqs[path]
        before = _ids(base_reqs.get(path) or {})
        for kind, item in _items(req):
            item_id = item.get("id")
            if item_id in before:
                continue
            key = item.get("key")
            if not isinstance(key, dict):
                continue  # the schema check reports a missing key
            if is_v1(key):
                out.append(finding("key.v1_added", path, item_id,
                                   f"{kind} {item_id} is added with a v1 key; added items use key v2 "
                                   "{entity, aspect, target_id?, rule?} (S-BA-064)"))
                continue
            entity = key.get("entity")
            if fold(entity) not in names:
                if kind in PENDING_OK:
                    out.append(finding("key.entity_pending", path, item_id,
                                       f"{kind} {item_id}: entity '{entity}' is not in the glossary or any "
                                       "live requirement's terms yet (reported, passes)", blocking=False))
                else:
                    out.append(finding("key.unknown_entity", path, item_id,
                                       f"{kind} {item_id}: entity '{entity}' is not in the glossary or any live "
                                       "requirement's terms; add the term to `terms` first (S-BA-064)"))
            if kind == "AC" and key.get("rule") and key["rule"] not in (item.get("cites") or []):
                out.append(finding("key.rule_uncited", path, item_id,
                                   f"AC {item_id}: key.rule {key['rule']} is not in its cites (S-BA-064)"))
    return out


def replacement_for(req, old):
    """The AC that replaces retired AC `old`, by the S-QA-059 pairing, or None (fail-safe).

    The retiring entry is the one revision entry whose acs.retired lists `old`; none, or more than one,
    names no replacement, as does an entry without `acs` (every entry before key v2). One retired and
    one added pair; otherwise `old` must be the only AC of its `kind` in acs.retired, and the replacement
    the only one of that kind in acs.added. Never by key, which several ACs may share (S-BA-064)."""
    entries = [r for r in req.get("revision") or []
               if isinstance(r, dict) and isinstance(r.get("acs"), dict) and old in (r["acs"].get("retired") or [])]
    if len(entries) != 1:
        return None
    retired, added = entries[0]["acs"].get("retired") or [], entries[0]["acs"].get("added") or []
    if len(retired) == 1 and len(added) == 1:
        return added[0]
    kinds = {ac.get("id"): ac.get("kind") for ac in req.get("acceptance_criteria") or [] if isinstance(ac, dict)}
    kind = kinds.get(old)
    if kind is None or sum(kinds.get(i) == kind for i in retired) != 1:
        return None
    same = [i for i in added if kinds.get(i) == kind]
    return same[0] if len(same) == 1 else None


def _ac_status(req):
    return {ac.get("id"): ac.get("status", "active") for ac in req.get("acceptance_criteria") or []}


def check_acs(base_reqs, head_reqs):
    out = []
    for path in sorted(head_reqs):
        head, base = head_reqs[path], base_reqs.get(path) or {}
        then, now = _ac_status(base), _ac_status(head)
        added = {i for i in now if i not in then}
        retired = {i for i, s in now.items() if s == "retired" and then.get(i, "active") == "active" and i in then}
        old_entries = base.get("revision") or []
        new_entries = [r for r in head.get("revision") or [] if r not in old_entries]
        records = [r["acs"] for r in new_entries if isinstance(r, dict) and isinstance(r.get("acs"), dict)]
        if not added and not retired and not records:
            continue
        rec_added = {i for r in records for i in r.get("added") or []}
        rec_retired = {i for r in records for i in r.get("retired") or []}
        rid = head.get("id")
        if not records:
            out.append(finding("lifecycle.acs_mismatch", path, rid,
                               f"{rid}: the PR retires {sorted(retired)} and adds {sorted(added)}, but no new "
                               "revision entry carries `acs` (S-BA-064, Replacement record)"))
            continue
        problems = []
        if rec_added != added:
            problems.append(f"acs.added {sorted(rec_added)} but the PR adds {sorted(added)}")
        if rec_retired != retired:
            problems.append(f"acs.retired {sorted(rec_retired)} but the PR retires {sorted(retired)}")
        if problems:
            out.append(finding("lifecycle.acs_mismatch", path, rid,
                               f"{rid}: " + "; ".join(problems) + " (S-BA-064, Replacement record)"))
    return out
