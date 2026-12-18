#!/usr/bin/env python3
"""Write the deploy feed, inside/deploys.json, that Inside and the status page read.

Run by the deploy job (artifact only, never committed), so a visit to Inside sends no request to GitHub. The file has
two parts:

- repos: per repository, the last 15 workflow runs of every workflow and event, as the Inside landing page and Mission
  Control list them.
- last_deploy: per repository, the newest run on main whose Pages deploy job ran, with that job's result. The status
  page judges a site by this entry and never by a run's overall result: a red advisory job (Script tests) leaves the
  deploy green, and a pull request run deploys nothing.

This run's own entry: the feed is part of the build this run deploys, so whoever reads the file reads a build this run
put live. The run is still in progress when the feed is written, so it is entered as the live build (deploy success,
this_build true) with the feed's time, not skipped: skipping it would judge the site by an older run. It is found by
its run id (GITHUB_RUN_ID), never by its place in the list. The record is the Deploy to Pages job; the S3 and
CloudFront job after it is not judged. A deploy that
fails never serves its feed, so the status page cannot show its own failed deploy; that is the job of an alert
outside the site.

Auth: GH_TOKEN if set, then anonymous (both repositories are public), as in scripts/board_snapshot.py.
Run from the repo root:  python3 scripts/deploy_feed.py inside/deploys.json
"""
import datetime, http.client, json, os, sys, urllib.error, urllib.request

REPOS = ('uncovertechtalent/machinebehavior.io', 'uncovertechtalent/tychat.io')
WORKFLOW = 'Conformity'
DEPLOY_JOB = 'Deploy to Pages'
KEEP = ('name', 'status', 'conclusion', 'event', 'run_number', 'display_title', 'html_url', 'run_started_at', 'updated_at')
JOB_READS = 3  # completed main runs whose jobs are read per repository, newest first; bounds the step's time


def fetch(url):
    """GET a GitHub API URL as JSON; with the token first, then without. Raises OSError when both fail."""
    last = None
    for auth in (True, False):
        if auth and not os.environ.get('GH_TOKEN'):
            continue
        h = {'Accept': 'application/vnd.github+json', 'User-Agent': 'machinebehavior.io deploy feed'}
        if auth:
            h['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=15))
        except (OSError, http.client.HTTPException, ValueError) as e:  # OSError covers URLError, timeouts and resets
            print(f'::warning::deploy feed {url} (auth={auth}) failed: {e}')
            last = e
    raise OSError(f'deploy feed read failed: {last}')


def live_build(this, generated):
    """The entry for the run that writes the feed: the build it is shipped in is the live one."""
    return {'run_number': this.get('number'), 'html_url': f'https://github.com/{this["repo"]}/actions/runs/{this["id"]}',
            'event': this.get('event'), 'run_started_at': this.get('started') or generated,
            'deploy': 'success', 'deployed_at': generated, 'this_build': True}


def last_deploy(repo, runs, get, this, generated):
    """The newest deploy from main, as a dict, or None when every listed run on main was read and none deployed.

    runs: the repository's workflow runs, newest first, as the API lists them. get(url) returns parsed JSON.
    this: the run writing the feed ({'repo', 'id', 'number', 'event', 'started'}), or None outside Actions.
    For this repository the run writing the feed is the live build, wherever it sits in the list and also when the
    list lacks it: a re-run keeps its id and its old place, so newer runs may be listed above it.
    Otherwise a run is a candidate when it is the Conformity workflow on main and not a pull request, and counts when
    its deploy job ran: a skipped or missing deploy job (the gate blocked it, or the run deploys nothing) passes to the
    next older run, since the gate record already shows a block. A cancelled deploy job counts: the build did not go
    live. After JOB_READS runs read without a deploy the search stops with a marker, {'deploy': None, 'searched': n},
    so the page can tell "stopped looking" from "none found".
    """
    if this and repo == this.get('repo') and this.get('id'):
        listed = next((r for r in runs if str(r.get('id')) == str(this['id'])), None)
        if listed is not None:
            this = dict(this, number=listed.get('run_number'), event=listed.get('event'),
                        started=listed.get('run_started_at') or this.get('started'))
        return live_build(this, generated)
    reads = 0
    for r in runs:
        if r.get('name') != WORKFLOW or r.get('event') == 'pull_request' or r.get('head_branch') != 'main':
            continue
        if r.get('status') != 'completed':
            continue
        if reads >= JOB_READS:
            return {'deploy': None, 'searched': reads}
        reads += 1
        jobs = get(f'https://api.github.com/repos/{repo}/actions/runs/{r["id"]}/jobs?per_page=50').get('jobs', [])
        job = next((j for j in jobs if j.get('name') == DEPLOY_JOB), None)
        if job is None or job.get('conclusion') in (None, 'skipped'):
            continue
        return {'run_number': r.get('run_number'), 'html_url': r.get('html_url'), 'event': r.get('event'),
                'run_started_at': r.get('run_started_at'), 'deploy': job['conclusion'],
                'deployed_at': job.get('completed_at'), 'this_build': False}
    return None


def build(get, this, now, save=lambda out: None):
    """The feed as a dict. save(out) is called once the run lists are in and again at the end, so a slow or failed
    read of the deploy jobs never costs the run lists that the Inside landing page and Mission Control read. A
    repository whose read fails is left out of that part; a repository with no deploy found maps to None."""
    generated = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    out = {'generated': generated, 'repos': {}, 'last_deploy': {}}
    for repo in REPOS:
        try:
            runs = get(f'https://api.github.com/repos/{repo}/actions/runs?per_page=15')['workflow_runs']
            out['repos'][repo] = [{k: r.get(k) for k in KEEP} for r in runs]
        except (OSError, KeyError) as e:
            print(f'::warning::deploy feed: run list for {repo} failed: {e}')
    save(out)
    for repo in REPOS:
        try:
            main = get(f'https://api.github.com/repos/{repo}/actions/runs?branch=main&per_page=30')['workflow_runs']
            out['last_deploy'][repo] = last_deploy(repo, main, get, this, generated)
        except (OSError, KeyError) as e:
            print(f'::warning::deploy feed: last deploy for {repo} failed: {e}')
    save(out)
    return out


def main(argv):
    path = argv[0] if argv else 'inside/deploys.json'

    def save(out):
        with open(path, 'w') as f:
            json.dump(out, f, indent=1)

    this = {'repo': os.environ.get('GITHUB_REPOSITORY', ''), 'id': os.environ.get('GITHUB_RUN_ID', ''),
            'number': int(os.environ['GITHUB_RUN_NUMBER']) if os.environ.get('GITHUB_RUN_NUMBER', '').isdigit() else None,
            'event': os.environ.get('GITHUB_EVENT_NAME'), 'started': None}
    out = build(fetch, this, datetime.datetime.now(datetime.timezone.utc), save)
    print('deploy feed', {k: len(v) for k, v in out['repos'].items()},
          {k: (v or {}).get('deploy') for k, v in out['last_deploy'].items()})
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
