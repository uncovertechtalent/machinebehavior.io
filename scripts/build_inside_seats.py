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

Each dashboard ends with a hand-written slot, <!-- seat-extra:SEAT --> ... <!-- /seat-extra:SEAT -->: the cards and tools
that belong to the seat (deploy feed, apps, front page and the like). The build writes everything else in the block and
carries each slot's content over from the page unchanged, so the slots are edited by hand in inside/index.html.

Every dashboard follows one pane grammar (ADR-0049): four bands in a fixed order, signal, queue, state, tools. The
signal band holds the seat's one live picture: on the chief executive's dashboard a generated roll-up of the seats (one
tile per seat with its state, linking to its dashboard), then the seat's hand-written visual in the part slot
<!-- seat-extra:SEAT/signal --> (the Second brain and the search dashboard on CKO, the cost dashboards on CFO, the site
cards on CEO). The queue band holds what needs the seat: the decisions waiting on CEO, then the seat's items that are
not done. The state band holds the lens questions, the counts, and the chief executive's area tiles. The tools band is
the seat's own slot. The build refuses a part slot other than SEAT/signal that holds content, and a part slot of a seat
the seats file does not have, so nothing hand-written is dropped by a rebuild.

The game layer (ADR-0058) adds three things on top of the grammar and takes nothing away. Every seat gets a pixel
portrait: one face for every seat and a hat per seat (FACE and HATS below), drawn once in a hidden SVG sprite at the
top of the block and shown on the tab, on the roll-up tile, and in the panel head; the portrait is decorative and
hidden from a screen reader, and a seat with no hat in HATS gets the bare face. The panel head carries the seat's level,
which is its done count in the cockpit's window and nothing else, and the counts carry a bar each, scaled to the
largest of the four. The tools band opens with two generated blocks from the seats file, the seat's machinery as its
kit and its gates as the checks it carries, each check with the place it runs; the seat's own slot follows them.

Without a script the cards are a plain list of links and every dashboard follows in order; the page script turns the
list into tabs. The Conformity checks job runs --check; the deploy job runs the build after the cockpit's fetch,
artifact only, so the tabs are as fresh as the cockpit. Stdlib only. Tests: python3 scripts/test_build_inside_seats.py.
"""
import re, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_cockpit as bc, build_ledger as bl, build_masthead as bm, build_pipeline as bp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAGE_REL = 'inside/index.html'
PAGE = ROOT / PAGE_REL
BLOCK = 'inside-seats'
CEO = 'ceo'  # the seat that reads every area (ADR-0032)
# The pane grammar (ADR-0049): the blocks of every dashboard in one fixed order, by band. A name is a generated block;
# '/signal' is the seat's hand-written visual, the part slot <!-- seat-extra:SEAT/signal -->. The seat's own slot comes
# last, closing the tools band after the generated kit and checks (ADR-0058). A block a seat has nothing for renders as
# nothing.
BANDS = (('signal', ['rollup', '/signal']), ('queue', ['decisions', 'work', 'ledger', 'pipeline', 'pending']),
         ('state', ['lens', 'kpis', 'areas']), ('tools', ['kit', 'checks']))
ORDER = [n for _, names in BANDS for n in names]
PARTS = ('signal',)  # the part slots a seat may hold content in

# Panels with no data source yet: a title and one line, shown as a labelled placeholder with no number. Empty from
# ADR-0050, which wired the publisher's pipeline, until ADR-0053 gave the chief marketing officer a seat before its data.
PENDING = {
    'cmo': ('Reach signals', 'Index submissions go out on every deploy and the server keeps an access log, but the panel that '
            'shows them does not exist yet, and the AIEO answer probe is not built. Until then the AIEO measurement page '
            'states what is and is not measured.'),
}

# The portraits (ADR-0058): a 16 by 16 pixel face, the same for every seat, and a hat per seat drawn over it. Each row is
# 16 characters; '.' is empty in FACE and "leave the face" in a hat row; every other character is a colour in PIXELS.
# The hats are made up, and the page says so.
FACE = ('................', '................', '................', '................',
        '.....hhhhhh.....', '....hhhhhhhh....', '....hssssssh....', '....sesssses....',
        '...ssssssssss...', '....sssSSsss....', '....ssmmmmss....', '.....ssssss.....',
        '......SSSS......', '...bbbbbbbbbb...', '..bbbbbbbbbbbb..', '..bbbbbbbbbbbb..')
HATS = {  # seat: (what the page calls the hat, {row: pixels})
    'ceo': ('a paper hat', {1: '........p.......', 2: '.......ppP......', 3: '......piipP.....', 4: '.....pppppPP....',
                            5: '...PPPPPPPPPP...'}),
    'cto': ('a hard hat', {2: '......yyyy......', 3: '.....yywyyy.....', 4: '....yyywyyyy....', 5: '..YYYYYYYYYYYY..'}),
    'cfo': ('a green visor', {5: '...gggggggggg...', 6: '..GGGGGGGGGGGG..'}),
    'chro': ('a headset', {3: '.....kkkkkk.....', 4: '....k......k....', 5: '...k........k...', 6: '...k........k...',
                           7: '..kk........kk..', 8: '..kk........kk..', 9: '...k............', 10: '...kkkK.........'}),
    'publisher': ('a flat cap', {2: '.....nnnnnn.....', 3: '....nnnnnnnn....', 4: '...nnnnnnnnnn...', 5: '..NNNNNN........'}),
    'cmo': ('a party hat', {0: '.......W........', 1: '.......rr.......', 2: '......rwrr......', 3: '......rrrwr.....',
                            4: '.....rwrrrrr....'}),
    'cko': ('reading glasses and a pencil', {5: '............yyp.', 7: '....oeooooeo....'}),
}
PIXELS = {'s': '#E8B894', 'S': '#C98F6A', 'h': '#5A3B2A', 'e': '#1B1317', 'm': '#9A4A3A', 'b': '#4A6F8F',
          'p': '#EFE8DC', 'P': '#B8AD9C', 'i': '#6B6258', 'y': '#F2C14E', 'Y': '#C4932A', 'w': '#FFF6D8',
          'g': '#3FAE7A', 'G': '#2A7A55', 'k': '#2B2B33', 'K': '#FF7A66', 'n': '#7A6550', 'N': '#4F4033',
          'r': '#FF7A66', 'W': '#F2D47A', 'o': '#E6DDD0'}

HERE = 'site gate'  # the key in the seats file's where map for a check in this site's own gate (ADR-0058)

STATUS = {'blocked': ('blocked', 'is-bad'), 'in_progress': ('in progress', 'is-warn'), 'open': ('open', 'is-open')}

esc, plural = bc.esc, bc.plural


def portrait_rows(seat):
    """The 16 rows of a seat's portrait: the face with the seat's hat drawn over it."""
    rows = list(FACE)
    for r, line in HATS.get(seat, ('', {}))[1].items():
        rows[r] = ''.join(f if h == '.' else h for f, h in zip(rows[r], line))
    return rows


def symbol(seat):
    """One <symbol> of the sprite: a rect per run of one colour in a row."""
    rects = ''
    for y, row in enumerate(portrait_rows(seat)):
        x = 0
        while x < len(row):
            c, w = row[x], 1
            while x + w < len(row) and row[x + w] == c:
                w += 1
            if c != '.':
                rects += f'<rect x="{x}" y="{y}" width="{w}" height="1" fill="{PIXELS[c]}"/>'
            x += w
    return f'<symbol id="in-face-{esc(seat)}" viewBox="0 0 16 16">{rects}</symbol>'


def sprites(seats):
    """The hidden sprite with one portrait per seat; every portrait on the page points into it."""
    return ('<svg class="in-sprites" width="0" height="0" aria-hidden="true" focusable="false">'
            + ''.join(symbol(s['seat']) for s in seats) + '</svg>')


def face(seat, size):
    return (f'<svg class="in-face in-face-{size}" aria-hidden="true" focusable="false" shape-rendering="crispEdges">'
            f'<use href="#in-face-{esc(seat)}"/></svg>')


def hat(seat):
    return HATS.get(seat, ('no hat', {}))[0]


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
            f'{face(s["seat"], "s")}'
            f'<span class="in-seat-code" aria-hidden="true"><span class="in-code-long">{esc(code(s))}</span>'
            f'<span class="in-code-short">{esc(short_code(s))}</span></span>'
            f'{pill(c)}'
            f'<span class="mb-sr">{esc(s["title"])}, {long}</span></a></li>')


def kpis(c):
    """The four counts, each with a bar scaled to the largest of the four (ADR-0058); the bar is decoration, the number
    is the text."""
    cells = (('Open', c['open'], 'is-open'), ('In progress', c['in_progress'], 'is-warn'), ('Blocked', c['blocked'], 'is-bad'),
             (f'Done in {bc.WINDOW_DAYS} days', c['done'], 'is-ok'))
    top = max(1, *(v for _, v, _ in cells))
    return ('<dl class="in-kpis">' + ''.join(
        f'<div{cls("is-bad", k == "Blocked" and v)}><dt>{k}</dt><dd>{v}<span class="in-meter {m}" aria-hidden="true">'
        f'<i style="width:{round(100 * v / top)}%"></i></span></dd></div>' for k, v, m in cells) + '</dl>')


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


def kit(s):
    """The seat's machinery from the seats file as its kit (ADR-0058): one slot per piece, its name and what it does."""
    if not s.get('machinery'):
        return ''
    out = ''.join(f'<li><span class="in-slot" aria-hidden="true">{esc(m["name"][:2].upper())}</span>'
                  f'<span><b>{esc(m["name"])}</b><span class="in-kit-what">{esc(m["what"])}</span></span></li>'
                  for m in s['machinery'])
    return (f'<h3>Kit <span class="in-h-meta">the machinery of the seat · {plural(len(s["machinery"]), "piece")}</span></h3>'
            f'<ul class="in-kit">{out}</ul>')


def checks(s):
    """The seat's gates from the seats file as the checks it carries (ADR-0058), each with the place it runs; the
    masthead says what each place means."""
    if not s.get('gates'):
        return ''
    out = ''.join(f'<li><code>{esc(g["check"])}</code><span class="in-where{" is-here" if g["where"] == HERE else ""}">'
                  f'{esc(g["where"])}</span><span class="in-kit-what">{esc(g["what"])}</span></li>' for g in s['gates'])
    return (f'<h3>Checks it carries <span class="in-h-meta">{plural(len(s["gates"]), "check")} · where each runs: '
            f'<a href="/inside/masthead/#seats">masthead</a></span></h3><ul class="in-checks">{out}</ul>')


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
        out += (f'<li{cls("is-bad", c["blocked"])}><a href="#seat-{k}">{face(s["seat"], "m")}'
                f'<span class="in-rollup-code">{esc(code(s))}</span>'
                f'<span class="in-rollup-title">{esc(s["title"])}</span><span class="in-pill {sty}">{long}</span></a>'
                f'<span>{c["open"]} open · {c["in_progress"]} in progress · {c["blocked"]} blocked · '
                f'{c["done"]} done in {bc.WINDOW_DAYS} days · level {c["done"]}</span></li>')
    return (f'<h3>Seats <span class="in-h-meta">one tile per seat · counts as of {esc(bc.stamp(ck))}</span></h3>'
            f'<ul class="in-rollup">{out}</ul>')


def panel(s, ck, titles, extras=None, seats=None, led=None, pipe=None):
    k = esc(s['seat'])
    extras, led, pipe = extras or {}, led or bl.empty(), pipe or bp.empty()
    own = [x for x in ck['items'] if x['area'] in s['areas']]
    parts = {n: '' for n in ORDER}
    parts['lens'] = (f'<div class="in-lens"><p class="in-label">Lens · the questions for every item in this seat</p>'
                     f'<ol>{"".join(f"<li>{esc(q)}</li>" for q in s["lens"])}</ol></div>')
    counts = tally(scope(s, ck))
    parts['kpis'] = kpis(counts)
    parts['kit'], parts['checks'] = kit(s), checks(s)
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
    if s['seat'] == 'publisher':
        parts['pipeline'] = bp.block(pipe)
    if s['seat'] in PENDING:
        name, line = PENDING[s['seat']]
        parts['pending'] = (f'<div class="in-pending"><p class="in-label">{esc(name)} · not wired yet</p><p>{esc(line)}</p></div>')
    body = ''.join(slot(f'{k}{n}', extras) if n.startswith('/') else parts[n] for n in ORDER)
    # The holder is named on a seat line only where the seats differ; with one holder the seats sentence names them once.
    holder = f'holder {esc(s["holder"])} · ' if len({x['holder'] for x in seats or [s]}) > 1 else ''
    sty, level = state(counts)[0], counts['done']
    return (f'<section class="in-panel" id="seat-{k}" aria-labelledby="seat-{k}-h">'
            f'<div class="in-panel-head"><span class="in-portrait {sty}">{face(s["seat"], "l")}</span>'
            f'<div class="in-panel-id"><p class="in-label in-accent">{esc(code(s))} dashboard</p>'
            f'<h2 id="seat-{k}-h">{esc(s["title"])}</h2>'
            f'<p class="in-panel-meta">{holder}{areas_label(s, titles)}</p>'
            f'<p class="in-level"><b>Level {level}</b> Items done in the last {bc.WINDOW_DAYS} days; a level counts nothing '
            f'else. Hat: {esc(hat(s["seat"]))}.</p></div></div>'
            f'{body}{slot(k, extras)}</section>')


def b_seats(doc, ck, extras=None, led=None, pipe=None):
    extras, led, pipe = extras or {}, led or bl.empty(), pipe or bp.empty()
    if HERE not in doc.get('where', {}):
        raise SystemExit(f'build_inside_seats: the seats file has no "{HERE}" key in its where map; the checks block marks '
                         f'the checks of this site\'s gate by that key (ADR-0058), so a renamed key would drop the mark silently')
    titles, who = bm.area_titles(), bm.holders(doc)
    if len(who) == 1:
        sub = f'One holder in every seat today: {esc(who[0])}.'
    else:
        sub = f'{plural(len(who), "holder")} across {plural(len(doc["seats"]), "seat")} today.'
    sub += (' A seat that moves to another person is one changed line in the <a href="/inside/masthead/">seats file</a>.'
            ' Every portrait is the same face; the hats are made up.')
    return (f'<section class="in-sec" id="seats" aria-labelledby="in-seats-h">{sprites(doc["seats"])}'
            f'<div class="in-sec-head"><h2 id="in-seats-h">Seats</h2><p>{sub}</p></div>'
            f'<ul class="in-seat-tabs" aria-label="Seat dashboards">{"".join(card(s, ck) for s in doc["seats"])}</ul>'
            f'</section>'
            f'<div class="in-panels">{"".join(panel(s, ck, titles, extras, doc["seats"], led, pipe) for s in doc["seats"])}</div>'
            f'<p class="in-note">Counts and items: the issues and pull requests with an area label in the public '
            f'<a href="/inside/cockpit/">cockpit</a> data as of {bc.stamp(ck)}; done counts those closed as completed or '
            f'merged in the {bc.WINDOW_DAYS} days to then. Seats, holders, areas, and lens questions: the '
            f'<a href="/inside/masthead/">masthead</a>.{sources(led, pipe)}</p>')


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


def put_block(src, doc, ck, led=None, pipe=None):
    found = slots(block(src))
    keys = {s['seat'] for s in doc['seats']}
    lost = sorted(k for k, v in found.items()
                  if '/' in k and v.strip() and (k.split('/', 1)[0] not in keys or k.split('/', 1)[1] not in PARTS))
    if lost:
        raise SystemExit(f'build_inside_seats: {PAGE_REL} holds content in slot {", ".join(lost)}, which the pane grammar '
                         f'(ADR-0049) has no place for; a rebuild would drop it. Move the content to the seat\'s signal slot '
                         f'(SEAT/signal) or its own slot (SEAT)')
    body = b_seats(doc, ck, found, led, pipe)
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
    page = PAGE.read_text(encoding='utf-8')
    new = put_block(page, doc, ck, led, pipe)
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
