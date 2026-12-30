---
title: ADR-0064: The map guard compares addresses, not counts
summary: The deploy takes the map crawl unless it loses an address that the crawl's own report cannot explain, a site's sitemap could not be read, or a site lost more than 10% of its pages and more than two at once. A refused crawl turns a step of the deploy red, and the site deploys with the previous map.
parent: decision-log
order: 64
adr: 64
status: accepted
created: 2026-12-26
supersedes: adr-0056-deploy-never-rolls-the-map-back
labels: adr, decision, map, deploy
owner: Stefan Coetzee
reviewed: 2026-12-26
review_by: 2027-03-26
type: explanation
---
## Context

[ADR-0056](doc:eng/adr-0056-deploy-never-rolls-the-map-back) took the crawl only when it had at least as many nodes and as many links as the baseline. The review of the public map on 25 December 2026 found three faults in that rule:

- **One fewer throws everything away.** A crawl with one node or one link fewer was dropped whole, with its new pages and new titles, and the only sign was a warning in a green job. A removed page stayed on the map until growth passed the old counts, and every clean-up of the crawler was blocked the same way.
- **Counts hide an outage.** When one site was down and another had grown, the counts could still pass.
- **A failed sitemap is silent.** Its pages were not carried forward, and nothing said so.

Stefan Coetzee decided on 25 December 2026 that the guard compares addresses instead (decision 5 of the map review).

## Decision

- **Baseline, seeded crawl, override: as before.** The baseline is the newer of the committed snapshot and the live graph, by `generated`, then by node count. The crawl's output file starts as a copy of it, so `scripts/crawl_map.py` carries forward the links and titles of pages that fail to load. The `map_rollback_intended` input of a manual run, or a line that holds only `[map-rollback-intended]` in the pushed commit's message, overrides a refusal while the live graph is readable.
- **The crawl writes a report.** `crawl_map.py --report=<file>` records which sitemaps it read, which pages they list, which Substack posts the archive or the feed named, which pages answered 404 or 410, and which failed to load.
- **A lost address is explained or it refuses the crawl.** `scripts/map_guard.py pick` compares the crawl with the baseline by node id:
  - a page of the three sites is removed when it answered 404 or 410, or when its site's sitemap was read, no longer lists it, and the page did not fail to load;
  - a Substack post is removed when the archive was read, listed fewer posts than the 50 it was asked for, and no longer names it; the feed, the fallback when the archive refuses the runner, holds only the newest posts, so a post missing from it is not removed;
  - any other node (a repository, a dashboard, a post elsewhere) is removed when every page that linked to it loaded and is still on the map, or was itself removed;
  - anything else lost refuses the crawl.
- **Per site.** A site whose sitemap could not be read refuses the crawl: its pages are not carried forward, and the next deploy tries again. A site that loses more than 10% of its pages and more than two in one crawl refuses it too (tychat.io has seven pages, so one removed page is 14%), even when each loss looks explained, so an outage of one site cannot hide behind growth on another, and a short sitemap cannot empty a site.
- **No report, no losses.** A crawl that left no report (it failed or overran its time) is taken only if it lost nothing.
- **Guard.** `map_guard.py check`, a blocking step, compares the graph about to be deployed with the live graph by the same address rules, without the per-site rules (a refused crawl deploys the unchanged baseline, which must pass), and fails when it loses an address the report cannot explain, has an older `generated`, or the live graph cannot be read.
- **A refusal is visible.** `pick` writes its decision, with every refused and every accepted loss. The step "Map crawl taken" runs after the deploy, writes the reasons to the job summary, and turns red when the crawl was refused. It is `continue-on-error`, so a refused map never stops the site or the jobs after it (IndexNow): the site deploys with the previous map.

## Consequences

- A removed page leaves the map with the next deploy, without the override.
- A clean-up that removes more than 10% and more than two of one site's pages at once still needs the override.
- A deploy whose crawl failed or timed out now shows a red step, where before it was a warning in a green job.
- A refreshed snapshot committed by pull request is still the baseline once it is newer than the live graph. Deploying it over a larger live graph now needs the crawl's report to explain each address it drops, or the override; before, up to 5% fewer nodes passed.
- The live site stays a dependency of the deploy path: when it cannot be read, the guard stops the deploy until the site answers or a run carries the override. See [Gate blocked a deploy](doc:eng/runbook-gate-blocked).
- Links are not compared. A link a loaded page no longer has is a change of that page; the links of a page that failed to load are carried forward by the crawler.
