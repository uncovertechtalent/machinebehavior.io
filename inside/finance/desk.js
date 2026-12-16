// The finance desk (ADR-0061): what cash is needed and when, what each month costs, and how long the cash lasts, from
// one figures file. The public page shows a sample company (inside/finance/sample.json); a company that uses the desk
// keeps its own file out of any public repository and builds its page with scripts/build_finance.py --page.
// compute() is free of the page, so scripts/test_finance_desk.mjs can check the sums (node --test). Every text from the
// file is set as text, never as HTML. No dependencies, no request except the figures file.
const DAY = 864e5;
export const WEEKS = 26;        // the line on the page
export const NEAR_DAYS = 45;    // "what cash do we need" looks this far ahead
const UNSURE = ['late', 'hold'];
const MAX_WEEKS = 156;          // a cash life beyond three years is not worth a number

const at = s => Date.parse(s + 'T00:00:00Z');
const iso = t => new Date(t).toISOString().slice(0, 10);

/** Every date with this day of the month after `from`, up to and including `to`; a short month takes its last day. */
export function monthly(from, to, dom = 1) {
  const out = [], d = new Date(from);
  for (let y = d.getUTCFullYear(), m = d.getUTCMonth(); ; m === 11 ? (m = 0, y++) : m++) {
    const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate(), t = Date.UTC(y, m, Math.min(dom, last));
    if (t > to) return out;
    if (t > from) out.push(t);
  }
}

/** All money in and out after the file's date, for so many days, with the chosen cases applied, in date order. A dated
 *  payment whose day has passed is still listed because it is not settled, so it counts on the next day. Money owed to
 *  the company that is late or on hold does not count until it arrives. */
export function flows(doc, days, on = new Set()) {
  const a = at(doc.as_of), z = a + days * DAY, cases = doc.whatif.filter(w => on.has(w.key)), out = [];
  const share = cases.reduce((p, w) => p * (w.receipts ?? 1), 1), lost = cases.map(w => w.lost).filter(Boolean);
  for (const e of doc.entries) if (e.eur < 0 || !UNSURE.includes(e.state)) out.push({ t: Math.max(at(e.date), a + DAY), eur: e.eur, who: e.who });
  const repeat = (m, who, from, dom) => {
    for (const t of monthly(from, Math.min(z, m.until ? at(m.until) : z), dom)) {
      const receipt = m.eur > 0;
      if (receipt && lost.includes(iso(t).slice(0, 7))) continue;
      out.push({ t, eur: m.eur * (receipt ? share : 1), who });
    }
  };
  for (const m of doc.monthly) repeat(m, m.who, a, m.day || 1);
  for (const w of cases) {
    for (const o of w.once || []) out.push({ t: at(o.date), eur: o.eur, who: w.label });
    if (w.monthly) repeat(w.monthly, w.label, at(w.monthly.from) - DAY, new Date(at(w.monthly.from)).getUTCDate());
  }
  return out.filter(f => f.t > a && f.t <= z).sort((p, q) => p.t - q.t);
}

/** The three answers. cash is the balance on the file's date, or null when nobody has entered one. */
export function compute(doc, cash, on = new Set()) {
  const need = flows(doc, NEAR_DAYS, on).reduce((s, f) => s - Math.min(0, f.eur), 0);
  const running = doc.monthly.filter(m => !m.until || at(m.until) > at(doc.as_of));
  const out = running.reduce((s, m) => s - Math.min(0, m.eur), 0), in_ = running.reduce((s, m) => s + Math.max(0, m.eur), 0);
  let weeks = null;
  if (cash != null) {
    let left = cash; weeks = left < 0 ? 0 : Infinity;
    const list = flows(doc, MAX_WEEKS * 7, on);
    for (let i = 0; i < list.length && weeks === Infinity; i++) {
      left += list[i].eur;
      if (list[i + 1]?.t !== list[i].t && left < 0) weeks = Math.floor((list[i].t - at(doc.as_of)) / (7 * DAY));
    }
  }
  return { need, by: at(doc.as_of) + NEAR_DAYS * DAY, out, in: in_, weeks };
}

/** What an engagement leaves when a partner works so many days on it. */
export function margin(g, days) {
  const cost = days * g.rate;
  return { cost, left: g.price - cost, share: Math.round((g.price - cost) / g.price * 100) };
}

/** The line: one point per day on which money moves, from the balance, or from zero when there is none. */
export function points(doc, cash, on) {
  const pts = [{ t: at(doc.as_of), v: cash ?? 0, moves: [] }];
  for (const f of flows(doc, WEEKS * 7, on)) {
    const last = pts.at(-1);
    if (last.t === f.t) { last.v += f.eur; last.moves.push(f); } else pts.push({ t: f.t, v: last.v + f.eur, moves: [f] });
  }
  return pts;
}

const STATE = { hold: ['on hold', 'is-bad'], late: ['late', 'is-bad'], open: ['open', 'is-warn'], due: ['due', 'is-info'] };
const money = (n, sign) => { const r = Math.round(n); return (r < 0 ? '−' : sign && r > 0 ? '+' : '') + 'EUR ' + Math.abs(r).toLocaleString('en-GB'); };
const day = (t, o = { day: 'numeric', month: 'short', year: 'numeric' }) => new Date(t).toLocaleDateString('en-GB', { ...o, timeZone: 'UTC' });

function make(ns) {
  return (tag, attrs = {}, ...kids) => {
    const e = ns ? document.createElementNS(ns, tag) : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
      else if (v != null) e.setAttribute(k, v);
    }
    e.append(...kids.flat().filter(x => x != null && x !== false));
    return e;
  };
}
const h = make(null), s = make('http://www.w3.org/2000/svg');
let count = 0;

function table(caption, heads, rows) {
  const cls = i => (heads[i].n ? 'n' : null), name = x => x.n || x;
  return h('div', { class: 'mb-tablewrap', tabindex: 0, role: 'region', 'aria-label': caption }, h('table', { class: 'mb-table' },
    h('thead', {}, h('tr', {}, heads.map((x, i) => h('th', { scope: 'col', class: cls(i) }, name(x))))),
    h('tbody', {}, rows.map(r => h('tr', {}, r.map((c, i) => h('td', { class: cls(i) }, c)))))));
}
const two = (a, b) => [h('b', {}, a), h('small', {}, b)];
const pill = k => h('span', { class: 'mb-pill ' + STATE[k][1] }, STATE[k][0]);
const about = x => (x.estimate ? ' (estimate)' : '');

function drawLine(box, doc, cash, on) {
  const pts = points(doc, cash, on), a = at(doc.as_of), z = a + WEEKS * 7 * DAY;
  const W = Math.max(280, box.clientWidth || 900), H = 260, L = 74, R = 14, T = 12, B = 28;
  const vs = pts.map(p => p.v), raw = (Math.max(0, ...vs) - Math.min(0, ...vs) || 1) / 4, ten = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(k => k * ten).find(k => k >= raw);
  const lo = Math.floor(Math.min(0, ...vs) / step), hi = Math.max(lo + 1, Math.ceil(Math.max(0, ...vs) / step));
  const X = t => L + (t - a) / (z - a) * (W - L - R), Y = v => T + (hi - v / step) / (hi - lo) * (H - T - B);
  const what = cash == null ? 'Money in and out, added up' : 'Cash in the bank';
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${what}, for ${WEEKS} weeks. The table below holds the same figures.` });
  for (let i = lo; i <= hi; i++) {
    svg.append(s('line', { x1: L, x2: W - R, y1: Y(i * step), y2: Y(i * step), class: i ? 'fd-grid' : 'fd-zero' }),
      s('text', { x: L - 8, y: Y(i * step) + 4, 'text-anchor': 'end' }, (i < 0 ? '−' : '') + Math.abs(i * step).toLocaleString('en-GB')));
  }
  const months = monthly(a, z);
  months.forEach((t, i) => { if (W > 520 || i % 2 === 0) svg.append(s('text', { x: X(t), y: H - 8, 'text-anchor': 'middle' }, day(t, { month: 'short' }))); });
  svg.append(s('path', { class: 'fd-line', d: `M${X(a)},${Y(pts[0].v)}` + pts.slice(1).map(p => `H${X(p.t)}V${Y(p.v)}`).join('') + `H${X(z)}` }));
  const rule = s('line', { y1: T, y2: H - B, class: 'fd-zero', visibility: 'hidden' }), dot = s('circle', { r: 5, class: 'fd-dot', visibility: 'hidden' });
  const tip = h('div', { class: 'fd-tip', hidden: '' });
  svg.append(rule, dot);
  const show = e => {
    const r = svg.getBoundingClientRect(), t = a + ((e.clientX - r.left) * W / r.width - L) / (W - L - R) * (z - a);
    const p = pts.filter(q => q.t <= t).at(-1) || pts[0];
    for (const [n, v] of [['x1', X(p.t)], ['x2', X(p.t)], ['visibility', 'visible']]) rule.setAttribute(n, v);
    for (const [n, v] of [['cx', X(p.t)], ['cy', Y(p.v)], ['visibility', 'visible']]) dot.setAttribute(n, v);
    tip.replaceChildren(h('b', {}, day(p.t)), h('div', {}, (cash == null ? 'Added up: ' : 'In the bank: ') + money(p.v)), ...p.moves.map(f => h('div', {}, `${money(f.eur, true)} ${f.who}`)));
    tip.hidden = false;
    tip.style.left = Math.max(0, Math.min(X(p.t) / W * r.width + 12, r.width - tip.offsetWidth)) + 'px';
  };
  const hide = () => { tip.hidden = true; rule.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); };
  svg.addEventListener('pointermove', show); svg.addEventListener('pointerdown', show); svg.addEventListener('pointerleave', hide);
  box.replaceChildren(svg, tip);
  return months.map(t => [day(t), money(pts.filter(p => p.t <= t).at(-1).v)]);
}

/** Draws the desk into root from a figures file that passed scripts/build_finance.py. */
export function mount(root, doc) {
  const id = `fd${++count}`, on = new Set();
  let cash = doc.cash ? doc.cash.balance : null;  // a file without cash draws no balance, no field for one, and no weeks
  const tiles = h('div', { class: 'fd-tiles' }), plot = h('div', { class: 'fd-plot' }), rows = h('div', {});
  const tile = (q, v, note) => h('div', { class: 'fd-tile' }, h('p', {}, q), h('p', { class: 'fd-big' }, v), h('p', { class: 'fd-note' }, note));
  const draw = () => {
    const c = compute(doc, cash, on);
    tiles.replaceChildren(...[
      tile('What cash is needed, and when?', money(c.need), `To pay by ${day(c.by)}, monthly costs included${on.size ? ', with the cases ticked below' : ''}`),
      tile('What does each month cost?', money(c.out), c.in ? `Today, against ${money(c.in)} coming in each month` : 'Today. Nothing comes in each month yet'),
      doc.cash && tile('How long does the cash last?', c.weeks == null ? 'Not known' : c.weeks === Infinity ? 'Over 3 years' : `${c.weeks} weeks`,
        c.weeks == null ? 'The balance is missing. Enter it below' : on.size ? 'With the cases ticked below' : 'If nothing else changes')].filter(Boolean));
    const r = drawLine(plot, doc, cash, on);
    rows.replaceChildren(table('The line as a table', ['First of the month', { n: cash == null ? 'Added up' : 'In the bank' }], r));
  };
  const steps = doc.entries.filter(e => e.next), unsure = doc.entries.some(e => e.eur > 0 && UNSURE.includes(e.state));
  const part = (title, ...kids) => h('section', { class: 'fd-part' }, h('h4', {}, title), ...kids);
  root.replaceChildren(
    h('p', { class: 'mb-panel' + (doc.sample ? ' is-warn' : '') }, doc.sample ? h('b', {}, 'Sample figures. ') : null, doc.note, ` As of ${day(at(doc.as_of))}.`, doc.rates ? ` Rates: ${doc.rates}.` : null),
    tiles,
    steps.length ? part('Needs a decision or a step', h('ul', { class: 'fd-steps' }, steps.map(e => h('li', {}, pill(e.state), h('b', {}, e.next), h('span', { class: 'fd-n' }, money(e.eur, true)),
      h('span', { class: 'fd-why' }, `${e.who}, ${day(at(e.date))}${about(e)}. ${e.why}.`))))) : '',
    part(`The next ${WEEKS} weeks`, unsure ? h('p', { class: 'fd-note' }, 'Money owed to the company that is late or on hold is not counted until it arrives.') : null, h('div', { class: 'fd-cases' },
      doc.cash && h('label', {}, h('span', {}, 'Cash today, EUR', h('small', {}, doc.cash.source)),
        h('input', { type: 'number', step: 100, value: cash, id: `${id}-cash`, oninput: e => { cash = e.target.value === '' ? null : +e.target.value; draw(); } })),
      doc.whatif.map(w => h('label', {}, h('input', { type: 'checkbox', onchange: e => { e.target.checked ? on.add(w.key) : on.delete(w.key); draw(); } }), h('span', {}, w.label, h('small', {}, w.note))))),
      plot, h('details', {}, h('summary', {}, 'The line as a table'), rows)),
    part('Payments with a date', table('Payments with a date', ['Date', 'Who and what', 'State', { n: 'Amount' }, 'Source'],
      doc.entries.map(e => [day(at(e.date)) + about(e), two(e.who, e.what), pill(e.state), money(e.eur, true), e.source]))),
    part('Every month', h('p', { class: 'fd-note' }, 'Counted on the first of the month, unless a line names its day.'), table('Every month', ['Who and what', { n: 'A month' }, 'Source'],
      doc.monthly.map(m => [two(m.who, m.what + (m.day ? `, on day ${m.day}` : '') + (m.until ? `, until ${day(at(m.until))}` : '')), money(m.eur, true) + about(m), m.source]))),
    doc.engagement ? engagement(doc.engagement, id, part) : '',
    doc.gaps.length ? part('Not known yet', table('Not known yet', ['What is missing', 'Who supplies it'], doc.gaps.map(g => [g.what, g.who]))) : '');
  draw();
  if (typeof ResizeObserver !== 'undefined') {
    let width = plot.clientWidth;
    new ResizeObserver(() => { if (plot.clientWidth && plot.clientWidth !== width) { width = plot.clientWidth; draw(); } }).observe(plot);
  }
}

function engagement(g, id, part) {
  const n = h('b', {}), big = h('p', { class: 'fd-big' }), note = h('p', { class: 'fd-note' });
  const set = d => { const m = margin(g, d); n.textContent = d; big.textContent = `${money(m.left)}, ${m.share}%`; note.textContent = `Price ${money(g.price)} less ${d} days at ${money(g.rate)}, ${money(m.cost)} in all. ${g.source}.`; };
  set(g.days);
  return part('What one engagement leaves', h('label', { for: `${id}-days` }, 'Partner days: ', n),
    h('input', { type: 'range', id: `${id}-days`, min: 0, max: g.max, value: g.days, oninput: e => set(+e.target.value) }), big, note);
}

// <div data-finance-desk="/path/figures.json"> fetches the file; data-finance-desk="#id" reads a JSON script on the page.
async function load(root) {
  const from = root.dataset.financeDesk;
  try {
    if (from.startsWith('#')) return mount(root, JSON.parse(document.querySelector(from).textContent));
    const r = await fetch(from);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    mount(root, await r.json());
  } catch (e) {
    root.replaceChildren(h('p', { class: 'note' }, `The figures did not load (${e.message}).`));
  }
}
if (typeof document !== 'undefined') document.querySelectorAll('[data-finance-desk]').forEach(load);
