title: Gate blocked a deploy
summary: The conformity job failed, so the deploy did not run and the previous build is still live; find the failing check, fix the page, push again.
parent: runbooks
order: 10
labels: runbook, gate
owner: Stefan Coetzee
reviewed: 2026-12-11
review_by: 2027-01-07
type: how-to
---
**Symptom.** The Conformity workflow is red; the "Deploy to Pages" job shows as skipped; the live site still shows the previous build.

## Steps

1. Open the failed run, or run the dry run locally: the last line names each check with its result.
2. Read the failing check's evidence lines at [/conformity/](/conformity/) or in `conformity/latest.json`. Each line names the file and the reason.
3. Fix by type:
   - `site.consistency`: add the missing sitemap entry or canonical link, or make the link root-absolute.
   - `placeholders`: replace the placeholder with the real text or remove it.
   - `rules.blocking`: rewrite the sentence. If the hit is a false positive, record it with the gate owner as well.
   - `predictions.hashes`: a hashed prediction changed. Restore the file; predictions are never edited after hashing.
   - `actions.pinned`: pin the reference. `gh api repos/<owner>/<repo>/commits/<tag> --jq .sha` gives the commit; write `uses: <owner>/<repo>@<sha> # <release>`.
   - `actions.owners`: check that the repository is the one you meant (a lookalike owner is the reason this check exists). Replace it, or add the owner to `actions_owners_allow` in `conformity/site-tier.json` in its own pull request.
4. Run the dry run until it prints `overall=pass`, then `git pull --rebase` and push.

## Map guard blocked the deploy

**Symptom.** The "Deploy to Pages" job is red at the step "Map guard"; its error names the addresses the deployed map would lose against the live map and why each cannot be explained, or the `generated` dates ([ADR-0064](doc:eng/adr-0064-map-guard-compares-addresses)). A red step "Map crawl taken" with a green job is not this: the crawl was refused and the site deployed with the previous map; the job summary gives the reasons, and the next deploy tries again.

- **The crawl came back short.** The guard should not see this, because the pick deploys the baseline when it cannot explain a loss; if it does, read the step "Refresh the map snapshot" for the addresses the pick accepted and refused, and file an issue.
- **The live map could not be read** (site down, CloudFront error). Wait until `https://machinebehavior.io/map/graph.json` answers, then rerun the job; or run the workflow by hand from main with `map_rollback_intended` set (the committed snapshot ships, never a short crawl).
- **Pages were removed on purpose** and more than 10% and more than two of one site's pages go at once, or a removed page still answers and stays in its sitemap. Run the workflow by hand from main with `map_rollback_intended`; rerunning the failed job replays the same commit and fails again. For the next merge, put `[map-rollback-intended]` on a line of its own in the pull request description (the squash commit message).

> [!warning] A chained command such as `grep -o 'overall=[a-z]*' && git push` pushes on a failing run, because `grep` succeeds on `overall=fail`. Compare the value: `[ "$R0" = "overall=pass" ] && git push`. This happened on 2026-10-08; the gate blocked the deploy.
