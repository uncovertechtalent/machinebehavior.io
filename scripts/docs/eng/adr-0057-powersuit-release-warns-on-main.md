title: ADR-0057: A powersuit release warns on a push to main and fails on a pull request
summary: The Script tests step that compares the site against the pinned CTO powersuit release fails on a newer tag only on a pull request, and warns on a push to main, a manual run, and the weekly schedule, so a powersuit release no longer reddens the main commit while a stale pin still shows on every pull request and in the weekly run's log.
parent: decision-log
order: 57
adr: 57
status: accepted
created: 2026-12-13
labels: adr, decision, powersuit, deploy, ci
owner: Stefan Coetzee
reviewed: 2026-12-13
review_by: 2027-03-13
type: explanation
---
## Context

The step "Powersuit pages match the pinned release" in the `Script tests` job runs `scripts/build_powersuit.py --check` and, on every run that is not a pull request, adds `--fail-on-newer`. The pages call the pinned release the latest, so a newer tag on the powersuit repository made the step exit non-zero. On a push to main the `Script tests` job then went red on the main commit until a pin bump merged. Release v0.7.0 left main red for about 23 hours ([#351](https://github.com/uncovertechtalent/machinebehavior.io/issues/351)).

The job is advisory and the deploy does not wait for it ([ADR-0030](doc:eng/adr-0030-powersuit-pages-from-the-release)), so the site still deployed. The cost was a false red on the main commit, where a newer upstream tag is a maintenance signal, not a nonconformity on a published page. The committed pages still matched the pin, which the `--check` half confirms on every event.

This replaces the newer-tag paragraph of [ADR-0030](doc:eng/adr-0030-powersuit-pages-from-the-release).

## Decision

- The newer-tag failure (`--fail-on-newer`) runs on a pull request only. A push to main, a manual run, and the weekly scheduled run run `--check` only, so a newer tag prints a warning and the `Script tests` job stays green on the main commit.
- A stale pin stays visible without reddening main. Every pull request opened while a newer tag exists fails the step, and `scripts/build_powersuit.py` prints the newer-tag warning on every event, so the weekly scheduled run surfaces a stale pin in its log even with no pull request traffic.
- The pages-differ half of the check, which catches real drift between the committed pages and the pinned release, runs on every event, a pull request included, so a wrong committed page still fails everywhere.
- No long-lived secret is added. The repository reads only the public powersuit tags over https with no credential.

Two other options were rejected:

- A scheduled workflow in this repository that opens the pin pull request on its own. A pull request opened with `GITHUB_TOKEN` does not trigger the checks that must pass before merge, so it needs a second identity or a GitHub App, which is a long-lived credential this repository does not hold.
- The powersuit release workflow opening the pin pull request across repositories. That needs a cross-repository credential stored in the powersuit repository, again a long-lived secret.

Both keep a stale pin from reaching a person automatically, at the price of a stored credential. A newer tag is already surfaced by the failing pull request and the weekly run, which need no credential, so the credential buys little here.

## Consequences

- A powersuit release no longer reddens the main commit. The pin still moves only through a pull request that bumps `site/powersuit.yml` and rebuilds, as under ADR-0030.
- While a pin is stale, every open pull request fails the `Script tests` step until the pin bump merges or lands first. The job is advisory, so a failing `Script tests` run does not block a merge by itself; it is a red check on the pull request. If the main ruleset later lists `Script tests` as a required check, a stale pin would then block merges until the bump, which is the intended pressure.
- The weekly scheduled run stays green while the pin is stale and prints the newer-tag warning in its log, so a stale pin surfaces within a week even with no pull request traffic, without a red check on main.
- A push to main, a manual run, and the weekly schedule no longer fail on a newer tag. The `Script tests` job is advisory and the deploy never waited for it, so the newer-tag failure never blocked a deploy; this change removes only the red check it left on the main commit.
