#!/usr/bin/env python3
"""Tests for scripts/powersuit_pin_issue.py with a fake tag list and a fake GitHub API. Stdlib only, no network.

    python3 scripts/test_powersuit_pin_issue.py

Exits 1 when a case fails.
"""
import contextlib, io, sys
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repository
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mini_yaml  # noqa: E402
import powersuit_pin_issue as pin  # noqa: E402

FAILED = []
URL = 'https://github.com/uncovertechtalent/cto-powersuit'


def case(name, got, want):
    if got != want:
        FAILED.append(f'{name}: got {got!r}, want {want!r}')


def bot_issue(n, p, newest, **kw):
    return dict({'number': n, 'user': {'login': pin.BOT}, 'title': pin.title(p, newest), 'body': pin.body(p, newest, URL)}, **kw)


# The newest tag above the pin; versions compare as numbers, not as text.
case('newest above', pin.newest_above('v0.9.0', ['v0.8.1', 'v0.9.0', 'v0.10.0', 'v0.9.1']), 'v0.10.0')
case('pin is newest', pin.newest_above('v0.9.0', ['v0.8.1', 'v0.9.0']), None)
case('odd tags ignored', pin.newest_above('v0.9.0', ['v1.0.0-rc1', 'vnext', 'v0.9.0']), None)
case('no tags', pin.newest_above('v0.9.0', []), None)

# Stale pin, no issue: one issue with the labels the board needs.
steps = pin.plan('v0.9.0', 'v0.10.0', None, URL)
case('open: one call', [(m, p) for m, p, _ in steps], [('POST', '/issues')])
case('open: title', steps[0][2]['title'], 'Powersuit pages: pin v0.9.0 is behind release v0.10.0')
case('open: labels', steps[0][2]['labels'], ['type: chore', 'area: site'])
case('open: marker in body', pin.MARKER in steps[0][2]['body'], True)

# Stale pin, issue up to date: nothing. A newer tag since: the title and body follow.
case('up to date: no call', pin.plan('v0.9.0', 'v0.10.0', bot_issue(7, 'v0.9.0', 'v0.10.0'), URL), [])
steps = pin.plan('v0.9.0', 'v0.11.0', bot_issue(7, 'v0.9.0', 'v0.10.0'), URL)
case('newer tag: patch', [(m, p) for m, p, _ in steps], [('PATCH', '/issues/7')])
case('newer tag: new title', steps[0][2]['title'], 'Powersuit pages: pin v0.9.0 is behind release v0.11.0')

# Pin moved: comment, then close. Nothing open and nothing stale: nothing.
steps = pin.plan('v0.10.0', None, bot_issue(7, 'v0.9.0', 'v0.10.0'), URL)
case('moved: comment then close', [(m, p) for m, p, _ in steps], [('POST', '/issues/7/comments'), ('PATCH', '/issues/7')])
case('moved: closed as completed', steps[1][2], {'state': 'closed', 'state_reason': 'completed'})
case('quiet', pin.plan('v0.10.0', None, None, URL), [])

# Only the bot's issue with the marker counts; a person's issue and pull requests are never touched.
person = {'number': 3, 'user': {'login': 'someone'}, 'title': 'Powersuit pages: pin v0.9.0 is behind release v0.10.0', 'body': pin.MARKER}
no_marker = {'number': 4, 'user': {'login': pin.BOT}, 'title': 'other', 'body': 'other text'}
pr = dict(bot_issue(5, 'v0.9.0', 'v0.10.0'), pull_request={})
case('find: person, no marker, pull request skipped', pin.find_open([person, no_marker, pr]), None)
case('find: bot issue', pin.find_open([person, bot_issue(6, 'v0.9.0', 'v0.10.0')])['number'], 6)
case('find: empty body', pin.find_open([{'number': 8, 'user': {'login': pin.BOT}, 'body': None}]), None)


# main(): reads the real pin, lists issues by the bot, and calls the API in order. Unreadable tags change nothing.
def fake_api(issues):
    calls = []

    def api(method, path, payload=None):
        calls.append((method, path))
        return issues if method == 'GET' else {}
    return api, calls


real_pin = mini_yaml.load_file(pin.ROOT / 'site' / 'powersuit.yml')['source']['ref']
major, minor, patch = pin.ver(real_pin)
newer = f'v{major}.{minor + 1}.0'
with contextlib.redirect_stdout(io.StringIO()):
    api, calls = fake_api([])
    pin.main([], read_tags=lambda u: [real_pin, newer], api=api)
    case('main: list then open', [m for m, _ in calls], ['GET', 'POST'])
    case('main: lists the bot issues', 'creator=github-actions%5Bbot%5D' in calls[0][1], True)
    api, calls = fake_api([bot_issue(9, 'v0.0.1', real_pin)])
    pin.main([], read_tags=lambda u: [real_pin], api=api)
    case('main: pin newest, closes', calls, [('GET', '/issues?state=open&creator=github-actions%5Bbot%5D&per_page=100'),
                                            ('POST', '/issues/9/comments'), ('PATCH', '/issues/9')])
    api, calls = fake_api([bot_issue(9, 'v0.0.1', real_pin)])
    case('main: unreadable tags, exit 0', pin.main([], read_tags=lambda u: None, api=api), 0)
    case('main: unreadable tags, no call', calls, [])

if FAILED:
    print('\n'.join(FAILED))
    sys.exit(1)
print('powersuit_pin_issue: all cases pass')
