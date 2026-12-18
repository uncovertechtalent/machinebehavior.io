---
title: ADR-0062: A stale powersuit pin keeps one open issue on the board
summary: On main, a workflow job keeps one open issue while the site pins a CTO powersuit release older than the newest tag, and closes it when the pin moves, using the workflow token and no stored credential. It closes the gap ADR-0057 left, where a stale pin with no pull request open showed only as a warning on green runs.
parent: decision-log
order: 62
adr: 62
status: accepted
created: 2026-12-18
labels: adr, decision, powersuit, ci, board
owner: Stefan Coetzee
reviewed: 2026-12-18
review_by: 2027-03-18
type: explanation
---
## Context

[ADR-0057](doc:eng/adr-0057-powersuit-release-warns-on-main) stopped a newer powersuit tag from turning the main commit red. Before it, from 30 October to 11 December 2026, 26 runs on main were red only for this reason, and every one of them deployed; one stretch, a pin at v0.4.0 behind v0.5.0, stayed red for 26 days. Since ADR-0057 a stale pin fails every pull request and prints a warning on the green push, manual and weekly runs.

ADR-0057 named the gap it left: a warning on a green run notifies nobody, so a stale pin with no pull request open can sit unnoticed. It rejected a bot that opens the pin pull request, because that needs a stored credential, and left a notification for later.

## Decision

- A job in the Conformity workflow, on `main` only (push, manual and weekly runs), keeps one open issue while `site/powersuit.yml` pins a release older than the newest `v*` tag of the powersuit repository. A newer tag since the issue was opened updates its title and text. When the pin is the newest release, the job comments and closes the issue.
- The job uses the workflow token with `issues: write` for this job only. No credential is stored; an issue opened with the workflow token starts no workflow, so it cannot loop.
- The issue carries the labels `type: chore` and `area: site`, so it shows on the [board](/inside/board/) with its text.
- The job finds its issue by a marker in the body and the workflow's own author. An issue a person opened is never touched.
- When the tags cannot be read, nothing changes: a read error is no proof that the pin moved.
- The job is `continue-on-error`. A failed call never turns the run red, which would undo ADR-0057.

The pin itself still moves only through a pull request that bumps `site/powersuit.yml` and rebuilds, checked by a person, as under [ADR-0030](doc:eng/adr-0030-powersuit-pages-from-the-release).

## Consequences

- A stale pin is visible on the board within one run on `main`, and the weekly run catches it when nothing is merged.
- The issue closes itself after the bump, so it needs no cleanup.
- The repository now writes issues from a workflow. The scope is one job, one repository, and issues only; the script edits only its own issue.
- `scripts/test_powersuit_pin_issue.py` covers when the issue opens, follows a newer tag, closes, and that only the workflow's own issue is touched.
