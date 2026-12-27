/* The pages of the setup window. SetupWindow.cs shows them and runs the real installer unseen.
 * The host sets SETUP (what is on this computer) before this file runs. */
'use strict';

const VIEW = { sea: 408, x: 368, r: 34, climb: 112 };
const PANEL = { lens: [30, 58, 8], tint: rgba('#0C26346B') };
const S = {
  job: SETUP.mode, stage: 'ask', pct: 0, sheet: '', accepted: SETUP.mode !== 'install' || SETUP.terms === '1',
  desktop: true, wipe: false, dir: SETUP.dir, step: 0, why: ''
};
const tell = (message) => window.chrome.webview.postMessage(message);
const set = (change) => { Object.assign(S, change); draw(); };

/* What each job really does. Every step carries the share of the bar at which it ends. */
const JOBS = {
  install: [['Copy the app', 90], ['Add shortcuts', 100]],
  update: SETUP.oldRemover ? [[`Remove version ${SETUP.from}`, 24], ['Copy the app', 92], ['Register with Windows', 100]] : [['Replace the app', 92], ['Register with Windows', 100]],
  remove: [['Remove the app', 90], ['Remove shortcuts', 100]]
};

const FAILED = {
  denied: ['Nothing was changed', `Windows did not get permission to remove version ${SETUP.from}. Try again and choose Yes when it asks. Your data is safe either way.`],
  folder: ['This folder cannot be used', 'Windows does not let you write there. Choose another folder, then try again.'],
  cancelled: ['Nothing was installed', 'You stopped the installation, and the files copied so far were removed again.'],
  install: ['The installation stopped', 'Not all files could be written. Make sure the disk has room and no other program blocks the folder, then try again.'],
  remove: ['Some files are still there', 'Another program is using them. Close it, then try again.']
};

/* --- Pages ------------------------------------------------------------------- */

const line = (title, text, end, first) => h('div.row', { class: 'row' + (first ? '' : ' ln') }, h('div', null, h('div.h3', null, title), h('div.m.s', { style: 'overflow-wrap:anywhere' }, text)), end);
const cta = (text, onclick, more) => h('button.b.p.cta', { onclick, ...more }, text);
const quiet = (text, onclick) => h('button.b.quiet', { onclick }, text);
const okay = () => icon('check', 24, { class: 'ok' });
const close = () => tell('close');
const savedData = (text) => h('div.v', { class: S.job === 'remove' ? 'v' : 'v ln', style: `gap:10px;padding:${S.job === 'remove' ? '4px 0 14px' : '14px 0'}` },
  h('div', null, h('div.h3', null, 'Saved data'), h('div.m.s', null, S.wipe ? 'Key, settings, portfolios and history are deleted' : text)),
  choice('Saved data', S.wipe, [[false, 'Keep'], [true, 'Delete']], (wipe) => set({ wipe })));
/* A long folder shows its two ends */
const shortPath = (dir) => dir.length < 38 ? dir : dir.slice(0, 12) + '\u2026' + dir.slice(-24);

const ASK = {
  install: () => [
    h('div.row', null,
      h('button.ck.h3', { role: 'checkbox', 'aria-checked': String(S.accepted), onclick: () => set({ accepted: !S.accepted }), style: 'gap:12px;height:44px;padding:0' }, icon('check', 26), 'I accept the terms of use'),
      h('button.b.f.small', { onclick: () => set({ sheet: 'terms' }) }, 'Read')),
    line('Desktop shortcut', 'The Start menu always gets one', toggle('Desktop shortcut', S.desktop, () => set({ desktop: !S.desktop }))),
    line('Folder', h('span', { title: S.dir }, shortPath(S.dir)), h('button.b.f.small', { onclick: () => tell('folder') }, 'Change')),
    SETUP.data === '1' && savedData('Settings and history from an earlier install'),
    h('div.foot', null, cta('Install', start, { disabled: !S.accepted }))
  ],
  update: () => [
    line('Your session stays', 'Portfolios, open positions and history', okay(), true),
    line('Your settings stay', 'Gemini key, folder and shortcuts', okay()),
    SETUP.oldRemover && line('Windows asks once', 'The old version was installed for everyone on this PC, so removing it needs your permission'),
    SETUP.terms !== '1' && line('The terms of use changed', 'Updating means you accept them', h('button.b.f.small', { onclick: () => set({ sheet: 'terms' }) }, 'Read')),
    h('div.foot', null, cta(SETUP.from === SETUP.to ? 'Install again' : 'Update', start))
  ],
  remove: () => [
    SETUP.data === '1' && savedData('Settings and history wait for the next install'),
    line('The app and its shortcuts', SETUP.size || 'Everything in its folder', null, SETUP.data !== '1'),
    h('div.foot', null, h('button.b.cta.remove', { onclick: start }, 'Remove TradeBot0'), quiet('Keep it', close))
  ]
};

const steps = () => [
  JOBS[S.job].map(([name, end], i, all) => {
    const from = i ? all[i - 1][1] : 0, share = Math.max(0, Math.min(1, (S.pct - from) / (end - from))), done = share === 1;
    return h('div.r.step', { key: name, class: 'r step' + (done || S.pct >= from ? ' on' : '') },
      done ? icon('check', 24, { key: 'done', class: 'done inh' })
        : h('svg', { key: 'ring', width: 24, height: 24, viewBox: '0 0 24 24', 'aria-hidden': 'true' }, h('circle', { cx: 12, cy: 12, r: 8 }), h('circle.part', { cx: 12, cy: 12, r: 8, transform: 'rotate(-90 12 12)', ring: share })),
      name);
  }),
  /* Stopping an update halfway would leave a broken app behind, so only a first install can be stopped */
  S.job === 'install' && h('div.foot', null, h('button.b.f.cta', { onclick: cancel, disabled: S.stopping || S.pct > 90 }, S.stopping ? 'Stopping' : 'Cancel'))
];

const tip = (n, title, text) => h('div.r.tip', { class: 'r tip' + (n > 1 ? ' ln' : '') }, h('b', null, n), h('div', null, h('div.h3', null, title), h('div.m.s', null, text)));
const openApp = () => h('div.foot', null, cta('Open TradeBot0', () => tell('open')), quiet('Close', close));
const DONE = {
  install: () => [
    tip(1, 'Prices connect by themselves', 'Nothing to sign up for'),
    tip(2, 'Add a Gemini key if you like', 'Then the bots also react to the news'),
    tip(3, 'Take the sixth seat', 'Trade against the five bots with $100,000 of virtual money'),
    openApp()
  ],
  update: () => [line('Your session was kept', 'The bots go on from where they stopped', okay(), true), openApp()],
  remove: () => [SETUP.data === '1' && line('Saved data', S.kept ? 'Kept for the next install' : 'Deleted', null, true), h('div.foot', null, cta('Close', close))]
};

function words() {
  const remove = S.job === 'remove', update = S.job === 'update', to = SETUP.to, again = SETUP.from === to;
  if (S.stage === 'work') return [h('div.big', { role: 'status' }, digits(S.pct + '%')), h('p', null, remove ? 'Removing TradeBot0' : update ? (again ? `Installing ${to} again` : `Updating to ${to}`) : `Installing version ${to}`)];
  if (S.stage === 'done') return [h('h1', null, remove ? 'Removed' : 'Ready'), h('p', null, remove ? (S.kept ? 'Your settings and history are still here for next time.' : 'TradeBot0 is gone from this computer.') : update ? `Version ${to}. Your session is where you left it.` : 'You will find it in the Start menu.')];
  return [h('h1', null, 'TradeBot0'), h('p', null, remove ? 'Remove it from this computer' : update ? (again ? `Version ${to} is already here. Installing it again repairs it.` : `Update from ${SETUP.from} to ${to}`) : 'Five trading bots and you, on live ETH prices with virtual money.')];
}

const dismiss = () => { if (S.sheet === 'busy') tell('stop waiting'); set({ sheet: '' }); };
const notice = (title, text, ...buttons) => sheet('section.v.sheet.notice.in', { key: S.sheet, leave: true, role: 'alertdialog', 'aria-modal': 'true', 'aria-label': title, tabindex: -1, ref: focusIn }, h('h2', null, title), h('p.m', null, text), buttons);
const focusIn = (el) => setTimeout(() => el.focus({ preventScroll: true }));
const SHEETS = {
  terms: () => sheet('section.v.sheet.terms.in', { key: 'terms', leave: true, role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Terms of use', tabindex: -1, ref: focusIn },
    h('div.rb', null, h('h2.h1', null, 'Terms of use'), h('button.b.f.c', { 'aria-label': 'Close', onclick: dismiss, style: 'width:44px;height:44px' }, icon('close', 18))),
    h('div.sc.doc', { tabindex: 0 }, markdown(SETUP.termsText.replace(/^# .*\n/, ''))),
    S.job === 'install' && cta('Accept', () => set({ accepted: true, sheet: '' }))),
  busy: () => notice('TradeBot0 is still open', `Choose Save and close there. ${S.job === 'remove' ? 'Removing' : S.job === 'update' ? 'The update' : 'The installation'} starts by itself as soon as it has closed.`, h('button.b.f.cta', { onclick: dismiss }, S.job === 'update' ? 'Cancel the update' : 'Cancel')),
  failed: () => notice(...FAILED[S.why], cta('Try again', () => { set({ sheet: '' }); if (S.why !== 'folder') start(); }), quiet('Close', close))
};

const page = document.getElementById('page');
function draw() {
  const modal = !!S.sheet;
  render(page,
    h('div.a.rb.bar', null, h('span.w', null, 'TradeBot0 Setup'), h('div.r', null,
      h('button.b.c', { 'aria-label': 'Minimize', onclick: () => tell('minimize') }, icon('minimize', 18)),
      h('button.b.c', { 'aria-label': 'Close', onclick: () => S.stage === 'work' ? cancel() : close(), disabled: S.stage === 'work' && (S.job !== 'install' || S.stopping || S.pct > 90) }, icon('close', 18)))),
    h('div.a.words', { swap: S.stage, inert: modal }, h('div', { key: S.stage }, words())),
    pane('section.a.v.panel.in', PANEL, { key: S.stage, leave: true, inert: modal }, S.stage === 'ask' ? ASK[S.job]() : S.stage === 'work' ? steps() : DONE[S.job]()),
    modal && h('button.a.scrim.in', { key: 'scrim', leave: true, 'aria-label': 'Close', onclick: S.sheet === 'failed' ? null : dismiss }),
    modal && SHEETS[S.sheet]());
  rise(); picture.look();
}

/* The sun is the progress bar: it comes up while files arrive, and its light reaches candle by candle
 * over the water. It goes down while they leave. sun: how high it stands, and how far its light reaches. */
const sunAt = () => { const part = S.pct / 100; return S.job === 'remove' ? [1 - part, 1 - part] : [0.24 + 0.76 * part, S.stage === 'work' ? part : 1]; };
let sun = sunAt(), goal = sun.join(), stop = () => {};
function rise() {
  const to = sunAt(), from = sun;
  if (to.join() === goal) return;
  goal = to.join(); stop();
  stop = tween((share) => { sun = from.map((v, i) => v + (to[i] - v) * share); picture.refresh(); });
}

/* --- The installer behind the window ------------------------------------------ */

function cancel() { set({ stopping: true }); tell('cancel'); }
function start() { set({ pct: 0, stopping: false }); tell('start ' + JSON.stringify({ dir: S.dir, desktop: S.desktop, wipe: S.wipe })); }

const HEARD = {
  dir: (dir) => set({ dir }),
  busy: () => set({ sheet: 'busy' }),
  working: () => set({ sheet: '', stage: 'work' }),
  /* n percent of step i */
  progress([i, n]) { const all = JOBS[S.job], from = i ? all[i - 1][1] : 0; set({ pct: Math.max(S.pct, Math.round(from + (all[i][1] - from) * n / 100)) }); },
  done(kept) { set({ pct: 100, kept }); setTimeout(() => set({ stage: 'done' }), calm() ? 0 : 700); },
  failed: (why) => set({ stage: 'ask', pct: 0, sheet: 'failed', why })
};
window.chrome.webview.addEventListener('message', ({ data }) => { for (const name in data) HEARD[name](data[name]); });
window.addEventListener('keydown', (e) => { if (e.key === 'Escape' && S.sheet && S.sheet !== 'failed') dismiss(); });
window.addEventListener('contextmenu', (e) => e.preventDefault());
window.addEventListener('resize', draw);

picture.show(document.getElementById('sky'), (pen) => sunrise(pen, VIEW, sun[0], 0, 1, sun[1]));
/* The window shows its own still picture of the sky until this page is ready */
rehearse(
  choice('', 1, [[1, '1'], [2, '2']], null, { class: 'sg grip' }),
  h('div.g', null, toggle('', true), choice('', 1, [[1, '1'], [2, '2']]), h('button.ck', { 'aria-checked': 'true' }, icon('check')), h('button.b.f', null, icon('close'), digits('0')), h('button.b.p', null, '0')),
  sheet('div.notice', { style: 'position:relative;left:0;top:0;width:383px;height:174px' }, h('div.sc', null, '0'))
).then(() => { draw(); tell('ready'); });
