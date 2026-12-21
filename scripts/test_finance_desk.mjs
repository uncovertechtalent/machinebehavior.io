// The sums of the finance desk (ADR-0061): inside/finance/desk.js without a page. Run: node --test scripts/test_finance_desk.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { compute, flows, margin, monthly, points } from '../inside/finance/desk.js';

const sample = JSON.parse(readFileSync(new URL('../inside/finance/sample.json', import.meta.url)));
const d = s => Date.parse(s + 'T00:00:00Z');
const doc = more => ({ as_of: '2026-12-16', entries: [], monthly: [], whatif: [], ...more });

test('the first of each month, after the start and up to the end', () => {
  assert.deepEqual(monthly(d('2026-12-01'), d('2027-02-01')), [d('2027-01-01'), d('2027-02-01')]);
  assert.deepEqual(monthly(d('2027-01-30'), d('2027-03-31'), 31), [d('2027-01-31'), d('2027-02-28'), d('2027-03-31')]);
});

test('the sample: 45 days, monthly cost, and weeks of cash', () => {
  const c = compute(sample, sample.cash.balance);
  assert.equal(c.need, 9000 + 7500 + 2 * 38000 + 10000);  // two paydays, one first of the month
  assert.equal(c.out, 48000);
  assert.equal(c.in, 31000);
  assert.equal(c.weeks, 40);  // the late invoice is not counted
  for (const key of ['down', 'lost', 'hire']) assert.ok(compute(sample, 210000, new Set([key])).weeks < 40, key);
});

test('no balance gives no number of weeks, and the line starts at zero', () => {
  assert.equal(compute(sample, null).weeks, null);
  assert.equal(points(sample, null, new Set())[0].v, 0);
});

test('cash that never runs out, and cash that is gone already', () => {
  assert.equal(compute(doc(), 0).weeks, Infinity);
  assert.equal(compute(doc(), -1).weeks, 0);
});

test('money in and out on one day is one point, and a day that ends above zero is not the end', () => {
  const x = doc({ entries: [{ date: '2026-12-20', eur: -100, who: 'a' }, { date: '2026-12-20', eur: 100, who: 'b' }] });
  assert.equal(points(x, 10, new Set()).length, 2);
  assert.equal(compute(x, 10).weeks, Infinity);
});

test('an overdue payment still counts, on the next day', () => {
  const x = doc({ entries: [{ date: '2026-11-01', eur: -100, who: 'a' }, { date: '2026-12-16', eur: -5, who: 'b' }] });
  assert.equal(compute(x, 50).need, 105);
  assert.equal(compute(x, 50).weeks, 0);
  assert.equal(points(x, 200, new Set()).at(-1).v, 95);
});

test('money owed that is late or on hold does not count, a bill in the same state does', () => {
  const x = doc({ entries: [{ date: '2026-12-20', eur: 500, state: 'late' }, { date: '2026-12-20', eur: 70, state: 'due' }, { date: '2026-12-21', eur: -100, state: 'hold' }] });
  assert.deepEqual(flows(x, 30).map(f => f.eur), [70, -100]);
});

test('what an engagement leaves', () => {
  assert.deepEqual(margin({ price: 1000, rate: 100 }, 4), { cost: 400, left: 600, share: 60 });
  assert.equal(margin({ price: 1000, rate: 100 }, 12).left, -200);
});

test('a monthly line that has ended is not a cost of today', () => {
  const x = doc({ monthly: [{ eur: -10, who: 'a', until: '2026-12-01' }, { eur: -3, who: 'b' }] });
  assert.equal(compute(x, null).out, 3);
});

test('a ticked case moves the cash needed', () => {
  const x = doc({ whatif: [{ key: 'fine', label: 'f', once: [{ date: '2027-01-05', eur: -7 }] }] });
  assert.equal(compute(x, null).need, 0);
  assert.equal(compute(x, null, new Set(['fine'])).need, 7);
});

test('a monthly line may name its day', () => {
  const x = doc({ monthly: [{ eur: -10, who: 'a', day: 25 }, { eur: -1, who: 'b' }] });
  assert.equal(compute(x, null).need, 21);
});

test('a monthly line stops at its last date', () => {
  const x = doc({ monthly: [{ eur: -10, who: 'a', until: '2027-02-01' }] });
  assert.equal(flows(x, 365).length, 2);
});

test('the cases: less income, a lost month, a payment once, and a new monthly cost', () => {
  const x = doc({
    monthly: [{ eur: 100, who: 'in' }, { eur: -50, who: 'out' }],
    whatif: [{ key: 'less', receipts: 0.8 }, { key: 'lost', lost: '2027-01' }, { key: 'once', label: 'o', once: [{ date: '2027-01-05', eur: -7 }] }, { key: 'more', label: 'm', monthly: { from: '2027-01-10', eur: -3 } }],
  });
  const sum = (...on) => flows(x, 60, new Set(on)).reduce((s, f) => s + f.eur, 0);
  assert.equal(sum(), 100);                  // two months of 100 in and 50 out
  assert.equal(Math.round(sum('less')), 60); // only the income shrinks
  assert.equal(sum('lost'), 0);
  assert.equal(sum('once'), 93);
  assert.equal(sum('more'), 94);             // 10 January and 10 February
});
