#!/usr/bin/env python3
"""Tests for scripts/map_guard.py on graphs written to a temporary folder. Stdlib only.

    python3 scripts/test_map_guard.py

Exits 1 when a case fails.
"""
import contextlib, io, json, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repository
sys.path.insert(0, str(Path(__file__).resolve().parent))
import map_guard  # noqa: E402

FAILED = []


def graph(d, name, generated, nodes, links=None):
    p = d / name
    p.write_text(json.dumps({'generated': generated, 'nodes': [{'id': i} for i in range(nodes)],
                             'links': [{} for _ in range(nodes if links is None else links)]}))
    return str(p)


def nodes(path):
    return len(json.loads(Path(path).read_text())['nodes'])


def case(name, got, want):
    if got != want:
        FAILED.append(f'{name}: got {got!r}, want {want!r}')


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*a, **k)


with tempfile.TemporaryDirectory() as t:
    d = Path(t)
    out = str(d / 'out.json')
    old = graph(d, 'committed.json', '2026-10-09T15:25Z', 555)
    live = graph(d, 'live.json', '2026-12-07T19:53Z', 658)
    missing = str(d / 'missing.json')
    bad = d / 'bad.json'
    bad.write_text('{"nodes": [')

    # The 2026-12-10 incident: the crawl timed out, so only the old committed snapshot and the live graph exist.
    case('timeout picks live', quiet(map_guard.pick, out, missing, old, live), 'live')
    case('timeout deploys live nodes', nodes(out), 658)
    case('check passes on live', quiet(map_guard.check, out, live), 0)

    # The old behaviour: the committed snapshot deployed over a newer live graph.
    Path(out).write_text(Path(old).read_text())
    case('rollback fails check', quiet(map_guard.check, out, live), 1)
    case('rollback intended passes', quiet(map_guard.check, out, live, intended=True), 0)

    full = graph(d, 'crawl_full.json', '2026-12-11T14:00Z', 670)
    case('full crawl wins', quiet(map_guard.pick, out, full, old, live), 'crawl')
    case('full crawl passes check', quiet(map_guard.check, out, live), 0)

    short = graph(d, 'crawl_short.json', '2026-12-11T14:00Z', 636)  # Substack 403: 22 posts lost
    case('short crawl loses to live', quiet(map_guard.pick, out, short, old, live), 'live')
    case('short crawl intended wins', quiet(map_guard.pick, out, short, old, live, intended=True), 'crawl')

    fewer_links = graph(d, 'crawl_links.json', '2026-12-11T14:00Z', 700, links=10)
    case('crawl with fewer links loses', quiet(map_guard.pick, out, fewer_links, old, live), 'live')

    # A drop of up to 5% with a newer date passes check; more than 5% fails.
    case('4% drop passes', quiet(map_guard.check, graph(d, 'a.json', '2026-12-11T14:00Z', 632), live), 0)
    case('6% drop fails', quiet(map_guard.check, graph(d, 'b.json', '2026-12-11T14:00Z', 618), live), 1)
    case('older date fails', quiet(map_guard.check, graph(d, 'c.json', '2026-12-01T00:00Z', 700), live), 1)

    # A committed snapshot newer than live (a refresh merged by pull request) becomes the baseline.
    newer = graph(d, 'committed_new.json', '2026-12-11T13:00Z', 680)
    case('newer committed baseline', quiet(map_guard.pick, out, missing, newer, live), 'committed')
    case('crawl must beat newer committed', quiet(map_guard.pick, out, full, newer, live), 'committed')

    # Unreadable inputs count as absent.
    case('bad live: committed baseline', quiet(map_guard.pick, out, str(bad), old, str(bad)), 'committed')
    case('bad live fails check', quiet(map_guard.check, out, str(bad)), 1)
    case('bad live intended passes', quiet(map_guard.check, out, str(bad), intended=True), 0)
    # base seeds the crawl output with the baseline, so crawl_map.py carries forward what it cannot fetch.
    seed = str(d / 'seed.json')
    case('base picks live', quiet(map_guard.base, seed, old, live), 'live')
    case('base copies live', nodes(seed), 658)
    case('base picks newer committed', quiet(map_guard.base, seed, newer, live), 'committed')
    case('base with nothing', quiet(map_guard.base, seed, missing, missing), None)
    case('cli base', quiet(map_guard.main, ['base', seed, old, live]), 0)
    # Outage: live unreadable, crawl short, rollback intended. The crawl must not win; the committed snapshot ships.
    case('outage intended keeps committed', quiet(map_guard.pick, out, short, newer, missing, intended=True), 'committed')
    case('outage intended check passes', quiet(map_guard.check, out, missing, intended=True), 0)
    # Edges: equal counts win, exactly 5% passes, a missing OUT fails, a future `generated` counts as unreadable.
    same = graph(d, 'crawl_same.json', '2026-12-11T14:00Z', 658)
    case('equal counts win', quiet(map_guard.pick, out, same, old, live), 'crawl')
    hundred = graph(d, 'live100.json', '2026-12-07T19:53Z', 100)
    case('exactly 5% passes', quiet(map_guard.check, graph(d, 'e.json', '2026-12-11T14:00Z', 95), hundred), 0)
    case('missing out fails', quiet(map_guard.check, missing, live), 1)
    future = graph(d, 'future.json', '2999-01-01T00:00Z', 900)
    case('future committed ignored', quiet(map_guard.base, seed, future, live), 'live')
    case('nothing at all', quiet(map_guard.pick, out, missing, missing, missing), None)
    case('cli usage', quiet(map_guard.main, ['pick']), 2)

for f in FAILED:
    print('FAIL', f)
print('map_guard:', 'failed' if FAILED else 'all cases pass')
sys.exit(1 if FAILED else 0)
