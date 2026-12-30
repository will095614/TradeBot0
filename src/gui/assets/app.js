/* TradeBot0's window. S is what the user chose, D is the newest state from Python, and
 * paint() turns both into elements. Nothing else changes the page. */
'use strict';

/* --- Who is who --------------------------------------------------------------- */

const SEATS = {
  comp_agg: { letter: 'A', name: 'Aggressive', color: '#FF9DBE' },
  comp_trail: { letter: 'T', name: 'Trailing Guard', color: '#C3EC7E' },
  comp_orb: { letter: 'O', name: 'ORB Breakout', color: '#C4B2FF' },
  comp_cons: { letter: 'C', name: 'Conservative', color: '#8CCBFF' },
  comp_vwap: { letter: 'M', name: 'Session Mean', color: '#FFD873' },
  you: { letter: 'Y', name: 'You', color: '#EDF7F9' }
};
const nameOf = (id) => tr(SEATS[id].name);
const titleOf = (id) => id === 'you' ? tr('You#seat') : nameOf(id);
/* What stands on its bead. In Chinese that is the first sign of its name. */
const signOf = (id) => inEnglish() ? SEATS[id].letter : nameOf(id)[0];
/* The user trades by the bots' rules: 0.05% fee, at most 70% of equity in one position, up to 3x leverage. */
const START = 100000, FEE = 0.0005, CAP = 70;
const GENES = {
  breakout_candles: ['Breakout range', (v) => tr('{0} candles', v)], min_efficiency: ['Needs a trend of', (v) => v.toFixed(2)], stop_atr: ['Stop distance', (v) => v + ' ATR'],
  trail_atr: ['Stop follows', (v) => tr('{0} ATR behind', v)], slow_average_hours: ['Slow average', (v) => tr('{0} h', v)], range_minutes: ['Opening range', (v) => tr('{0} min', v)], target_atr: ['Target', (v) => v + ' ATR'],
  stretch_atr: ['Reacts at', (v) => tr('{0} ATR from the mean', v)], target_share: ['Target', (v) => tr('{0}% of the way back', Math.round(v * 100))], move_hours: ['Looks at moves of', (v) => tr('{0} h', v)], move_size: ['Reacts to moves of', (v) => tr('{0} times normal', v)],
  position_ratio_pct: ['Largest position', (v) => tr('{0}% of equity', v)], leverage: ['Leverage', (v) => v > 1 ? v + 'x' : tr('None')]
};
const houseRules = () => [['Largest position', tr('{0}% of equity', CAP)], ['Highest leverage', '3x'], ['Fee per trade', '0.05%'], ['Trading stops at', tr('15% loss')], ['Positions at once', tr('One')], ['Starting cash', '$100,000']];
/* Why a position ended: of a bot, and of the user where that sounds different */
const REASONS = {
  'Stop Loss': ['Hit its stop', 'Hit your stop'], 'Take Profit': ['Hit its target', 'Hit your target'], 'Trailing Stop': ['Trailing stop was reached'], 'Circuit Breaker': ['Stopped after a 15% loss'], 'Margin Liquidation': ['Ran out of margin']
};
/* What can read the news. The last one goes on while another has no free requests left. */
const MODELS = [['gemini-helium', 'Gemini Helium', 'Default'], ['gemini-4-hydrogen', 'Gemini 4 Hydrogen', 'The one before'], ['gemini-3.5-flash-lite', 'Gemini 3.5 Flash-Lite', 'Fastest']];
const modelName = (id) => (MODELS.find(([model]) => model === id) || ['', id])[1];
const LINKS = { key: 'https://aistudio.google.com/apikey', issues: 'https://github.com/will095614/TradeBot0/issues' };
const EVERY = [1, 2, 4, 6, 12, 24]; // hours
/* What the panes are made of: width of the round rim, thickness and frost, then the colour of the glass */
const GLASS = Object.fromEntries(Object.entries({
  rail: [[30, 46, 3], '#0C1D2850'], pill: [[28, 44, 4], '#0C1D2855'], seat: [[26, 44, 6], '#0C1D284B'], you: [[26, 44, 6], '#1A344455'],
  panel: [[30, 58, 8], '#0C1D286F'], order: [[36, 64, 9], '#0C1D2874'], reader: [[34, 66, 13], '#0C1D2863'], plate: [[36, 70, 5], '#0C1D2852'], controls: [[22, 36, 2], '#0C1D2847'], eye: [[22, 36, 2], '#0C1D2847'], now: [[18, 30, 1.2], '#FFFFFF8A'], first: [[36, 66, 10], '#0C22306B']
}).map(([name, [lens, color]]) => [name, { lens, tint: rgba(color) }]));

/* --- State ---------------------------------------------------------------------- */

const S = {
  page: '', // '', 'key', 'look', 'start', 'arena'
  view: 'arena', open: '', side: false, story: '', way: [], // where the user is, and through which places they came
  seat: 'comp_agg', tab: 'trades', sort: 'equity', order: 'new', topic: 'all', search: '', posts: '', reasons: 'stories', gemini: false, find: '', settings: 'ai', doc: null,
  scene: '', grow: null, shrink: null, first: false, won: false, awake: true, lit: null, unfold: null, ticket: null, typing: null, dragging: '', hover: null, toast: null, said: '',
  key: '', keySaid: null, changing: false, bare: false, busy: '', backward: false,
  look: { language: 'en', sky: 'auto', compete: false, seated: false, averages: true, fit_orders: false, fit_ticket: true, candle_minutes: 1, recent: [] }, setup: {}, share: 0, step: 'Connecting to live prices'
};
let D = null;
const set = (change) => { Object.assign(S, change); draw(); };
const look = (change) => { Object.assign(S.look, change); if (S.look.compete) S.look.seated = true; draw(); clearTimeout(look.timer); look.timer = setTimeout(() => call('save_look', S.look), 300); };

async function call(name, ...args) {
  try { return await window.pywebview.api[name](...args); }
  catch (error) { console.warn(name, error); return null; }
}
const SILENT = { ok: false, error: 'TradeBot0 did not answer. Try again' };

/* --- Where the user is ------------------------------------------------------------ */

/* Whatever opens over the page, or leads from within it to another one, remembers where it was opened: S.way holds those
 * places, the last one at the end. Whatever is closed leads back there with everything as it was, by its button, by a click
 * beside it, with Esc or with the button for back of a mouse. Only the rail starts afresh. */
const here = () => ({ view: S.view, side: S.side, story: S.story, open: S.open });
const same = (a, b) => a.view === b.view && a.side === b.side && a.open === b.open;
/* Goes on to a place. If the way there leads through it already, what came after it closes. */
function onward(to, more) {
  if (!DIALOGS[S.open] && S.scene !== 'order') opener = document.activeElement;
  const next = { ...here(), ...to }, over = next.open || next.side, known = over ? S.way.findIndex((place) => same(place, next)) : -1;
  set({ ...next, typing: null, ...more, way: known >= 0 ? S.way.slice(0, known) : over && same(S, next) ? S.way : [...S.way, here()] });
}
let left = 0; // when something was closed last
function stepBack(more) {
  const seen = (place) => [place.view, isNarrow() && place.side, place.open, place.view === 'news' && place.story].join(), now = seen(S);
  let way = S.way, to = null;
  while (way.length && (!to || seen(to) === now)) { to = way.at(-1); way = way.slice(0, -1); } // a panel that a larger window shows anyway is no place
  left = performance.now();
  set({ ...(to || { view: S.open || S.side ? S.view : 'arena', side: false, open: '' }), way, typing: null, unfold: null, ...((to || {}).open !== 'settings' && { doc: null, key: '', keySaid: null, changing: false, bare: false }), ...more });
}
/* Everything closes that lies over the page */
function clear() { while (S.open) stepBack(); }
/* A window over the page. What stands in the way of it gives way: the order or the chart alone only for what lies beside the chart. */
const open = (name, more) => { if (staged() || S.scene && (name === 'seat' || !DIALOGS[name])) scene(''); onward({ open: name }, more); };
/* One step back, from wherever the user is */
function goBack() {
  if (S.page === 'look') turn('key');
  if (S.page !== 'arena') return;
  if (S.open === 'settings' && (S.doc || S.changing)) set({ doc: null, changing: false, key: '', keySaid: null });
  else if (S.open === 'find' && S.find) set({ find: '' });
  else if (S.open) dismiss();
  else if (S.scene === 'alone') alone(false);
  else if (S.scene) back();
  else if (S.way.length) stepBack();
  else if (innerHeight >= screen.height) call('toggle_fullscreen');
}

/* --- Numbers and words ------------------------------------------------------------ */

const formats = new Map();
function num(v, most = 2, least = most) {
  const key = most * 10 + least;
  if (!formats.has(key)) formats.set(key, new Intl.NumberFormat('en-US', { minimumFractionDigits: least, maximumFractionDigits: most }));
  return formats.get(key).format(v || 0);
}
const sign = (v) => v < 0 ? '\u2212' : '+';
const percent = (v) => sign(v) + num(Math.abs(v)) + '%';
const dollars = (v, digits_ = 0) => sign(v) + '$' + num(Math.abs(v), digits_);
const tone = (v) => v > 0.004 ? 'var(--up)' : v < -0.004 ? 'var(--down)' : 'inherit';
const two = (v) => String(Math.floor(v)).padStart(2, '0');
const span = (sec) => `${two(sec / 3600)}:${two(sec % 3600 / 60)}:${two(sec % 60)}`;
const coins = (v) => num(v, v < 1 ? 4 : 2, 0), eth = (v) => coins(v) + ' ETH';
function ago(ts) {
  const m = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60)), hours = Math.round(m / 60), days = Math.round(m / 1440);
  return m < 1 ? tr('just now') : m < 60 ? tr('{0} min ago', m) : m < 1440 ? tr(hours > 1 ? '{0} hours ago' : '1 hour ago', hours) : tr(days > 1 ? '{0} days ago' : '1 day ago', days);
}
/* In steps too small to see, so that a bead rests while its number hardly moves */
const share = (v) => Math.max(0, Math.min(100, Math.round(v * 2) / 2)); // of a track, in percent

/* --- Six seats --------------------------------------------------------------------- */

const rows = () => [...D.strategies, D.you].filter(Boolean);
const ranked = () => rows().sort((a, b) => b.equity - a.equity);
const field = () => ranked().filter((r) => S.look.compete || r.id !== 'you');
/* Seats with the same equity share a place. 0: not in the ranking */
function nth(id) { const seats = field(), mine = seats.find((r) => r.id === id); return mine ? seats.filter((r) => r.equity > mine.equity + 0.005).length + 1 : 0; }
const placeOf = (id) => { const n = nth(id); return n ? tr(['1st', '2nd', '3rd', '4th', '5th', '6th'][n - 1]) : ''; };
const bead = (id, wide = 28, props) => h('span.bd', { 'aria-hidden': 'true', style: `${wide ? `--z:${wide}px;` : ''}--c:${SEATS[id].color}`, ...props }, signOf(id)); // 0: as wide as the styles say

shade('gloss', 56, 56, (c) => { c.fillStyle = stops(c.createRadialGradient(19, 13.4, 0, 19, 13.4, 56.4), { 0: white(0.96), 0.07: white(0.96), 0.17: white(0.3), 0.4: white(0) }); c.fillRect(0, 0, 56, 56); });
shade('pearl', 20, 12, (c) => { c.fillStyle = stops(c.createRadialGradient(6.8, 2.9, 0, 6.8, 2.9, 16), { 0: '#fff', 0.12: '#fff', 0.4: 'rgba(245,252,253,.8)', 1: '#DDF1F5' }); c.fillRect(0, 0, 20, 12); });
shade('lane', 64, 1, (c) => { c.fillStyle = stops(c.createLinearGradient(0, 0, 64, 0), { 0: 'rgba(255,163,130,.85)', 0.5: white(0.3), 1: 'rgba(124,231,195,.85)' }); c.fillRect(0, 0, 64, 1); });
/* The backgrounds to choose from, in small. The third changes from the one into the other. */
const landscape = (c, [high, low, near, deep], sun_) => {
  c.fillStyle = stops(c.createLinearGradient(0, 0, 0, 96), { 0: high, 0.52: low, 0.53: near, 1: deep }); c.fillRect(0, 0, 240, 96);
  c.save(); c.translate(178, 48); c.scale(110, 67); c.fillStyle = stops(c.createRadialGradient(0, 0, 0, 0, 0, 1), { 0: sun_ + ',.75)', 1: sun_ + ',0)' }); c.fillRect(-2, -1, 3, 2); c.restore();
};
const LIT = [['#2A4153', '#6E8F9C', '#4B9AA3', '#1A6070'], 'rgba(238,170,122'], UNLIT = [['#1A2A3C', '#33485E', '#2F5A88', '#12304E'], 'rgba(120,150,205'];
shade('light', 240, 96, (c) => landscape(c, ...LIT));
shade('dark', 240, 96, (c) => landscape(c, ...UNLIT));
shade('auto', 240, 96, (c) => {
  landscape(c, ...UNLIT); c.globalCompositeOperation = 'destination-in'; c.fillStyle = stops(c.createLinearGradient(66, 0, 174, 0), { 0: 'transparent', 1: '#000' }); c.fillRect(0, 0, 240, 96);
  c.globalCompositeOperation = 'destination-over'; landscape(c, ...LIT);
});

/* Equity over time as a line and the area below it, in a box of 300 by 84 */
function equityLine(row) {
  const points = [...row.curve, row.equity];
  if (points.length < 2) points.unshift(START);
  const lo = Math.min(...points), hi = Math.max(...points, lo + 40);
  const line = 'M' + points.map((v, i) => `${(i / (points.length - 1) * 300).toFixed(1)} ${(46 - (v - lo) / (hi - lo) * 42).toFixed(1)}`).join('L');
  return { line, area: line + 'L300 84L0 84Z' };
}
const chartOf = (row, color, props, fill, width) => { const { line, area } = equityLine(row); return h('svg', { viewBox: '0 0 300 84', preserveAspectRatio: 'none', ...props }, h('path', { d: area, fill: color, 'fill-opacity': fill, stroke: 'none' }), h('path', { d: line, stroke: color, 'stroke-width': width, 'vector-effect': 'non-scaling-stroke' })); };

/* A click anywhere on a card unfolds it: its rim lights up once, and the card grows into its details. The chart then
 * shows the levels of that seat. */
const cardOf = (id) => document.querySelector(`.seat[data-id="${id}"]`);
function unfold(id) { const card = cardOf(id); open('seat', { seat: id, lit: { id }, unfold: card && !calm() ? { box: card.getBoundingClientRect() } : null }); }
/* What a seat holds, in words */
const much = (v) => h('span', null, coins(v), h('span.eth', null, ' ETH'));
const holds = ({ order, side, qty, stopped }) => order ? tr(order.side > 0 ? 'Limit long {0}' : 'Limit short {0}', much(order.qty)) : side ? tr(side > 0 ? 'Long {0}' : 'Short {0}', much(qty)) : tr(stopped ? 'Stopped after a 15% loss' : 'No position');
/* The tick on the card of the user decides whether they are ranked among the bots, and nothing else */
function rank(compete) { look({ compete }); say('you', tr(compete ? 'You are in the ranking' : 'You left the ranking'), tr('Your position and your money stay as they are')); }

function seatCard(row, i = 5) {
  const { color } = SEATS[row.id], name = nameOf(row.id), you = row.id === 'you', { side } = row, order = you && row.order, cover = you && locked(), near = row.stop_loss, far = row.take_profit, place = placeOf(row.id) || tr('No rank');
  return pane('article.seat', you ? GLASS.you : GLASS.seat, { key: row.id, away: S.scene && !(you && S.shrink) && DOWN[i], from: you ? S.shrink : null, class: `g seat${you ? ' you' : ''}${you && ordering() && S.grow.box ? ' aside' : ''}`, 'data-id': row.id, 'aria-label': you ? tr('Your seat') : name },
    !you && chartOf(row, color, { class: 'a curve', 'aria-hidden': 'true' }, '.2', 2),
    !cover && h('button.a.pick', { key: 'pick', 'aria-label': you ? tr('Your details') : tr('{0} details', name), 'aria-haspopup': 'dialog', onclick: () => unfold(row.id), flash: S.lit && S.lit.id === row.id ? S.lit : null, style: `--c:${color}` }),
    h('div.v.body', { key: 'body', class: 'v body' + (cover ? ' veiled' : ''), 'aria-hidden': cover ? 'true' : null, inert: cover },
      h('div.r.top', null, bead(row.id, 30), h('h3.h3.cut', null, titleOf(row.id)),
        you ? h('button.ck.nth', { key: 'rank', role: 'checkbox', 'aria-checked': String(S.look.compete), 'aria-label': tr('In the ranking'), tip: tr(S.look.compete ? 'Leave the ranking' : 'Enter the ranking'), onclick: () => rank(!S.look.compete) }, icon('check', 18), h('span', { swap: place }, place)) : h('span.m.nth', null, place),
        h('span.b.c.more', { 'aria-hidden': 'true' }, icon('open', 18))),
      h('div.rb.money', null, digits('$' + num(row.equity), { class: 'od equity' }), h('span.h3', { style: 'color:' + tone(row.roi_pct) }, digits(percent(row.roi_pct)))),
      h('div.rb.held', null, h('span.cut', null, holds(row)), side !== 0 && h('span.w', { style: 'color:' + tone(row.unrealized_pnl) }, digits(dollars(row.unrealized_pnl)))),
      side !== 0 && h('div.levels.in', { key: 'levels' },
        near && far && h('div.lane', null, h('i.bb', { slide: share((D.quote.price - near) / (far - near) * 100) })),
        h('div.rb.s', null, h('span', null, near ? tr('Stop {0}', num(near, 0)) : tr('No stop')), h('span', null, far ? tr('Target {0}', num(far, 0)) : tr(you ? 'No target' : 'No target, trails')))),
      order && h('div.m.s.waits', { key: 'waits' }, tr(order.side > 0 ? 'Fills when the price falls to {0}' : 'Fills when the price rises to {0}', num(order.price))),
      !you && !side && !row.stopped && h('div.m.s.waits', { key: 'why' }, heard(row.intent)),
      !you && h('div.rb.s.w.foot', null, h('span', null, row.closed_trades ? tr('Won {0}%', num(row.win_rate_pct, 0)) : tr('None closed yet')), h('span', null, tr('Worst drop {0}%', num(row.max_dd_pct, 1)))),
      you && h('div.deal', null, side || order
        ? [h('button.b.f.h3.in', { key: 'edit', onclick: () => newOrder() }, tr('Change')), h('button.b.p.h3.in', { key: 'end', onclick: () => order ? cancelOrder() : closePosition(100) }, tr(order ? 'Cancel order' : 'Close#position'))]
        : [[-1, 'se', 'Short', D.quote.bid], [1, 'bu', 'Long', D.quote.ask]].map(([s, tint, way, price]) => h(`button.${tint}.in`, { key: way, onclick: () => newOrder(s), disabled: row.stopped || !price }, h('span.h3', null, tr(way)), !cover && h('span.s', null, price ? num(price) : tr('No price')))))),
    cover && h('button.a.v.lock.inh', { key: 'lock', leave: true, onclick: join, 'aria-label': tr('Join the trading contest with the bots') }, h('span.b.p.c.h2', null, tr('Join')), h('span', null, tr('Join the trading contest with the bots'))));
}

/* --- The arena -------------------------------------------------------------------------- */

let room = { left: 0, right: 0, top: 0, bottom: 0, foot: [0, 0] }; // where the candles go, measured from the page
const isOffline = () => offlineFor > 3; // seconds without a price

function head() {
  const q = D.quote, all = field(), mine = all.findIndex((r) => r.id === 'you'), next = all[mine ? mine - 1 : 1], gap = mine >= 0 && next && Math.abs(next.equity - all[mine].equity);
  return h('header.head', null,
    h('div.v', { away: joining() && HEAD },
      h('div.r.state', null, h('span.w', null, 'ETH/USD'), h('span.r.m', { style: 'gap:8px' }, h('i.dot', { style: `background-color:${isOffline() ? 'var(--down)' : D.paused ? '#FFD873' : 'var(--up)'}` }), tr(isOffline() ? 'No connection' : D.paused ? 'Paused, paper trading' : 'Live, paper trading')), h('span.m', null, new Date().toTimeString().slice(0, 8))),
      h('div.price', null, q.price ? digits(num(q.price)) : h('span.none', null, tr('No price yet'))),
      q.price > 0 && h('div.r.facts', null, h('span.w', { style: `color:${q.change_24h_pct >= 0 ? 'var(--up)' : '#FFC2AB'}` }, tr('{0} in 24 hours', digits(percent(q.change_24h_pct)))),
        h('span.r.ba', null, [['Bid', q.bid], ['Ask', q.ask]].map(([name, v]) => h('span.r', { key: name }, h('span.m', null, tr(name)), h('span.w', null, digits(num(v)))))),
        q.high_24h > 0 && h('span.r.range', { role: 'img', 'aria-label': tr('Price inside the 24 hour range, {0} to {1}', num(q.low_24h, 0), num(q.high_24h, 0)) }, num(q.low_24h, 0), h('span.tb', null, h('i.bb', { slide: q.high_24h > q.low_24h ? share((q.price - q.low_24h) / (q.high_24h - q.low_24h) * 100) : 50 })), num(q.high_24h, 0)))),
    mine >= 0 && next && h('section.v.e.place.in', { key: 'place', leave: true, away: S.scene && UP, 'aria-label': tr('Your place') }, h('span.m', null, tr('Your place')), h('span.big', { swap: mine }, tr('{0} of {1}', placeOf('you'), all.length, nth('you'))), h('span', null, gap < 0.005 ? tr('Level with {0}', nameOf(next.id)) : tr(mine ? '{0} behind {1}' : '{0} ahead of {1}', h('span.w', null, digits('$' + num(gap))), nameOf(next.id)))));
}

/* How long a candle is, and what the scale makes room for. Next to an order this stands at the foot of the window. */
function controls() {
  const bar = S.hover, order = ordering(), fits = order ? 'fit_ticket' : 'fit_orders';
  return h('div.r.under', { away: order ? room.foot : S.scene && S.scene !== 'home' && BELOW, inert: !!S.scene && S.scene !== 'order' },
    pane('div.r.controls', GLASS.controls, null,
      choice(tr('Candle length'), S.look.candle_minutes, [1, 5, 15].map((n) => [n, tr('{0} min#candle', n)]), (candle_minutes) => { S.hover = null; look({ candle_minutes }); }),
      choice(tr('Price scale'), S.look[fits], [[false, tr('Focus')], [true, tr(order ? 'This order' : 'All orders'), { swap: order }]], (on) => look({ [fits]: on })),
      h('button.b.r.w.averages', { 'aria-pressed': String(S.look.averages), 'aria-label': tr('Averages'), tip: tr('Average price of the last 9 and 21 candles'), onclick: () => look({ averages: !S.look.averages }) }, h('span', null, tr('Averages')), h('i', { style: 'background:#FFE9A8' }), '9', h('i', { style: 'background:#A9D4FF' }), '21')),
    bar && (!S.scene || order && innerWidth > 1800) && h('dl.r.ohlc.inh', { key: 'ohlc' }, h('div.w', null, chart.clock(bar.t)), [['Open#candle', bar.o], ['High', bar.h], ['Low', bar.l], ['Close#candle', bar.c]].map(([name, v]) => h('div.r', { key: name }, h('dt', null, tr(name)), h('dd.w', null, num(v))))));
}

const stat = (name, v) => h('div', { key: name }, h('div.m.s', null, name), h('div.h2', null, v));
/* A side panel lies on the picture, or over the page where a small window keeps it behind a button */
const panel = (tag, props, ...kids) => isNarrow() ? sheet(tag, props, ...kids) : pane(tag, GLASS.panel, props, ...kids);
function market() {
  const { direction: m, market: x } = D, story = D.events[0], trend = x.straightness;
  const meters = [
    ['Momentum', x.rsi, 'RSI ' + num(x.rsi, 1), [30, 70], 'Below 30 is oversold, above 70 overbought'],
    ['Trend clarity', (trend || 0) * 100, trend === null ? tr('Not yet') : num(trend), [x.straight_enough * 100], 'Below the mark the trend bots stay out'],
    ['Swing size', x.swing / (D.quote.price || 1) / 0.004 * 100, '$' + num(x.swing), [], 'How far a one minute candle usually moves'],
    ['Leverage used', x.leverage_used / 3 * 100, num(x.leverage_used) + 'x', [100 / 3, 200 / 3], 'All bots together']
  ];
  return panel('section.panel.market', { 'aria-label': tr('Market read'), grows: true, away: S.scene && RIGHT[0] }, h('div.v.fit', null,
    h('div.rb', null, h('h2.h2', null, tr('Market read')), h('button.b.r.w.all', { onclick: () => onward({ view: 'news', side: false }) }, tr('All news'), icon('right', 16))),
    story && h('button.v.lead', { swap: story.headline, onclick: () => showStory(story.id) }, h('span.title', null, story.headline), h('span.m.s', null, tr('{0}, {1}. {2}', topicOf(story), ago(story.ts), leaning(story.sentiment)))),
    h('div.three', null, stat(tr('Direction'), tr(DIRECTIONS[m.bias][0])), stat(tr('Risk size'), num(m.risk_multiplier) + 'x'), stat(tr('Entries blocked'), tr('{0} today', m.blocked_today))),
    h('div.v.meters', null, meters.map(([name, v, text, marks, title]) => h('div.meter', { key: name, tip: tr(title) }, h('span.s', null, tr(name)), h('span.tb', { role: 'img', 'aria-label': `${tr(name)} ${text}` }, marks.map((m_) => h('i.tk', { key: m_, style: `--at:${m_ / 100}` })), h('i.bb', { slide: share(v) })), h('span.w.e', null, text))))));
}

function fillWords(f) {
  const you = f.seat === 'you', long = f.side > 0, [its, your = its] = REASONS[f.reason] || (f.is_entry ? ['Its rule gave a signal', 'Your order'] : ['Its time was up', 'You closed it']);
  const act = f.is_entry ? long ? 'Opened long {0}' : 'Opened short {0}' : long ? 'Closed long {0}' : 'Closed short {0}';
  return { act: tr(act, eth(f.qty)), told: tr('{1} ' + act.toLowerCase(), eth(f.qty), nameOf(f.seat)), why: tr(you ? your : its), result: f.is_entry ? tr('Open#trade') : dollars(f.pnl), color: f.is_entry ? 'inherit' : tone(f.pnl) };
}

const COLUMNS = [['equity', 'Equity', (r) => r.equity], ['roi', 'Return#gain', (r) => r.roi_pct], ['open', 'Open#result', (r) => r.unrealized_pnl], ['drop', 'Drop', (r) => -r.max_dd_pct], ['won', 'Won', (r) => r.closed_trades ? r.win_rate_pct : -1], ['sharpe', 'Sharpe', (r) => r.sharpe], ['fitness', 'Fitness', (r) => r.fitness]];
const TABS = {
  trades: () => h('div.sc.inh.fill', { key: 'trades', tabindex: 0, keep: 'trades', 'aria-label': tr('Trades'), style: 'padding:0 8px' },
    D.fills.length ? h('table.t', null, h('tbody', { flip: true }, D.fills.map((f) => {
      const w = fillWords(f);
      return h('tr', { key: f.seq }, h('td', { style: 'width:34px' }, bead(f.seat, 24)), h('td', null, h('div.w', null, w.act), h('div.m.s', null, w.why)), h('td.e', { style: 'width:112px' }, h('div.w', { style: 'color:' + w.color }, w.result), h('div.m.s', null, tr('{0}, {1}', num(f.price), f.time.slice(0, 5)))));
    }))) : h('p.m.empty', null, tr('No trades yet. The bots look for a setup each time a candle closes, and that can take hours.'))),
  standings: () => {
    const by = COLUMNS.find(([key]) => key === S.sort)[2], none = tr('None'), seats = field();
    return h('div.inh.standings', { key: 'standings', style: `--rows:${seats.length}` }, h('table.t', null,
      h('thead', null, h('tr', null, h('th', { scope: 'col', 'aria-label': tr('Seat') }), COLUMNS.map(([key, name]) => h('th.e', { key, scope: 'col', class: 'e ' + key, 'aria-sort': S.sort === key ? 'descending' : null }, h('button.m', { 'aria-pressed': String(S.sort === key), onclick: () => set({ sort: key }) }, tr(name)))))),
      h('tbody', { flip: true }, seats.sort((a, b) => by(b) - by(a)).map((r) => h('tr', { key: r.id },
        h('td', null, h('button.bd', { 'aria-label': nameOf(r.id), tip: nameOf(r.id), onclick: () => unfold(r.id), style: `--c:${SEATS[r.id].color}` }, signOf(r.id))),
        h('td.e.w', null, digits('$' + num(r.equity, 0))), h('td.e.w', { style: 'color:' + tone(r.roi_pct) }, digits(percent(r.roi_pct))), h('td.e', null, r.side ? dollars(r.unrealized_pnl) : none),
        h('td.e', null, num(r.max_dd_pct, 1) + '%'), h('td.e', null, r.closed_trades ? num(r.win_rate_pct, 0) + '%' : none), h('td.e.sharpe', null, r.closed_trades ? num(r.sharpe) : none), h('td.e.fitness', null, num(r.fitness, 1)))))));
  },
  activity: () => {
    const quiet = Array(12).fill(0), seats = ranked();
    return h('div.inh.activity', { key: 'activity', style: `--rows:${seats.length}` }, h('div.m.s', null, tr('Trades in the last hour, five minutes per dot')),
      seats.map((r) => {
        const counts = D.activity[r.id] || quiet, all = counts.reduce((a, b) => a + b, 0);
        return h('div.r', { key: r.id }, bead(r.id, 0), h('div.dots', { role: 'img', 'aria-label': tr('{0}, {1} trades', nameOf(r.id), all) }, counts.map((n, i) => { const wide = n ? 9 + Math.min(3, n) * 5 : 5; return h('i', { key: i, style: `width:${wide}px;height:${wide}px;background:${n ? SEATS[r.id].color : 'rgba(255,255,255,.22)'}` }); })), h('span.w.e', { style: 'width:18px' }, all));
      }), h('div.rb.m.s.ends', null, h('span', null, tr('1 hour ago')), h('span', null, tr('Now'))));
  }
};
const log = () => panel('section.v.panel.log', { 'aria-label': tr('Trades and standings'), away: S.scene && RIGHT[1] },
  h('div.r', { style: 'gap:8px' }, choice(tr('Panel content'), S.tab, [['trades', tr('Trades')], ['standings', tr('Standings')], ['activity', tr('Activity')]], (tab) => set({ tab }), { style: 'flex:1' }), h('button.b.f.c.round', { 'aria-label': tr('Export trades as CSV'), tip: tr('Export trades as CSV'), onclick: exportTrades }, icon('save', 20))), TABS[S.tab]());

async function exportTrades() {
  const answer = await call('export_trade_journal', tr('CSV files'));
  if (!answer || answer.cancelled) return;
  if (answer.ok) say('you', tr('{0} trades saved', answer.count), answer.path); else say('you', tr('The trades could not be saved'), heard(answer.error));
}

/* The chosen seat's levels for the chart */
function seatLevels() {
  const row = rows().find((r) => r.id === S.seat), order = row && row.order, flight = flights.get(S.seat);
  if (!row || !(row.side || order) || flight && !flight.out && flight.part < 1) return null;
  return order ? { id: row.id, color: SEATS.you.color, entry: order.price, stop: order.stop_loss, target: order.take_profit, at: order.placed_at, waiting: true }
    : { id: row.id, color: SEATS[row.id].color, entry: row.entry_price, stop: row.stop_loss, target: row.take_profit, at: row.opened_at || Date.now() / 1000 };
}
/* The open trades, each with a bead on the chart */
const trades = () => rows().filter((r) => r.side && r.opened_at).map((r) => ({ id: r.id, at: r.opened_at, price: r.entry_price }));
function drawChart() {
  if (!D) return;
  const minutes = S.look.candle_minutes, edit = editing(), all = S.look.fit_orders ? rows().filter((x) => x.side).flatMap((x) => [x.stop_loss, x.take_profit]) : [], single = S.scene === 'alone';
  chart.show({
    candles: (minutes === 1 ? D.candles : D['candles_' + minutes + 'm']) || [], minutes, price: D.quote.price, day: (D.candles_15m || []).slice(-96).map((b) => b.c), dark: night(), averages: S.look.averages, offline: isOffline(),
    quiet: S.view !== 'arena' || single, alone: single, out: joining(), sun: S.scene === 'clash' ? 1 : 0, pointed: !!S.hover && !S.scene, trades: trades(), seat: seatLevels(), edit, levels: !onStage() ? all : S.look.fit_ticket ? sight : []
  });
}

function arena() {
  const marked = chart.ready && S.scene !== 'alone' && !joining();
  return h('main.view.arena.in', { key: 'arena', leave: true, id: 'arena' }, head(), h('div.chart', { ref: (el) => { chartEl = el; } }), controls(), !isNarrow() && h('aside.side', { inert: !!S.scene }, market(), log()),
    h('div.a.cross', { 'aria-hidden': 'true', style: `transform:translateX(${S.hover ? S.hover.x : room.right}px);top:${room.top - 32}px;height:${room.bottom - room.top + 62}px;opacity:${S.hover ? 1 : 0}` }),
    marked && trades().map((r) => { const text = tr('{0} entered at {1}', nameOf(r.id), num(r.price)); return h('button.bd.mark.pin.inh', { key: 'mark-' + r.id, leave: true, pin: () => aloft(r.id) || chart.trade(r), 'aria-label': text, tip: text, onclick: () => set({ seat: r.id, lit: { id: r.id } }), style: `--z:30px;--c:${SEATS[r.id].color};box-shadow:0 0 0 ${S.seat === r.id ? '3px rgba(255,255,255,.95)' : '1.5px rgba(255,255,255,.6)'}` }, signOf(r.id)); }),
    handles(),
    marked && pane('div.a.c.pin.nowat', GLASS.now, { key: 'now', leave: true, pin: () => [chart.price[0] + 22, chart.price[1] - 20] }, digits(num(D.quote.price))),
    h('section.seats', { 'aria-label': tr('Seats'), flip: !S.scene, inert: !!S.scene }, ranked().filter((r) => r.id !== 'you').map(seatCard), D.you && seatCard(D.you)));
}

/* --- Always there: rail, tools, evolution -------------------------------------------------------- */

/* Another page, chosen in the rail or by name. The way starts afresh: from the news it leads to the arena. */
function visit(view) { if (S.scene) scene(''); if (!S.story) lastRead = null; set({ view, side: false, open: '', typing: null, way: view === 'news' ? [{ ...here(), view: 'arena', side: false, open: '' }] : [] }); }
/* The chart alone: every part leaves over the nearest side of the window, and comes back from there. Only the
 * eye stays, and it fades with the pointer while nobody moves. */
const LEFT = [-150, 0], HEAD = [-1100, 0, 0, 1000], RIGHT = [[560, 0], [560, 0, 50]], DOWN = [0, 1, 2, 3, 4, 5].map((i) => [0, 430, i * 28]), BELOW = [0, 430], UP = [0, -170];
const REST_MS = 2500;
let resting = 0, before = null;
function alone(on = S.scene !== 'alone') {
  if (on) { clear(); before = here(); }
  scene(on ? 'alone' : '', on ? { view: 'arena', side: false, awake: true } : before); stir(); // back to the page it was before
}
function stir() {
  clearTimeout(resting);
  if (S.scene !== 'alone') return;
  if (!S.awake) set({ awake: true });
  resting = setTimeout(() => S.scene === 'alone' && set({ awake: false }), REST_MS);
}
const togglePause = async () => accept(await call('toggle_pause'));
const railButton = (name, text, onclick, current) => h('button.b.v.nav', { key: name, onclick, 'aria-current': current ? 'page' : null }, icon(name), text);
const tool = (name, label, key, onclick, pressed, style) => h('button.b.c', { key: name, 'aria-label': label, tip: [label, key], onclick, 'aria-pressed': pressed === undefined ? null : String(pressed), style }, icon(name, 22, name === 'play' ? { style: 'fill:currentColor' } : null));

function frame() {
  const e = D.evolution, passed = e.enabled ? Math.round((1 - e.next_sec / e.interval_sec) * 240) / 240 : 0;
  return [
    pane('nav.a.v.rail', GLASS.rail, { key: 'rail', 'aria-label': tr('Main'), away: S.scene && LEFT, inert: !!S.scene }, railButton('arena', tr('Arena'), () => visit('arena'), S.view === 'arena'), railButton('news', tr('News'), () => visit('news'), S.view === 'news'), railButton('find', tr('Find'), () => open('find', { find: '' })), isNarrow() && railButton('panel', tr(S.view === 'news' ? 'Direction' : 'Market'), () => S.side ? stepBack() : onward({ side: true, open: '' }), S.side)),
    pane('div.a.v.tools', GLASS.rail, { key: 'tools', role: 'group', 'aria-label': tr('App controls'), away: S.scene && LEFT, inert: !!S.scene }, tool(D.paused ? 'play' : 'pause', tr(D.paused ? 'Resume quotes' : 'Pause quotes'), tr('Space'), togglePause, D.paused), tool('eye', tr('Show only the chart'), 'H', () => alone()), tool('full', tr('Full screen'), 'F11', () => call('toggle_fullscreen')), tool('settings', tr('Settings'), 'S', () => open('settings')), tool('power', tr('Save and exit'), 'Alt F4', () => open('exit'), undefined, 'color:#FFB79C')),
    S.scene === 'alone' && pane('button.a.eye', GLASS.eye, { key: 'eye', leave: true, class: 'g a eye' + (S.awake ? '' : ' aside'), 'aria-label': tr('Show everything'), tip: [tr('Show everything'), 'Esc'], onclick: () => alone(false) }, icon('eye')),
    pane('button.a.r.evo', GLASS.pill, { key: 'evo', away: S.scene && RIGHT[0], inert: !!S.scene, 'aria-expanded': String(S.open === 'evolution'), onclick: () => S.open === 'evolution' ? stepBack() : open('evolution') },
      h('svg', { width: 46, height: 46, viewBox: '0 0 46 46', 'aria-hidden': 'true', 'stroke-width': 4 }, h('circle', { cx: 23, cy: 23, r: 19, 'stroke-opacity': '.2' }), h('circle.ring', { cx: 23, cy: 23, r: 19, ring: passed, transform: 'rotate(-90 23 23)' })),
      h('span', { style: 'flex:1;min-width:0' }, h('span.h2', null, tr('Generation {0}', D.generation)), h('span.m.s', null, S.busy === 'evolve' ? tr('Testing small changes') : e.enabled ? tr('Next within {0}', span(e.next_sec)) : tr('Automatic evolution is off'))), icon('down', 20, { class: 'turn' + (S.open === 'evolution' ? ' on' : '') })),
    isNarrow() && S.side && h('aside.a.side.over.in', { key: 'side' + S.view, leave: true }, S.view === 'news' ? [direction(), reasons(), gemini()] : [market(), log()])
  ];
}

async function evolve() {
  const before = D.generation;
  clear(); S.busy = 'evolve'; accept(await call('evolve_now'));
  const wait = setInterval(() => {
    if (D.generation === before && (evolve.tries = (evolve.tries || 0) + 1) < 40) return;
    clearInterval(wait); evolve.tries = 0;
    const event = D.evolution.events.at(-1);
    set({ busy: '' }); if (D.generation !== before && event) say('comp_agg', tr('Generation {0}', D.generation), heard(event.summary));
  }, 1000);
}
function evolution() {
  const e = D.evolution, busy = S.busy === 'evolve';
  return sheet('section.sheet.v.in.evolution', { key: 'evolution', leave: true, 'aria-label': tr('Evolution') },
    h('div.rb', { style: 'gap:16px' }, h('div', null, h('div.h3', null, tr('Evolve automatically')), h('div.m', null, tr('Each bot tests small changes on past prices and keeps only what holds up'))), toggle(tr('Evolve automatically'), e.enabled, async () => accept(await call('toggle_auto_evolve')))),
    h('div', null, h('div', { style: 'margin-bottom:8px' }, tr('Every')), choice(tr('Every'), e.interval_sec, EVERY.map((hours) => [hours * 3600, tr('{0} h#every', hours)]), async (sec) => accept(await call('set_evolve_interval', sec))), h('div.m.s.later', { class: 'm s later' + (e.enabled ? ' now' : '') }, tr(e.next_trades === 1 ? 'Or earlier, after 1 more closed trade' : 'Or earlier, after {0} more closed trades', e.next_trades))),
    h('button.b.p.h3.wide', { disabled: busy, onclick: evolve }, tr(busy ? 'Testing small changes' : 'Evolve now')),
    h('div.sc.fill', { tabindex: 0, 'aria-label': tr('Recent generations') }, h('h3.h3', { style: 'margin-bottom:6px' }, tr('Recent generations')),
      e.events.length ? e.events.toReversed().map((past) => h('div.r.ln.gen', { key: past.ts }, h('span', null, past.to_gen), h('span', null, heard(past.summary)), h('span.m.s', null, ago(past.ts)))) : h('p.m', null, tr('None yet in this session.'))));
}

/* --- Messages --------------------------------------------------------------------------------------- */

const waitingToasts = [];
function say(id, title, text) { waitingToasts.push({ id, title, text, key: Date.now() + title }); if (!S.toast && !S.scene) nextToast(); }
function nextToast() { clearTimeout(nextToast.timer); set({ toast: S.scene ? null : waitingToasts.shift() || null }); if (S.toast) nextToast.timer = setTimeout(nextToast, waitingToasts.length ? 2600 : 5200); }
const toast = () => S.toast && sheet('div.r.toast.in', { key: S.toast.key, leave: true, role: 'status' }, bead(S.toast.id, 36), h('div', { style: 'min-width:0' }, h('div.w.cut', { style: 'font-size:15px' }, S.toast.title), h('div.m.s.cut', null, S.toast.text)));

/* Every new trade is announced once */
let announced = null;
function announce() {
  const top = Math.max(announced || 0, ...D.fills.map((f) => f.seq));
  if (announced !== null) D.fills.filter((f) => f.seq > announced).slice(0, 3).reverse().forEach((f) => {
    const w = fillWords(f);
    follow(f);
    say(f.seat, w.told, f.is_entry ? tr('At {0}. {1}', num(f.price), w.why) : tr('{0} at {1}. {2}', w.result, num(f.price), w.why));
  });
  announced = top;
}

/* --- Dialogs ------------------------------------------------------------------------------------------ */

const shut = () => h('button.b.f.c.round', { 'aria-label': tr('Close'), tip: [tr('Close'), 'Esc'], onclick: () => dismiss() }, icon('close', 18));
/* The focus goes back to where it was before the first of the windows that lay over each other, once nothing plays any more */
let opener = null;
const focusIn = (el) => {
  if (!S.open) opener = document.activeElement; // the order; for a window see onward()
  const give = () => {
    if (staged()) return setTimeout(give, 100);
    if (DIALOGS[S.open]) return;
    const to = S.scene === 'order' ? document.querySelector('.order') : opener;
    document.activeElement.blur(); // what is on its way out hears no more keys
    if (to && to.isConnected) to.focus({ preventScroll: true });
  };
  el.leaves = () => queueMicrotask(give); // once the page below can be used again
  setTimeout(() => el.contains(document.activeElement) || el.focus({ preventScroll: true }));
};
const dialog = (name, label, props, ...kids) => sheet(`section.v.dialog.${name}.in`, { key: name, leave: true, role: 'dialog', 'aria-modal': 'true', 'aria-label': label, tabindex: -1, ref: focusIn, ...props }, kids);

const QUESTIONS = {
  exit: () => ['Close TradeBot0?', 'Save now and all six seats continue from here next time.', ['Save and close', () => leave(true)], ['Close without saving', () => leave(false)], ['Keep running', () => dismiss()]],
  reset: () => ['Reset all portfolios?', 'You and the five bots go back to $100,000 and open positions close. Evolved settings, trade history and preferences stay.', ['Keep trading', () => dismiss()], ['Reset portfolios', resetAll]],
  wipe: () => ['Delete all local data?', 'Your Gemini key, preferences, all six portfolios, the trade history and saved news leave this PC. This cannot be undone.', ['Keep my data', () => dismiss()], ['Delete everything', wipeAll]],
  wiping: () => ['Deleting your data', 'This takes a few seconds.'],
  wiped: () => ['Everything was deleted', S.said, ['Set up again', async () => { await call('save_look', { language: S.look.language }); location.reload(); }]], // in the same language
  kept: () => ['Not everything was deleted', S.said, ['Try again', wipeAll], ['Close', () => dismiss()]],
  unkey: () => ['Remove the API key?', 'The bots stop reading the news until you add a key again. Everything else stays.', ['Keep the key', () => dismiss()], ['Remove key', removeKey]],
  offline: () => ['The connection is gone', 'Trading is paused. No bot opens or closes anything, and it goes on by itself as soon as prices are back.', null, ['Close TradeBot0', () => open('exit')]]
};
/* Closes what is on top, unless it has to be answered */
function dismiss() { if (['wiping', 'wiped', 'offline'].includes(S.open)) return; if (S.open === 'exit') call('cancel_shutdown_prompt'); stepBack(); }
function question(name) {
  const [key, text, yes, other, last] = QUESTIONS[name](), title = tr(key);
  return sheet('section.v.dialog.ask.in', { key: 'ask-' + name, leave: true, role: 'alertdialog', 'aria-modal': 'true', 'aria-label': title, tabindex: -1, ref: focusIn }, h('h2', null, title), h('p.m', null, text === S.said ? heard(text) : tr(text)), yes && h('button.b.p.h3', { onclick: yes[1] }, tr(yes[0])), other && h('button.b.f.h3', { onclick: other[1], style: 'color:var(--down)' }, tr(other[0])), last && h('button.b.h3.last', { onclick: last[1] }, tr(last[0])));
}
/* Without saving, Python also takes back whether the user has joined the bots */
async function leave(save) { clearInterval(poll.timer); clearTimeout(look.timer); set({ open: '' }); if (save) await call('save_look', S.look); call('shutdown', save); }
async function resetAll() { clear(); const state = await call('reset_arena'); announced = null; accept(state); }
async function wipeAll() {
  set({ open: 'wiping' }); clearInterval(poll.timer);
  const answer = await call('delete_all_local_data') || SILENT;
  if (!answer.ok) startPolling();
  set({ open: answer.ok ? 'wiped' : 'kept', said: answer.message || answer.error });
}

function seatDetails() {
  const row = rows().find((r) => r.id === S.seat) || rows()[0], { color } = SEATS[row.id], name = titleOf(row.id), you = row.id === 'you', place = placeOf(row.id), fills = D.fills.filter((f) => f.seat === row.id);
  const facts = [['Position', row.side ? tr(row.side > 0 ? 'Long {0}' : 'Short {0}', eth(row.qty)) : tr('None')], ['Open result', row.side ? dollars(row.unrealized_pnl) : tr('None')], ['Trades won', row.closed_trades ? num(row.win_rate_pct, 0) + '%' : tr('None yet')], ['Worst drop', num(row.max_dd_pct, 1) + '%'], ['Sharpe', row.closed_trades ? num(row.sharpe) : tr('None yet')]];
  const genes = you ? houseRules() : Object.entries(row.settings).filter(([key]) => GENES[key]).map(([key, v]) => [GENES[key][0], GENES[key][1](v)]);
  /* It folds back into the card of the seat that is shown at the end */
  const home_ = () => { const card = !DIALOGS[S.open] && cardOf(S.seat); return card && !calm() ? { box: card.getBoundingClientRect() } : true; };
  return dialog('details', name, { class: 'o v dialog details' + (S.unfold ? '' : ' in'), from: S.unfold, leave: home_ },
    h('div.rb', null, h('div.r.in1.picks', null, [...ranked().filter((r) => r.id !== 'you'), !locked() && D.you].filter(Boolean).map((r) => h('button.b.r.w', { key: r.id, 'aria-pressed': String(r.id === row.id), 'aria-label': nameOf(r.id), onclick: () => set({ seat: r.id }) }, bead(r.id), h('span', null, titleOf(r.id))))), shut()),
    h('div.dp', null, chartOf(row, color, { class: 'a', role: 'img', 'aria-label': tr('Equity over time') }, '.24', 2.5), h('div.rb.on', null, h('div', null, h('h2.h1', null, name), h('div.sum', null, digits('$' + num(row.equity), { key: row.id }))), h('div.e', null, h('div.back', { style: 'color:' + tone(row.roi_pct) }, digits(percent(row.roi_pct), { key: row.id })), place ? tr('{0} of {1}, {2}', place, field().length, lever(row.leverage)) : lever(row.leverage)))),
    h('div.v.fill', { swap: row.id }, h('div.facts5', null, facts.map(([key, v]) => h('div', { key }, h('div.m', null, tr(key)), h('div.val', null, v)))),
      h('div.twocol', null, h('div', null, h('h3.h3', null, you ? tr('Your limits, same as the bots') : tr('Settings, generation {0}', row.generation)), genes.map(([key, v]) => h('div.rb.ln.gene', { key }, h('span.m', null, tr(key)), h('span.w', null, v)))),
        h('div.v', { style: 'min-height:0' }, h('h3.h3', null, tr('Trades')), h('div.sc.fill', { tabindex: 0, 'aria-label': tr('Trades of this seat'), key: row.id }, fills.length ? fills.map((f) => { const w = fillWords(f); return h('div.r.ln.fillrow', { key: f.seq }, h('span.m', null, f.time.slice(0, 5)), h('span', { style: 'flex:1' }, w.act, h('span.m.s', null, w.why)), num(f.price), h('span.w.e', { style: 'color:' + w.color }, w.result)); }) : h('p.m', { style: 'padding:10px 0' }, tr('No trades yet.')))))));
}

/* --- Settings and first start ------------------------------------------------------------------------------ */

/* A key is tested when the user says so, and saved once it works. Nothing is asked, and nothing goes on, by itself. */
const KEY_WORDS = { checking: 'Asking Google whether it works', good: 'It works. TradeBot0 can read the news' };
async function aboutKey(name, ...args) {
  if (S.busy) return;
  set({ busy: 'key', keySaid: { state: 'checking' } });
  const answer = await call(name, ...args) || SILENT;
  S.busy = '';
  if (answer.ok) await readSetup();
  const here_ = S.open === 'settings' || S.page === 'key'; // whoever has left meanwhile does not find an old answer later on
  set({ keySaid: !here_ ? null : answer.ok ? { state: 'good' } : { state: 'bad', text: answer.error }, ...(answer.ok && { key: '', changing: false, bare: false }) }); // it is saved: nothing of it stays on the page
  if (answer.ok && S.page === 'key') setTimeout(() => S.page === 'key' && document.querySelector('.first .cta').focus());
}
const saveKey = () => { if (S.key.trim()) aboutKey('save_key', S.key.trim()); };
async function pasteKey() { const answer = await call('paste_key') || SILENT; set(answer.ok ? { key: answer.key, keySaid: null } : { keySaid: { state: 'bad', text: answer.error } }); }
async function removeKey() { const answer = await call('remove_api_key'); await readSetup(); stepBack({ settings: 'ai', changing: false, keySaid: answer && answer.ok ? { state: '', text: 'The key was removed' } : { state: 'bad', text: (answer && answer.error) || 'The key could not be removed' } }); }
/* What came of a test, or else what there is to know */
function keySays(otherwise) {
  const { state, text } = S.keySaid || {}, words = text ? heard(text) : state ? tr(KEY_WORDS[state]) : otherwise;
  return h('div.r.says', { role: 'status', swap: words, style: `color:${{ good: 'var(--up)', bad: 'var(--down)' }[state] || 'var(--muted)'}` }, { good: 1, bad: 1 }[state] && icon(state === 'good' ? 'check' : 'close', 20), h('span', null, words));
}
const testing = () => tr(S.busy === 'key' ? 'Testing' : 'Test');
const freeKey = () => h('button.b.w.link', { type: 'button', onclick: () => call('open_external_url', LINKS.key) }, tr('Get a free key'), icon('link', 16));
/* A place for a key, and the buttons to paste and to test it */
const keyEntry = (hint, otherwise) => [
  h('div.secret', { key: 'field' }, h('input.in1', { id: 'gemini-key', type: S.bare ? 'text' : 'password', value: S.key, placeholder: hint, 'aria-label': tr('Gemini API key'), autocomplete: 'off', spellcheck: 'false', readonly: S.busy === 'key', oninput: (e) => set({ key: e.target.value, keySaid: null }) }),
    S.key && h('button.b.c.inh', { key: 'bare', leave: true, type: 'button', 'aria-label': tr(S.bare ? 'Hide the key' : 'Show the key'), tip: tr(S.bare ? 'Hide the key' : 'Show the key'), onclick: () => set({ bare: !S.bare }) }, icon(S.bare ? 'hidden' : 'eye', 20))),
  h('div.halves', { key: 'halves' }, h('button.b.f.h3', { type: 'button', onclick: pasteKey, disabled: !!S.busy }, tr('Paste')), h('button.b.f.h3', { disabled: !S.key.trim() || !!S.busy }, testing()),
    S.changing && h('button.b.f.h3', { key: 'cancel', type: 'button', onclick: goBack }, tr('Cancel'))),
  keySays(otherwise)
];
/* The key in the settings: the one that is saved, how it does and what can be done with it, or a place for a new one */
const keyless = () => !S.setup.gemini_key_configured || S.changing;
function keySettings() {
  const trouble = D ? troubleWith(D.ai) : '', online = D && D.ai.online;
  return h('div.well.keys', { grows: true }, h('form.v', { onsubmit: (e) => { e.preventDefault(); saveKey(); } }, !keyless() ? [
    h('div.r', { key: 'saved' }, light(trouble), h('span.h3.grow', null, tr('Key saved')), !trouble && h('span.m', null, tr(online ? 'Connected' : 'Not connected'))), // else the line below tells what is wrong
    keySays(trouble || (online ? tr('{0} reads the news with it', modelName(D.ai.model_in_use)) : tr('Windows keeps it encrypted on this PC'))),
    h('div.halves', { key: 'what' }, h('button.b.f.h3', { type: 'button', disabled: !!S.busy, onclick: () => aboutKey('test_key') }, testing()), h('button.b.f.h3', { type: 'button', disabled: !!S.busy, onclick: () => set({ changing: true, key: '', keySaid: null }) }, tr('Change#key')), h('button.b.f.h3', { type: 'button', disabled: !!S.busy, onclick: () => open('unkey'), style: 'color:#FFB79C' }, tr('Remove')))
  ] : keyEntry(tr('Paste a key'), tr('It is saved as soon as a test shows that it works'))));
}

/* The background: by day, by night, or as the sun stands. The names are those of its small pictures. */
const night = () => S.look.sky === 'auto' ? daylight.night() : S.look.sky === 'dark' ? 1 : 0;
function skies() {
  const { city, rise, set: down } = daylight.today();
  return [h('div.skies', null, [['light', 'Light', tr('For a lit room')], ['dark', 'Dark', tr('Easier on the eyes at night')], ['auto', 'Auto', rise && down ? tr('Sunrise\u00a0{0}, sunset\u00a0{1}', rise, down) : tr('Follows the sun')]]
    .map(([sky, name, text]) => h('button', { key: sky, 'aria-pressed': String(S.look.sky === sky), onclick: () => look({ sky }) }, h('span.sample.' + sky), h('span.h3', null, tr(name)), h('span.m.s', null, text)))),
  h('p.m.s.sunny', null, city ? tr('Auto follows the sun over {0}, the city of your Windows time zone', heard(city)) : tr('Auto follows the time zone set in Windows'))];
}

const line = (title, text, end, first) => h('div.rb.line', { class: `rb line${first ? '' : ' ln'}` }, h('div', null, h('div.h3', null, title), h('div.m', null, text)), end);
const small = (text, onclick, more) => h('button.b.f.h3.small', { onclick, ...more }, text);
const DOCS = [['privacy', 'Privacy policy'], ['terms', 'Terms'], ['licenses', 'Licenses']];
async function readDoc(name) { const answer = await call('get_legal_doc', name, S.look.language); set({ doc: { title: DOCS.find(([key]) => key === name)[1], text: answer && answer.ok ? answer.content : tr('This text could not be opened.') } }); }

const listen = (language) => { speak(language); sky.ariaLabel = tr('ETH/USD price chart'); };
/* Another language: the whole page fades over into it, and Python and Gemini go on in it */
const TONGUES = { en: 'Default#language', 'zh-Hant': 'Traditional Chinese', 'zh-Hans': 'Simplified Chinese' };
async function talk(language) {
  if (language === S.look.language) return;
  const turn = () => { listen(language); articles.clear(); picture.forget(); set({ look: { ...S.look, language } }); };
  if (calm() || !document.startViewTransition) turn(); else await document.startViewTransition(turn).updateCallbackDone; // it takes a picture of the page first
  clearTimeout(look.timer); await call('save_look', S.look);
  if (S.view === 'news' && S.story) readArticle(S.story);
}

const PAGES = {
  ai: () => [h('h3.h1', null, 'Gemini'),
    h('div', null, h('div.rb.key', null, h('div.h3', null, tr('Gemini API key')), keyless() && freeKey()), h('div.m', null, tr('Optional. Lets TradeBot0 read the news. Windows encrypts it on this PC')), keySettings()),
    h('div.v', { style: 'gap:4px' }, h('div.h3', { style: 'margin-bottom:6px' }, tr('Model')), MODELS.map(([id, name, text]) => h('button.b.rb.model', { key: id, 'aria-pressed': String(S.setup.gemini_model === id), onclick: () => savePrefs(id) }, h('span.w', null, name), h('span.m', null, tr(text)))),
      h('div.m.s', { style: 'padding:6px 16px 0' }, tr('When its free requests run out, {0} takes over', MODELS[2][1]))),
    line(tr('Load articles ahead of time'), tr('Opens faster, uses more of your Gemini quota'), toggle(tr('Load articles ahead of time'), S.setup.load_articles_ahead, () => savePrefs(null, !S.setup.load_articles_ahead)), true)],
  look: () => [h('h3.h1', null, tr('Appearance')), h('div', null, h('div.h3', { style: 'margin-bottom:12px' }, tr('Background')), skies())],
  language: () => [h('h3.h1', null, tr('Language')),
    h('div.v', { style: 'gap:4px' }, LANGUAGES.map(([id, name]) => { const note = tr(TONGUES[id]); return h('button.b.rb.model', { key: id, 'aria-pressed': String(S.look.language === id), onclick: () => talk(id) }, h('span.w', { lang: id }, name), note !== name && h('span.m', null, note)); })),
    h('p.m', null, tr('With a Gemini key, headlines and articles follow too. Without one, headlines stay in English.'))],
  data: () => S.doc ? [h('div.r', { style: 'gap:10px' }, h('button.b.f.c.round', { 'aria-label': tr('Back'), tip: [tr('Back'), 'Esc'], onclick: goBack }, icon('right', 18, { style: 'transform:scaleX(-1)' })), h('h3.h1', null, tr(S.doc.title))), h('div.sc.doc.fill', { tabindex: 0, key: S.doc.title }, markdown(S.doc.text))]
    : [h('h3.h1', null, tr('Data and legal')), h('div', null, line(tr('Reset portfolios'), tr('Back to $100,000 each. Keeps evolved settings and history'), small(tr('Reset'), () => open('reset')), true), line(tr('Delete all local data'), tr('Key, settings, portfolios, history and saved news'), small(tr('Delete all'), () => open('wipe'), { style: 'color:#FFB79C' })),
      h('div.r.ln.docs', null, DOCS.map(([key, name]) => h('button.b.w', { key, onclick: () => readDoc(key) }, tr(name))), h('button.b.w', { onclick: () => call('open_external_url', LINKS.issues) }, tr('Report a problem'))), h('div.m.s', { style: 'padding:6px 14px 0' }, tr('Version {0}', String(S.setup.version || '').replace(/^V/, ''))))]
};
async function savePrefs(model, ahead = null) { const answer = await call('update_ai_preferences', model, ahead); if (answer && answer.ok) Object.assign(S.setup, answer); else say('you', tr('Not saved'), heard((answer || SILENT).error)); draw(); }
const settings = () => dialog('settings', tr('Settings'), null, h('div.v.tabs', null, h('h2.h1', null, tr('Settings')), [['ai', 'Gemini'], ['look', tr('Appearance')], ['language', tr('Language')], ['data', tr('Data and legal')]].map(([key, name]) => h('button.b.w', { key, 'aria-pressed': String(S.settings === key), onclick: () => set({ settings: key, doc: null, changing: false, key: '', keySaid: null }) }, name))), h('div.v.inh.page', { key: S.settings }, shut(), h('div.sc.v.fill', { key: S.doc ? 'doc' : 'page' }, PAGES[S.settings]())));

/* A field to search in. Once something stands in it, it makes way on the right for a button that empties it; Esc does the same. */
const searchField = (words, hint, find, props, more) => h('div.r.search', { ...props, class: 'r search ' + ((props || {}).class || '') + (words ? ' filled' : '') }, h('label', null, icon('find', 18), h('input.in1', { value: words, placeholder: hint, 'aria-label': hint, oninput: (e) => find(e.target.value), ...more,
  onkeydown: (e) => { if (e.key === 'Escape' && words) { e.preventDefault(); e.stopPropagation(); find(''); } else if (more && more.onkeydown) more.onkeydown(e); } })),
  h('button.b.f.c', { 'aria-label': tr('Clear the search'), tip: [tr('Clear the search'), 'Esc'], inert: !words, onclick: (e) => { find(''); e.currentTarget.parentElement.querySelector('input').focus(); } }, icon('close', 16)));

/* Everything the app can do: [id, name, key, what to do, whether it opens something over the finder, which is there again afterwards] */
const COMMANDS = () => [
  ['trade', 'Trade', 'T', () => newOrder()], ['pause', 'Pause or resume quotes', 'Space', togglePause], ['evolution', 'Evolution', 'E', () => open('evolution'), true],
  S.look.compete ? ['rank', 'Leave the ranking', 'C', () => rank(false)] : locked() ? ['rank', 'Compete with the bots', 'C', join] : ['rank', 'Enter the ranking', 'C', () => rank(true)],
  ['arena', 'Go to Arena', '1', () => visit('arena')], ['news', 'Go to News', '2', () => visit('news')], ordering() ? ['fit', S.look.fit_ticket ? 'Focus on the candles' : 'Fit this order on the chart', 'F', () => look({ fit_ticket: !S.look.fit_ticket })] : ['fit', S.look.fit_orders ? 'Focus on the candles' : 'Fit every order on the chart', 'F', () => look({ fit_orders: !S.look.fit_orders })],
  ['alone', S.scene === 'alone' ? 'Show everything' : 'Show only the chart', 'H', () => alone()], ['full', 'Full screen', 'F11', () => call('toggle_fullscreen')], ['reset', 'Reset portfolios', 'R', () => open('reset'), true], ['settings', 'Settings', 'S', () => open('settings'), true], ['exit', 'Save and exit', 'Alt F4', () => open('exit'), true]
];
function finder() {
  const words = S.find.trim().toLowerCase(), all = COMMANDS(), found = all.filter(([, name]) => `${tr(name)} ${name}`.toLowerCase().includes(words)), title = tr('Find a command'), recent = S.look.recent.map((id) => all.find((one) => one[0] === id)).filter(Boolean);
  const run = ([id, , , act, stays]) => { look({ recent: [...new Set([id, ...S.look.recent])].slice(0, 6) }); if (!stays) stepBack(); act(); };
  return dialog('finder', title, null, searchField(S.find, title, (find) => set({ find }), { class: 'big' }, { ref: (el) => setTimeout(() => el.focus()), onkeydown: (e) => { if (e.key === 'Enter' && !e.isComposing && found.length) run(found[0]); } }),
    /* Its place is always there, so nothing below it moves when the first one comes */
    h('div.recent', null, h('div.rb.s', null, h('span.m.w', null, tr('Recent searches')), recent.length > 0 && h('button.b.w.inh', { onclick: () => look({ recent: [] }) }, tr('Clear'))),
      h('div.r', { flip: true }, recent.map((one) => h('button.b.f.w', { key: one[0], tabindex: -1, onclick: () => run(one) }, tr(one[1]))), !recent.length && h('span.m', { key: 'none' }, tr('What you choose here can be found again in this place.')))),
    h('div.sc.v.fill', { flip: true, style: 'gap:2px' }, found.map((one) => h('button.b.rb.command', { key: one[2], onclick: () => run(one) }, tr(one[1]), h('kbd', null, one[2] === 'Space' ? tr(one[2]) : one[2]))), !found.length && h('p.empty', { key: 'none' }, tr('No command matches.'))));
}

/* The way in: the sun rises while the app gets ready, and stops where the chart shows the newest price */
function welcome() {
  const start = S.page === 'start', key = S.page === 'key', good = S.setup.gemini_key_configured && !S.key.trim(); // tested, and saved for that reason
  return h('main.view.welcome.in', { key: 'welcome', leave: true, class: 'view welcome in' + (S.backward ? ' backward' : '') },
    start ? h('div.words.in', { key: 'start', leave: true }, h('div.name', null, 'TradeBot0'), h('div.r.step', null, h('span.w', { role: 'status' }, digits(S.share + '%')), h('span', { swap: S.step }, tr(S.step))))
      : h('div.words.turn', { key: S.page, leave: true }, h('p.m', null, tr('{0} of {1}#step', key ? 1 : 2, 2)), h('h1', null, tr(key ? 'Should the bots read the news?' : 'How should it look?')), h('p.sub', null, tr(key ? 'With a Gemini key, TradeBot0 reads the headlines and stops trades that go against strong news. Without one, the bots trade on prices alone.' : 'You can change it at any time in Settings.'))),
    !start && pane('section.a.first.in', GLASS.first, { key: 'first', leave: true, grows: true, 'aria-label': tr('First start') }, h('div.steps', null, key
      ? h('form.v.turn', { key: 'key', leave: true, onsubmit: (e) => { e.preventDefault(); if (good) turn('look', e.submitter); else saveKey(); } }, h('div.rb', null, h('label.h1', { for: 'gemini-key' }, tr('Gemini API key')), freeKey()),
        h('div.v.entry', null, keyEntry(tr(good ? 'Key saved' : 'Paste a key'), tr(good ? 'A key is saved' : 'Windows encrypts it on this PC. You can change it later in Settings'))),
        h('button.b.p.cta', { type: 'button', disabled: !good || !!S.busy, onclick: (e) => turn('look', e.currentTarget) }, tr('Next')), !good && h('button.b.h3.last.inh', { key: 'without', type: 'button', onclick: (e) => withoutKey(e.currentTarget), disabled: !!S.busy }, tr('Go on without a key')))
      : h('div.v.turn', { key: 'look', leave: true }, h('div.h1', null, tr('Background')), h('div', null, skies()), h('button.b.p.cta', { onclick: (e) => { turn('start', e.currentTarget); begin(); } }, tr('Start trading')), h('button.b.h3.last', { onclick: goBack }, tr('Back'))))));
}
/* Another step of the first start. The next one comes from the right and the one before from the left, line by line, and light and a wave
 * run out over the sea from the button that was pressed. */
let ring = null;
function turn(page, button) {
  if (button && !calm()) { const r = button.getBoundingClientRect(); ring = { x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2, began: performance.now() }; }
  set({ page, backward: !button, keySaid: null });
}
async function withoutKey(button) { set({ busy: 'key' }); const answer = await call('continue_without_key') || SILENT; S.busy = ''; if (answer.ok) turn('look', button); else set({ keySaid: { state: 'bad', text: answer.error } }); }

/* How high the sun is, how dark the look, where it stands, how much of this sky covers the chart, and
 * how far its light reaches over the water, candle by candle. */
let sun = [0.22, 0, 0.713, 1, 0], sunGoal = '', stopSun = () => {};
/* During the first start it stands between the words and the pane, however small the window is */
const between = () => Math.min(0.518, 0.941 - (Math.min(560, innerWidth * 0.42) + Math.max(34, innerHeight * 0.057) + 28) / innerWidth);
function dawn(pen) {
  if (!sun[3]) return;
  sunrise(pen, { sea: pen.h * 0.647, r: Math.max(34, pen.h * 0.057), climb: pen.h * 0.296, x: pen.w * sun[2] }, ...sun.slice(0, 2), sun[3], sun[4]);
  const age = ring ? (performance.now() - ring.began) / 1000 : 9, fade = Math.exp(-age * 2.9) * (1 - age / 2), far = 1500 * (1 - Math.exp(-age * 1.7));
  if (age > 2) return;
  pen.wave(ring.x, ring.y, far, 20 * fade); pen.above();
  pen.light(ring.x, ring.y, 190 + far * 0.7, 40 + far * 0.34, blend('#FFE2B4', '#CFE0FF', sun[1]), 0.55 * fade);
}
function moveSun() {
  const start = S.page === 'start', inside = S.page === 'arena', way = start || inside, to = [way ? 0.22 + S.share * 0.0078 : S.page === 'key' ? 0.36 : 0.66, night(), way ? 0.713 : between(), inside ? 0 : 1, way ? S.share / 100 : 1], from = sun;
  if (!S.page || to.join() === sunGoal || inside && !sun[3]) return;
  sunGoal = to.join(); stopSun();
  stopSun = tween((k) => { sun = from.map((v, i) => v + (to[i] - v) * k); picture.refresh(); });
}

/* --- The page ------------------------------------------------------------------------------------------------- */

const app = document.getElementById('app'), sky = document.getElementById('sky');
let chartEl = null, queued = false;
const narrow = window.matchMedia('(max-width: 1299px), (max-height: 779px)');
const isNarrow = () => narrow.matches;
const DIALOGS = { seat: seatDetails, settings, find: finder, ...Object.fromEntries(Object.keys(QUESTIONS).map((name) => [name, () => question(name)])) };

function measure() {
  if (S.view !== 'arena' || !chartEl || !chartEl.isConnected) return false;
  const r = chartEl.getBoundingClientRect(), wide = innerWidth >= 1560, before = JSON.stringify(room), stage = onStage(), large = S.scene === 'alone' || stage;
  /* The controls below the chart, and how far away the foot of the window is. They stand there next to an order, and go with the chart. */
  const bar = chartEl.nextElementSibling, foot = [innerWidth < 1240 ? 16 - bar.offsetLeft : 0, innerHeight - 16 - bar.offsetHeight - bar.offsetTop, 0, 1000, swing];
  const right = S.scene === 'alone' ? innerWidth - Math.max(96, innerWidth * 0.085) : stage ? innerWidth - orderWidth() - 172 : r.right - (wide ? 140 : 132); // the newest price stands there, and leaves room to the panel or the window beside it
  const bottom = stage ? innerHeight - bar.offsetHeight - 70 : S.scene === 'alone' ? innerHeight - Math.max(64, innerHeight * 0.1) : r.bottom - (wide ? 36 : 42), beside = wide && !large;
  room = { left: r.left, right, top: r.top + (wide ? 44 : 24), bottom, wide, foot: foot.join() === room.foot.join() ? room.foot : foot };
  chart.resize({ left: room.left, right, top: room.top, bottom, timesFrom: room.left + (beside ? bar.firstChild.offsetWidth + 56 : 0), times: bottom + (beside ? 72 : 30), timesShared: innerWidth >= 1660 && !large, slack: wide ? 26 : 6, close: stage ? 1.5 : 1 });
  return JSON.stringify(room) !== before;
}

function paint() {
  queued = false;
  const ready = D && S.page === 'arena', modal = ready && DIALOGS[S.open];
  if (ready) drawChart();
  render(app,
    h('div.shell', { key: 'shell', inert: !!modal || staged() }, ready && [frame(), S.view === 'news' ? news() : arena(), S.scene === 'order' && orderPanel(), S.open === 'evolution' && evolution(), !S.scene && S.open !== 'seat' && toast()]),
    ready && joining() && plates(), ready && S.won && cry(WON, 'beside', `top:${chart.price[1] < 300 ? chart.price[1] + 60 : chart.price[1] - 230}px`),
    S.page && S.page !== 'arena' && welcome(),
    modal && h('button.a.scrim.in', { key: 'scrim', leave: true, 'aria-label': tr('Close'), tabindex: -1, onclick: () => dismiss() }),
    modal && modal());
  document.body.classList.toggle('still', S.scene === 'alone' && !S.awake);
  moveSun(); picture.look();
  if (ready && measure()) draw(); // the room for the chart is known only once the page is laid out
}
/* Several changes in a row are painted once */
function draw() { if (!queued) { queued = true; queueMicrotask(paint); } }

/* --- News from Python -------------------------------------------------------------------------------------------- */

const LISTS = ['candles', 'candles_5m', 'candles_15m', 'fills', 'events'];
let missed = false, offlineFor = 0;

/* The answer to a poll leaves out the lists that did not change, and of a chart it has only the running candle. An
 * action answers with everything. Python does not know which of the two came last, so the next poll asks for all. */
function accept(state) {
  if (!state || !state.quote) return false;
  if (D) for (const name of LISTS) if (!state[name]) state[name] = state.running && state.running[name] ? [...D[name].slice(0, -1), state.running[name]] : D[name];
  missed = !state.running;
  D = state;
  if (S.page === 'arena') {
    announce(); readAhead();
    offlineFor = D.market_online || D.paused ? 0 : offlineFor + 1;
    if (isOffline() && !S.open) open('offline');
    else if (!offlineFor && S.open === 'offline') stepBack();
    else if (!offlineFor) S.way = S.way.filter((place) => place.open !== 'offline'); // under another question
    /* The position ended by itself, or a waiting order became one */
    if (S.scene === 'order' && S.ticket.held !== D.you.side) { if (S.ticket.held) back(); else S.ticket = ticketNow(); }
    if (D.is_bootstrapped && !D.live_orders_enabled && !accept.starting) { accept.starting = true; call('start_live_trading').then((s) => { accept.starting = false; accept(s); }); }
  }
  draw();
  return true;
}

async function poll() {
  if (poll.busy || document.hidden && S.page === 'arena') return;
  poll.busy = true;
  missed = !accept(await call('get_state_delta', missed || !D));
  poll.busy = false;
}
function startPolling() { clearInterval(poll.timer); poll.timer = setInterval(poll, 1000); poll(); }

/* One of each kind of drawing that the arena and its windows are made of */
const kinds = () => [
  choice('', 1, [[1, '1'], [2, '2']], null, { class: 'sg grip' }),
  h('div.g.seat', null, chartOf({ equity: 2, curve: [1, 3] }, SEATS.you.color, { class: 'a curve' }, '.2', 2), h('i.a.pick', { style: 'opacity:1;--c:#fff' }), h('div.v.body.veiled', null, '0'), h('div.v.body', null, bead('you', 30), h('div.lane', null, h('i.bb')), h('div.deal', null, h('button.se', null, '1'), h('button.bu', null, '2')))),
  h('div.g', null, h('div.sc', null, choice('', 1, [[1, '1'], [2, '2']]), toggle('', true), h('button.ck', { 'aria-checked': 'true' }, icon('check')), h('button.b.f', null, icon('find'), digits('0')), h('button.b', { 'aria-pressed': 'true' }, '0'), h('span.tb', null, h('i.bb')), h('button.hd', null, '0'))),
  sheet('div.toast', { style: 'position:relative;left:0;top:0;width:383px;height:174px' }, h('div.sc', null, h('div.well', null, '0'), h('div.nf', null, '0'), h('button.b.p.cta', null, '0'), h('input.in1')))
];

/* The start: how far the app is, from what Python reports */
function begin() {
  set({ page: 'start', share: Math.max(S.share, 4) });
  startPolling();
  const from = Date.now(), check = setInterval(() => {
    const online = D && D.quote.price > 0, booted = D && D.is_bootstrapped, late = Date.now() - from > 15000;
    const [goal, step] = booted && (online || late) ? [100, 'Bringing back your six seats'] : online ? [82, 'Reading 95 days of prices'] : [34, 'Connecting to live prices'];
    set({ share: Math.min(goal, S.share + (goal === 100 ? 9 : 2)), step });
    if (S.share < 100) return;
    clearInterval(check);
    setTimeout(() => { S.page = 'arena'; accept(D); }, calm() ? 0 : 420);
  }, 60);
}

async function readSetup() { const s = await call('get_setup_status'); if (s && s.status === 'ok') { S.setup = s; Object.assign(S.look, s.look); listen(S.look.language); } return s; }
async function boot() {
  if (boot.done) return;
  boot.done = true;
  const [s] = await Promise.all([readSetup(), rehearse(kinds())]);
  if (s && s.status === 'ok' && !s.onboarding_completed) set({ page: 'key' }); else begin();
}

/* Python asks before the window closes */
window.promptShutdownSave = () => { if (D && S.page === 'arena') open('exit'); else leave(true); };

/* --- Keys, pointer, window size --------------------------------------------------------------------------------------- */

window.addEventListener('keydown', (e) => {
  const backward = e.key === 'Escape' || e.key === 'BrowserBack' || e.altKey && e.key === 'ArrowLeft';
  if (backward) e.preventDefault();
  if (backward && S.page === 'look') return goBack();
  if (S.page !== 'arena' || !D) return;
  if (staged()) { e.preventDefault(); return skip(); }
  if (backward) return goBack();
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); return S.open === 'find' ? dismiss() : DIALOGS[S.open] || open('find', { find: '' }); }
  if (e.key === 'F11') { e.preventDefault(); call('toggle_fullscreen'); return; }
  if (e.ctrlKey || e.altKey || e.metaKey || DIALOGS[S.open] || e.target.closest('input') || (e.key === ' ' && e.target.closest('button'))) return;
  const command = COMMANDS().find(([, , key]) => key.toLowerCase() === (e.key === ' ' ? 'space' : e.key.toLowerCase()));
  if (command) { e.preventDefault(); command[3](); }
});
/* The buttons for back and forward of a mouse. The browser would leave the page with them. */
for (const name of ['mousedown', 'mouseup']) window.addEventListener(name, (e) => {
  if (e.button < 3) return;
  e.preventDefault();
  if (name === 'mouseup' && e.button === 3) { if (D && S.page === 'arena' && staged()) skip(); else goBack(); }
});
app.addEventListener('pointermove', (e) => {
  if (!D || S.page !== 'arena' || S.view !== 'arena' || !chart.ready || S.scene && S.scene !== 'order') return;
  const over = !e.target.closest('button, .g, .head') && e.clientX > room.left && e.clientX < room.right + 6 && e.clientY > room.top - 40 && e.clientY < room.bottom + 40 && !S.open, bar = over ? chart.barAt(e.clientX) : null;
  if ((bar && bar.t) !== (S.hover && S.hover.t)) set({ hover: bar || null });
});
window.addEventListener('pointermove', stir);
/* The second click of a double click that closed something was not meant for what lies below */
window.addEventListener('click', (e) => { if (D && S.page === 'arena' && staged()) { e.stopPropagation(); skip(); } else if (e.detail > 1 && performance.now() - left < 500) { e.stopPropagation(); e.preventDefault(); } }, true);
app.addEventListener('pointerleave', () => { if (S.hover) set({ hover: null }); });
window.addEventListener('resize', draw);
narrow.addEventListener('change', draw);
document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
document.fonts.ready.then(picture.forget);

picture.show(sky, (pen) => { if (sun[3] < 1) { chart.paint(pen); clash(pen); fly(pen); } }, dawn);
if (window.pywebview && window.pywebview.api) boot(); else { window.addEventListener('pywebviewready', boot); setTimeout(boot, 2500); }
