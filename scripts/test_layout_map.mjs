// Tests for scripts/layout_map.cjs: the layout the deploy job writes into map/graph.json. No network.
//   node --test scripts/test_layout_map.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT = join(dirname(fileURLToPath(import.meta.url)), 'layout_map.cjs');
const MB = 'https://machinebehavior.io';
const graph = {
  generated: '2026-12-25T22:31Z',
  nodes: [
    { id: `${MB}/`, title: 'Home', kind: 'page', site: 'mb' },
    { id: `${MB}/a/`, title: 'Write for the codec', kind: 'page', site: 'mb', date: '2026-09-21' },
    { id: 'https://coetzeestefan.substack.com/p/write-for-the-codec/', title: 'Write for the codec', kind: 'substack', site: 'substack', same_as: `${MB}/a/` },
    { id: 'https://github.com/ggml-org/llama.cpp/', title: 'ggml-org/llama.cpp', kind: 'github', site: 'github', cited: true },
    { id: `${MB}/lone/`, title: 'No links', kind: 'page', site: 'mb' },
  ],
  links: [
    { source: `${MB}/a/`, target: 'https://github.com/ggml-org/llama.cpp/', kind: 'body' },
    { source: `${MB}/a/`, target: `${MB}/`, kind: 'nav' },
    { source: `${MB}/a/`, target: `${MB}/missing/`, kind: 'body' },
  ],
};

function run(input, out) {
  const dir = mkdtempSync(join(tmpdir(), 'layout-map-'));
  const file = join(dir, 'graph.json');
  writeFileSync(file, typeof input === 'string' ? input : JSON.stringify(input));
  const args = out ? [SCRIPT, file, join(dir, out)] : [SCRIPT, file];
  const r = spawnSync(process.execPath, args, { encoding: 'utf8' });
  return { r, file, dir, read: p => readFileSync(p || file, 'utf8') };
}

test('every node gets a finite x and y', () => {
  const { r, read } = run(graph);
  assert.equal(r.status, 0, r.stderr);
  for (const n of JSON.parse(read()).nodes) {
    assert.ok(Number.isFinite(n.x) && Number.isFinite(n.y), n.id);
  }
});

test('every other field and every link stays as it was', () => {
  const { read } = run(graph);
  const g = JSON.parse(read());
  assert.equal(g.generated, graph.generated);
  assert.deepEqual(g.links, graph.links);
  assert.deepEqual(g.nodes.map(({ x, y, ...rest }) => rest), graph.nodes);
});

test('the same input gives the same output', () => {
  assert.equal(run(graph).read(), run(graph).read());
});

test('a copy sits closer to its canonical copy than an unlinked node does', () => {
  const { read } = run(graph);
  const at = Object.fromEntries(JSON.parse(read()).nodes.map(n => [n.id, n]));
  const d = (a, b) => Math.hypot(at[a].x - at[b].x, at[a].y - at[b].y);
  assert.ok(d('https://coetzeestefan.substack.com/p/write-for-the-codec/', `${MB}/a/`) < d(`${MB}/lone/`, `${MB}/a/`));
});

test('with an output file the input stays untouched', () => {
  const { r, read, dir } = run(graph, 'out.json');
  assert.equal(r.status, 0, r.stderr);
  assert.equal(read(), JSON.stringify(graph));
  assert.ok(JSON.parse(read(join(dir, 'out.json'))).nodes.every(n => 'x' in n));
});

test('a file that is no map graph is refused and left as it was', () => {
  const { r, read } = run('{"nodes": 3}');
  assert.notEqual(r.status, 0);
  assert.equal(read(), '{"nodes": 3}');
});

test('it prints counts only, no titles', () => {
  const out = execFileSync(process.execPath, [SCRIPT, run(graph).file], { encoding: 'utf8' });
  assert.ok(!out.includes('codec') && !out.includes('machinebehavior.io'), out);
});

// The page (map/index.html, makeSim) and this script define the same forces, so the deployed x and y match what the
// page would compute. The page also places navigation links, which this script leaves out: those two clauses are the
// only difference allowed. A change to one copy without the other fails here.
test('the page and the script define the same forces', () => {
  const chain = src => {
    const from = src.indexOf('d3.forceSimulation(ns)'), to = src.indexOf('.stop()', from);
    assert.ok(from >= 0 && to > from, 'no force chain found');
    return src.slice(from, to).replace(/\s+/g, '');
  };
  const page = chain(readFileSync(join(dirname(SCRIPT), '..', 'map', 'index.html'), 'utf8'))
    .replace("l.kind==='nav'?120:", '').replace("l.kind==='nav'?0.02:", '');
  assert.equal(page, chain(readFileSync(SCRIPT, 'utf8')));
});

// The deployed x and y depend on the degree and radius of each node and on the first run too, not only on the forces.
test('the page and the script count degree, size circles and run the first layout the same way', () => {
  const pageSrc = readFileSync(join(dirname(SCRIPT), '..', 'map', 'index.html'), 'utf8'), script = readFileSync(SCRIPT, 'utf8');
  const deg = "if (l.kind === 'body') { l.source.deg++; l.target.deg++; }";
  assert.ok(pageSrc.includes(deg) && script.includes(deg), 'degree counts body links in both');
  const radius = s => (s.match(/n\.r = ([^;]+);/) || [])[1];
  assert.equal(radius(pageSrc), radius(script));
  const pageFirst = pageSrc.match(/arrange\(([\d.]+), (\d+), \(ns, to\) => \{[^\n]*begin\(\)/);
  const scriptAlpha = script.match(/sim\.alpha\(([\d.]+)\)/), scriptTicks = script.match(/i < (\d+); i\+\+\) sim\.tick\(\)/);
  assert.ok(pageFirst && scriptAlpha && scriptTicks, 'first run found in both');
  assert.deepEqual([pageFirst[1], pageFirst[2]], [scriptAlpha[1], scriptTicks[1]]);
});
