title: Software delivery lifecycle
summary: The stages a change moves through on machinebehavior.io, from request to a live page and back, with the entry and exit criteria, the owner and the record of each stage, and the stages with no practice yet.
order: 15
created: 2026-10-11
updated: 2026-12-18
labels: sdlc, process, delivery
owner: Stefan Coetzee
reviewed: 2026-10-12
review_by: 2027-01-10
type: reference
---
Every change to machinebehavior.io moves through the stages below, in this order. The site serves readers, so a stage that fails lets a reader see a wrong or broken page. A stage is done when its exit criteria hold and its record exists. Each record links the one before it, so a line on a live page traces back to the issue that asked for it.

The branch model is short-lived branches and pull requests to `main` ([ADR-0029](doc:eng/adr-0029-changes-through-pull-requests)): agent sessions and the operator branch from `origin/main`, push the branch and open a pull request; a passing Conformity checks job and Stefan Coetzee's approval on the final head are required before the merge ([ADR-0054](doc:eng/adr-0054-approval-on-the-final-head)). Only two automated writers push to `main` directly, through deploy keys. Only the workflow deploys, on a push to `main` that passes the conformity gate ([ADR-0002](doc:eng/adr-0002-deploy-is-gated)). Releases are continuous, several deploys a day.

## Stages

| Stage | Entry | Exit | Owner | Record | Served by |
|---|---|---|---|---|---|
| Request | Someone needs a change, or a reader reports a problem | An issue with a type, an area and a priority label; scoped issues carry `status: ready` | Operator | GitHub issue on [uncovertechtalent/machinebehavior.io](https://github.com/uncovertechtalent/machinebehavior.io/issues) | Issue templates in `.github/ISSUE_TEMPLATE/`, triage per [Ticket board](doc:eng/board), `sdlc:ticket` |
| RFC | The change touches more than one site or the shared gate, or is hard to undo | A decision record with status `accepted` | Operator | Decision record with status `proposed` | No comment round; see Gaps |
| Decision | A choice was made that others need to know | Decision record with status `accepted` | Operator | `scripts/docs/eng/adr-NNNN-*.md`, listed in [Decision records](doc:eng/decision-log) | Numbered records ([ADR-0018](doc:eng/adr-0018-numbered-records-and-changelog)); the docs build checks numbers and supersede links |
| Build | Issue in `status: ready`; whoever picks it up assigns it and sets `status: in progress` | Commits on a branch from `origin/main`, pushed, a pull request open with the template and an area label in the cockpit's form, `area:<area>` with no space, without which an open pull request shows on a seat board only if an issue it closes has an area ([ADR-0063](doc:eng/adr-0063-seat-boards)); merges are squash-only, so the title starts with the issue id and the description says `Closes #N` | Operator | Commits, pull request | Agent sessions, `sdlc:work-item`, `.github/pull_request_template.md` |
| Review | Pull request open, Conformity checks passed on it | The change review is on the pull request: the comment from the change-review workflow, or, until CI has its key, the comment from the local runner `review-pr.sh`, posted on the final head; the operator approves on that head, and the agent account merges with the head pinned ([ADR-0054](doc:eng/adr-0054-approval-on-the-final-head)) | Operator | Pull request with the review and the merge | `sdlc:change-review` (in CI: `.github/workflows/change-review.yml`, advisory); the shared agent settings ask before `gh pr merge` ([Agents in this repository](doc:eng/agents)) |
| Test | Code or a page changed | The gate dry run prints `overall=pass`; the docs build finishes without stopping | Operator | Local dry run output | Gate dry run, checks in `scripts/build_docs.py` ([Docs tree](doc:eng/docs-tree)) |
| Gate | Pull request to `main` (required check), then the push to `main` the merge makes | The Conformity checks job passes | Operator | Workflow run and its artifacts (90 days), `conformity/latest.json` in git | [Conformity gate](doc:eng/conformity-gate), `.github/workflows/conformity.yml` |
| Release | Gate passed | The Deploy to Pages job succeeded; the rollback path is known | Operator | Deploy run in the `github-pages` environment, [changelog](doc:eng/changelog) | [Deploy pipeline](doc:eng/deploy-pipeline), [Roll back a deploy](doc:eng/runbook-rollback), `sdlc:release` |
| Observe | Deployed | The Website deploys dashboard shows the deploy green and the [status page](/inside/status/) shows the site as operational (the page is served by the build it reports on, so a failed deploy of this site shows on the dashboard, not on the page) | Operator | `/inside/deploys.json`, the [Website deploys dashboard](https://grafana.scoetzee.de/public-dashboards/e0f6a0c8f3a64884a67faac5cf4c3ad4) | [Deploy exporter](doc:obs/deploy-exporter), [Status page](doc:eng/status-page) |
| Incident | A reader-visible symptom, a failed gate run, or an alert someone sees | Record resolved, write-up linked under `postmortem`, follow-up work as issues under `tickets` | Operator | `incidents/YYYY-MM-DD-short-name.yml` | [Status page](doc:eng/status-page), [On-call and escalation](doc:obs/on-call) |

Follow-up work from an incident goes back to Request as issues, listed in the record's `tickets` field.

## Gaps

Stages with no module or practice yet:

| Stage | What is missing | Fills it |
|---|---|---|
| RFC | No comment round before a decision; a record goes from `proposed` to `accepted` on the operator's call | `decisions:rfc`, or comments on the issue that links the proposed record |
| Review | The approval is not enforced on the agent account, which administers the repository: nothing stops `gh pr merge --admin` beyond the ask rule or covers the rulesets API, and the ask rule holds only sessions started in this repository ([ADR-0054](doc:eng/adr-0054-approval-on-the-final-head)) | [#258](https://github.com/uncovertechtalent/machinebehavior.io/issues/258): move the ownership, or deny rules |
| Test | No unit tests for the Python generators in `scripts/`, and no check after a deploy that the pages answer | `sdlc:test-strategy` |
| Build | Commit subjects do not name the issue or the decision, so a commit cannot be traced to its request | `sdlc.traceability` gate check on `warn` with `since: 2026-10-11` |
| Release | No way to redeploy an earlier build: both jobs check out `main`. Rollback time is not measured | Owner decision; see [Roll back a deploy](doc:eng/runbook-rollback) |
| Observe | No SLO for the site. Platform alerts reach the operator since 2026-10-17 ([ADR-0037](doc:eng/adr-0037-alert-routing-discord-board-heartbeat)); none watches the site itself | `reliability:slo`; [On-call and escalation](doc:obs/on-call) |

## Tickets

GitHub Issues on [uncovertechtalent/machinebehavior.io](https://github.com/uncovertechtalent/machinebehavior.io/issues) is the system of record; the [board](/inside/board/) is a read-only view of it. Labels, as set at triage by a maintainer:

| Group | Labels | Meaning |
|---|---|---|
| Type | `type: feature`, `type: bug`, `type: chore`, `type: docs` | What kind of work. An issue without a type label is untriaged and the board does not show its text |
| Area | `area: inside`, `area: docs`, `area: map`, `area: gate`, `area: observability`, `area: legal`, `area: security`, `area: search` | Which part of the platform. An issue can carry more than one |
| Priority | `P0`, `P1`, `P2`, `P3` | P0 must close before anyone outside sees the platform; P3 is optional |
| Status | `status: ready`, `status: in progress`, `status: blocked` | The board column. No status label means Backlog; closed means Done |

The bug and change-request templates set no labels, so a new report stays untriaged until a maintainer reads it. The seven request forms ([ADR-0052](doc:eng/adr-0052-requests-through-one-issue-form-per-seat)) set the seat's area label and nothing else. Close an issue with a comment that links the commit. Issue text is public: no private addresses, host names, personal or financial details.

Commit subjects should name the issue (`#123`) or the decision (`ADR-0007`). Commits before 2026-10-11 do not.

## Test strategy

| Level | What it covers | Where it runs |
|---|---|---|
| Unit | None yet for the generators in `scripts/` | Nowhere |
| Build checks | `scripts/build_docs.py` stops on a malformed date, an unknown page type, an unknown `doc:` link, or decision records that disagree | Locally, when the docs are built |
| Gate | Blocking rule hits, placeholders, prediction hashes, site consistency, page labels, the vendored rule table | Locally as a dry run; in the workflow on every pull request to `main` and every push to `main` |
| Smoke | None after a deploy. The status page reads each site's `/conformity/latest.json` in the visitor's browser and shows a site that does not answer as an outage | Nowhere in the pipeline |

Before pushing a branch, run:

```bash
git fetch origin && git rebase origin/main
python3 .github/actions/conformity/run.py --root . --config conformity/site-tier.json --requirements conformity/requirements.json --out conformity --dry-run
```

Push the branch only when the dry run prints `overall=pass`. In a script, compare the value; a `grep` for `overall=` succeeds on a failing run too. The same checks run on the pull request before the merge. The one-line form matches the allow rule in the shared agent settings.

## Release and rollback

- Changelog: [changelog](doc:eng/changelog), generated by `scripts/build_changelog.py` from closed issues and commits, by day, grouped Added, Changed and Fixed. There are no version tags.
- Rollback: [Roll back a deploy](doc:eng/runbook-rollback).
- Feature flags: none in this repository.

## Review in three layers

Each layer sees only the context it may see.

1. **CI review.** `.github/workflows/change-review.yml` runs `/sdlc:change-review` from the CTO powersuit on each pull request from a branch of this repository and posts one comment, updated on each push. It reads the decision records, these docs, `CLAUDE.md`, the gate's README and config, [/man/](/man/), [/llms.txt](/llms.txt) and the linked issues first, so a recorded choice is a note ("intentional per ADR-NNNN"), not a finding. The model gets the pull request as files and has no shell, no network and no write token. The workflow is advisory: it reports a neutral check, never gates the deploy and is not a required check. "Block" findings become a failing check once the false-positive rate of the first reviews is known.
2. **Review with private context**, on the owner's machine only: `claude "/sdlc:change-review <n> kb"` reads the private knowledge base and posts one comment that cites public files only. Nothing private goes into a workflow, a secret or a review bot.
3. **CodeRabbit** reads `.coderabbit.yaml`: path instructions that point at the decision records and conventions, generated files filtered out, and no MCP knowledge source.

Until the CI review has its key, the local runner takes layer 1's place: `review-pr.sh` (CTO powersuit, `plugins/sdlc/skills/change-review/`) runs layers 1 and 2 together on the owner's machine, with the limits of the CI workflow, and posts one advisory comment per pull request. Every session runs it before it reports a pull request ready ([CLAUDE.md](https://github.com/uncovertechtalent/machinebehavior.io/blob/main/CLAUDE.md), step 5).

