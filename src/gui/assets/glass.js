/* TradeBot0's elements, motion and controls, shared by the app and the installer window.
 * What is drawn behind them, the glass included, is in picture.js.
 *
 * h() describes an element, render() puts it on the page and changes only what differs.
 * Text is always set as text, never as HTML, so news or AI text cannot run anything. */
'use strict';

const EASE = 'cubic-bezier(.22,1,.36,1)', MOVE_MS = 420, LEAVE_MS = 220;
const SVG = 'http://www.w3.org/2000/svg';
const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
const calm = () => motion.matches || document.hidden;

/* --- Elements ---------------------------------------------------------------- */

/* h('button.b.p', { onclick, style }, 'Text', child, cond && child, [keyed list]) */
const h = (tag, props, ...kids) => ({ tag, props: props || {}, kids });

function flatten(kids, out = [], path = '') {
  kids.forEach((kid, i) => {
    if (kid === null || kid === undefined || kid === '' || typeof kid === 'boolean') return;
    if (Array.isArray(kid)) return flatten(kid, out, path + i + '/');
    const key = kid.props && kid.props.key !== undefined ? kid.props.key : i;
    out.push([path + key, typeof kid === 'object' ? kid : { text: String(kid) }]);
  });
  return out;
}

/* Properties with a meaning of their own; everything else becomes an attribute. */
const SPECIAL = {
  key() {}, leave() {}, flip() {},
  ref(el, v, was) { if (!was && v) v(el); },
  style(el, v) { const lens = el.style.getPropertyValue('--rim-lens'); el.style.cssText = v || ''; if (lens) el.style.setProperty('--rim-lens', lens); },
  value(el, v) { if (el.value !== String(v)) el.value = v; },
  disabled(el, v) { el.disabled = !!v; },
  digits(el, v) { roll(el, v); },
  /* Its place on a track: 37 stands at 37% of the width */
  slide(el, v) { const move = el.slide = el.slide || track(el, 'none', 'translateX(100%)'); glide(el, v, (at) => move(at / 100)); },
  /* Where a part is while it is not in its place, for example out of the window: [across, down, wait, ms, shape] */
  away(el, v, was, fresh) { if (fresh && v) el.off = v; if (v || el.off) go(el, v); },
  /* Where a new part comes from, in the same words, or what turns into it (see shape) */
  from(el, v) { if (v && v.box) become(el, v); else if (v) { el.off = v; go(el); } },
  /* How much of a circle is drawn. Nothing at 0: the round ends of the line would leave a dot. */
  ring(el, v) { glide(el, v, (at) => { el.setAttribute('stroke-dasharray', `${(at * el.getAttribute('r') * 6.2832).toFixed(1)} 999`); el.setAttribute('visibility', at > 0.002 ? 'visible' : 'hidden'); }); },
  pin(el, v) { el.pin = v; pins.add(el); pinned(el); },
  rim(el) { rims.observe(el); },
  /* What a pane is made of: { lens: [bezel, bend, frost], tint: [r, g, b, a] } */
  glass(el, v, was) { el.glass = v; if (was) picture.refresh(); else picture.add(el); },
  /* What it does, next to it while the pointer or the focus rests on it: a text, or [text, key] */
  tip(el, v) { el.tip = v; if (tips.on === el) { if (v) tips.show(el); else tips.hide(); } },
  /* Takes on the height of the one element in it smoothly, and its glass goes along: no box jumps because a text needs another line */
  grows(el) { growing.observe(el.firstElementChild); },
  /* Is scrolled to where it was when it was last there. v: the name to remember it by */
  keep(el, v, was, fresh) { if (fresh) { el.scrollTop = kept.get(v) || 0; el.addEventListener('scroll', () => kept.set(v, el.scrollTop), { passive: true }); } },
  /* Lights up once, whenever it is told something new */
  flash(el, v, was, fresh) { if (v && !fresh && !calm()) el.animate([{ opacity: 0 }, { opacity: 1, offset: 0.18 }, { opacity: 0 }], { duration: 900, easing: 'ease-out' }); },
  /* Content that is replaced in place fades over instead of jumping */
  swap(el, v, was) { if (was !== undefined && was !== v) arrive(el, { opacity: 0, transform: 'translateY(10px)' }); }
};

const NEW = {}; // the properties of what was not there before
function assign(el, props, was) {
  for (const name in props) {
    const v = props[name], old = was[name];
    if (v === old && name !== 'value') continue;
    if (SPECIAL[name]) SPECIAL[name](el, v, old, was === NEW);
    else if (name.startsWith('on')) el[name] = v;
    else if (v === null || v === undefined || (v === false && !name.startsWith('aria-'))) el.removeAttribute(name);
    else el.setAttribute(name, v === true && !name.startsWith('aria-') ? '' : v);
  }
  for (const name in was) if (!(name in props)) {
    if (name.startsWith('on')) el[name] = null;
    else if (SPECIAL[name]) SPECIAL[name](el, undefined, was[name]);
    else el.removeAttribute(name);
  }
}

function create({ tag, text }, host) {
  if (tag === undefined) return document.createTextNode(text);
  const [name, ...classes] = tag.split('.'), inSvg = name === 'svg' || (host.namespaceURI === SVG && host.localName !== 'foreignObject');
  const el = inSvg ? document.createElementNS(SVG, name) : document.createElement(name);
  if (classes.length) el.setAttribute('class', classes.join(' '));
  return el;
}

/* leave: true fades it out in its place, [across, down, wait, ms] takes it out of the window, and the shape of
 * something else lets it shrink back into that */
function drop({ el, view }) {
  if (el.leaves) el.leaves();
  let { leave } = view.props || {};
  if (typeof leave === 'function') leave = leave();
  if (!leave || calm()) return el.remove();
  el.leaving = true; el.inert = true; el.classList.remove('in');
  if (leave.box) return become(el, leave, () => el.remove());
  if (leave !== true) return go(el, leave, () => el.remove());
  el.classList.add('bye'); setTimeout(() => el.remove(), LEAVE_MS);
}

/* Makes the children of host match the list of descriptions. */
function render(host, ...kids) {
  const had = host.kept || new Map(), now = new Map(), next = flatten(kids), keys = new Set();
  for (const [key, view] of next) { const c = had.get(key); if (c && c.view.tag === view.tag) keys.add(key); }
  const slides = host.flips && [...had.keys()].join() !== next.map(([key]) => key).join() && !calm();
  const spots = slides && new Map([...had.values()].map(({ el }) => [el, [el.offsetLeft, el.offsetTop]]));
  had.forEach((c, key) => { if (!keys.has(key)) { had.delete(key); drop(c); } });
  let at = host.firstChild;
  for (const [key, view] of next) {
    let c = had.get(key);
    const fresh = !c;
    if (fresh) c = { el: create(view, host), view: { props: NEW } };
    while (at && at.leaving) at = at.nextSibling;
    if (c.el === at) at = at.nextSibling;
    else if (!fresh && host.moveBefore) host.moveBefore(c.el, at);
    else host.insertBefore(c.el, at);
    if (view.tag === undefined) { if (c.el.data !== view.text) c.el.data = view.text; }
    else {
      c.el.flips = view.props.flip;
      render(c.el, ...view.kids);
      assign(c.el, view.props, c.view.props);
    }
    c.view = view; now.set(key, c);
  }
  host.kept = now;
  if (slides) now.forEach(({ el }) => {
    const old = spots.get(el), x = old && old[0] - el.offsetLeft, y = old && old[1] - el.offsetTop;
    if (!old) arrive(el, { opacity: 0, transform: 'translateY(-10px)' });
    else if (x || y) arrive(el, { transform: `translate(${x}px,${y}px)` });
  });
}

/* --- Motion: one clock, one curve, one length ---------------------------------- */

/* Whatever moves because a number changed moves on this clock: in the same step, and in no more
 * than 60 to 90 steps a second, however fast the screen is. While the user works in another
 * program, 30 are enough. */
const moves = new Set();
let clock = 0, stepped = 0, elsewhere = false;
window.addEventListener('blur', () => { elsewhere = true; });
window.addEventListener('focus', () => { elsewhere = false; wake(); });

function wake() { if (!clock) clock = requestAnimationFrame(beat); }
function beat(now) {
  clock = 0;
  if (now - stepped < (elsewhere ? 30 : 9.9)) return wake();
  stepped = now;
  for (const move of moves) {
    const part = Math.min(1, Math.max(0, (now - move.start) / move.ms));
    if (part === 1) moves.delete(move);
    move.paint(move.shape(part));
  }
  if (picture.step(now) || moves.size) wake();
}

/* Runs paint(share) while share goes from 0 to 1. Returns what stops it. shape: how the time turns into
 * the share, curve() starts fast and ends softly, swing() also starts softly, for large things. */
function tween(paint, ms = MOVE_MS, wait = 0, shape = curve) {
  if (calm()) { paint(1); return () => {}; }
  const move = { paint, ms, shape, start: performance.now() + wait };
  moves.add(move); wake();
  return () => moves.delete(move);
}

/* The value of EASE at x */
function curve(x) {
  if (x >= 1) return 1;
  let lo = 0, hi = 1, t = x;
  for (let i = 0; i < 14; i++) {
    t = (lo + hi) / 2;
    if (3 * t * (1 - t) ** 2 * 0.22 + 3 * t * t * (1 - t) * 0.36 + t ** 3 < x) lo = t; else hi = t;
  }
  return 1 - (1 - t) ** 3;
}

const swing = (x) => x < 0.5 ? 4 * x ** 3 : 1 - (2 - 2 * x) ** 3 / 2;

const arrive = (el, from) => calm() || el.animate([from, { opacity: 1, transform: 'none' }], { duration: MOVE_MS, easing: EASE });

/* Moves an element along a straight way: share 0 is its start and 1 its end. It uses an animation
 * that never plays but is set to the right moment. The browser then only moves the layer of the
 * element, while a changed style would make it sort all layers of the page anew. Without to it ends as the
 * styles say. */
function track(el, from, to, { name = 'transform', ...more } = {}) {
  const way = el.animate(to === undefined ? [{ [name]: from, offset: 0 }] : { [name]: [from, to] }, { duration: 1000, fill: 'both', ...more });
  way.pause();
  return Object.assign((share) => { way.currentTime = Math.max(0, Math.min(999.99, share * 1000)); }, { end: () => way.cancel() });
}

/* Moves a part from where it is (el.off, measured from its own place) to another place, in the words of away, or
 * back into its own, as fast as it left. It moves on the clock, so that its glass, which the picture draws, stays
 * under its words. */
function go(el, to, done) {
  const [x0, y0, ...pace] = el.off || [0, 0], [x, y, wait = 0, ms = 640, shape_ = curve] = to || [0, 0, ...pace];
  if (el.halt) el.halt();
  if (el.outward) el.outward.end();
  const way = el.outward = track(el, `${x0}px ${y0}px`, `${x}px ${y}px`, { name: 'translate' });
  const show = (part) => {
    el.off = [x0 + (x - x0) * part, y0 + (y - y0) * part, wait, ms, shape_]; way(part); picture.look();
    if (part < 1) return;
    if (!to) { way.end(); el.outward = el.off = null; }
    if (done) done();
  };
  way(0);
  if (x0 === x && y0 === y) show(1); else el.halt = tween(show, ms, wait, shape_);
}
/* Something turns into something else: the new one starts with the shape of the old one and grows or shrinks into its
 * own. What is written on it shows once it is nearly there. A pane takes over the glass, and a sheet, which lies over the
 * page, fades in. With done it goes the other way: it ends with the shape of the other one, and then done is called. */
function become(el, { el: old, box, glass }, done) {
  if (el.halt) el.halt();
  if (el.outward) { el.outward.end(); el.outward = null; }
  el.off = null; if (el.glass) picture.pass(old, el);
  const r = el.getBoundingClientRect(), own = el.glass, mix = (name, part) => own[name].map((v, i) => glass[name][i] + (v - glass[name][i]) * part), whole = own ? null : track(el, '0', '1', { name: 'opacity' });
  const way = el.animate({ transformOrigin: ['0 0', '0 0'], transform: [`translate(${box.left - r.left}px,${box.top - r.top}px) scale(${box.width / r.width},${box.height / r.height})`, 'none'] }, { duration: 1000, fill: 'both' }), words = [...el.children].map((kid) => track(kid, '0', undefined, { name: 'opacity' }));
  way.pause(); el.classList.add('moving'); if (done) el.classList.add('back');
  el.halt = tween((share) => {
    const part = done ? 1 - share : share;
    way.currentTime = part * 999.99; words.forEach((show) => show(Math.max(0, part * 4 - 3))); picture.look();
    if (whole) whole(Math.min(1, part * 7)); else el.glass = part < 1 ? { lens: mix('lens', part), tint: mix('tint', part) } : own;
    if (share < 1) return;
    if (done) return done();
    way.cancel(); el.classList.remove('moving'); [...words, whole].forEach((show) => show && show.end());
  }, done ? 480 : 620, 0, swing);
}
/* What something else grows out of or shrinks into: a place, and the glass of a pane */
const shape = (el) => ({ el, box: el.getBoundingClientRect(), glass: el.glass });

/* A number of an element that glides to a new value. put(value) shows it. */
function glide(el, to, put) {
  const from = el.at === undefined ? to : el.at, show = (v) => { el.at = v; put(v); };
  if (el.stop) el.stop();
  if (from === to) show(to); else el.stop = tween((part) => show(from + (to - from) * part));
}

/* Elements that stand on the picture, such as the bead at an entry: pin says where, and how large if it is not
 * as large as it is, and they move in the same step as the picture itself. */
const pins = new Set();
function pinned(el) {
  if (!el.across) { el.across = track(el, 'translateX(-1000px)', 'translateX(9000px)'); el.down = track(el, 'translateY(-1000px)', 'translateY(9000px)', { composite: 'add' }); }
  el.spot = el.pin(); el.across((el.spot[0] + 1000) / 10000); el.down((el.spot[1] + 1000) / 10000);
  const size = el.spot[2];
  if (size && !el.sized) el.sized = track(el, 'scale(0)', 'scale(4)', { composite: 'add' });
  if (size) el.sized(size / 4); else if (el.sized) { el.sized.end(); el.sized = null; }
}
function movePins() { for (const el of pins) if (el.isConnected) pinned(el); else pins.delete(el); }

/* See grows and keep */
const kept = new Map();
const growing = new ResizeObserver((entries) => entries.forEach(({ target }) => {
  if (!target.isConnected) return growing.unobserve(target);
  const el = target.parentElement, { paddingTop, paddingBottom } = getComputedStyle(el), size = innerWidth + 'x' + innerHeight;
  if (el.within !== size) { el.within = size; el.at = undefined; } // in another window it has its place at once
  if (target.offsetHeight) glide(el, target.offsetHeight + parseFloat(paddingTop) + parseFloat(paddingBottom), (at) => { el.style.height = at + 'px'; picture.look(); });
}));

/* One text out of a few that are known. It has the room of the longest of them, so nothing moves when another one comes. */
const oneOf = (tag, text, all) => h(tag + '.one', null, [...new Set([text, ...all])].sort().map((t) => h('span', { key: t, class: t === text ? 'now' : null, 'aria-hidden': t === text ? null : 'true' }, t)));

/* The name of an icon, or what a thing means. One element for all of them, which goes from one to the next. */
const tips = (() => {
  const REST_MS = 380;
  let box = null, timer = 0, gone = 0;
  const hide = () => { clearTimeout(timer); if (tips.on) gone = performance.now(); tips.on = null; if (box) box.classList.remove('on'); };
  function show(el) {
    const [text, key] = [].concat(el.tip), r = el.getBoundingClientRect();
    if (!el.isConnected || !r.width || !text) return hide();
    if (!box) { box = document.createElement('div'); box.className = 'tooltip'; box.setAttribute('role', 'tooltip'); document.body.append(box); }
    tips.on = el;
    render(box, text, key && h('kbd', null, key));
    /* Beside what stands at the left side of the window, else below it, or above where there is no room */
    const w = box.offsetWidth, high = box.offsetHeight, beside = r.right < 120, x = beside ? r.right + 14 : r.left + (r.width - w) / 2, y = beside ? r.top + (r.height - high) / 2 : r.bottom + 10 + high < innerHeight ? r.bottom + 10 : r.top - 10 - high;
    box.style.translate = `${Math.round(Math.max(8, Math.min(innerWidth - w - 8, x)))}px ${Math.round(y)}px`; box.classList.add('on');
  }
  const over = (e) => {
    let el = e.target;
    while (el && !el.tip) el = el.parentElement;
    if (el === tips.on || e.type === 'focusin' && !(el && el.matches(':focus-visible'))) return;
    clearTimeout(timer);
    if (!el) return hide();
    timer = setTimeout(show, tips.on || performance.now() - gone < 300 ? 0 : REST_MS, el);
  };
  window.addEventListener('pointerover', (e) => { if (e.pointerType !== 'touch') over(e); });
  window.addEventListener('focusin', over);
  for (const name of ['pointerdown', 'keydown', 'wheel', 'blur', 'resize']) window.addEventListener(name, hide, { passive: true, capture: true });
  document.documentElement.addEventListener('pointerleave', hide);
  return { show, hide, on: null };
})();

/* Numbers whose digits turn like an odometer, right to left, the way the value moved.
 * Each digit is a wheel with 0-9 twice, so it can also pass from 9 to 0. */
const digits = (text, props) => h('span.od', { role: 'img', 'aria-label': text, digits: text, ...props });
const amount = (text) => parseFloat(String(text || '').replace(/\u2212/g, '-').replace(/[^0-9.-]/g, ''));
const turnTo = (wheel, v) => { wheel.at = v; wheel.turn(v / 20); };

function roll(el, text) {
  text = String(text === undefined ? '' : text);
  const up = !(amount(text) < amount(el.shown)), still = el.shown === undefined || calm(), chars = [...text], turning = [];
  el.shown = text;
  while (el.childElementCount > chars.length) el.firstChild.remove();
  while (el.childElementCount < chars.length) el.prepend(document.createElement('b'));
  for (let i = chars.length - 1; i >= 0; i--) {
    const c = chars[i], wheel = c >= '0' && c <= '9';
    let b = el.children[i];
    if (wheel !== !!b.turn) {
      b.replaceWith(b = document.createElement('b'));
      if (wheel) { b.className = 'n'; b.turn = track(b, 'none', 'translateY(-100%)'); }
    }
    if (!wheel) { if (b.textContent !== c) b.textContent = c; continue; }
    const to = +c, from = b.at === undefined ? to : b.at % 10;
    if (from === to || still) { if (b.at !== to) turnTo(b, to); continue; }
    turning.push([b, up || to < from ? from : from + 10, up && to < from ? to + 10 : to, 0.06 * Math.min(5, turning.length)]);
  }
  if (el.stop) el.stop();
  if (!turning.length) return;
  if (el.large === undefined) el.large = el.offsetHeight > 36;
  if (el.large) el.classList.add('turning');
  el.stop = tween((part) => {
    turning.forEach(([b, from, to, late]) => turnTo(b, from + (to - from) * Math.max(0, part * (1 + late) - late)));
    if (part === 1) el.classList.remove('turning');
  });
}

/* --- Shading ------------------------------------------------------------------- */

/* Shading that never changes is painted once, by the processor, and used in the styles as an
 * image: var(--name). Every kind of CSS gradient has to be compiled for the graphics card when it
 * first shows, and the window would stand still for up to a quarter of a second each time. */
function shade(name, w, h_, paint, fine = 2) {
  const canvas = document.createElement('canvas'), c = canvas.getContext('2d', { willReadFrequently: true });
  canvas.width = w * fine; canvas.height = h_ * fine; c.scale(fine, fine); paint(c);
  document.documentElement.style.setProperty('--' + name, `url(${canvas.toDataURL()})`);
}
const stops = (gradient, list) => { for (const at in list) gradient.addColorStop(+at, list[at]); return gradient; };
const white = (alpha) => `rgba(255,255,255,${alpha})`;

/* The light on the edge of a sheet, as a soft line: three strokes over each other, or its pixels would show */
shade('rim', 120, 120, (c) => {
  c.strokeStyle = stops(c.createConicGradient(-50 / 57.3, 60, 60), { 0: white(0.86), 0.117: white(0.26), 0.292: white(0.12), 0.5: white(0.5), 0.708: white(0.12), 0.883: white(0.26), 1: white(0.86) });
  [[2.6, 0.2], [1.7, 0.4], [0.9, 0.5]].forEach(([wide, alpha]) => { c.globalAlpha = alpha; c.lineWidth = wide; c.beginPath(); c.roundRect(1.1, 1.1, 117.8, 117.8, 38.9); c.stroke(); });
}, 4);
shade('edge', 1, 40, (c) => { c.fillStyle = stops(c.createLinearGradient(0, 0, 0, 40), { 0: 'transparent', 0.13: '#000', 0.94: '#000', 1: 'transparent' }); c.fillRect(0, 0, 1, 40); });
shade('solid', 1, 1, (c) => c.fillRect(0, 0, 1, 1));
shade('fade', 1, 26, (c) => { c.fillStyle = stops(c.createLinearGradient(0, 0, 0, 26), { 0: '#000', 1: 'transparent' }); c.fillRect(0, 0, 1, 26); });

/* --- Controls ---------------------------------------------------------------- */

const ICONS = {
  arena: 'M7 4v3M7 14v4M4.8 7h4.4v7H4.8zM17 6v3M17 16v4M14.8 9h4.4v7h-4.4z',
  news: 'M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M7.5 9h6M7.5 12.5h6M7.5 16h3.5',
  find: 'M4.5 11a6.5 6.5 0 1 0 13 0a6.5 6.5 0 1 0-13 0M16 16l4 4',
  play: 'M8 5.5v13l10.5-6.5z', pause: 'M9 6v12M15 6v12',
  eye: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM9.2 12a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0',
  full: 'M4.5 9V4.5H9M15 4.5h4.5V9M19.5 15v4.5H15M9 19.5H4.5V15',
  settings: 'M4 7.5h8.8M17.2 7.5H20M4 16.5h2.8M11.2 16.5H20M12.8 7.5a2.2 2.2 0 1 0 4.4 0a2.2 2.2 0 1 0-4.4 0M6.8 16.5a2.2 2.2 0 1 0 4.4 0a2.2 2.2 0 1 0-4.4 0',
  panel: 'M4 5h16v14H4zM14 5v14', power: 'M12 3.5v8M7 6.3a7.5 7.5 0 1 0 10 0', close: 'M6 6l12 12M18 6L6 18', minimize: 'M6 12h12',
  down: 'M6 9.5l6 6 6-6', right: 'M9.5 6l6 6-6 6', open: 'M8 16L16 8M9.5 8H16v6.5', check: 'M5.5 12.5l4.5 4.5 9-10',
  again: 'M19.5 12a7.5 7.5 0 1 1-2.4-5.5M19.8 3.6v4.2h-4.2', hidden: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM9.2 12a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0M4.5 19.5l15-15',
  save: 'M12 4v11M7.5 11l4.5 4.5 4.5-4.5M5 19.5h14', link: 'M10 6H6v12h12v-4M13 5h6v6M19 5l-9 9'
};
const icon = (name, size = 22, props) => h('svg', { width: size, height: size, viewBox: '0 0 24 24', 'aria-hidden': 'true', ...props }, h('path', { d: ICONS[name] }));

/* A thumb held by the pointer. It follows from where it is (at), or first glides to the pointer (aim).
 * show(x) puts it somewhere between 0 and most, in pixels, and done(x) lets it go. A press that does
 * not move stays a click. */
function hold(e, thumb, { at, aim, most, show, done }) {
  const el = e.currentTarget, start = e.clientX;
  let near = aim === at ? 1 : 0, way = 0, held = false, stop = () => {};
  const place = () => Math.max(0, Math.min(most, at + (aim - at) * near + way));
  const take = () => { held = true; bendRim(thumb, THUMB); el.classList.add('grip'); thumb.style.scale = `${1 + 4 / thumb.offsetWidth} ${1 + 5 / thumb.offsetHeight}`; if (!near) stop = tween((part) => { near = part; show(place()); }, 160); };
  const move = (m) => { if (m.pointerId !== e.pointerId) return; way = m.clientX - start; if (!held && Math.abs(way) > 4) take(); if (held) show(place()); };
  const end = (m) => {
    if (m.pointerId !== e.pointerId) return;
    stop(); near = 1; ['pointermove', 'pointerup', 'pointercancel'].forEach((name, i) => window.removeEventListener(name, i ? end : move));
    if (!held) return;
    el.classList.remove('grip'); thumb.style.scale = '';
    if (el.isConnected) done(m.type === 'pointerup' ? place() : at);
    const quiet = (c) => c.stopPropagation(); // the click that ends a drag means nothing
    window.addEventListener('click', quiet, true); setTimeout(() => window.removeEventListener('click', quiet, true));
  };
  if (e.button) return;
  ['pointermove', 'pointerup', 'pointercancel'].forEach((name, i) => window.addEventListener(name, i ? end : move));
}
/* The same between a few places: on the way each draws the thumb weakly to itself, and when it is let
 * go it glides to the nearest. now: the place it has, pick(place): what to do with another one. */
function holdBetween(e, count, now, pick) {
  const el = e.currentTarget, thumb = el.firstChild, buttons = [...el.querySelectorAll('button')], half = thumb.offsetWidth / 2, most = el.clientWidth - 2 * thumb.offsetLeft - thumb.offsetWidth, step = most / (count - 1);
  const edge = el.getBoundingClientRect().left + thumb.offsetLeft + half, is = thumb.getBoundingClientRect(), at = (is.left + is.right) / 2 - edge, under = e.clientX - edge;
  const put = (place, nearest) => { el.style.setProperty('--at', place); el.dataset.near = nearest; buttons.forEach((b, i) => b.classList.toggle('on', i === nearest)); };
  hold(e, thumb, {
    at, most, aim: !buttons.length || Math.abs(under - at) <= half ? at : under,
    show(x) { const place = x / step, nearest = Math.round(place), off = place - nearest; put(nearest + Math.sign(off) * 0.5 * Math.abs(2 * off) ** 1.6, nearest); },
    done(x) {
      const nearest = Math.round(x / step);
      put(nearest, nearest);
      Promise.resolve(nearest === now || pick(nearest)).finally(() => { if (el.classList.contains('grip')) return; el.style.removeProperty('--at'); delete el.dataset.near; buttons.forEach((b) => b.classList.remove('on')); });
    }
  });
}

/* One choice out of a few; the thumb slides to the chosen one, or is dragged there. options: [[value, name, more], ...] */
const choice = (label, now, options, pick, props) => {
  const at = options.findIndex(([v]) => v === now); // -1: something else was typed or dragged
  return h('div.sg', { role: 'group', 'aria-label': label, 'data-none': at < 0, onpointerdown: (e) => holdBetween(e, options.length, at, (to) => pick(options[to][0])), ...props, style: `--n:${options.length};--i:${Math.max(0, at)};${(props && props.style) || ''}` },
    h('i.th', { 'aria-hidden': 'true' }), options.map(([v, name, more]) => h('button', { key: v, 'aria-pressed': String(v === now), onclick: () => pick(v), ...more }, name)));
};
const toggle = (label, on, flip, props) => h('button.sw', { role: 'switch', 'aria-checked': String(!!on), 'aria-label': label, onclick: flip, onpointerdown: (e) => holdBetween(e, 2, on ? 1 : 0, flip), ...props }, h('i'));
/* A pane of glass lies on the picture; a sheet comes up over the page */
const pane = (tag, glass, props, ...kids) => h(tag.replace(/^(\w+)/, '$1.g'), { glass, ...props }, ...kids);
const sheet = (tag, props, ...kids) => h(tag.replace(/^(\w+)/, '$1.o'), { rim: true, ...props }, ...kids);

/* The rim of a sheet bends what is behind it, page and all, which only a filter of the browser can
 * do. A small image tells it how: red and green say how far to look aside, blue where the frosted
 * middle begins. One sheet at a time costs little; panes that stay use the picture instead. */
const filters = document.createElementNS(SVG, 'svg');
filters.setAttribute('style', 'position:absolute;width:0;height:0'); filters.setAttribute('aria-hidden', 'true');
/* Width of the round rim, thickness of the glass, how far aside a ray can end, its shape (2 is round, 4 is
 * flat with a steep rim), how frosted the middle is and where in the rim it ends, and how fine the
 * image is. A thumb is a clear round lens while it is held: the names under it can be read. */
const SHEET = { rim: 30, thick: 56, most: 56, shape: 4, frost: 14, ends: [0.05, 0.94], cell: 2 }, THUMB = { rim: 14, thick: 12, most: 12, shape: 2, frost: 0, ends: [0.25, 0.4], cell: 1 };
/* How far aside a ray ends behind the rim, bent as glass bends it: the same as bent() in picture.js.
 * In 256 steps from the inner end of the rim to the edge, as shares of what an image can say. */
const bend = ({ rim, thick, most, shape }) => Float32Array.from({ length: 257 }, (_, i) => {
  const s = i / 256, rise = Math.max(1 - s ** shape, 1e-4) ** (1 / shape), tilt = thick / rim * (s / rise) ** (shape - 1), after = tilt / Math.sqrt(2.25 + 1.25 * tilt * tilt);
  return 127 * Math.min(1, (rise + 0.5) * thick * (tilt - after) / (1 + tilt * after) / most);
});
function bendRim(el, lens = SHEET) {
  const { rim, most, frost, ends, cell } = lens, w = el.offsetWidth, h_ = el.offsetHeight, radius = Math.min(parseFloat(getComputedStyle(el).borderTopLeftRadius), w / 2, h_ / 2), id = `rim-${w}-${h_}-${radius}-${cell}`;
  if (!w || !h_ || el.bent === id && document.getElementById(id)) return;
  el.bent = id;
  if (!filters.isConnected) document.body.prepend(filters);
  if (!document.getElementById(id)) {
    const canvas = document.createElement('canvas'), c = canvas.getContext('2d', { willReadFrequently: true }), W = canvas.width = Math.ceil(w / cell), H = canvas.height = Math.ceil(h_ / cell), image = c.createImageData(W, H), aside = bend(lens);
    new Uint32Array(image.data.buffer).fill(0xFFFF8080); // the middle: straight through, and frosted
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const dx = (x + 0.5) * w / W - w / 2, dy = (y + 0.5) * h_ / H - h_ / 2, qx = Math.max(0, Math.abs(dx) - w / 2 + radius), qy = Math.max(0, Math.abs(dy) - h_ / 2 + radius), far = Math.hypot(qx, qy);
      if (!far) continue;
      const s = 1 - Math.min(1, Math.max(0, radius - far) / Math.min(rim, radius)), push = aside[Math.round(s * 256)] / far, inside = Math.min(1, Math.max(0, (ends[1] - s) / (ends[1] - ends[0])));
      image.data.set([128 - Math.sign(dx) * qx * push, 128 - Math.sign(dy) * qy * push, 255 * inside * inside * (3 - 2 * inside), 255], (y * W + x) * 4);
    }
    c.putImageData(image, 0, 0);
    const box = { x: 0, y: 0, width: w, height: h_ };
    while (filters.childElementCount > 15) filters.firstChild.remove();
    const holder = document.createElementNS(SVG, 'g'); filters.append(holder);
    render(holder, h('filter', { id, filterUnits: 'userSpaceOnUse', primitiveUnits: 'userSpaceOnUse', 'color-interpolation-filters': 'sRGB', ...box },
      h('feImage', { href: canvas.toDataURL(), result: 'map', preserveAspectRatio: 'none', ...box }),
      h('feColorMatrix', { in: 'map', values: '0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 0 0 1 0 0', result: 'middle' }),
      /* Near the edge a wide stretch of the page is squeezed into every pixel. Three places of it are mixed: one alone would show as steps. */
      h('feGaussianBlur', { in: 'SourceGraphic', stdDeviation: frost ? 1.7 : 0.8, result: 'soft' }), [0.92, 1, 1.08].map((by, i) => h('feDisplacementMap', { in: 'soft', in2: 'map', scale: most * 2 * by, xChannelSelector: 'R', yChannelSelector: 'G', result: 'bent' + i })),
      h('feComposite', { in: 'bent0', in2: 'bent2', operator: 'arithmetic', k2: 0.5, k3: 0.5, result: 'pair' }), h('feComposite', { in: 'pair', in2: 'bent1', operator: 'arithmetic', k2: 0.64, k3: 0.36, result: 'rim' }),
      h('feGaussianBlur', { in: 'SourceGraphic', stdDeviation: frost, result: 'frost' }), h('feComposite', { in: 'frost', in2: 'middle', operator: 'in', result: 'core' }),
      h('feMerge', null, h('feMergeNode', { in: 'rim' }), h('feMergeNode', { in: 'core' }))));
  }
  el.style.setProperty('--rim-lens', `url(#${id})`);
}
/* While the size of a sheet changes it is only frosted: a lens fits one size, and making one takes a while */
const rims = new ResizeObserver((entries) => entries.forEach(({ target }) => {
  clearTimeout(target.rest);
  if (!target.isConnected) return rims.unobserve(target);
  if (target.bent === undefined) return bendRim(target);
  target.bent = ''; target.style.removeProperty('--rim-lens');
  target.rest = setTimeout(bendRim, 90, target);
}));

/* The graphics card has to learn every kind of drawing once, and draws nothing else meanwhile.
 * So each kind is shown at the very start, too faint to see, before anything moves. Resolves
 * when frames come quickly again. */
function rehearse(...kinds) {
  if (document.hidden) return Promise.resolve();
  const stage = document.createElement('div');
  stage.className = 'rehearsal'; stage.inert = true; stage.ariaHidden = 'true';
  document.body.append(stage); render(stage, ...kinds);
  stage.querySelectorAll('.grip > .th').forEach((thumb) => bendRim(thumb, THUMB));
  return new Promise((done) => {
    const end = performance.now() + 3000;
    let last = 0, quick = 0;
    requestAnimationFrame(function wait(now) {
      quick = now - last < 40 ? quick + 1 : 0; last = now;
      if (quick < 8 && now < end) { stage.style.setProperty('--faint', 0.01 + quick % 2 / 500); return requestAnimationFrame(wait); }
      stage.remove(); done();
    });
  });
}

/* Terms, privacy policy and licences: the Markdown they use, as elements. */
function markdown(text) {
  const inline = (s) => s.split(/(\*\*.+?\*\*|`[^`]+`)/).map((part) => part.startsWith('**') ? h('strong', null, part.slice(2, -2)) : part.startsWith('`') ? h('code', null, part.slice(1, -1)) : part);
  const cells = (row) => row.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
  return text.replace(/\r/g, '').split(/\n{2,}/).flatMap((block) => {
    const out = []; let list = null, table = null, para = null;
    for (const line of block.split('\n')) {
      const head = line.match(/^(#{1,6})\s+(.*)/), item = line.match(/^\s*[-*]\s+(.*)/);
      if (head) { out.push(h('h' + Math.min(4, head[1].length + 1), null, inline(head[2]))); list = table = para = null; }
      else if (item) { if (!list) { out.push(list = h('ul')); table = para = null; } list.kids.push(h('li', null, inline(item[1]))); }
      else if (/^\s*\|/.test(line)) {
        if (!table) { out.push(table = h('table')); list = para = null; }
        if (!/^[\s|:-]+$/.test(line)) table.kids.push(h('tr', null, cells(line).map((c) => h(table.kids.length ? 'td' : 'th', null, inline(c)))));
      }
      else if (/^(---+|\*\*\*+)$/.test(line.trim())) { out.push(h('hr')); list = table = para = null; }
      else if (line.trim()) { if (!para) { out.push(para = h('p')); list = table = null; } para.kids.push(inline(line.trim()), / {2}$/.test(line) ? h('br') : ' '); }
    }
    return out;
  });
}
