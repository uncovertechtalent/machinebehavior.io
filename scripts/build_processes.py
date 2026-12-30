#!/usr/bin/env python3
"""The company processes by seat (ADR-0059), from inside/processes/processes.json.

    python3 scripts/build_processes.py            check the file, then write the blocks of /inside/processes/ and Mission Control
    python3 scripts/build_processes.py --check    write nothing; exit 1 when the file breaks its contract, a block differs
                                                  from what the file gives, or the sitemap date differs from `updated`

Each process names what starts it, what ends it, the one seat that runs it, the seats it works with, the state of the
process, and its KPIs. A KPI has a name, a definition, and a source: the page where its figure is read. `measured` is
true only when that page shows the figure today; a KPI that is not measured says so wherever it appears, and no page
built from this file carries a number for it.

seat_block() is the cut for one seat. build_inside_seats.py puts it in the state band of the seat's dashboard on
/inside/, and build_masthead.py in the seat's tab on the masthead. Seat titles come from inside/masthead/seats.json
(ADR-0032). Stdlib only. Tests: python3 scripts/test_build_processes.py.
"""
import re, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'inside' / 'processes' / 'processes.json'
SITEMAP = ROOT / 'sitemap.xml'
PAGE_URL = '/inside/processes/'
PAGES = {'processes-list': 'inside/processes/index.html', 'processes-states': 'inside/processes/index.html',
         'processes-eyebrow': 'inside/processes/index.html', 'processes-by-seat': 'inside/mission-control/index.html'}
SCHEMA = 1
TOP_KEYS = {'schema', 'updated', 'source', 'states', 'processes'}
KEYS = {'key', 'name', 'start', 'end', 'lead', 'with', 'state', 'kpis'}
KPI_KEYS = {'name', 'what', 'measured', 'source'}
STATES = {'in use': 'is-ok', 'designed': 'is-open', 'draft': 'is-warn'}
URL_RX = re.compile(r'/(?:[a-z0-9-]+/)*(?:#[a-z0-9/-]+)?')
MAX_TEXT, MAX_PROCESSES, MAX_KPIS, MAX_BYTES = 200, 40, 5, 64 * 1024


def _bm():
    import build_masthead  # here, because build_masthead imports this module
    return build_masthead


class ContractError(ValueError):
    pass


def has_anchor(html, frag):
    """True when the page holds the anchor: an id, or for dashboards/<tab> the tab key in a data-dashes list."""
    if frag.startswith('dashboards/'):
        tab = frag.split('/', 1)[1]
        return any(tab in keys.split(',') for keys in re.findall(r'\sdata-dashes="([^"]*)"', html))
    return re.search(rf'\sid="{re.escape(frag)}"', html) is not None


def check(doc):
    """The contract errors of a parsed processes.json, in order; empty when it conforms."""
    bm, errs = _bm(), []
    if not bm._keys(doc, TOP_KEYS, 'top level', errs):
        return errs
    if type(doc['schema']) is not int or doc['schema'] != SCHEMA:
        errs.append(f'schema: {doc["schema"]!r}, want {SCHEMA}')
    bm._date(doc['updated'], 'updated', errs)
    bm._text(doc['source'], None, 'source', errs, bm.MAX_WHAT)
    if not isinstance(doc['states'], dict) or set(doc['states']) != set(STATES):
        errs.append(f'states: want exactly {", ".join(STATES)}')
    else:
        for k, v in doc['states'].items():
            bm._text(v, None, f'states.{k}', errs, MAX_TEXT)
    rows = doc['processes']
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PROCESSES:
        errs.append(f'processes: not a list of 1 to {MAX_PROCESSES}')
        return errs
    seen = set()
    for i, p in enumerate(rows):
        w = f'processes[{i}]'
        if not bm._keys(p, KEYS, w, errs):
            continue
        if not (isinstance(p['key'], str) and bm.SLUG_RX.fullmatch(p['key'])) or p['key'] in seen:
            errs.append(f'{w}.key: not a slug, or listed twice')
        else:
            seen.add(p['key'])
        bm._text(p['name'], bm.NAME_RX, f'{w}.name', errs)
        bm._text(p['start'], None, f'{w}.start', errs, MAX_TEXT)
        bm._text(p['end'], None, f'{w}.end', errs, MAX_TEXT)
        if p['lead'] not in bm.SEATS:
            errs.append(f'{w}.lead: not a seat')
        helpers = p['with']
        if (not isinstance(helpers, list) or any(s not in bm.SEATS or s == p['lead'] for s in helpers)
                or any(helpers.count(s) > 1 for s in helpers)):
            errs.append(f'{w}.with: not a list of distinct seats other than the lead')
        if not isinstance(p['state'], str) or p['state'] not in STATES:
            errs.append(f'{w}.state: not one of {", ".join(STATES)}')
        kpis = p['kpis']
        if not isinstance(kpis, list) or not 1 <= len(kpis) <= MAX_KPIS:
            errs.append(f'{w}.kpis: not a list of 1 to {MAX_KPIS}')
            continue
        for j, k in enumerate(kpis):
            kw = f'{w}.kpis[{j}]'
            if not bm._keys(k, KPI_KEYS, kw, errs):
                continue
            bm._text(k['name'], bm.NAME_RX, f'{kw}.name', errs)
            bm._text(k['what'], None, f'{kw}.what', errs, MAX_TEXT)
            if not isinstance(k['measured'], bool):
                errs.append(f'{kw}.measured: not true or false')
            src = k['source']
            if src is None:
                if k['measured'] is True:
                    errs.append(f'{kw}: measured without a source')
            elif bm._keys(src, {'label', 'url'}, f'{kw}.source', errs):
                bm._text(src['label'], bm.NAME_RX, f'{kw}.source.label', errs)
                if not (isinstance(src['url'], str) and URL_RX.fullmatch(src['url'])):
                    errs.append(f'{kw}.source.url: not a root-absolute path on this site')
                else:
                    path, _, frag = src['url'].partition('#')
                    page = ROOT / path.strip('/') / 'index.html'
                    if not page.is_file():
                        errs.append(f'{kw}.source.url: no such page')
                    elif frag and not has_anchor(page.read_text(encoding='utf-8'), frag):
                        errs.append(f'{kw}.source.url: source anchor missing: {src["url"]}')
    return errs


def load(path=None):
    path = path or DATA
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ContractError(f'{path.name} is larger than {MAX_BYTES} bytes')
    bm = _bm()
    try:
        doc = bm.parse(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as e:
        raise ContractError(f'{path.name} is not valid JSON: {e}') from None
    errs = check(doc)
    if errs:
        raise ContractError('\n'.join(errs))
    return doc


def empty():
    """No process: every block for a seat renders as nothing."""
    return {'processes': []}


def esc(s):
    return _bm().esc(s)


def pill(state):
    return f'<span class="pr-pill {STATES[state]}">{esc(state)}</span>'


def look(k):
    """Where the seat looks for a KPI. A KPI that is not measured says so first; its link, if any, is background."""
    src = k['source']
    link = f'<a href="{esc(src["url"])}">{esc(src["label"])}</a>' if src else ''
    if k['measured']:
        return f'<span class="pr-look">Look at {link}</span>'
    return f'<span class="pr-look is-none">Not measured yet{"; background: " + link if link else ""}</span>'


def kpi_list(p):
    return ('<ul class="pr-kpis">' + ''.join(
        f'<li><b>{esc(k["name"])}</b> <span class="pr-what">{esc(k["what"])}</span> {look(k)}</li>' for k in p['kpis']) + '</ul>')


def seat_block(seat, doc, level='h3'):
    """The cut for one seat: the processes it runs, each with its state and KPIs, then those it works with."""
    runs = [p for p in doc['processes'] if p['lead'] == seat]
    helps = [p for p in doc['processes'] if seat in p['with']]
    if not runs and not helps:
        return ''
    link = lambda p: f'<a href="{PAGE_URL}#{esc(p["key"])}">{esc(p["name"])}</a>'
    out = f'<div class="pr-seat"><{level}>Processes and KPIs</{level}>'
    if runs:
        out += '<ul class="pr-runs">' + ''.join(
            f'<li><p class="pr-name">{link(p)} {pill(p["state"])}</p>{kpi_list(p)}</li>' for p in runs) + '</ul>'
    if helps:
        out += f'<p class="pr-helps">Works with: {", ".join(link(p) for p in helps)}.</p>'
    return out + '</div>'


def seat_link(key, titles):
    return f'<a href="/inside/#seat-{esc(key)}">{esc(titles[key])}</a>'


def b_list(doc, titles):
    out = ''
    for p in doc['processes']:
        helpers = ', '.join(seat_link(s, titles) for s in p['with'])
        out += (f'<li class="card pr-card" id="{esc(p["key"])}"><h2>{esc(p["name"])} {pill(p["state"])}</h2>'
                f'<dl class="pr-facts"><div><dt>Starts when</dt><dd>{esc(p["start"])}</dd></div>'
                f'<div><dt>Done when</dt><dd>{esc(p["end"])}</dd></div>'
                f'<div><dt>Run by</dt><dd>{seat_link(p["lead"], titles)}</dd></div>'
                + (f'<div><dt>Works with</dt><dd>{helpers}</dd></div>' if helpers else '')
                + f'</dl><h3>KPIs</h3>{kpi_list(p)}</li>')
    return f'<ol class="pr-list">{out}</ol>'


def b_states(doc, titles):
    return ('<dl class="pr-states">' + ''.join(f'<div><dt>{pill(s)}</dt><dd>{esc(doc["states"][s])}</dd></div>' for s in STATES) + '</dl>')


def b_eyebrow(doc, titles):
    return f'Inside · Processes · {esc(doc["updated"])}'


def b_by_seat(doc, titles):
    """Mission Control's cut: one row per process in order, with its seat, its state, and where its KPIs are read."""
    rows = ''
    for p in doc['processes']:
        seen = [f'<a href="{esc(k["source"]["url"])}">{esc(k["source"]["label"])}</a>' for k in p['kpis'] if k['measured']]
        rows += (f'<tr><th scope="row"><a href="{PAGE_URL}#{esc(p["key"])}">{esc(p["name"])}</a></th>'
                 f'<td>{seat_link(p["lead"], titles)}</td><td>{pill(p["state"])}</td>'
                 f'<td>{", ".join(seen) or "not measured yet"}</td></tr>')
    return ('<table class="pr-table"><thead><tr><th scope="col">Process</th><th scope="col">Run by</th><th scope="col">State</th>'
            f'<th scope="col">KPIs read at</th></tr></thead><tbody>{rows}</tbody></table>')


BLOCKS = {'processes-eyebrow': b_eyebrow, 'processes-states': b_states, 'processes-list': b_list, 'processes-by-seat': b_by_seat}


def block_rx(name):
    return re.compile(rf'<!-- static:{name} -->(.*?)<!-- /static:{name} -->', re.S)


def block(src, name):
    found = block_rx(name).findall(src)
    if len(found) != 1:
        raise SystemExit(f'build_processes: {PAGES[name]} has {len(found)} <!-- static:{name} --> blocks, want 1')
    return found[0]


def put(src, name, body):
    block(src, name)
    return block_rx(name).sub(lambda _: f'<!-- static:{name} -->{body}<!-- /static:{name} -->', src, count=1)


SITEMAP_RX = re.compile(rf'(<url><loc>https://machinebehavior\.io{re.escape(PAGE_URL)}</loc><lastmod>)(\d{{4}}-\d{{2}}-\d{{2}})')


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv not in ([], ['--check']):
        print('usage: build_processes.py [--check]', file=sys.stderr)
        return 2
    bm = _bm()
    try:
        doc = load()
        titles = {s['seat']: s['title'] for s in bm.load(bm.DATA)['seats']}
    except (ContractError, bm.ContractError) as e:
        print('build_processes: a data file breaks its contract (ADR-0059, ADR-0032):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    missing = sorted({s for p in doc['processes'] for s in [p['lead'], *p['with']]} - set(titles))
    if missing:
        print(f'build_processes: seats not in seats.json: {", ".join(missing)}', file=sys.stderr)
        return 1
    sitemap = SITEMAP.read_text(encoding='utf-8')
    m = SITEMAP_RX.search(sitemap)
    if not m:
        raise SystemExit(f'build_processes: sitemap.xml has no line for {PAGE_URL}')
    differ = [] if m.group(2) == doc['updated'] else [f'sitemap.xml lastmod of {PAGE_URL}']
    pages = {rel: (ROOT / rel).read_text(encoding='utf-8') for rel in dict.fromkeys(PAGES.values())}
    new = dict(pages)
    for name, rel in PAGES.items():
        body = BLOCKS[name](doc, titles)
        if block(pages[rel], name) != body:
            differ.append(f'{name} in {rel}')
        new[rel] = put(new[rel], name, body)
    n = len(doc['processes'])
    if argv == ['--check']:
        for d in differ:
            print(f'build_processes: differs from what processes.json gives: {d}')
        print(f'build_processes: {n} processes, updated {doc["updated"]}; '
              + ('pages up to date' if not differ else 'run python3 scripts/build_processes.py'))
        return 1 if differ else 0
    SITEMAP.write_text(SITEMAP_RX.sub(lambda x: x.group(1) + doc['updated'], sitemap, count=1), encoding='utf-8')
    for rel, text in new.items():
        if text != pages[rel]:
            (ROOT / rel).write_text(text, encoding='utf-8')
    print(f'build_processes: {n} processes written, updated {doc["updated"]}; run python3 scripts/site_chrome.py for the chrome')
    return 0


if __name__ == '__main__':
    sys.exit(main())
