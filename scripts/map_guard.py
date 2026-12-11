#!/usr/bin/env python3
"""Keep a deploy from rolling the map back. Stdlib only.

The deploy job crawls the three sites into map/graph.json (scripts/crawl_map.py). A crawl can fail, time out or come
back short (Substack answering 403 to the runner), and the committed snapshot in git can be weeks old. On 2026-12-10
the crawl step timed out after 5 minutes and the committed snapshot from 2026-10-09 (555 nodes) replaced the live
graph (658 nodes). This script closes that gap in two steps.

    python3 scripts/map_guard.py base  OUT COMMITTED LIVE
    python3 scripts/map_guard.py pick  OUT CRAWL COMMITTED LIVE [--intended]
    python3 scripts/map_guard.py check OUT LIVE [--intended]

base: copies the baseline to OUT. The deploy seeds the crawl's output file with it, because crawl_map.py reads the
previous graph from its output path (Substack posts carried forward, links and titles of pages that failed to load).

pick: the baseline is the newer of the committed snapshot and the graph the site serves now (LIVE, downloaded before
the crawl), by `generated`, then by node count. The crawl replaces the baseline only if it has at least as many nodes
and links (counts, not ids). OUT gets the winner. A missing or unreadable file counts as absent, and so does a graph
whose `generated` lies in the future.

check: exits 1 when OUT has more than 5% fewer nodes than LIVE, or an older `generated`, or LIVE is absent or
unreadable (the deploy cannot prove it does not roll back).

--intended (the pushed commit's message has a line that holds only [map-rollback-intended], or a manual run sets map_rollback_intended)
turns the failures of check into warnings, and lets a smaller crawl win in pick, but only while the live graph is
readable: during an outage the crawl reads the same broken site, so pick keeps the committed snapshot.
"""
import datetime, json, shutil, sys

MARKER = '[map-rollback-intended]'
MAX_DROP = 0.05


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            g = json.load(f)
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
        if (isinstance(g.get('nodes'), list) and isinstance(g.get('links'), list) and isinstance(g.get('generated'), str)
                and g['generated'] <= now):
            return g
    except (OSError, ValueError, AttributeError):
        pass
    return None


def stats(g):
    return f"generated {g['generated']}, nodes {len(g['nodes'])}, links {len(g['links'])}"


def rank(g):
    # `generated` is ISO 8601 UTC with a fixed shape (crawl_map.py), so the string order is the time order.
    return (g['generated'], len(g['nodes']))


def baseline(committed, live):
    """(name, path, graph) of the newer of the committed snapshot and the live graph, or None when both are absent."""
    bases = [(name, path, load(path)) for name, path in (('live', live), ('committed', committed))]
    bases = [b for b in bases if b[2]]
    return max(bases, key=lambda b: rank(b[2])) if bases else None


def base(out, committed, live):
    b = baseline(committed, live)
    if not b:
        print('::warning::no baseline graph: the committed snapshot and the live graph are both missing')
        return None
    shutil.copyfile(b[1], out)
    print(f'baseline {b[0]}: {stats(b[2])}')
    return b[0]


def pick(out, crawl, committed, live, intended=False):
    graphs = {name: load(path) for name, path in (('crawl', crawl), ('committed', committed), ('live', live))}
    for name, g in graphs.items():
        print(f'{name}: ' + (stats(g) if g else 'absent or unreadable'))
    b = baseline(committed, live)
    if not b:
        if graphs['crawl']:
            shutil.copyfile(crawl, out)
            print('picked crawl (no baseline)')
            return 'crawl'
        print('::error::no map graph at all: crawl, committed snapshot and live graph are all missing')
        return None
    base_name, base_path, base_graph = b
    c = graphs['crawl']
    shrink_ok = intended and graphs['live'] is not None
    if intended and not shrink_ok:
        print('::warning::rollback intended, but the live graph is unreadable: a smaller crawl does not win')
    if c and (shrink_ok or (len(c['nodes']) >= len(base_graph['nodes']) and len(c['links']) >= len(base_graph['links']))):
        shutil.copyfile(crawl, out)
        print(f'picked crawl over {base_name}' + (' (rollback intended)' if shrink_ok else ''))
        return 'crawl'
    shutil.copyfile(base_path, out)
    why = 'crawl missing or failed' if not c else 'crawl lost nodes or links'
    print(f'::warning::{why}; the {base_name} graph is deployed ({stats(base_graph)})')
    return base_name


def check(out, live, intended=False):
    o, l = load(out), load(live)
    problems = []
    if not o:
        problems.append(f'{out} is missing or unreadable')
    elif not l:
        problems.append('the live graph could not be read, so the deploy cannot show it keeps the map')
    else:
        print(f'deploying {stats(o)} | live {stats(l)}')
        if len(o['nodes']) < (1 - MAX_DROP) * len(l['nodes']):
            problems.append(f"node count drops from {len(l['nodes'])} to {len(o['nodes'])}, more than {MAX_DROP:.0%}")
        if o['generated'] < l['generated']:
            problems.append(f"generated goes back from {l['generated']} to {o['generated']}")
    for p in problems:
        print(('::warning::' if intended else '::error::') + 'map guard: ' + p
              + ('' if intended else '. If this is intended, run the workflow by hand from main with map_rollback_intended,'
                                       f' or put {MARKER} on a line of its own in the description of the next pull request (the squash commit message).'))
    return 0 if intended or not problems else 1


def main(argv):
    intended = '--intended' in argv
    args = [a for a in argv if a != '--intended']
    if len(args) == 4 and args[0] == 'base':
        return 0 if base(*args[1:]) else 1
    if len(args) == 5 and args[0] == 'pick':
        return 0 if pick(*args[1:], intended=intended) else 1
    if len(args) == 3 and args[0] == 'check':
        return check(*args[1:], intended=intended)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
