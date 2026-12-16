---
title: ADR-0060: Functions fold under the existing seats until a split is needed
summary: A company function with no seat of its own sits under an existing seat, with a written condition that splits it off. The chief information officer's work sits under the chief AI and technology officer, the data officer's under the chief knowledge officer, and privacy under the chief executive. A formal data protection officer is never folded.
parent: decision-log
order: 60
adr: 60
status: accepted
created: 2026-12-16
labels: adr, decision, inside, masthead, seats, privacy, data
owner: Stefan Coetzee
reviewed: 2026-12-16
review_by: 2027-03-16
type: explanation
---
## Context

The masthead has seven seats and one holder ([ADR-0032](doc:eng/adr-0032-masthead-from-a-seats-file), [ADR-0053](doc:eng/adr-0053-chief-marketing-officer-seat)). Three more functions came up in one day: a chief information officer for the systems the company itself runs on, a data officer, and a privacy officer. A seat for each would give ten seats to one person, and the page would show an organisation that does not exist. Leaving them out hides work that someone has to do.

On 2026-12-16 Stefan Coetzee decided: with one person every function is one job, two people can split the seats, and a future seat sits under an existing one until a split becomes necessary.

## Decision

**A function is fixed; a seat is how people share the functions.** Each seat in `inside/masthead/seats.json` gains the key `functions`: a list, empty for most seats, of rows with a `name`, a `what`, and a `split`. The `split` is the condition that turns the function into a seat of its own. The contract check refuses a function without one, and a function that sits in two seats.

| Function | Seat | Becomes its own seat when |
|---|---|---|
| Chief information officer (CIO) | Chief AI and technology officer | Another person runs the internal systems, or that work keeps delaying the product |
| Data officer | Chief knowledge officer | Client data arrives in volume, or more than one team depends on the same data |
| Privacy | Chief executive | A client or the law requires a named person, or requests arrive faster than the holder can answer them |

**CTO and CIO.** The chief AI and technology officer owns what the company builds and ships. The CIO function owns what the company runs on: accounts and access, files and mail, code hosting, network, devices, backup and recovery, and the choice of each tool with a way out of it.

**One role is never folded.** A formal data protection officer may have other duties only if they cause no conflict of interests ([GDPR Article 38(6)](https://eur-lex.europa.eu/eli/reg/2016/679/oj)). A person who decides how personal data is used would be checking their own decisions. The privacy function under the chief executive is the daily work and does not carry that title. If the law or a client requires the role, it goes to someone outside these seats.

**Where it shows.** The masthead lists a seat's functions above its machinery. The seat's dashboard on [Inside](/inside/) lists them in the state band, between the lens questions and the counts. This replaces the content of the state band in [ADR-0049](doc:eng/adr-0049-seat-pane-grammar); the rest of ADR-0049 stands. No seat, area, request form, or tab is added: a request about a function goes through the form of its seat.

## Consequences

The page shows who does the work today and what would change that. A second person takes seats by a changed `holder`, and a function becomes a seat through its own decision record.

The conditions are read by a person. No code watches them, so each review of this record asks whether one has been met.

A company that uses the same file can fill in its own names and see which functions nobody holds. The contract is this site's own; the CTO powersuit does not ship it.

While adding the tab styles, one gap surfaced: the chief marketing officer's tab on the masthead had no style rule since ADR-0053, so choosing it showed an empty page. The rule is added, and a test now requires the rules for every seat.

Checks: `scripts/test_build_masthead.py` holds the contract, the three functions, and the tab rules; `scripts/test_build_inside_seats.py` holds the place of the block. Steps and the contract: [Masthead page](doc:eng/masthead).
