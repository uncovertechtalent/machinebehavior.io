#!/usr/bin/env python3
"""Tests for scripts/build_masthead.py (#99): the contract check on variants of a small data file (a key outside the
contract at each level, a key twice, a JSON constant, a seat twice or out of order, an unknown seat or area, a list
in place of a string, an empty or trailing-newline holder, markup, a hidden character or a URL in free text, a bundle
that is not a slug, a gate with an unknown where, a bad date), the page blocks (the house name comes from the one
field, every seat renders with its areas, machinery and gates, text is escaped), a page with a block missing or twice,
--check on the committed files (seven seats since ADR-0053: the chief marketing officer reads the AI area, takes the
aieo machinery and the predictions.hashes gate from the publisher), and --check on a copy with a changed block or a bad
file. Stdlib only.

    python3 scripts/test_build_masthead.py

Exits 1 when a case fails.
"""
import contextlib, copy, io, json, os, re, shutil, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repository
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_masthead as bm  # noqa: E402


def seat(key, title, areas, holder='A. Holder'):
    return {'seat': key, 'title': title, 'holder': holder, 'areas': areas, 'bundle': None,
            'lens': ['Does it move the goal?', 'What does it displace?'],
            'functions': [],
            'machinery': [{'name': 'direction', 'what': 'The weekly review.'}],
            'gates': [{'check': 'direction.review-memo', 'where': 'module', 'what': 'Every memo has a date.'}]}


def base():
    return {'schema': 1, 'updated': '2026-10-16', 'house': 'Example House', 'source': 'A test file.',
            'where': {'module': 'ships with the module', 'site gate': 'runs here'},
            'seats': [seat('ceo', 'Chief executive', ['direction']),
                      seat('cto', 'Chief technology officer', ['delivery', 'operations'], holder='B. Holder')]}


def fn_row(name):
    return {'name': name, 'what': 'The record of it.', 'split': 'A second person holds it.'}


def variant(fn):
    d = copy.deepcopy(base())
    fn(d)
    return d


# name: (change, the text every error list for it must contain)
FAILS = {
    'top-level key outside the contract': (lambda d: d.__setitem__('owner', 'x'), 'keys outside the contract: owner'),
    'top-level key missing': (lambda d: d.pop('source'), 'missing keys: source'),
    'wrong schema': (lambda d: d.__setitem__('schema', 2), 'schema: 2'),
    'schema true': (lambda d: d.__setitem__('schema', True), 'schema: True'),
    'bad updated': (lambda d: d.__setitem__('updated', '2026-13-01'), 'updated: not a real date'),
    'updated not a date': (lambda d: d.__setitem__('updated', 'yesterday'), 'updated: not a date'),
    'empty house': (lambda d: d.__setitem__('house', ' '), 'house: not a non-empty string'),
    'house with angle brackets': (lambda d: d.__setitem__('house', 'Ex<b>'), 'house: angle brackets'),
    'where empty': (lambda d: d.__setitem__('where', {}), 'where: not an object'),
    'where value with URL': (lambda d: d['where'].__setitem__('module', 'see https://example.test/'), 'where.module: URL in free text'),
    'seat key outside the contract': (lambda d: d['seats'][0].__setitem__('motivators', []), 'seats[0]: keys outside the contract: motivators'),
    'functions not a list': (lambda d: d['seats'][0].__setitem__('functions', None), 'functions: not a list of at most'),
    'too many functions': (lambda d: d['seats'][0].__setitem__('functions', [fn_row(f'F {i}') for i in range(bm.MAX_FUNCTIONS + 1)]), 'functions: not a list of at most'),
    'function without a split condition': (lambda d: d['seats'][0].__setitem__('functions', [{'name': 'Privacy', 'what': 'w'}]), 'functions[0]: missing keys: split'),
    'function with an empty split condition': (lambda d: d['seats'][0].__setitem__('functions', [{**fn_row('Privacy'), 'split': ' '}]), 'functions[0].split: not a non-empty string'),
    'function with markup': (lambda d: d['seats'][0].__setitem__('functions', [{**fn_row('Privacy'), 'what': 'a <b>'}]), 'functions[0].what: angle brackets'),
    'one function in two seats': (lambda d: [x.__setitem__('functions', [fn_row(n)]) for x, n in zip(d['seats'], ('Privacy', 'privacy'))], 'a function is listed twice'),
    'seat key missing': (lambda d: d['seats'][0].pop('gates'), 'seats[0]: missing keys: gates'),
    'unknown seat': (lambda d: d['seats'][0].__setitem__('seat', 'coo'), "seats[0].seat: 'coo' is not a seat"),
    'seat as a list': (lambda d: d['seats'][0].__setitem__('seat', ['ceo']), 'seats[0].seat:'),
    'seat listed twice': (lambda d: d['seats'].append(seat('ceo', 'Again', ['direction'])), 'seats: a seat is listed twice'),
    'seats out of masthead order': (lambda d: d['seats'].reverse(), 'seats: not in masthead order'),
    'unknown area': (lambda d: d['seats'][0].__setitem__('areas', ['sales']), 'seats[0].areas:'),
    'area twice': (lambda d: d['seats'][0].__setitem__('areas', ['direction', 'direction']), 'seats[0].areas:'),
    'area not a string': (lambda d: d['seats'][0].__setitem__('areas', [['direction']]), 'seats[0].areas:'),
    'no areas': (lambda d: d['seats'][0].__setitem__('areas', []), 'seats[0].areas:'),
    'empty holder': (lambda d: d['seats'][0].__setitem__('holder', ''), 'seats[0].holder: not a non-empty string'),
    'holder with trailing newline': (lambda d: d['seats'][0].__setitem__('holder', 'A. Holder\n'), 'seats[0].holder:'),
    'holder with markup': (lambda d: d['seats'][0].__setitem__('holder', '<img src=x>'), 'seats[0].holder: angle brackets'),
    'bundle not a slug': (lambda d: d['seats'][0].__setitem__('bundle', 'CEO Bundle'), 'seats[0].bundle: null or a slug'),
    'lens missing': (lambda d: d['seats'][0].pop('lens'), 'seats[0]: missing keys: lens'),
    'lens with one question': (lambda d: d['seats'][0].__setitem__('lens', ['One?']), 'seats[0].lens: not a list of 2 to 6 questions'),
    'lens question with markup': (lambda d: d['seats'][0].__setitem__('lens', ['a', '<b>?']), 'seats[0].lens[1]: angle brackets'),
    'lens question too long': (lambda d: d['seats'][0].__setitem__('lens', ['a', 'x' * (bm.MAX_LENS + 1)]), f'longer than {bm.MAX_LENS} characters'),
    'machinery row key outside the contract': (lambda d: d['seats'][0]['machinery'][0].__setitem__('url', 'x'), 'seats[0].machinery[0]: keys outside the contract: url'),
    'machinery empty': (lambda d: d['seats'][0].__setitem__('machinery', []), 'seats[0].machinery: not a non-empty list'),
    'gate without where': (lambda d: d['seats'][0]['gates'][0].pop('where'), 'seats[0].gates[0]: missing keys: where'),
    'gate with unknown where': (lambda d: d['seats'][0]['gates'][0].__setitem__('where', 'somewhere'), 'seats[0].gates[0].where: not a key of the where map'),
    'gate what too long': (lambda d: d['seats'][0]['gates'][0].__setitem__('what', 'x' * (bm.MAX_WHAT + 1)), f'longer than {bm.MAX_WHAT} characters'),
    'gate what with angle brackets': (lambda d: d['seats'][0]['gates'][0].__setitem__('what', 'a <script> b'), 'seats[0].gates[0].what: angle brackets'),
    'gate what with a bidi override': (lambda d: d['seats'][0]['gates'][0].__setitem__('what', 'a ‮ b'), 'control or format character'),
    'gate what with a URL': (lambda d: d['seats'][0]['gates'][0].__setitem__('what', 'see https://example.test/'), 'URL in free text'),
    'too many gates': (lambda d: d['seats'][0].__setitem__('gates', [{'check': 'c', 'where': 'module', 'what': 'w'}] * (bm.MAX_LIST + 1)), f'more than {bm.MAX_LIST} rows'),
}


def main():
    failures = []

    def ok(name, cond, detail=''):
        print(('ok   ' if cond else 'FAIL ') + name + (f': {detail}' if detail and not cond else ''))
        if not cond:
            failures.append(name)

    # 1. The contract
    ok('base conforms', bm.check(base()) == [], str(bm.check(base())))
    for name, (fn, text) in FAILS.items():
        errs = bm.check(variant(fn))
        ok('refused: ' + name, any(text in e for e in errs), f'errors {errs}')
    for name, text in (('key twice', '{"schema": 1, "schema": 1}'), ('NaN', '{"schema": NaN}'), ('Infinity', '[Infinity]')):
        try:
            bm.parse(text)
            ok('parse refuses ' + name, False)
        except bm.ContractError:
            ok('parse refuses ' + name, True)

    # 2. The blocks
    doc = base()
    lede = bm.b_lede(doc)
    ok('lede names the house from the one field', 'Example House is a publishing house' in lede)
    ok('lede names the C-suit', 'The seats together are the C-suit' in lede)
    ok('lede counts seats and holders', '2 seats, 2 holders today: A. Holder and B. Holder' in lede)
    one = variant(lambda d: d['seats'].pop())
    ok('lede with one holder', '1 seat, 1 holder today: A. Holder.' in bm.b_lede(one))
    ok('eyebrow names the house and the date', bm.b_eyebrow(doc) == 'Inside · Masthead · Example House · 2026-10-16')
    ok('where map renders', '<dt>site gate</dt><dd>runs here</dd>' in bm.b_where(doc))
    seats = bm.b_seats(doc)
    ok('every seat renders', all(f'id="{s}"' in seats for s in ('ceo', 'cto')))
    ok('areas link to the cockpit', '<a href="/inside/cockpit/#operations">Operations</a>' in seats)
    ok('machinery renders', '<b>direction</b> The weekly review.' in seats)
    ok('gates render with where', '<code>direction.review-memo</code> <span class="mh-where-chip">module</span> Every memo has a date.' in seats)
    ok('bundle none yet', 'bundle: <span class="mono">none yet</span>' in seats)
    ok('two holders: each seat names its holder', '<p class="mh-holder">Holder: <b>A. Holder</b> · bundle:' in seats and '<b>B. Holder</b>' in seats)
    solo = variant(lambda d: d['seats'][1].__setitem__('holder', 'A. Holder'))
    solo_seats = bm.b_seats(solo)
    ok('one holder: no seat line names the holder', 'Holder:' not in solo_seats and 'A. Holder' not in solo_seats)
    ok('one holder: the seat line keeps the bundle', '<p class="mh-holder">Bundle: <span class="mono">none yet</span></p>' in solo_seats)
    esc = variant(lambda d: d['seats'][0]['machinery'][0].__setitem__('what', 'Tags & "names"'))
    ok('free text is escaped', 'Tags &amp; &quot;names&quot;' in bm.b_seats(esc))

    folded = bm.b_seats(variant(lambda d: d['seats'][0].__setitem__('functions', [fn_row('Privacy')])))
    ok('a folded function renders with its split condition', '<b>Privacy</b> The record of it. <span class="mh-split">Becomes its own seat when: A second person holds it.</span>' in folded)
    ok('a seat with no folded function shows no heading', folded.count('Functions in this seat') == 1 and 'Functions in this seat' not in seats)
    real = {s['seat']: [f['name'] for f in s['functions']] for s in bm.load(bm.DATA)['seats']}
    ok('the committed file folds three functions (ADR-0060)', {k: v for k, v in real.items() if v} == {'ceo': ['Privacy'], 'cto': ['Chief information officer (CIO)'], 'cko': ['Data officer']}, str(real))
    css = (bm.PAGE.parent / 'masthead.css').read_text(encoding='utf-8')
    ok('every seat tab has its three style rules', all(css.count(f'#mh-tab-{k}:checked ~') == 2 and f'#mh-tab-{k}:focus-visible ~' in css for k in bm.SEATS))

    # 2b. The seat tabs, on a synthetic cockpit document (the cockpit tests' base shape)
    import test_build_cockpit as tc
    ck = tc.base()
    tabs = bm.b_tabs(doc, ck)
    ok('tabs: one radio input per seat plus the seats tab', tabs.count('type="radio"') == 3 and 'id="mh-tab-seats"' in tabs and 'checked' in tabs)
    ok('tabs: one label per seat', '<label for="mh-tab-ceo">Chief executive</label>' in tabs and '<label for="mh-tab-cto">Chief technology officer</label>' in tabs)
    ok('tabs: lens questions render', '<li>Does it move the goal?</li>' in tabs)
    ok('tabs: two holders, the heading names the holder', '>Chief executive · A. Holder</h3>' in tabs and '>Chief technology officer · B. Holder</h3>' in tabs)
    solo_tabs = bm.b_tabs(solo, ck)
    ok('tabs: one holder, the heading is the seat title', '>Chief executive</h3>' in solo_tabs and 'A. Holder' not in solo_tabs)
    cto = tabs[tabs.index('id="mh-panel-cto"'):]
    ok('cto tab holds its areas only', 'id="mh-cto-delivery"' in cto and 'id="mh-cto-operations"' in cto and 'id="mh-cto-security"' not in cto and 'id="mh-cto-money"' not in cto)
    ok('cto tab lists the item of its area', 'Item 41' in cto and 'Item 83' not in cto)
    ceo = tabs[tabs.index('id="mh-panel-ceo"'):tabs.index('id="mh-panel-cto"')]
    ok('ceo tab has a tile per area', ceo.count('class="card ck-card mh-tile"') == len(bm.AREAS))
    ok('ceo tab lists open decisions only', 'No open decision' in ceo)
    with_decision = copy.deepcopy(ck)
    with_decision['items'].append(tc.item(tc.MB, 7, 'money', kind='decision', title='Pick a ledger'))
    ceo2 = bm.b_tabs(doc, with_decision)
    ok('ceo tab lists a decision', 'Pick a ledger' in ceo2[ceo2.index('id="mh-panel-ceo"'):ceo2.index('id="mh-panel-cto"')])
    ok('cockpit areas render unchanged through the shared function', bm.bc.b_areas(ck).count('class="ck-area"') == len(bm.AREAS))
    ids = re.findall(r' id="([^"]+)"', tabs)
    ok('every id in the tabs occurs once', len(ids) == len(set(ids)), str([i for i in ids if ids.count(i) > 1][:5]))
    ok('an area shared by two seats carries a prefix per seat', 'id="mh-cto-operations"' in tabs and 'id="operations"' not in tabs)
    ok('cockpit area ids carry no prefix', 'id="operations"' in bm.bc.b_areas(ck))
    ok('no h2 inside a seat panel', '<h2' not in tabs)

    # 3. put_blocks needs every block exactly once
    page = '<p><!-- static:masthead-eyebrow --><!-- /static:masthead-eyebrow --></p>'
    try:
        bm.put_blocks(page, doc, ck)
        ok('a page without a block stops the build', False)
    except SystemExit as e:
        ok('a page without a block stops the build', 'masthead-lede' in str(e))
    twice = ''.join(f'<!-- static:{n} --><!-- /static:{n} -->' for n in bm.BLOCKS) + '<!-- static:masthead-lede --><!-- /static:masthead-lede -->'
    try:
        bm.put_blocks(twice, doc, ck)
        ok('a page with a block twice stops the build', False)
    except SystemExit as e:
        ok('a page with a block twice stops the build', '2 <!-- static:masthead-lede -->' in str(e))

    # 4. The committed files
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = bm.main(['--check'])
    ok('committed seats.json and page pass --check', rc == 0, buf.getvalue().strip())
    committed = json.loads(bm.DATA.read_text(encoding='utf-8'))
    ok('committed file has every seat in order', [s['seat'] for s in committed['seats']] == bm.SEATS)
    ok('the house has seven seats, the chief marketing officer between publisher and cko (ADR-0053)',
       bm.SEATS == ['ceo', 'cto', 'cfo', 'chro', 'publisher', 'cmo', 'cko'] and len(committed['seats']) == 7)
    by = {s['seat']: s for s in committed['seats']}
    cmo, pub = by['cmo'], by['publisher']
    ok('cmo: title, holder, and the one existing area it reads (no ninth area)',
       cmo['title'] == 'Chief marketing officer' and cmo['holder'] == 'Stefan Coetzee' and cmo['areas'] == ['ai'] and cmo['bundle'] is None)
    ok('cmo: machinery is aieo, press, reach signals', [r['name'] for r in cmo['machinery']] == ['aieo', 'press', 'reach signals'])
    ok('cmo: gates are predictions.hashes on the site gate and press.cite-verbatim as policy',
       [(r['check'], r['where']) for r in cmo['gates']] == [('predictions.hashes', 'site gate'), ('press.cite-verbatim', 'policy')])
    reach = {r['name']: r['what'] for r in cmo['machinery']}['reach signals']
    ok('cmo: reach signals says the answer probe is not built and promises nothing', 'not built' in reach and 'will ' not in reach and 'planned' not in reach)
    ok('publisher: areas are delivery and knowledge, and its form label follows the first',
       pub['areas'] == ['delivery', 'knowledge'])
    ok('publisher: machinery lost aieo, gates lost predictions.hashes, the lens lost the reach line',
       [r['name'] for r in pub['machinery']] == ['site gate', 'change review', 'editorial standards']
       and 'predictions.hashes' not in [r['check'] for r in pub['gates']]
       and not any('reach' in q.lower() for q in pub['lens']) and len(pub['lens']) == 3)
    ok('aieo and predictions.hashes each sit under exactly one seat',
       sum(r['name'] == 'aieo' for s in committed['seats'] for r in s['machinery']) == 1
       and sum(r['check'] == 'predictions.hashes' for s in committed['seats'] for r in s['gates']) == 1)
    ok('the cmo area is one of the cockpit eight', set(cmo['areas']) <= set(bm.AREAS) and len(bm.AREAS) == 8)
    ok('an unknown argument is refused', bm.main(['--chek']) == 2)

    # 5. --check on a copy with a changed block, and with a bad file
    tmp = Path(tempfile.mkdtemp())
    try:
        for rel in (bm.PAGE_REL, 'inside/masthead/seats.json', 'sitemap.xml'):
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(bm.ROOT / rel, tmp / rel)
        saved = (bm.PAGE, bm.SITEMAP, bm.DATA)
        bm.PAGE, bm.SITEMAP, bm.DATA = tmp / bm.PAGE_REL, tmp / 'sitemap.xml', tmp / 'inside/masthead/seats.json'
        try:
            src = bm.PAGE.read_text(encoding='utf-8')
            bm.PAGE.write_text(src.replace('<!-- static:masthead-lede -->', '<!-- static:masthead-lede -->edited ', 1), encoding='utf-8')
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = bm.main(['--check'])
            ok('--check fails on an edited block', rc == 1 and 'masthead-lede' in buf.getvalue(), buf.getvalue().strip())
            bm.PAGE.write_text(src, encoding='utf-8')
            bad = json.loads(bm.DATA.read_text(encoding='utf-8'))
            bad['seats'][0]['holder'] = '<b>x</b>'
            bm.DATA.write_text(json.dumps(bad), encoding='utf-8')
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = bm.main(['--check'])
            ok('--check fails on a file outside the contract', rc == 1 and 'angle brackets' in buf.getvalue(), buf.getvalue().strip())
            bm.DATA.write_text(json.dumps(committed), encoding='utf-8')
            sm = bm.SITEMAP.read_text(encoding='utf-8')
            bm.SITEMAP.write_text(bm.SITEMAP_RX.sub(lambda m: m.group(1) + '2020-01-01' + m.group(3), sm, count=1), encoding='utf-8')
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = bm.main(['--check'])
            ok('--check fails on a stale sitemap date', rc == 1 and 'lastmod' in buf.getvalue(), buf.getvalue().strip())
        finally:
            bm.PAGE, bm.SITEMAP, bm.DATA = saved
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'{len(failures)} failures')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
