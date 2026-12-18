title: ADR-0063: Every seat dashboard opens its queue band with a seat board, real cards first and a sample beside them
summary: Each of the seven seats on the Inside landing page gets a board of cards in its queue band, and the chief executive's seat gets the holder's board, what waits for the person across all seats. The real cards come from public records only and open first; invented sample cards sit behind a switch. A pull request reaches Approve only when it is ready, reviewed on its current head, and green, and security work shows only once it is closed.
parent: decision-log
order: 63
adr: 63
status: accepted
created: 2026-12-18
labels: adr, decision, inside, seats, dashboards, privacy
owner: Stefan Coetzee
reviewed: 2026-12-18
review_by: 2027-03-18
type: explanation
---
## Context

[ADR-0049](doc:eng/adr-0049-seat-pane-grammar) gave every seat dashboard four bands in one order, and its queue band says what needs the seat: the decisions waiting, the items not done, the house ledger, and on the publisher's seat the pipeline. Each is a list of rows. None of them answers the question a person brings to the page first: what waits for me, and what is moving. The holder runs the house from a private board of cards with seven lists (Now, This week, Yes or no, Approve, When you like, Coming, Done). That board is private and stays so.

A mockup of a public board per seat was shown on 2026-12-18. The holder picked it, with both views and the real view as the default: the board on each of the seven seats of `inside/masthead/seats.json`, the holder's board on the chief executive's seat, the CIO and security cards on the CTO seat with a tag, the names "seat board" and "the holder's board", and both data views with a switch, the real view first.

Three facts shaped the build. The cockpit (`inside/cockpit/cockpit.json`, [ADR-0031](doc:eng/adr-0031-cockpit-from-public-github-issues)) keeps one area per item, the first area label in page order, and no pull request state. The seats file gives some areas to two seats: delivery to the CTO and the publisher, knowledge to the publisher and the chief knowledge officer, AI to the CTO and the chief marketing officer. And security work in progress is not public, while [ADR-0060](doc:eng/adr-0060-functions-fold-under-seats) folds the CIO and security functions into the CTO seat, which has no public seat of their own to show them on.

## Decision

**A board opens each queue band.** `scripts/build_inside_seats.py` writes it as the first block of the queue band, below the signal, from two files with one card contract (`scripts/build_boards.py`). A card has a list, a title, up to four lines, and optional tags. It opens as a details element, so it works with the keyboard and without a script.

**The lists.** Every seat other than the chief executive's has In work, Waits for the person, and Done. The CTO and the publisher, the two seats that open pull requests, also have Approve. The holder's board keeps all seven lists of the private board in the sample view. In the real view it has only the four that public records can fill: Yes or no, Approve, Coming, and Done; Now, This week, and When you like come from the private board, and the board says so.

**Two views, real first.** `inside/boards/sample.json` is committed: invented cards for Sample company, the invented company of the finance desk, marked `sample: true` as its file is ([ADR-0061](doc:eng/adr-0061-finance-desk-sample-in-public)), and every sample card shows "sample". `inside/boards/real.json` is written by the deploy job and never committed, as the board's issue snapshot is. Both views are in the markup, the one that opens first in front; `inside/seat-boards.js` shows one at a time and reveals the switch, so without a script both read in order. The real view opens first. A seat whose real view has no card opens on the sample, with a line that says why. A page built without `real.json`, as the committed copy is, says in its real view that it has no real card.

**Where a card comes from.** The real cards come from three public sources: the cockpit's issues and pull requests, which carry an area label and come from the owner's account or its collaborators; the house ledger's records with the label public ([ADR-0050](doc:eng/adr-0050-house-ledger-and-publishing-pipeline-from-the-vault)); and the publishing pipeline, which goes to the publisher's seat only. The deploy step reads what the cockpit does not keep, all of it public: whether an open pull request is a draft, whether a change review names its current head, whether the checks on that head are green, and whether an open item has a security label. Each real card names its source and links it: the issue or pull request, the ledger on the board page, or the published piece.

**Where a card goes.** An item sits on every seat whose areas hold its area, as the queue band already places it, so a delivery item shows on the CTO and the publisher seats. An item with two area labels has one area in the cockpit, the first in page order, and is placed by that one. On the holder's board an item shows once, tagged with the first seat in masthead order that holds its area. An item in the operations area carries the tag CIO and an item in the security area or with a security label carries the tag security, because the seats file ties no function to an area.

**Approve is narrow.** A pull request goes to Approve only when it is ready (not a draft), a change review names its current head in its footer, posted from the owner's account or one of its members or collaborators, or by the review workflow, and every check on that head is done and passed, neutral, or skipped (the review workflow skips until its key is set), with at least one passed. Anything else open stays in In work on its seat and goes to Coming on the holder's board. A seat without an Approve list shows an approvable pull request under Waits for the person. A decision issue goes to Waits for the person on its seat and to Yes or no on the holder's board.

**Security work shows only when it is closed.** An open item with the area security or a security label shows on no board. Once closed, it shows in Done with its tag. The rule covers the boards. The rows of the queue band and the cockpit still list the open issues of the security area, which are public on GitHub; applying the same rule there is a change of its own.

**What a card never holds.** A ledger card never carries the record's id. A card whose text holds a private pattern of the vault exports (a private address, an e-mail, a home path, a private host), a tracker id, or a price is held back, never rewritten, and the holder's board counts the cards held back. The sample file fails its contract on any of these.

**What CI can prove and what it cannot.** The tests in `scripts/test_build_boards.py` prove the rules above on fixtures, and the Conformity checks job proves that the committed sample keeps the contract. CI cannot prove that a real card holds no name of a person or a client: the private-terms list stays on the owner's machine. The GitHub titles on a card are public at their source already, and the ledger titles are gated by their public label at export and by the owner's pre-push check; the owner's dry run with `--private-terms` runs on the sample and on a real snapshot before a push.

## Relation to the open drafts

The draft for ADR-0058 ([pull request 356](https://github.com/uncovertechtalent/machinebehavior.io/pull/356)) reworks the same landing page as a game hub, and the draft for ADR-0059 ([pull request 357](https://github.com/uncovertechtalent/machinebehavior.io/pull/357)) adds a processes page per seat. This record adds a generated block to each dashboard and its styles in the page's head, using the shared design tokens. The two drafts and this one do not depend on each other; whichever merges later rebases on a page that has the other.

## Consequences

Every seat opens its queue band with cards a person can scan, the real ones first, and the holder's board shows across all seats what waits for the person. The board is as fresh as the last deploy, like the rest of the page, and says when it was built. A failed read, a card that breaks the contract, a cockpit older than an hour (its read in the same run failed), or an open item that GitHub no longer lists as open writes no real file, and the page keeps its committed copy without real cards. The deploy job gains one read step and three read permissions on this repository (pull requests, checks, statuses). Read on 2026-12-18, the real view held 163 cards on the seven seats and none in Approve, since no pull request was ready, reviewed on its head, and green. The chief marketing officer's seat is not empty, because the seats file gives it the AI area and the AI items land there, as in its queue band. A seat whose areas hold no public record opens on the sample until one does. Cards for the CIO and security functions will move when those functions get seats of their own ([ADR-0060](doc:eng/adr-0060-functions-fold-under-seats)).
