#!/usr/bin/env python3
"""Tests for scripts/build_inside_seats.py (ADR-0034): the seat cards and dashboards on a synthetic seats file and cockpit
document (the chief executive counts every area, another seat its own areas only; blocked before in progress before
open; done and dropped items stay off the lists; decisions waiting are open decisions only; the empty state and the
house ledger and the publishing pipeline (ADR-0050) render in the queue band with their own freshness lines, the ledger
per seat's areas and blocked first, the pipeline on the publisher only and in place of the placeholder; a seat without a
ledger record gets nothing and one with only done records gets the count; the empty state shows no invented number;
titles are escaped; no panel is hidden in the markup, so the page reads
as a plain list without a script; every id once), the pane grammar and the chief executive's roll-up (ADR-0049: the band
order on a synthetic seat, the signal slot, the roll-up's tiles, pills, links and freshness line, the refusal of a stray
or orphaned part slot, the order on the real page), the tab's pill rule and short code (ADR-0036), a page with the block
missing or twice, --check on the committed files, and --check on a copy with an edited block or a seats file outside its
contract. The game layer (ADR-0058): one hidden sprite with a portrait per seat that the tab, the head and the roll-up
tile point into, the hats, every portrait hidden from a screen reader, the level as the done count, the four bars, the
kit and the checks in the tools band before the seat's own slot. Since ADR-0053 the seats are seven: the one placeholder pending is the chief marketing officer's reach signals,
and the committed page holds that seat's Press and Request cards in its tools slot. Stdlib only. The tab script in inside/seat-tabs.js (roles, roving tabindex, arrow keys, hidden panels, the
hash, Back and Forward, a first load under a Grafana hash such as /inside/#dashboards) is tested in
scripts/test_seat_tabs.mjs (node --test).

    python3 scripts/test_build_inside_seats.py

Exits 1 when a case fails.
"""
import contextlib, copy, io, json, re, shutil, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repository
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_inside_seats as bi  # noqa: E402
import test_build_cockpit as tc  # noqa: E402
import test_build_masthead as tm  # noqa: E402
import test_build_ledger as tl  # noqa: E402
import test_build_pipeline as tp  # noqa: E402


def seats():
    """The masthead tests' file (ceo on direction, cto on delivery and operations) plus a publisher on ai."""
    d = tm.base()
    d['seats'].append(tm.seat('publisher', 'Publisher', ['ai']))
    return d


def cockpit():
    """The cockpit tests' document plus a blocked and an open decision, so ordering and the decisions show."""
    d = tc.base()
    d['items'] += [tc.item(tc.MB, 7, 'operations', 'blocked', kind='decision', title='Pick a pager', created='2026-10-12'),
                   tc.item(tc.MB, 8, 'money', kind='decision', title='Pick a ledger <now>', created='2026-10-02')]
    return d


def bm_seats():
    return [x['seat'] for x in tm.bm.load(tm.bm.DATA)['seats']]


def panel(html, key):
    start = html.index(f'id="seat-{key}"')
    end = html.find('<section class="in-panel"', start + 1)
    return html[start:end if end > 0 else len(html)]


def card(html, key):
    start = html.index(f'id="in-tab-{key}"')
    return html[start:html.index('</li>', start)]


def main():
    failures = []

    def ok(name, cond, detail=''):
        if not cond:
            failures.append(name)
            print(f'FAIL {name} {detail}')

    doc, ck = seats(), cockpit()
    out = bi.b_seats(doc, ck)

    # 1. Cards: one per seat in masthead order, each a link to its dashboard
    keys = re.findall(r'id="in-tab-([a-z]+)" href="#seat-\1" aria-controls="seat-\1"', out)
    ok('one card per seat in order, linked to its dashboard', keys == ['ceo', 'cto', 'publisher'], str(keys))
    ok('every dashboard follows', [k for k in ('ceo', 'cto', 'publisher') if f'<section class="in-panel" id="seat-{k}"' in out] == ['ceo', 'cto', 'publisher'])
    ok('no panel is hidden in the markup (plain list without a script)', ' hidden' not in out and 'role=' not in out)
    ids = re.findall(r' id="([^"]+)"', out)
    ok('every id once', len(ids) == len(set(ids)), str([i for i in ids if ids.count(i) > 1]))

    # 1b. Slots: every panel ends in an empty seat-extra slot, and a rebuild keeps what a slot holds
    ok('every panel has a slot', all(f'<!-- seat-extra:{k} --><!-- /seat-extra:{k} --></section>' in out for k in ('ceo', 'cto', 'publisher')))
    kept = bi.b_seats(doc, ck, {'cto': '<p id="mine">kept</p>'})
    ok('a slot keeps its hand-written content', '<!-- seat-extra:cto --><p id="mine">kept</p><!-- /seat-extra:cto -->' in kept)
    ok('slots() reads it back, the signal slots included', bi.slots(kept) == {'ceo/signal': '', 'ceo': '', 'cto/signal': '', 'cto': '<p id="mine">kept</p>', 'publisher/signal': '', 'publisher': ''}, str(bi.slots(kept)))

    # 1c. The pane grammar (ADR-0049): signal, queue, state, tools in that order on every seat; the signal slot is the one
    # part slot a seat may fill; the chief executive opens with a roll-up of the seats
    ok('the order is signal, queue, state, tools, by band', bi.ORDER == ['rollup', '/signal', 'decisions', 'work', 'ledger', 'pipeline', 'pending', 'lens', 'kpis', 'areas', 'kit', 'checks'] and bi.PARTS == ('signal',), str(bi.ORDER))
    sig = bi.b_seats(doc, ck, {'cto/signal': '<p id="top">first</p>'})
    seg = panel(sig, 'cto')
    pos = [seg.find(x) for x in ('in-panel-head', '<!-- seat-extra:cto/signal -->', 'Not done, blocked first', 'class="in-lens"', 'class="in-kpis"', '<ul class="in-kit">', '<ul class="in-checks">', '<!-- seat-extra:cto -->')]
    ok('a seat: head, signal slot, work, lens, kpis, kit, checks, then the seat slot', -1 not in pos and pos == sorted(pos), str(pos))
    ok('the signal slot keeps its content and reads back', '<!-- seat-extra:cto/signal --><p id="top">first</p><!-- /seat-extra:cto/signal -->' in sig and bi.slots(sig)['cto/signal'] == '<p id="top">first</p>')
    ok('every seat has an empty signal slot by default', all(f'<!-- seat-extra:{k}/signal --><!-- /seat-extra:{k}/signal -->' in out for k in ('ceo', 'cto', 'publisher')))
    ok('the seat slot is still last', seg.rstrip().endswith('<!-- seat-extra:cto --><!-- /seat-extra:cto --></section>'))
    ok("another seat's slot leaves a seat unchanged", panel(sig, 'ceo') == panel(out, 'ceo') and panel(sig, 'publisher') == panel(out, 'publisher'))
    ceo = panel(out, 'ceo')
    pos = [ceo.find(x) for x in ('in-panel-head', '<ul class="in-rollup">', '<!-- seat-extra:ceo/signal -->', 'Decisions waiting', 'Not done, blocked first', 'class="in-lens"', 'class="in-kpis"', '<ul class="in-areas">', '<!-- seat-extra:ceo -->')]
    ok('ceo: head, roll-up, signal slot, decisions, work, lens, kpis, area tiles, seat slot', -1 not in pos and pos == sorted(pos), str(pos))
    roll = ceo[ceo.index('<ul class="in-rollup">'):ceo.index('</ul>', ceo.index('<ul class="in-rollup">'))]
    blocked_all = sum(x['status'] == 'blocked' for x in ck['items'])
    ok('roll-up: one tile per seat in masthead order, each linking to its dashboard', re.findall(r'<a href="#seat-([a-z]+)">', roll) == ['ceo', 'cto', 'publisher'], roll)
    ok("roll-up: a tile carries the seat's code, title and the tab's state in the pill rule",
       f'<span class="in-rollup-code">CEO</span><span class="in-rollup-title">Chief executive</span><span class="in-pill is-bad">{blocked_all} blocked</span>' in roll
       and '<span class="in-rollup-code">CTO</span><span class="in-rollup-title">Chief technology officer</span><span class="in-pill is-bad">1 blocked</span>' in roll
       and '<span class="in-rollup-code">PUBLISHER</span><span class="in-rollup-title">Publisher</span><span class="in-pill is-ok">clear</span>' in roll, roll)
    ok('roll-up: the counts line names open, in progress, blocked, and done', re.search(r'<span>\d+ open · \d+ in progress · \d+ blocked · \d+ done in 14 days · level \d+</span></li>', roll) is not None, roll)
    ok('roll-up: a tile with a blocked item is marked', '<li class="is-bad"><a href="#seat-cto">' in roll and '<li><a href="#seat-publisher">' in roll)
    ok('roll-up: the heading says how fresh the counts are', re.search(r'<h3>Seats <span class="in-h-meta">one tile per seat · counts as of \d{4}-\d\d-\d\d \d\d:\d\d UTC</span></h3><ul class="in-rollup">', ceo) is not None)
    ok('roll-up: only on the chief executive', out.count('<ul class="in-rollup">') == 1)
    ok('roll-up: carries no id', ' id=' not in roll)
    src = f'<!-- static:{bi.BLOCK} -->{sig}<!-- /static:{bi.BLOCK} -->'
    ok('a rebuild keeps the signal slot', '<p id="top">first</p>' in bi.put_block(src, doc, ck))
    for name, stray in (('a part slot the grammar has no place for', 'cto/top'), ('a part slot of a seat the file does not have', 'cmo/signal')):
        bad = f'<!-- static:{bi.BLOCK} -->{out}<!-- seat-extra:{stray} --><p>x</p><!-- /seat-extra:{stray} --><!-- /static:{bi.BLOCK} -->'
        try:
            bi.put_block(bad, doc, ck)
            refused = ''
        except SystemExit as e:
            refused = str(e)
        ok(f'{name} holding content stops the build, naming the slot and the way out', stray in refused and 'SEAT/signal' in refused, refused)
    empty = f'<!-- static:{bi.BLOCK} -->{out}<!-- seat-extra:cto/top --><!-- /seat-extra:cto/top --><!-- /static:{bi.BLOCK} -->'
    ok('an empty stray slot is not an error', bi.put_block(empty, doc, ck) is not None)
    page = bi.PAGE.read_text(encoding='utf-8')
    pceo, pcko, pcfo = (page[page.index(f'id="seat-{k}"'):] for k in ('ceo', 'cko', 'cfo'))
    ordered = lambda t, marks: all(x in t for x in marks) and [t.index(x) for x in marks] == sorted(t.index(x) for x in marks)
    ok('page: ceo roll-up, site cards, decisions, lens, kpis, area tiles', ordered(pceo, ('<ul class="in-rollup">', 'id="sites"', 'Decisions waiting', 'class="in-lens"', 'class="in-kpis"', '<ul class="in-areas">')))
    ok('page: cko second brain, search dashboard, work, lens, kpis, living documents, repos', ordered(pcko, ('id="map-embed"', 'id="dash-cko"', 'class="in-empty"', 'class="in-lens"', 'class="in-kpis"', 'id="ld"', 'id="rt"')))
    ok('page: cfo cost dashboards, work, lens, kpis', ordered(pcfo, ('id="dash-cfo"', 'Not done, blocked first', 'class="in-lens"', 'class="in-kpis"')))
    ok('page: the only part slots are signal slots', all(k.split('/')[1] == 'signal' for k in bi.slots(bi.block(page)) if '/' in k), str([k for k in bi.slots(bi.block(page)) if '/' in k]))
    keys_on_page = re.findall(r'<a class="in-seat" id="in-tab-(\w+)"', page)
    ok('page: seven tabs in masthead order, the chief marketing officer between publisher and cko', keys_on_page == bm_seats(), str(keys_on_page))
    pcmo = page[page.index('id="seat-cmo"'):page.index('id="seat-cko"')]
    ok('page: cmo placeholder, lens, kpis', ordered(pcmo, ('class="in-pending"', 'class="in-lens"', 'class="in-kpis"')))
    cmo_slots = bi.slots(bi.block(page))
    ok('page: cmo signal slot is empty, nothing hand-written is parked in it', cmo_slots['cmo/signal'].strip() == '')
    cmo_tools = cmo_slots['cmo']
    ok('page: cmo tools slot holds a Press card, then the Request card last',
       re.findall(r'<section class="card" aria-labelledby="([\w-]+)">', cmo_tools) == ['press-cmo', 'req-cmo'], cmo_tools)
    ok('page: the Press card says what the page holds and links /press/ root-absolute',
       '<h3 id="press-cmo">Press</h3>' in cmo_tools and cmo_tools.count('href="/press/"') == 1 and cmo_tools.count('<p class="note">') == 2)
    ok("page: no other seat's tools slot carries a Press card", sum('press-' in v for k, v in cmo_slots.items() if k != 'cmo') == 0)
    ok('page: the seven-column tab grid and no six-tab wording in the stylesheet', 'repeat(7, minmax(0, 1fr)); gap: 4px' in page and 'Six tabs' not in page)
    ids2 = re.findall(r' id="([^"]+)"', sig)
    ok('every id once with a signal slot', len(ids2) == len(set(ids2)))

    # 2. Counts: the chief executive over every area, the others over their own areas; done in the window only
    live_all = [x for x in ck['items'] if x['status'] in ('open', 'in_progress', 'blocked')]
    ceo_open = sum(x['status'] == 'open' for x in live_all)
    ceo_blocked = sum(x['status'] == 'blocked' for x in live_all)
    ok('ceo pill leads with blocked, counting every area',
       f'<span class="in-pill is-bad" aria-hidden="true"><span class="in-pill-long">{ceo_blocked} blocked</span><span class="in-pill-short">{ceo_blocked}</span></span>' in card(out, 'ceo'), card(out, 'ceo'))
    ok('ceo screen-reader text gives the full title and state', f'<span class="mb-sr">Chief executive, {ceo_blocked} blocked</span>' in card(out, 'ceo'))
    ok('ceo reads every area, in the panel not on the tab', 'Direction · reads every area' in panel(out, 'ceo') and 'reads every area' not in card(out, 'ceo'))
    ok('cto tab shows only the code and pill, blocked leading',
       '<span class="in-pill is-bad" aria-hidden="true"><span class="in-pill-long">1 blocked</span><span class="in-pill-short">1</span></span>' in card(out, 'cto'), card(out, 'cto'))
    ok('cto portrait, code and pill are hidden from a screen reader, which reads the title and state once',
       card(out, 'cto').count('aria-hidden="true"') == 3 and '<span class="mb-sr">Chief technology officer, 1 blocked</span>' in card(out, 'cto'))
    ok('the tab carries no area or count text', 'Delivery' not in card(out, 'cto') and 'done in 14 days' not in card(out, 'cto'))
    ok('a seat with only done items is clear',
       '<span class="in-pill is-ok" aria-hidden="true"><span class="in-pill-long">clear</span><span class="in-pill-short">0</span></span>' in card(out, 'publisher'), card(out, 'publisher'))
    ok('a panel is named by its own heading', 'id="seat-cto" aria-labelledby="seat-cto-h"' in out and 'id="seat-cto-h"' in out)
    ok('no empty class attribute', 'class=""' not in out)

    # 2b. The pill rule (ADR-0036): blocked beats open beats clear; in progress never reaches the tab
    ok('pill: blocked wins', bi.state({'blocked': 3, 'open': 5, 'in_progress': 2}) == ('is-bad', '3 blocked', '3'))
    ok('pill: open when nothing blocked', bi.state({'blocked': 0, 'open': 5, 'in_progress': 2}) == ('is-open', '5 open', '5'))
    ok('pill: clear when nothing blocked or open, even with in progress', bi.state({'blocked': 0, 'open': 0, 'in_progress': 4}) == ('is-ok', 'clear', '0'))
    ok('pill markup carries the full label and the count alone',
       bi.pill({'blocked': 0, 'open': 2, 'in_progress': 0}) == '<span class="in-pill is-open" aria-hidden="true"><span class="in-pill-long">2 open</span><span class="in-pill-short">2</span></span>')

    # 2c. The short code (ADR-0036): PUBLISHER is PUB on a phone; every other code is already short
    ok('publisher tab carries both the long code and PUB', '<span class="in-code-long">PUBLISHER</span><span class="in-code-short">PUB</span>' in card(out, 'publisher'))
    ok('a short code equals the long code for the others', '<span class="in-code-long">CTO</span><span class="in-code-short">CTO</span>' in card(out, 'cto'))
    ok('short_code only shortens the publisher', bi.short_code({'seat': 'publisher'}) == 'PUB' and bi.short_code({'seat': 'cfo'}) == 'CFO')
    cto = panel(out, 'cto')
    ok('kpis render the four counts', all(f'<dt>{k}</dt>' in cto for k in ('Open', 'In progress', 'Blocked', 'Done in 14 days')))
    ok('a nonzero blocked count is marked', '<div class="is-bad"><dt>Blocked</dt><dd>1<span class="in-meter is-bad"' in cto)

    # 3. Items: not done, blocked first, own areas only, linked, escaped
    ok('cto lists its own areas only', 'Pick a pager' in cto and 'Item 41' in cto and 'Item 83' not in cto and 'Item 93' not in cto)
    ok('blocked before open', cto.index('Pick a pager') < cto.index('Item 41'))
    ok('dropped items stay off', 'Item 46' not in out[out.index('id="seat-cto"'):])
    ok('items link to their issue', 'href="https://github.com/uncovertechtalent/machinebehavior.io/issues/41"' in cto)
    ok('the meta names repo, number, type, and area', 'machinebehavior.io#7 · issue · Operations · decision' in cto)
    ceo = panel(out, 'ceo')
    ok('ceo lists its own area', 'id="seat-ceo"' in ceo and 'Item 93' in ceo and '<span class="in-pill is-warn">in progress</span>' in ceo)
    tiles = ceo[ceo.index('<ul class="in-areas">'):ceo.index('</ul>', ceo.index('<ul class="in-areas">'))]
    ok('ceo has a tile per area', tiles.count('<li') == len(bi.bc.AREA_KEYS), tiles)
    dec = ceo[ceo.index('Decisions waiting'):ceo.index('Not done')]
    ok('decisions waiting: open decisions only, blocked first', dec.index('Pick a pager') < dec.index('Pick a ledger') and 'Item 83' not in dec)
    ok('titles are escaped', 'Pick a ledger &lt;now&gt;' in dec and '<now>' not in out)
    no_dec = copy.deepcopy(ck)
    no_dec['items'] = [x for x in no_dec['items'] if x['kind'] != 'decision']
    ok('no decision: says so', 'No open decision with an area label.' in panel(bi.b_seats(doc, no_dec), 'ceo'))

    # 4. Empty state: no invented number; the one placeholder pending is the chief marketing officer's (ADR-0053)
    pub = panel(out, 'publisher')
    ok('empty state counts the done items', "Nothing open in this seat's areas (AI). 1 item done there in the last 14 days." in pub, pub)
    ok('no panel of this file carries a placeholder; the one pending seat is the chief marketing officer', 'in-pending' not in out and list(bi.PENDING) == ['cmo'])
    withcmo = copy.deepcopy(doc)
    withcmo['seats'].append(tm.seat('cmo', 'Chief marketing officer', ['ai']))
    cmo_out = bi.b_seats(withcmo, ck)
    cmo_p = panel(cmo_out, 'cmo')
    name, line = bi.PENDING['cmo']
    ok('the chief marketing officer panel shows its placeholder with a name, one line and no number',
       f'<div class="in-pending"><p class="in-label">{name} \u00b7 not wired yet</p><p>{line}</p></div>' in cmo_p and name == 'Reach signals'
       and not any(ch.isdigit() for ch in name + line), cmo_p)
    ok('the placeholder is in the queue band, before the lens', cmo_p.index('in-pending') < cmo_p.index('class="in-lens"'))
    ok('the placeholder is on the chief marketing officer panel only', cmo_out.count('in-pending') == 1 and 'in-pending' not in panel(cmo_out, 'publisher'))
    ok('the placeholder names no source that does not exist', 'is not built' in line and 'does not exist yet' in line)
    ok('without a pipeline file the publisher says so, with no count beyond the heading', 'No piece carries a public teaser.' in pub and '0 pieces pending' in pub and 'in-pipeline' not in pub)
    ok('the pipeline block is on the publisher only', out.count('Publishing pipeline') == 1 and 'Publishing pipeline' in pub)
    ok('without a ledger file no seat has a ledger block', 'House ledger' not in out and 'in-ledger' not in out)

    # 4b. The house ledger and the publishing pipeline (ADR-0050)
    led, pipe = tl.base(), tp.base()
    led['items'].append(tl.rec('vault-eee1', 'Knowledge open', area='knowledge', created='2026-10-27'))
    both = bi.b_seats(doc, ck, None, led, pipe)
    ceo_l, cto_l, pub_l = (panel(both, k) for k in ('ceo', 'cto', 'publisher'))
    ok('ceo: the ledger block lists every area, blocked first', 'House ledger, not done' in ceo_l and 'Blocked one' in ceo_l and 'Knowledge open' in ceo_l
       and ceo_l.index('Blocked one') < ceo_l.index('Progress one') < ceo_l.index('Open two'), ceo_l)
    ok("ceo: the heading says every area, the done count and the export time",
       '<h3>House ledger, not done <span class="in-h-meta">every area · 2 records done in 30 days · as of 2026-10-31 08:00 UTC, the last export</span></h3>' in ceo_l, ceo_l)
    ok('cto: its own areas only (delivery, operations)', 'Open one' in cto_l and 'Blocked one' in cto_l and 'Progress one' not in cto_l and 'Knowledge open' not in cto_l, cto_l)
    ok('cto: blocked first, then open, the longest waiting first', cto_l.index('Blocked one') < cto_l.index('Open one') < cto_l.index('Open two'))
    ok('a ledger row carries the status pill, the title, the id, the area and the kind, and no link',
       '<li class="in-item"><span class="in-pill is-bad">blocked</span><span class="in-item-main">Blocked one<span class="in-item-meta">ledger vault-bbb1 · Operations · decision</span></span><span class="in-item-date">opened 2026-10-10</span></li>' in cto_l, cto_l)
    ok('ledger titles are escaped', 'Open two &lt;b&gt;' in cto_l)
    ok('publisher: a ledger record in its area shows; a done-only seat gets the count line', 'Progress one' in pub_l and 'in-ledger' in pub_l)
    only_done = copy.deepcopy(led)
    only_done['items'] = [x for x in only_done['items'] if x['status'] == 'done']
    od = bi.b_seats(doc, ck, None, only_done, pipe)
    ok('a seat with only done records gets one line with the count', 'House ledger: nothing open in any area; 2 records done in 30 days, as of 2026-10-31 08:00 UTC.' in panel(od, 'ceo')
       and 'in-ledger' not in panel(od, 'ceo'), panel(od, 'ceo'))
    ok("a seat with no record in its areas gets nothing", 'House ledger' not in panel(od, 'cto') and 'House ledger' not in panel(od, 'publisher'))
    ok('the pipeline renders on the publisher with its counts and pieces', 'in-pipeline' in pub_l and '3 pieces pending' in pub_l and 'Live piece' in pub_l and '<span class="in-pill is-warn">in review</span>' in pub_l)
    ok('the pipeline comes after the work and the ledger, before the lens', [pub_l.index(x) for x in ('Nothing open', 'House ledger', 'Publishing pipeline', 'class="in-lens"')] == sorted(pub_l.index(x) for x in ('Nothing open', 'House ledger', 'Publishing pipeline', 'class="in-lens"')))
    ok('the pipeline is on no other seat', 'in-pipeline' not in ceo_l and 'in-pipeline' not in cto_l)
    ok('the footer names both sources with their export times', 'the house ledger' in both and 'as of 2026-10-31 08:00 UTC (<a href="/inside/board/ledger.json">ledger.json</a>' in both and 'the publishing pipeline' in both and 'pipeline.json</a>)' in both, both[-900:])
    ok('the footer names neither source when both are empty', 'From the knowledge vault' not in out)
    ids3 = re.findall(r' id="([^"]+)"', both)
    ok('every id once with both blocks', len(ids3) == len(set(ids3)))
    src2 = f'<!-- static:{bi.BLOCK} -->{both}<!-- /static:{bi.BLOCK} -->'
    ok('a rebuild with both files reproduces the block', bi.block(bi.put_block(src2, doc, ck, led, pipe)) == both)
    ok('lens questions render', '<li>Does it move the goal?</li>' in ceo)
    ok('two holders: the line counts them', 'One holder in every seat today' not in out and '2 holders across 3 seats today.' in out)
    solo = copy.deepcopy(doc)
    for s in solo['seats']:
        s['holder'] = 'A. Holder'
    ok('one holder line', 'One holder in every seat today: A. Holder.' in bi.b_seats(solo, ck))
    one = bi.b_seats(solo, ck)
    metas = re.findall(r'<p class="in-panel-meta">(.*?)</p>', one)
    ok('one holder: no seat line names the holder', len(metas) == 3 and not any('holder' in m or 'A. Holder' in m for m in metas), str(metas))
    ok('one holder: the seat line keeps the areas', metas[0] == 'Direction · reads every area' and metas[1].startswith('Delivery'), str(metas))
    ok('one holder: the name is on the page once', one.count('A. Holder') == 1)
    ok('two holders: each seat line names its holder', '<p class="in-panel-meta">holder A. Holder · Direction · reads every area</p>' in out
       and '<p class="in-panel-meta">holder B. Holder · ' in out)

    # 4c. The game layer (ADR-0058): portraits from one sprite, the level, the bars, the kit, the checks
    sprite = out[:out.index('<div class="in-sec-head">')]
    ok('one hidden sprite with a portrait per seat', sprite.count('<svg class="in-sprites"') == 1 and 'aria-hidden="true"' in sprite
       and re.findall(r'<symbol id="in-face-(\w+)"', sprite) == ['ceo', 'cto', 'publisher'], sprite[:200])
    ok('the tab, the panel head and the roll-up tile point into the sprite', '<use href="#in-face-cto"/>' in card(out, 'cto')
       and '<span class="in-portrait is-bad"><svg class="in-face in-face-l"' in cto and ceo.count('<use href="#in-face-') == 1 + 3)
    ok('every portrait is hidden from a screen reader', all('aria-hidden="true"' in m for m in re.findall(r'<svg class="in-face[^>]*>', out)))
    ok('every portrait row is 16 pixels, hats included', all(len(r) == 16 for k in list(bi.HATS) + ['nobody'] for r in bi.portrait_rows(k))
       and all(len(r) == 16 for _, rows in bi.HATS.values() for r in rows.values()))
    ok('every pixel has a colour', all(c == '.' or c in bi.PIXELS for k in bi.HATS for r in bi.portrait_rows(k) for c in r))
    ok('a seat with no hat gets the bare face', bi.portrait_rows('nobody') == list(bi.FACE) and bi.hat('nobody') == 'no hat')
    ok('the hat is named in the head', 'Hat: a hard hat.' in cto and 'Hat: a paper hat.' in ceo)
    ok('the seats line says the hats are made up', 'Every portrait is the same face; the hats are made up.' in out)
    lvl = re.search(r'<p class="in-level"><b>Level (\d+)</b>', cto)
    ok('the level is the done count in the window', lvl and int(lvl.group(1)) == bi.tally(bi.scope(doc['seats'][1], ck))['done'], str(lvl and lvl.group(1)))
    ok('the roll-up tile carries the level', re.search(r'done in 14 days · level \d+</span></li>', ceo) is not None)
    widths = [int(w) for w in re.findall(r'<i style="width:(\d+)%"></i>', cto[cto.index('class="in-kpis"'):])]
    ok('four bars, the largest count full', len(widths) == 4 and max(widths) == 100 and min(widths) >= 0, str(widths))
    zero = bi.kpis({'open': 0, 'in_progress': 0, 'blocked': 0, 'done': 0})
    ok('all counts zero: empty bars, no division by zero', zero.count('width:0%') == 4)
    ok('the kit lists the machinery', '<b>direction</b><span class="in-kit-what">The weekly review.</span>' in cto)
    ok('the checks list the gates with where each runs', '<code>direction.review-memo</code><span class="in-where">module</span>' in cto)
    here = copy.deepcopy(doc)
    here['seats'][1]['gates'][0]['where'] = 'site gate'
    ok("a check in this site's gate is marked", '<span class="in-where is-here">site gate</span>' in panel(bi.b_seats(here, ck), 'cto'))
    nokey = copy.deepcopy(doc)
    del nokey['where'][bi.HERE]
    try:
        bi.b_seats(nokey, ck)
        ok('a seats file without the site gate key stops the build', False)
    except SystemExit as e:
        ok('a seats file without the site gate key stops the build', 'site gate' in str(e), str(e))
    bare = copy.deepcopy(doc)
    bare['seats'][1]['machinery'], bare['seats'][1]['gates'] = [], []
    ok('no machinery and no gates: no kit and no checks block', 'in-kit' not in panel(bi.b_seats(bare, ck), 'cto') and 'in-checks' not in panel(bi.b_seats(bare, ck), 'cto'))

    # 5. put_block needs the block exactly once
    for name, page in (('missing', '<main></main>'), ('twice', f'<!-- static:{bi.BLOCK} --><!-- /static:{bi.BLOCK} -->' * 2)):
        try:
            bi.put_block(page, doc, ck)
            ok(f'a page with the block {name} stops the build', False)
        except SystemExit as e:
            ok(f'a page with the block {name} stops the build', bi.BLOCK in str(e))

    # 6. The committed files
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = bi.main(['--check'])
    ok('committed files pass --check', rc == 0, buf.getvalue().strip())
    with contextlib.redirect_stderr(io.StringIO()):
        ok('an unknown argument is refused', bi.main(['--chek']) == 2)

    # 7. --check on a copy with an edited block, and with a seats file outside its contract
    tmp = Path(tempfile.mkdtemp())
    saved = (bi.PAGE, bi.bm.DATA)
    try:
        for rel in (bi.PAGE_REL, 'inside/masthead/seats.json'):
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(bi.ROOT / rel, tmp / rel)
        bi.PAGE, bi.bm.DATA = tmp / bi.PAGE_REL, tmp / 'inside/masthead/seats.json'
        src = bi.PAGE.read_text(encoding='utf-8')
        bi.PAGE.write_text(src.replace(f'<!-- static:{bi.BLOCK} -->', f'<!-- static:{bi.BLOCK} -->edited ', 1), encoding='utf-8')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = bi.main(['--check'])
        ok('--check fails on an edited block', rc == 1 and 'differs' in buf.getvalue(), buf.getvalue().strip())
        bi.PAGE.write_text(src, encoding='utf-8')
        bad = json.loads(bi.bm.DATA.read_text(encoding='utf-8'))
        bad['seats'][0]['areas'] = ['sales']
        bi.bm.DATA.write_text(json.dumps(bad), encoding='utf-8')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = bi.main(['--check'])
        ok('--check fails on a seats file outside the contract', rc == 1 and 'seats contract' in buf.getvalue(), buf.getvalue().strip())
        bi.bm.DATA.write_text(json.dumps(json.loads((bi.ROOT / 'inside/masthead/seats.json').read_text(encoding='utf-8'))), encoding='utf-8')
        (tmp / 'inside/board').mkdir(parents=True, exist_ok=True)
        bad_l = json.loads((bi.ROOT / 'inside/board/ledger.json').read_text(encoding='utf-8'))
        bad_l['items'].insert(0, tl.rec('vault-zzz8', 'see 10.0.0.7'))
        (tmp / 'inside/board/ledger.json').write_text(json.dumps(bad_l), encoding='utf-8')
        saved_l, bi.bl.DATA = bi.bl.DATA, tmp / 'inside/board/ledger.json'
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = bi.main(['--check'])
            ok('--check fails on a ledger file outside the contract, naming the pattern', rc == 1 and 'ledger contract' in buf.getvalue() and 'private IPv4' in buf.getvalue(), buf.getvalue().strip())
        finally:
            bi.bl.DATA = saved_l
        bad = json.loads(bi.bm.DATA.read_text(encoding='utf-8'))
        bad['seats'][0]['areas'] = ['sales']
        bi.bm.DATA.write_text(json.dumps(bad), encoding='utf-8')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = bi.main([])
        ok('the build writes nothing on a bad seats file', rc == 1 and bi.PAGE.read_text(encoding='utf-8') == src)
    finally:
        bi.PAGE, bi.bm.DATA = saved
        shutil.rmtree(tmp, ignore_errors=True)

    print(f'{len(failures)} failures')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
