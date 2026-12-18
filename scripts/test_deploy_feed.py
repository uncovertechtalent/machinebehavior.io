#!/usr/bin/env python3
"""Tests for scripts/deploy_feed.py with a fake GitHub API. Stdlib only, no network.

    python3 scripts/test_deploy_feed.py

Exits 1 when a case fails.
"""
import contextlib, datetime, io, json, sys
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repository
sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy_feed  # noqa: E402

FAILED = []
SITE = 'uncovertechtalent/machinebehavior.io'
OTHER = 'uncovertechtalent/tychat.io'
NOW = datetime.datetime(2026, 12, 18, 12, 0, tzinfo=datetime.timezone.utc)
GEN = '2026-12-18T12:00:00Z'


def case(name, got, want):
    if got != want:
        FAILED.append(f'{name}: got {got!r}, want {want!r}')


def run(i, event='push', status='completed', conclusion='success', branch='main', name='Conformity'):
    return {'id': i, 'name': name, 'event': event, 'status': status, 'conclusion': conclusion, 'head_branch': branch,
            'run_number': i, 'html_url': f'https://example.test/runs/{i}', 'run_started_at': '2026-12-18T10:00:00Z',
            'updated_at': '2026-12-18T10:08:00Z', 'display_title': f'change {i}'}


def jobs(deploy=None):
    js = [{'name': 'Conformity checks', 'conclusion': 'success'}, {'name': 'Script tests', 'conclusion': 'failure'}]
    if deploy is not None:
        js.append({'name': 'Deploy to Pages', 'conclusion': deploy, 'completed_at': '2026-12-18T10:07:00Z'})
    return {'jobs': js}


def getter(job_map, calls=None):
    def get(url):
        if calls is not None:
            calls.append(url)
        run_id = int(url.split('/runs/')[1].split('/')[0])
        return job_map[run_id]
    return get


def me(i, number=None):
    return {'repo': SITE, 'id': str(i), 'number': number, 'event': 'push', 'started': None}


def pick(runs, job_map, this=None):
    calls = []
    got = deploy_feed.last_deploy(SITE, runs, getter(job_map, calls), this, GEN)
    return got, calls


# A red Script tests job (the pin drift of October to December) leaves a green deploy: the site is judged by the deploy.
got, _ = pick([run(5, conclusion='failure')], {5: jobs('success')})
case('red advisory job, green deploy', (got['deploy'], got['run_number'], got['this_build']), ('success', 5, False))
case('deployed_at is the deploy job end', got['deployed_at'], '2026-12-18T10:07:00Z')

# A failed Pages deploy (25 November, 11 December) is a failed deploy.
got, _ = pick([run(7, conclusion='failure')], {7: jobs('failure')})
case('failed deploy job', got['deploy'], 'failure')

# Pull request runs and runs of other workflows or branches deploy nothing and are passed over without a read.
got, calls = pick([run(9, event='pull_request', conclusion='failure', branch='fix'), run(8, name='Change review'),
                   run(6, branch='other'), run(4)], {4: jobs('success')})
case('pull request and other runs skipped', got['run_number'], 4)
case('only the candidate is read', len(calls), 1)
# A pull request from a fork's branch named main carries head_branch main; the event still rules it out.
got, calls = pick([run(15, event='pull_request', conclusion='failure'), run(14)], {15: jobs('failure'), 14: jobs('success')})
case('pull request from a branch named main skipped', (got['run_number'], len(calls)), (14, 1))

# A blocked gate skips the deploy job: the next older run that deployed is the live build.
got, _ = pick([run(11, conclusion='failure'), run(10)], {11: jobs('skipped'), 10: jobs('success')})
case('skipped deploy passes to the older run', got['run_number'], 10)
got, _ = pick([run(13, conclusion='failure'), run(12)], {13: jobs(None), 12: jobs('failure')})
case('missing deploy job passes to the older run', (got['run_number'], got['deploy']), (12, 'failure'))

# This run, still in progress, is the live build: the feed ships inside it.
got, calls = pick([run(21, status='in_progress', conclusion=None), run(20, conclusion='failure')],
                  {20: jobs('failure')}, this=me(21))
case('own run is the live build', (got['run_number'], got['deploy'], got['this_build'], got['deployed_at']),
     (21, 'success', True, GEN))
case('own run needs no job read', calls, [])

# A re-run keeps its id and its old place: newer runs listed above it never decide what is live.
got, calls = pick([run(23, conclusion='failure'), run(22), run(21, status='in_progress', conclusion=None)],
                  {23: jobs('failure'), 22: jobs('success')}, this=me(21))
case('re-run below newer runs is still the live build', (got['run_number'], got['this_build'], calls), (21, True, []))

# The own run missing from the listed runs is still the live build, from the run's own environment.
got, _ = pick([run(30)], {30: jobs('failure')}, this=me(77, number=640))
case('own run not listed', (got['run_number'], got['this_build'], got['html_url']),
     (640, True, f'https://github.com/{SITE}/actions/runs/77'))
case('own run not listed: start falls back to the feed time', got['run_started_at'], GEN)

# Outside Actions (no own run), another run still in progress is not judged yet.
got, _ = pick([run(31, status='in_progress', conclusion=None), run(30)], {30: jobs('success')})
case('other run in progress skipped', got['run_number'], 30)

# The own-run rule holds only for this repository: a tychat.io run with the same id is an ordinary run.
got = deploy_feed.last_deploy(OTHER, [run(21, status='in_progress', conclusion=None)], getter({}), me(21), GEN)
case('own run only in own repository', got, None)

# A cancelled deploy job is a deploy that did not go live.
got, _ = pick([run(32, conclusion='cancelled')], {32: jobs('cancelled')})
case('cancelled deploy counts', got['deploy'], 'cancelled')

# Reads are bounded: after JOB_READS completed runs without a deploy, the search stops with a marker that says so.
many = [run(100 + i) for i in range(10)]
got, calls = pick(many, {100 + i: jobs('skipped') for i in range(10)})
case('bounded job reads', (got, len(calls)), ({'deploy': None, 'searched': deploy_feed.JOB_READS}, deploy_feed.JOB_READS))

# Every listed run read, none deployed, under the limit: None, which the page reads as "none found".
got, _ = pick([run(41), run(40)], {41: jobs('skipped'), 40: jobs(None)})
case('all read, none deployed', got, None)

case('no runs', pick([], {})[0], None)


# build(): both parts per repository; a failed read leaves that repository out and keeps the rest.
def api(url):
    if 'tychat' in url:
        raise OSError('down')
    if 'branch=main' in url:
        return {'workflow_runs': [run(41, status='in_progress', conclusion=None), run(40)]}
    if '/jobs' in url:
        return jobs('success')
    return {'workflow_runs': [run(42, event='pull_request', branch='x'), run(41, status='in_progress', conclusion=None)]}


saved = []
with contextlib.redirect_stdout(io.StringIO()):
    out = deploy_feed.build(api, me(41, number=41), NOW, lambda o: saved.append(json.loads(json.dumps(o))))
case('generated', out['generated'], GEN)
case('run list keeps every event', [r['event'] for r in out['repos'][SITE]], ['pull_request', 'push'])
case('run list keeps only the listed keys', sorted(out['repos'][SITE][0]), sorted(deploy_feed.KEEP))
case('last deploy is this build', (out['last_deploy'][SITE]['run_number'], out['last_deploy'][SITE]['this_build']), (41, True))
case('failed repository left out', (OTHER in out['repos'], OTHER in out['last_deploy']), (False, False))
case('saved twice: run lists first, then the deploys', [sorted(o['last_deploy']) for o in saved], [[], [SITE]])
case('first save already has the run lists', SITE in saved[0]['repos'], True)

# fetch: a timeout while reading with the token still gets the anonymous try.
import urllib.request  # noqa: E402
tries = []


class Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_urlopen(req, timeout=None):
    tries.append('Authorization' in req.headers)
    if len(tries) == 1:
        raise TimeoutError('read timed out')
    return Body(b'{"ok": true}')


real_urlopen, real_env = urllib.request.urlopen, deploy_feed.os.environ.get('GH_TOKEN')
urllib.request.urlopen = fake_urlopen
deploy_feed.os.environ['GH_TOKEN'] = 'test-token'
try:
    with contextlib.redirect_stdout(io.StringIO()):
        got = deploy_feed.fetch('https://api.github.com/x')
finally:
    urllib.request.urlopen = real_urlopen
    if real_env is None:
        deploy_feed.os.environ.pop('GH_TOKEN', None)
    else:
        deploy_feed.os.environ['GH_TOKEN'] = real_env
case('timeout with the token, then anonymous', (got, tries), ({'ok': True}, [True, False]))

if FAILED:
    print('\n'.join(FAILED))
    sys.exit(1)
print('deploy_feed: all cases pass')
