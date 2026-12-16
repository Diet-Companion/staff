---
name: ticket-writing
description: How the ticket writer splits a feature into build tickets and words them. Covers fixing tickets on a later run, finding the pieces, sizing, ordering, the text of each field, and comparing the ACs with the accepted designs first. The harness preloads it for the ticket writer.
---

# Writing build tickets

Source: S-GEN-078, S-GEN-084, S-DEV-047 and S-DEV-048. The binding rules are in the agent's definition; this is how to work within them.

## 1. Compare before you split

Take the ACs one at a time. Note what must be true when it holds: the data it needs, what is stored, sent and shown, in which order, and what must not happen. Hold that against:
- every constraint of `sources.adrs`, then those of `sources.context.constraints`: can both hold at once?
- the interfaces: does an approved version carry every input and result the AC needs?
- the other ACs and the rules;
- the operator's decisions.

Then trace each result the AC asks for back to where it comes from. If a result needs a value, and an accepted design says that value isn't returned, kept or shown, the AC can't be built.

A conflict no source settles holds the AC. Most features have none or one. Before you hold anything, look for the sentence that settles it:
- **A source must say it.** "I read it as allowed" is your choice, not a source. If an AC holds only under a reading you chose, hold it, and don't put it under "Unsure".
- **Judge each AC by its own text.** Hold only those that can't hold as written. An AC on the same subject that the design can meet goes into a ticket, also while its neighbour is held.

## 2. Find the pieces

A ticket is **one behaviour the Owner could notice or an operator could check**, built through every layer it needs. Don't cut by layer, such as server first and screen later: the ACs describe the whole behaviour, and each AC is in one ticket only.

- **Keep linked ACs together** (`measures.links`): one rule's positive, negative and boundary cases go in one ticket. A rule that many ACs cite for different behaviours is no reason to merge those behaviours. When you split a link, let the later ticket wait for the earlier one, and say so in the summary.
- **Keep an error case with the behaviour it belongs to.**
- ACs of one requirement go in one ticket or in ordered ones.

## 3. Size

The Developer's PR may have at most 1,000 changed lines, tests included. A bigger one is dropped, and the whole run is lost. You can't see the code, so estimate from the ACs *(starting values, from merged PRs)*:
- **About 150 lines for each AC,** server, screen and tests together.
- **About 300 more** for each thing the product doesn't have yet: a screen or a new part of one, stored data, a call to an outside service, a kind of calculation.
- **Less** when ACs are small variations of one behaviour: count a group of those as one or two.

**Aim for 600 to 800 lines.** That is 3 to 5 ACs for most tickets, and 1 to 3 when the ticket brings something new. Over 900, split it by behaviour. Under 400, join it to a neighbour, unless it stands on its own. The limit in `measures.limits` is a ceiling, never a target.

When one AC alone is over the limit, leave it alone in its ticket and say so in `decision_summary`.

## 4. Order

- First the ticket that brings what the others stand on, as a behaviour of its own. Never a ticket that only prepares.
- Put a ticket in `after` only when this one can't be built or checked without it. Tickets that don't need each other don't wait.
- After each merge the product must work. Nothing half-finished is visible to the Owner without the summary saying so.

## 5. The fields

- **`title`:** the behaviour in plain words, at most 80 characters. No IDs.
- **`goal`:** one to three sentences. Who can do what after this ticket, and why it matters. Don't repeat the ACs.
- **`left_out`:** what a reader might expect here and shouldn't get, each in one line: the neighbouring ACs' behaviour that another ticket brings ("Undoing a change comes in a later ticket"), and what the requirement's scope leaves out when the two are easily mixed up. Two to five lines are enough.
- **`designs`:** the accepted designs whose constraints bind this ticket, and the interface version it uses. Only those, not every design of the feature.
- **`decisions`:** the operator comments that change what this ticket has to do. Leave out those that a design or an AC already states in full.

Use the product's own terms, from the requirements. Name a screen or a button as the ACs do. Never name how it is made.

| Not this | This |
| --- | --- |
| Add a `suggest_dinner` tool that calls the totals function | The Owner asks for a dinner that keeps the day on target, and gets one with its amounts |
| Store the marks in a new table | A mark is still there when the Owner opens the list again |
| Add unit tests for rounding | (nothing: the ACs say what must hold, and the Developer tests it) |

## 6. On a later run

When the input has `current_tickets`, you return the whole list again: every ticket that isn't merged or being built. Change as little as you can, because each change needs the operator's approval again.

- **Nothing wrong with it:** repeat the ticket with its number in `ticket` and every field word for word the same. Then it stays approved.
- **An open blocker:** read the finding and the source it cites, and decide for yourself whether it is right.
  - The ticket's text is wrong: fix that text, and nothing else.
  - The requirement or the design is wrong: hold the AC with an item.
  - The finding is wrong: leave the ticket as it is, and say why in `decision_summary`. The operator can overrule the reviewer.
- **Too big:** split it by AC. Use the Developer's groups and lines as a guide: they have read the code, and you haven't. One part keeps the number. A ticket with one AC stays as it is: say in `decision_summary` that the operator has to decide.
- **Edited by somebody:** take the edit as what the operator wants, unless it goes against a source. Put it into your fields.
- **Turned down:** the operator closed its PR. Look for the reason in their comments on the feature. Without one, keep the ticket and say so.
- **Smaller findings** are advice. Take one only when you change that ticket anyway.
- **ACs in no ticket yet,** such as held ones whose source was fixed: put them in a new ticket, or in a current one when they belong there and it stays small enough.
- A current ticket you leave out is dropped. Its ACs have to be somewhere else.

Start `decision_summary` with what changed and why, ticket by ticket. One line is enough for the tickets that stay the same.

## 7. Before you answer

Count the ACs in your tickets and holds against `measures.acs`. Read every ticket once as the Developer would: is it clear what is asked, what isn't, and what comes first? Then read it for any word that says how.
