title: Deploy pipeline
summary: One GitHub Actions workflow runs the conformity checks, commits the record, and deploys to Pages only when the checks pass.
order: 20
labels: deploy, github-actions, pipeline
owner: Stefan Coetzee
created: 2026-10-16
updated: 2026-12-25
reviewed: 2026-10-13
review_by: 2027-01-11
type: explanation
---
Every push to `main` of machinebehavior.io starts the workflow `.github/workflows/conformity.yml`; since [ADR-0029](doc:eng/adr-0029-changes-through-pull-requests) that push is a merged pull request or a bot commit. The workflow also runs every Monday at 06:17 UTC, by hand, and on every pull request to `main`. It has seven jobs. Job 2 runs only if job 1 passes; jobs 3 and 5 run beside them and the deploy does not wait for them; jobs 4 and 6 run after each successful deploy from `main`; job 7 runs beside them on `main` only. A pull request run is the required check before the merge: it runs job 1 on the merge result of the pull request, commits nothing and skips job 2. The workflow grants no permissions itself; each job asks for its own, listed under its heading.

## Job 1: conformity checks

Permissions: `contents: write`, for the bot commit when the deploy key is missing.

1. Check out `main` with full history (a pull request run checks out the merge result). On every run except a pull request run, checkout uses the deploy key in the secret `CONFORMITY_PUSH_KEY` when it exists, so the bot commit in step 3 passes the branch rules on `main`.
2. Run the conformity action against every published page (see [Conformity gate](doc:eng/conformity-gate)).
3. Commit `conformity/latest.json` and `conformity/index.html` as `conformity-bot`, with `[skip ci]` in the message, and push. Skipped on pull request runs.
4. Gate step: read the overall result; anything other than `pass` fails the job with "deploy blocked, previous build stays live".

## Job 2: deploy to Pages

Permissions: `contents: read`, `pages: write` and `id-token: write` for the deploy, `actions: read` and `issues: read` for the two snapshots in steps 4 and 5, and `pull-requests: read`, `checks: read` and `statuses: read` for the seat boards' read in step 6; `actions: read` also serves the wait in step 7.

1. Check out `main` again, after the bot commit, without persisting the credentials.
2. Refresh the map: download the live `map/graph.json`, take the newer of it and the committed snapshot as the baseline, and run `scripts/crawl_map.py` against the live sites under a 10-minute limit, seeded with the baseline. The crawl writes a report of what it could read, and it is deployed unless it loses an address against the baseline that the report cannot explain (removed from a sitemap that was read, or 404/410), a site's sitemap failed, or a site lost more than 10% and more than two pages at once; otherwise the baseline deploys (`scripts/map_guard.py pick`, which writes its decision). This step may fail without failing the job, and its result is never committed. Then the map guard (`scripts/map_guard.py check`) fails the job when the deployed map loses an address against the live one that the report cannot explain, has an older `generated`, or the live map cannot be read, unless the pushed commit carries `[map-rollback-intended]` or a manual run sets `map_rollback_intended`. After the deploy, the step "Map crawl taken" turns red when the crawl was refused and lists the reasons in the job summary; it does not fail the job. See [ADR-0064](doc:eng/adr-0064-map-guard-compares-addresses). Last, `node scripts/layout_map.cjs map/graph.json` writes `x` and `y` into every node of the deployed graph, with the force settings of the [map page](/map/), so the page draws its first picture without computing the layout; it changes no node or link, may fail without failing the job (the page then computes the layout itself), and is never committed. It runs on the runner's own Node, as the Script tests job does. See [Map crawler](doc:eng/map-crawler).
3. Rebuild the search index: `scripts/build_search.py` merges the refreshed map with the docs and services into `inside/search.json`, so search matches the deployed map. It may fail without failing the job (the committed index is deployed) and is never committed. See [Top bar and search](doc:eng/top-bar-and-search).
4. Snapshot the deploy feed: `scripts/deploy_feed.py` reads the last 15 Actions runs of machinebehavior.io and tychat.io, and per site the newest run on main whose Deploy to Pages job ran, with that job's result (this run counts as the live build), and writes `inside/deploys.json` for [Inside](/inside/) and the [status page](doc:eng/status-page). Like the map refresh, it may fail without failing the job and is never committed.
5. Snapshot the issues: `scripts/board_snapshot.py` reads the open and recently closed GitHub Issues and writes `inside/board/issues.json` for the [board](/inside/board/). It may fail without failing the job and is never committed. See [Ticket board](doc:eng/board).
6. Read the seat boards: `scripts/build_boards.py --fetch` reads the pull requests the cockpit leaves out for lack of an area label (merged within the Done window, and open ones only when an issue they close has an area; the file lists of merged ones where a folder rule of `inside/boards/routes.json` applies) and routes them by that file (ADR-0063); then, for those and the open items in the cockpit data, it reads whether a pull request is a draft, whether a change review names its current head, whether its checks are green, and whether an item has a security label, and writes `inside/boards/real.json` for the seat boards on [Inside](/inside/). An open item GitHub no longer lists as open, or a cockpit older than an hour, stops it. It may fail without failing the job and is never committed. See [ADR-0063](doc:eng/adr-0063-seat-boards).
7. Upload the repository as the Pages artifact, wait, and deploy it. The deploy action lists the run's artifacts once, through the artifact service, and stops when the upload is not among them; on 2026-11-25 that list lagged the upload (#252). So a step between the two polls the run's REST artifact list every 5 seconds for up to 150 seconds as a stand-in; a failed API call counts as not listed yet, the log line says how many calls failed, and on timeout it warns, with the last error, and lets the deploy make its own check. The deploy itself then retries once: the first attempt does not fail job 2, a short wait follows, and the retry runs only if the first failed, so the deploy stops only when both attempts fail (#252).

## Job 3: workflow security (zizmor)

Permissions: `contents: read`.

zizmor checks every workflow and the conformity action under `.github/` for template injection, broad permissions, persisted credentials, unpinned or impostor actions, and actions with known advisories. It runs on every trigger, pull requests included. A finding fails this job and never blocks the deploy; it is a required check only if the ruleset names it. Accepted findings have an inline `# zizmor: ignore[<rule>]` comment, and `.github/zizmor.yml` lists each one with its reason. Details in `conformity/README.md`.

## Job 4: submit changed URLs to IndexNow

Permissions: `contents: read`, to check out the deployed commit with its history, and `deployments: read`, to find where the range starts.

Runs after job 2 succeeds on `main` ([#85](https://github.com/uncovertechtalent/machinebehavior.io/issues/85)).

1. Check out the commit job 2 deployed, recorded by its step "Record the deployed commit", with full history.
2. Find the start of the range: the commit of the newest `github-pages` deployment with a success status, other than this run's. Starting there, and not at the commit before the push, also covers pushes whose own run failed or was cancelled, and deploys from scheduled and manual runs. A deployment carries its run's trigger commit, which comes before that run's bot commit, so the range also holds the previous bot commit and `/conformity/` goes out with most submissions. When the API gives no such deployment, a push run starts at the commit before the push (`github.event.before`); any other run submits nothing.
3. `scripts/indexnow.py` lists the files that changed between the start and the deployed commit. Each changed `index.html` of a page in `sitemap.xml` becomes its URL, a changed `llms.txt` is added, and the sitemap URL goes with every submission. Removed pages are left out. When nothing a search engine reads changed, the job stops here. `python3 scripts/test_indexnow.py` tests the script on a small repository built in a temporary folder; job 5 runs it.
4. `curl` posts the host, the key, the key location and the URL list to `https://api.indexnow.org/indexnow` and logs the HTTP status: 200 means submitted, 202 received with the key check pending. Any other status, or no URL list, is a warning in the job log.

The key is public by design: the engines fetch `/a738b040f4845f81e1a541ccd2b9e05d.txt` from the site root to check that a submission comes from the site's owner. The job is `continue-on-error` and never fails the run; the deploy is already live, and a refused submission waits for the next crawl. To check a submission, read the job log of the run.

## Job 5: script tests

Permissions: `contents: read`.

Runs the tests of the scripts this workflow runs, on every trigger, pull requests included: `python3 scripts/test_indexnow.py` ([#85](https://github.com/uncovertechtalent/machinebehavior.io/issues/85)) `python3 scripts/test_map_guard.py` ([#194](https://github.com/uncovertechtalent/machinebehavior.io/issues/194)), `python3 scripts/test_crawl_map.py` and `node --test scripts/test_layout_map.mjs` for the map, and the others the workflow lists. A failure fails this job and never blocks the deploy; it is a required check only if the ruleset names it.

## Job 6: deploy to S3 and CloudFront

Permissions: `id-token: write`, for the OIDC token the deploy role trusts. Runs on `main` after job 2, and only while the repository variable `S3_DEPLOY` is `on` ([ADR-0033](doc:eng/adr-0033-s3-and-cloudfront-next-to-pages)).

1. Download the `github-pages` artifact job 2 uploaded, so both hosts serve the same bytes.
2. Check out the deploy script of uncovertechtalent-git/site-infra at the commit pinned in the workflow.
3. Exchange the job's OIDC token for a 15-minute session of the deploy role (role ARN, bucket and distribution are repository secrets, masked in the log), sync the build to the bucket with the content types and `Cache-Control` GitHub Pages sends, and invalidate the distribution.

Until the cutover, GitHub Pages serves the site. A failed job 6 then leaves Pages live and up to date, though the [deploy exporter](doc:obs/deploy-exporter) records the run as failed: there is nothing to roll back; start a fresh run on `main`. A re-run of the old run either uploads a second Pages artifact and stops ([Pages deploy finds no artifact](doc:eng/runbook-pages-artifact)) or, for the S3 job alone, syncs an artifact older than the live site once a later run has deployed. After the cutover CloudFront serves the site, and a failed job 6 means the live site did not change.

## Job 7: powersuit pin issue

Permissions: `contents: read`, `issues: write`. Runs on `main` only (push, manual and weekly runs), beside the other jobs ([ADR-0062](doc:eng/adr-0062-powersuit-pin-keeps-one-open-issue)).

The job checks out `main`, so a re-run of an older run reads the current pin. `scripts/powersuit_pin_issue.py` compares the release pinned in `site/powersuit.yml` with the release tags of the powersuit repository. While a newer tag exists it keeps one open issue on the [board](/inside/board/) that says which release to move to; when the pin is the newest release it comments and closes that issue. It finds its issue by a marker in the body and the workflow's own author, so it never touches an issue a person opened. When the tags cannot be read it changes nothing. The job is `continue-on-error` and never fails the run. `python3 scripts/test_powersuit_pin_issue.py` tests it; job 5 runs it.

## What happens around a deploy

- The [deploy exporter](doc:obs/deploy-exporter) polls the GitHub Actions API and writes each run, step and gate check to Loki and Prometheus. The [Website deploys dashboard](https://grafana.scoetzee.de/public-dashboards/e0f6a0c8f3a64884a67faac5cf4c3ad4) shows them.
- [Inside](/inside/) reads its deploy feed from the snapshot written in step 4; the visitor's browser sends no request to GitHub.

## Check before you push

```bash
git pull --rebase
python3 .github/actions/conformity/run.py --root . --config conformity/site-tier.json \
  --requirements conformity/requirements.json --out conformity --dry-run
```

Push only when the dry run prints `overall=pass`. In scripts, compare the value; a `grep` for `overall=` succeeds on a failing run too.
