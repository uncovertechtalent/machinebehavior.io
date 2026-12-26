#!/usr/bin/env python3
"""Keep a deploy from rolling the map back. Stdlib only.

The deploy job crawls the three sites into map/graph.json (scripts/crawl_map.py). A crawl can fail, time out or come
back short (Substack answering 403 to the runner), and the committed snapshot in git can be weeks old. On 2026-12-10
the crawl step timed out after 5 minutes and the committed snapshot from 2026-10-09 (555 nodes) replaced the live
graph (658 nodes). This script closes that gap in two steps.

    python3 scripts/map_guard.py base  OUT COMMITTED LIVE
    python3 scripts/map_guard.py pick  OUT CRAWL COMMITTED LIVE [--report R] [--decision D] [--intended]
    python3 scripts/map_guard.py check OUT LIVE [--report R] [--intended]
    python3 scripts/map_guard.py verdict D

base: copies the baseline to OUT. The deploy seeds the crawl's output file with it, because crawl_map.py reads the
previous graph from its output path (Substack posts carried forward, links and titles of pages that failed to load).

pick: the baseline is the newer of the committed snapshot and the graph the site serves now (LIVE, downloaded before
the crawl), by `generated`, then by node count. The crawl replaces the baseline unless it loses an address it cannot
explain (ADR-0064, which replaces the count rule of ADR-0056). The crawler's report (--report, written by
crawl_map.py --report) says which sitemaps it read, which pages they list, which pages answered 404 or 410, and which
failed to load. A lost page of the three sites is explained when it answered 404 or 410, or when its site's sitemap was
read, no longer lists it, and the page did not fail to load. A lost Substack post is explained when the archive was read,
listed fewer posts than it was asked for, and no longer names it (the feed holds only the newest posts). Any other lost node is explained when every page that linked to it loaded and
is still there, or was itself removed. A crawl is refused when it loses an address it cannot explain, when a site's
sitemap could not be read (its pages are not carried forward), or when a site loses more than 10% of its pages and more
than two at once (an outage must not hide behind growth on another site; a small site may lose one or two). A crawl without a report is refused when it loses anything.
OUT gets the winner; --decision writes what was refused and why, for `verdict`. A missing or unreadable file counts as
absent, and so does a graph whose `generated` lies in the future.

check: exits 1 when OUT loses an address against LIVE that the report cannot explain (the same rules), when OUT has an
older `generated`, or when LIVE is absent or unreadable (the deploy cannot prove it does not roll back).

verdict: exits 1 when the decision says the crawl was refused, so the refusal shows as a failed step after the deploy;
the site deploys with the previous map. It writes the reasons to the job summary.

--intended (the pushed commit's message has a line that holds only [map-rollback-intended], or a manual run sets map_rollback_intended)
turns the refusals of pick and the failures of check into warnings, but only while the live graph is readable: during
an outage the crawl reads the same broken site, so pick keeps the committed snapshot.
"""
import datetime, json, os, shutil, sys
from urllib.parse import urlparse

MARKER = '[map-rollback-intended]'
# Used only when a report does not name them; crawl_map.py writes the sites, the Substack host and the archive limit.
SITE_HOSTS = ('machinebehavior.io', 'tychat.io', 'uncovertechtalent.com')
SUBSTACK = 'coetzeestefan.substack.com'
MAX_SITE_DROP = 0.10  # share of a site's pages one crawl may lose ...
MIN_SITE_LOSS = 2     # ... but a site may always lose this many explained pages (tychat.io has 7: one is 14%)
SUBSTACK_ARCHIVE_LIMIT = 50  # crawl_map.py asks the archive for at most this many posts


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


def load_report(path):
    try:
        with open(path, encoding='utf-8') as f:
            r = json.load(f)
        if isinstance(r, dict) and all(isinstance(r.get(k), list) for k in ('listed', 'gone', 'failed')) and isinstance(r.get('sitemaps'), dict):
            return r
    except (OSError, ValueError, TypeError):
        pass
    return None


def judge(old, new, report, per_site=True):
    """Compare by address. Returns (refusals, accepted): refusals are the reasons not to take `new` over `old`,
    accepted the lost addresses with the reason each loss is explained. per_site adds the rules about a whole site (a
    failed sitemap, more than 10% and more than two pages lost); `check` leaves them out, because a refused crawl deploys the unchanged baseline."""
    new_ids = {n['id'] for n in new['nodes']}
    lost = [n for n in old['nodes'] if n['id'] not in new_ids]
    refusals, accepted = [], []
    if report is None:
        if lost:
            refusals.append(f'{len(lost)} addresses are missing and the crawl left no report to say why')
        return refusals, accepted
    gone, failed, listed = set(report['gone']), set(report['failed']), set(report['listed'])
    sitemaps, sub = report['sitemaps'], report.get('substack') or {}
    hosts = tuple(sitemaps) or SITE_HOSTS  # the crawler names the sites it crawled
    sub_host, sub_limit = sub.get('host') or SUBSTACK, sub.get('limit') or SUBSTACK_ARCHIVE_LIMIT
    if per_site:
        for host in hosts:
            if not sitemaps.get(host):
                refusals.append(f'{host}: the sitemap could not be read, so its pages are not carried forward')
    explained, rest = {}, []
    for n in lost:
        u, host = n['id'], urlparse(n['id']).netloc
        if u in gone:
            explained[u] = 'answers 404 or 410'
        elif host in hosts:
            if u in failed:
                refusals.append(f'{u}: lost, and it failed to load')
            elif not sitemaps.get(host):
                refusals.append(f'{u}: lost, and the sitemap of {host} could not be read')
            elif u in listed:
                refusals.append(f'{u}: lost, although the sitemap lists it')
            else:
                explained[u] = 'its sitemap no longer lists it'
        elif host == sub_host and n.get('kind') == 'substack':
            if sub.get('source') != 'archive':
                refusals.append(f'{u}: lost, and only the feed or the previous graph listed the posts (the feed holds the newest only)')
            elif len(sub.get('listed') or []) >= sub_limit:
                refusals.append(f'{u}: lost, and the archive listing is full ({sub_limit}), so older posts are not in it')
            elif u in set(sub.get('listed') or []):
                refusals.append(f'{u}: lost, although the Substack listing names it')
            else:
                explained[u] = 'the Substack listing no longer names it'
        else:
            rest.append(n)
    sources = {}
    for link in old['links']:
        sources.setdefault(link.get('target'), set()).add(link.get('source'))
    for n in rest:
        u = n['id']
        bad = sorted(s for s in sources.get(u, ()) if s in failed or (s not in new_ids and s not in explained))
        if bad:
            refusals.append(f'{u}: lost, and a page that linked to it failed to load or is missing ({bad[0]})')
        else:
            explained[u] = 'no page that loaded links to it any more'
    for host in (hosts + (sub_host,)) if per_site else ():
        had = sum(1 for n in old['nodes'] if urlparse(n['id']).netloc == host)
        lose = sum(1 for n in lost if urlparse(n['id']).netloc == host)
        if had and lose > max(MIN_SITE_LOSS, MAX_SITE_DROP * had):
            refusals.append(f'{host}: {lose} of {had} addresses lost at once, more than {MAX_SITE_DROP:.0%} and more than {MIN_SITE_LOSS}')
    accepted = sorted(explained.items())
    return refusals, accepted


def write_decision(path, picked, refusals, accepted, intended):
    if path:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'picked': picked, 'refused': bool(refusals) and not intended, 'reasons': refusals,
                       'accepted': [{'id': u, 'why': w} for u, w in accepted], 'intended': intended}, f, indent=1)


def pick(out, crawl, committed, live, intended=False, report=None, decision=None):
    graphs = {name: load(path) for name, path in (('crawl', crawl), ('committed', committed), ('live', live))}
    for name, g in graphs.items():
        print(f'{name}: ' + (stats(g) if g else 'absent or unreadable'))
    rep = load_report(report) if report else None
    b = baseline(committed, live)
    if not b:
        if graphs['crawl']:
            shutil.copyfile(crawl, out)
            print('picked crawl (no baseline)')
            write_decision(decision, 'crawl', [], [], intended)
            return 'crawl'
        print('::error::no map graph at all: crawl, committed snapshot and live graph are all missing')
        write_decision(decision, None, ['no map graph at all'], [], False)
        return None
    base_name, base_path, base_graph = b
    c = graphs['crawl']
    shrink_ok = intended and graphs['live'] is not None
    if intended and not shrink_ok:
        print('::warning::rollback intended, but the live graph is unreadable: a refused crawl does not win')
    if not c:
        refusals, accepted = ['the crawl is missing or failed'], []
    else:
        refusals, accepted = judge(base_graph, c, rep)
    for u, why in accepted:
        print(f'accepted loss: {u} ({why})')
    if c and (not refusals or shrink_ok):
        shutil.copyfile(crawl, out)
        for r in refusals:
            print(f'::warning::map guard (rollback intended): {r}')
        print(f'picked crawl over {base_name}' + (' (rollback intended)' if refusals else ''))
        write_decision(decision, 'crawl', refusals, accepted, True if refusals else intended)
        return 'crawl'
    shutil.copyfile(base_path, out)
    for r in refusals[:20]:
        print(f'::error::map crawl refused: {r}')
    if len(refusals) > 20:
        print(f'::error::map crawl refused: {len(refusals) - 20} more reasons in the decision file')
    print(f'the {base_name} graph is deployed ({stats(base_graph)})')
    write_decision(decision, base_name, refusals, accepted, False)
    return base_name


def check(out, live, intended=False, report=None):
    o, l = load(out), load(live)
    problems = []
    if not o:
        problems.append(f'{out} is missing or unreadable')
    elif not l:
        problems.append('the live graph could not be read, so the deploy cannot show it keeps the map')
    else:
        print(f'deploying {stats(o)} | live {stats(l)}')
        refusals, _ = judge(l, o, load_report(report) if report else None, per_site=False)
        problems += refusals
        if o['generated'] < l['generated']:
            problems.append(f"generated goes back from {l['generated']} to {o['generated']}")
    for p in problems:
        print(('::warning::' if intended else '::error::') + 'map guard: ' + p
              + ('' if intended else '. If this is intended, run the workflow by hand from main with map_rollback_intended,'
                                       f' or put {MARKER} on a line of its own in the description of the next pull request (the squash commit message).'))
    return 0 if intended or not problems else 1


def verdict(decision):
    try:
        with open(decision, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError):
        print('::error::map guard: no decision file, so it is not known whether the crawl was taken')
        return 1
    lines = [f"Map: deployed the {d.get('picked')} graph."]
    lines += [f"- refused: {r}" for r in d.get('reasons', [])[:50]]
    lines += [f"- accepted loss: {a['id']} ({a['why']})" for a in d.get('accepted', [])[:50]]
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
    print('\n'.join(lines))
    if d.get('refused'):
        print('::error::map guard: the crawl was refused; the site is deployed with the previous map. The reasons are above.')
        return 1
    return 0


def main(argv):
    intended = '--intended' in argv
    opts, args, i = {}, [], 0
    argv = [a for a in argv if a != '--intended']
    while i < len(argv):
        if argv[i] in ('--report', '--decision') and i + 1 < len(argv):
            opts[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            args.append(argv[i])
            i += 1
    if len(args) == 4 and args[0] == 'base':
        return 0 if base(*args[1:]) else 1
    if len(args) == 5 and args[0] == 'pick':
        return 0 if pick(*args[1:], intended=intended, report=opts.get('report'), decision=opts.get('decision')) else 1
    if len(args) == 3 and args[0] == 'check':
        return check(*args[1:], intended=intended, report=opts.get('report'))
    if len(args) == 2 and args[0] == 'verdict':
        return verdict(args[1])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
