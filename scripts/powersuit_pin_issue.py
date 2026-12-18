#!/usr/bin/env python3
"""Keep one open issue while the CTO powersuit pin is behind the newest release, and close it when the pin moves.

ADR-0062. ADR-0057 made a newer powersuit tag a warning on main and a failure on pull requests, and left one gap: a
stale pin with no pull request open shows only as a warning annotation on green runs, which nobody is told about. This
script closes the gap with the workflow token: on main (push, manual and weekly runs) it opens one issue on the board
when site/powersuit.yml pins a release older than the newest v* tag, updates its title when a newer tag appears, and
closes it with a comment once the pin is the newest release. It never opens a pull request and holds no credential of
its own; an issue opened with the workflow token starts no workflow.

The issue is found by a marker in its body and its author, so a person's issue with a similar title is never touched.
When the tag list cannot be read, or does not hold the pin, or the pin is not a vX.Y.Z tag, nothing changes: an open
issue stays open, since none of these proves that the pin moved. The version order is the one of
build_powersuit.newer_tags; scripts/test_powersuit_pin_issue.py holds the two to the same answer.

Run from the repo root:  GH_TOKEN=... python3 scripts/powersuit_pin_issue.py
"""
import http.client, json, os, subprocess, sys, urllib.error, urllib.request
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repository
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mini_yaml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REPO = 'uncovertechtalent/machinebehavior.io'
API = f'https://api.github.com/repos/{REPO}'
MARKER = '<!-- powersuit-pin-issue -->'
BOT = 'github-actions[bot]'
LABELS = ['type: chore', 'area: site']


def tags(repo_url):
    """All v* release tags on the remote, or None when the remote cannot be read."""
    try:
        r = subprocess.run(['git', 'ls-remote', '--tags', '--refs', repo_url + '.git', 'v*'],
                           capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None
    if r.returncode:
        return None
    return [line.split('refs/tags/', 1)[1] for line in r.stdout.splitlines() if 'refs/tags/' in line]


def ver(tag):
    parts = tag[1:].split('.') if tag.startswith('v') else []
    return tuple(int(p) for p in parts) if len(parts) == 3 and all(p.isdigit() for p in parts) else None


def newest_above(pin, all_tags):
    """The newest release tag above the pin, or None when the pin is the newest."""
    above = [t for t in all_tags if ver(t) and ver(pin) and ver(t) > ver(pin)]
    return max(above, key=ver) if above else None


def proof(pin, all_tags):
    """True when the tag list can show whether the pin is behind: the pin is a vX.Y.Z tag and the list holds it."""
    return ver(pin) is not None and pin in all_tags


def title(pin, newest):
    return f'Powersuit pages: pin {pin} is behind release {newest}'


def body(pin, newest, repo_url):
    return f"""{MARKER}
The powersuit pages pin release {pin} in `site/powersuit.yml`, and {repo_url} has a newer release, {newest}. The pages call the pinned release the latest, so that line is now wrong.

Move the pin in one pull request, as in [ADR-0030](https://machinebehavior.io/inside/docs/eng/adr-0030-powersuit-pages-from-the-release/): set `ref` and `commit` in `site/powersuit.yml`, check each line of the file against the release, run `python3 scripts/build_powersuit.py`, and review the diff.

This issue was opened by the Conformity workflow ([ADR-0062](https://machinebehavior.io/inside/docs/eng/adr-0062-powersuit-pin-keeps-one-open-issue/)). It closes itself on the first run on main after the pin is the newest release.
"""


def plan(pin, newest, open_issue, repo_url):
    """What to do, as a list of (method, path, payload). open_issue is the bot's open pin issue or None."""
    if newest:
        want = {'title': title(pin, newest), 'body': body(pin, newest, repo_url)}
        if open_issue is None:
            return [('POST', '/issues', dict(want, labels=LABELS))]
        if open_issue.get('title') != want['title'] or open_issue.get('body') != want['body']:
            return [('PATCH', f'/issues/{open_issue["number"]}', want)]
        return []
    if open_issue is not None:
        n = open_issue['number']
        # Close first: if the comment then fails, no later run repeats it on a closed issue.
        return [('PATCH', f'/issues/{n}', {'state': 'closed', 'state_reason': 'completed'}),
                ('POST', f'/issues/{n}/comments', {'body': f'The pin is now {pin}, the newest release. Closed by the Conformity workflow.'})]
    return []


def find_open(issues):
    """The bot's open pin issue among the listed issues, or None. Pull requests are left out."""
    for i in issues:
        if 'pull_request' in i:
            continue
        if (i.get('user') or {}).get('login') == BOT and MARKER in (i.get('body') or ''):
            return i
    return None


def list_open(api, pages=10):
    """Every open issue, in pages of 100. The match is made in find_open, by author and marker, not by a server filter."""
    out = []
    for page in range(1, pages + 1):
        got = api('GET', f'/issues?state=open&per_page=100&page={page}')
        out.extend(got)
        if len(got) < 100:
            break
    return out


def call(method, path, payload=None):
    req = urllib.request.Request(API + path, method=method, data=None if payload is None else json.dumps(payload).encode(),
                                 headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'machinebehavior.io pin issue',
                                          'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def main(argv, read_tags=tags, api=call):
    src = mini_yaml.load_file(ROOT / 'site' / 'powersuit.yml')['source']
    repo_url, pin = src['repo'], src['ref']
    all_tags = read_tags(repo_url)
    if all_tags is None:
        print(f'::warning::powersuit pin issue: cannot list the tags of {repo_url}; nothing changed')
        return 0
    if not proof(pin, all_tags):
        print(f'::warning::powersuit pin issue: the pin {pin} is not a vX.Y.Z tag listed by {repo_url}; nothing changed')
        return 0
    newest = newest_above(pin, all_tags)
    open_issue = find_open(list_open(api))
    steps = plan(pin, newest, open_issue, repo_url)
    for method, path, payload in steps:
        api(method, path, payload)
    print(f'powersuit pin {pin}, newest above it: {newest or "none"}; '
          + ('; '.join(f'{m} {p}' for m, p, _ in steps) if steps else 'no change'))
    return 0


def run(argv, **kw):
    """main() with every API or read failure turned into a warning and exit 0: a red job check on the main commit is the
    false red that ADR-0057 removed. A lasting failure, such as a refused token, shows only as that warning."""
    try:
        return main(argv, **kw)
    except (OSError, http.client.HTTPException, KeyError, ValueError) as e:  # OSError covers URLError, timeouts, resets
        print(f'::warning::powersuit pin issue failed, nothing more changed: {e}')
        return 0


if __name__ == '__main__':
    sys.exit(run(sys.argv[1:]))
