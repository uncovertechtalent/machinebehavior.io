---
title: ADR-0056: A deploy never rolls the map back
summary: The deploy compares the map crawl against the newer of the committed snapshot and the graph the site serves now, and a blocking map guard stops a deploy whose map would shrink by more than 5% or go back in time, unless the change says it is intended.
parent: decision-log
order: 56
adr: 56
status: superseded
superseded_by: adr-0064-map-guard-compares-addresses
created: 2026-12-11
supersedes: adr-0004-map-refresh-keeps-larger-snapshot
labels: adr, decision, map, deploy
owner: Stefan Coetzee
reviewed: 2026-12-11
review_by: 2027-03-11
type: explanation
---
## Context

[ADR-0004](doc:eng/adr-0004-map-refresh-keeps-larger-snapshot) compared the deploy's map crawl against the committed snapshot only, and the refresh step could fail without failing the job. The crawl's result is never committed, so the committed snapshot aged: it said `generated 2026-10-09T15:25Z` (555 nodes) from October to December ([#194](https://github.com/uncovertechtalent/machinebehavior.io/issues/194)).

The scheduled run on 2026-12-07 crawled 658 nodes in 4 minutes 37 seconds and deployed them. The push deploy on 2026-12-10 hit the step's 5-minute limit, the step failed without failing the job, and the 2026-10-09 snapshot replaced the live graph. The map lost 103 nodes, and so did everything built from it downstream.

## Decision

- **Baseline.** The deploy downloads the live `map/graph.json` before the crawl. The baseline is the newer of the committed snapshot and the live graph, by `generated`, then by node count (`scripts/map_guard.py base`).
- **Seeded crawl.** The crawl's output file starts as a copy of the baseline, because `scripts/crawl_map.py` carries forward from the previous graph at its output path (Substack posts, and the links and titles of pages that failed to load).
- **Pick.** The crawl is deployed only if it has at least as many nodes and links as the baseline; otherwise the baseline is deployed (`map_guard.py pick`). The crawl runs under a 10-minute limit inside a 15-minute step, so the pick runs even when the crawl overruns.
- **Guard.** A blocking step, `map_guard.py check`, fails the deploy when the deployed graph has more than 5% fewer nodes than the live graph, an older `generated`, or when the live graph cannot be read.
- **Override.** The `map_rollback_intended` input of a manual run, or a line that holds only `[map-rollback-intended]` in the pushed commit's message, turns the guard's failures into warnings. It lets a smaller crawl win the pick only while the live graph is readable: during an outage the crawl reads the same broken site, so the committed snapshot ships instead. Use it for a deliberate removal of pages, or to deploy while the live site cannot be read. The marker reaches the pushed commit through the pull request description, because the repository's squash merges take the pull request body as the commit message (`squash_merge_commit_message: PR_BODY` in the repository settings, set by Stefan Coetzee). If that setting changes, use the manual input. The marker counts only as a whole line: the first deploy after this record went live ran with the override on, because its pull request description quoted the marker inside a sentence.

## Consequences

- The live site is now a dependency of the deploy path: when it cannot be read, the deploy stops until the site answers or a run carries the override. See [Gate blocked a deploy](doc:eng/runbook-gate-blocked).
- A real removal of pages still needs the override or a committed local crawl, as under ADR-0004.
- `pick` compares counts, not node ids: a crawl that swaps nodes with the same counts wins.
- A refreshed snapshot committed by pull request becomes the baseline once its `generated` is newer than the live graph's.
