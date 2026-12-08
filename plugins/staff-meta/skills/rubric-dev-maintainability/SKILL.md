---
name: rubric-dev-maintainability
description: LLM-judge rubric (S-GEN-042) for the maintainability of one Developer change. Quality only; correctness is the scripts' job. Preloaded by the judge agent; the operator labels the calibration set against this same text.
criteria: [M1, M2, M3, M4, M5, M6]
---

# Rubric: maintainability of a Developer change

The item is one pull request by the Developer agent: its diff and the product's `AGENTS.md`. The product is
TypeScript: a Fastify backend, a React client and PostgreSQL.

The question is how much a careful maintainer would want changed before this code is easy to live with. It
is **not** whether the code works. Scripts already check behaviour, types, tests passing, AC citations,
scope and size. Never lower a level because you suspect a bug, and never raise one because tests exist.

Judge only what the diff adds or changes. Unchanged context lines are context. Deleting dead or duplicated
code counts in the change's favour. A large diff is not worse for being large.

## Levels

Each criterion gets one level:

- **good**: nothing a careful reviewer would comment on for this criterion.
- **acceptable**: at most minor points a reviewer might mention as a nit. None is worth holding the merge for.
- **poor**: at least one problem a reviewer would ask to fix before merging, because it makes the code harder
  to read, change or debug.

A criterion the diff gives nothing to judge on, such as M6 for a change with no tests, is good.

The change's overall level is its lowest criterion level. The harness computes it; you don't report it.

## Criteria

**M1 Readability.** Names say what things are. A function does one thing and fits in your head. Control
flow is direct. Comments explain why, not what.
Poor, for example: a long function that mixes parsing, rules and I/O; names like `data2`, `tmp` or
`handle`; nested ternaries; a comment that restates the code instead of a reason it needs.

**M2 Duplication and reuse.** Logic is written once. Helpers, types and layers that the diff shows exist are
reused, not re-implemented. Request and response types follow the IF-001 spec instead of being copied by
hand where a shared type exists.
Poor, for example: the same validation or mapping in two or more places; a second helper that does what an
existing one does.

**M3 Structure and boundaries.** Code sits where `AGENTS.md` puts it: the client talks to the backend only
through IF-001, the backend alone owns the database, queries go through the typed query layer, migrations
are forward-only files. New code follows the layout and patterns around it.
Poor, for example: SQL in a route handler; the client reaching around the API; a new pattern where an
existing one fits.

**M4 Error handling.** Failures surface with the error codes IF-001 names. Nothing is swallowed, logged and
ignored, or turned into a generic error. Edge cases are handled on purpose, not by accident.
Poor, for example: an empty `catch`; a `catch` that silently returns a default; an error code the spec
doesn't name.

**M5 Dead and speculative code.** No unused exports, parameters or branches. No commented-out code or debug
leftovers. No abstraction or option that nothing uses yet.
Poor, for example: a generic factory used once; a flag that is never read; a `console.log` left in.

**M6 Test maintainability.** Tests read as arrange, act, assert, and their names say which behaviour they
check. They use the shared support helpers, don't copy long setup blocks, don't depend on another test's
data or order, don't sleep, and don't assert on message wording.
Poor, for example: a long setup pasted into every test; a test that passes only after another one;
an assertion on an error message's text.
