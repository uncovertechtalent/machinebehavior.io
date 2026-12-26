# machinebehavior.io: notes for agents

Static site on GitHub Pages, deployed by `.github/workflows/conformity.yml`. Several sessions work in this repo; changes reach `main` through pull requests only. Harness, permissions and plugins: `scripts/docs/eng/agents.md`.

## Pull request flow

1. Branch from the current main: `git fetch origin && git switch -c <branch> origin/main`.
2. Run the gate dry run (below) until it prints `overall=pass`.
3. Push the branch and open the pull request with `.github/pull_request_template.md`. Merges are squash-only, so the title becomes the commit title: it starts with the issue (`#123 ...`) or the decision (`ADR-NNNN ...`), and the description says `Closes #123` so the issue closes on merge. Give the pull request an area label when you open it (`area:<area>`, an area from `inside/masthead/seats.json`); without one an open pull request shows on a seat board only if an issue it closes has an area (ADR-0063).
4. Wait for the Conformity checks job to pass on the pull request.
5. Review. `.github/workflows/change-review.yml` skips until the secret `CHANGE_REVIEW_ANTHROPIC_API_KEY` is set. Until then, run the local reviewer before you report the pull request ready: `~/.config/powersuit/review-pr.sh uncovertechtalent/machinebehavior.io <n>` (install steps: the CTO powersuit README, "Local review until CI tokens exist"). It keeps the CI design: the reviewer comes from the CTO powersuit (CI: the commit pinned in `SUIT_SHA`; locally: main), the model gets the pull request as files with no shell and no network, and the private knowledge base is reached only through its MCP search tools. Read the saved comment, then post it with `--post-saved`. While the private-terms list is empty the scan cannot run, and an unscanned comment goes out only with `--allow-unscanned` and Stefan Coetzee's explicit go; without it, put the findings in your report instead. The review is advisory: it reads the ADRs and docs first, so a recorded choice is a note, not a finding, and it cites public files only. Nothing private goes into a workflow, a secret or a review bot.
6. Push every commit from the agent account, wait until the pull request shows the pushed head, then run and post the local review on that head, and add the review sentence to the footer line of the description (the example is in a comment at the end of the template). Stefan Coetzee approves on that head on GitHub; that approval is his go. Merge with the head pinned (`gh pr merge --squash --match-head-commit <sha>`), never with `--admin` (ADR-0054).

Never push to `main`. Two automated writers do, each with its own deploy key: conformity-bot (`conformity/latest.json` and `conformity/index.html` after every run, `[skip ci]`) and the weekly decision-layer probe record. So `main` moves without you; the merge does not need an up-to-date branch, so rebase on `origin/main` only when GitHub reports a conflict. Never name hosts or addresses here; the repo is public.

## The deploy gate

Every push to `main`, a merged pull request included, runs the conformity checks first (`.github/actions/conformity/run.py` (the composite action; shared with tychat.io and uncovertechtalent.com)). The Pages deploy job depends on that job: a failing check blocks the deploy and the previous build stays live. A red run means a nonconformity on a published page, listed at https://machinebehavior.io/conformity/ and in `conformity/latest.json`.

Every `uses:` reference to an action outside this repository is pinned to a full 40-character commit SHA with its release in a comment (`actions/checkout@<sha> # v4.4.0`). Never add a tag or branch ref: the gate check `actions.pinned` blocks the deploy on one. Every outside action also needs its owner on `actions_owners_allow` in `conformity/site-tier.json` (check `actions.owners`); a new owner gets its own reviewed pull request. Dependabot (`.github/dependabot.yml`) proposes new pins monthly. The job `Workflow security (zizmor)` runs zizmor on `.github`; an accepted finding gets an inline `# zizmor: ignore[<rule>]` comment on its line and an entry with its reason in `.github/zizmor.yml`, never a silent ignore. tychat.io and uncovertechtalent.com pin this gate to a commit of main; the bump step is in `conformity/README.md`.

Blocking (deploy stops): rule hits in the blocking tier (`service-closer`, `filler-idiom`, `hook-opener`; see `conformity/site-tier.json`), placeholder text on a page (`TODO`, `TBD`, `[Voice pass ...]` and the like), a prediction file whose sha256 differs from `predictions/HASHES.txt`, a page directory missing from `sitemap.xml`, a page without `<link rel="canonical">`, relative or `.html` internal links (root-absolute only: `/man/`, `/style.css`), a page whose eyebrow says self-assessment without "not a certification", a `uses:` reference in `.github/` not pinned to a full commit SHA (`actions.pinned`) or from an owner outside the allowlist (`actions.owners`). In the deploy job, the map guard stops a deploy whose `map/graph.json` loses an address against the live map that the crawl's report cannot explain, or has an older `generated`; a refused crawl deploys the previous map and turns the step "Map crawl taken" red (ADR-0064; override: a manual run with `map_rollback_intended`, or `[map-rollback-intended]` on a line of its own in the pull request description).

Warning (logged, never blocks): `praise-opener` hits, a page missing from `llms.txt`, and the checks from the CTO powersuit: `compliance.security-txt`, `compliance.no-third-party`, and `ai-ops.agent-autorun` (warn tier, key `compliance` in `conformity/site-tier.json`). The last one reports every command that agent or editor settings in this repository start on their own (hooks, MCP servers, folder-open tasks) and that `.agent-autorun-allow` does not list. Never add a line to that file yourself: show Stefan Coetzee the command first.

Private terms (names of prospective employers or clients, internal shorthand, family names in business copy, private hosts) never go into this public repository, its commits or its pages. The list stays on the owner's machine; the check `private.terms` runs only in a dry run with `--private-terms <file>` (command in `conformity/README.md`), and the owner's pre-push hook stops a push that adds a term. Never write a term into a file, commit, issue or pull request to test the check: the fixtures use made-up terms.

Exempt from the rule scan: code, blockquotes, `<q>`, spans with class `mono`, text inside double quotes. Quote a vestige; do not use it.

Check locally before pushing the branch (Python 3 and Node, no network):

```bash
python3 .github/actions/conformity/run.py --root . --config conformity/site-tier.json --requirements conformity/requirements.json --out conformity --dry-run
```

## Records and ownership

- Run records: workflow artifacts, 90 days. History and open findings: `conformity/latest.json` (git).
- Requirements under test and the crosswalk: `conformity/requirements.json`. Rule tiers and false-positive tests: `conformity/site-tier.json`.
- Owner of the gate: the legislation-track session (bead `vault-xyrs`, parent `vault-omu1`); Stefan Coetzee decides tier changes.
- False positive: do not edit the rule table in this repo. Note the page, line and rule in bead `vault-xyrs` (`bd update vault-xyrs --append-notes`), or message the legislation-track session. The owner records the test in `site-tier.json` and demotes the rule to warning if it fails. Meanwhile, rewriting the sentence unblocks the deploy.

New pages: `<name>/index.html`, self canonical, entry in `sitemap.xml` and `llms.txt`, root-absolute links. Page content is owned per the vault's session table; this file covers the gate only.
