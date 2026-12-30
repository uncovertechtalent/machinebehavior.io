#!/usr/bin/env python3
"""The seat tabs of the Inside landing page /inside/ (ADR-0034), from inside/masthead/seats.json and inside/cockpit/cockpit.json.

    python3 scripts/build_inside_seats.py           check both files against their contracts, then write the block
    python3 scripts/build_inside_seats.py --check   write nothing; exit 1 when a file breaks its contract or the page
                                                    block differs from what the two files give

One block in inside/index.html, <!-- static:inside-seats -->: one folder tab per seat in masthead order, then one
dashboard per seat. A tab shows only the seat code and one status pill (ADR-0036): "N blocked" when blocked, else
"N open" when open, else "clear"; the areas and the counts live in the dashboard, not on the tab. A dashboard shows the
lens questions from seats.json, the counts (open, in progress, blocked, and done in the cockpit's 14 days) for the seat's
areas, and the seat's items that are not done, blocked first, each linked to its issue or pull request. The chief
executive's dashboard counts every area, shows one tile per area and the decisions waiting (kind decision, not done) as
on the masthead (ADR-0032), then the items of its own areas, a list new in ADR-0034.

The seats, holders, areas, and lens come from the seats contract (ADR-0032), the items and the area titles from the
cockpit's (ADR-0031), each read through its own loader and check. Two more sources since ADR-0050, each with its own
contract and loader: the house ledger (inside/board/ledger.json, the vault's bead records with the label public), whose
records not done join every seat's queue band for the seat's areas as their own block with their own freshness line,
and the publishing pipeline (inside/publisher/pipeline.json, the drafts with a public teaser), which fills the
publisher's queue band in place of the placeholder it held from ADR-0034. A panel whose data source does not exist
yet is a labelled placeholder with no number; the chief marketing officer's reach signals are the one pending today
(ADR-0053).

Each queue band opens with the seat's board (ADR-0063, scripts/build_boards.py): on the chief executive's seat the holder's
board, what waits for the person across all seats. Two views, the real cards that public records give (inside/boards/real.json,
written by the deploy job) and invented sample cards (inside/boards/sample.json, committed), both in the markup with the one
that opens first in front; inside/seat-boards.js shows one at a time. A page built without real.json says so in its real view.
The committed page is built without it: after a local `build_boards.py --fetch`, delete inside/boards/real.json before
the build, or --check in CI reports the committed page as out of date.

The finance desk on the CFO seat draws itself from inside/finance/sample.json in the browser (ADR-0061). The build only
checks that file, through scripts/build_finance.py, and refuses to run when it is not plainly a sample.

Each dashboard ends with a hand-written slot, <!-- seat-extra:SEAT --> ... <!-- /seat-extra:SEAT -->: the cards and tools
that belong to the seat (deploy feed, apps, front page and the like). The build writes everything else in the block and
carries each slot's content over from the page unchanged, so the slots are edited by hand in inside/index.html.

Every dashboard follows one pane grammar (ADR-0049): four bands in a fixed order, signal, queue, state, tools. The
signal band holds the seat's one live picture: on the chief executive's dashboard a generated roll-up of the seats (one
tile per seat with its state, linking to its dashboard), then the seat's hand-written visual in the part slot
<!-- seat-extra:SEAT/signal --> (the Second brain and the search dashboard on CKO, the finance desk with a sample company
and the cost dashboards on CFO, the site cards on CEO). The queue band holds what needs the seat: the decisions waiting on
CEO, then the seat's items that are not done. The state band holds the lens questions, the functions folded into the seat
(ADR-0060), the counts, the seat's processes with their KPIs and the page each is read on (ADR-0059,
inside/processes/processes.json through its own loader), and the chief executive's area tiles. The tools band is
the seat's own slot. The build refuses a part slot other than SEAT/signal that holds content, and a part slot of a seat
the seats file does not have, so nothing hand-written is dropped by a rebuild.

Without a script the cards are a plain list of links and every dashboard follows in order; the page script turns the
list into tabs. The Conformity checks job runs --check; the deploy job runs the build after the cockpit's fetch,
artifact only, so the tabs are as fresh as the cockpit. Stdlib only. Tests: python3 scripts/test_build_inside_seats.py.
"""
import re, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_boards as bb, build_cockpit as bc, build_finance as bf, build_ledger as bl, build_masthead as bm, build_pipeline as bp, build_processes as pr  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAGE_REL = 'inside/index.html'
PAGE = ROOT / PAGE_REL
BLOCK = 'inside-seats'
CEO = 'ceo'  # the seat that reads every area (ADR-0032)
# The pane grammar (ADR-0049): the blocks of every dashboard in one fixed order, by band. A name is a generated block;
# '/signal' is the seat's hand-written visual, the part slot <!-- seat-extra:SEAT/signal -->. The seat's own slot comes
# last, as the tools band. A block a seat has nothing for renders as nothing.
BANDS = (('signal', ['rollup', '/signal']), ('queue', ['board', 'decisions', 'work', 'ledger', 'pipeline', 'pending']),
         ('state', ['lens', 'functions', 'kpis', 'processes', 'areas']))
ORDER = [n for _, names in BANDS for n in names]
PARTS = ('signal',)  # the part slots a seat may hold content in

# Panels with no data source yet: a title and one line, shown as a labelled placeholder with no number. Empty from
# ADR-0050, which wired the publisher's pipeline, until ADR-0053 gave the chief marketing officer a seat before its data.
PENDING = {
    'cmo': ('Reach signals', 'Index submissions go out on every deploy and the server keeps an access log, but the panel that '
            'shows them does not exist yet, and the AIEO answer probe is not built. Until then the AIEO measurement page '
            'states what is and is not measured.'),
}

STATUS = {'blocked': ('blocked', 'is-bad'), 'in_progress': ('in progress', 'is-warn'), 'open': ('open', 'is-open')}

esc, plural = bc.esc, bc.plural


def tally(items):
    """Open, in progress, and blocked now; done in the cockpit's window (the data keeps no older closed item)."""
    c = {s: sum(1 for x in items if x['status'] == s) for s in bc.OPEN_STATUSES}
    c['done'] = sum(1 for x in items if x['status'] == 'done')
    return c


def live(items):
    return sorted((x for x in items if x['status'] in bc.OPEN_STATUSES),
                  key=lambda x: (bc.STATUS_ORDER[x['status']], x['created'], x['repo'], x['number']))


def code(s):
    return s['seat'].upper()


def areas_label(s, titles):
    names = ' · '.join(esc(titles[a]) for a in s['areas'])
    return names + (' · reads every area' if s['seat'] == CEO else '')


def scope(s, ck):
    """The items the seat's counts cover: every area for the chief executive, the seat's own areas for the others."""
    return ck['items'] if s['seat'] == CEO else [x for x in ck['items'] if x['area'] in s['areas']]


def state(c):
    """The tab's one status (ADR-0036): blocked beats open beats clear; in progress shows in the panel, not the tab.
    Returns (css class, full label, count-only label)."""
    if c['blocked']:
        return 'is-bad', f'{c["blocked"]} blocked', str(c['blocked'])
    if c['open']:
        return 'is-open', f'{c["open"]} open', str(c['open'])
    return 'is-ok', 'clear', '0'


def pill(c):
    """The status pill on a tab: the full label on a wide screen, the count alone (0 for clear) on a phone. Hidden from
    a screen reader, which reads the tab's title and state from the mb-sr text instead, so the state is not said twice."""
    sty, long, short = state(c)
    return (f'<span class="in-pill {sty}" aria-hidden="true"><span class="in-pill-long">{long}</span>'
            f'<span class="in-pill-short">{short}</span></span>')


def short_code(s):
    """PUBLISHER is too wide for a phone tab, so it shows as PUB there; every other code is short already."""
    return 'PUB' if s['seat'] == 'publisher' else code(s)


def cls(name, on):
    return f' class="{name}"' if on else ''


def card(s, ck):
    """A folder tab (ADR-0036): the seat code and one status pill, visible; the full title and state for a screen
    reader. The areas and the counts live in the dashboard below, not on the tab."""
    k, c = esc(s['seat']), tally(scope(s, ck))
    _, long, _ = state(c)
    return (f'<li><a class="in-seat" id="in-tab-{k}" href="#seat-{k}" aria-controls="seat-{k}">'
            f'<span class="in-seat-code" aria-hidden="true"><span class="in-code-long">{esc(code(s))}</span>'
            f'<span class="in-code-short">{esc(short_code(s))}</span></span>'
            f'{pill(c)}'
            f'<span class="mb-sr">{esc(s["title"])}, {long}</span></a></li>')


def kpis(c):
    cells = (('Open', c['open']), ('In progress', c['in_progress']), ('Blocked', c['blocked']),
             (f'Done in {bc.WINDOW_DAYS} days', c['done']))
    return ('<dl class="in-kpis">' + ''.join(
        f'<div{cls("is-bad", k == "Blocked" and v)}><dt>{k}</dt><dd>{v}</dd></div>' for k, v in cells) + '</dl>')


def row(x, titles):
    text, cls = STATUS[x['status']]
    kind = f' · {esc(x["kind"])}' if x['kind'] else ''
    return (f'<li class="in-item"><span class="in-pill {cls}">{text}</span>'
            f'<span class="in-item-main"><a href="{esc(x["url"])}">{esc(x["title"])}</a>'
            f'<span class="in-item-meta">{esc(bc.short(x["repo"]))}#{x["number"]} · {"pull request" if x["pr"] else "issue"} · '
            f'{esc(titles[x["area"]])}{kind}</span></span>'
            f'<span class="in-item-date">opened {esc(x["created"])}</span></li>')


def rows(items, titles):
    return f'<ul class="in-items">{"".join(row(x, titles) for x in items)}</ul>'


def area_tiles(ck, titles):
    out = ''
    for a in bc.AREA_KEYS:
        c = tally([x for x in ck['items'] if x['area'] == a])
        out += (f'<li{cls("is-bad", c["blocked"])}><a href="/inside/cockpit/#{esc(a)}">{esc(titles[a])}</a>'
                f'<span>{c["open"]} open · {c["in_progress"]} in progress · {c["blocked"]} blocked</span></li>')
    return f'<ul class="in-areas">{out}</ul>'


def ledger_row(x, titles):
    text, cls = STATUS[x['status']]
    kind = f' · {esc(x["kind"])}' if x['kind'] else ''
    return (f'<li class="in-item"><span class="in-pill {cls}">{text}</span>'
            f'<span class="in-item-main">{esc(x["title"])}'
            f'<span class="in-item-meta">ledger {esc(x["id"])} · {esc(titles[x["area"]])}{kind}</span></span>'
            f'<span class="in-item-date">opened {esc(x["created"])}</span></li>')


def ledger_block(s, led, titles):
    """The house ledger in a seat's queue band (ADR-0050): the records not done for the seat's areas (every area for the
    chief executive), blocked first, with the done count and the export time in the heading. A seat with no record in
    its areas gets nothing; one with records but none open gets the done count on one line."""
    mine = [x for x in led['items'] if s['seat'] == CEO or x['area'] in s['areas']]
    if not mine:
        return ''
    done, when = bl.tally(mine)['done'], esc(bl.stamp(led))
    names = ' · '.join(esc(titles[a]) for a in s['areas']) if s['seat'] != CEO else 'every area'
    open_ = bl.live(mine)
    if not open_:
        where = 'any area' if s['seat'] == CEO else names
        return (f'<p class="in-empty">House ledger: nothing open in {where}; {plural(done, "record")} done in '
                f'{bl.WINDOW_DAYS} days, as of {when}.</p>')
    return (f'<h3>House ledger, not done <span class="in-h-meta">{names} · {plural(done, "record")} done in '
            f'{bl.WINDOW_DAYS} days · as of {when}, the last export</span></h3>'
            f'<ul class="in-items in-ledger">{"".join(ledger_row(x, titles) for x in open_)}</ul>')


BOARD_LIMIT = 8  # cards shown per list; the rest are counted, with links to lists that hold them all


def seat_label(seat):
    return 'Publisher' if seat == 'publisher' else seat.upper()


def board_card(c, view, ceo):
    """One card: the title and its tags, opening to its lines and, on a real card, its linked source. A details element,
    so it opens without a script and with the keyboard."""
    tags = ''
    if view == 'sample':
        tags += '<span class="in-btag is-sample">sample</span>'
    if c.get('due'):
        tags += f'<span class="in-btag is-due">{esc(c["due"])}</span>'
    if c.get('fn'):
        tags += f'<span class="in-btag is-fn">{esc(c["fn"])}</span>'
    if ceo and c.get('seat'):
        tags += f'<span class="in-btag">{esc(seat_label(c["seat"]))}</span>'
    if c.get('src'):
        tags += f'<span class="in-bsrc">{esc(c["src"])}</span>'
    body = ''.join(f'<p>{esc(line)}</p>' for line in c['lines'])
    if c.get('due'):
        body += f'<p class="in-bk">Due</p><p>{esc(c["due"])}</p>'
    if c.get('ifnot'):
        body += f'<p class="in-bk">If nothing happens</p><p>{esc(c["ifnot"])}</p>'
    if c.get('fn'):
        body += f'<p class="in-bk">Function</p><p>{esc(c["fn"])}, inside the CTO seat</p>'
    if ceo and c.get('seat'):
        body += f'<p class="in-bk">Seat</p><p>{esc(seat_label(c["seat"]))}</p>'
    if c.get('src'):
        body += f'<p class="in-bk">Source</p><p><a href="{esc(c["url"])}">{esc(c["src"])}</a></p>'
    return (f'<li><details class="in-bcard"><summary><span class="in-bcard-t">{esc(c["title"])}</span>'
            f'<span class="in-bcard-m">{tags}</span></summary><div class="in-bcard-b">{body}</div></details></li>')


GH_PULL = re.compile(r'https://github\.com/(uncovertechtalent/[A-Za-z0-9._-]+)/(pull|issues)/\d+')


def more_line(rest, done, view):
    """The line under a cut list: how many cards it leaves out and, for real cards, links to lists that hold every one of
    them (the repository's pull requests or issues on GitHub, the public ledger file, the pipeline file). Never a promise
    of a list on this page."""
    head = plural(len(rest), 'more sample card' if view == 'sample' else 'more card')
    if view == 'sample':
        return f'<p class="in-bmore">{head} in this sample are not shown.</p>'
    links = {}
    for c in rest:
        m = GH_PULL.fullmatch(c.get('url') or '')
        if m:
            repo, pr = m.group(1), m.group(2) == 'pull'
            state = ('is%3Amerged' if pr else 'is%3Aclosed') if done else 'is%3Aopen'
            q = f'is%3A{"pr" if pr else "issue"}+{state}'
            links[f'https://github.com/{repo}/{"pulls" if pr else "issues"}?q={q}'] = f'{bc.short(repo)} {"pull requests" if pr else "issues"}'
        elif (c.get('src') or '').startswith('public ledger'):
            links['/inside/board/ledger.json'] = 'the public ledger file'
        elif c.get('src') == 'publisher pipeline':
            links['/inside/publisher/pipeline.json'] = 'the pipeline file'
    where = ', '.join(f'<a href="{esc(u)}">{esc(t)}</a>' for u, t in sorted(links.items(), key=lambda kv: kv[1]))
    return f'<p class="in-bmore">{head}, all of them listed in: {where}.</p>' if where else f'<p class="in-bmore">{head} not shown.</p>'


def board_view(seat, view, cards, banners):
    ceo = seat == CEO
    lists = ''
    for name in bb.seat_lists(seat, view):
        mine = [c for c in cards if c['list'] == name]
        shown, rest = mine[:BOARD_LIMIT], len(mine) - BOARD_LIMIT
        inner = (f'<ul>{"".join(board_card(c, view, ceo) for c in shown)}</ul>' if shown
                 else '<p class="in-empty">Nothing here.</p>')
        if rest > 0:
            inner += more_line(mine[BOARD_LIMIT:], name == 'Done', view)
        lists += f'<section class="in-blist"><h4>{esc(name)} <span class="in-h-meta">{len(mine)}</span></h4>{inner}</section>'
    notes = ''.join(f'<p class="in-bnote is-{k}">{t}</p>' for k, t in banners)
    return f'<div class="in-board-view" data-view="{view}">{notes}<div class="in-blists">{lists}</div></div>'


def board_block(s, sample, real):
    """The seat board in the queue band (ADR-0063): on the chief executive's seat the holder's board, what waits for the
    person across all seats. Two views, real and sample, both in the markup in the order they open; the page script
    shows one at a time and reveals the switch, so without a script both read in order. The real view opens first,
    except on a seat whose real view has no card, which opens on the sample with a line that says why."""
    k = s['seat']
    ceo = k == CEO
    name = "The holder's board" if ceo else 'Seat board'
    real_cards = real['seats'].get(k, []) if real else []
    default = 'sample' if real and not real_cards else 'real'
    sample_note = [('sample', 'Sample: invented cards for Sample company, the invented company of the finance desk, not the state of this house.')]
    if real:
        held = (f' {plural(real["held"], "card")} held back by the board\'s filter.' if ceo and real['held'] else '')
        real_note = [('real', f'Real: public records only, built {esc(bc.stamp(real))}. Each card names and links its source.{held}')]
        if not real_cards:
            real_note.append(('gap', 'This seat has no public record yet, so its board opens on the sample cards.'))
    else:
        real_note = [('real', 'Real: built at each deploy from public records. This copy of the page was built without '
                              'them, so it shows no real card.')]
    if ceo:
        real_note.append(('gap', 'Real records fill only Yes or no, Approve, Coming, and Done. Now, This week, and When you '
                                 'like come from the holder\'s private board, which stays private.'))
    views = {'real': board_view(k, 'real', real_cards, real_note),
             'sample': board_view(k, 'sample', sample['seats'].get(k, []), sample_note)}
    first, second = (default, 'sample' if default == 'real' else 'real')
    pressed = {v: str(v == default).lower() for v in ('real', 'sample')}
    return (f'<div class="in-board" id="board-{esc(k)}" role="group" data-default="{default}" aria-labelledby="board-{esc(k)}-h">'
            f'<div class="in-board-head"><h3 id="board-{esc(k)}-h">{name}</h3>'
            f'<div class="in-board-switch" role="group" aria-label="Cards to show" hidden>'
            f'<button type="button" data-view="real" aria-pressed="{pressed["real"]}">Real cards</button>'
            f'<button type="button" data-view="sample" aria-pressed="{pressed["sample"]}">Sample cards</button></div></div>'
            f'{views[first]}{views[second]}</div>')


def slot(name, extras):
    return f'<!-- seat-extra:{name} -->{extras.get(name, "")}<!-- /seat-extra:{name} -->'


def rollup(seats, ck):
    """The chief executive's signal (ADR-0049): one tile per seat in masthead order, the seat code, its title, and its
    state in the tab's pill rule, linking to the seat's dashboard; the counts behind the pill on one line beneath. The
    heading says how fresh the counts are."""
    out = ''
    for s in seats:
        k, c = esc(s['seat']), tally(scope(s, ck))
        sty, long, _ = state(c)
        out += (f'<li{cls("is-bad", c["blocked"])}><a href="#seat-{k}"><span class="in-rollup-code">{esc(code(s))}</span>'
                f'<span class="in-rollup-title">{esc(s["title"])}</span><span class="in-pill {sty}">{long}</span></a>'
                f'<span>{c["open"]} open · {c["in_progress"]} in progress · {c["blocked"]} blocked · '
                f'{c["done"]} done in {bc.WINDOW_DAYS} days</span></li>')
    return (f'<h3>Seats <span class="in-h-meta">one tile per seat · counts as of {esc(bc.stamp(ck))}</span></h3>'
            f'<ul class="in-rollup">{out}</ul>')


def panel(s, ck, titles, extras=None, seats=None, led=None, pipe=None, procs=None, boards=None):
    k = esc(s['seat'])
    extras, led, pipe = extras or {}, led or bl.empty(), pipe or bp.empty()
    own = [x for x in ck['items'] if x['area'] in s['areas']]
    parts = {n: '' for n in ORDER}
    parts['lens'] = (f'<div class="in-lens"><p class="in-label">Lens · the questions for every item in this seat</p>'
                     f'<ol>{"".join(f"<li>{esc(q)}</li>" for q in s["lens"])}</ol></div>')
    folded = bm.function_rows(s, 'in-split')
    if folded:
        parts['functions'] = f'<div class="in-functions"><p class="in-label">Functions in this seat</p><ul>{folded}</ul></div>'
    parts['kpis'] = kpis(tally(scope(s, ck)))
    if s['seat'] == CEO:
        waiting = [x for x in live(ck['items']) if x['kind'] == 'decision']
        parts['rollup'] = rollup(seats or [s], ck)
        parts['decisions'] = ('<h3>Decisions waiting</h3>'
                              + (rows(waiting, titles) if waiting else '<p class="in-empty">No open decision with an area label.</p>'))
        parts['areas'] = f'<h3>Areas</h3>{area_tiles(ck, titles)}'
    mine = live(own)
    names = ' · '.join(esc(titles[a]) for a in s['areas'])
    if mine:
        parts['work'] = f'<h3>Not done, blocked first <span class="in-h-meta">{names}</span></h3>{rows(mine, titles)}'
    else:
        done = tally(own)['done']
        parts['work'] = (f'<p class="in-empty">Nothing open in this seat\'s areas ({names}). {plural(done, "item")} done there in '
                 f'the last {bc.WINDOW_DAYS} days.</p>')
    parts['ledger'] = ledger_block(s, led, titles)
    parts['processes'] = pr.seat_block(s['seat'], procs or pr.empty())
    if boards and boards[0]:
        parts['board'] = board_block(s, boards[0], boards[1])
    if s['seat'] == 'publisher':
        parts['pipeline'] = bp.block(pipe)
    if s['seat'] in PENDING:
        name, line = PENDING[s['seat']]
        parts['pending'] = (f'<div class="in-pending"><p class="in-label">{esc(name)} · not wired yet</p><p>{esc(line)}</p></div>')
    body = ''.join(slot(f'{k}{n}', extras) if n.startswith('/') else parts[n] for n in ORDER)
    # The holder is named on a seat line only where the seats differ; with one holder the seats sentence names them once.
    holder = f'holder {esc(s["holder"])} · ' if len({x['holder'] for x in seats or [s]}) > 1 else ''
    return (f'<section class="in-panel" id="seat-{k}" aria-labelledby="seat-{k}-h">'
            f'<div class="in-panel-head"><div><p class="in-label in-accent">{esc(code(s))} dashboard</p>'
            f'<h2 id="seat-{k}-h">{esc(s["title"])}</h2></div>'
            f'<p class="in-panel-meta">{holder}{areas_label(s, titles)}</p></div>'
            f'{body}{slot(k, extras)}</section>')


def b_seats(doc, ck, extras=None, led=None, pipe=None, procs=None, boards=None):
    extras, led, pipe = extras or {}, led or bl.empty(), pipe or bp.empty()
    titles, who = bm.area_titles(), bm.holders(doc)
    if len(who) == 1:
        sub = f'One holder in every seat today: {esc(who[0])}.'
    else:
        sub = f'{plural(len(who), "holder")} across {plural(len(doc["seats"]), "seat")} today.'
    sub += (' A seat that moves to another person is one changed line in the <a href="/inside/masthead/">seats file</a>.')
    return (f'<section class="in-sec" id="seats" aria-labelledby="in-seats-h">'
            f'<div class="in-sec-head"><h2 id="in-seats-h">Seats</h2><p>{sub}</p></div>'
            f'<ul class="in-seat-tabs" aria-label="Seat dashboards">{"".join(card(s, ck) for s in doc["seats"])}</ul>'
            f'</section>'
            f'<div class="in-panels">{"".join(panel(s, ck, titles, extras, doc["seats"], led, pipe, procs, boards) for s in doc["seats"])}</div>'
            f'<p class="in-note">Counts and items: the issues and pull requests with an area label in the public '
            f'<a href="/inside/cockpit/">cockpit</a> data as of {bc.stamp(ck)}; done counts those closed as completed or '
            f'merged in the {bc.WINDOW_DAYS} days to then. Seats, holders, areas, and lens questions: the '
            f'<a href="/inside/masthead/">masthead</a>.{sources(led, pipe)}{board_sources(boards)}</p>')


def sources(led, pipe):
    """The sentence on the two vault sources (ADR-0050), with each file's export time; nothing when neither has a record."""
    out = []
    if led['items']:
        out.append(f'the house ledger, the vault\'s bead records with the label public, as of {esc(bl.stamp(led))} '
                   f'(<a href="/inside/board/ledger.json">ledger.json</a>, shown in full on the <a href="/inside/board/#ledger-h">board</a>)')
    if pipe['pieces']:
        out.append(f'the publishing pipeline, the drafts with a public teaser, as of {esc(bp.stamp(pipe))} '
                   f'(<a href="/inside/publisher/pipeline.json">pipeline.json</a>)')
    if not out:
        return ''
    return ' From the knowledge vault, exported on the holder\'s machine and committed: ' + '; '.join(out) + '.'


def board_sources(boards):
    """The sentence on the seat boards' two card files (ADR-0063)."""
    if not (boards and boards[0]):
        return ''
    real = boards[1]
    when = (f'the real cards from those sources and the state of the open pull requests on GitHub, built {esc(bc.stamp(real))} '
            if real else 'the real cards from those sources, built at each deploy ')
    return (f' Seat boards: {when}(artifact only, never committed); the sample cards from '
            f'<a href="/inside/boards/sample.json">sample.json</a>, invented for an invented company.')


def block_rx():
    return re.compile(rf'<!-- static:{BLOCK} -->(.*?)<!-- /static:{BLOCK} -->', re.S)


def block(src):
    found = block_rx().findall(src)
    if len(found) != 1:
        raise SystemExit(f'build_inside_seats: {PAGE_REL} has {len(found)} <!-- static:{BLOCK} --> blocks, want 1')
    return found[0]


def slots(text):
    """The hand-written content of each slot in a block, by slot name: the seat key, or 'seat/part'."""
    return {m.group(1): m.group(2) for m in re.finditer(r'<!-- seat-extra:(\w+(?:/\w+)?) -->(.*?)<!-- /seat-extra:\1 -->', text, re.S)}


def put_block(src, doc, ck, led=None, pipe=None, procs=None, boards=None):
    found = slots(block(src))
    keys = {s['seat'] for s in doc['seats']}
    lost = sorted(k for k, v in found.items()
                  if '/' in k and v.strip() and (k.split('/', 1)[0] not in keys or k.split('/', 1)[1] not in PARTS))
    if lost:
        raise SystemExit(f'build_inside_seats: {PAGE_REL} holds content in slot {", ".join(lost)}, which the pane grammar '
                         f'(ADR-0049) has no place for; a rebuild would drop it. Move the content to the seat\'s signal slot '
                         f'(SEAT/signal) or its own slot (SEAT)')
    body = b_seats(doc, ck, found, led, pipe, procs, boards)
    return block_rx().sub(lambda _: f'<!-- static:{BLOCK} -->{body}<!-- /static:{BLOCK} -->', src, count=1)


def report(msg):
    print(f'build_inside_seats: {msg}')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv not in ([], ['--check']):
        print('usage: build_inside_seats.py [--check]', file=sys.stderr)
        return 2
    try:
        doc = bm.load(bm.DATA)
    except bm.ContractError as e:
        print(f'build_inside_seats: {bm.DATA.name} breaks the seats contract (ADR-0032):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    try:
        ck = bc.load(bc.DATA)
    except bc.ContractError as e:
        print(f'build_inside_seats: {bc.DATA.name} breaks the cockpit contract (ADR-0031):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    try:
        led = bl.load(bl.DATA)
    except bl.ContractError as e:
        print(f'build_inside_seats: {bl.DATA.name} breaks the ledger contract (ADR-0050):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    try:
        pipe = bp.load(bp.DATA)
    except bp.ContractError as e:
        print(f'build_inside_seats: {bp.DATA.name} breaks the pipeline contract (ADR-0050):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    try:
        procs = pr.load(pr.DATA)
    except pr.ContractError as e:
        print(f'build_inside_seats: {pr.DATA.name} breaks the processes contract (ADR-0059):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    try:
        bf.load()
    except bf.ContractError as e:
        print('build_inside_seats: inside/finance/ breaks the figures contract (ADR-0061):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    ids = [s['seat'] for s in doc['seats']]
    try:
        sample = bb.load(bb.SAMPLE, 'sample', ids)
        real = bb.load(bb.REAL, 'real', ids) if bb.REAL.exists() else None
    except bb.ContractError as e:
        print('build_inside_seats: inside/boards/ breaks the card contract (ADR-0063):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    page = PAGE.read_text(encoding='utf-8')
    new = put_block(page, doc, ck, led, pipe, procs, (sample, real))
    summary = (f'{plural(len(doc["seats"]), "seat")}, cockpit data of {ck["generated"]}, ledger of {led["generated"]} '
               f'({plural(len(led["items"]), "record")}), pipeline of {pipe["generated"]} ({plural(len(pipe["pieces"]), "piece")})')
    if argv == ['--check']:
        same = block(page) == block(new)
        if not same:
            report(f'the {BLOCK} block of {PAGE_REL} differs from what seats.json and cockpit.json give')
        report(f'{summary}; ' + ('page up to date' if same else 'run python3 scripts/build_inside_seats.py'))
        return 0 if same else 1
    if new != page:
        PAGE.write_text(new, encoding='utf-8')
    report(f'{PAGE_REL} written: {summary}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
