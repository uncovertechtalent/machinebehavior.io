// Test for inside/status/status.js: a site is judged by its last deploy in the deploy feed, never by a run's overall
// result or by a pull request run (scripts/deploy_feed.py writes last_deploy). A feed written before last_deploy
// existed still works, with pull request runs left out.
//
//   node --test scripts/test_status.mjs
//
// Runs the real file in a vm context with a stub document and fetch. No dependencies.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const SRC = readFileSync(new URL('../inside/status/status.js', import.meta.url), 'utf8');
const REPO = 'uncovertechtalent/machinebehavior.io';
const GATE = 'https://machinebehavior.io/conformity/latest.json';
const CFG = [{ id: 'deploy-job', gate: null, deploys: REPO, map: false, incident: false, site: false }];

function el() {
  return {
    className: '', textContent: '', children: [],
    querySelector() { return this; },
    insertBefore(n) { this.children.unshift(n); },
    get firstChild() { return this.children[0] || null; },
  };
}

async function run(feed, gate = { overall: 'pass', last_run: new Date().toISOString() }) {
  const els = { 'st-cfg': { textContent: JSON.stringify(CFG) }, 'deploy-job': el(), 'ov-text': el(), 'ov-light': el(), 'ov-asof': el() };
  const document = { getElementById: id => els[id] || null, createTextNode: t => ({ text: t }) };
  const files = { [GATE]: gate, '/inside/deploys.json': feed };
  const fetch = u => Promise.resolve(u in files && files[u] ? { ok: true, json: () => Promise.resolve(files[u]) } : { ok: false, status: 404 });
  vm.runInNewContext(SRC, { document, fetch, Date, Math, JSON, Promise });
  await new Promise(r => setTimeout(r, 20));
  const li = els['deploy-job'];
  return { state: li.textContent, why: li.children.map(c => c.text).join('') };
}

const ago = h => new Date(Date.now() - h * 3600e3).toISOString().replace(/\.\d+Z$/, 'Z');
const run_ = (n, event, conclusion) => ({ name: 'Conformity', status: 'completed', conclusion, event, run_number: n,
  run_started_at: ago(2), updated_at: ago(1) });

test('this build is live: operational', async () => {
  const r = await run({ generated: ago(0), repos: { [REPO]: [run_(9, 'pull_request', 'failure')] },
    last_deploy: { [REPO]: { run_number: 9, deploy: 'success', this_build: true, run_started_at: ago(1), deployed_at: ago(0) } } });
  assert.equal(r.state, 'Operational');
  assert.match(r.why, /this build is live, run 9/);
});

test('a red run whose deploy went out is operational', async () => {
  const r = await run({ generated: ago(0), repos: { [REPO]: [run_(8, 'push', 'failure')] },
    last_deploy: { [REPO]: { run_number: 8, deploy: 'success', this_build: false, run_started_at: ago(2), deployed_at: ago(1) } } });
  assert.equal(r.state, 'Operational');
  assert.match(r.why, /last deploy 60 min ago/);
});

test('a failed deploy is degraded, previous build live', async () => {
  const r = await run({ generated: ago(0), repos: { [REPO]: [] },
    last_deploy: { [REPO]: { run_number: 7, deploy: 'failure', this_build: false, run_started_at: ago(2), deployed_at: ago(1) } } });
  assert.equal(r.state, 'Degraded');
  assert.match(r.why, /last deploy failure .*previous build live/);
});

test('read, and no deploy from main: no record', async () => {
  const r = await run({ generated: ago(0), repos: { [REPO]: [] }, last_deploy: { [REPO]: null } });
  assert.equal(r.state, 'No record');
});

test('an older feed ignores a failed pull request run', async () => {
  const r = await run({ generated: ago(0), repos: { [REPO]: [run_(6, 'pull_request', 'failure'), run_(5, 'push', 'success')] } });
  assert.equal(r.state, 'Operational');
});

test('deploys not read for a repository: falls back to the run list', async () => {
  const r = await run({ generated: ago(0), repos: { [REPO]: [run_(4, 'push', 'success')] }, last_deploy: {} });
  assert.equal(r.state, 'Operational');
  assert.match(r.why, /last deploy/);
});

test('search stopped at the limit: no record, and says so', async () => {
  const r = await run({ generated: ago(0), repos: { [REPO]: [] }, last_deploy: { [REPO]: { deploy: null, searched: 3 } } });
  assert.equal(r.state, 'No record');
  assert.match(r.why, /no deploy in the last 3 runs on main/);
});

test('an older feed still judges a red run by its result', async () => {
  const r = await run({ generated: ago(0), repos: { [REPO]: [run_(3, 'push', 'failure')] } });
  assert.equal(r.state, 'Degraded');
});
