#!/usr/bin/env python3
"""Tests for scripts/map_guard.py on graphs and crawl reports written to a temporary folder. Stdlib only.

    python3 scripts/test_map_guard.py

Exits 1 when a case fails.
"""
import contextlib, io, json, os, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repository
sys.path.insert(0, str(Path(__file__).resolve().parent))
import map_guard  # noqa: E402

FAILED = []
MB, TY, UTT, SUB = 'https://machinebehavior.io', 'https://tychat.io', 'https://uncovertechtalent.com', 'https://coetzeestefan.substack.com'


def ids(site, n, prefix='p'):
    return [f'{site}/{prefix}{i}/' for i in range(n)]


def graph(d, name, generated, nodes, links=()):
    """nodes: addresses (a Substack post gets kind 'substack'); links: (source, target) pairs."""
    p = d / name
    p.write_text(json.dumps({'generated': generated,
                             'nodes': [{'id': u, 'kind': 'substack' if u.startswith(SUB) else 'page'} for u in nodes],
                             'links': [{'source': s, 'target': t, 'kind': 'body'} for s, t in links]}))
    return str(p)


def report(d, name, listed, gone=(), failed=(), sitemaps=None, sub_source='archive', sub_listed=()):
    p = d / name
    p.write_text(json.dumps({'generated': '2026-12-26T01:00Z',
                             'sitemaps': sitemaps or {'machinebehavior.io': True, 'tychat.io': True, 'uncovertechtalent.com': True},
                             'listed': list(listed), 'substack': {'source': sub_source, 'listed': list(sub_listed)},
                             'gone': list(gone), 'failed': list(failed)}))
    return str(p)


def node_ids(path):
    return {n['id'] for n in json.loads(Path(path).read_text())['nodes']}


def case(name, got, want):
    if got != want:
        FAILED.append(f'{name}: got {got!r}, want {want!r}')


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*a, **k)


def decided(path):
    return json.loads(Path(path).read_text())


with tempfile.TemporaryDirectory() as t:
    d = Path(t)
    out, dec = str(d / 'out.json'), str(d / 'decision.json')
    missing = str(d / 'missing.json')
    bad = d / 'bad.json'
    bad.write_text('{"nodes": [')

    # Three sites: 40 pages on machinebehavior.io, 20 on tychat.io, 20 on uncovertechtalent.com, plus 20 Substack posts
    # and one GitHub repository that a machinebehavior.io page links.
    mb, ty, utt, posts = ids(MB, 40), ids(TY, 20), ids(UTT, 20), [f'{SUB}/p/post-{i}' for i in range(20)]
    repo = 'https://github.com/uncovertechtalent/cto-powersuit/'
    everything = mb + ty + utt + posts + [repo]
    link = [(mb[0], repo)]
    old = graph(d, 'committed.json', '2026-10-09T15:25Z', everything[:60])
    live = graph(d, 'live.json', '2026-12-26T00:05Z', everything, link)
    all_listed = mb + ty + utt

    # Baseline: the newer of committed and live, as before (the 2026-12-10 incident: crawl timed out).
    case('timeout picks live', quiet(map_guard.pick, out, missing, old, live, decision=dec), 'live')
    case('timeout deploys live', node_ids(out), set(everything))
    case('timeout is a refusal', decided(dec)['refused'], True)
    case('timeout verdict fails', quiet(map_guard.verdict, dec), 1)

    # A crawl that only grows is taken, with or without losses explained.
    grown = graph(d, 'grown.json', '2026-12-26T01:00Z', everything + ids(MB, 3, 'new'), link)
    rep_grown = report(d, 'r_grown.json', all_listed + ids(MB, 3, 'new'), sub_listed=posts)
    case('growth wins', quiet(map_guard.pick, out, grown, old, live, report=rep_grown, decision=dec), 'crawl')
    case('growth verdict passes', quiet(map_guard.verdict, dec), 0)

    # 1. A removed page is accepted: gone from a sitemap that was read, or answering 404 or 410.
    removed = [u for u in everything if u not in (mb[5], ty[3])]
    crawl_removed = graph(d, 'removed.json', '2026-12-26T01:00Z', removed, link)
    rep_unlisted = report(d, 'r_unlisted.json', [u for u in all_listed if u != mb[5]], gone=[ty[3]], sub_listed=posts)
    case('removed pages are accepted', quiet(map_guard.pick, out, crawl_removed, old, live, report=rep_unlisted, decision=dec), 'crawl')
    case('removed pages are listed as accepted', sorted(a['id'] for a in decided(dec)['accepted']), sorted([mb[5], ty[3]]))
    case('removed pages pass check', quiet(map_guard.check, out, live, report=rep_unlisted), 0)
    case('removed pages verdict passes', quiet(map_guard.verdict, dec), 0)
    # A Substack post no longer in the archive is removed; a repository no page links to any more is removed.
    no_post = graph(d, 'no_post.json', '2026-12-26T01:00Z', [u for u in everything if u not in (posts[1], repo)])
    rep_no_post = report(d, 'r_no_post.json', all_listed, sub_listed=[p for p in posts if p != posts[1]])
    case('removed post and unlinked repo are accepted', quiet(map_guard.pick, out, no_post, old, live, report=rep_no_post), 'crawl')
    # The old guard threw this crawl away: one node and one link fewer.
    case('one fewer used to be refused, now taken', len(json.loads(Path(out).read_text())['nodes']), len(everything) - 2)

    # 2. An outage is refused, also when another site grew in the same crawl.
    # tychat.io's pages fail to load; machinebehavior.io grew by 30 pages, so the node count is higher than before.
    outage_nodes = [u for u in everything if not u.startswith(TY)] + ids(MB, 30, 'new')
    outage = graph(d, 'outage.json', '2026-12-26T01:00Z', outage_nodes, link)
    rep_outage = report(d, 'r_outage.json', mb + utt + ids(MB, 30, 'new'), failed=ty,
                        sitemaps={'machinebehavior.io': True, 'tychat.io': False, 'uncovertechtalent.com': True}, sub_listed=posts)
    case('outage has more nodes than live', len(outage_nodes) > len(everything), True)
    case('outage is refused', quiet(map_guard.pick, out, outage, old, live, report=rep_outage, decision=dec), 'live')
    case('outage keeps the live map', node_ids(out), set(everything))
    case('outage names the site', any('tychat.io' in r for r in decided(dec)['reasons']), True)
    case('outage verdict fails', quiet(map_guard.verdict, dec), 1)
    # The guard step after a refused crawl: the live map is deployed unchanged, so check passes, even with the sitemap down.
    case('check passes on the live map after an outage', quiet(map_guard.check, out, live, report=rep_outage), 0)
    # The same outage with the sitemap read but its pages failing: still refused, page by page.
    rep_failing = report(d, 'r_failing.json', all_listed + ids(MB, 30, 'new'), failed=ty, sub_listed=posts)
    case('failing pages are refused', quiet(map_guard.pick, out, outage, old, live, report=rep_failing), 'live')
    # A site that loses more than 10% and more than two pages at once is refused even when each loss looks explained (a short sitemap).
    short_sitemap = [u for u in all_listed if u not in ty[:5]]
    lost_five = graph(d, 'lost5.json', '2026-12-26T01:00Z', [u for u in everything if u not in ty[:5]], link)
    rep_short = report(d, 'r_short.json', short_sitemap, sub_listed=posts)
    case('a site losing 25% is refused', quiet(map_guard.pick, out, lost_five, old, live, report=rep_short, decision=dec), 'live')
    case('the 10% rule names the site', any(r.startswith('tychat.io:') and '5 of 20' in r for r in decided(dec)['reasons']), True)
    case('intended takes it', quiet(map_guard.pick, out, lost_five, old, live, intended=True, report=rep_short, decision=dec), 'crawl')
    case('intended verdict passes', quiet(map_guard.verdict, dec), 0)
    # A small site (tychat.io has seven pages on the live map): one or two explained losses are taken, three refused.
    small_ty = ids(TY, 7)
    small_all = mb + small_ty + utt + posts
    small_live = graph(d, 'small_live.json', '2026-12-26T00:05Z', small_all)
    one_gone = graph(d, 'small_one.json', '2026-12-26T01:00Z', [u for u in small_all if u != small_ty[2]])
    rep_one = report(d, 'r_small_one.json', [u for u in mb + small_ty + utt if u != small_ty[2]], gone=[small_ty[2]], sub_listed=posts)
    case('a 7-page site losing one removed page is taken', quiet(map_guard.pick, out, one_gone, old, small_live, report=rep_one), 'crawl')
    three_gone = graph(d, 'small_three.json', '2026-12-26T01:00Z', [u for u in small_all if u not in small_ty[:3]])
    rep_three = report(d, 'r_small_three.json', [u for u in mb + small_ty + utt if u not in small_ty[:3]], gone=small_ty[:3], sub_listed=posts)
    case('a 7-page site losing three removed pages is refused', quiet(map_guard.pick, out, three_gone, old, small_live, report=rep_three, decision=dec), 'live')
    case('... and the reason names the floor', any('3 of 7' in r and 'more than 2' in r for r in decided(dec)['reasons']), True)
    # A page that failed to load and has no link in disappears from the crawl: refused, not accepted.
    vanished = graph(d, 'vanished.json', '2026-12-26T01:00Z', [u for u in everything if u != utt[7]], link)
    rep_vanished = report(d, 'r_vanished.json', [u for u in all_listed if u != utt[7]], failed=[utt[7]], sub_listed=posts)
    case('a failed page that vanished is refused', quiet(map_guard.pick, out, vanished, old, live, report=rep_vanished), 'live')
    # A repository whose only linking page failed to load is not removed.
    no_repo = graph(d, 'no_repo.json', '2026-12-26T01:00Z', [u for u in everything if u != repo])
    rep_no_repo = report(d, 'r_no_repo.json', all_listed, failed=[mb[0]], sub_listed=posts)
    case('a target of a failed page is refused', quiet(map_guard.pick, out, no_repo, old, live, report=rep_no_repo), 'live')

    # 3. A failed sitemap: the crawl is refused (its pages are not carried forward), even with nothing lost.
    rep_nositemap = report(d, 'r_nositemap.json', mb + ty, sitemaps={'machinebehavior.io': True, 'tychat.io': True, 'uncovertechtalent.com': False},
                           sub_listed=posts)
    case('failed sitemap is refused', quiet(map_guard.pick, out, grown, old, live, report=rep_nositemap, decision=dec), 'live')
    case('failed sitemap is named', any('uncovertechtalent.com: the sitemap could not be read' in r for r in decided(dec)['reasons']), True)
    case('check passes on the live map after a failed sitemap', quiet(map_guard.check, out, live, report=rep_nositemap), 0)
    # The hosts and the archive limit come from the report: a site the report names is a site, whatever the defaults.
    new_site = 'https://example.org'
    with_new = graph(d, 'with_new.json', '2026-12-25T00:00Z', everything + [f'{new_site}/a/'], link)
    rep_new_site = report(d, 'r_new_site.json', all_listed + [f'{new_site}/a/'], sub_listed=posts,
                          sitemaps={'machinebehavior.io': True, 'tychat.io': True, 'uncovertechtalent.com': True, 'example.org': False})
    case('a site named in the report counts as a site', quiet(map_guard.pick, out, grown, with_new, missing, report=rep_new_site), 'committed')
    # A post missing from the feed is not removed: the feed holds the newest posts only. Nor from a full archive listing.
    rep_feed = report(d, 'r_feed.json', all_listed, sub_source='feed', sub_listed=[p for p in posts if p != posts[1]])
    case('a post missing from the feed is refused', quiet(map_guard.pick, out, no_post, old, live, report=rep_feed), 'live')
    full = [f'{SUB}/p/other-{i}' for i in range(50)]
    rep_full = report(d, 'r_full.json', all_listed, sub_listed=full)
    case('a post missing from a full archive listing is refused', quiet(map_guard.pick, out, no_post, old, live, report=rep_full), 'live')
    # A Substack listing that failed: posts lost are refused.
    rep_nosub = report(d, 'r_nosub.json', all_listed, sub_source='previous')
    case('lost posts without a listing are refused', quiet(map_guard.pick, out, no_post, old, live, report=rep_nosub), 'live')

    # 4. A crawl without a report that loses anything is refused; without losses it is taken.
    case('no report, a loss: refused', quiet(map_guard.pick, out, crawl_removed, old, live, decision=dec), 'live')
    case('no report, no loss: taken', quiet(map_guard.pick, out, grown, old, live), 'crawl')
    case('missing decision fails verdict', quiet(map_guard.verdict, missing), 1)
    case('verdict writes the job summary', (lambda s: (os.environ.__setitem__('GITHUB_STEP_SUMMARY', s), quiet(map_guard.pick, out, outage, old, live, report=rep_outage, decision=dec),
                                                       quiet(map_guard.verdict, dec), 'refused' in Path(s).read_text())[-1])(str(d / 'summary.md')), True)
    os.environ.pop('GITHUB_STEP_SUMMARY', None)

    # check: the deployed graph against live, by address, and by date.
    Path(out).write_text(Path(old).read_text())
    case('rollback to the old snapshot fails check', quiet(map_guard.check, out, live, report=rep_grown), 1)
    case('rollback intended passes check', quiet(map_guard.check, out, live, intended=True, report=rep_grown), 0)
    case('older date fails check', quiet(map_guard.check, graph(d, 'older.json', '2026-12-01T00:00Z', everything, link), live), 1)
    case('missing out fails check', quiet(map_guard.check, missing, live), 1)
    case('bad live fails check', quiet(map_guard.check, out, str(bad)), 1)
    case('bad live intended passes check', quiet(map_guard.check, out, str(bad), intended=True), 0)

    # Baseline rules, unchanged: a newer committed snapshot is the baseline; unreadable inputs count as absent.
    newer = graph(d, 'committed_new.json', '2026-12-26T13:00Z', everything + ids(UTT, 2, 'new'), link)
    case('newer committed baseline', quiet(map_guard.pick, out, missing, newer, live), 'committed')
    rep_newer = report(d, 'r_newer.json', all_listed + ids(MB, 3, 'new') + ids(UTT, 2, 'new'), sub_listed=posts)
    case('crawl must explain losses against newer committed', quiet(map_guard.pick, out, grown, newer, live, report=rep_newer), 'committed')
    case('losses the sitemap explains win over newer committed', quiet(map_guard.pick, out, grown, newer, live, report=rep_grown), 'crawl')
    case('bad live: committed baseline', quiet(map_guard.pick, out, str(bad), old, str(bad)), 'committed')
    # Outage with the live graph unreadable and rollback intended: the committed snapshot ships, not the crawl.
    case('outage intended keeps committed', quiet(map_guard.pick, out, outage, newer, missing, intended=True, report=rep_outage), 'committed')
    seed = str(d / 'seed.json')
    case('base picks live', quiet(map_guard.base, seed, old, live), 'live')
    case('base copies live', node_ids(seed), set(everything))
    case('base picks newer committed', quiet(map_guard.base, seed, newer, live), 'committed')
    case('base with nothing', quiet(map_guard.base, seed, missing, missing), None)
    future = graph(d, 'future.json', '2999-01-01T00:00Z', everything)
    case('future committed ignored', quiet(map_guard.base, seed, future, live), 'live')
    case('nothing at all', quiet(map_guard.pick, out, missing, missing, missing), None)
    case('cli base', quiet(map_guard.main, ['base', seed, old, live]), 0)
    case('cli pick with report and decision', quiet(map_guard.main, ['pick', out, crawl_removed, old, live, '--report', rep_unlisted, '--decision', dec]), 0)
    case('cli verdict', quiet(map_guard.main, ['verdict', dec]), 0)
    case('cli usage', quiet(map_guard.main, ['pick']), 2)

for f in FAILED:
    print('FAIL', f)
print('map_guard:', 'failed' if FAILED else 'all cases pass')
sys.exit(1 if FAILED else 0)
