/* The chart on the picture: the sun at the newest price, the last 24 hours as mountains, the
 * candles, and the entry, stop and target of the chosen seat.
 *
 * chart.show(input) says what should be there. The chart glides to it, and whatever stands on
 * it (see pin in glass.js) moves in the same steps. While the user joins the bots, the candles
 * are out of the window on the left, and the sun itself comes up in the middle (input.out). */
'use strict';

/* table: heights of the far and the near ridge, the water, and the slow and the fast average.
 * grid: first line, distance of the lines, where the candles end, and top of the water's colours. scale:
 * how clear the lines are.
 * lamp: radius of the sun, how much of it is there, and the time for the waves. The water is still below the
 * chart. It has waves only while the sun is up. */
picture.backdrop('arena', `
  uniform vec4 wash[4], water[4], glow[4], beams[4], sun /* place, reach, light */, grid; uniform vec3 lamp; uniform float averages, scale; uniform sampler2D table;
  float high(int x, int row) { return texelFetch(table, ivec2(clamp(x, 0, textureSize(table, 0).x - 1), row), 0).r; }
  /* How far this point lies below a curve, straight across it */
  float below(float y, int row) {
    int x = int(gl_FragCoord.x); float h = high(x, row), slope = min(abs(high(x + 1, row) - h), abs(h - high(x - 1, row))) * sharp;
    return (y - h) / sqrt(1. + slope * slope);
  }
  void main() {
    vec2 p = here(); float y = p.y / size.y;
    vec3 c = screen(ramp(y, wash, vec4(0, .4, .68, 1)).rgb, ramp(distance(p, sun.xy) / sun.z, glow, vec4(0, .27, 1, 2)).rgb * sun.w);
    c = mix(c, vec3(.063, .118, .173), y < .1375 ? mix(.62, .46, y / .1375) : max(0., mix(.46, 0., (y - .1375) / .1125)));
    c = mix(mix(c, vec3(.094, .18, .243), .26 * cover(below(p.y, 0))), vec3(.094, .18, .243), .2 * cover(below(p.y, 1)));
    float aside = (p.x - sun.x) / lamp.x;
    if (lamp.y > 0.) {
      vec2 q = vec2(aside, (p.y - sun.y) / lamp.x + .62 * lamp.y) / max(lamp.y, .01); float d = length(q);
      c = screen(c, beams[2].rgb * lamp.y * .75 / (1. + d * d / 7.)); c = screen(c, beams[1].rgb * lamp.y * exp(-max(d - .9, 0.) * 1.4));
      c = mix(c, mix(beams[1].rgb, beams[0].rgb, .4 + .6 * sqrt(max(0., 1. - d * d))), smoothstep(1.02, .955, d));
    }
    if (p.y > grid.w && p.y < grid.x + 1.) c = mix(c, vec3(1), .13 * scale * cover(.5 - abs(fract((grid.x + .5 - p.y) / grid.y + .5) - .5) * grid.y));
    vec4 w = ramp((p.y - grid.w) / (size.y - grid.w), water, vec4(0, .5, 1, 2));
    float wet = below(p.y, 2), near = clamp((p.y - sun.y) / (size.y - sun.y), 0., 1.);
    if (wet > -1. && lamp.y > 0. && abs(aside) < 14.) {
      float far = 1. / (near + .11);
      vec2 slope = waves(vec2(aside * far * 1.5, far * 24.), lamp.z) * smoothstep(0., .04, near);
      w.rgb = shine(w.rgb, aside, near, slope, beams[0].rgb, beams[1].rgb, lamp.y * .22);
      w.rgb = candles(w.rgb, aside, near, (size.y - sun.y) / lamp.x, lamp.x, slope, beams[0].rgb, beams[1].rgb);
    }
    c = mix(c, w.rgb, mix(w.a, 1., lamp.y) * cover(wet));
    if (p.x > grid.z) c = mix(c, vec3(1), .7 * sun.w * cover(.75 - abs(p.y - sun.y)));
    c = mix(c, vec3(.663, .831, 1), averages * cover(.8 - abs(below(p.y, 3))));
    c = mix(c, vec3(1, .914, .659), averages * cover(.8 - abs(below(p.y, 4))));
    color = vec4(c + grain(), 1) * share;
  }`, (c, v, { table }) => {
  const wide = window.innerWidth, high = window.innerHeight, columns = table.length / 5, line = (row) => { c.beginPath(); for (let i = 0; i < columns; i += 4) { const y = table[row * columns + i]; if (y < 1e5) c.lineTo(i / columns * wide, y); } };
  const wash = (from, colors, stops) => { const g = c.createLinearGradient(0, from, 0, high); stops.forEach((at, i) => g.addColorStop(at, css(colors.slice(i * 4, i * 4 + 4)))); return g; };
  c.fillStyle = wash(0, v.wash, [0, 0.4, 0.68, 1]); c.fillRect(0, 0, wide, high);
  c.fillStyle = 'rgba(24,46,62,.24)'; [0, 1].forEach((row) => { line(row); c.lineTo(wide, high); c.lineTo(0, high); c.fill(); });
  c.fillStyle = wash(v.grid[3], v.water, [0, 0.5, 1]); line(2); c.lineTo(wide, high); c.lineTo(0, high); c.fill();
  if (v.averages) [[3, '#A9D4FF'], [4, '#FFE9A8']].forEach(([row, color]) => { c.strokeStyle = color; c.lineWidth = 1.6; line(row); c.stroke(); });
});

const chart = (() => {
  const UP = rgba('#7CE7C3'), DOWN = rgba('#FFAB8C'), TEXT = rgba('#F4F9FA'), WHITE = rgba('#FFFFFF'), PILL = rgba('#081C28B8');
  const TIME_GRID = { 1: 1200, 5: 7200, 15: 14400 }; // seconds between time labels, per candle length
  const NOWHERE = 1e6; // height of a curve where there is none

  let W = 0, H = 0;
  let box = { left: 0, right: 0, top: 0, bottom: 0 }; // where candles go; the newest one is at box.right. times: height of the time labels, timesFrom: left end of them, timesShared: the candle under the pointer is described in their place, slack: how far below a level may be drawn, close: how much larger the candles are
  let input = null; // what should be shown
  let now = null; // what is on the picture: numbers on their way to input
  let line = null, oldLine = null; // levels of the chosen seat, and the ones fading out
  let goal = '', lineKey = '', newest = 0, minutes = 1, held = null, ridgesKey = '', table = new Float32Array(0);
  let pace = null, way = null, stop = () => {}; // how the next change moves, and the glide that is under way
  let pushes = [], swimmer = [0, 0]; // where someone swims along the candles, and how far they give way

  /* Labels stay between the top and the bottom of the chart: those of the moment, or those it glides to (box) */
  const clampY = (y, at = now) => Math.max(at.top - 14, Math.min(at.bottom + box.slack, y));
  const step = () => Math.max(8, Math.min(15, box.right / 124)) * (box.close || 1);
  const count = (right, wide) => Math.ceil(right / wide) + 1; // so many candles have room
  const barStart = (t) => Math.floor(t / (60 * input.minutes)) * 60 * input.minutes;
  const last = () => input.candles[input.candles.length - 1];

  /* Where things belong: price to y */
  function geometry() {
    const bars = input.candles.slice(-count(box.right, step())), wanted = input.levels.filter(Boolean);
    let lo = Math.min(input.price, ...bars.map((b) => b.l), ...wanted), hi = Math.max(input.price, ...bars.map((b) => b.h), ...wanted);
    if (hi - lo < input.price * 0.0004) { const middle = (hi + lo) / 2; lo = middle - input.price * 0.0002; hi = middle + input.price * 0.0002; }
    if (held) [lo, hi] = held;
    const k = (box.bottom - box.top) / (hi - lo);
    return { bars, lo, hi, k, y: (price) => box.bottom - (price - lo) * k, price: (y) => lo + (box.bottom - y) / k };
  }

  const ready = () => input && input.price > 0 && input.candles.length > 1 && W > 0;
  /* The same on the picture of the moment */
  const y = (price) => now.zero - now.k * price;
  const back = (t) => Math.max(0, (barStart(last().t) - barStart(t)) / (60 * input.minutes)); // so many candles ago
  const x = (t) => now.right - Math.min(box.right - box.left, Math.max(0, back(t) - now.slip) * now.step);
  /* Whoever comes into the market pushes the newest candle, and the push runs on from candle to candle, like the
   * wave of a crowd: how far the candle n places back is lifted at this moment, in pixels. */
  const lift = (n) => swimmer[1] * Math.exp(-(((now.right - (n - now.slip) * now.step - swimmer[0]) / 80) ** 2)) + pushes.reduce((sum, { at, strong }) => { const age = (performance.now() - at) / 1000 - n * 0.011; return age > 0 ? sum + strong * 1.8 * Math.exp(-n / 70 - age * 3.4) * Math.sin(age * 8) : sum; }, 0);

  /* Heights at which no label covers another: gap apart, as near as can be to where each belongs. The
   * first keeps its place if it can, and the others make way for it. null: this one is not shown. */
  function apart(wanted, gap, at = now) {
    const ys = wanted.slice(), order = ys.map((_, i) => i).filter((i) => ys[i] !== null).sort((a, b) => ys[a] - ys[b] || a - b), first = order.indexOf(0), n = order.length;
    const low = Math.min(at.bottom + box.slack, at.times - 28), high = at.top - 14;
    for (let i = first - 1; i >= 0; i--) ys[order[i]] = Math.min(ys[order[i]], ys[order[i + 1]] - gap);
    for (let i = first + 1; i < n; i++) ys[order[i]] = Math.max(ys[order[i]], ys[order[i - 1]] + gap);
    for (let i = n - 1; i >= 0; i--) ys[order[i]] = Math.min(ys[order[i]], i < n - 1 ? ys[order[i + 1]] - gap : low);
    for (let i = 0; i < n; i++) ys[order[i]] = Math.max(ys[order[i]], i ? ys[order[i - 1]] + gap : high);
    return ys;
  }
  /* The levels of the chosen seat and what is written next to each */
  const levelsOf = (seat, at, frame) => [[seat.waiting ? 'Limit' : 'Entry', seat.entry], ['Stop', seat.stop], ['Target', seat.target]].map(([name, v]) => {
    if (!v) return null;
    const own = at(v), Y = clampY(own, frame), text = `${tr(name)} ${number(v)}`;
    return { v, y: Y, text: own > Y + 1 ? tr('{0}, below view', text) : own < Y - 1 ? tr('{0}, above view', text) : text };
  });
  /* About how wide a tag is. A Chinese sign takes the room of two letters. */
  const tagWidth = (text) => 20 + [...text].reduce((sum, c) => sum + (c > '\u2e80' ? 14.4 : 7.6), 0);
  /* Beads of trades that would cover each other stand side by side: the newest keeps its place, older ones
   * are moved aside. The tags of the chosen seat end before any bead in their way. */
  function sideBySide(g) {
    const at = (t) => Math.max(box.left, box.right - back(t) * step()), beads = [], to = { tag0: -24, tag1: -24, tag2: -24 };
    [...input.trades].sort((a, b) => b.at - a.at).forEach(({ id, at: t, price }) => {
      const own = at(t), Y = clampY(g.y(price), box);
      const beside = (way) => beads.toSorted((a, b) => way * (a.x - b.x)).reduce((X, other) => { const room = Math.sqrt(Math.max(0, 33 ** 2 - (Y - other.y) ** 2)); return Math.abs(X - other.x) < room ? other.x + way * room : X; }, own);
      const left = beside(-1), X = left < box.left ? beside(1) : left;
      beads.push({ id, x: X, y: Y }); to['aside ' + id] = X - own;
    });
    if (input.seat) {
      const tags = levelsOf(input.seat, g.y, box), ys = apart(tags.map((tag) => tag && tag.y), 28, box), own = at(input.seat.at), start = own + (to['aside ' + input.seat.id] || 0);
      tags.forEach((tag, i) => { if (tag) to['tag' + i] = beads.toSorted((a, b) => b.x - a.x).reduce((end, bead) => bead.id !== input.seat.id && Math.abs(bead.y - ys[i]) < 31 && bead.x - 18 < end && bead.x + 18 > end - tagWidth(tag.text) ? bead.x - 24 : end, start - 24) - own; });
    }
    return to;
  }

  function show(next, snap) {
    input = next;
    if (!ready()) return picture.refresh();
    const g = geometry(), { edit, out } = input, base = edit ? edit.entry : now && now.edit > 0.01 ? now.entry : input.price, start = barStart(last().t);
    const to = {
      zero: box.bottom + g.lo * g.k, k: g.k, step: step(), slip: 0, price: input.price, right: box.right, light: box.right + 20, dark: input.dark, averages: input.averages ? 1 : 0, lit: input.offline ? 0 : 1, clock: input.pointed && box.timesShared ? 0 : 1,
      top: box.top, bottom: box.bottom, times: box.times, timesFrom: box.timesFrom,
      words: input.quiet || out ? 0 : 1, sun: 0,
      edit: edit ? 1 : 0, entry: base, stop: edit ? edit.stop || base : base, target: edit ? edit.target || base : base, line: 1, ...sideBySide(g)
    };
    if (out) Object.assign(to, { right: -60, light: W / 2, zero: H * 0.62 + input.price * g.k, sun: input.sun, edit: 0 });
    const levels = edit || out ? null : input.seat, key = edit ? 'edit' : levels ? levels.id + levels.at : '', wanted = JSON.stringify([to, key, start, levels]);
    if (wanted === goal && !snap) return;
    goal = wanted;
    if (!now || snap || calm()) { stop(); way = null; now = to; line = levels; oldLine = null; moved(); }
    else {
      if (input.minutes !== minutes) now.step *= input.minutes / minutes;
      else if (start > newest && newest) now.slip += Math.min(8, (start - newest) / (60 * minutes)); // a new candle pushes the others aside
      if (edit && now.edit < 0.01) Object.assign(now, { entry: base, stop: base, target: base });
      for (const name in to) if (!(name in now)) now[name] = to[name];
      if (key !== lineKey) { oldLine = line && { ...line, tags: [now.tag0, now.tag1, now.tag2] }; Object.assign(now, { line: 0, tag0: to.tag0, tag1: to.tag1, tag2: to.tag2 }); }
      line = levels;
      if (held) Object.assign(now, { entry: base, stop: to.stop, target: to.target }); // follows the finger at once
      glideTo(to);
    }
    pace = null; minutes = input.minutes; newest = start; lineKey = key;
  }
  /* A change of the scene takes its own time (see take). A price that comes in meanwhile bends its way, and does
   * not hurry it. */
  function glideTo(to) {
    const time = performance.now();
    if (way && !pace && way.ends - time > MOVE_MS) {
      for (const name in to) way.from[name] = (now[name] - to[name] * way.share) / (1 - way.share);
      way.to = to; return;
    }
    stop();
    const { ms = MOVE_MS, shape: curve_ } = pace || {}, own = way = { from: { ...now }, to, share: 0, ends: time + ms };
    stop = tween((share) => { own.share = share; for (const name in own.to) now[name] = own.from[name] + (own.to[name] - own.from[name]) * share; moved(); }, ms, 0, curve_);
  }
  function moved() { movePins(); picture.refresh(); }

  /* A new window size applies at once; when only the room for the candles changes, they glide over. */
  function resize(nextBox) {
    const w = window.innerWidth, h_ = window.innerHeight, sameWindow = w === W && h_ === H;
    if (sameWindow && JSON.stringify(nextBox) === JSON.stringify(box)) return;
    W = w; H = h_; box = nextBox;
    if (input) show(input, !sameWindow);
  }

  /* Fills one row of the table with the heights of a line through these points, from left to right */
  function trace(row, columns, xs, ys, outside, smooth) {
    for (let column = 0, i = 0; column < columns; column++) {
      const X = (column + 0.5) * W / columns;
      while (i < xs.length - 2 && xs[i + 1] < X) i++;
      const share = (X - xs[i]) / (xs[i + 1] - xs[i]);
      table[row * columns + column] = outside && (share < 0 || share > 1) ? outside : ys[i] + (ys[i + 1] - ys[i]) * (share <= 0 ? 0 : share >= 1 ? 1 : smooth ? smooth(share) : share);
    }
  }
  /* A ridge runs level through every quarter of an hour, with round slopes between */
  function slope(share) {
    let lo = 0, hi = 1, t = share;
    for (let i = 0; i < 10; i++) { t = (lo + hi) / 2; if (1.5 * t - 1.5 * t * t + t ** 3 < share) lo = t; else hi = t; }
    return t * t * (3 - 2 * t);
  }
  /* Two ridges, near and far, from the same 24 hours. Laid out again when a quarter of an hour has passed. */
  function ridges(columns) {
    const day = input ? input.day : [], key = [day.length, day[day.length - 1], W, H, columns].join(), lo = Math.min(...day), hi = Math.max(...day), there = day.length >= 8 && hi > lo;
    if (key !== ridgesKey) [[1, 0.375, 0.231], [3, 0.48, 0.185]].forEach(([reach, foot, tall], row) => {
      if (!there) return table.fill(NOWHERE, row * columns, (row + 1) * columns);
      const heights = day.map((_, i) => { const near = day.slice(Math.max(0, i - reach), i + reach + 1), mean = near.reduce((a, b) => a + b, 0) / near.length; return (foot - (mean - lo) / (hi - lo) * tall) * H; });
      trace(row, columns, day.map((_, i) => i / (day.length - 1) * W), heights, 0, slope);
    });
    ridgesKey = key;
    return there;
  }

  const numbers = [0, 1, 2].map((n) => new Intl.NumberFormat('en-US', { minimumFractionDigits: n, maximumFractionDigits: n }));
  const number = (v, n = 2) => numbers[n].format(v);

  function paint(pen) {
    const dark = now ? now.dark : input ? input.dark : 0, colors = (...pairs) => pairs.flatMap(([day, night]) => blend(day, night, dark)), columns = pen.columns, D = now, there = ready() && D;
    if (table.length !== columns * 5) { table = new Float32Array(columns * 5).fill(NOWHERE); ridgesKey = ''; }
    const mountains = ridges(columns), backdrop = {
      wash: colors(['#2A4153', '#1A2A3C'], ['#46667A', '#2C4056'], ['#6E8F9C', '#33485E'], ['#5B7E8C', '#22384A']), water: colors(['#82C8CBA8', '#608CBE99'], ['#226E7CE6', '#244A76E6'], ['#185B6B', '#12304E'], ['#185B6B', '#12304E']),
      glow: colors(['#D68652', '#607CB0'], ['#703E2C', '#2C3E64'], ['#000000', '#000000'], ['#000000', '#000000']), beams: colors(['#FFF6E2', '#F7FAFF'], ['#FFBE7E', '#B4C8EE'], ['#D9764A', '#5C7FC4'], ['#000000', '#000000'])
    };
    if (!there) { table.fill(NOWHERE, columns * 2); pen.curves('table', table, 5); return pen.back('arena', { ...backdrop, sun: [0, 0, 1, 0], grid: [0, NOWHERE, NOWHERE, 0], lamp: [1, 0, 0], averages: 0, scale: 0 }); }

    const right = D.right, bars = input.candles.slice(-count(Math.max(right, box.right), Math.min(D.step, step()))), far = bars.length - 1, lifts = bars.map((_, i) => lift(far - i)), sunY = y(D.price) - lifts[far], at = (i) => right - (far - i - D.slip) * D.step, xs = bars.map((_, i) => at(i));
    bars[far] = { ...bars[far], c: D.price, h: Math.max(bars[far].h, D.price), l: Math.min(bars[far].l, D.price) };
    trace(2, columns, xs, bars.map((b, i) => y(b.c) - lifts[i]));
    [[3, 21], [4, 9]].forEach(([row, n]) => { let mean = bars[0].c; if (D.averages > 0.01) trace(row, columns, xs, bars.map((b, i) => y(mean += (b.c - mean) * 2 / (n + 1)) - lifts[i]), NOWHERE); });
    pen.curves('table', table, 5);

    const lo = (D.zero - D.bottom) / D.k, hi = (D.zero - D.top) / D.k, raw = (hi - lo) / Math.max(2, Math.round((D.bottom - D.top) / 90));
    const unit = 10 ** Math.floor(Math.log10(raw)), grid = [1, 2, 5, 10].map((n) => n * unit).find((n) => n >= raw), first = Math.ceil(lo / grid) * grid;
    const time = D.sun > 0.01 ? pen.time : 0;
    pen.curves('day', DAY, 4);
    pen.sun(D.light, sunY, blend('#FFD9A6', '#CFDDFB', dark));
    pen.back('arena', { ...backdrop, trail: [D.sun, D.sun, time], sun: [D.light, sunY, Math.min(640, W * 0.42), D.lit], grid: [y(first), grid * D.k, right, D.top], averages: D.averages, scale: input.quiet && !input.alone ? 1 : D.words,
      lamp: [Math.max(34, H * 0.06), D.sun, time] });

    bars.forEach((b, i) => {
      const own = b.c >= b.o ? UP : DOWN, felt = Math.min(0.6, Math.abs(lifts[i]) / 50), color = felt > 0.01 ? own.map((v) => v + (1 - v) * felt) : own, tall = Math.max(2, Math.abs(y(b.o) - y(b.c)));
      pen.box(xs[i] - 0.8, y(b.h) - lifts[i], 1.6, Math.max(1, y(b.l) - y(b.h)), color);
      pen.box(xs[i] - D.step * 0.33, y(Math.max(b.o, b.c)) - lifts[i], D.step * 0.66, tall, color, 1, Math.min(2.5, tall / 2));
    });
    if (pushes.length) { pushes = pushes.filter(({ at }) => performance.now() - at < 2600); moved(); }
    if (D.words < 0.01) return; // behind the news, the picture needs no numbers

    if (D.edit > 0.01) {
      const X = right - Math.min(264, right * 0.25), w = right + 20 - X, e = clampY(y(D.entry));
      [[D.stop, DOWN], [D.target, UP], [D.entry, WHITE]].forEach(([v, color]) => {
        const Y = clampY(y(v));
        if (Math.abs(Y - e) > 1) pen.box(X, Math.min(Y, e), w, Math.abs(Y - e), color, D.edit * 0.2);
        if (v === D.entry || Math.abs(Y - e) > 1) pen.box(X, Y - 1, w, 2, color, D.edit);
      });
    }
    /* Entry, stop and target of the chosen seat, drawn out from its bead */
    const labels = [];
    [[oldLine, 1 - D.line, 1], [line, Math.min(1, D.line * 1.4), D.line]].forEach(([seat, alpha, grown]) => {
      if (!seat || alpha < 0.01) return;
      const own = x(seat.at), X = own + (D['aside ' + seat.id] || 0), levels = levelsOf(seat, y), ys = apart(levels.map((level) => level && level.y), 28);
      levels.forEach((level, i) => {
        if (!level) return;
        const color = [rgba(seat.color), DOWN, UP][i];
        pen[i || seat.waiting ? 'dashes' : 'box'](X, level.y - 0.9, (right + 20 - X) * grown, 1.8, color, alpha * D.words);
        labels.push([level.text, own + (seat.tags || [D.tag0, D.tag1, D.tag2])[i], ys[i], color, alpha * D.words]);
      });
    });

    pen.above();
    const pill = (text, X, Y, color, alpha, weight, w = pen.width(text, weight) + 20) => { pen.box(X, Y - 13, w, 26, PILL, alpha, 13); pen.write(text, X + 10, Y, color, alpha, weight); };
    /* A price on the scale fades away where the newest price comes */
    for (let v = first; v <= hi; v += grid) { const text = number(v, grid < 1 ? 1 : 0), shown = Math.min(1, (Math.abs(y(v) - sunY) - 34) / 9); if (shown > 0) pill(text, right + 65 - pen.width(text, 500) / 2, y(v), TEXT, D.words * shown, 500); }
    /* What the mountains are, written where no candle is in the way */
    const open = (X, Y) => !(line && X + 106 > x(line.at) && [line.entry, line.stop, line.target].some((v) => v && Math.abs(clampY(y(v)) - Y) < 20)) && !bars.some((b, i) => xs[i] > X - 14 && xs[i] < X + 106 && y(b.h) < Y + 18 && y(b.l) > Y - 18);
    const spot = mountains && [[0.12, 0.3], [0.45, 0.3], [0.7, 0.3], [0.12, 0.36], [0.45, 0.36]].map(([across, down]) => [box.left + (right - box.left) * across, H * down]).find(([X, Y]) => Y > box.top - 10 && open(X, Y));
    if (spot) pen.write(tr('Last 24 hours'), ...spot, TEXT, 0.86 * D.words, 500);
    const every = TIME_GRID[input.minutes], zone = new Date().getTimezoneOffset() * 60;
    if (D.clock > 0.01) bars.forEach((b, i) => { if ((b.t - zone) % every < 60 * input.minutes && xs[i] > D.timesFrom && xs[i] < right - 10) pen.write(clock(b.t), xs[i] - 18, D.times, TEXT, D.clock * D.words * Math.min(1, (xs[i] - D.timesFrom) / 40), 500); });
    labels.forEach(([text, end, Y, color, alpha]) => { const w = pen.width(text, 600) + 20; pill(text, Math.max(box.left - 8, end - w), Y, color, alpha, 600, w); });
  }

  const clock = (t) => new Date(t * 1000).toTimeString().slice(0, 5);

  return {
    show, resize, paint, clock,
    get ready() { return !!ready(); },
    /* Places on the picture of the moment, for what stands on it: a trade, the tags of levels, the newest price */
    trade: ({ id, at, price }) => [x(at) + (now['aside ' + id] || 0), clampY(y(price) - lift(back(at)))],
    tags: (levels, gap) => apart(levels.map((v) => v ? clampY(y(v)) : null), gap),
    get price() { return [now.right, clampY(y(now.price) - lift(0))]; },
    level: (price) => clampY(y(price)),
    priceAt: (height) => geometry().price(height),
    /* The next change of the scene takes so long. shape: see tween() */
    take(ms, shape_) { const own = pace = { ms, shape: shape_ }; setTimeout(() => { if (pace === own) pace = null; }, 200); },
    /* Pushes the newest candle so many pixels up, or down below zero, and the others after it */
    push(strong) { if (!calm()) { pushes.push({ at: performance.now(), strong }); picture.refresh(); } },
    stir(...at) { swimmer = at; },
    /* Keeps the scale still while a level is dragged */
    hold(on) { if (on) { const g = geometry(); held = [g.lo, g.hi]; } else held = null; },
    /* The candle under the pointer */
    barAt(X) {
      const { bars } = geometry(), i = Math.round(bars.length - 1 - (box.right - X) / step());
      return bars[i] && { ...bars[i], x: box.right - (bars.length - 1 - i) * step() };
    }
  };
})();
