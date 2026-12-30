/* The pages of the setup window. SetupWindow.cs shows them and runs the real installer unseen.
 * The host sets SETUP (what is on this computer) before this file runs. */
'use strict';

const VIEW = { sea: 408, x: 368, r: 34, climb: 112 };
const PANEL = { lens: [30, 58, 8], tint: rgba('#0C26346B') };
/* An app that has its language already keeps it. Everybody else chooses one first, and later on in the app's settings. */
const S = {
  job: SETUP.mode, stage: SETUP.mode === 'install' || SETUP.mode === 'update' && !SETUP.language ? 'language' : 'ask', language: SETUP.language || 'en',
  pct: 0, sheet: '', accepted: SETUP.mode !== 'install' || SETUP.terms === '1', desktop: true, wipe: false, dir: SETUP.dir, step: 0, why: ''
};
const chooses = S.stage === 'language';
speak(S.language);
const tell = (message) => window.chrome.webview.postMessage(message);
const set = (change) => { Object.assign(S, change); draw(); };

/* What each job really does. Every step carries the share of the bar at which it ends. */
const JOBS = {
  install: [['Copy the app', 90], ['Add shortcuts', 100]],
  update: SETUP.oldRemover ? [['Remove version {0}', 24], ['Copy the app', 92], ['Register with Windows', 100]] : [['Replace the app', 92], ['Register with Windows', 100]],
  remove: [['Remove the app', 90], ['Remove shortcuts', 100]]
};

const FAILED = {
  denied: ['Nothing was changed', 'Windows did not get permission to remove version {0}. Try again and choose Yes when it asks. Your data is safe either way.'],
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
  h('div', null, h('div.h3', null, tr('Saved data')), h('div.m.s', null, S.wipe ? tr('Key, settings, portfolios and history are deleted') : text)),
  choice(tr('Saved data'), S.wipe, [[false, tr('Keep')], [true, tr('Delete')]], (wipe) => set({ wipe })));
/* A long folder shows its two ends */
const shortPath = (dir) => dir.length < 33 ? dir : dir.slice(0, 10) + '\u2026' + dir.slice(-21);

const LANGUAGE = () => LANGUAGES.map(([id, name]) => h('button.b.rb.tongue', { key: id, lang: id, 'aria-pressed': String(id === S.language), onclick: () => { speak(id); tell('title ' + tr('TradeBot0 Setup')); set({ language: id, stage: 'ask' }); } }, name, icon('right', 20)));
const ASK = {
  install: () => [
    h('div.row', null,
      h('button.ck.h3', { role: 'checkbox', 'aria-checked': String(S.accepted), onclick: () => set({ accepted: !S.accepted }), style: 'gap:12px;height:44px;padding:0' }, icon('check', 26), tr('I accept the terms of use')),
      h('button.b.f.small', { onclick: () => set({ sheet: 'terms' }) }, tr('Read'))),
    line(tr('Desktop shortcut'), tr('The Start menu always gets one'), toggle(tr('Desktop shortcut'), S.desktop, () => set({ desktop: !S.desktop }))),
    line(tr('Folder'), h('span', { tip: S.dir }, shortPath(S.dir)), h('button.b.f.small', { onclick: () => tell('folder ' + tr('Choose where to install TradeBot0')) }, tr('Change#folder'))),
    SETUP.data === '1' && savedData(tr('Settings and history from an earlier install')),
    h('div.foot', null, cta(tr('Install'), start, { disabled: !S.accepted }))
  ],
  update: () => [
    line(tr('Your session stays'), tr('Portfolios, open positions and history'), okay(), true),
    line(tr('Your settings stay'), tr(SETUP.oldRemover ? 'Gemini key and shortcuts' : 'Gemini key, folder and shortcuts'), okay()),
    SETUP.oldRemover && line(tr('Windows asks once'), tr('The old version was installed for everyone on this PC, so removing it needs your permission')),
    SETUP.terms !== '1' && line(tr('The terms of use changed'), tr('Updating means you accept them'), h('button.b.f.small', { onclick: () => set({ sheet: 'terms' }) }, tr('Read'))),
    h('div.foot', null, cta(tr(SETUP.from === SETUP.to ? 'Install again' : 'Update'), start))
  ],
  remove: () => [
    SETUP.data === '1' && savedData(tr('Settings and history wait for the next install')),
    line(tr('The app and its shortcuts'), SETUP.size || tr('Everything in its folder'), null, SETUP.data !== '1'),
    h('div.foot', null, h('button.b.cta.remove', { onclick: start }, tr('Remove TradeBot0')), quiet(tr('Keep it'), close))
  ]
};

const steps = () => [
  JOBS[S.job].map(([name, end], i, all) => {
    const from = i ? all[i - 1][1] : 0, share = Math.max(0, Math.min(1, (S.pct - from) / (end - from))), done = share === 1;
    return h('div.r.step', { key: name, class: 'r step' + (done || S.pct >= from ? ' on' : '') },
      done ? icon('check', 24, { key: 'done', class: 'done inh' })
        : h('svg', { key: 'ring', width: 24, height: 24, viewBox: '0 0 24 24', 'aria-hidden': 'true' }, h('circle', { cx: 12, cy: 12, r: 8 }), h('circle.part', { cx: 12, cy: 12, r: 8, transform: 'rotate(-90 12 12)', ring: share })),
      tr(name, SETUP.from));
  }),
  /* Stopping an update halfway would leave a broken app behind, so only a first install can be stopped */
  S.job === 'install' && h('div.foot', null, h('button.b.f.cta', { onclick: cancel, disabled: S.stopping || S.pct > 90 }, tr(S.stopping ? 'Stopping' : 'Cancel')))
];

const tip = (n, title, text) => h('div.r.tip', { class: 'r tip' + (n > 1 ? ' ln' : '') }, h('b', null, n), h('div', null, h('div.h3', null, tr(title)), h('div.m.s', null, tr(text))));
const openApp = () => h('div.foot', null, cta(tr('Open TradeBot0'), () => tell('open')), quiet(tr('Close'), close));
const DONE = {
  install: () => [
    tip(1, 'Prices connect by themselves', 'Nothing to sign up for'),
    tip(2, 'Add a Gemini key if you like', 'Then the bots also react to the news'),
    tip(3, 'Take the sixth seat', 'Trade against the five bots with $100,000 of virtual money'),
    openApp()
  ],
  update: () => [line(tr('Your session was kept'), tr('The bots go on from where they stopped'), okay(), true), openApp()],
  remove: () => [SETUP.data === '1' && line(tr('Saved data'), tr(S.kept ? 'Kept for the next install' : 'Deleted'), null, true), h('div.foot', null, cta(tr('Close'), close))]
};

function words() {
  const remove = S.job === 'remove', update = S.job === 'update', { from, to } = SETUP, again = from === to;
  if (S.stage === 'language') return [h('h1', { lang: 'en' }, 'TradeBot0'), LANGUAGES.map(([id], i) => h('p', { key: id, lang: id }, book.get('Choose a language')[i]))];
  if (S.stage === 'work') return [h('div.big', { role: 'status' }, digits(S.pct + '%')), h('p', null, remove ? tr('Removing TradeBot0') : tr(!update ? 'Installing version {0}' : again ? 'Installing {0} again' : 'Updating to {0}', to))];
  if (S.stage === 'done') return [h('h1', null, tr(remove ? 'Removed' : 'Ready')), h('p', null, remove ? tr(S.kept ? 'Your settings and history are still here for next time.' : 'TradeBot0 is gone from this computer.') : update ? tr('Version {0}. Your session is where you left it.', to) : tr('You will find it in the Start menu.'))];
  return [h('h1', { lang: 'en' }, 'TradeBot0'), h('p', null, remove ? tr('Remove it from this computer') : !update ? tr('Five trading bots and you, on live ETH prices with virtual money.') : again ? tr('Version {0} is already here. Installing it again repairs it.', to) : tr('Update from {0} to {1}', from, to))];
}

const dismiss = () => { if (S.sheet === 'busy') tell('stop waiting'); set({ sheet: '' }); };
/* One step back: out of what lies over the page, or to the choice of the language */
function goBack() { if (S.sheet) { if (S.sheet !== 'failed') dismiss(); } else if (S.stage === 'ask' && chooses) set({ stage: 'language' }); }
const notice = (title, text, ...buttons) => sheet('section.v.sheet.notice.in', { key: S.sheet, leave: true, role: 'alertdialog', 'aria-modal': 'true', 'aria-label': title, tabindex: -1, ref: focusIn }, h('h2', null, title), h('p.m', null, text), buttons);
const focusIn = (el) => setTimeout(() => el.focus({ preventScroll: true }));
const SHEETS = {
  terms: () => sheet('section.v.sheet.terms.in', { key: 'terms', leave: true, role: 'dialog', 'aria-modal': 'true', 'aria-label': tr('Terms of use'), tabindex: -1, ref: focusIn },
    h('div.rb', null, h('h2.h1', null, tr('Terms of use')), h('button.b.f.c', { 'aria-label': tr('Close'), onclick: dismiss, style: 'width:44px;height:44px' }, icon('close', 18))),
    h('div.sc.doc', { tabindex: 0 }, markdown((SETUP['TERMS.' + S.language] || SETUP.TERMS).replace(/^# .*\n/, ''))),
    S.job === 'install' && cta(tr('Accept'), () => set({ accepted: true, sheet: '' }))),
  busy: () => notice(tr('TradeBot0 is still open'), tr({ install: 'Choose Save and close there. The installation starts by itself as soon as it has closed.', update: 'Choose Save and close there. The update starts by itself as soon as it has closed.', remove: 'Choose Save and close there. Removing starts by itself as soon as it has closed.' }[S.job]), h('button.b.f.cta', { onclick: dismiss }, tr(S.job === 'update' ? 'Cancel the update' : 'Cancel'))),
  failed: () => notice(tr(FAILED[S.why][0]), tr(FAILED[S.why][1], SETUP.from), cta(tr('Try again'), () => { set({ sheet: '' }); if (S.why !== 'folder') start(); }), quiet(tr('Close'), close))
};

const page = document.getElementById('page');
function draw() {
  const modal = !!S.sheet;
  render(page,
    h('div.a.rb.bar', null, h('div.r', null, S.stage === 'ask' && chooses && h('button.b.c.back.inh', { key: 'back', leave: true, 'aria-label': tr('Back'), tip: [tr('Back'), 'Esc'], onclick: goBack }, icon('right', 18, { style: 'transform:scaleX(-1)' })), h('span.w', { key: 'name', swap: S.language }, tr('TradeBot0 Setup'))), h('div.r', null,
      h('button.b.c', { 'aria-label': tr('Minimize'), onclick: () => tell('minimize') }, icon('minimize', 18)),
      h('button.b.c', { 'aria-label': tr('Close'), onclick: () => S.stage === 'work' ? cancel() : close(), disabled: S.stage === 'work' && (S.job !== 'install' || S.stopping || S.pct > 90) }, icon('close', 18)))),
    h('div.a.words', { swap: S.stage, inert: modal }, h('div', { key: S.stage }, words())),
    pane('section.a.v.panel.in', PANEL, { key: S.stage, leave: true, inert: modal }, S.stage === 'language' ? LANGUAGE() : S.stage === 'ask' ? ASK[S.job]() : S.stage === 'work' ? steps() : DONE[S.job]()),
    modal && h('button.a.scrim.in', { key: 'scrim', leave: true, 'aria-label': tr('Close'), onclick: S.sheet === 'failed' ? null : dismiss }),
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
function start() { set({ pct: 0, stopping: false }); tell('start ' + JSON.stringify({ dir: S.dir, desktop: S.desktop, wipe: S.wipe, language: S.language })); }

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
window.addEventListener('keydown', (e) => { if (e.key === 'Escape') goBack(); });
window.addEventListener('contextmenu', (e) => e.preventDefault());
window.addEventListener('resize', draw);

picture.show(document.getElementById('sky'), (pen) => sunrise(pen, VIEW, sun[0], 0, 1, sun[1]));
/* The window shows its own still picture of the sky until this page is ready */
rehearse(
  choice('', 1, [[1, '1'], [2, '2']], null, { class: 'sg grip' }),
  h('div.g', null, toggle('', true), choice('', 1, [[1, '1'], [2, '2']]), h('button.ck', { 'aria-checked': 'true' }, icon('check')), h('button.b.f', null, icon('close'), digits('0')), h('button.b.p', null, '0')),
  sheet('div.notice', { style: 'position:relative;left:0;top:0;width:383px;height:174px' }, h('div.sc', null, '0'))
).then(() => { draw(); tell('ready'); });
