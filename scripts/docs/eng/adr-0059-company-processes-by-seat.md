title: ADR-0059: Company processes live in one data file and show on every seat
summary: One public data file lists the processes that run the house, each with its start, its end, the one seat that runs it, and its KPIs with the page where each is read. Four pages show it: the Processes page, the seat dashboards on Inside, the masthead tabs, and Mission Control. A KPI without a record behind it says so and has no number.
parent: decision-log
order: 59
adr: 59
status: accepted
created: 2026-12-15
labels: adr, decision, inside, seats, processes, kpi
owner: Stefan Coetzee
reviewed: 2026-12-15
review_by: 2027-03-15
type: explanation
---
## Context

The seats file says who holds each seat, which questions the seat asks, and which gates apply ([ADR-0032](doc:eng/adr-0032-masthead-from-a-seats-file)). It does not say which processes of the company a seat runs, or where the holder looks to see how a process is doing. On 2026-12-15 Stefan Coetzee asked for both on the Inside pages, in the context of each seat.

## Decision

**One file.** `inside/processes/processes.json` is the public copy of the process register. Each process names what starts it, what ends it, the one seat that runs it, the seats it works with, its state, and one to five KPIs. `scripts/build_processes.py` holds the contract and the rendering.

**One seat runs each process.** Other seats are listed under "works with". The masthead has no sales seat, so the chief marketing officer takes in a lead and the chief executive scopes it and agrees the contract.

**Three states.** "In use" means that the process runs on the work of the house today. "Designed" means that its steps are published or built into a module, and the page holds no record of a run. "Draft" means that the steps are being written down.

**A KPI has a source or says that it has none.** `measured` is true only when the linked page shows the figure today. Every other KPI reads "Not measured yet" on every page. The file has no field for a number, so no page built from it can show an invented one.

**Four places.** The [Processes page](/inside/processes/) holds the full list. The state band of each dashboard on [Inside](/inside/) and each seat's tab on the [masthead](/inside/masthead/) show the processes of that seat. [Mission Control](/inside/mission-control/) shows all of them in one table. This adds one block to the state band of [ADR-0049](doc:eng/adr-0049-seat-pane-grammar); the order of the bands does not change.

**The private register stays private.** Gaps, client and supplier names, and contract terms stay out of the file.

The states (in use, designed, draft) and the "Not measured yet" lines are public on purpose; the owner confirmed this on 2026-12-30.

## Consequences

A change of owner, state, or KPI source is one edit, then three builds: `build_processes.py`, `build_masthead.py`, and `build_inside_seats.py`. The Conformity checks job compares all four pages with the file.

Most KPIs after the first contact with a client are not measured yet. Each one needs a record before `measured` can become true.

The contract check confirms that a linked page exists. It cannot confirm that the page shows the figure; the author and the reviewer check that by hand.

Checks: `scripts/test_build_processes.py` holds the contract, the seat cut, and the wording of a KPI that is not measured.
