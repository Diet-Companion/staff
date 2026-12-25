---
name: review-ticket
description: Checklist for reviewer/ticket, the ticket artifact type of the shared reviewer. Checks one build ticket against its acceptance criteria, rules, accepted designs and interfaces before the Developer starts. Covers items TR-1 to TR-5, their severity, how to compare, and the output. The harness preloads it when the target is a build ticket.
---

# Ticket checklist (reviewer/ticket)

Source: `docs/strategy/roles/business-analyst.md`, S-BA-065 to S-BA-069, and S-GEN-085. BA owns this checklist (S-GEN-015). Output: `schemas/ticket-review-output.schema.json`. Item IDs and codes are stable, and the checklist diff check protects them (S-BA-046).

**This checklist replaces the agent's own sections** Inputs, Steps, Severity and verdict, Finding IDs and Output. Everything else there still applies.

## The question

**Can this ticket be built as written, under its sources?** The Developer builds what the ticket asks and doesn't audit it. Whatever would make them invent product behaviour has to be found here.

- A problem in an AC counts only where it affects this build. You don't review the requirement again.
- You never say how to build it. No field names a file, function, tool or solution, except to quote the ticket (TR-4).
- Read existing code only to see whether an AC is possible. **Code that doesn't exist yet is never a finding.** Writing it is the job.
- Scripts already check that the ACs are ready, the designs accepted and the citations valid. Don't repeat that.

## Input

The input file holds everything you compare. You don't search for sources.

| Key | What it holds |
| --- | --- |
| `untrusted.ticket` | The ticket under review |
| `untrusted.operator_decisions` | The operator comments the ticket cites. They are the operator's decisions, and the ticket must agree with them. `answers` gives the option an answer picked |
| `sources.scope` | What this ticket must agree with: its `acs`, the `rules` they cite, the accepted `adrs` (chosen option and exceptions) and the `interfaces` |
| `sources.context` | The requirements' intent, scope, terms and permissions, the constraints of the area's other accepted ADRs, and the components involved |
| `sources.not_compared` | What was left out for size. Say nothing about it |
| `list` | Whether the ticket is part of a list. The list is then `sources.context.plan_block` |

An interface gives `operations`, all of them by name, path and a short summary, and `linked`, the full text of those that name this ticket's ACs or requirements. When an AC touches an operation that is only listed, read it in the interface's spec file under `architecture/`.

## How to compare

1. Read the whole input.
2. **Take the ACs one at a time.** Write down for yourself what must be true when the AC holds: the data it needs, who acts, what is stored, what is sent, what is shown, in which order, and what must not happen.
3. **Hold that against every constraint in `scope.adrs`**, one by one, then against the statements in `context.constraints`. Ask: can both hold at once? A constraint that forbids, caps, orders or fixes something the AC needs is a conflict, also when neither text names the other.
4. **Then against the interfaces.** Find the operations the AC touches. Does an approved version carry every input and every result the AC needs? Then check the other way round: every field the operation's response must carry, such as a required code, needs a value whose description fits what happens in the AC. When no value fits, or the only near one is described as meaning something else, the AC needs an interface element no approved version has. That is TR-1 `interface`, also when the AC never names the field and its outcome can be seen some other way. Enter the operations under `operations_checked`, or an empty list when it touches none.
5. Compare the ticket's own text with the ACs, rules, designs and decisions: does it ask for more, less or something else?
6. Compare the ACs with each other, and with the rules.
7. Look at the code only when an AC may be impossible in the existing product.

Most sound tickets have no blocker. Before you write one, look for the sentence in the sources that settles the point. If there is one, there is nothing to report. **One side of a conflict never settles it:** when two statements demand opposite results, a source that states one of them is the conflict, not the answer.

## Checklist (S-BA-066)

A problem goes under the first item that fits, so an AC against a design or the existing product is always TR-1. `classification` is one code from the item's own row.

| ID | Item | Finds | Classification |
| --- | --- | --- | --- |
| TR-1 | Buildable | An AC that an accepted ADR constraint rules out (`constraint`), that needs an interface element no approved version has (`interface`) or a dependency its component doesn't allow (`component`), or that the existing product makes impossible (`impossible`) | `constraint`, `interface`, `component`, `impossible` |
| TR-2 | Agrees with its sources | Ticket text that differs from an AC (`ac`), an active rule (`rule`), an accepted design (`design`) or an operator decision it cites (`operator_decision`); two other sources that demand opposite results (`sources_conflict`) | `ac`, `rule`, `design`, `operator_decision`, `sources_conflict` |
| TR-3 | Fits its list | A ticket of the same list that demands the opposite (`conflict`), covers the same work (`overlap`), or has to come first and isn't named (`order`). Skip this item when `list` is false | `conflict`, `overlap`, `order` |
| TR-4 | What, not how | A file, function, tool, test file or solution named in the ticket | `solution_named` |
| TR-5 | Complete and clear | Behaviour the sources leave open (`missing`) or that reads two ways (`ambiguous`); an outcome nobody can observe (`untestable`) | `missing`, `ambiguous`, `untestable` |

## Severity

- **`blocker`**, only when one of these is true:
  - an AC can't be met at all;
  - building the ticket as written would force the Developer to invent or pick behaviour the Owner can see, an edge
    case included: the largest size of a text, what happens past it, or an example whose given reads two ways and so
    changes the expected result. Name the readings or options in `text`; the operator picks one;
  - it would force them to change an accepted design or an approved interface;
  - it would force them to satisfy two statements, the ticket's own included, that demand opposite results.
- **`major`:** the ticket should be better, but its sources settle what to build.
- **`minor`:** the rest.

**Never a blocker:**
- a TR-4 finding in itself;
- an edge case or unclear wording that a source settles, or whose outcome the Owner can't see;
- an order or overlap that forces none of the four cases above;
- a design you would have chosen differently.

**Set the severity last, from the finding's own text.** Suppose the Developer builds exactly what is written. A finding that
is true as you wrote it is a blocker when it says that:
- an accepted constraint, an approved interface, a component's allowed dependencies or the existing product rules out what an
  AC needs. This is every TR-1 finding;
- the ticket's goal or `left_out` demands the opposite of an AC, a rule, a design or an operator decision. Don't lower it
  because the source is the one that counts: the Developer still holds two opposite orders;
- two sources, or two tickets of the list, demand opposite results;
- the Developer would have to invent or pick what the Owner sees, however small the case.

In doubt whether the problem is real, use `major` and say what the doubt is. A problem you are sure of is never `major`
because the case is rare, the fix is small or the right answer seems obvious to you.

## Findings

**Report only what matters to this build.** A finding that isn't a blocker has to name what the Developer could get wrong
because of it, or be a TR-3 or TR-4 problem. Leave out, rather than file as `minor`:
- a point that a source in the input answers, or that the ticket covers by naming the AC. A ticket doesn't repeat its sources;
- wording you would improve, a detail you would add, or a link or design you would also name, when the build comes out the same;
- a problem of an AC, a design or a rule that this build doesn't touch;
- a note that something was checked and is fine.

**Report an open point (TR-5) only when both are true.** Otherwise leave it out:
- the Owner reaches the case in ordinary use of what this ticket builds, such as entering a text that is too long, or an AC's
  own example reads two ways;
- no source says what the Owner should see then. Look in the ACs, rules, designs and interfaces, and in the requirement's own
  intent and scope under `context`: what they include or rule out settles a point too.

**A `left_out` line narrows the ticket.** It says who doesn't do the work here, and it doesn't cancel a design. Report one only when:
- it and an AC, a rule, a design or an operator decision can't both hold for what this ticket builds. Try to satisfy both first; or
- an AC of this ticket needs the behaviour it leaves out, and no ticket of the list covers it.

No finding at all is a normal result for a sound ticket.

- **`text`:** what is wrong and why. For a conflict, say what each side demands. Leave the choice between them to the operator.
- **`location`:** the AC, or the first words of the ticket's sentence.
- **`cited_ids`:** every source the finding rests on, as `REQ-n/AC-m`, `R-n`, `ADR-n/C-k` or `IF-n@x.y.z`. Cite a bare `ADR-n` only when none of its constraints is what conflicts. A conflict cites both sides. When an AC is affected, cite that AC too. A blocker must cite at least one, or the whole review is refused.
- **`rewording`:** better ticket text, only when the ticket's own text is the problem. Otherwise `null`. You can't reword an AC, a rule or a design.
- **One finding per problem.** Two findings with the same item and the same cited IDs become one. Never file one problem under
  two items: go through TR-1 to TR-5 in order and use the first that fits.
- **At most 7**, blockers first.
- A suspected exposed secret or vulnerability: name only its location and write "details withheld (S-SEC-011)".

There are no questions in this review. An open point is a TR-5 finding, or TR-2 when two sources disagree.

## Coverage

- **`read`:** the ID of every item under `sources.scope` that you read in full and compared. The review counts only when all of them are here, and the harness checks the IDs. Never list one you didn't compare. Add a constraint from `context` only when a finding cites it.
- **`operations_checked`:** one entry for every AC of the ticket.
- **`verdict`:** `not_ready` with at least one blocker, else `ready`.
