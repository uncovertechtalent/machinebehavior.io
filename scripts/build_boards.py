#!/usr/bin/env python3
"""The seat boards on the Inside landing page (ADR-0063): one board per seat in the queue band of its dashboard (ADR-0049),
with two sets of cards and a switch between them.

    python3 scripts/build_boards.py           check inside/boards/sample.json, and inside/boards/real.json when it exists
    python3 scripts/build_boards.py --check   the same; exit 1 when a file breaks its contract
    python3 scripts/build_boards.py --fetch   read the state of the open pull requests on GitHub, place every public
                                              record on its seat's lists, and write inside/boards/real.json

Two files, one card contract. inside/boards/sample.json is committed: invented cards for an invented company, the file
marked sample: true, as inside/finance/sample.json is (ADR-0061). inside/boards/real.json is written by the deploy job
(artifact only, never committed): the cards that public records give, each naming and linking its source. Its sources are
the cockpit's issues and pull requests (inside/cockpit/cockpit.json, ADR-0031, read fresh in the step before), the house
ledger's records with the label public (inside/board/ledger.json, ADR-0050), and the publishing pipeline
(inside/publisher/pipeline.json, ADR-0050). The GitHub read adds what the cockpit does not keep: whether an open pull
request is a draft, whether a posted change review names its current head, whether its checks are green, and whether an
open item carries a security label.

The rules, each with a test in scripts/test_build_boards.py:
- Approve takes a pull request only when it is ready (not a draft), a change review from the owner's account or the
  review workflow names its current head, and every check on that head is done and green. Anything else open stays in
  In work on its seat and goes to Coming on the holder's board.
- Security work shows only when it is closed: an open item with the area security or a security label is left out.
- A card never carries a ledger record's id, and a card whose text holds a private pattern (vault_export.PRIVATE), a
  tracker id, or a price is held back and counted, never rewritten.
- An item sits on every seat whose areas hold its area, as the queue band already places it; on the holder's board it
  shows once, tagged with the first seat in masthead order that holds the area.

Stdlib only. Tests: python3 scripts/test_build_boards.py.
"""
import datetime, json, os, re, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_cockpit as bc, build_ledger as bl, build_masthead as bm, build_pipeline as bp, vault_export as ve  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / 'inside' / 'boards' / 'sample.json'
REAL = ROOT / 'inside' / 'boards' / 'real.json'
ROUTES = ROOT / 'inside' / 'boards' / 'routes.json'
SCHEMA = 1
CEO = 'ceo'

# The lists. The holder's board on the chief executive's seat keeps the private board's seven in the sample view; in the
# real view it has only the four that public data can fill (ADR-0063). Every other seat has three, and the two seats that
# open pull requests have Approve as well.
CEO_SAMPLE = ['Now', 'This week', 'Yes or no', 'Approve', 'When you like', 'Coming', 'Done']
CEO_REAL = ['Yes or no', 'Approve', 'Coming', 'Done']
APPROVE_SEATS = ('cto', 'publisher')
FUNCTION_TAGS = ('CIO', 'security')
AREA_TAG = {'operations': 'CIO', 'security': 'security'}  # seats.json ties no function to an area; the board tags by area

TOP_KEYS = {'sample': {'schema', 'sample', 'seats'}, 'real': {'schema', 'sample', 'generated', 'held', 'seats'}}
CARD_KEYS = {'list', 'title', 'lines'}
OPTIONAL = {'sample': {'seat', 'fn', 'due', 'ifnot'}, 'real': {'seat', 'fn', 'src', 'url'}}
MAX_TITLE, MAX_LINE, MAX_LINES, MAX_SHORT = 160, 300, 4, 120
MAX_BYTES = 256 * 1024

# What the board's own filter holds back, besides the private patterns of the vault exports.
TRACKER_ID = re.compile(r'\bvault-[a-z0-9]{4}(?:\.\d+)*\b', re.I)  # a bead id is four characters; vault-notes is not one
PRICE = re.compile(r'[€$£]\s?\d|\d\s?[€$£]|\b(?:EUR|USD|GBP)\s?\d|\b\d[\d.,]*\s?(?:EUR|USD|GBP|euros?|dollars?)\b', re.I)

# A change review: the local reviewer's comment and the review workflow's, each naming the head it read in its footer.
REVIEW_MARKER = re.compile(r'<!-- (?:powersuit:local-change-review|machinebehavior:change-review|powersuit:change-review) -->')
FOOTER = re.compile(r'<sub>(.*?)</sub>', re.S)
FOOTER_HEAD = re.compile(r'\b(?:on head|Commit)\s+([0-9a-f]{7,40})\b')
REVIEW_BOT = 'github-actions[bot]'
GREEN = ('success', 'neutral', 'skipped')  # skipped: the review workflow skips until its key is set
STALE_MINUTES = 60  # the cockpit read just before this step; an older cockpit means that read failed
SECURITY_LABEL = re.compile(r'(?:^|[:\s])security\b', re.I)


class ContractError(Exception):
    pass


def seat_lists(seat, view):
    """The lists of a seat's board in a view, in board order."""
    if seat == CEO:
        return CEO_SAMPLE if view == 'sample' else CEO_REAL
    return ['In work', 'Waits for the person'] + (['Approve'] if seat in APPROVE_SEATS else []) + ['Done']


def held(text):
    """The names of the patterns a card text holds that keep the card off the page; empty when it may show."""
    hits = ve.private_hits(text)
    if TRACKER_ID.search(text):
        hits.append('tracker id')
    if PRICE.search(text):
        hits.append('price')
    return hits


def card_texts(c):
    return [c.get('title', '')] + list(c.get('lines') or []) + [c.get(k, '') for k in ('src', 'due', 'ifnot') if c.get(k)]


def _text(v, limit, where, errs):
    if not isinstance(v, str) or not v.strip():
        errs.append(f'{where}: not a non-empty string')
    elif len(v) > limit:
        errs.append(f'{where}: longer than {limit} characters')
    elif ve.hidden(v):
        errs.append(f'{where}: holds a control or format character')


def check_card(c, where, view, seat, seat_ids):
    if not isinstance(c, dict):
        return [f'{where}: not an object']
    errs = []
    extra = set(c) - CARD_KEYS - OPTIONAL[view]
    missing = CARD_KEYS - set(c)
    if missing:
        errs.append(f'{where}: missing {", ".join(sorted(missing))}')
    if extra:
        errs.append(f'{where}: unknown key {", ".join(sorted(extra))}')
    if errs:
        return errs
    if c['list'] not in seat_lists(seat, view):
        errs.append(f'{where}.list: {c["list"]!r} is not a list of the {seat} board in the {view} view')
    _text(c['title'], MAX_TITLE, f'{where}.title', errs)
    if not (isinstance(c['lines'], list) and len(c['lines']) <= MAX_LINES):
        errs.append(f'{where}.lines: a list of at most {MAX_LINES} lines')
    else:
        for i, line in enumerate(c['lines']):
            _text(line, MAX_LINE, f'{where}.lines[{i}]', errs)
    if 'seat' in c:
        if seat != CEO:
            errs.append(f'{where}.seat: only a card on the holder\'s board names its seat')
        elif c['seat'] not in seat_ids:
            errs.append(f'{where}.seat: {c["seat"]!r} is not a seat of seats.json')
    if 'fn' in c and c['fn'] not in FUNCTION_TAGS:
        errs.append(f'{where}.fn: not one of {list(FUNCTION_TAGS)}')
    for k in ('due', 'ifnot', 'src'):
        if k in c:
            _text(c[k], MAX_SHORT, f'{where}.{k}', errs)
    if view == 'real':
        for k in ('src', 'url'):
            if k not in c:
                errs.append(f'{where}: a real card names and links its source; {k} is missing')
        if 'url' in c and not (isinstance(c['url'], str) and (c['url'].startswith('https://') or (c['url'].startswith('/') and not c['url'].startswith('//')))
                               and not ve.hidden(c['url']) and len(c['url']) <= 300):
            errs.append(f'{where}.url: not an https address or a root-absolute path')
    hits = sorted({h for t in card_texts(c) if isinstance(t, str) for h in held(t)})
    if hits:
        errs.append(f'{where}: holds {", ".join(hits)}')
    return errs


def check(doc, view, seat_ids):
    """Every way a board file breaks its contract; an empty list means the page may show it."""
    if not isinstance(doc, dict):
        return ['not an object']
    errs = []
    keys = set(doc)
    if keys != TOP_KEYS[view]:
        errs.append(f'top keys: want {sorted(TOP_KEYS[view])}, have {sorted(keys)}')
    if doc.get('schema') != SCHEMA or isinstance(doc.get('schema'), bool):
        errs.append(f'schema: must be {SCHEMA}')
    if doc.get('sample') is not (view == 'sample'):
        errs.append(f'sample: must be {"true" if view == "sample" else "false"} in the {view} file')
    if view == 'real':
        if not (isinstance(doc.get('generated'), str) and bc.GENERATED_RX.fullmatch(doc['generated'])):
            errs.append('generated: not a UTC timestamp like 2026-12-18T15:00:00Z')
        if not (isinstance(doc.get('held'), int) and not isinstance(doc.get('held'), bool) and doc['held'] >= 0):
            errs.append('held: not a count')
    seats = doc.get('seats')
    if not isinstance(seats, dict):
        return errs + ['seats: not an object of seat to cards']
    for seat, cards in seats.items():
        if seat not in seat_ids:
            errs.append(f'seats.{seat}: not a seat of seats.json')
            continue
        if not isinstance(cards, list):
            errs.append(f'seats.{seat}: not a list of cards')
            continue
        for i, c in enumerate(cards):
            errs += check_card(c, f'seats.{seat}[{i}]', view, seat, seat_ids)
    return errs


def load(path, view, seat_ids):
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ContractError(f'{path.name}: larger than {MAX_BYTES} bytes')
    try:
        doc = json.loads(raw.decode('utf-8'))
    except ValueError as e:
        raise ContractError(f'{path.name}: not JSON: {e}')
    errs = check(doc, view, seat_ids)
    if errs:
        raise ContractError('\n'.join(errs))
    return doc


def seat_ids():
    return [s['seat'] for s in bm.load(bm.DATA)['seats']]


# ---------- the real cards ----------
def key(x):
    return f'{x["repo"]}#{x["number"]}'


def reviewed_on(head, comments):
    """True when a change review names this head in its footer: the local reviewer's comment from the owner's account
    and its collaborators, or the review workflow's from the Actions bot (a fork's run has no token to comment)."""
    for c in comments or []:
        body = c.get('body') or ''
        if not REVIEW_MARKER.search(body):
            continue
        who = (c.get('user') or {}).get('login', '')
        if c.get('author_association') not in bc.TRUSTED and who != REVIEW_BOT:
            continue
        for foot in FOOTER.findall(body):
            if any(head.startswith(sha) for sha in FOOTER_HEAD.findall(foot)):
                return True
    return False


def green(runs, status):
    """True when the head has at least one passed check and every check is done and passed, neutral, or skipped, and
    any commit status is a success. No check at all, or only skipped ones, is not green."""
    rs = runs.get('check_runs') if isinstance(runs, dict) else None
    if not rs:
        return False
    if any(r.get('status') != 'completed' or r.get('conclusion') not in GREEN for r in rs):
        return False
    if not any(r.get('conclusion') == 'success' for r in rs):  # a head whose every check was skipped is not green
        return False
    if isinstance(status, dict) and status.get('total_count') and status.get('state') != 'success':
        return False
    return True


def security_label(names):
    return any(SECURITY_LABEL.search(n) for n in names)


def fetch_state(ck):
    """For every open cockpit item: its security label, and for a pull request whether it is a draft and whether it may
    be approved; for every closed one in the window, its security label. An open item that GitHub no longer lists as
    open, or a pull request that is no longer open, means the cockpit is out of date, and the build stops: no real.json
    is written and the page keeps its committed copy. Any failed read stops it the same way."""
    out = {}
    live = [x for x in ck['items'] if x['status'] in bc.OPEN_STATUSES]
    done = [x for x in ck['items'] if x['status'] == 'done']
    for repo in sorted({x['repo'] for x in live + done}):
        labels = {i['number']: [l['name'] for l in i.get('labels') or []] for i in bc.pages(f'repos/{repo}/issues', {'state': 'open'})}
        open_now = set(labels)
        mine_done = [x for x in done if x['repo'] == repo]
        if mine_done:
            since = min(x['closed'] for x in mine_done) + 'T00:00:00Z'
            for i in bc.pages(f'repos/{repo}/issues', {'state': 'closed', 'since': since}):
                labels.setdefault(i['number'], [l['name'] for l in i.get('labels') or []])
            for x in mine_done:
                out[key(x)] = {'draft': False, 'approvable': False, 'security': security_label(labels.get(x['number'], []))}
        for x in (i for i in live if i['repo'] == repo):
            if x['number'] not in open_now:
                raise SystemExit(f'build_boards: {key(x)} is open in the cockpit but not on GitHub; the cockpit is out of date')
            st = {'draft': False, 'approvable': False, 'security': security_label(labels[x['number']])}
            if x['pr']:
                pr = bc.get(f'{bc.API}/repos/{repo}/pulls/{x["number"]}')
                if pr.get('state') != 'open':
                    raise SystemExit(f'build_boards: {key(x)} is open in the cockpit but {pr.get("state")} on GitHub; the cockpit is out of date')
                st['draft'] = bool(pr.get('draft'))
                head = (pr.get('head') or {}).get('sha') or ''
                if not st['draft'] and re.fullmatch(r'[0-9a-f]{40}', head):
                    comments = bc.pages(f'repos/{repo}/issues/{x["number"]}/comments', {})
                    runs = bc.get(f'{bc.API}/repos/{repo}/commits/{head}/check-runs?per_page=100')
                    status = bc.get(f'{bc.API}/repos/{repo}/commits/{head}/status')
                    st['approvable'] = reviewed_on(head, comments) and green(runs, status)
            out[key(x)] = st
    return out


CLOSES = re.compile(r'\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+#(\d+)\b', re.I)  # GitHub's closing keywords, same repository
PREFIX_RX = re.compile(r'[a-z0-9][a-z0-9._-]*/')


def load_routes(path, seat_ids):
    """The routing of pull requests without an area label: a default seat per repository, a seat for pull requests whose
    files all sit under one folder, and the days a merged one stays in Done."""
    doc = json.loads(path.read_text(encoding='utf-8'))
    errs = []
    if set(doc) != {'schema', 'repo_seat', 'path_seat', 'shared_files', 'done_days'} or doc.get('schema') != SCHEMA:
        errs.append('keys or schema')
    for repo, seat in (doc.get('repo_seat') or {}).items():
        if not bc.REPO_RX.fullmatch(repo) or seat not in seat_ids:
            errs.append(f'repo_seat {repo}: {seat}')
    for r in doc.get('path_seat') or []:
        if set(r) != {'repo', 'prefix', 'seat'} or not bc.REPO_RX.fullmatch(str(r.get('repo'))) or not PREFIX_RX.fullmatch(str(r.get('prefix'))) or r.get('seat') not in seat_ids:
            errs.append(f'path_seat {r}')
    if not (isinstance(doc.get('shared_files'), list) and all(isinstance(n, str) and PREFIX_RX.fullmatch(n + '/') for n in doc['shared_files'])):
        errs.append('shared_files: a list of file names')
    if not (isinstance(doc.get('done_days'), int) and 1 <= doc['done_days'] <= bc.WINDOW_DAYS):
        errs.append('done_days: 1 to the cockpit window')
    if errs:
        raise ContractError('\n'.join(f'{path.name}: {e}' for e in errs))
    return doc


def closes(body):
    return sorted({int(n) for n in CLOSES.findall(body or '')})


def path_seat(repo, files, routes):
    """The seat whose folder in this repository holds every changed file of a pull request, the shared index files
    (sitemap, llms.txt) left aside, or None."""
    names = [n for n in (f.get('filename') or '' for f in files) if n not in routes['shared_files']]
    for r in routes['path_seat']:
        if r['repo'] == repo and names and all(n.startswith(r['prefix']) for n in names):
            return r['seat']
    return None


def pr_items(ck, routes, now):
    """The pull requests the cockpit leaves out because they carry no area label: the open ones and those merged within
    the Done window, from trusted authors only. Each takes the area of an issue it closes. Only a merged one falls back to
    the seat of the folder that holds all its files, else its repository's default seat, and lands in Done; an open one
    with no area stays off every board (security work is not always labelled). An item carries
    'seat' when a seat, not an area, places it, and 'sec' when an issue it closes is security work."""
    start = (now - datetime.timedelta(days=routes['done_days'])).strftime('%Y-%m-%dT00:00:00Z')
    have = {key(x) for x in ck['items']}
    out = []
    for repo in ck['repos']:
        raw = bc.pages(f'repos/{repo}/issues', {'state': 'open'})
        raw += bc.pages(f'repos/{repo}/issues', {'state': 'closed', 'since': start})
        names = {i['number']: {l['name'] for l in i.get('labels') or []} for i in raw}
        for i in raw:
            pr = i.get('pull_request')
            if not pr or f'{repo}#{i["number"]}' in have or i.get('author_association') not in bc.TRUSTED:
                continue
            if bc.labelled(names[i['number']], 'area:', bc.AREA_KEYS) or 'kind:lead' in names[i['number']]:
                continue  # the cockpit owns labelled items
            merged = (pr.get('merged_at') or '')
            if i['state'] != 'open' and not merged >= start:
                continue  # closed unmerged, or merged before the window
            shut = closes(i.get('body'))
            try:
                for n in shut:
                    if n not in names:
                        names[n] = {l['name'] for l in (bc.get(f'{bc.API}/repos/{repo}/issues/{n}') or {}).get('labels') or []}
            except SystemExit:
                report(f'left off: {bc.short(repo)} pull request {i["number"]}, a closing reference could not be read')
                continue  # its security label is unknown, so it goes on no board
            area = next((a for a in (bc.labelled(names[n], 'area:', bc.AREA_KEYS) for n in shut) if a), None)
            seat = None
            if area is None and i['state'] == 'open':
                continue  # an open pull request shows only when classified: its own area label or a closed issue's area
            if area is None:
                ruled = any(r['repo'] == repo for r in routes['path_seat'])  # files are read only where a folder rule applies
                files = bc.pages(f'repos/{repo}/pulls/{i["number"]}/files', {}) if ruled else []
                seat = path_seat(repo, files, routes) or routes['repo_seat'].get(repo)
                if seat is None:
                    continue
            url = bc.item_url(repo, i['number'], True)
            if i.get('html_url') != url:
                raise SystemExit(f'build_boards: {i.get("html_url")} is not {url}')
            out.append({'repo': repo, 'number': i['number'], 'pr': True, 'title': bc.clean_title(i['title']), 'url': url,
                        'area': area, 'seat': seat, 'kind': None, 'sec': any(security_label(names[n]) for n in shut),
                        'status': 'in_progress' if i['state'] == 'open' else 'done', 'created': i['created_at'][:10],
                        'closed': merged[:10] if i['state'] != 'open' else None})
    return out


def stale(ck, now):
    """True when the cockpit data is older than the read the deploy job runs just before this step."""
    when = datetime.datetime.strptime(ck['generated'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    return now - when > datetime.timedelta(minutes=STALE_MINUTES)


def facts(ck, led, pipe, state, titles):
    """Every public record as one fact: where it comes from, whether it is open, and the words and link of its card.
    An open cockpit item with no state from the GitHub read stops the build (fail closed)."""
    out = []
    for x in ck['items']:
        if x['status'] == 'dropped':
            continue
        is_open = x['status'] in bc.OPEN_STATUSES
        st = state.get(key(x)) if is_open else state.get(key(x), {'draft': False, 'approvable': False, 'security': False})
        if st is None:
            raise SystemExit(f'build_boards: no GitHub state for the open item {key(x)}; real.json not written')
        kind = 'pull request' if x['pr'] else 'issue'
        if not is_open:
            line = f'{"Merged" if x["pr"] else "Closed"} on {x["closed"]}.'
        elif x['pr']:
            line = ('Ready, with a posted change review on its current head, and green.' if st['approvable']
                    else 'Draft pull request.' if st['draft']
                    else 'Ready; waits for a change review on its current head or for green checks.')
        elif x['kind'] == 'decision':
            line = 'Decision issue, marked blocked.' if x['status'] == 'blocked' else 'Decision issue.'
        else:
            line = {'open': 'Open issue.', 'in_progress': 'Issue in progress.', 'blocked': 'Issue, marked blocked.'}[x['status']]
        out.append({'from': 'cockpit', 'area': x['area'], 'seat': x.get('seat'), 'open': is_open, 'status': x['status'], 'kind': x['kind'],
                    'pr': x['pr'], 'draft': st['draft'], 'approvable': st['approvable'],
                    'security': x['area'] == 'security' or st['security'] or bool(x.get('sec')), 'created': x['created'], 'closed': x['closed'] or '',
                    'title': x['title'], 'lines': [line], 'src': f'{bc.short(x["repo"])} {kind} {x["number"]}', 'url': x['url']})
    for x in led['items']:
        is_open = x['status'] in bc.OPEN_STATUSES
        word = {'open': 'open', 'in_progress': 'in progress', 'blocked': 'marked blocked'}.get(x['status'])
        line = f'Ledger record, {word}.' if is_open else f'Ledger record, done on {x["closed"]}.'
        out.append({'from': 'ledger', 'area': x['area'], 'seat': None, 'open': is_open, 'status': x['status'], 'kind': x['kind'],
                    'pr': False, 'draft': False, 'approvable': False, 'security': x['area'] == 'security',
                    'created': x['created'], 'closed': x['closed'] or '', 'title': x['title'], 'lines': [line],
                    'src': f'public ledger, {titles.get(x["area"], x["area"])}', 'url': '/inside/board/#ledger-h'})
    for x in pipe['pieces']:
        is_open = x['stage'] != 'live'
        stage = {'idea': 'An idea.', 'drafting': 'Drafting.', 'review': 'Drafted; waits for the review.'}.get(x['stage'],
                                                                                                         f'Live since {x["since"]}.')
        out.append({'from': 'pipeline', 'area': None, 'seat': None, 'open': is_open, 'status': x['stage'], 'kind': None, 'pr': False,
                    'draft': False, 'approvable': False, 'security': False, 'created': x['since'],
                    'closed': '' if is_open else x['since'], 'title': x['title'],
                    'lines': [ve.one_line(x['standfirst'], MAX_LINE), stage],
                    'src': 'publisher pipeline', 'url': x['url'] or '/inside/publisher/pipeline.json'})
    return out


def seat_list(f, seat):
    """The list of a fact on a seat other than the holder's, or None when it does not show there."""
    if f['open'] and f['security']:
        return None
    if not f['open']:
        return 'Done'
    if f['approvable']:
        return 'Approve' if seat in APPROVE_SEATS else 'Waits for the person'
    if f['kind'] == 'decision' or (f['from'] == 'pipeline' and f['status'] == 'review'):
        return 'Waits for the person'
    return 'In work'


def holder_list(f, ceo_areas):
    """The list of a fact on the holder's board, or None: decisions, pull requests to approve or still coming, the open
    ledger records of the chief executive's own areas, and what is done."""
    if f['open'] and f['security']:
        return None
    if not f['open']:
        return 'Done' if f['from'] != 'pipeline' else None
    if f['approvable']:
        return 'Approve'
    if f['kind'] == 'decision':
        return 'Yes or no'
    if f['pr']:
        return 'Coming'
    if f['from'] == 'ledger' and f['area'] in ceo_areas:
        return 'Coming'
    return None


def order(cards):
    """Done newest first; every other list blocked first, then oldest first."""
    def day(s):
        return int(s.replace('-', '')) if s else 0

    def k(c):
        f = c['_f']
        if c['list'] == 'Done':
            return (0, -day(f['closed']), c['title'])
        return (1 if f['status'] == 'blocked' else 2, day(f['created']), c['title'])
    return sorted(cards, key=k)


def card(f, lst, seat_tag=None):
    # a source keeps titles up to 300 characters; a card cuts its own, so one long title cannot void every board
    c = {'list': lst, 'title': ve.one_line(f['title'], MAX_TITLE), 'lines': [line for line in f['lines'] if line], 'src': f['src'], 'url': f['url'], '_f': f}
    tag = 'security' if f['security'] else AREA_TAG.get(f['area'])
    if tag:
        c['fn'] = tag
    if seat_tag:
        c['seat'] = seat_tag
    return c


def place(seats, ck, led, pipe, state):
    """The real cards of every seat's board, and the sources of the cards held back by the board's filter (public
    already; named in the step's log so the owner can see which card and why)."""
    titles = {k: t for k, t in bm.area_titles().items()}
    fs = facts(ck, led, pipe, state, titles)
    by_seat, dropped = {s['seat']: [] for s in seats}, []
    ceo = next((s for s in seats if s['seat'] == CEO), None)
    for f in fs:
        if any(held(t) for t in [f['title'], f['src'], *f['lines']]):
            dropped.append(f['src'])
            continue
        for s in seats:
            if s['seat'] == CEO:
                continue
            on = ((f['from'] == 'pipeline' and s['seat'] == 'publisher') or (f['area'] is not None and f['area'] in s['areas'])
                  or f['seat'] == s['seat'])
            lst = seat_list(f, s['seat']) if on else None
            if lst:
                by_seat[s['seat']].append(card(f, lst))
        if ceo:
            lst = holder_list(f, ceo['areas'])
            if lst:
                home = f['seat'] or next((s['seat'] for s in seats if f['area'] in s['areas']), CEO)
                by_seat[CEO].append(card(f, lst, home))
    out = {}
    for seat, cards in by_seat.items():
        out[seat] = [{k: v for k, v in c.items() if k != '_f'} for c in order(cards)]
    return out, dropped


def real_doc(seats, ck, led, pipe, state, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cards, held_srcs = place(seats, ck, led, pipe, state)
    for src in held_srcs:
        report(f'held back by the filter: {src}')
    return {'schema': SCHEMA, 'sample': False, 'generated': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'held': len(held_srcs), 'seats': cards}


def report(msg):
    print(f'build_boards: {msg}')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv not in ([], ['--check'], ['--fetch']):
        print('usage: build_boards.py [--check | --fetch]', file=sys.stderr)
        return 2
    if os.environ.get('VAULT_PRIVATE_TERMS'):  # on the owner's machine the private terms hold back a card too; CI has no list
        ve.load_private_terms('build_boards.py')
    try:
        doc = bm.load(bm.DATA)
    except bm.ContractError as e:
        print(f'build_boards: seats.json breaks the seats contract (ADR-0032):\n{e}', file=sys.stderr)
        return 1
    ids = [s['seat'] for s in doc['seats']]
    if argv == ['--fetch']:
        ck, led, pipe = bc.load(bc.DATA), bl.load(bl.DATA), bp.load(bp.DATA)
        now = datetime.datetime.now(datetime.timezone.utc)
        if stale(ck, now):
            print(f'build_boards: the cockpit data is of {ck["generated"]}, older than {STALE_MINUTES} minutes, so its read '
                  'failed; real.json not written', file=sys.stderr)
            return 1
        routes = load_routes(ROUTES, ids)
        ck = {**ck, 'items': ck['items'] + pr_items(ck, routes, now)}
        out = real_doc(doc['seats'], ck, led, pipe, fetch_state(ck), now)
        errs = check(out, 'real', ids)
        if errs:
            print('build_boards: the real cards break the card contract; real.json not written:', file=sys.stderr)
            for e in errs:
                print('  ' + e, file=sys.stderr)
            return 1
        REAL.parent.mkdir(parents=True, exist_ok=True)
        tmp = REAL.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        tmp.replace(REAL)
        n = sum(len(v) for v in out['seats'].values())
        report(f'{REAL.relative_to(ROOT)} written: {n} cards on {len(ids)} seats, {out["held"]} held back, as of {out["generated"]}')
        return 0
    ok = True
    try:
        load_routes(ROUTES, ids)
        report(f'{ROUTES.relative_to(ROOT)} keeps the routing contract')
    except (ContractError, ValueError) as e:
        ok = False
        print(f'build_boards: {ROUTES.relative_to(ROOT)} breaks the routing contract (ADR-0063):\n  {e}', file=sys.stderr)
    for path, view in ((SAMPLE, 'sample'), (REAL, 'real')):
        if view == 'real' and not path.exists():
            continue
        try:
            load(path, view, ids)
            report(f'{path.relative_to(ROOT)} keeps the {view} card contract')
        except ContractError as e:
            ok = False
            print(f'build_boards: {path.relative_to(ROOT)} breaks the {view} card contract (ADR-0063):', file=sys.stderr)
            for line in str(e).splitlines():
                print('  ' + line, file=sys.stderr)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
