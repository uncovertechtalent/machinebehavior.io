title: ADR-0061: The CFO seat gets a finance desk that shows a sample company in public
summary: The chief financial officer's dashboard opens with a desk that answers what cash is needed and when, what each month costs, and how long the cash lasts. One script draws it from one figures file. The public page reads an invented sample company; a real company keeps its file private and builds the same page from it. A check refuses a public file that is not plainly a sample.
parent: decision-log
order: 61
adr: 61
status: accepted
created: 2026-12-16
labels: adr, decision, inside, seats, finance, privacy
owner: Stefan Coetzee
reviewed: 2026-12-16
review_by: 2027-03-16
type: explanation
---
## Context

The chief financial officer's lens has three questions ([ADR-0032](doc:eng/adr-0032-masthead-from-a-seats-file)): what does it cost and over which period, what cash does it need and when, and is every figure dated and sourced. The seat's signal was the cost dashboard, which covers the cloud bill and the coding agent's plan. Read on 2026-12-16, nothing on the seat answered the second question, and the first only for those two suppliers. The CTO powersuit has the same gap on record: [its issue 41](https://github.com/uncovertechtalent/cto-powersuit/issues/41) says that no skill shows how many weeks of cash a company has. [ADR-0049](doc:eng/adr-0049-seat-pane-grammar) named the seat's lens questions, each with a number and a source, as a next step.

Inside is a public demo of an intranet ([ADR-0016](doc:eng/adr-0016-demo-banner-and-access-model)). Payments, balances, and supplier terms are restricted in any company, and this page has no sign-in. A desk with real figures therefore cannot stand here.

## Decision

**One desk, one file.** `inside/finance/desk.js` draws the desk from one JSON file: three answers, the steps that wait for a person, a 26-week line with cases to tick, the dated payments, the monthly costs, and what is not known yet. A file may also hold a fixed-price engagement, and the desk then shows what it leaves after a partner's days; the sample has none. The balance, every dated payment, every monthly line, and the engagement have a source, and an estimate says so. A case is an assumption and carries a note in place of a source. The script sends no request except for its file, and what a reader types into the cash field stays in the page.

**The public file is a sample.** `inside/finance/sample.json` holds an invented software company of 12 people, and the desk says so in its first line. The cost dashboard stays beneath it with the real cloud bill.

**A real file stays out.** A company that uses the desk keeps its figures where its other restricted records are. `python3 scripts/build_finance.py --page FIGURES.json OUT.html` checks that file and writes one self-contained page. The command refuses a path inside any checkout of this repository, for the file and for the page, and prints no name and no amount. A private repository is a fine place for both. A file whose cash part is null draws no balance, no field for one, and no answer on how long the cash lasts, so a company can give some readers the payments without the cash. Such a copy also leaves its cases and its engagement empty.

**The check that keeps it so.** `scripts/build_finance.py --check` refuses the public file unless it says sample, carries the sample company's name and note, and names a sample source wherever the contract asks for one. It also refuses any other file in `inside/finance/` and any text with a private pattern. `scripts/build_inside_seats.py` runs the same check, so both the Conformity checks job and the deploy job stop on it.

**Place in the pane grammar.** The desk opens the signal band of the seat, and the cost dashboard follows it. The band still holds one Grafana frame. This widens one rule of that record: besides the frame, a signal band may hold a widget of this site that the browser draws from a committed file, and not only numbers written at deploy. The desk needs a script; without one the page links the figures file.

## Consequences

A reader sees the whole desk and can try it, and no company's money is on the page. The same script and the same contract can move into the powersuit's finops module, where a client fills in its own file; that is a separate change in that repository.

The check proves that a file is labelled as a sample. It cannot prove that the numbers are invented, so a person still reads every change to the sample. The sample's dates are fixed, and the desk states the date they belong to.

The desk counts money in and out on its date. A payment whose date has passed stays in the file until it is settled, and counts on the next day. Money owed to the company that is late or on hold does not count until it arrives, so the line errs on the careful side. A monthly line counts on the first of the month unless it names its day. It does no bookkeeping, no tax return, and no forecast of sales, and it handles euros only.

Checks: `scripts/test_build_finance.py` holds the contract and the refusals, and `scripts/test_finance_desk.mjs` holds the sums.
