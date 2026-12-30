/* The news page: the stories, the one that is read, and what they mean for the bots. app.js explains S and D and
 * draws the page around this. What Gemini writes is untrusted text, as everything from outside: see h() in glass.js. */
'use strict';

const TOPICS = [['all', 'All'], ['crypto', 'Crypto'], ['macro', 'Economy'], ['geopolitics', 'World'], ['tech', 'Tech'], ['corporate', 'Filings'], ['prediction', 'Odds'], ['forum', 'Forums']];
const DIRECTIONS = {
  BIDIRECTIONAL: ['Both ways', 'Balanced', 'No strong news either way. The bots may open longs and shorts at their normal size.'],
  LONG_ONLY: ['Long only', 'Leaning up', 'Strong news supports higher prices. The bots open no new shorts until it fades.'],
  SHORT_ONLY: ['Short only', 'Leaning down', 'Strong news weighs on prices. The bots open no new longs until it fades.'],
  HOLD_CASH: ['Nothing new', 'Stand aside', 'Severe news. The bots open nothing new until it fades. Open positions keep their stops.']
};
const topicOf = (story) => tr((TOPICS.find(([key]) => key === story.domain) || [0, 'News'])[1]);
const leaning = (v) => tr(v > 0.1 ? 'Bullish {0}' : v < -0.1 ? 'Bearish {0}' : 'Neutral {0}', sign(v) + num(Math.abs(v)));
const leanTone = (v) => tone(Math.abs(v) > 0.1 ? v : 0);

/* --- Articles ------------------------------------------------------------------------------- */

const articles = new Map(); // story id -> { state, text, bar, reason, share, seconds, ahead }
const ASK_MS = 500, AHEAD = 5, PAUSE_MS = 6000, FAILED_MS = 60000; // so many of the newest are loaded ahead, one after another
let quietUntil = 0, lastRead = null;

/* From the list, a story takes the place of the one before. From anywhere else it is a way to the news, which leads back. */
function showStory(id) { if (S.view === 'news' && !(S.side && isNarrow()) && !S.open) set({ story: id }); else onward({ view: 'news', open: '', side: false, story: id }); readArticle(id); }

/* Full articles are written by Gemini on request, and shown as far as they are written. ahead: loaded in the background,
 * so a failure stays silent. When the light model takes over it begins again: what is there stays until there is more. */
async function readArticle(id, ahead = false) {
  const known = articles.get(id);
  if (known && (known.state !== 'failed' || ahead)) { if (!ahead) known.ahead = false; return; }
  const article = { state: 'loading', share: 0, seconds: 0, text: '', bar: false, ahead }, began = Date.now(), bar = (on) => { article.bar = on; draw(); };
  articles.set(id, article); draw();
  const slow = setTimeout(bar, 250, true), watch = setInterval(async () => {
    article.seconds = Math.floor((Date.now() - began) / 1000);
    const p = await call('get_event_article_progress', id);
    if (p && p.ok && article.state === 'loading') { article.share = Math.max(article.share, p.progress); if (p.text.length > article.text.length) article.text = p.text; draw(); }
  }, ASK_MS);
  const answer = await call('get_event_article', id);
  clearTimeout(slow); clearInterval(watch);
  if (answer && answer.ok) { Object.assign(article, { state: 'ready', text: answer.article, share: 100 }); setTimeout(bar, calm() ? 0 : MOVE_MS, false); } // the bar comes to its end first
  else Object.assign(article, { state: 'failed', text: '', bar: false, reason: (answer && answer.reason) || SILENT.error });
  quietUntil = Date.now() + Math.max((answer && answer.retry_after_sec || 0) * 1000, article.state === 'failed' ? FAILED_MS : PAUSE_MS);
  draw();
}
/* Not all of them: whoever reads one now needs the free requests more */
function readAhead() {
  if (S.view !== 'news' || document.hidden || !D.load_articles_ahead || !D.ai.online || Date.now() < quietUntil || [...articles.values()].some((a) => a.state === 'loading')) return;
  const next = D.events.slice(0, AHEAD).find((e) => !articles.has(e.id));
  if (next) readArticle(next.id, true);
}

/* How much the price has moved since then, in percent. null when that is too long ago for the candles, or only just now. */
function moveSince(ts) {
  for (const candles of [D.candles, D.candles_5m, D.candles_15m]) {
    if (!candles || candles.length < 2 || candles[0].t > ts) continue;
    return candles.at(-1).t <= ts ? null : (D.quote.price / candles.findLast((c) => c.t <= ts).c - 1) * 100;
  }
  return null;
}

/* An article falls into pieces: [kind, text]. Gemini writes them as it was asked to, mostly. A paragraph that became too long
 * is cut between two sentences. */
const LONG = 330, long = (text) => [...text].reduce((sum, c) => sum + (c > '\u2e7f' ? 2 : 1), 0); // a Chinese sign counts as two
function piecesOf(article) {
  return article.split('\n').map((line) => line.trim()).filter((line) => line && !/^[-*_\s]+$/.test(line)).flatMap((line) => {
    const [, verdict] = line.match(/^>\s*(.+)/) || [], [, head] = line.match(/^#{1,6}\s*(.+)/) || line.match(/^\*\*([^*]+)\*\*[:\uff1a]?$/) || [], [, point] = line.match(/^(?:[-*\u2022\u00b7]|\d{1,2}[.)\u3001])\s+(.+)/) || [];
    if (verdict) return [['verdict', verdict]];
    if (head) return [['heading', head.replaceAll('**', '').trim()]];
    if (point) return [['point', point]];
    const parts = [];
    for (const sentence of long(line) > LONG * 1.25 ? line.split(/(?<=[\u3002\uff01\uff1f])|(?<=[.!?])\s+(?=[\p{Lu}"\u201c])/u).map((s) => s.trim()).filter(Boolean) : [line]) {
      const last = parts.at(-1);
      if (last && long(last) + long(sentence) <= LONG) parts[parts.length - 1] = last + (last.at(-1) > '\u2e7f' ? '' : ' ') + sentence; else parts.push(sentence);
    }
    return parts.map((part) => ['text', part]);
  });
}
/* What stands between two pairs of asterisks is strong. A pair that is not closed yet, because the rest is still being written, is left out. */
const strong = (text) => text.split(/\*\*(.+?)\*\*/).map((part, i) => i % 2 ? h('b', { key: i }, part) : part.replaceAll('**', ''));
/* The direction that stands in brackets before a verdict: its words and its sign. null when there is none, or it is not all there yet. */
const CALL = /^\[\s*(UP|DOWN|NONE)?\s*[,/]?\s*(STRONG|MEDIUM|WEAK)?\s*\]?\s*[:\uff1a]?\s*/;
function callOf(verdict) {
  const [, way, force] = verdict.match(CALL) || [], word = { UP: 'Up#price', DOWN: 'Down#price', NONE: 'No effect' }[way], much = { STRONG: 'strong', MEDIUM: 'medium', WEAK: 'weak' }[force];
  return word ? [much && way !== 'NONE' ? tr('{0}, {1}', tr(word), tr(much)) : tr(word), { UP: 1, DOWN: -1, NONE: 0 }[way]] : null;
}
const points = (list, key) => h('ul.points', { key }, list.map((text, i) => h('li', { key: i }, strong(text))));
/* The verdict and the facts stand in boxes of their own, the rest in short paragraphs under headings */
function articleText(text) {
  const pieces = piecesOf(text), out = [], upTo = (kind, from) => { const end = pieces.findIndex(([is], i) => i >= from && is !== kind); return end < 0 ? pieces.length : end; };
  const facts = upTo('verdict', 0), rest = upTo('point', facts), words = (from, to) => pieces.slice(from, to).map(([, piece]) => piece);
  if (facts) {
    const [first] = words(0, 1), said = callOf(first);
    out.push(h('section.box.verdict', { key: 'verdict' }, h('div.rb.w', null, h('h3.up', null, tr('For the price of ETH')), said && h('span', { style: 'color:' + tone(said[1]) }, said[0])), words(0, facts).map((line, i) => h('p', { key: i }, strong(line.replace(CALL, ''))))));
  }
  if (rest > facts) out.push(h('section.box.well', { key: 'facts' }, h('h3.up', null, tr('Key points')), points(words(facts, rest))));
  for (let i = rest; i < pieces.length; i++) {
    const [kind, piece] = pieces[i];
    if (kind === 'point') { const end = upTo('point', i); out.push(points(words(i, end), i)); i = end - 1; }
    else out.push(h(kind === 'heading' ? 'h3.head' : 'p', { key: i }, strong(piece)));
  }
  return out;
}

/* The posts of a forum that a summary is made of: [who, lean, words without links]. None when it is ordinary text. */
function postsOf(summary) {
  const lines = summary.split('\n').map((line) => line.replace(/https?:\/\/\S+/g, '').trim()).filter(Boolean), posts = lines.map((line) => line.match(/^([\w.-]{2,30})(?: \[(\w+)\])?: (.+)$/)).filter(Boolean);
  return posts.length > 1 && posts.length * 2 > lines.length ? posts.map(([, who, lean, words]) => [who, lean, words]) : [];
}
const FEW = 4;
/* What is known of a story before its article is there */
function brief(story) {
  const posts = postsOf(story.summary), all = S.posts === story.id;
  if (!posts.length) return h('p.brief', { key: 'brief', swap: story.summary }, story.summary);
  return h('div.posts', { key: 'posts' }, h('div', null, (all ? posts : posts.slice(0, FEW)).map(([who, lean, words], i) => h('div.post', { key: i }, h('div.r.s.w', null, h('span.m', null, who), ['Bullish', 'Bearish'].includes(lean) && h('span', { class: lean === 'Bullish' ? 'up' : 'down' }, tr(lean))), h('p', null, words))),
    posts.length > FEW && h('button.b.f.w.small', { key: 'more', onclick: () => set({ posts: all ? '' : story.id }) }, all ? tr('Show less') : tr('Show {0} more', posts.length - FEW))));
}

/* The text of an article opens from its first line to where it is written by now, as if light came down over the page. What
 * stands below comes along. so_far: how much is written, -1 for all of it. Until then the last line stays hidden: it still grows. */
const EDGE = 84; // height of the soft edge
SPECIAL.unroll = (el, so_far) => queueMicrotask(() => { // once what stands below is there too
  if (!el.isConnected) return;
  const writing = so_far >= 0, from = el.open || 0, high = Math.max(1, el.offsetHeight), below = el.closest('.sc').getBoundingClientRect().bottom - el.getBoundingClientRect().top;
  const to = writing ? Math.max(from, high - parseFloat(getComputedStyle(el).lineHeight) - 18) : Math.min(high, Math.max(from, below)) + EDGE; // 18: the foot of a box
  if (el.halt) el.halt();
  if (el.push) el.push.end();
  const next = el.nextElementSibling, push = el.push = next && track(next, `translateY(${-high}px)`, 'none');
  const show = (part) => {
    el.open = from + (to - from) * part; el.style.setProperty('--open', el.open + 'px');
    if (push) push(Math.min(1, el.open / high));
    if (part === 1 && !writing) { el.classList.remove('opening'); if (push) push.end(); el.push = null; }
  };
  el.classList.add('opening'); show(0);
  el.halt = tween(show, writing ? ASK_MS + 60 : Math.min(1200, 500 + to - from), 0, writing ? even : curve);
});

/* --- One story ---------------------------------------------------------------------------------- */

function gauge(name, text, color, left, from, to, middle) {
  return h('div', null, h('div.rb', null, h('span', null, name), h('span.w', { style: 'color:' + color }, text)), h('div.tb', null, middle && h('i.tk', { style: '--at:.5' }), h('i.bb', { slide: share(left) })), h('div.rb.m.s', null, h('span', null, from), h('span', null, to)));
}
const leanGauge = (v, none) => gauge(tr('Lean'), none ? tr('None yet') : leaning(v), leanTone(v), 50 + v * 50, tr('Bearish'), tr('Bullish'), true);
const urgencyGauge = (v, none) => gauge(tr('Urgency'), none ? tr('None yet') : tr('{0} of 10', num(v, 1, 0)), 'inherit', v * 10, tr('Can wait'), tr('Act now'));

function reader(story) {
  if (!story) return pane('article.v.reader', GLASS.reader, null, h('div.c.fill.m', { style: 'font-size:17px' }, tr('The first stories arrive about a minute after the start.')));
  const { state, text, bar, share: done, seconds, ahead, reason } = articles.get(story.id) || {}, moved = moveSince(story.ts), waits = state === 'loading' && !text;
  return pane('article.v.reader', GLASS.reader, null, h('div.v.fill', { swap: story.id },
    h('div.rb.from', null, h('span.m.cut', null, tr('{0}, {1}, {2}', topicOf(story), heard(story.source), ago(story.ts))), h('div.r', null,
      moved !== null && h('span.r.since', null, h('span.m', null, tr('ETH since then')), h('span.w', { style: 'color:' + tone(moved) }, digits(percent(moved)))),
      story.has_page && h('button.b.w.link', { onclick: () => call('open_story', story.id) }, tr('Original'), icon('link', 16)))),
    h('h2', { key: 'title ' + story.id, swap: story.headline }, story.headline),
    h('div.well.gauges', null, leanGauge(story.sentiment), urgencyGauge(story.urgency)),
    h('div.sc.fill.text', { tabindex: 0, key: story.id }, h('div.column', null, brief(story),
      text && h('div.flow', { key: 'flow', leave: true, unroll: state === 'loading' ? text.length : -1 }, articleText(text)),
      h('div.after', { key: 'after', flip: true },
        bar && h('div.m.writing.inh', { key: 'writing', leave: true, role: 'status' }, h('div', null, waits ? tr('Gemini is reading the story, {0} s', digits(String(seconds))) : tr('Gemini is writing the full article, {0}', digits(done + '%'))), h('div.tb.bar', null, waits ? h('b.run', { key: 'run' }) : h('i', { key: 'done', slide: done }))),
        state === 'failed' && !ahead && (reason === 'AI offline'
          ? h('div.r.hint.inh', { key: 'offline' }, h('span.m', null, tr('Gemini can write the full article once a key is added.')), h('button.b.f.w.small', { onclick: () => open('settings', { settings: 'ai' }) }, tr('Open settings')))
          : h('div.r.hint.inh', { key: 'failed' }, h('span.m', null, tr('The full article is not available: {0}', heard(reason))), h('button.b.f.w.small', { onclick: () => readArticle(story.id) }, tr('Try again')))),
        story.actions.length > 0 && h('div', { key: 'acts' }, h('h3.h1', null, tr('What the bots did since')), h('div.v', { style: 'gap:12px' }, story.actions.map((a) => h('div.r.act', { key: a.seat }, bead(a.seat), h('span.w', null, nameOf(a.seat)), h('span.m', null, tr('{0}, {1}', heard(a.action), a.time)))))))))));
}

/* --- What they mean for the bots -------------------------------------------------------------------- */

function direction() {
  const m = D.direction, [short, title, text] = DIRECTIONS[m.bias], none = !m.shares.length;
  return panel('section.v.panel.direction', { 'aria-label': tr('Market direction') },
    h('div', null, h('h2.m.h3', null, tr('Market direction')), h('div.title', { swap: title }, tr(title)), oneOf('p.m', tr(text), Object.values(DIRECTIONS).map(([, , words]) => tr(words)))),
    h('div.four', null, stat(tr('Direction'), tr(short)), stat(tr('Risk size'), num(m.risk_multiplier) + 'x'), stat(tr('Confidence'), num(m.confidence * 100, 0) + '%'), stat(tr('Entries blocked'), tr('{0} today', m.blocked_today))),
    h('div.gauges', null, leanGauge(m.lean, none), urgencyGauge(m.urgency, none)));
}

/* What stands behind the direction: the stories of the last hour, those that weigh most first, and what each bot does meanwhile */
const LISTED = {
  stories: () => {
    const shares = D.direction.shares.map(({ id, share: part }) => [D.events.find((e) => e.id === id), part]).filter(([story]) => story);
    return shares.length ? shares.map(([story, part]) => h('button.b.rb.reason', { key: story.id, onclick: () => showStory(story.id) },
      h('span.v.grow', null, h('span.w.headline', null, story.headline), h('span.m.s', null, tr('{0}, {1}', topicOf(story), ago(story.ts)))),
      h('span.e', null, h('span.w', null, num(part * 100, 0) + '%'), h('span.s', { style: 'color:' + leanTone(story.sentiment) }, leaning(story.sentiment)))))
      : h('p.m.empty', { key: 'none' }, tr('No news in the last hour. Older stories no longer count toward the direction.'));
  },
  bots: () => ranked().filter((r) => r.id !== 'you').map((r) => h('button.b.rb.reason', { key: r.id, 'aria-label': tr('{0} details', nameOf(r.id)), onclick: () => unfold(r.id) }, bead(r.id, 28),
    h('span.v.grow', null, h('span.w', null, nameOf(r.id)), h('span.m.s.cut', null, r.side || r.stopped ? holds(r) : heard(r.intent))), r.side !== 0 && h('span.w.e', { style: 'color:' + tone(r.unrealized_pnl) }, digits(dollars(r.unrealized_pnl)))))
};
const reasons = () => panel('section.v.panel.reasons', { 'aria-label': tr('What weighs') }, choice(tr('Panel content'), S.reasons, [['stories', tr('What weighs')], ['bots', tr('What the bots do')]], (next) => set({ reasons: next })),
  h('div.sc.v.fill.inh', { key: S.reasons, tabindex: 0, flip: true, keep: 'reasons ' + S.reasons, 'aria-label': tr(S.reasons === 'stories' ? 'What weighs' : 'What the bots do') }, LISTED[S.reasons]()));

/* Why Gemini reads nothing although there is a key. '' when all is well. */
function troubleWith(a) {
  const wait = Math.ceil(a.retry_sec / 60);
  return wait > 0 ? tr('Quota reached. Next try in about {0} min', wait) : a.trouble === 'quota' ? tr('The quota of your key is used up') : a.trouble === 'connection' ? tr('Google cannot be reached') : '';
}
const light = (trouble) => h('i.dot', { style: `background-color:${trouble ? 'var(--down)' : D.ai.online ? 'var(--up)' : 'rgba(255,255,255,.5)'}` });

/* How Gemini does, in one line, so that the news and the bots have the room. Pressed, it opens and tells the rest. */
function gemini() {
  const a = D.ai, key = S.setup.gemini_key_configured, trouble = key ? troubleWith(a) : '', open_ = S.gemini;
  return panel('section.panel.gemini', { 'aria-label': 'Gemini', grows: true }, h('div', null,
    h('div.rb', null, h('button.r.grow', { 'aria-expanded': String(open_), 'aria-label': tr('Gemini in detail'), onclick: () => set({ gemini: !open_ }) }, light(trouble),
      h('span.v.grow', null, h('span.h3.cut', null, key ? modelName(a.model_in_use) : 'Gemini'), h('span.s.cut', { swap: trouble, style: `color:${trouble ? '#FFC2AB' : 'var(--muted)'}` }, trouble || tr(a.reading ? 'Reading the news' : a.online ? 'Connected' : key ? 'Not connected' : 'No key'))), icon('down', 18, { class: 'turn' + (open_ ? ' on' : '') })),
      key ? h('button.b.f.c.round', { 'aria-label': tr('Read the news again'), tip: tr(a.reading ? 'Reading the news' : 'Read the news again'), disabled: a.reading, onclick: async () => accept(await call('refresh_intel_digest')) }, icon('again', 20, { class: a.reading ? 'spin' : null }))
        : h('button.b.p.w.small', { onclick: () => open('settings', { settings: 'ai' }) }, tr('Add a key'))),
    open_ && h('div.v.plain.inh', { key: 'more' },
      key && a.online && a.model_in_use !== a.model && h('p.m', null, tr('{0} takes no more requests for now, so {1} reads the news', modelName(a.model), modelName(a.model_in_use))),
      key ? [['Requests since the start', a.failed ? tr('{0}, {1} failed', num(a.requests, 0), num(a.failed, 0)) : tr('{0}, none failed', num(a.requests, 0))], ['Tokens used', num(a.tokens, 0)]].map(([name, v]) => h('div.rb', { key: name }, h('span.m', null, tr(name)), h('span.w', null, v)))
        : h('p.m', null, tr('Headlines are sorted by simple rules on this PC. With a free Gemini key they are read in full.')))));
}

/* --- The page ------------------------------------------------------------------------------------------ */

function news() {
  const words = S.search.trim().toLowerCase(), all = D.events, q = D.quote;
  const list = all.filter((e) => (S.topic === 'all' || e.domain === S.topic) && e.headline.toLowerCase().includes(words));
  if (S.order === 'big') list.sort((a, b) => b.urgency - a.urgency);
  /* The one that is read stays, also when newer ones come in or have pushed it off the list */
  const story = all.find((e) => e.id === (S.story || lastRead && lastRead.id)) || (S.story && lastRead && lastRead.id === S.story ? lastRead : list[0] || all[0]);
  lastRead = story;
  return h('main.view.news.in', { key: 'news', leave: true },
    h('header.rb.newshead', null, h('h1', null, tr('News')), h('div.r.h3', null, 'ETH/USD', h('span.spot', null, digits(num(q.price))), h('span', { style: `color:${q.change_24h_pct >= 0 ? 'var(--up)' : '#FFC2AB'}` }, digits(percent(q.change_24h_pct))))),
    pane('section.v.panel.stories', GLASS.panel, { 'aria-label': tr('Stories') },
      h('div.r', { style: 'gap:8px' }, searchField(S.search, tr('Search stories'), (search) => set({ search })), choice(tr('Sort by'), S.order, [['new', tr('Newest')], ['big', tr('Impact')]], (order) => set({ order }), { style: 'width:176px' })),
      h('div.r.topics', { role: 'group', 'aria-label': tr('Topic') }, TOPICS.filter(([key]) => key === 'all' || key === S.topic || all.some((e) => e.domain === key)).map(([key, name]) => h('button.b.w', { key, 'aria-pressed': String(S.topic === key), onclick: () => set({ topic: key }) }, tr(name)))),
      h('div.sc.v.fill.list', { flip: true, keep: 'stories' }, list.map((e) => h('button.b.v.story', { key: e.id, 'aria-pressed': String(!!story && story.id === e.id), onclick: () => showStory(e.id) }, h('span.rb.m.s', null, h('span', null, tr('{0}, {1}', topicOf(e), ago(e.ts))), h('span.w', { style: 'color:' + leanTone(e.sentiment) }, leaning(e.sentiment))), h('span.title', { swap: e.headline }, e.headline))),
        !list.length && h('p.empty', { key: 'none' }, tr(all.length ? 'No story matches. Clear the search or choose All.' : 'The first stories arrive about a minute after the start.')))),
    reader(story), !isNarrow() && h('aside.side', null, direction(), reasons(), gemini()));
}
