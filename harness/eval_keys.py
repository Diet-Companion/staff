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


def key_matches(entity, attribute, want, aliases=()):
    """want and each alias are {entity, attribute}. Both parts must match the same pair."""
    got = (fold(entity), fold(attribute))
    return all(got) and got in {(fold(p["entity"]), fold(p["attribute"])) for p in [want, *aliases]}
