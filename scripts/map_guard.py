#!/usr/bin/env python3
"""Keep a deploy from rolling the map back. Stdlib only.

The deploy job crawls the three sites into map/graph.json (scripts/crawl_map.py). A crawl can fail, time out or come
back short (Substack answering 403 to the runner), and the committed snapshot in git can be weeks old. On 2026-12-10
the crawl step timed out after 5 minutes and the committed snapshot from 2026-10-09 (555 nodes) replaced the live
graph (658 nodes). This script closes that gap in two steps.

    python3 scripts/map_guard.py pick  OUT CRAWL COMMITTED LIVE [--intended]
    python3 scripts/map_guard.py check OUT LIVE [--intended]

pick: the baseline is the newer of the committed snapshot and the graph the site serves now (LIVE, downloaded before
the crawl), by `generated`, then by node count. The crawl replaces the baseline only if it lost no nodes and no links
against it. OUT gets the winner. A missing or unreadable file counts as absent.

check: exits 1 when OUT has more than 5% fewer nodes than LIVE, or an older `generated`, or LIVE is absent or
unreadable (the deploy cannot prove it does not roll back).

--intended (the head commit message carries [map-rollback-intended]) lets a smaller crawl win in pick and turns the
failures of check into warnings: for a deliberate cut of pages, or a deploy while the live site is down.
"""
import json, shutil, sys

MARKER = '[map-rollback-intended]'
MAX_DROP = 0.05


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            g = json.load(f)
        if isinstance(g.get('nodes'), list) and isinstance(g.get('links'), list) and isinstance(g.get('generated'), str):
            return g
    except (OSError, ValueError, AttributeError):
        pass
    return None


def stats(g):
    return f"generated {g['generated']}, nodes {len(g['nodes'])}, links {len(g['links'])}"


def rank(g):
    # `generated` is ISO 8601 UTC with a fixed shape (crawl_map.py), so the string order is the time order.
    return (g['generated'], len(g['nodes']))


def pick(out, crawl, committed, live, intended=False):
    graphs = {name: load(path) for name, path in (('crawl', crawl), ('committed', committed), ('live', live))}
    for name, g in graphs.items():
        print(f'{name}: ' + (stats(g) if g else 'absent or unreadable'))
    bases = [(name, graphs[name]) for name in ('live', 'committed') if graphs[name]]
    if not bases:
        if graphs['crawl']:
            shutil.copyfile(crawl, out)
            print('picked crawl (no baseline)')
            return 'crawl'
        print('::error::no map graph at all: crawl, committed snapshot and live graph are all missing')
        return None
    base_name, base = max(bases, key=lambda b: rank(b[1]))
    c = graphs['crawl']
    if c and (intended or (len(c['nodes']) >= len(base['nodes']) and len(c['links']) >= len(base['links']))):
        shutil.copyfile(crawl, out)
        print(f'picked crawl over {base_name}' + (' (rollback intended)' if intended else ''))
        return 'crawl'
    shutil.copyfile(committed if base_name == 'committed' else live, out)
    why = 'crawl missing or failed' if not c else 'crawl lost nodes or links'
    print(f'::warning::{why}; the {base_name} graph is deployed ({stats(base)})')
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
              + ('' if intended else f'. Put {MARKER} in the commit message if this is intended.'))
    return 0 if intended or not problems else 1


def main(argv):
    intended = '--intended' in argv
    args = [a for a in argv if a != '--intended']
    if len(args) == 5 and args[0] == 'pick':
        return 0 if pick(*args[1:], intended=intended) else 1
    if len(args) == 3 and args[0] == 'check':
        return check(*args[1:], intended=intended)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
