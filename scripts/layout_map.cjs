// Write the layout of the map into map/graph.json, so that https://machinebehavior.io/map/ draws its first picture at once.
// It adds x and y to every node, computed with the force settings of the page (makeSim() in map/index.html): navigation
// links left out, copies of one piece pulled to their canonical copy (same_as). Every other field stays as it is. Without x and y the
// page computes the same layout itself before its first picture.
//
//   node scripts/layout_map.cjs <graph.json> [<output file>]
//
// Without <output file> it writes the input file again, through a temporary file, so a failed run leaves the input as
// it was. d3 comes from vendor/d3-7.9.0.min.js. Same input, same output. It prints counts only. The deploy job runs it
// on the picked graph after scripts/map_guard.py.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const d3 = require(path.join(__dirname, '..', 'vendor', 'd3-7.9.0.min.js'));

const [graphPath, outPath = graphPath] = process.argv.slice(2);
if (!graphPath) { console.error('usage: node scripts/layout_map.cjs <graph.json> [<output file>]'); process.exit(2); }
const g = JSON.parse(fs.readFileSync(graphPath, 'utf8'));
if (!Array.isArray(g.nodes) || !Array.isArray(g.links)) { console.error('not a map graph: ' + graphPath); process.exit(1); }

const ns = g.nodes.map(n => ({ id: n.id, deg: 0, r: 2.5 }));
const byId = new Map(ns.map(n => [n.id, n]));
const ls = [];
for (const l of g.links) { const a = byId.get(l.source), b = byId.get(l.target); if (a && b && a !== b && l.kind !== 'nav') ls.push({ source: a, target: b, kind: l.kind }); }
g.nodes.forEach((n, i) => { const first = byId.get(n.same_as); if (first && first !== ns[i]) ls.push({ source: ns[i], target: first, kind: 'same' }); });
for (const l of ls) if (l.kind === 'body') { l.source.deg++; l.target.deg++; }
for (const n of ns) n.r = 2.5 + Math.sqrt(n.deg) * 1.6;

// the forces of makeSim() in map/index.html, and its first run: alpha 0.6, 280 ticks. Keep the two in step.
const sim = d3.forceSimulation(ns)
  .force('charge', d3.forceManyBody().strength(n => -70 - n.r * 14).distanceMax(700))
  .force('link', d3.forceLink(ls).distance(l => l.kind === 'same' ? 22 : 34 + 9 * Math.sqrt((l.source.deg || 1) + (l.target.deg || 1)))
    .strength(l => l.kind === 'same' ? 0.5 : 0.18))
  .force('x', d3.forceX(0).strength(n => n.deg ? 0.025 : 0.06))
  .force('y', d3.forceY(0).strength(n => n.deg ? 0.03 : 0.06))
  .force('collide', d3.forceCollide(n => n.r + 4))
  .stop();
const t0 = Date.now();
sim.alpha(0.6);
for (let i = 0; i < 280; i++) sim.tick();
g.nodes.forEach((n, i) => { n.x = +ns[i].x.toFixed(1); n.y = +ns[i].y.toFixed(1); });
if (g.nodes.some(n => !Number.isFinite(n.x) || !Number.isFinite(n.y))) { console.error('a node has no position; nothing written'); process.exit(1); }

const bytesBefore = fs.statSync(graphPath).size;
const tmp = outPath + '.tmp-' + process.pid;
fs.writeFileSync(tmp, JSON.stringify(g, null, 1));
fs.renameSync(tmp, outPath);
const xs = g.nodes.map(n => n.x), ys = g.nodes.map(n => n.y);
console.log(JSON.stringify({ nodes: g.nodes.length, linksInLayout: ls.length, ms: Date.now() - t0,
  box: g.nodes.length ? [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)].map(Math.round) : [],
  bytes: [bytesBefore, fs.statSync(outPath).size] }));
