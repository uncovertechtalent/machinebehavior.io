#!/usr/bin/env python3
"""Tests for scripts/build_boards.py and the seat board block of scripts/build_inside_seats.py (ADR-0063).

The generator: a change review counts only from the owner's account or the review workflow, with the marker, and naming
the current head in its footer; green means every check done and passed or neutral, and at least one check; Approve takes
only a pull request that is ready, reviewed on its head, and green, and a draft or an unreviewed pull request stays in In
work on its seat and goes to Coming on the holder's board; a seat without an Approve list shows an approvable pull request
under Waits for the person; a decision goes to Waits for the person and to Yes or no; open security work (the area or a
label) shows nowhere and closed security work shows in Done with its tag; a ledger card never carries the record's id; a
card with a tracker id, a private address, or a price is held back and counted; an item on an area two seats hold lands
on both and once on the holder's board; the pipeline lands on the publisher only; an open item with no GitHub state stops
the build; every real card names and links its source; the card contract on the committed sample and on broken copies.

The renderer: the board opens the queue band; the real view opens first, a seat whose real view is empty opens on the
sample with a line that says why, and a page built without real cards says so; both views are in the markup with the
switch hidden until the script; every sample card says sample; the holder's board has four lists in the real view and
seven in the sample, the other seats three or four; seat tags only on the holder's board; the source is linked; titles are
escaped; a long list shows a count and a link; no ledger id in the page. Stdlib only.

    python3 scripts/test_build_boards.py

Exits 1 when a case fails.
"""
import copy, json, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_boards as bb  # noqa: E402
import build_inside_seats as bi  # noqa: E402
import test_build_cockpit as tc  # noqa: E402
import test_build_ledger as tl  # noqa: E402
import test_build_pipeline as tp  # noqa: E402

MB, PS = 'uncovertechtalent/machinebehavior.io', 'uncovertechtalent/cto-powersuit'
HEAD = 'a1b2c3d' + '0' * 33
FAILS = []


def ok(name, cond, detail=''):
    print(('ok   ' if cond else 'FAIL ') + name + ('' if cond else f'  {detail}'))
    if not cond:
        FAILS.append(name)


def seats():
    """The areas of the real seats file, so an area held by two seats is tested as it is."""
    def s(k, title, areas):
        return {'seat': k, 'title': title, 'holder': 'A. Holder', 'areas': areas, 'lens': ['Q?']}
    return [s('ceo', 'Chief executive', ['direction']), s('cto', 'Chief technology officer', ['delivery', 'operations', 'security', 'ai']),
            s('cfo', 'Chief financial officer', ['money']), s('chro', 'Chief people officer', ['people']),
            s('publisher', 'Publisher', ['delivery', 'knowledge']), s('cmo', 'Chief marketing officer', ['ai']),
            s('cko', 'Chief knowledge officer', ['knowledge'])]


def ck(items):
    return {'schema': 1, 'generated': '2026-12-18T15:00:00Z', 'owner': 'uncovertechtalent', 'repos': [MB, PS], 'items': items, 'untriaged': {}}


def led(items):
    return {'schema': 1, 'generated': '2026-12-18T15:00:00Z', 'source': 'x', 'window_days': 30, 'items': items}


def pipe(pieces):
    return {'schema': 1, 'generated': '2026-12-18T15:00:00Z', 'source': 'x', 'pieces': pieces}


def st(draft=False, approvable=False, security=False):
    return {'draft': draft, 'approvable': approvable, 'security': security}


def lists_of(cards, title):
    return sorted(c['list'] for c in cards if c['title'] == title)


def where(out, title):
    """Seat to list for every card with this title."""
    return {seat: [c['list'] for c in cards if c['title'] == title] for seat, cards in out.items() if any(c['title'] == title for c in cards)}


def comment(body, assoc='OWNER', login='uncovertechtalent'):
    return {'body': body, 'author_association': assoc, 'user': {'login': login}}


LOCAL = '<!-- powersuit:local-change-review -->\n## Change review\n\nFindings.\n\n<sub>Advisory review ... on head {}.</sub>'
CI = '<!-- machinebehavior:change-review -->\n## Change review\n\n<sub>Commit {}, [run](x). Advisory.</sub>'


def test_review_and_green():
    ok('a local review that names the head in its footer counts', bb.reviewed_on(HEAD, [comment(LOCAL.format(HEAD[:7]))]))
    ok('a review of an older head does not', not bb.reviewed_on(HEAD, [comment(LOCAL.format('fffffff'))]))
    ok('the review workflow\'s comment counts', bb.reviewed_on(HEAD, [comment(CI.format(HEAD[:7]), 'NONE', 'github-actions[bot]')]))
    ok('a comment from outside the owner\'s account does not',
       not bb.reviewed_on(HEAD, [comment(LOCAL.format(HEAD[:7]), 'NONE', 'someone')]))
    ok('a comment with no review marker does not', not bb.reviewed_on(HEAD, [comment(f'<sub>on head {HEAD[:7]}.</sub>')]))
    ok('a head named only in the review text, not its footer, does not',
       not bb.reviewed_on(HEAD, [comment(f'<!-- powersuit:local-change-review -->\nCommit {HEAD[:7]} did it.\n<sub>on head fffffff.</sub>')]))
    run = lambda c, s='completed': {'status': s, 'conclusion': c}  # noqa: E731
    ok('green: every check passed, neutral, or skipped', bb.green({'check_runs': [run('success'), run('neutral'), run('skipped')]}, {'total_count': 0, 'state': 'pending'}))
    ok('not green: a failed check', not bb.green({'check_runs': [run('success'), run('failure')]}, {}))
    ok('not green: a check still running', not bb.green({'check_runs': [run(None, 'in_progress')]}, {}))
    ok('not green: no check at all', not bb.green({'check_runs': []}, {}))
    ok('not green: every check skipped', not bb.green({'check_runs': [run('skipped'), run('skipped')]}, {}))
    ok('not green: a commit status that is not a success', not bb.green({'check_runs': [run('success')]}, {'total_count': 1, 'state': 'failure'}))
    ok('a security label is read in its forms', bb.security_label(['security']) and bb.security_label(['type: security'])
       and bb.security_label(['area:security']) and not bb.security_label(['securityish-not', 'docs']))


def test_place():
    items = [tc.item(MB, 1, 'delivery', 'in_progress', pr=True, title='Ready reviewed green', created='2026-12-01'),
             tc.item(MB, 2, 'delivery', 'in_progress', pr=True, title='A draft', created='2026-12-02'),
             tc.item(MB, 3, 'delivery', 'in_progress', pr=True, title='Ready, not reviewed', created='2026-12-03'),
             tc.item(MB, 4, 'money', 'in_progress', pr=True, title='Money pull request to approve', created='2026-12-04'),
             tc.item(MB, 5, 'operations', 'blocked', kind='decision', title='A decision on operations', created='2026-12-05'),
             tc.item(MB, 6, 'security', 'open', title='Open security finding', created='2026-12-06'),
             tc.item(MB, 7, 'delivery', 'open', title='Delivery issue with a security label', created='2026-12-07'),
             tc.item(MB, 8, 'security', 'done', title='Closed security fix', created='2026-12-01', closed='2026-12-10'),
             tc.item(MB, 9, 'ai', 'open', title='An AI issue', created='2026-12-08'),
             tc.item(MB, 10, 'delivery', 'dropped', title='Dropped item', created='2026-12-01', closed='2026-12-02'),
             tc.item(MB, 11, 'delivery', 'open', title='Move the box at 172.16.20.20', created='2026-12-08'),
             tc.item(PS, 12, 'money', 'done', pr=True, title='Price list at €40 a month', created='2026-12-01', closed='2026-12-09')]
    state = {f'{MB}#1': st(approvable=True), f'{MB}#2': st(draft=True), f'{MB}#3': st(), f'{MB}#4': st(approvable=True),
             f'{MB}#5': st(), f'{MB}#6': st(), f'{MB}#7': st(security=True), f'{MB}#9': st(), f'{MB}#11': st()}
    records = [tl.rec('vault-ab12', 'Ledger record of direction', 'direction', 'open', created='2026-12-01'),
               tl.rec('vault-cd34.2', 'Ledger record of money, done', 'money', 'done', created='2026-11-20', closed='2026-12-11'),
               tl.rec('vault-ef56', 'Mention of vault-zz99 in a title', 'delivery', 'open', created='2026-12-01')]
    pieces = [tp.piece('in-review', 'A piece in review', 'review', since='2026-12-10'),
              tp.piece('is-live', 'A live piece', 'live', since='2026-12-12', url='https://machinebehavior.io/research/is-live/')]
    out, held = bb.place(seats(), ck(items), led(records), pipe(pieces), state)

    ok('Approve: a ready, reviewed, green pull request on both seats that hold its area and on the holder\'s board',
       where(out, 'Ready reviewed green') == {'ceo': ['Approve'], 'cto': ['Approve'], 'publisher': ['Approve']}, str(where(out, 'Ready reviewed green')))
    ok('a draft stays in In work on its seats and goes to Coming on the holder\'s board',
       where(out, 'A draft') == {'ceo': ['Coming'], 'cto': ['In work'], 'publisher': ['In work']}, str(where(out, 'A draft')))
    ok('a ready pull request with no review on its head is not in Approve',
       where(out, 'Ready, not reviewed') == {'ceo': ['Coming'], 'cto': ['In work'], 'publisher': ['In work']})
    ok('a seat with no Approve list shows an approvable pull request under Waits for the person',
       where(out, 'Money pull request to approve') == {'ceo': ['Approve'], 'cfo': ['Waits for the person']}, str(where(out, 'Money pull request to approve')))
    ok('a decision waits for the person on its seat and is a Yes or no on the holder\'s board',
       where(out, 'A decision on operations') == {'ceo': ['Yes or no'], 'cto': ['Waits for the person']})
    ok('open security work shows nowhere, by area or by label',
       not where(out, 'Open security finding') and not where(out, 'Delivery issue with a security label'))
    ok('closed security work shows in Done with its tag',
       where(out, 'Closed security fix') == {'ceo': ['Done'], 'cto': ['Done']}
       and all(c.get('fn') == 'security' for c in out['cto'] if c['title'] == 'Closed security fix'))
    ok('the operations decision carries the CIO tag', all(c.get('fn') == 'CIO' for c in out['cto'] if c['title'] == 'A decision on operations'))
    ok('an area two seats hold lands on both: ai on CTO and CMO', where(out, 'An AI issue') == {'cto': ['In work'], 'cmo': ['In work']})
    ok('a card on the holder\'s board names the first seat that holds its area',
       {c['seat'] for c in out['ceo'] if c['title'] == 'Ready reviewed green'} == {'cto'}
       and {c['seat'] for c in out['ceo'] if c['title'] == 'Ledger record of direction'} == {'ceo'})
    ok('only the holder\'s board names a seat on its cards', all('seat' not in c for k, cs in out.items() if k != 'ceo' for c in cs))
    ok('a dropped item shows nowhere', not where(out, 'Dropped item'))
    ok('a private address and a price keep a card off the board, counted',
       not where(out, 'Move the box at 172.16.20.20') and not where(out, 'Price list at €40 a month') and len(held) == 3, f'held={held}')
    ok('the held cards are named by their public source', f'{PS.split("/")[1]} pull request 12' in held, str(held))
    ok('a tracker id in a title keeps the card off the board', not where(out, 'Mention of vault-zz99 in a title'))
    text = json.dumps(out)
    ok('no ledger record id on any card', 'vault-ab12' not in text and 'vault-cd34' not in text and 'vault-ef56' not in text)
    ok('an open ledger record of the chief executive\'s area is Coming on the holder\'s board',
       where(out, 'Ledger record of direction') == {'ceo': ['Coming']})
    ok('a done ledger record shows in Done on its seat', where(out, 'Ledger record of money, done') == {'ceo': ['Done'], 'cfo': ['Done']})
    ok('the pipeline lands on the publisher only: review waits, live is done',
       where(out, 'A piece in review') == {'publisher': ['Waits for the person']} and where(out, 'A live piece') == {'publisher': ['Done']})
    ok('every real card names and links its source', all(c.get('src') and c.get('url') for cs in out.values() for c in cs))
    ok('the live piece links the piece', any(c['url'] == 'https://machinebehavior.io/research/is-live/' for c in out['publisher']))
    ok('the ledger cards link the ledger on the board', all(c['url'] == '/inside/board/#ledger-h' for cs in out.values() for c in cs if c['src'].startswith('public ledger')))
    ok('Done is newest first', [c['title'] for c in out['ceo'] if c['list'] == 'Done'] == ['Ledger record of money, done', 'Closed security fix'],
       str([c['title'] for c in out['ceo'] if c['list'] == 'Done']))
    pair = [tc.item(MB, 20, 'people', 'open', title='Open, older', created='2026-12-01'),
            tc.item(MB, 21, 'people', 'blocked', title='Blocked, newer', created='2026-12-05'),
            tc.item(MB, 22, 'people', 'open', title='Open, newest', created='2026-12-09')]
    o, _ = bb.place(seats(), ck(pair), led([]), pipe([]), {f'{MB}#{n}': st() for n in (20, 21, 22)})
    ok('In work is blocked first, then oldest first', [c['title'] for c in o['chro']] == ['Blocked, newer', 'Open, older', 'Open, newest'],
       str([c['title'] for c in o['chro']]))
    long = [tc.item(MB, 30, 'people', 'open', title='L' * 200)]
    o, _ = bb.place(seats(), ck(long), led([]), pipe([]), {f'{MB}#30': st()})
    ok('a 200-character title is cut to the card limit, and the real file still keeps the contract',
       len(o['chro'][0]['title']) == bb.MAX_TITLE and bb.check({'schema': 1, 'sample': False, 'generated': '2026-12-18T15:00:00Z',
                                                                 'held': 0, 'seats': o}, 'real', [x['seat'] for x in seats()]) == [])
    doc = bb.real_doc(seats(), ck(items), led(records), pipe(pieces), state)
    ok('the real file keeps the card contract', bb.check(doc, 'real', [s['seat'] for s in seats()]) == [], str(bb.check(doc, 'real', [s['seat'] for s in seats()])))
    try:
        bb.place(seats(), ck(items), led([]), pipe([]), {k: v for k, v in state.items() if k != f'{MB}#9'})
        ok('an open item with no GitHub state stops the build', False)
    except SystemExit:
        ok('an open item with no GitHub state stops the build', True)


def test_contract():
    ids = [s['seat'] for s in seats()]
    real_ids = bb.seat_ids()
    sample = json.loads(bb.SAMPLE.read_text(encoding='utf-8'))
    ok('the committed sample keeps the card contract', bb.check(sample, 'sample', real_ids) == [], str(bb.check(sample, 'sample', real_ids)))
    ok('the committed sample covers every seat', set(sample['seats']) == set(real_ids))

    def fails(mut, view='sample', text=''):
        d = copy.deepcopy(sample)
        mut(d)
        errs = bb.check(d, view, ids)
        return bool(errs) and (not text or any(text in e for e in errs))
    ok('a sample file not marked sample fails', fails(lambda d: d.update(sample=False), text='sample: must be true'))
    ok('a card on a list its seat does not have fails', fails(lambda d: d['seats']['cfo'][0].update(list='Approve'), text='not a list'))
    ok('a sample card with a source key fails', fails(lambda d: d['seats']['cfo'][0].update(src='x'), text='unknown key'))
    ok('a card with a tracker id fails', fails(lambda d: d['seats']['cfo'][0].update(title='See vault-ab12'), text='tracker id'))
    ok('a card with a price fails', fails(lambda d: d['seats']['cfo'][0].update(title='Pay $300 now'), text='price'))
    for form in ('EUR 7,200 a year', 'Cost 40 €', 'Cost 40€', '1,200 euros'):
        ok(f'a price written as {form!r} fails', fails(lambda d, f=form: d['seats']['cfo'][0].update(title=f), text='price'))
    ok('a word like vault-notes is not a tracker id', not bb.held('Read the vault-notes page'))
    ok('a card with a private address fails', fails(lambda d: d['seats']['cfo'][0].update(title='On 10.0.0.5'), text='private IPv4'))
    ok('a seat tag off the holder\'s board fails', fails(lambda d: d['seats']['cfo'][0].update(seat='cto'), text='only a card on the holder'))
    ok('a seat that seats.json does not have fails', fails(lambda d: d['seats'].update(cxo=[]), text='not a seat'))
    real = {'schema': 1, 'sample': False, 'generated': '2026-12-18T15:00:00Z', 'held': 0,
            'seats': {'cto': [{'list': 'Done', 'title': 'T', 'lines': ['L'], 'src': 's'}]}}
    ok('a real card with no link fails', any('url is missing' in e for e in bb.check(real, 'real', ids)))
    real['seats']['cto'][0]['url'] = 'javascript:alert(1)'
    ok('a real card linking a script fails', any('not an https address' in e for e in bb.check(real, 'real', ids)))


def test_render():
    s = {x['seat']: x for x in seats()}
    sample = json.loads(bb.SAMPLE.read_text(encoding='utf-8'))
    real = {'schema': 1, 'sample': False, 'generated': '2026-12-18T15:00:00Z', 'held': 2, 'seats': {
        'ceo': [{'list': 'Approve', 'title': 'Ship <b>it</b>', 'lines': ['Ready.'], 'src': 'machinebehavior.io pull request 1',
                 'url': 'https://github.com/uncovertechtalent/machinebehavior.io/pull/1', 'seat': 'cto'}],
        'cto': [{'list': 'In work', 'title': f'Card {i}', 'lines': ['x'], 'src': 's', 'url': '/inside/'} for i in range(11)],
        'cmo': []}}
    ceo, cto, cmo, cfo = (bi.board_block(s[k], sample, real) for k in ('ceo', 'cto', 'cmo', 'cfo'))
    ok('the real view opens first', 'data-default="real"' in ceo and ceo.index('data-view="real"><p') < ceo.index('data-view="sample"><p'))
    ok('a seat whose real view is empty opens on the sample, with the line that says why',
       'data-default="sample"' in cmo and 'has no public record yet' in cmo and cmo.index('data-view="sample"><p') < cmo.index('data-view="real"><p'))
    ok('a seat with no real file entry is empty in the real view too', 'data-default="sample"' in cfo)
    nobuild = bi.board_block(s['cto'], sample, None)
    ok('a page built without real cards opens on real and says it has none',
       'data-default="real"' in nobuild and 'built without them' in nobuild)
    ok('both views are in the markup and the switch waits for the script', 'class="in-board-switch" role="group" aria-label="Cards to show" hidden' in cto
       and cto.count('class="in-board-view"') == 2)
    sample_view = cto[cto.index('data-view="sample"><p'):]
    ok('every sample card says sample', sample_view.count('<details') == sample_view.count('is-sample">sample') > 0)
    ok('the holder\'s board has four lists in the real view and seven in the sample',
       ceo.split('data-view="sample"><p')[0].count('class="in-blist"') == 4 and ceo.split('data-view="sample"><p')[1].count('class="in-blist"') == 7)
    ok('CTO has Approve, CFO does not', '<h4>Approve ' in cto and '<h4>Approve ' not in cfo)
    ok('seat tags only on the holder\'s board', '<span class="in-btag">CTO</span>' in ceo and '<span class="in-btag">' not in cfo.replace('in-btag is-', ''))
    ok('the source is linked', '<a href="https://github.com/uncovertechtalent/machinebehavior.io/pull/1">machinebehavior.io pull request 1</a>' in ceo)
    ok('titles are escaped', 'Ship &lt;b&gt;it&lt;/b&gt;' in ceo and '<b>it</b>' not in ceo)
    ok('a long list shows eight cards, a count, and a link', '3 more cards' in cto and cto.split('data-view="sample"><p')[0].count('<details') == 8)
    ok('the holder\'s board counts the cards held back', '2 cards held back' in ceo)


class FakeGitHub:
    """Stands in for bc.get and bc.pages: open and closed issue lists per repository, pull requests, comments, checks."""
    def __init__(self, open_=(), closed=(), pulls=None, comments=None, runs=None):
        self.open, self.closed, self.pulls = list(open_), list(closed), pulls or {}
        self.comments, self.runs = comments or {}, runs or {}

    def pages(self, path, params):
        if path.endswith('/comments'):
            return self.comments.get(int(path.split('/')[-2]), [])
        return self.open if params.get('state') == 'open' else self.closed

    def get(self, url):
        if '/pulls/' in url:
            return self.pulls[int(url.rsplit('/', 1)[1])]
        if url.endswith('/status'):
            return {'total_count': 0, 'state': 'pending'}
        return self.runs


def issue(n, labels=(), pr=False):
    d = {'number': n, 'labels': [{'name': x} for x in labels]}
    if pr:
        d['pull_request'] = {}
    return d


def with_github(fake, fn):
    get, pages = bb.bc.get, bb.bc.pages
    bb.bc.get, bb.bc.pages = fake.get, fake.pages
    try:
        return fn()
    finally:
        bb.bc.get, bb.bc.pages = get, pages


def stops(fn):
    try:
        fn()
        return False
    except SystemExit:
        return True


def test_fetch_state():
    open_pr = tc.item(MB, 1, 'delivery', 'in_progress', pr=True)
    open_issue = tc.item(MB, 2, 'delivery', 'open')
    done = tc.item(MB, 3, 'delivery', 'done', closed='2026-12-10')
    green = {'check_runs': [{'status': 'completed', 'conclusion': 'success'}]}
    review = [comment(LOCAL.format(HEAD[:7]))]
    ok_pull = {'state': 'open', 'draft': False, 'head': {'sha': HEAD}}
    fake = FakeGitHub(open_=[issue(1, pr=True), issue(2)], closed=[issue(3, ['security'])], pulls={1: ok_pull},
                      comments={1: review}, runs=green)
    st = with_github(fake, lambda: bb.fetch_state(ck([open_pr, open_issue, done])))
    ok('a ready pull request, reviewed on its head and green, may be approved', st[f'{MB}#1']['approvable'])
    ok('a closed item with a security label keeps it', st[f'{MB}#3']['security'])
    out, _ = bb.place(seats(), ck([open_pr, open_issue, done]), led([]), pipe([]), st)
    ok('closed security work with only a label shows in Done with its tag',
       all(c.get('fn') == 'security' for cs in out.values() for c in cs if c['title'] == 'Item 3'))
    gone = FakeGitHub(open_=[issue(1, pr=True)], pulls={1: ok_pull}, comments={1: review}, runs=green)
    ok('an open cockpit item GitHub no longer lists as open stops the build (stale cockpit)',
       stops(lambda: with_github(gone, lambda: bb.fetch_state(ck([open_pr, open_issue])))))
    merged = FakeGitHub(open_=[issue(1, pr=True)], pulls={1: dict(ok_pull, state='closed')}, comments={1: review}, runs=green)
    ok('a pull request that is no longer open stops the build (stale cockpit)',
       stops(lambda: with_github(merged, lambda: bb.fetch_state(ck([open_pr])))))
    draft = FakeGitHub(open_=[issue(1, pr=True)], pulls={1: dict(ok_pull, draft=True)}, comments={1: review}, runs=green)
    st = with_github(draft, lambda: bb.fetch_state(ck([open_pr])))
    ok('a draft is never approvable, whatever its review and checks', st[f'{MB}#1']['draft'] and not st[f'{MB}#1']['approvable'])
    import datetime
    now = datetime.datetime(2026, 12, 18, 15, 0, tzinfo=datetime.timezone.utc)
    ok('a cockpit read in this run is fresh; one from yesterday is stale',
       not bb.stale(dict(ck([]), generated='2026-12-18T14:30:00Z'), now) and bb.stale(dict(ck([]), generated='2026-12-17T15:00:00Z'), now))


TY = 'uncovertechtalent/tychat.io'
NOW = None


class RouteGitHub:
    """Stands in for GitHub for the pull requests the cockpit leaves out: raw issue lists per repository and state,
    the files of each pull request, single issues, pull requests, comments, and checks."""
    def __init__(self, raw, files=None, single=None, pulls=None, comments=None, runs=None):
        self.raw, self.files, self.single = raw, files or {}, single or {}
        self.pulls, self.comments, self.runs = pulls or {}, comments or {}, runs or {}

    def pages(self, path, params):
        n = path.split('/')[-2]
        if path.endswith('/files'):
            return self.files.get(int(n), [])
        if path.endswith('/comments'):
            return self.comments.get(int(n), [])
        repo = path.split('/')[1] + '/' + path.split('/')[2]
        want = 'open' if params.get('state') == 'open' else 'closed'
        return [i for i in self.raw.get(repo, []) if i['state'] == want]

    def get(self, url):
        if '/pulls/' in url:
            return self.pulls[int(url.rsplit('/', 1)[1])]
        if '/issues/' in url:
            n = int(url.rsplit('/', 1)[1])
            if n not in self.single:
                raise SystemExit(f'not found: {n}')
            return self.single[n]
        if url.endswith('/status'):
            return {'total_count': 0, 'state': 'pending'}
        return self.runs


def raw_pr(repo, n, state='open', merged=None, labels=(), body='', assoc='OWNER'):
    return {'number': n, 'title': f'Pull {n}', 'state': state, 'body': body, 'author_association': assoc,
            'labels': [{'name': x} for x in labels], 'created_at': '2026-12-01T10:00:00Z',
            'closed_at': merged, 'pull_request': {'merged_at': merged},
            'html_url': f'https://github.com/{repo}/pull/{n}'}


def raw_issue(repo, n, labels=(), state='open'):
    return {'number': n, 'title': f'Issue {n}', 'state': state, 'body': '', 'author_association': 'OWNER',
            'labels': [{'name': x} for x in labels], 'created_at': '2026-12-01T10:00:00Z', 'closed_at': None,
            'html_url': f'https://github.com/{repo}/issues/{n}'}


def test_pr_routes():
    import datetime
    now = datetime.datetime(2026, 12, 18, 15, 0, tzinfo=datetime.timezone.utc)
    routes = bb.load_routes(bb.ROUTES, bb.seat_ids())
    ok('the committed routes send both repositories to the CTO seat and research to the Publisher',
       routes['repo_seat'] == {MB: 'cto', PS: 'cto'} and routes['path_seat'] == [{'repo': MB, 'prefix': 'research/', 'seat': 'publisher'}])
    bad = Path(bb.ROOT / 'inside' / 'boards' / 'routes.json')
    try:
        bb.load_routes(type('P', (), {'read_text': lambda self, **k: bad.read_text(encoding='utf-8').replace('"cto"', '"cxo"', 1),
                                      'name': 'routes.json'})(), bb.seat_ids())
        ok('a route to a seat that does not exist breaks the routing contract', False)
    except bb.ContractError:
        ok('a route to a seat that does not exist breaks the routing contract', True)
    ok('closing keywords are read, other mentions are not', bb.closes('Closes #12, fixes: #13, see #14, Resolved #15') == [12, 13, 15])
    ok('a new page with its sitemap and llms.txt entries still goes by its folder',
       bb.path_seat(MB, [{'filename': 'research/p/index.html'}, {'filename': 'sitemap.xml'}, {'filename': 'llms.txt'}], routes) == 'publisher'
       and bb.path_seat(MB, [{'filename': 'sitemap.xml'}], routes) is None)
    ok('a pull request with no files matches no folder', bb.path_seat(MB, [], routes) is None and bb.path_seat(PS, [{'filename': 'research/a.md'}], routes) is None)
    good = {'state': 'open', 'draft': False, 'head': {'sha': HEAD}}
    review, green = [comment(LOCAL.format(HEAD[:7]))], {'check_runs': [{'status': 'completed', 'conclusion': 'success'}]}
    raw = {MB: [raw_pr(MB, 398),                                                   # ready, reviewed, green, no closing issue
                raw_pr(MB, 400, body='Closes #401'), raw_issue(MB, 401, ['area:knowledge']),
                raw_pr(MB, 402, state='closed', merged='2026-12-16T09:00:00Z'),    # merged, all files under research/
                raw_pr(MB, 412),                                                   # open, unlabelled, closes nothing
                raw_pr(MB, 403, body='Fixes #404'), raw_issue(MB, 404, ['security']),
                raw_pr(MB, 405, labels=['area:delivery']),                         # the cockpit owns it
                raw_pr(MB, 406, assoc='NONE'),                                     # untrusted author
                raw_pr(MB, 407, state='closed', merged='2026-12-15T09:00:00Z'),    # merged in the window
                raw_pr(MB, 408, state='closed', merged='2026-11-20T09:00:00Z'),    # merged before it
                raw_pr(MB, 409, state='closed'),                                   # closed unmerged
                raw_pr(MB, 410),                                                   # a draft
                raw_pr(MB, 411, body='Fixes #999')],                               # a closing reference that cannot be read                                                  # a draft
           PS: [raw_pr(PS, 137, body='closes #99')],                               # issue 99 read on its own
           TY: [raw_pr(TY, 5)]}                                                    # no default seat
    pulls = {n: dict(good) for n in (398, 400, 402, 403, 137)}
    pulls[410] = dict(good, draft=True)
    fake = RouteGitHub(raw, files={402: [{'filename': 'research/a.md'}, {'filename': 'research/b/c.md'}], 398: [{'filename': 'scripts/x.py'}]},
                       single={99: {'labels': [{'name': 'area:money'}]}}, pulls=pulls,
                       comments={n: review for n in pulls}, runs=green)
    base = dict(ck([]), repos=[MB, PS, TY])
    items = with_github(fake, lambda: bb.pr_items(base, routes, now))
    nums = {x['number'] for x in items}
    ok('unlabelled pull requests are read; labelled, untrusted, closed unmerged, old, unrouted, and unreadable ones are not',
       nums == {400, 402, 407, 137}, sorted(nums))
    full = dict(base, items=items)
    st = with_github(fake, lambda: bb.fetch_state(full))
    out, _ = bb.place(seats(), full, led([]), pipe([]), st)
    ok('an open, unlabelled pull request that closes nothing is on no board, ready or draft',
       all(f'Pull {n}' not in str(out) for n in (398, 410, 412)))
    labelled = dict(tc.item(MB, 398, 'delivery', 'in_progress', pr=True), title='Pull 398')
    full2 = dict(base, items=items + [labelled])
    st2 = with_github(fake, lambda: bb.fetch_state(full2))
    out2, _ = bb.place(seats(), full2, led([]), pipe([]), st2)
    ok('an open pull request with an area label, ready, reviewed and green, lands in Approve on the CTO seat and the holder\'s board',
       where(out2, 'Pull 398') == {'cto': ['Approve'], 'publisher': ['Approve'], 'ceo': ['Approve']}, where(out2, 'Pull 398'))
    ok('a pull request takes the area of the issue it closes',
       set(where(out, 'Pull 400')) == {'publisher', 'cko', 'ceo'} and set(where(out, 'Pull 137')) == {'cfo', 'ceo'}, (where(out, 'Pull 400'), where(out, 'Pull 137')))
    ok('a merged pull request whose files all sit under research/ is in Done on the Publisher seat',
       where(out, 'Pull 402') == {'publisher': ['Done'], 'ceo': ['Done']}, where(out, 'Pull 402'))
    ok('an open pull request that closes security work is on no board', 'Pull 403' not in str(out))
    ok('a merged unlabelled pull request is in Done on its default seat and the holder\'s board',
       where(out, 'Pull 407') == {'cto': ['Done'], 'ceo': ['Done']}, where(out, 'Pull 407'))


def test_security_hiding():
    """Open security work is on no board, however it is classified; merged security work is in Done with its tag."""
    import datetime
    now = datetime.datetime(2026, 12, 18, 15, 0, tzinfo=datetime.timezone.utc)
    routes = bb.load_routes(bb.ROUTES, bb.seat_ids())
    good = {'state': 'open', 'draft': False, 'head': {'sha': HEAD}}
    review, green = [comment(LOCAL.format(HEAD[:7]))], {'check_runs': [{'status': 'completed', 'conclusion': 'success'}]}
    raw = {MB: [raw_pr(MB, 501, labels=['area:security']),                                   # (a)
                raw_pr(MB, 502, body='Closes #512'), raw_issue(MB, 512, ['area:security']),   # (b)
                raw_pr(MB, 503, labels=['area:delivery', 'security']),                       # (c)
                raw_pr(MB, 504, state='closed', merged='2026-12-15T09:00:00Z', labels=['area:security']),  # (d)
                raw_pr(MB, 505, body='Closes #515'), raw_issue(MB, 515, ['area:delivery', 'security']),   # sec flag, open
                raw_pr(MB, 506, state='closed', merged='2026-12-15T09:00:00Z', body='Closes #516'),
                raw_issue(MB, 516, ['area:delivery', 'security'])]}                          # sec flag, merged
    pulls = {n: dict(good) for n in (501, 502, 503, 505)}
    fake = RouteGitHub(raw, pulls=pulls, comments={n: review for n in pulls}, runs=green)
    cockpit = [dict(tc.item(MB, 501, 'security', 'in_progress', pr=True), title='Pull 501'),
               dict(tc.item(MB, 503, 'delivery', 'in_progress', pr=True), title='Pull 503'),
               dict(tc.item(MB, 504, 'security', 'done', pr=True, closed='2026-12-15'), title='Pull 504')]
    base = dict(ck(cockpit), repos=[MB])
    items = with_github(fake, lambda: bb.pr_items(base, routes, now))
    ok('the unlabelled pull requests that close security work are read, and carry the security flag where the issue has one',
       {x['number']: (x['area'], x['sec']) for x in items} == {502: ('security', True), 505: ('delivery', True), 506: ('delivery', True)},
       {x['number']: (x['area'], x['sec']) for x in items})
    full = dict(base, items=cockpit + items)
    st = with_github(fake, lambda: bb.fetch_state(full))
    out, _ = bb.place(seats(), full, led([]), pipe([]), st)
    for n, why in ((501, '(a) labelled area:security'), (502, '(b) closing an issue of the security area'),
                   (503, '(c) labelled security and area:delivery'), (505, 'closing a security-labelled issue')):
        ok(f'an open pull request {why}, ready, reviewed and green, is on no board', where(out, f'Pull {n}') == {}, where(out, f'Pull {n}'))
    ok('(d) a merged pull request of the security area is in Done with the security tag',
       where(out, 'Pull 504') == {'cto': ['Done'], 'ceo': ['Done']}
       and all(c.get('fn') == 'security' for cs in out.values() for c in cs if c['title'] == 'Pull 504'), where(out, 'Pull 504'))
    ok('a merged pull request that closed a security-labelled issue is in Done with the security tag',
       'Done' in where(out, 'Pull 506').get('cto', []) and all(c.get('fn') == 'security' for cs in out.values() for c in cs if c['title'] == 'Pull 506'),
       where(out, 'Pull 506'))


def test_more_line():
    s = {x['seat']: x for x in seats()}
    sample = json.loads(bb.SAMPLE.read_text(encoding='utf-8'))
    done = [{'list': 'Done', 'title': f'Pull {i}', 'lines': ['Merged.'], 'src': f'machinebehavior.io pull request {i}',
             'url': f'https://github.com/{MB}/pull/{i}'} for i in range(9)]
    done += [{'list': 'Done', 'title': 'Rec', 'lines': ['Done.'], 'src': 'public ledger, Delivery', 'url': '/inside/board/#ledger-h'}]
    html = bi.board_block(s['cto'], sample, {'schema': 1, 'sample': False, 'generated': '2026-12-18T15:00:00Z', 'held': 0, 'seats': {'cto': done}})
    real = html.split('data-view="sample"><p')[0]
    ok('a cut Done list links the merged pull requests and the ledger file that hold every card',
       f'href="https://github.com/{MB}/pulls?q=is%3Apr+is%3Amerged"' in real and 'href="/inside/board/ledger.json"' in real and '2 more cards' in real)
    ok('no cut list promises a list below', 'follow below' not in html and 'follow below' not in bi.PAGE.read_text(encoding='utf-8'))


def test_page():
    page = bi.PAGE.read_text(encoding='utf-8')
    ok('the committed page has one board per seat', page.count('class="in-board" id="board-') == len(bb.seat_ids()))
    ok('no ledger record id inside a board', all('vault-' not in part.split('</div></div>', 1)[0] for part in page.split('class="in-board"')[1:]))
    ok('the board opens each queue band, before the decisions and the items',
       page.index('id="board-ceo"') < page.index('<h3>Decisions waiting</h3>'))


def main():
    test_review_and_green()
    test_place()
    test_fetch_state()
    test_pr_routes()
    test_security_hiding()
    test_contract()
    test_render()
    test_more_line()
    test_page()
    print(f'{len(FAILS)} failures')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
