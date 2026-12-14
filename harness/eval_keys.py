"""Key matching for eval scoring (S-GEN-041): how a spec key and an agent's key are compared. Stdlib only.

A key part matches after normalising: case folded, `_`, `-` and runs of whitespace read as one space,
outer space dropped. A two-part key (key_matches) also reads each word in the singular: a trailing `s` is
dropped from a word over 3 letters that doesn't end in `ss`, so `items` and `item` match (operator decision,
2026-12-04). Nothing looser: no other stemming, no fuzzy match. A spec may list aliases, other names a careful
writer could fairly use for the same thing; a match on an alias counts.

  norm(text)                                   the normalised form
  fold(text)                                   the normalised form, each word in the singular
  name_matches(value, name, aliases)           one part: value names `name` or one of its aliases
  key_matches(entity, attribute, want, alias)  two parts: (entity, attribute) names `want` or an alias pair

Key v2 (S-BA-064, S-BA-040 "Key match"): {entity, aspect, target_id?, rule?}. Aliases are other names for the
entity only (at most 6). An output key is a candidate for a spec key when its entity folds to the spec's
entity or an alias, its aspect is equal, and every target_id and rule the spec sets is equal; a field only
the output sets is ignored. A v1 key (it has `attribute`) is a candidate for nothing.

  ASPECTS                                      the 12 values of the requirement schema's aspect enum
  v2_misses(key, want, aliases)                the fields that keep `key` from being a candidate, or None for v1
  choose(key, entries)                         the one entry a v2 output key matches, or None (none, ambiguous)
"""
import re

_SEP = re.compile(r"[\s_-]+")


def norm(text):
    return _SEP.sub(" ", str(text or "").casefold()).strip()


def fold(text):
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                    for w in norm(text).split(" "))


def name_matches(value, name, aliases=()):
    return bool(norm(value)) and norm(value) in {norm(n) for n in [name, *aliases]}


ASPECTS = ("quality", "permission", "validation", "limit", "refusal", "calculation", "state", "create", "edit",
           "delete", "display", "persistence")


def entity_names(want, aliases=()):
    return {fold(n) for n in [want.get("entity"), *aliases]} - {""}


def v2_misses(key, want, aliases=()):
    """The set of fields among entity, aspect, target_id and rule that keep v2 `key` from being a candidate
    for spec key `want`; empty when it is one. None when `key` isn't a v2 key."""
    if not isinstance(key, dict) or "attribute" in key:
        return None
    out = set()
    if fold(key.get("entity")) not in entity_names(want, aliases):
        out.add("entity")
    if key.get("aspect") is None or key.get("aspect") != want.get("aspect"):
        out.add("aspect")
    out |= {f for f in ("target_id", "rule") if want.get(f) is not None and key.get(f) != want.get(f)}
    return out


def choose(key, entries):
    """The entry (each {key, aliases?}) the output key matches: its one candidate, or among several the one
    whose target_id and rule both equal the key's, set or not. None when there is none, or it is ambiguous."""
    cands = [e for e in entries if v2_misses(key, e["key"], e.get("aliases") or ()) == set()]
    if len(cands) == 1:
        return cands[0]
    exact = [e for e in cands if all(key.get(f) == e["key"].get(f) for f in ("target_id", "rule"))]
    return exact[0] if len(exact) == 1 else None


def key_matches(entity, attribute, want, aliases=()):
    """want and each alias are {entity, attribute}. Both parts must match the same pair."""
    got = (fold(entity), fold(attribute))
    return all(got) and got in {(fold(p["entity"]), fold(p["attribute"])) for p in [want, *aliases]}
