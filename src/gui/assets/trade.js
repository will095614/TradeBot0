/* Trading by hand and how it is staged: the scenes, the order next to the chart, and the way of a trade
 * into the market. app.js explains S and D and draws the page around this. */
'use strict';

/* --- Scenes ------------------------------------------------------------------------------ */

/* S.scene says what has the window to itself; everything else is outside, each part over its nearest side.
 * '': the arena with all its parts. 'alone': the chart. 'rush' and 'clash': the user joins the bots.
 * 'order': the chart, larger, with the order next to it. 'sent': the order is on its way.
 * 'home': the chart goes back to its place, and then the other parts do. */
let cues = [], began = 0;
const cue = (ms, act) => cues.push(setTimeout(act, calm() ? 0 : ms));
/* ms and shape: how long the chart takes to its new place, and how it moves (see tween) */
function scene(name, more, ms = 640, shape_) {
  cues.forEach(clearTimeout); cues = []; began = performance.now();
  if (ms) chart.take(ms, shape_);
  if (S.dragging) chart.hold(false);
  set({ scene: name, hover: null, dragging: '', ...(name && { shrink: null }), ...more });
  if (!name && !S.toast) nextToast(); // what happened meanwhile
}
const joining = () => S.scene === 'rush' || S.scene === 'clash', ordering = () => S.scene === 'order' || S.scene === 'sent';
const onStage = () => joining() || ordering();
const staged = () => joining() || S.scene === 'sent' || S.scene === 'home'; // plays by itself
/* The arena comes back. shrink: the pane that turns into the card of the user */
function home(ms = 900, wait = 260, shape_, shrink = null) {
  scene('home', { ticket: null, typing: null, said: '', first: false, won: false, shrink }, ms, shape_);
  cue(wait, () => scene('', {}, 0));
}
/* Return: the order shrinks back into the card */
function back() { const panel = document.querySelector('.order'); home(1000, 440, swing, panel && !calm() ? shape(panel) : null); }
/* A click or a key takes the short way. The second half of a double click does not. */
function skip() {
  if (performance.now() - began < 500) return;
  if (joining()) enter();
  else { land(); home(640, 0); }
}

/* --- Joining the bots ---------------------------------------------------------------------- */

/* The first time since the start the arena leaves, and two panes of glass race toward each other. Where they meet, light breaks out and a
 * wave runs through the picture, all of it slower than life. Then the candles come from the left and the order from the right: the first
 * trade is what takes the user into the ranking.
 * Later the card simply grows into the order, as Return shrinks it back. */
const TOUCH_MS = 1100, STAY_MS = 2600, SLOW = 0.5;
const WON = ['You\u2019re in', 'Six seats, one market. May the best trader win.'], MOVE = ['Your move', 'Open your first trade to take the sixth seat.'];
let clashed = 0, battled = false;

/* The seat of the user is covered until they join the bots for the first time. From then on it is theirs: whether they are ranked
 * is only a tick on it, and what they hold and own stays as it is. */
const locked = () => !S.look.seated && !D.you.side && !D.you.order && !D.you.closed_trades;
function join() {
  if (!locked() || S.scene && S.scene !== 'alone') return;
  const ticket = D.quote.price > 0 ? ticketNow() : null, first = !!ticket; // without a price they join, and trade later
  if (battled) return first ? grow({ ticket, first }) : look({ compete: true });
  Object.assign(S, { view: 'arena', open: '', side: false, way: [], seat: 'you', typing: null, said: '', first, ticket });
  if (calm() || !chart.ready) return enter();
  scene('rush', {}, 800);
}
/* The light starts when the panes really touch, however late the browser began to move them */
const touch = (e) => { if (e.animationName === 'rush' && S.scene === 'rush') cue(TOUCH_MS, () => { clashed = performance.now(); scene('clash', {}, 1300); cue(STAY_MS, enter); }); };
function enter() {
  clashed = 0; battled = true;
  if (!S.first) look({ compete: true });
  if (S.ticket) scene('order', { grow: [orderWidth() + 60, 0, 0, 1100] }, 1100); else home(1100, 420);
}

const cry = ([title, text], where, style) => h('div.a.v.c.cry', { key: title, class: 'a v c cry ' + where, role: 'status', leave: true, style }, h('div.shout', null, tr(title)), h('p.m', null, tr(text)));
function plates() {
  const five = ranked().filter((r) => r.id !== 'you'), large = Math.round(Math.min(60, innerWidth * 0.042)), money = (row) => '$' + num(row.equity, 0);
  return [cry(S.first ? MOVE : WON, 'middle'),
    pane('div.a.v.c.plate.five', GLASS.plate, { key: 'five', leave: [-innerWidth * 0.7, 0], onanimationstart: touch }, h('div.r.row5', null, five.map((r, i) => h('span.pop', { key: r.id, style: `--i:${i}` }, bead(r.id, large)))), h('div.h1', null, tr('Five bots')), h('div.m', null, tr('{0} leads with {1}', nameOf(five[0].id), money(five[0])))),
    pane('div.a.v.c.plate.one', GLASS.plate, { key: 'one', leave: [innerWidth * 0.7, 0] }, h('span.pop', { style: '--i:2' }, bead('you', large)), h('div.h1', null, tr('You')), h('div.m', null, tr('Start with {0}', money(D.you))))];
}

/* The same numbers every time, from 0 to 1, that look like chance */
const chance = (i, k = 1) => Math.abs(Math.sin((i + 1) * 12.9898 * k) * 43758.5453) % 1;
/* What the clash does to the picture: a flash, a wave, and sparks that fall into the water */
const SPARKS = Array.from({ length: 90 }, (_, i) => { const turn = chance(i) * 6.283, fast = 0.12 + chance(i, 6) ** 1.6 * 1.1; return [Math.cos(turn) * fast * 1.35, Math.sin(turn) * fast - 0.35 * chance(i, 2), 0.9 + chance(i, 3) ** 3 * 3.2, 0.7 + chance(i, 5) * 0.9]; });
function clash(pen) {
  const age = clashed ? (performance.now() - clashed) / 1000 * SLOW : 9;
  if (age > 1.7) return;
  const x = pen.w / 2, y = pen.h * 0.46, fade = Math.exp(-age * 2.6), jolt = 9 * Math.exp(-age * 9), light = blend('#FFE2B4', '#DCE8FF', night());
  pen.wave(x, y, 1500 * (1 - Math.exp(-age * 1.9)), 34 * fade, [Math.sin(age * 90) * jolt, Math.cos(age * 74) * jolt * 0.6]);
  pen.above();
  const flash = Math.exp(-age * 5.5), reach = pen.h * 0.6 * (1 - Math.exp(-age * 2.6));
  if (flash > 0.01) { pen.light(x, y, pen.w * 0.42, pen.h * 0.6, light, flash * 0.9); pen.light(x, y, 34 + 120 * age, pen.h * 0.75, [1, 1, 1, 1], flash); pen.light(x, y, pen.w * 0.5, 16, [1, 1, 1, 1], flash * 0.8); }
  for (const [vx, vy, r, life] of SPARKS) if (age < life) spark(pen, x + vx * reach, y + vy * reach + 330 * age * age, r, light, 1 - age / life);
  picture.refresh();
}
function spark(pen, x, y, r, color, alpha) { pen.box(x - r, y - r, r * 2, r * 2, color, alpha, r); if (r > 1.6) pen.light(x, y, r * 7, r * 7, color, alpha * 0.5); }

/* --- The way of a trade ----------------------------------------------------------------------- */

/* A bead leaves from where the trade was made, and the money goes with it as a crowd of drops, one for each $1,000. They
 * swim along the last candles to the newest one, below them when it is a buy and above them when it is a sale, and every candle they
 * pass gives way. Where they arrive the newest candle is pushed up or down, and the push runs back through the whole chart. When a
 * position is closed, the drops come back to the card. */
const flights = new Map(); // seat -> { from, to, side, value, out, part, after }
const FLY_MS = 1350, INTO = { 1: rgba('#86E6C6'), '-1': rgba('#FFB39A') };
const even = (x) => x;
const middle = (el) => { const r = (el || app).getBoundingClientRect(); return [(r.left + r.right) / 2, (r.top + r.bottom) / 2]; };

/* Nobody is on the way any more */
function land() { flights.clear(); chart.stir(0, 0); }
/* to: where it goes, asked at every step. out: from the chart to the card */
function launch(id, flight, done) {
  if (calm() || !chart.ready || S.view !== 'arena') return done && done();
  const drops = Math.max(10, Math.min(70, Math.round(flight.value / 1000)));
  Object.assign(flight, { part: 0, after: 0, drops: Array.from({ length: drops }, (_, i) => [chance(i), chance(i, 2), chance(i, 3)]) });
  flights.set(id, flight);
  tween((part) => {
    if (flights.get(id) !== flight) return;
    flight.part = part;
    if (!flight.out) chart.stir(along(flight, flight.to(), part, 0.05, 1)[0], part < 1 && !flight.waits ? flight.side * 46 * Math.max(0, part * 2 - 1) : 0);
    movePins(); picture.refresh();
    if (part < 1) return;
    if (!flight.out) chart.push(flight.side * (flight.waits ? 12 : 44 + Math.min(40, flight.value / 1500)));
    tween((after) => { flight.after = after; picture.refresh(); if (after === 1 && flights.get(id) === flight) flights.delete(id); }, 1100, 0, even);
    draw(); if (done) done();
  }, FLY_MS, 0, even);
}
/* Every trade is seen, whoever made it: the bead comes from the card of its seat */
function follow(f) {
  const { seat: id, side } = f, you = id === 'you', card = `.seat[data-id="${id}"]`, row = rows().find((r) => r.id === id), value = f.qty * f.price;
  if (S.view !== 'arena' || !chart.ready || (you && f.is_entry ? S.scene : S.scene && S.scene !== 'order')) return;
  if (f.is_entry) return launch(id, { from: middle(document.querySelector(card + ' .bd')), to: () => row.opened_at ? chart.trade({ id, at: row.opened_at, price: row.entry_price }) : chart.price, side, value });
  launch(id, { out: true, from: chart.price, to: () => middle(document.querySelector(you && S.scene === 'order' ? '.order .result' : card + ' .equity')), side: f.pnl < 0 ? -1 : 1, value });
  chart.push(-side * 16);
}
/* Where something that left at share a and arrives at share b is when this much of the flight has passed. bow: how far aside it swings. */
function along({ from: [x0, y0], side, out }, [x3, y3], part, a, b, bow = 0.5) {
  const u = Math.max(0, Math.min(1, (part - a) / (b - a))) ** 1.35, v = 1 - u, off = bow - 0.5;
  const [x1, y1, x2, y2] = out ? [x0 + off * 160, y0 - 150 + off * 120, x3 + off * 120, y3 - 190]
    : [(x0 + x3) / 2 + off * 220, side > 0 ? Math.max(y0, y3) + 130 + off * 130 : Math.min(y0, y3) - 330 + off * 200, x3 * 0.16 + off * 260, y3 + side * (230 + off * 180)];
  return [v ** 3 * x0 + 3 * v * v * u * x1 + 3 * v * u * u * x2 + u ** 3 * x3, v ** 3 * y0 + 3 * v * v * u * y1 + 3 * v * u * u * y2 + u ** 3 * y3];
}
/* The bead of a seat while it flies */
const aloft = (id) => { const f = flights.get(id); return f && !f.out && !f.waits && f.part < 1 ? [...along(f, f.to(), f.part, 0.05, 1), 1.7 - 0.7 * f.part] : null; };
function fly(pen) {
  if (flights.size && S.view !== 'arena') land();
  for (const flight of flights.values()) {
    const { side, part, after, drops, out, waits } = flight, goal = flight.to(), color = INTO[side];
    pen.above();
    if (part < 1) {
      drops.forEach(([p, q, r], i) => {
        const a = p * 0.24, b = 0.86 + q * 0.13, apart = 1 - (part - a) / (b - a), size = 1.8 + r * 2.8;
        if (part <= a || part >= b) return;
        const [x, y] = along(flight, goal, part, a, b, r), dx = (chance(i, 4) - 0.5) * 130 * apart, dy = (chance(i, 5) - 0.5) * 70 * apart, alpha = Math.min(1, (1 - apart) * 9);
        for (let k = 1; k < 4; k++) { const [x_, y_] = along(flight, goal, part - k * 0.009, a, b, r), s = size * (1 - k * 0.22); pen.box(x_ + dx - s, y_ + dy - s, s * 2, s * 2, color, alpha * (0.5 - k * 0.13), s); }
        spark(pen, x + dx, y + dy, size, color, alpha);
      });
      if (!out && !waits) for (let k = 14; k > 0; k--) { const [x, y] = along(flight, goal, part - k * 0.008, 0.05, 1), s = 16 - k; pen.box(x - s, y - s, s * 2, s * 2, color, 0.3 * (1 - k / 13), s); }
    }
    else if (!out) {
      /* It has arrived: light, a splash, and a wave through the picture */
      const [x, y] = goal, t = after * 1.1, left = (1 - after) ** 2;
      if (!waits) pen.wave(x, y, 1200 * (1 - Math.exp(-t * 2.4)), 17 * Math.exp(-t * 2.8));
      pen.light(x, y, 70 + 240 * after, 70 + 200 * after, color, left); pen.light(x, y, 26 + 40 * after, 26 + 40 * after, [1, 1, 1, 1], left); pen.light(x, y, 14 + 30 * after, 230, color, left);
      for (let i = 0; i < 26; i++) spark(pen, x + (chance(i) - 0.5) * 460 * t, y - (120 + chance(i, 2) * 330) * t + 430 * t * t, 1.2 + chance(i, 3) * 2.2, color, left);
    }
  }
}

/* --- The order ------------------------------------------------------------------------------- */

const half = (v) => Math.round(v * 2) / 2;
const priceFor = (side) => (side ? side > 0 ? D.quote.ask : D.quote.bid : 0) || D.quote.price;
const orderWidth = () => Math.min(innerWidth - 32, innerWidth < 1560 ? 408 : 460);

/* side: the way that is looked at, 0 before the user looked at one. limit: 0 at the price of the market. share: of the equity, in
 * percent; 0 when a size was typed. stop, target: how far away, in percent; the prices themselves for an open position (held). 0: none. */
const draft = (side = 0) => ({ side, limit: 0, share: 25, qty: 0, leverage: 2, stop: 0.5, target: 1, part: 100, held: 0 });
function ticketNow(side) {
  const you = D.you, held = you.side, order = you.order;
  if (held) return { ...draft(held), held, stop: you.stop_loss || 0, target: you.take_profit || 0 };
  if (!order) return draft(side);
  const away = (level) => level ? Math.abs(level / order.price - 1) * 100 : 0;
  return { ...draft(order.side), limit: order.price, share: 0, qty: order.qty, leverage: order.leverage, stop: away(order.stop_loss), target: away(order.take_profit) };
}
/* The card grows into the order while the other parts leave: the way of Return, backwards */
function grow(more) {
  const card = document.querySelector('.seat.you');
  scene('order', { grow: card && !S.scene && !calm() ? shape(card) : [orderWidth() + 60, 0], view: 'arena', open: '', side: false, way: [], seat: 'you', typing: null, said: '', ...more }, 1000, swing);
}
function newOrder(side) {
  if (!D.quote.price || D.you.stopped || onStage()) return;
  if (locked()) return join();
  grow({ ticket: ticketNow(side), first: false });
}
const change = (more) => set({ ticket: { ...S.ticket, ...more }, said: '' });

/* Carries out one action. after runs before the page is painted anew. */
async function trade(name, args, after) {
  if (S.busy) return;
  set({ busy: name });
  const answer = await call(name, ...args) || SILENT;
  S.busy = '';
  if (!answer.ok) { if (S.scene === 'order') set({ said: answer.error }); else say('you', tr('Nothing was changed'), heard(answer.error)); return; }
  accept(answer.state);
  if (after) after();
}
const cancelOrder = () => trade('cancel_order', [], () => say('you', tr('You cancelled the limit order'), tr('Nothing was traded')));
const closePosition = (part) => trade('close_position', [part]);

/* What the order comes to if it goes this way. wrong: what speaks against it, in the words Python would use. */
function reckon(side = S.ticket.side) {
  const t = S.ticket, you = D.you, { held } = t, way = held || side || 1, price = D.quote.price;
  const entry = held ? you.entry_price : t.limit || priceFor(side), qty = held ? you.qty : t.share ? Math.floor(you.equity * t.share / entry) / 100 : t.qty, value = qty * entry;
  const level = (name, sign_) => !t[name] || held ? t[name] : half(entry * (1 + sign_ * way * t[name] / 100)), stop = level('stop', -1), target = level('target', 1);
  const wrong = held ? stop && (stop - price) * held >= 0 ? `The stop has to be ${held > 0 ? 'below' : 'above'} the price now` : target && (target - price) * held <= 0 ? `The target has to be ${held > 0 ? 'above' : 'below'} the price now` : ''
    : !(qty >= 0.0001) ? 'Enter a size above zero' : value > you.equity * CAP / 100 * 1.005 ? `One position can hold ${CAP}% of your equity at most` : '';
  return { t, side, held, entry, qty, value, stop, target, wrong, result: (at) => (at - entry) * qty * way - (entry + at) * qty * FEE };
}
/* Off it goes. A limit order waits on the chart until its price comes; one whose price is there already goes at once. */
function send(side, e) {
  if (S.ticket.limit && (S.ticket.limit - D.quote.price) * side >= 0) S.ticket = { ...S.ticket, limit: 0 };
  const { t, qty, value, stop, target } = reckon(side), { first } = S, from = middle(e.currentTarget);
  trade('place_order', [{ side, qty, leverage: t.leverage, limit: t.limit || null, stop: stop || null, target: target || null }], () => {
    const waits = !!D.you.order;
    if (first) look({ compete: true });
    if (waits) say('you', tr('Your limit order is waiting'), tr(side > 0 ? 'Long {0} at {1}' : 'Short {0} at {1}', eth(qty), num(t.limit)));
    scene('sent');
    launch('you', { side, from, value, waits, to: () => waits ? [chart.price[0] + 14, chart.level(t.limit)] : chart.price }, () => { if (S.scene === 'sent') { set({ won: first }); cue(first ? 2600 : 1300, () => home(1700, 1150, swing)); } });
  });
}

/* A number that rolls to its new value. Typing replaces it, applied on Enter or when it loses the focus. */
function typed(label, name, value, put, { places = 2, unit = '', step = 0.5, ...props } = {}) {
  const active = S.typing && S.typing.name === name, text = num(value, places);
  return h('label.nf', props, digits(text + unit, { role: null, 'aria-label': null, 'aria-hidden': 'true' }), h('input', {
    value: active ? S.typing.text : text, inputmode: 'decimal', 'aria-label': label,
    onfocus: (e) => { set({ typing: { name, text, was: text } }); e.target.select(); }, oninput: (e) => set({ typing: { name, was: text, ...S.typing, text: e.target.value } }),
    onblur: () => { if (!S.typing || S.typing.name !== name) return; const { text: now, was } = S.typing, v = parseFloat(now.replace(/[^0-9.]/g, '')); S.typing = null; if (v > 0 && now !== was) put(v); else draw(); },
    onkeydown: (e) => { const by = { ArrowUp: step, ArrowDown: -step }[e.key]; if (e.key === 'Enter') e.target.blur(); else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); S.typing = null; draw(); e.target.blur(); } else if (by) { e.preventDefault(); const next = Math.max(step, value + by); put(next); set({ typing: { name, text: num(next, places), was: text } }); } }
  }));
}
const labelled = (title, text, color) => h('div', null, h('div.h3', null, title), h('div.m.s', color && { style: 'color:' + color }, text));

function orderPanel() {
  const r = reckon(), you = D.you, title = tr(r.held ? 'Your position' : you.order ? 'Your limit order' : S.first ? 'Your first trade' : 'New order');
  return pane('section.a.v.order', GLASS.order, { key: 'order', 'aria-label': title, tabindex: -1, ref: focusIn, from: S.grow, leave: () => S.shrink ? true : [orderWidth() + 60, 0, S.scene === 'sent' ? 220 : 0], style: `width:${orderWidth()}px` },
    h('div.rb', null, h('button.b.p.r.h3.return', { onclick: back }, icon('right', 18, { style: 'transform:scaleX(-1)' }), tr('Return')), h('div.e', null, h('h2.h1', null, title), h('div.m.s', null, S.first ? tr('It takes you into the ranking') : tr('Cash ${0}', num(you.cash))))),
    r.held ? position(r) : offer(r));
}
const lever = (v) => v > 1 ? tr('{0}x leverage', v) : tr('no leverage');
const refusal = (r) => S.said || r.wrong;
/* Everything up to the price, and then the price between the two ways it can go */
function offer(r) {
  const { t, value, qty, result } = r, price = D.quote.price, low = t.limit < price, no = refusal(r);
  const reach = (title, name, at, options) => h('div.row', null, labelled(title, t[name] ? tr('{0}, {1}% away', dollars(result(at)), num(t[name], 2, 0)) : tr('None'), t[name] && (name === 'stop' ? 'var(--down)' : 'var(--up)')), choice(title, t[name], [[0, tr('Off')], ...options.map((v) => [v, v + '%'])], (v) => change({ [name]: v })));
  const go_ = (side, tag, name, text) => h(tag, { onclick: (e) => send(side, e), onpointerenter: () => t.side !== side && change({ side }), onfocus: () => t.side !== side && change({ side }), disabled: !!r.wrong }, h('span.h1', null, name), h('span.s', null, text));
  return [
    h('div.sc.v.rows', { key: 'rows' },
      h('div.v', { style: 'gap:10px' }, h('div.row', null, labelled(tr('Size'), tr('${0}, {1}% of equity', num(value, 0), num(value / D.you.equity * 100, 0))), typed(tr('Size in ETH'), 'qty', qty, (v) => change({ qty: Math.round(v * 1e4) / 1e4, share: 0 }), { places: Math.abs(qty * 100 - Math.round(qty * 100)) > 1e-6 ? 4 : 2, unit: ' ETH', step: 0.1 })),
        choice(tr('Share of your equity'), t.share, [10, 25, 50, CAP].map((v) => [v, v + '%']), (share_) => change({ share: share_ }))),
      h('div.row', null, labelled(tr('Leverage'), tr('Locks ${0} of cash', num(value / t.leverage, 0))), choice(tr('Leverage'), t.leverage, [1, 2, 3].map((v) => [v, v + 'x']), (leverage) => change({ leverage }))),
      reach(tr('Stop loss'), 'stop', r.stop, [0.5, 1, 2]), reach(tr('Take profit'), 'target', r.target, [1, 2, 4])),
    h('div.v.unit', { key: 'unit' },
      h('div.row', null, labelled(tr('Price'), tr(t.limit ? 'Your own' : 'Follows the market')), choice(tr('Order type'), !!t.limit, [[false, tr('Market#order')], [true, tr('Limit')]], (own) => change({ limit: own ? half(price) : 0 }))),
      h('div.bid', { role: 'group', 'aria-label': tr('Trade') }, go_(-1, 'button.v.short', tr('Short'), tr('Price falls')), typed(tr('Price'), 'limit', t.limit || price, (v) => change({ limit: Math.round(v * 100) / 100 }), { class: 'nf at' }), go_(1, 'button.v.long', tr('Long'), tr('Price rises'))),
      h('div.note.s', { role: 'status', style: `color:${no ? '#FFC2AB' : 'var(--muted)'}` }, no ? heard(no)
        : t.limit && t.limit !== price ? tr(low ? 'Long waits until the price falls to {0}, short fills right away' : 'Short waits until the price rises to {0}, long fills right away', num(t.limit)) : tr('Fee ${0}. Short fills at {1}, long at {2}', num(value * FEE), num(D.quote.bid || price), num(D.quote.ask || price))))
  ];
}
function position(r) {
  const { t, held, result } = r, you = D.you, bad = !!r.wrong || !!S.busy, price = D.quote.price;
  const guard = (title, label, name, way_) => h('div.row.guard', { key: name }, toggle(title, !!t[name], () => change({ [name]: t[name] ? 0 : half(price * (1 + way_ * held * 0.01)) })),
    labelled(title, t[name] ? tr('{0}, {1}% away', dollars(result(t[name])), num(Math.abs(t[name] / price - 1) * 100)) : tr('None'), t[name] && tone(result(t[name]))), !!t[name] && typed(label, name, t[name], (v) => change({ [name]: Math.round(v * 100) / 100 }), { class: 'nf inh' }));
  return [
    h('div.sc.v.rows', { key: 'rows' },
      h('div', null, tr(held > 0 ? 'Long {0} from {1}, {2}' : 'Short {0} from {1}, {2}', eth(you.qty), num(r.entry), lever(you.leverage)), h('div.result', { style: 'color:' + tone(you.unrealized_pnl) }, digits(dollars(you.unrealized_pnl)))),
      guard(tr('Stop loss'), tr('Stop loss price'), 'stop', -1), guard(tr('Take profit'), tr('Take profit price'), 'target', 1),
      h('button.b.f.h3.wide', { disabled: bad, onclick: () => trade('move_levels', [t.stop || null, t.target || null], () => { say('you', tr('Stop and target saved'), tr('{0}, {1}', t.stop ? tr('Stop {0}', num(t.stop)) : tr('No stop'), t.target ? tr('target {0}', num(t.target)) : tr('no target'))); back(); }) }, tr('Save stop and target'))),
    h('div.v.unit', { key: 'unit' }, h('div.row', null, labelled(tr('Close#position'), tr('At the price now')), choice(tr('How much to close'), t.part, [[25, '25%'], [50, '50%'], [100, tr('All')]], (part) => change({ part }))),
      h('button.b.p.h2.wide', { disabled: !!S.busy, onclick: () => closePosition(t.part) }, tr(t.part === 100 ? 'Close all, {0} after fees' : 'Close {1}%, {0} after fees', dollars(result(priceFor(-held)) * t.part / 100), t.part)),
      h('div.note.s', { role: 'status', style: 'color:#FFC2AB' }, heard(refusal(r))))
  ];
}
/* The levels of the order on the chart: drag them, or move them with the arrow keys. Dragging the entry makes it a limit. */
function handles() {
  if (S.scene !== 'order' || !chart.ready) return [];
  const r = reckon(), { t, held, entry } = r, way_ = held || t.side, levels = [entry, way_ && r.stop, way_ && r.target];
  const away = (price, sign_) => held ? price : Math.max(0.05, (price / entry - 1) * way_ * sign_ * 100);
  const put = { limit: (price) => ({ limit: price }), stop: (price) => ({ stop: away(price, -1) }), target: (price) => ({ target: away(price, 1) }) };
  return [['limit', tr(t.limit ? 'Limit' : 'Entry'), '#fff', !held], ['stop', tr('Stop'), 'var(--down)', true], ['target', tr('Target'), 'var(--up)', true]].map(([name, word_, color, moves_], i) => {
    if (!levels[i]) return null;
    const text = `${word_} ${num(levels[i])}`, drop_ = () => { if (S.dragging) { chart.hold(false); set({ dragging: '' }); } };
    return h('button.hd.pin.inh', {
      key: name, pin: () => { const right = chart.price[0]; return [right - Math.min(264, right * 0.25) - 8, chart.tags(levels, 38)[i]]; }, 'aria-label': moves_ ? tr('{0}, arrow keys move it', text) : text, tip: tr(moves_ ? 'Drag to move' : 'Where you came in'), style: `color:${color};cursor:${moves_ ? 'ns-resize' : 'default'}`,
      onpointerdown: moves_ && ((e) => { e.currentTarget.setPointerCapture(e.pointerId); chart.hold(true); set({ dragging: name }); }), onpointermove: moves_ && ((e) => { if (S.dragging === name) change(put[name](half(chart.priceAt(e.clientY)))); }), onpointerup: drop_, onpointercancel: drop_,
      onkeydown: moves_ && ((e) => { const by = { ArrowUp: 0.5, ArrowDown: -0.5, PageUp: 5, PageDown: -5 }[e.key]; if (by) { e.preventDefault(); change(put[name](half(levels[i] + by))); } })
    }, moves_ && h('svg', { width: 10, height: 16, viewBox: '0 0 10 16', 'aria-hidden': 'true', 'stroke-width': 2.8 }, h('path', { d: 'M2.5 3h0M7.5 3h0M2.5 8h0M7.5 8h0M2.5 13h0M7.5 13h0' })), text);
  });
}
/* What the order shows on the chart, and the prices that have to be in view: as far up as down, so that looking at the other way moves nothing */
let sight = [];
function editing() {
  if (S.scene === 'sent') return null; // the view stays as it was
  sight = [];
  if (!S.ticket || !D.you) return null;
  const r = reckon(), way_ = r.held || r.t.side, far = Math.min(1.3, Math.max(0.3, r.t.stop, r.t.target)) / 100, middle_ = r.t.limit || D.quote.price;
  sight = r.held ? [r.entry, r.stop, r.target] : [middle_ * (1 - far), middle_ * (1 + far)];
  return S.scene === 'order' ? { entry: r.entry, stop: way_ && r.stop, target: way_ && r.target } : null;
}
