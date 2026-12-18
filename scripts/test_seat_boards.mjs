// Behavioural test for inside/seat-boards.js (ADR-0063): the switch of a seat board. Runs on node's own test runner over a
// minimal DOM shim; no dependencies.
//
//   node --test scripts/test_seat_boards.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { initSeatBoards } from '../inside/seat-boards.js';

class El {
  constructor(cls, attrs = {}) { this.cls = cls; this.attrs = new Map(Object.entries(attrs)); this.children = []; this.hidden = false; this.h = []; }
  add(...cs) { this.children.push(...cs); return this; }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  all() { return this.children.flatMap((c) => [c, ...c.all()]); }
  querySelectorAll(sel) { const want = sel.replace(/^\./, ''); return this.all().filter((e) => e.cls === want); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  addEventListener(type, fn) { if (type === 'click') this.h.push(fn); }
  click() { this.h.forEach((fn) => fn()); }
}

function board(def) {
  const real = new El('button', { 'data-view': 'real', 'aria-pressed': String(def === 'real') });
  const sample = new El('button', { 'data-view': 'sample', 'aria-pressed': String(def === 'sample') });
  const sw = new El('in-board-switch').add(real, sample);
  sw.hidden = true;
  const vReal = new El('in-board-view', { 'data-view': 'real' });
  const vSample = new El('in-board-view', { 'data-view': 'sample' });
  const b = new El('in-board', { 'data-default': def }).add(sw, vReal, vSample);
  return { root: new El('root').add(b), sw, real, sample, vReal, vSample };
}

test('the real view opens and the switch shows', () => {
  const t = board('real');
  initSeatBoards(t.root);
  assert.equal(t.sw.hidden, false);
  assert.equal(t.vReal.hidden, false);
  assert.equal(t.vSample.hidden, true);
  assert.equal(t.real.getAttribute('aria-pressed'), 'true');
});

test('a board whose default is the sample opens on the sample', () => {
  const t = board('sample');
  initSeatBoards(t.root);
  assert.equal(t.vSample.hidden, false);
  assert.equal(t.vReal.hidden, true);
  assert.equal(t.sample.getAttribute('aria-pressed'), 'true');
});

test('a press swaps the views and the pressed state', () => {
  const t = board('real');
  initSeatBoards(t.root);
  t.sample.click();
  assert.equal(t.vReal.hidden, true);
  assert.equal(t.vSample.hidden, false);
  assert.equal(t.sample.getAttribute('aria-pressed'), 'true');
  assert.equal(t.real.getAttribute('aria-pressed'), 'false');
  t.real.click();
  assert.equal(t.vReal.hidden, false);
});

test('an unknown default falls back to the real view', () => {
  const t = board('other');
  initSeatBoards(t.root);
  assert.equal(t.vReal.hidden, false);
});
