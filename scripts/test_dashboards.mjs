// Test for the frame URL of inside/dashboards.js (ADR-0035, ADR-0058): a Grafana frame asks for Grafana's dark theme on a
// page in the game theme (the Inside landing page) and for its light theme on any other page (mission control, in the
// intranet theme), so a frame matches the page around it.
//
//   node --test scripts/test_dashboards.mjs
//
// Runs the real file in a vm context with a stub document and window. No dependencies.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const SRC = readFileSync(new URL('../inside/dashboards.js', import.meta.url), 'utf8');

function frameUrl(theme) {
  const document = { documentElement: { getAttribute: k => (k === 'data-mb-theme' ? theme : null) } };
  const window = {};
  vm.runInNewContext(SRC, { window, document });
  return window.MB_DASH_URL(window.MB_DASHES[0]);
}

test('a page in the game theme gets the dark frame', () => {
  assert.match(frameUrl('game'), /[?&]theme=dark$/);
});

test('an intranet page gets the light frame', () => {
  assert.match(frameUrl('intranet'), /[?&]theme=light$/);
});

test('a page with no theme gets the light frame', () => {
  assert.match(frameUrl(null), /[?&]theme=light$/);
});

test('the rest of the URL is unchanged: the public dashboard, its range, and now', () => {
  assert.match(frameUrl('game'), /^https:\/\/[^/]+\/public-dashboards\/[0-9a-f]{32}\?from=now-2d&to=now&theme=dark$/);
});
