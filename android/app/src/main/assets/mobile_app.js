/* TradeBot0 for Android V2.1.0 — Smartphone Liquid Glass Application
 * Wires the 4-tab mobile UI, centered strategy popup, and frosted sheets to the
 * 22-method Python bridge (window.pywebview.api) and native Android helpers.
 */
(function () {
  'use strict';

  const TAB_ORDER = ['market', 'bots', 'intel', 'settings'];
  const DEFAULT_MODEL = 'gemini-3.1-flash-lite';
  const bootTs = Date.now();

  const ui = {
    tab: 'market',
    botsSub: 'strategies',
    tf: '1m',
    bars: 60,
    intelFilter: 'all',
    ambient: readStorage('tb0_ambient', 'ocean'),
    masked: readStorage('tb0_masked', '0') === '1',
    keepScreen: readStorage('tb0_keep_screen', '0') === '1',
    activeSheet: null,
    selectedBotId: null,
    selectedEventId: null,
    selectedEventObj: null,
    scrubIdx: null,
    scrubTs: null,
    keyVisible: false,
    apiKeyDraft: '',
    setupModelDraft: DEFAULT_MODEL,
    setupPreloadDraft: false,
    setupProbeMsg: '',
    setupProbeOk: null,
    onboardingMandatory: false,
    pendingUpdate: null,
    updateStatusText: '',
    appVersion: 'V2.1.0',
    allowSelfUpdate: false,
    evolveBusy: false,
    saveBusy: false,
    sheetActionBusy: false,
  };

  const busy = {
    pause: false,
    autoEvolve: false,
    evolveInterval: false,
    preload: false,
    intelRefresh: false,
    exportJournal: false,
    exportLogs: false,
    checkUpdates: false,
    installUpdate: false,
    removeKey: false,
    aiSetupOpen: false,
  };

  let appState = null;
  let setupStatus = null;
  let pollTimer = null;
  let pollInFlight = false;
  let pendingForceFull = false;
  let stateEpoch = 0;
  let liveStartAttempted = false;
  let articleProgressTimer = null;
  let articleReqSeq = 0;
  let legalReqSeq = 0;
  let saveStatusTimer = null;
  let sheetCloseTimer = null;
  let refreshSpinTimer = null;
  let chartDrawRaf = 0;
  let toastTimer = null;
  let lastSheetTrigger = null;
  let flowInitPrice = false;
  let prevSpotPrice = null;
  let lastBotsSig = '';
  let lastBotsIdsSig = '';
  let lastFillsSig = '';
  let lastNewsSig = '';
  const articleCache = Object.create(null);

  function readStorage(key, fallback) {
    try {
      const val = window.localStorage ? window.localStorage.getItem(key) : null;
      return val !== null ? val : fallback;
    } catch (_err) {
      return fallback;
    }
  }

  function writeStorage(key, val) {
    try {
      if (window.localStorage) window.localStorage.setItem(key, String(val));
    } catch (_err) {}
  }

  function escHtml(raw) {
    return String(raw == null ? '' : raw)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function finiteNum(val, fallback) {
    const n = Number(val);
    return Number.isFinite(n) ? n : (fallback !== undefined ? fallback : 0);
  }

  function cleanBotName(raw) {
    return String(raw || '').replace(/\s*\([^)]*\)\s*/g, ' ').replace(/\s+/g, ' ').trim();
  }

  function cleanIntentText(raw, inPos) {
    const txt = String(raw || '').trim();
    if (!txt) return inPos ? 'Position active' : 'Scanning ETH/USD setups';
    if (txt.length > 44) return inPos ? 'Position active' : 'Scanning ETH/USD setups';
    return txt;
  }

  function fmtUsd(val, decimals) {
    const d = decimals !== undefined ? decimals : 2;
    const n = finiteNum(val, 0);
    return '$' + n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function fmtCompactUsd(val) {
    const n = finiteNum(val, 0);
    if (Math.abs(n) >= 1000) return '$' + (n / 1000).toFixed(1) + 'k';
    return '$' + n.toFixed(0);
  }

  function fmtSignedUsd(val) {
    const n = finiteNum(val, 0);
    const sign = n >= 0 ? '+' : '-';
    return sign + '$' + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function fmtSignedPct(val) {
    const n = finiteNum(val, 0);
    const sign = n >= 0 ? '+' : '-';
    return sign + Math.abs(n).toFixed(2) + '%';
  }

  function fmtHms(epochSec) {
    const n = finiteNum(epochSec, 0);
    if (!n) return '--:--';
    const d = new Date(n * 1000);
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    return hh + ':' + mm;
  }

  function showToast(msg) {
    const el = document.getElementById('tb0Toast');
    if (!el || !msg) return;
    el.textContent = String(msg);
    el.classList.remove('hidden');
    void el.offsetWidth;
    el.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.classList.remove('is-visible');
    }, 2200);
  }

  /* ------------------------------------------------------------------------
     Number Flow Odometer (Spot Price Only, Clean Accessibility Label)
     ------------------------------------------------------------------------ */
  function buildNumberFlowInner(str) {
    let html = '';
    for (let i = 0; i < str.length; i++) {
      const ch = str[i];
      if (ch >= '0' && ch <= '9') {
        const idx = parseInt(ch, 10);
        let stack = '';
        for (let d = 0; d < 10; d++) stack += '<span>' + d + '</span>';
        html += '<span class="nf-digit-mask" aria-hidden="true"><span class="nf-digit-stack" style="transform:translateY(-' + (idx * 1.14).toFixed(2) + 'em)">' + stack + '</span></span>';
      } else {
        html += '<span class="nf-sep" aria-hidden="true">' + escHtml(ch) + '</span>';
      }
    }
    return html;
  }

  function applyNumberFlowFlash(el, dir) {
    clearTimeout(el._nfColorTimer);
    el.classList.remove('tick-up', 'tick-down');
    if (dir > 0) el.classList.add('tick-up');
    else if (dir < 0) el.classList.add('tick-down');
    if (dir !== 0) {
      el._nfColorTimer = setTimeout(function () {
        el.classList.remove('tick-up', 'tick-down');
      }, 420);
    }
  }

  function updateNumberFlowEl(el, newStr, dir, animateRoll) {
    if (!el) return;
    if (el.dataset.nfText === newStr && dir === 0) return;
    el.dataset.nfText = newStr;
    el.setAttribute('aria-label', newStr);
    const stacks = el.querySelectorAll('.nf-digit-stack');
    const digitChars = newStr.replace(/[^0-9]/g, '');
    if (!animateRoll || el.dataset.nfLen !== String(newStr.length) || stacks.length !== digitChars.length) {
      el.classList.add('nf-flow');
      el.dataset.nfLen = String(newStr.length);
      el.innerHTML = buildNumberFlowInner(newStr);
      applyNumberFlowFlash(el, animateRoll ? dir : 0);
      return;
    }
    for (let i = 0; i < stacks.length; i++) {
      const d = parseInt(digitChars[i], 10);
      stacks[i].style.transform = 'translateY(-' + (d * 1.14).toFixed(2) + 'em)';
    }
    if (dir !== 0) {
      applyNumberFlowFlash(el, dir);
    }
  }

  /* ------------------------------------------------------------------------
     Bridge Delta Merging & Polling
     ------------------------------------------------------------------------ */
  function mergeStateDelta(delta) {
    if (!delta || typeof delta !== 'object') return appState;
    if (!appState) {
      const cleanInit = Object.assign({}, delta);
      delete cleanInit.start_result;
      appState = cleanInit;
      return appState;
    }
    const prev = appState;
    const merged = Object.assign({}, prev, delta);
    delete merged.start_result;
    if (delta.candles_unchanged && prev.candles) merged.candles = prev.candles;
    if (delta.candles_5m_unchanged && prev.candles_5m) merged.candles_5m = prev.candles_5m;
    if (delta.candles_15m_unchanged && prev.candles_15m) merged.candles_15m = prev.candles_15m;
    if (delta.fills_unchanged && prev.fills) merged.fills = prev.fills;
    if (delta.history_unchanged) {
      if (prev.price_history) merged.price_history = prev.price_history;
      if (prev.ema_fast_history) merged.ema_fast_history = prev.ema_fast_history;
      if (prev.ema_slow_history) merged.ema_slow_history = prev.ema_slow_history;
    }
    if (delta.intel_events_unchanged && prev.intel_hub && prev.intel_hub.events) {
      merged.intel_hub = Object.assign({}, delta.intel_hub || {}, {
        events: prev.intel_hub.events,
      });
    }
    appState = merged;
    return appState;
  }

  function maybeActivateLiveTrading(state) {
    if (!state || !state.is_bootstrapped || state.live_orders_enabled) return;
    if (ui.onboardingMandatory || ui.saveBusy || liveStartAttempted) return;
    if (!window.pywebview || !window.pywebview.api) return;
    liveStartAttempted = true;
    window.pywebview.api.start_live_trading()
      .then(function (st) {
        if (st && st.status !== 'blocked') {
          mergeStateDelta(st);
          renderCurrentView();
        } else {
          liveStartAttempted = false;
        }
      })
      .catch(function () {
        liveStartAttempted = false;
      });
  }

  async function pollState(forceFull) {
    if (document.hidden && !forceFull) return;
    if (!window.pywebview || !window.pywebview.api) return;
    if (pollInFlight) {
      if (forceFull) pendingForceFull = true;
      return;
    }
    pollInFlight = true;
    const needFull = Boolean(forceFull) || !appState;
    const myEpoch = stateEpoch;
    try {
      const delta = await window.pywebview.api.get_state_delta(needFull);
      if (myEpoch !== stateEpoch && !needFull) {
        pendingForceFull = true;
        return;
      }
      mergeStateDelta(delta);
      maybeActivateLiveTrading(appState);
      renderCurrentView();
    } catch (_err) {
      /* Next tick retries silently */
    } finally {
      pollInFlight = false;
      if (pendingForceFull && !document.hidden) {
        pendingForceFull = false;
        pollState(true);
      }
    }
  }

  function startPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollState(true);
    pollTimer = setInterval(function () {
      pollState(false);
    }, 1000);
  }

  /* ------------------------------------------------------------------------
     Ambient & Preferences
     ------------------------------------------------------------------------ */
  function applyAmbient(mode) {
    const valid = (mode === 'aurora' || mode === 'pure') ? mode : 'ocean';
    ui.ambient = valid;
    writeStorage('tb0_ambient', valid);
    const amb = document.getElementById('tb0Ambient');
    if (amb) {
      amb.className = 'tb0-ambient tb0-ambient--' + valid;
    }
    document.body.classList.toggle('tb0-pure', valid === 'pure');
    syncSegGroup('#segAmbient', 'data-ambient', valid, '#segAmbientThumb', ['ocean', 'aurora', 'pure']);
  }

  function applyMaskState(masked, skipPersist) {
    ui.masked = Boolean(masked);
    if (!skipPersist) writeStorage('tb0_masked', ui.masked ? '1' : '0');
    document.querySelectorAll('[data-maskable]').forEach(function (el) {
      el.classList.toggle('tb0-blur', ui.masked);
    });
    const btnMask = document.getElementById('btnBotsMask');
    if (btnMask) btnMask.textContent = ui.masked ? 'Show' : 'Hide';
    setSwitchUi('togMask', ui.masked);
  }

  function setSwitchUi(id, isOn) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.toggle('on', Boolean(isOn));
    el.setAttribute('aria-checked', Boolean(isOn) ? 'true' : 'false');
  }

  function syncSegGroup(containerSel, attr, activeVal, thumbSel, orderedKeys) {
    const container = document.querySelector(containerSel);
    if (!container) return;
    container.querySelectorAll('.seg-btn').forEach(function (btn) {
      btn.classList.toggle('is-active', btn.getAttribute(attr) === String(activeVal));
    });
    const thumb = document.querySelector(thumbSel);
    const idx = orderedKeys.indexOf(activeVal);
    if (thumb && idx >= 0) {
      thumb.style.transform = 'translateX(' + (idx * 100) + '%)';
    }
  }

  function scheduleChartDraw() {
    if (chartDrawRaf) return;
    chartDrawRaf = requestAnimationFrame(function () {
      chartDrawRaf = 0;
      if (ui.tab === 'market') drawPriceChart();
    });
  }

  /* ------------------------------------------------------------------------
     Tab Navigation (Directional Slide + Fade, Mounted Capsule Dock)
     ------------------------------------------------------------------------ */
  function setTab(nextTab) {
    if (TAB_ORDER.indexOf(nextTab) < 0) return;
    const prevIdx = TAB_ORDER.indexOf(ui.tab);
    const nextIdx = TAB_ORDER.indexOf(nextTab);
    if (nextTab !== ui.tab) {
      ui.scrubIdx = null;
      ui.scrubTs = null;
      const dirCls = nextIdx > prevIdx ? 'is-enter-right' : 'is-enter-left';
      ui.tab = nextTab;
      window.scrollTo(0, 0);

      const panelMap = {
        market: 'panelMarket',
        bots: 'panelBots',
        intel: 'panelIntel',
        settings: 'panelSettings',
      };
      TAB_ORDER.forEach(function (t) {
        const panel = document.getElementById(panelMap[t]);
        if (!panel) return;
        panel.classList.remove('is-enter-right', 'is-enter-left', 'is-active');
        if (t === nextTab) {
          panel.classList.remove('hidden');
          void panel.offsetWidth;
          panel.classList.add('is-active', dirCls);
        } else {
          panel.classList.add('hidden');
        }
      });

      const indicator = document.getElementById('tb0TabIndicator');
      if (indicator) {
        indicator.style.transform = 'translateX(' + (nextIdx * 100) + '%)';
      }
      document.querySelectorAll('#tb0TabBar .lg-tab-btn').forEach(function (btn) {
        const active = btn.dataset.tab === nextTab;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-selected', active ? 'true' : 'false');
      });
    }
    renderCurrentView();
    if (nextTab === 'market') scheduleChartDraw();
  }

  /* ------------------------------------------------------------------------
     Market Renderer + Interactive HiDPI Candlestick Chart
     ------------------------------------------------------------------------ */
  function getActiveCandles(state) {
    if (!state) return [];
    let src = state.candles || [];
    if (ui.tf === '5m') {
      src = Array.isArray(state.candles_5m) ? state.candles_5m : [];
    } else if (ui.tf === '15m') {
      src = Array.isArray(state.candles_15m) ? state.candles_15m : [];
    }
    if (!Array.isArray(src)) return [];
    return src.slice(-ui.bars);
  }

  function renderMarket(state) {
    const q = state.quote || {};
    const ind = state.indicators || {};
    const risk = state.risk_telemetry || {};
    const macro = state.macro_commander || {};
    const strategies = Array.isArray(state.strategies) ? state.strategies : [];
    const price = finiteNum(q.price, 0);

    const genEl = document.getElementById('mktGenBadge');
    if (genEl) genEl.textContent = 'Gen #' + finiteNum(state.generation, 1);

    const liveBtn = document.getElementById('btnLivePill');
    const liveLbl = document.getElementById('livePillLabel');
    if (liveBtn && liveLbl) {
      liveBtn.classList.toggle('live-pill--on', !state.paused);
      liveBtn.classList.toggle('live-pill--paused', Boolean(state.paused));
      liveLbl.textContent = state.paused ? 'Paused \u00b7 Paper' : 'Paper';
    }

    const priceEl = document.getElementById('heroPriceFlow');
    if (priceEl) {
      const priceText = price > 0 ? fmtUsd(price, 2) : 'Syncing...';
      const dir = (prevSpotPrice !== null && price > 0) ? (price > prevSpotPrice ? 1 : (price < prevSpotPrice ? -1 : 0)) : 0;
      updateNumberFlowEl(priceEl, priceText, dir, flowInitPrice && price > 0);
      if (price > 0) {
        prevSpotPrice = price;
        flowInitPrice = true;
      }
    }

    const chgPct = finiteNum(q.change_24h_pct, 0);
    const deltaEl = document.getElementById('heroDeltaFlow');
    if (deltaEl) {
      deltaEl.textContent = fmtSignedPct(chgPct) + ' (24h)';
      deltaEl.className = 'hero-delta tb0-mono ' + (chgPct >= 0 ? 'text-up' : 'text-down');
    }

    const rangeEl = document.getElementById('heroRangeText');
    if (rangeEl) {
      const hi = finiteNum(q.high_24h, 0);
      const lo = finiteNum(q.low_24h, 0);
      rangeEl.textContent = (hi > 0 && lo > 0)
        ? ('H ' + fmtUsd(hi, 0) + ' \u00b7 L ' + fmtUsd(lo, 0))
        : 'H -- \u00b7 L --';
    }

    /* 3 KPI Fluid Vials */
    const totalEq = finiteNum(risk.total_equity_usd, 500000);
    const baseEq = strategies.length ? strategies.length * 100000 : 500000;
    const poolRoi = baseEq > 0 ? ((totalEq - baseEq) / baseEq) * 100 : 0;
    const poolPct = Math.max(12, Math.min(92, 50 + poolRoi * 5));
    const vialPool = document.getElementById('vialPool');
    if (vialPool) vialPool.style.height = poolPct.toFixed(0) + '%';
    const kpiPoolVal = document.getElementById('kpiPoolVal');
    const kpiPoolSub = document.getElementById('kpiPoolSub');
    if (kpiPoolVal) kpiPoolVal.textContent = fmtCompactUsd(totalEq);
    if (kpiPoolSub) {
      kpiPoolSub.textContent = fmtSignedPct(poolRoi);
      kpiPoolSub.className = 'kpi-sub tb0-mono ' + (poolRoi >= 0 ? 'text-up' : 'text-down');
    }

    const grossUsd = finiteNum(risk.gross_exposure_usd, 0);
    const grossEth = price > 0 ? (grossUsd / price) : 0;
    const grossLev = finiteNum(risk.gross_leverage, 0);
    const expPct = Math.max(8, Math.min(94, (grossLev / 3.0) * 100));
    const vialExp = document.getElementById('vialExposure');
    if (vialExp) vialExp.style.height = expPct.toFixed(0) + '%';
    const kpiExpVal = document.getElementById('kpiExpVal');
    const kpiExpSub = document.getElementById('kpiExpSub');
    if (kpiExpVal) kpiExpVal.textContent = grossEth.toFixed(2) + ' ETH';
    if (kpiExpSub) kpiExpSub.textContent = grossLev.toFixed(2) + 'x lev';

    const rsi = finiteNum(ind.rsi, 50);
    const atr = finiteNum(ind.atr, 0);
    const vialMom = document.getElementById('vialMomentum');
    if (vialMom) vialMom.style.height = Math.max(8, Math.min(94, rsi)).toFixed(0) + '%';
    const kpiMomVal = document.getElementById('kpiMomVal');
    const kpiMomSub = document.getElementById('kpiMomSub');
    if (kpiMomVal) kpiMomVal.textContent = 'RSI ' + rsi.toFixed(1);
    if (kpiMomSub) kpiMomSub.textContent = 'ATR $' + atr.toFixed(1);

    /* Jump Cards */
    const activeCount = strategies.filter(function (s) { return Boolean(s.in_position); }).length;
    const scanCount = Math.max(0, strategies.length - activeCount);
    const leader = strategies[0] || {};
    const jumpMeta = document.getElementById('jumpBotsMeta');
    const jumpName = document.getElementById('jumpLeaderName');
    const jumpRoi = document.getElementById('jumpLeaderRoi');
    const jumpDot = document.getElementById('jumpLeaderDot');
    if (jumpMeta) jumpMeta.textContent = 'Arena leader \u00b7 ' + activeCount + ' active, ' + scanCount + ' scanning';
    if (jumpName) jumpName.textContent = cleanBotName(leader.name || 'Aggressive Momentum');
    if (jumpRoi) {
      const lRoi = finiteNum(leader.roi_pct, 0);
      jumpRoi.textContent = fmtSignedPct(lRoi);
      jumpRoi.className = 'jump-roi tb0-mono ' + (lRoi >= 0 ? 'text-up' : 'text-down');
    }
    if (jumpDot && leader.color) jumpDot.style.background = leader.color;

    const regUpper = String(macro.regime || 'NORMAL').toUpperCase();
    const jumpMacroDot = document.getElementById('jumpMacroDot');
    if (jumpMacroDot) {
      let dotCls = 'status-dot--emerald';
      if (regUpper === 'BULLISH_SURGE') dotCls = '';
      else if (regUpper === 'BEARISH_PANIC') dotCls = 'status-dot--rose';
      else if (regUpper === 'HIGH_VOLATILITY_CHOP') dotCls = 'status-dot--amber';
      jumpMacroDot.className = 'status-dot' + (dotCls ? ' ' + dotCls : '');
    }
    const regimeText = formatRegimeLabel(regUpper);
    const biasText = formatBiasLabel(macro.directional_bias || 'BIDIRECTIONAL');
    const multVal = finiteNum(macro.risk_multiplier, 1.0).toFixed(2) + 'x';
    const jumpMacroSummary = document.getElementById('jumpMacroSummary');
    if (jumpMacroSummary) jumpMacroSummary.textContent = regimeText + ' \u00b7 ' + biasText + ' \u00b7 ' + multVal;

    drawPriceChart();
  }

  function drawPriceChart() {
    const canvas = document.getElementById('tb0ChartCanvas');
    const wrap = document.getElementById('chartWrap');
    const emptyEl = document.getElementById('chartEmpty');
    const pill = document.getElementById('chartScrubPill');
    if (!canvas || !wrap) return;

    const candles = getActiveCandles(appState);
    if (emptyEl) {
      emptyEl.textContent = ui.tf === '1m'
        ? 'Waiting for live ETH/USD bars...'
        : ('Building ' + ui.tf + ' ETH/USD candles...');
      emptyEl.classList.toggle('hidden', candles.length > 0);
    }

    const w = Math.max(240, wrap.clientWidth);
    const h = Math.max(150, wrap.clientHeight);
    const dpr = Math.min(Math.max(window.devicePixelRatio || 1, 2), 3);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }

    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, w, h);
    if (!candles.length) {
      if (pill) pill.classList.add('hidden');
      ui.scrubIdx = null;
      ui.scrubTs = null;
      ctx.restore();
      return;
    }

    if (ui.scrubTs !== null) {
      const byTs = candles.findIndex(function (k) { return k.t === ui.scrubTs; });
      if (byTs >= 0) ui.scrubIdx = byTs;
    }
    if (ui.scrubIdx !== null && (ui.scrubIdx < 0 || ui.scrubIdx >= candles.length)) {
      ui.scrubIdx = null;
      ui.scrubTs = null;
    }

    const ind = (appState && appState.indicators) || {};
    const q = (appState && appState.quote) || {};
    const padL = 8;
    const padR = 54;
    const padT = 16;
    const padB = 14;
    const plotW = Math.max(60, w - padL - padR);
    const plotH = Math.max(40, h - padT - padB);

    let minP = Infinity;
    let maxP = -Infinity;
    for (let i = 0; i < candles.length; i++) {
      const lo = finiteNum(candles[i].l, candles[i].c);
      const hi = finiteNum(candles[i].h, candles[i].c);
      if (lo < minP) minP = lo;
      if (hi > maxP) maxP = hi;
    }
    if (!Number.isFinite(minP) || !Number.isFinite(maxP) || maxP <= minP) {
      const mid = finiteNum(q.price, 1700);
      minP = mid - 5;
      maxP = mid + 5;
    } else {
      const span = Math.max(0.5, maxP - minP);
      minP -= span * 0.10;
      maxP += span * 0.10;
    }
    const toY = function (p) {
      return padT + ((maxP - p) / (maxP - minP)) * plotH;
    };

    const spot = finiteNum(q.price, candles[candles.length - 1].c);
    const spotPillY = spot > 0 ? Math.max(padT + 8, Math.min(h - padB - 8, toY(spot))) : null;

    /* Subtle horizontal grid + right axis price labels (avoiding spot pill overlap) */
    ctx.font = '10px "TB0Mono", monospace';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    for (let g = 0; g <= 2; g++) {
      const frac = g / 2;
      const gy = padT + frac * plotH;
      const gp = maxP - frac * (maxP - minP);
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(padL, gy);
      ctx.lineTo(padL + plotW, gy);
      ctx.stroke();

      if (spotPillY === null || Math.abs(gy - spotPillY) >= 14) {
        ctx.fillStyle = '#94A3B8';
        ctx.fillText('$' + gp.toFixed(0), padL + plotW + 6, gy);
      }
    }

    /* Reference dashed hairlines drawn behind candles */
    const orbVal = finiteNum(ind.orb_high, 0);
    const meanVal = finiteNum(ind.typical_mean, 0);
    const orbVis = orbVal >= minP && orbVal <= maxP;
    const meanVis = meanVal >= minP && meanVal <= maxP;
    const orbY = orbVis ? toY(orbVal) : null;
    const meanY = meanVis ? toY(meanVal) : null;

    const drawDashLine = function (ry, color) {
      if (ry === null) return;
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(padL, ry);
      ctx.lineTo(padL + plotW, ry);
      ctx.stroke();
      ctx.restore();
    };
    drawDashLine(orbY, 'rgba(167, 139, 250, 0.85)');
    drawDashLine(meanY, 'rgba(251, 191, 36, 0.82)');

    /* Spot price hairline */
    if (spot >= minP && spot <= maxP) {
      const sy = toY(spot);
      ctx.strokeStyle = 'rgba(0, 242, 254, 0.72)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(padL, sy);
      ctx.lineTo(padL + plotW, sy);
      ctx.stroke();
    }

    /* Candles */
    const step = plotW / Math.max(candles.length, 1);
    const bodyW = Math.max(2, Math.min(8, step * 0.64));
    for (let i = 0; i < candles.length; i++) {
      const c = candles[i];
      const cx = padL + step * (i + 0.5);
      const yO = toY(finiteNum(c.o, c.c));
      const yC = toY(finiteNum(c.c, c.o));
      const yH = toY(finiteNum(c.h, c.c));
      const yL = toY(finiteNum(c.l, c.c));
      const up = finiteNum(c.c, 0) >= finiteNum(c.o, 0);
      const col = up ? '#10F5A0' : '#FF4D79';

      ctx.strokeStyle = col;
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.moveTo(cx, yH);
      ctx.lineTo(cx, yL);
      ctx.stroke();

      const top = Math.min(yO, yC);
      const bh = Math.max(2, Math.abs(yO - yC));
      ctx.fillStyle = col;
      ctx.fillRect(cx - bodyW / 2, top, bodyW, bh);
    }

    /* Reference label pills drawn ABOVE candles with clamped overlap avoidance */
    let orbTy = orbY !== null ? Math.max(padT + 8, Math.min(h - padB - 8, orbY - 9)) : null;
    let meanTy = meanY !== null ? Math.max(padT + 8, Math.min(h - padB - 8, meanY - 9)) : null;
    if (orbTy !== null && meanTy !== null && Math.abs(orbTy - meanTy) < 15) {
      if (orbY <= meanY) {
        orbTy = Math.max(padT + 8, Math.min(h - padB - 23, orbY - 9));
        meanTy = Math.min(h - padB - 8, orbTy + 15);
      } else {
        meanTy = Math.max(padT + 8, Math.min(h - padB - 23, meanY - 9));
        orbTy = Math.min(h - padB - 8, meanTy + 15);
      }
    }
    const drawRefPill = function (ty, val, color, label) {
      if (ty === null) return;
      ctx.save();
      ctx.font = '10px "TB0Mono", monospace';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      const txt = label + ' $' + val.toFixed(1);
      const tw = ctx.measureText(txt).width + 10;
      ctx.fillStyle = 'rgba(3, 9, 20, 0.86)';
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(padL + 2, ty - 7, tw, 14, 5);
      else ctx.rect(padL + 2, ty - 7, tw, 14);
      ctx.fill();
      ctx.fillStyle = color;
      ctx.fillText(txt, padL + 7, ty + 0.5);
      ctx.restore();
    };
    drawRefPill(orbTy, orbVal, '#C4B5FD', 'ORB-H');
    drawRefPill(meanTy, meanVal, '#FCD34D', 'MEAN');

    /* Current spot right pill */
    if (spot > 0 && spotPillY !== null) {
      ctx.fillStyle = 'rgba(14, 165, 233, 0.94)';
      const rx = padL + plotW + 3;
      const rw = padR - 5;
      const rh = 16;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(rx, spotPillY - rh / 2, rw, rh, 8);
      else ctx.rect(rx, spotPillY - rh / 2, rw, rh);
      ctx.fill();
      ctx.fillStyle = '#FFFFFF';
      ctx.font = '700 9.5px "TB0Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(spot.toFixed(1), rx + rw / 2, spotPillY + 0.5);
    }

    /* Crosshair scrub overlay */
    if (ui.scrubIdx !== null && ui.scrubIdx >= 0 && ui.scrubIdx < candles.length) {
      const sc = candles[ui.scrubIdx];
      const cx = padL + step * (ui.scrubIdx + 0.5);
      const cy = toY(finiteNum(sc.c, sc.o));
      ctx.save();
      ctx.strokeStyle = 'rgba(0, 242, 254, 0.85)';
      ctx.lineWidth = 1;
      ctx.setLineDash([2, 2]);
      ctx.beginPath();
      ctx.moveTo(cx, padT);
      ctx.lineTo(cx, h - padB);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = '#00F2FE';
      ctx.strokeStyle = '#FFFFFF';
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(cx, cy, 3.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();

      if (pill) {
        const up = finiteNum(sc.c, 0) >= finiteNum(sc.o, 0);
        pill.innerHTML =
          '<span class="text-muted">' + escHtml(fmtHms(sc.t)) + '</span> \u00b7 ' +
          'O' + finiteNum(sc.o).toFixed(0) + ' ' +
          'H' + finiteNum(sc.h).toFixed(0) + ' ' +
          'L' + finiteNum(sc.l).toFixed(0) + ' ' +
          '<span class="' + (up ? 'text-up' : 'text-down') + '">C' + finiteNum(sc.c).toFixed(1) + '</span>';
        pill.classList.remove('hidden');
      }
    } else if (pill) {
      pill.classList.add('hidden');
    }

    ctx.restore();
  }

  function setupChartScrubbing() {
    const wrap = document.getElementById('chartWrap');
    if (!wrap) return;
    let activeId = null;
    let startX = 0;
    let startY = 0;
    let engaged = false;
    let holdTimer = null;

    const scrubAtClientX = function (clientX) {
      const candles = getActiveCandles(appState);
      if (!candles.length) return;
      const rect = wrap.getBoundingClientRect();
      const plotW = Math.max(60, rect.width - 62);
      const relX = Math.max(0, Math.min(plotW, (clientX - rect.left) - 8));
      const idx = Math.max(0, Math.min(candles.length - 1, Math.floor((relX / plotW) * candles.length)));
      ui.scrubIdx = idx;
      ui.scrubTs = candles[idx] ? candles[idx].t : null;
      drawPriceChart();
    };
    const clearScrub = function () {
      clearTimeout(holdTimer);
      holdTimer = null;
      activeId = null;
      engaged = false;
      wrap.style.touchAction = '';
      if (ui.scrubIdx !== null || ui.scrubTs !== null) {
        ui.scrubIdx = null;
        ui.scrubTs = null;
        drawPriceChart();
      }
    };

    wrap.addEventListener('pointerdown', function (e) {
      const candles = getActiveCandles(appState);
      if (!candles.length) return;
      activeId = e.pointerId;
      startX = e.clientX;
      startY = e.clientY;
      engaged = e.pointerType === 'mouse';
      clearTimeout(holdTimer);
      if (engaged) {
        scrubAtClientX(e.clientX);
      } else {
        holdTimer = setTimeout(function () {
          if (activeId !== e.pointerId) return;
          engaged = true;
          wrap.style.touchAction = 'none';
          try { if (wrap.setPointerCapture) wrap.setPointerCapture(e.pointerId); } catch (_err) {}
          scrubAtClientX(startX);
        }, 110);
      }
    });
    wrap.addEventListener('pointermove', function (e) {
      if (activeId !== e.pointerId) return;
      if (!engaged) {
        const dx = Math.abs(e.clientX - startX);
        const dy = Math.abs(e.clientY - startY);
        if (dy > 8 && dy >= dx) {
          clearScrub();
          return;
        }
        if (dx > 8 && dx > dy * 1.15) {
          clearTimeout(holdTimer);
          holdTimer = null;
          engaged = true;
          wrap.style.touchAction = 'none';
          try { if (wrap.setPointerCapture) wrap.setPointerCapture(e.pointerId); } catch (_err) {}
        }
      }
      if (engaged) scrubAtClientX(e.clientX);
    });
    wrap.addEventListener('pointerup', function (e) {
      if (activeId === e.pointerId) clearScrub();
    });
    wrap.addEventListener('pointercancel', function (e) {
      if (activeId === e.pointerId) clearScrub();
    });
    wrap.addEventListener('pointerleave', function (e) {
      if (e.pointerType === 'mouse' && activeId === e.pointerId) clearScrub();
    });
  }

  /* ------------------------------------------------------------------------
     Bots Renderer (2-Row Zero-Truncation Cards + DOM Change Guards)
     ------------------------------------------------------------------------ */
  function sparkSvgHtml(hist, color) {
    const arr = Array.isArray(hist) ? hist : [];
    if (arr.length < 2) {
      return '<svg width="48" height="22" viewBox="0 0 60 36" fill="none"><line x1="4" y1="18" x2="56" y2="18" stroke="' + escHtml(color) + '" stroke-width="1.5" stroke-dasharray="3 3" opacity="0.60"/></svg>';
    }
    const vals = arr.map(function (pt) { return finiteNum(pt.v !== undefined ? pt.v : pt, 100000); });
    const minV = Math.min.apply(null, vals);
    const maxV = Math.max.apply(null, vals);
    const span = maxV - minV;
    const pts = vals.map(function (v, idx) {
      const x = (idx / Math.max(1, vals.length - 1)) * 58 + 1;
      const y = span > 0.01 ? (32 - ((v - minV) / span) * 26) : 18;
      return x.toFixed(1) + ',' + y.toFixed(1);
    }).join(' ');
    return '<svg width="48" height="22" viewBox="0 0 60 36" fill="none"><polyline points="' + pts + '" stroke="' + escHtml(color) + '" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  }

  function buildBotCardFields(b) {
    const roi = finiteNum(b.roi_pct, 0);
    const levNum = b.leverage_enabled ? finiteNum(b.leverage, 1).toFixed(1) + 'x' : '1.0x';
    const inPos = Boolean(b.in_position);
    const side = String(b.position_side || 'LONG').toUpperCase();
    const sideCls = side === 'SHORT' ? 'bot-pos-badge--short' : 'bot-pos-badge--long';
    const sideText = side === 'SHORT' ? 'Short' : 'Long';
    let detailText = cleanIntentText(b.intent, inPos);
    if (inPos && finiteNum(b.qty, 0) > 0 && finiteNum(b.entry_price, 0) > 0) {
      detailText = finiteNum(b.qty, 0).toFixed(2) + ' ETH @ ' + fmtUsd(b.entry_price, 2);
    }
    const statusHtml = inPos
      ? '<span class="bot-pos-badge ' + sideCls + ' tb0-mono">' + sideText + ' \u00b7 ' + escHtml(levNum) + '</span><span class="bot-detail tb0-mono">' + escHtml(detailText) + '</span>'
      : '<span class="bot-lev-quiet tb0-mono">' + escHtml(b.leverage_label || levNum) + ' \u00b7</span><span class="bot-detail">' + escHtml(detailText) + '</span>';
    return {
      roi: roi,
      eqStr: fmtUsd(b.equity, 0),
      roiStr: fmtSignedPct(roi),
      statusHtml: statusHtml,
      sparkHtml: sparkSvgHtml(b.equity_history, b.color || '#00F2FE'),
    };
  }

  function renderBots(state) {
    const strategies = Array.isArray(state.strategies) ? state.strategies : [];
    const fills = Array.isArray(state.fills) ? state.fills : [];
    const risk = state.risk_telemetry || {};
    const gen = finiteNum(state.generation, 1);

    const subEl = document.getElementById('botsGenSub');
    if (subEl) {
      const tradesLbl = state.next_evolve_trades_label || '30 trades left';
      subEl.textContent = 'Gen #' + gen + ' \u00b7 ' + tradesLbl;
    }

    const evolveBtn = document.getElementById('btnEvolveNow');
    if (evolveBtn) {
      const busy = Boolean(state.evolution_running) || ui.evolveBusy;
      evolveBtn.textContent = busy ? 'Evolving...' : 'Evolve';
      evolveBtn.disabled = busy;
    }

    const stratTabBtn = document.querySelector('#botsSeg [data-botssub="strategies"]');
    if (stratTabBtn) stratTabBtn.textContent = 'Strategies (' + strategies.length + ')';

    syncSegGroup('#botsSeg', 'data-botssub', ui.botsSub, '#botsSegThumb', ['strategies', 'activity']);
    const stratView = document.getElementById('botsStrategiesView');
    const actView = document.getElementById('botsActivityView');
    if (stratView) stratView.classList.toggle('hidden', ui.botsSub !== 'strategies');
    if (actView) actView.classList.toggle('hidden', ui.botsSub !== 'activity');

    const totalEq = finiteNum(risk.total_equity_usd, 500000);
    const baseEq = strategies.length ? strategies.length * 100000 : 500000;
    const netUsd = totalEq - baseEq;
    const netPct = baseEq > 0 ? (netUsd / baseEq) * 100 : 0;
    const totalEqEl = document.getElementById('botsTotalEquity');
    const totalPnlEl = document.getElementById('botsTotalPnl');
    if (totalEqEl) totalEqEl.textContent = fmtUsd(totalEq, 0);
    if (totalPnlEl) {
      totalPnlEl.textContent = fmtSignedUsd(netUsd) + ' (' + fmtSignedPct(netPct) + ')';
      totalPnlEl.className = 'equity-delta tb0-mono ' + (netUsd >= 0 ? 'text-up' : 'text-down') + (ui.masked ? ' tb0-blur' : '');
    }

    const listEl = document.getElementById('botsList');
    if (listEl) {
      const idsSig = strategies.map(function (b) { return b.id; }).join('|');
      const sig = String(ui.masked) + '|' + strategies.map(function (b) {
        const eh = Array.isArray(b.equity_history) ? b.equity_history : [];
        const tail = eh.length ? finiteNum(eh[eh.length - 1].v, 0).toFixed(0) : '0';
        return [
          b.id, b.rank, Math.round(finiteNum(b.equity)), finiteNum(b.roi_pct, 0).toFixed(2),
          b.in_position, b.position_side, b.leverage_enabled, b.leverage, b.leverage_label,
          b.qty, b.entry_price, b.intent, eh.length, tail,
        ].join(':');
      }).join('|');
      if (sig !== lastBotsSig) {
        lastBotsSig = sig;
        if (!strategies.length) {
          lastBotsIdsSig = '';
          listEl.innerHTML = '<div class="lg-glass empty-state">Waiting for arena strategies to initialize...</div>';
        } else if (idsSig === lastBotsIdsSig && listEl.querySelectorAll('.bot-card').length === strategies.length) {
          const cards = listEl.querySelectorAll('.bot-card');
          strategies.forEach(function (b, idx) {
            const card = cards[idx];
            if (!card) return;
            const d = buildBotCardFields(b);
            const rEl = card.querySelector('.bot-rank');
            const nEl = card.querySelector('.bot-name');
            const eqEl = card.querySelector('.bot-eq');
            const roiEl = card.querySelector('.bot-roi');
            const stEl = card.querySelector('.bot-status-group');
            const spEl = card.querySelector('.bot-spark');
            if (rEl) {
              rEl.textContent = '#' + finiteNum(b.rank, 1);
              rEl.style.color = b.color || '#E2E8F0';
            }
            if (nEl) nEl.textContent = cleanBotName(b.name || b.id);
            if (eqEl) {
              eqEl.textContent = d.eqStr;
              eqEl.classList.toggle('tb0-blur', ui.masked);
            }
            if (roiEl) {
              roiEl.textContent = d.roiStr;
              roiEl.className = 'bot-roi tb0-mono ' + (d.roi >= 0 ? 'text-up' : 'text-down');
            }
            if (stEl) stEl.innerHTML = d.statusHtml;
            if (spEl) spEl.innerHTML = d.sparkHtml;
          });
        } else {
          lastBotsIdsSig = idsSig;
          listEl.innerHTML = strategies.map(function (b) {
            const d = buildBotCardFields(b);
            return (
              '<button type="button" class="lg-glass bot-card" data-bot-id="' + escHtml(b.id) + '">' +
                '<div class="bot-row-1">' +
                  '<div class="bot-name-group">' +
                    '<span class="lg-clear-chip bot-rank tb0-mono" style="color:' + escHtml(b.color || '#E2E8F0') + '">#' + finiteNum(b.rank, 1) + '</span>' +
                    '<span class="bot-name">' + escHtml(cleanBotName(b.name || b.id)) + '</span>' +
                  '</div>' +
                  '<div class="bot-eq-group">' +
                    '<div class="bot-eq tb0-mono ' + (ui.masked ? 'tb0-blur' : '') + '" data-maskable>' + escHtml(d.eqStr) + '</div>' +
                    '<div class="bot-roi tb0-mono ' + (d.roi >= 0 ? 'text-up' : 'text-down') + '">' + escHtml(d.roiStr) + '</div>' +
                  '</div>' +
                '</div>' +
                '<div class="bot-row-2">' +
                  '<div class="bot-status-group">' + d.statusHtml + '</div>' +
                  '<div class="bot-spark">' + d.sparkHtml + '</div>' +
                '</div>' +
              '</button>'
            );
          }).join('');
        }
      }
    }

    /* Activity Tab */
    const chopEl = document.getElementById('riskChopVal');
    const levEl = document.getElementById('riskLevVal');
    const macroEl = document.getElementById('riskMacroVal');
    if (chopEl) {
      const er = risk.chop_er_20;
      chopEl.textContent = (er !== null && er !== undefined) ? finiteNum(er, 0).toFixed(2) : '--';
      chopEl.className = risk.chop_blocked ? 'text-warn' : 'text-up';
    }
    if (levEl) levEl.textContent = finiteNum(risk.gross_leverage, 0).toFixed(2) + 'x';
    if (macroEl) {
      macroEl.textContent = finiteNum(risk.macro_risk_mult, 1).toFixed(2) + 'x';
      macroEl.style.color = '#7DD3FC';
    }

    const fillsEl = document.getElementById('fillsList');
    if (fillsEl) {
      const topFill = fills[0] || {};
      const fSig = [
        String(ui.masked), fills.length, topFill.seq || 0, topFill.time || '',
        topFill.strategy || '', topFill.action_label || '', topFill.price || 0, topFill.pnl || 0,
      ].join(':');
      if (fSig !== lastFillsSig) {
        lastFillsSig = fSig;
        if (!fills.length) {
          fillsEl.innerHTML = '<div class="lg-glass empty-state">No live executions yet. Bots are evaluating market structure and Monte Carlo EV odds.</div>';
        } else {
          fillsEl.innerHTML = fills.slice(0, 40).map(function (f) {
            const isEntry = Boolean(f.is_entry);
            const pnlVal = finiteNum(f.pnl, 0);
            const pnlTxt = isEntry ? 'Entry' : fmtSignedUsd(pnlVal);
            const pnlCls = isEntry ? 'text-muted' : (pnlVal >= 0 ? 'text-up' : 'text-down');
            const actionTxt = String(f.action_label || f.side || 'FILL');
            const maskCls = ui.masked ? ' tb0-blur' : '';
            return (
              '<div class="lg-glass fill-card">' +
                '<div class="fill-row-1">' +
                  '<div class="fill-top">' +
                    '<span class="lg-clear-chip chip-mono">' + escHtml(actionTxt) + '</span>' +
                    '<span class="fill-bot">' + escHtml(cleanBotName(f.strategy || '')) + '</span>' +
                  '</div>' +
                  '<div class="fill-pnl tb0-mono ' + pnlCls + (isEntry ? '' : maskCls) + '" ' + (isEntry ? '' : 'data-maskable') + '>' + escHtml(pnlTxt) + '</div>' +
                '</div>' +
                '<div class="fill-row-2">' +
                  '<div class="fill-meta">' + escHtml(f.reason || '') + ' \u00b7 ' + escHtml(f.time || '') + '</div>' +
                  '<div class="fill-qty tb0-mono' + maskCls + '" data-maskable>' + finiteNum(f.qty, 0).toFixed(2) + ' ETH @ ' + escHtml(fmtUsd(f.price, 2)) + '</div>' +
                '</div>' +
              '</div>'
            );
          }).join('');
        }
      }
    }
  }

  /* ------------------------------------------------------------------------
     Intel Renderer
     ------------------------------------------------------------------------ */
  function formatRegimeLabel(raw) {
    const upper = String(raw || 'NORMAL').toUpperCase();
    if (upper === 'BULLISH_SURGE') return 'Bullish Surge';
    if (upper === 'BEARISH_PANIC') return 'Bearish Panic';
    if (upper === 'HIGH_VOLATILITY_CHOP') return 'High Vol Chop';
    return 'Normal';
  }

  function formatBiasLabel(raw) {
    const upper = String(raw || 'BIDIRECTIONAL').toUpperCase();
    if (upper === 'LONG_ONLY') return 'Long Only';
    if (upper === 'SHORT_ONLY') return 'Short Only';
    if (upper === 'HOLD_CASH') return 'Hold Cash';
    return 'Bidirectional';
  }

  function eventMatchesFilter(evt, filter) {
    if (filter === 'all') return true;
    const dom = String(evt.domain || '').toLowerCase();
    const tickers = Array.isArray(evt.tickers) ? evt.tickers.map(function (t) { return String(t).toLowerCase(); }) : [];
    const text = ((evt.headline || '') + ' ' + (evt.summary || '') + ' ' + tickers.join(' ')).toLowerCase();
    if (filter === 'crypto') return dom === 'crypto' || tickers.indexOf('eth') >= 0 || tickers.indexOf('btc') >= 0 || /\b(eth|ethereum|btc|bitcoin|crypto|defi|sol)\b/.test(text);
    if (filter === 'macro') return dom === 'macro' || dom === 'fx' || /\b(yield|inflation|treasury|gdp|tariff|macro|fx|dollar)\b/.test(text);
    if (filter === 'fed') return /\b(fed|fomc|pce|cpi|powell|rate cut|rate hike|central bank)\b/.test(text);
    if (filter === 'tech') return dom === 'tech' || /\b(semi|semiconductor|ai|nvda|nvidia|gpu|chip|tsmc)\b/.test(text);
    return true;
  }

  function renderIntel(state) {
    const hub = state.intel_hub || {};
    const ai = hub.ai || {};
    const macro = hub.macro_state || state.macro_commander || {};
    const sync = hub.sync || {};
    const events = Array.isArray(hub.events) ? hub.events : [];

    const aiStatus = String(ai.status || 'STANDBY').toUpperCase();
    const diag = String(ai.diagnosis || 'ok');
    const pillDot = document.getElementById('aiPillDot');
    const pillLbl = document.getElementById('aiPillLabel');
    if (pillDot && pillLbl) {
      if (diag === 'quota_exhausted') {
        pillDot.className = 'status-dot status-dot--amber';
        pillLbl.textContent = 'Quota Limit';
      } else if (aiStatus === 'ONLINE') {
        pillDot.className = 'status-dot status-dot--emerald';
        pillLbl.textContent = 'Gemini Online';
      } else {
        pillDot.className = 'status-dot status-dot--amber';
        pillLbl.textContent = 'Gemini Standby';
      }
    }

    const regUpper = String(macro.regime || 'NORMAL').toUpperCase();
    const badgeEl = document.getElementById('macroRegimeBadge');
    if (badgeEl) {
      badgeEl.textContent = formatRegimeLabel(regUpper);
      let regCls = 'regime-badge--normal';
      if (regUpper === 'BULLISH_SURGE') regCls = 'regime-badge--bull';
      else if (regUpper === 'BEARISH_PANIC') regCls = 'regime-badge--bear';
      else if (regUpper === 'HIGH_VOLATILITY_CHOP') regCls = 'regime-badge--chop';
      badgeEl.className = 'regime-badge ' + regCls;
    }

    const biasEl = document.getElementById('macroBiasMult');
    if (biasEl) {
      biasEl.textContent = formatBiasLabel(macro.directional_bias) + ' \u00b7 ' + finiteNum(macro.risk_multiplier, 1).toFixed(2) + 'x';
    }
    const hlEl = document.getElementById('macroHeadline');
    if (hlEl) {
      hlEl.textContent = macro.active_headline || 'Macro regime balanced. Monitoring recent news telemetry.';
    }

    const syncRow = document.getElementById('intelSyncRow');
    const syncFill = document.getElementById('intelSyncFill');
    const syncLbl = document.getElementById('intelSyncLabel');
    const stage = String(sync.stage || 'idle');
    const activeStages = ['checking', 'fetching', 'processing', 'forum', 'synthesizing'];
    if (syncRow && syncFill && syncLbl) {
      if (activeStages.indexOf(stage) >= 0) {
        syncRow.classList.remove('hidden');
        syncFill.style.width = Math.max(8, Math.min(100, finiteNum(sync.percent, 25))) + '%';
        syncLbl.textContent = sync.detail || 'Syncing...';
      } else {
        syncRow.classList.add('hidden');
      }
    }

    document.querySelectorAll('#intelFilterRow .filter-chip').forEach(function (chip) {
      chip.classList.toggle('is-active', chip.dataset.filter === ui.intelFilter);
    });

    const filtered = events.filter(function (evt) {
      return eventMatchesFilter(evt, ui.intelFilter);
    });

    const newsEl = document.getElementById('newsList');
    if (newsEl) {
      const digest = filtered.map(function (e) {
        return [e.id, e.sentiment, e.headline || e.raw_title || ''].join(':');
      }).join('|');
      const nSig = ui.intelFilter + '|' + (events.length ? 1 : 0) + '|' + filtered.length + '|' + digest;
      if (nSig !== lastNewsSig) {
        lastNewsSig = nSig;
        if (!filtered.length) {
          newsEl.innerHTML = '<div class="lg-glass empty-state">' +
            (events.length ? 'No stories match this filter yet.' : 'Fetching live crypto & macro intelligence streams...') +
            '</div>';
        } else {
          newsEl.innerHTML = filtered.map(function (evt) {
            const sent = finiteNum(evt.sentiment, 0);
            const sentCls = sent > 0.15 ? 'text-up' : (sent < -0.15 ? 'text-down' : 'text-muted');
            const sentWord = sent > 0.15 ? 'Bullish' : (sent < -0.15 ? 'Bearish' : 'Neutral');
            const sentTxt = (sent >= 0 ? '+' : '') + sent.toFixed(2) + ' ' + sentWord;
            const tickers = Array.isArray(evt.tickers) ? evt.tickers.slice(0, 4) : [];
            return (
              '<button type="button" class="lg-glass news-card" data-event-id="' + escHtml(evt.id) + '">' +
                '<div class="news-top">' +
                  '<span class="news-source">' + escHtml(evt.source || 'News') + ' \u00b7 ' + escHtml(evt.time || '') + '</span>' +
                  '<span class="news-sent tb0-mono ' + sentCls + '">' + escHtml(sentTxt) + '</span>' +
                '</div>' +
                '<div class="news-headline">' + escHtml(evt.headline || evt.raw_title || '') + '</div>' +
                '<p class="news-summary">' + escHtml(evt.summary || '') + '</p>' +
                '<div class="news-bottom">' +
                  '<div class="ticker-row">' +
                    tickers.map(function (t) { return '<span class="lg-clear-chip ticker-chip tb0-mono">' + escHtml(t) + '</span>'; }).join('') +
                  '</div>' +
                  '<span class="read-more-link">Read brief &rsaquo;</span>' +
                '</div>' +
              '</button>'
            );
          }).join('');
        }
      }
    }
  }

  /* ------------------------------------------------------------------------
     Settings Renderer
     ------------------------------------------------------------------------ */
  function renderSettings(state) {
    setSwitchUi('togLiveFeed', !state.paused);
    const liveSub = document.getElementById('setLiveSub');
    if (liveSub) liveSub.textContent = state.paused ? 'Feed paused (Paper)' : 'Simulated ETH/USD paper arena';

    const autoEvOn = Boolean(state.auto_evolve_enabled);
    setSwitchUi('togAutoEvolve', autoEvOn);
    const autoEvSub = document.getElementById('setAutoEvolveSub');
    if (autoEvSub) {
      autoEvSub.textContent = autoEvOn ? 'Scheduled evolution or 30 trades' : 'Paused \u00b7 manual evolution only';
    }
    const selInt = document.getElementById('selEvolveInterval');
    if (selInt && state.auto_evolve_interval_sec && document.activeElement !== selInt) {
      const ivStr = String(state.auto_evolve_interval_sec);
      if (Array.prototype.some.call(selInt.options, function (opt) { return opt.value === ivStr; })) {
        selInt.value = ivStr;
      }
    }

    const prefs = state.ui_prefs || {};
    setSwitchUi('togPreload', Boolean(prefs.preload_intel_articles));
    setSwitchUi('togKeepScreen', ui.keepScreen);
    setSwitchUi('togMask', ui.masked);

    const verBadge = document.getElementById('settingsVersionBadge');
    if (verBadge) verBadge.textContent = ui.appVersion;

    const aiKeySub = document.getElementById('setAiKeySub');
    if (aiKeySub) {
      const model = (setupStatus && setupStatus.gemini_model) || prefs.gemini_model || DEFAULT_MODEL;
      const hubAi = (state.intel_hub && state.intel_hub.ai) || {};
      const hubOnline = String(hubAi.status || '').toUpperCase() === 'ONLINE';
      const keyOk = setupStatus ? Boolean(setupStatus.gemini_key_configured) : hubOnline;
      const aiOnline = hubOnline || Boolean(setupStatus && setupStatus.ai_online && keyOk);
      const statusTxt = aiOnline ? 'Connected' : (keyOk ? 'Key Saved (Standby)' : 'Pure Math Standby');
      aiKeySub.textContent = statusTxt + ' \u00b7 ' + model;
    }

    const updSub = document.getElementById('setUpdateSub');
    const updRow = document.getElementById('updateInstallRow');
    if (updSub) {
      if (ui.pendingUpdate && ui.pendingUpdate.latest_version) {
        updSub.textContent = 'Available: ' + ui.pendingUpdate.latest_version;
      } else {
        updSub.textContent = ui.updateStatusText || ('Current: ' + ui.appVersion);
      }
    }
    if (updRow) {
      const canInstall = Boolean(ui.pendingUpdate && ui.pendingUpdate.download_url && ui.allowSelfUpdate);
      updRow.classList.toggle('hidden', !canInstall);
    }
  }

  function updateOfflineBanner(state) {
    const banner = document.getElementById('tb0OfflineBanner');
    if (!banner || !state) return;
    const q = state.quote || {};
    const readyForOfflineNotice = (Date.now() - bootTs > 10000) || Boolean(state.is_bootstrapped);
    const showOffline = Boolean(q.is_offline) && !ui.onboardingMandatory && readyForOfflineNotice;
    banner.classList.toggle('hidden', !showOffline);
  }

  function renderCurrentView() {
    if (!appState) return;
    updateOfflineBanner(appState);
    if (ui.tab === 'market') renderMarket(appState);
    else if (ui.tab === 'bots') renderBots(appState);
    else if (ui.tab === 'intel') renderIntel(appState);
    else if (ui.tab === 'settings') renderSettings(appState);

    updateOpenSheetLive();
  }

  /* ------------------------------------------------------------------------
     Bottom Sheet Portal (No 1Hz DOM Wipes — In-Place Live Metric Updates)
     ------------------------------------------------------------------------ */
  function getSheetFocusables(container) {
    if (!container) return [];
    const sel = 'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    return Array.prototype.slice.call(container.querySelectorAll(sel));
  }

  function openSheet(kind) {
    clearTimeout(sheetCloseTimer);
    sheetCloseTimer = null;
    clearTimersOnSheetClose();
    if (!ui.activeSheet && document.activeElement && document.activeElement !== document.body) {
      lastSheetTrigger = document.activeElement;
    }
    ui.activeSheet = kind;
    ui.sheetActionBusy = false;
    const stage = document.getElementById('tb0Stage');
    if (stage) {
      stage.style.transformOrigin = '50% ' + Math.round(window.scrollY + window.innerHeight * 0.45) + 'px';
    }
    document.documentElement.classList.add('has-sheet');
    document.body.classList.add('has-sheet');
    const host = document.getElementById('tb0SheetHost');
    if (host) {
      host.classList.remove('hidden');
      host.setAttribute('aria-hidden', 'false');
    }
    renderActiveSheetBody();
    if (host) {
      const dialog = host.querySelector('[role="dialog"]');
      const focusables = getSheetFocusables(dialog || host);
      const target = focusables[0] || dialog;
      if (target && typeof target.focus === 'function') {
        requestAnimationFrame(function () {
          try { target.focus({ preventScroll: true }); } catch (_e) { target.focus(); }
        });
      }
    }
  }

  function closeSheet(force) {
    if (ui.sheetActionBusy && !force) return;
    if (ui.onboardingMandatory && !force) return;
    clearTimersOnSheetClose();
    ui.activeSheet = null;
    ui.sheetActionBusy = false;
    document.documentElement.classList.remove('has-sheet');
    document.body.classList.remove('has-sheet');
    const host = document.getElementById('tb0SheetHost');
    const finishClear = function () {
      sheetCloseTimer = null;
      if (ui.activeSheet) return;
      if (host) {
        host.classList.add('hidden');
        host.setAttribute('aria-hidden', 'true');
        host.innerHTML = '';
      }
      if (lastSheetTrigger && typeof lastSheetTrigger.focus === 'function' && document.contains(lastSheetTrigger)) {
        const toRestore = lastSheetTrigger;
        lastSheetTrigger = null;
        requestAnimationFrame(function () {
          try { toRestore.focus({ preventScroll: true }); } catch (_e) { toRestore.focus(); }
        });
      } else {
        lastSheetTrigger = null;
      }
    };
    if (!force && host && host.firstElementChild) {
      const bd = host.querySelector('.lg-sheet-backdrop, .lg-modal-backdrop');
      const panel = host.querySelector('.lg-sheet-panel, .lg-modal-panel');
      if (bd) bd.classList.add('is-closing');
      if (panel) panel.classList.add('is-closing');
      clearTimeout(sheetCloseTimer);
      sheetCloseTimer = setTimeout(finishClear, 185);
    } else {
      clearTimeout(sheetCloseTimer);
      finishClear();
    }
  }

  function clearTimersOnSheetClose() {
    if (articleProgressTimer) {
      clearInterval(articleProgressTimer);
      articleProgressTimer = null;
    }
    if (saveStatusTimer) {
      clearInterval(saveStatusTimer);
      saveStatusTimer = null;
    }
  }

  function computeBotSheetValues(b) {
    const roi = finiteNum(b.roi_pct, 0);
    const levLabel = b.leverage_label || 'Spot 1x';
    const inPos = Boolean(b.in_position);
    const side = String(b.position_side || 'LONG').toUpperCase();
    const qty = finiteNum(b.qty, 0);
    const statusCls = inPos
      ? ('bot-pos-badge tb0-mono ' + (side === 'SHORT' ? 'bot-pos-badge--short' : 'bot-pos-badge--long'))
      : 'lg-clear-chip chip-mono';
    const statusText = inPos
      ? (side + (qty > 0 ? (' \u00b7 ' + qty.toFixed(2) + ' ETH') : ' \u00b7 Active'))
      : 'Scanning ETH/USD';

    const evKnown = b.mc_verdict && b.expected_r !== null && b.expected_r !== undefined;
    const evPass = b.ev_passed === true;
    const evCls = !evKnown ? '' : (evPass ? 'sheet-ev-pill--pass' : 'sheet-ev-pill--block');
    const rawProb = finiteNum(b.target_prob, 0);
    const winPct = (rawProb > 0 && rawProb <= 1.0) ? (rawProb * 100) : rawProb;
    const verdictStr = String(b.mc_verdict || '');
    const verdictHasMetrics = /\(EV\b|Win\s+\d+%/i.test(verdictStr);
    let evText;
    if (!evKnown) {
      evText = 'MC Gate \u00b7 ' + (verdictStr || 'Awaiting entry setup');
    } else if (verdictHasMetrics) {
      evText = 'MC Gate \u00b7 ' + verdictStr;
    } else {
      const evVal = (finiteNum(b.expected_r) >= 0 ? '+' : '') + finiteNum(b.expected_r).toFixed(2) + 'R';
      const winPart = winPct > 0 ? (' \u00b7 Win ' + winPct.toFixed(0) + '%') : '';
      evText = 'MC Gate \u00b7 ' + verdictStr + ' (EV ' + evVal + winPart + ')';
    }

    const eqHist = Array.isArray(b.equity_history) ? b.equity_history : [];
    let eqPts = '4,34 276,34';
    if (eqHist.length >= 2) {
      const vals = eqHist.map(function (pt) { return finiteNum(pt.v, 100000); });
      const lo = Math.min.apply(null, vals);
      const hi = Math.max.apply(null, vals);
      const sp = hi - lo;
      eqPts = vals.map(function (v, idx) {
        const x = 4 + (idx / (vals.length - 1)) * 272;
        const y = sp > 0.01 ? (54 - ((v - lo) / sp) * 44) : 34;
        return x.toFixed(1) + ',' + y.toFixed(1);
      }).join(' ');
    }
    const gp = b.genome_params || {};
    return {
      rankNum: finiteNum(b.rank, 1),
      color: b.color || '#00F2FE',
      name: cleanBotName(b.name || b.id),
      roi: roi,
      levLabel: levLabel,
      statusCls: statusCls,
      statusText: statusText,
      eqText: fmtUsd(b.equity, 0) + ' (' + fmtSignedPct(roi) + ')',
      eqPts: eqPts,
      wrDd: finiteNum(b.win_rate_pct, 0).toFixed(0) + '% / ' + finiteNum(b.max_dd_pct, 0).toFixed(1) + '%',
      sharpe: finiteNum(b.sharpe, 0).toFixed(2),
      sl: b.stop_loss ? fmtUsd(b.stop_loss, 2) : '\u2014',
      tp: b.take_profit ? fmtUsd(b.take_profit, 2) : '\u2014',
      evCls: evCls,
      evText: evText,
      gpRisk: finiteNum(gp.risk_per_trade_pct, 1.0).toFixed(2) + '%',
      gpStop: finiteNum(gp.stop_loss_pct, 1.5).toFixed(2) + '%',
      gpNews: finiteNum(gp.news_sensitivity, 0.5).toFixed(2),
    };
  }

  function renderBotModalInnerHtml(b) {
    const v = computeBotSheetValues(b);
    return (
      '<div class="modal-header">' +
        '<div class="modal-title-stack">' +
          '<div class="sheet-title-row">' +
            '<span data-live="bot-rank" class="lg-clear-chip bot-rank tb0-mono" style="color:' + escHtml(v.color) + '">#' + v.rankNum + '</span>' +
            '<h2 data-live="bot-name" class="sheet-title">' + escHtml(v.name) + '</h2>' +
          '</div>' +
          '<div class="modal-meta-row">' +
            '<span data-live="bot-lev" class="lg-clear-chip chip-mono">' + escHtml(v.levLabel) + '</span>' +
            '<span data-live="bot-status" class="' + v.statusCls + '">' + escHtml(v.statusText) + '</span>' +
          '</div>' +
        '</div>' +
        '<button type="button" class="lg-clear-chip sheet-close-btn" data-close-sheet aria-label="Close">&times;</button>' +
      '</div>' +
      '<div class="sheet-subcard sheet-card">' +
        '<div class="news-top" style="margin-bottom:6px;">' +
          '<span class="sheet-metric-label">Session equity curve</span>' +
          '<span data-live="bot-eq" data-maskable class="tb0-mono ' + (v.roi >= 0 ? 'text-up' : 'text-down') + (ui.masked ? ' tb0-blur' : '') + '">' + escHtml(v.eqText) + '</span>' +
        '</div>' +
        '<svg viewBox="0 0 280 62" style="width:100%;height:60px;display:block;" aria-hidden="true">' +
          '<polyline data-live="bot-poly" points="' + v.eqPts + '" fill="none" stroke="' + escHtml(v.color) + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>' +
        '</svg>' +
      '</div>' +
      '<div class="sheet-grid-2">' +
        '<div class="sheet-subcard sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Win / Max DD</div><div data-live="bot-wrdd" class="sheet-metric-val tb0-mono">' + escHtml(v.wrDd) + '</div></div>' +
        '<div class="sheet-subcard sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Sharpe Ratio</div><div data-live="bot-sharpe" class="sheet-metric-val tb0-mono">' + escHtml(v.sharpe) + '</div></div>' +
        '<div class="sheet-subcard sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Stop Loss</div><div data-live="bot-sl" class="sheet-metric-val text-danger tb0-mono">' + escHtml(v.sl) + '</div></div>' +
        '<div class="sheet-subcard sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Take Profit</div><div data-live="bot-tp" class="sheet-metric-val text-up tb0-mono">' + escHtml(v.tp) + '</div></div>' +
      '</div>' +
      '<div data-live="bot-ev" class="sheet-ev-pill tb0-mono ' + v.evCls + '">' + escHtml(v.evText) + '</div>' +
      '<div class="settings-section-label">Genome parameters</div>' +
      '<div class="sheet-grid-3">' +
        '<div class="lg-clear-chip sheet-card" style="margin-bottom:0;padding:8px 9px;"><div class="sheet-metric-label">Risk/Trade</div><div data-live="bot-gp-risk" class="sheet-metric-val tb0-mono">' + v.gpRisk + '</div></div>' +
        '<div class="lg-clear-chip sheet-card" style="margin-bottom:0;padding:8px 9px;"><div class="sheet-metric-label">Stop %</div><div data-live="bot-gp-stop" class="sheet-metric-val tb0-mono">' + v.gpStop + '</div></div>' +
        '<div class="lg-clear-chip sheet-card" style="margin-bottom:0;padding:8px 9px;"><div class="sheet-metric-label">News Sens</div><div data-live="bot-gp-news" class="sheet-metric-val tb0-mono">' + v.gpNews + '</div></div>' +
      '</div>'
    );
  }

  function updateOpenSheetLive() {
    if (!appState || !ui.activeSheet) return;
    const host = document.getElementById('tb0SheetHost');
    if (!host) return;

    if (ui.activeSheet === 'bot') {
      const strategies = appState.strategies || [];
      const b = strategies.find(function (x) { return x.id === ui.selectedBotId; }) || strategies[0];
      if (!b) return;
      const panel = host.querySelector('.lg-modal-panel');
      if (panel && panel.dataset.botLoading === '1') {
        delete panel.dataset.botLoading;
        panel.style.setProperty('--bot-accent', b.color || '#00F2FE');
        panel.innerHTML = renderBotModalInnerHtml(b);
        panel.querySelectorAll('[data-close-sheet]').forEach(function (btn) {
          btn.addEventListener('click', function () { closeSheet(); });
        });
        return;
      }
      const v = computeBotSheetValues(b);
      if (panel) panel.style.setProperty('--bot-accent', v.color);
      const rankEl = host.querySelector('[data-live="bot-rank"]');
      const nameEl = host.querySelector('[data-live="bot-name"]');
      const levEl = host.querySelector('[data-live="bot-lev"]');
      const statusEl = host.querySelector('[data-live="bot-status"]');
      const eqEl = host.querySelector('[data-live="bot-eq"]');
      const polyEl = host.querySelector('[data-live="bot-poly"]');
      const wrEl = host.querySelector('[data-live="bot-wrdd"]');
      const shpEl = host.querySelector('[data-live="bot-sharpe"]');
      const slEl = host.querySelector('[data-live="bot-sl"]');
      const tpEl = host.querySelector('[data-live="bot-tp"]');
      const evEl = host.querySelector('[data-live="bot-ev"]');
      const gpRiskEl = host.querySelector('[data-live="bot-gp-risk"]');
      const gpStopEl = host.querySelector('[data-live="bot-gp-stop"]');
      const gpNewsEl = host.querySelector('[data-live="bot-gp-news"]');
      if (rankEl) {
        rankEl.textContent = '#' + v.rankNum;
        rankEl.style.color = v.color;
      }
      if (nameEl) nameEl.textContent = v.name;
      if (levEl) levEl.textContent = v.levLabel;
      if (statusEl) {
        statusEl.textContent = v.statusText;
        statusEl.className = v.statusCls;
      }
      if (eqEl) {
        eqEl.textContent = v.eqText;
        eqEl.className = 'tb0-mono ' + (v.roi >= 0 ? 'text-up' : 'text-down') + (ui.masked ? ' tb0-blur' : '');
      }
      if (polyEl) {
        polyEl.setAttribute('points', v.eqPts);
        polyEl.setAttribute('stroke', v.color);
      }
      if (wrEl) wrEl.textContent = v.wrDd;
      if (shpEl) shpEl.textContent = v.sharpe;
      if (slEl) slEl.textContent = v.sl;
      if (tpEl) tpEl.textContent = v.tp;
      if (evEl) {
        evEl.textContent = v.evText;
        evEl.className = 'sheet-ev-pill tb0-mono ' + v.evCls;
      }
      if (gpRiskEl) gpRiskEl.textContent = v.gpRisk;
      if (gpStopEl) gpStopEl.textContent = v.gpStop;
      if (gpNewsEl) gpNewsEl.textContent = v.gpNews;
    } else if (ui.activeSheet === 'aiDiag') {
      const ai = (appState.intel_hub && appState.intel_hub.ai) || {};
      const used = finiteNum(ai.tokens_used, 0);
      const saved = finiteNum(ai.tokens_saved, 0);
      const total = used + saved;
      const savedPct = total > 0 ? Math.round((saved / total) * 100) : 0;
      const usedPct = total > 0 ? (100 - savedPct) : 100;
      const diag = String(ai.diagnosis || 'ok');
      let diagMsg = '';
      if (diag === 'quota_exhausted') diagMsg = 'Daily Gemini token budget reached. Harvester running in Safe Standby.';
      else if (diag === 'connection_problem') diagMsg = 'Gemini endpoint unreachable. Check API key or internet connection.';
      const diagEl = host.querySelector('[data-live="ai-diag"]');
      const modEl = host.querySelector('[data-live="ai-model"]');
      const reqEl = host.querySelector('[data-live="ai-req"]');
      const tokEl = host.querySelector('[data-live="ai-tokens"]');
      const barUsed = host.querySelector('[data-live="ai-bar-used"]');
      const barSaved = host.querySelector('[data-live="ai-bar-saved"]');
      if (diagEl) {
        diagEl.textContent = diagMsg;
        diagEl.classList.toggle('hidden', !diagMsg);
      }
      if (modEl) modEl.textContent = ai.model_commander || DEFAULT_MODEL;
      if (reqEl) reqEl.textContent = finiteNum(ai.successful_requests, 0) + ' OK \u00b7 ' + finiteNum(ai.failed_requests, 0) + ' Fail';
      if (tokEl) tokEl.textContent = used.toLocaleString('en-US') + ' used \u00b7 ' + savedPct + '% dedup saved';
      if (barUsed) barUsed.style.width = usedPct + '%';
      if (barSaved) barSaved.style.width = savedPct + '%';
    }
  }

  function renderActiveSheetBody() {
    const host = document.getElementById('tb0SheetHost');
    if (!host || !ui.activeSheet) return;
    if (ui.activeSheet === 'bot') host.innerHTML = buildBotSheetHtml();
    else if (ui.activeSheet === 'article') host.innerHTML = buildArticleSheetHtml();
    else if (ui.activeSheet === 'aiDiag') host.innerHTML = buildAiDiagSheetHtml();
    else if (ui.activeSheet === 'aiSetup') host.innerHTML = buildAiSetupSheetHtml();
    else if (ui.activeSheet === 'reset') host.innerHTML = buildResetSheetHtml();
    else if (ui.activeSheet === 'shutdown') host.innerHTML = buildShutdownSheetHtml();
    else if (ui.activeSheet === 'deleteData') host.innerHTML = buildDeleteDataSheetHtml();
    else if (ui.activeSheet === 'legal') host.innerHTML = buildLegalSheetHtml();
    wireActiveSheetHandlers();
  }

  function sheetHeaderHtml(leftHtml, hideClose) {
    return (
      '<div class="tb0-handle"></div>' +
      '<div class="sheet-header">' +
        '<div class="sheet-title-row">' + leftHtml + '</div>' +
        (hideClose ? '' : '<button type="button" class="lg-clear-chip sheet-close-btn" data-close-sheet aria-label="Close">&times;</button>') +
      '</div>'
    );
  }

  function buildBotSheetHtml() {
    const strategies = (appState && appState.strategies) || [];
    const b = strategies.find(function (x) { return x.id === ui.selectedBotId; }) || strategies[0];
    if (!b) {
      return (
        '<div class="lg-modal-backdrop" data-close-backdrop>' +
          '<div class="lg-modal-panel" role="dialog" aria-modal="true" tabindex="-1" data-bot-loading="1">' +
            '<div class="modal-header">' +
              '<div class="modal-title-stack"><h2 class="sheet-title">Strategy</h2></div>' +
              '<button type="button" class="lg-clear-chip sheet-close-btn" data-close-sheet aria-label="Close">&times;</button>' +
            '</div>' +
            '<p class="sheet-sub" style="margin-bottom:0;">Loading telemetry...</p>' +
          '</div>' +
        '</div>'
      );
    }

    return (
      '<div class="lg-modal-backdrop" data-close-backdrop>' +
        '<div class="lg-modal-panel" role="dialog" aria-modal="true" tabindex="-1" style="--bot-accent:' + escHtml(b.color || '#00F2FE') + '">' +
          renderBotModalInnerHtml(b) +
        '</div>' +
      '</div>'
    );
  }

  function parseArticleSections(text) {
    const headings = [
      'What Happened',
      'Context & Background',
      'Market Implications',
      'Key Risks',
      'What to Watch',
      'Bottom Line',
    ];
    const src = String(text || '').trim();
    if (!src) return [];
    const pattern = new RegExp('(?:^|\\n)\\s*(?:#+\\s*)?(?:' + headings.map(function (h) { return h.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }).join('|') + ')(?=\\s*[:\\n\\-])', 'g');
    const matches = [];
    let m;
    while ((m = pattern.exec(src)) !== null) {
      const heading = m[0].replace(/^[\s#]+/, '').trim();
      matches.push({ heading: heading, index: m.index, len: m[0].length });
    }
    if (!matches.length) {
      return src.split(/\n{2,}/).filter(Boolean).map(function (p) {
        return { title: 'Intelligence Brief', body: p.trim() };
      });
    }
    const sections = [];
    const lead = src.slice(0, matches[0].index).trim();
    if (lead) sections.push({ title: 'Summary', body: lead });
    for (let i = 0; i < matches.length; i++) {
      const start = matches[i].index + matches[i].len;
      const end = (i + 1 < matches.length) ? matches[i + 1].index : src.length;
      const body = src.slice(start, end).replace(/^[:\s\-]+/, '').trim();
      if (body) sections.push({ title: matches[i].heading, body: body });
    }
    return sections;
  }

  function renderArticleInnerBodyHtml(evt) {
    const cached = articleCache[evt.id];
    if (cached && cached.ok && cached.article) {
      const sections = parseArticleSections(cached.article);
      return sections.map(function (sec) {
        return '<div class="sheet-subcard sheet-card"><div class="sheet-metric-label" style="color:#7DD3FC;font-weight:600;margin-bottom:4px;">' + escHtml(sec.title) + '</div><p class="sheet-sub" style="margin:0;color:#E2E8F0;">' + escHtml(sec.body) + '</p></div>';
      }).join('');
    }
    if (cached && cached.ok === false) {
      return (
        '<div class="sheet-subcard sheet-card">' +
          '<div class="sheet-metric-label text-warn" style="font-weight:600;margin-bottom:4px;">Full brief unavailable</div>' +
          '<p class="sheet-sub" style="margin-bottom:8px;">' + escHtml(cached.reason || 'Gemini AI standby or offline.') + '</p>' +
          '<p class="sheet-sub" style="margin-bottom:10px;color:#E2E8F0;">Summary: ' + escHtml(evt.summary || '') + '</p>' +
          '<button type="button" id="btnRetryArticle" class="tb0-cta-pill lg-pill-prism full-cta">Retry Article</button>' +
        '</div>'
      );
    }
    const pct = Math.max(10, finiteNum(evt.article_progress, 15));
    const stage = evt.article_stage || 'Generating English intelligence brief...';
    return (
      '<div class="sheet-subcard sheet-card">' +
        '<div data-live="art-stage" class="sheet-metric-label" style="color:#7DD3FC;margin-bottom:6px;">' + escHtml(stage) + '</div>' +
        '<div class="sync-track"><div data-live="art-fill" class="sync-fill" style="width:' + pct + '%;"></div></div>' +
        '<p class="sheet-sub" style="margin-top:10px;margin-bottom:0;">Summary: ' + escHtml(evt.summary || '') + '</p>' +
      '</div>'
    );
  }

  function buildArticleSheetHtml() {
    const events = (appState && appState.intel_hub && appState.intel_hub.events) || [];
    const evt = events.find(function (e) { return e.id === ui.selectedEventId; }) || ui.selectedEventObj;
    if (!evt) {
      return '<div class="lg-sheet-backdrop" data-close-backdrop><div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' + sheetHeaderHtml('<h2 class="sheet-title">Intelligence Brief</h2>') + '<p class="sheet-sub">Event unavailable.</p></div></div>';
    }
    const sent = finiteNum(evt.sentiment, 0);
    const sentTxt = (sent >= 0 ? '+' : '') + sent.toFixed(2);
    const tickers = Array.isArray(evt.tickers) ? evt.tickers.slice(0, 5) : [];

    return (
      '<div class="lg-sheet-backdrop" data-close-backdrop>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<span class="sheet-metric-label">' + escHtml(evt.source || 'News') + ' \u00b7 ' + escHtml(evt.time || '') + '</span>') +
          '<h2 class="sheet-title" style="margin-bottom:8px;line-height:1.35;">' + escHtml(evt.headline || evt.raw_title || '') + '</h2>' +
          '<div class="ticker-row" style="margin-bottom:12px;">' +
            '<span class="lg-clear-chip ticker-chip tb0-mono">' + escHtml(sentTxt) + '</span>' +
            tickers.map(function (t) { return '<span class="lg-clear-chip ticker-chip tb0-mono">' + escHtml(t) + '</span>'; }).join('') +
          '</div>' +
          '<div data-live="art-body">' + renderArticleInnerBodyHtml(evt) + '</div>' +
        '</div>' +
      '</div>'
    );
  }

  function buildAiDiagSheetHtml() {
    const ai = (appState && appState.intel_hub && appState.intel_hub.ai) || {};
    const used = finiteNum(ai.tokens_used, 0);
    const saved = finiteNum(ai.tokens_saved, 0);
    const total = used + saved;
    const savedPct = total > 0 ? Math.round((saved / total) * 100) : 0;
    const usedPct = total > 0 ? (100 - savedPct) : 100;
    const diag = String(ai.diagnosis || 'ok');
    let diagMsg = '';
    if (diag === 'quota_exhausted') diagMsg = 'Daily Gemini token budget reached. Harvester running in Safe Standby.';
    else if (diag === 'connection_problem') diagMsg = 'Gemini endpoint unreachable. Check API key or internet connection.';

    return (
      '<div class="lg-sheet-backdrop" data-close-backdrop>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<h2 class="sheet-title">Gemini AI Diagnostics</h2>') +
          '<div data-live="ai-diag" class="sheet-ev-pill sheet-ev-pill--block' + (diagMsg ? '' : ' hidden') + '">' + escHtml(diagMsg) + '</div>' +
          '<div class="sheet-grid-2">' +
            '<div class="sheet-subcard sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Model</div><div data-live="ai-model" class="sheet-metric-val tb0-mono" style="font-size:11.5px;overflow-wrap:break-word;">' + escHtml(ai.model_commander || DEFAULT_MODEL) + '</div></div>' +
            '<div class="sheet-subcard sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Requests</div><div data-live="ai-req" class="sheet-metric-val tb0-mono">' + finiteNum(ai.successful_requests, 0) + ' OK \u00b7 ' + finiteNum(ai.failed_requests, 0) + ' Fail</div></div>' +
          '</div>' +
          '<div class="sheet-subcard sheet-card">' +
            '<div class="news-top" style="margin-bottom:6px;flex-wrap:wrap;gap:4px 8px;"><span class="sheet-metric-label">Token usage</span><span data-live="ai-tokens" class="tb0-mono">' + used.toLocaleString('en-US') + ' used \u00b7 ' + savedPct + '% dedup saved</span></div>' +
            '<div class="sync-track" style="height:8px;display:flex;">' +
              '<div data-live="ai-bar-used" style="height:100%;width:' + usedPct + '%;background:#38BDF8;"></div>' +
              '<div data-live="ai-bar-saved" style="height:100%;width:' + savedPct + '%;background:#10F5A0;"></div>' +
            '</div>' +
          '</div>' +
          '<button type="button" id="btnSheetRefreshIntel" class="tb0-cta-pill lg-pill-prism full-cta">Refresh News Analysis</button>' +
        '</div>' +
      '</div>'
    );
  }

  function renderProbePillHtml() {
    const keyConfigured = setupStatus ? Boolean(setupStatus.gemini_key_configured) : false;
    const aiOnline = setupStatus ? Boolean(setupStatus.ai_online) : false;
    if (ui.setupProbeMsg) {
      return '<div data-live="setup-probe" class="sheet-ev-pill ' + (ui.setupProbeOk ? 'sheet-ev-pill--pass' : 'sheet-ev-pill--block') + '" style="margin-top:8px;margin-bottom:0;">' + escHtml(ui.setupProbeMsg) + '</div>';
    }
    if (aiOnline) {
      return '<div data-live="setup-probe" class="sheet-ev-pill sheet-ev-pill--pass" style="margin-top:8px;margin-bottom:0;">Gemini AI Connected (Keystore)</div>';
    }
    if (keyConfigured) {
      return '<div data-live="setup-probe" class="sheet-ev-pill" style="margin-top:8px;margin-bottom:0;">Key saved in Android Keystore (standby or unverified)</div>';
    }
    return '<div data-live="setup-probe" class="sheet-ev-pill" style="margin-top:8px;margin-bottom:0;">Optional: continue without a key for Pure Math Standby</div>';
  }

  function buildAiSetupSheetHtml() {
    const models = (setupStatus && Array.isArray(setupStatus.allowed_models) && setupStatus.allowed_models.length)
      ? setupStatus.allowed_models
      : [DEFAULT_MODEL, 'gemini-2.5-flash', 'gemini-2.5-flash-lite'];
    const activeModel = ui.setupModelDraft || (setupStatus && setupStatus.gemini_model) || DEFAULT_MODEL;
    const preloadOn = Boolean(ui.setupPreloadDraft);
    const keyConfigured = setupStatus ? Boolean(setupStatus.gemini_key_configured) : false;

    return (
      '<div class="lg-sheet-backdrop"' + (ui.onboardingMandatory ? '' : ' data-close-backdrop') + '>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<h2 class="sheet-title">TradeBot0 AI Setup</h2>', ui.onboardingMandatory) +
          '<p class="sheet-sub">Optional: your Gemini key is encrypted inside Android Keystore and used only for market news and regime analysis. Continue without a key to run Pure Math Standby.</p>' +
          '<div class="field-group">' +
            '<div class="field-label-row">' +
              '<label for="inpGeminiKey">Google Gemini API Key (Optional)</label>' +
              '<button type="button" id="btnGetGeminiKey" class="field-link">Get a key</button>' +
            '</div>' +
            '<div class="input-row">' +
              '<input id="inpGeminiKey" class="glass-input tb0-mono" type="' + (ui.keyVisible ? 'text' : 'password') + '" value="' + escHtml(ui.apiKeyDraft) + '" placeholder="' + (keyConfigured ? 'Key saved (optional replace)' : 'AIzaSy... (optional)') + '" aria-label="Google Gemini API Key" autocomplete="off" spellcheck="false" />' +
              '<button type="button" id="btnToggleKeyVis" class="lg-clear-chip glass-input-btn">' + (ui.keyVisible ? 'Hide' : 'Show') + '</button>' +
              '<button type="button" id="btnTestKey" class="lg-clear-chip glass-input-btn">Test</button>' +
            '</div>' +
            '<div data-live="setup-probe-wrap">' + renderProbePillHtml() + '</div>' +
          '</div>' +
          '<div class="field-group">' +
            '<div class="field-label-row"><label for="selSetupModel">Gemini Model</label></div>' +
            '<select id="selSetupModel" class="glass-select-full tb0-mono">' +
              models.map(function (m) {
                return '<option value="' + escHtml(m) + '"' + (m === activeModel ? ' selected' : '') + '>' + escHtml(m) + '</option>';
              }).join('') +
            '</select>' +
          '</div>' +
          '<div class="settings-row" style="padding:8px 2px;border-bottom:0;margin-bottom:8px;">' +
            '<div class="settings-copy">' +
              '<div class="settings-title">Background article preload</div>' +
              '<div class="settings-sub">Prepare event briefs while idle &middot; uses extra Gemini API quota</div>' +
            '</div>' +
            '<button type="button" id="togSetupPreload" class="lg-droplet-switch ' + (preloadOn ? 'on' : '') + '" role="switch" aria-checked="' + (preloadOn ? 'true' : 'false') + '" aria-label="Toggle background article preload"><span class="lg-droplet-thumb"></span></button>' +
          '</div>' +
          '<div id="setupSaveStatus" class="sheet-sub hidden tb0-mono"></div>' +
          '<div class="sheet-btn-stack">' +
            '<button type="button" id="btnSaveSetup" class="tb0-cta-pill lg-pill-prism full-cta">' + (ui.saveBusy ? 'Saving...' : 'Save & Launch') + '</button>' +
            '<button type="button" id="btnSkipSetup" class="lg-clear-chip full-cta" style="color:#F1F5F9;">Continue Without Key (Standby)</button>' +
          '</div>' +
        '</div>' +
      '</div>'
    );
  }

  function buildResetSheetHtml() {
    return (
      '<div class="lg-sheet-backdrop" data-close-backdrop>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<h2 class="sheet-title">Reset Active Arena</h2>') +
          '<p class="sheet-sub">Resets all 5 bots to $100,000.00 virtual cash and clears active positions while keeping your stored Gemini API key and generation history. Use Delete All Local Data in Settings to wipe everything.</p>' +
          '<div id="resetSliderTrack" class="reset-slider-track" role="slider" tabindex="0" aria-label="Slide right to reset arena" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">' +
            '<div id="resetSliderFill" class="reset-slider-fill"></div>' +
            '<div id="resetSliderThumb" class="reset-slider-thumb" aria-hidden="true">&#8594;</div>' +
            '<span id="resetSliderLabel" class="reset-slider-label">Slide lens to reset arena</span>' +
          '</div>' +
          '<div class="sheet-btn-stack">' +
            '<button type="button" id="btnConfirmResetFallback" class="tb0-cta-pill lg-pill-prism full-cta" style="color:#FCA5A5;">Confirm Reset</button>' +
            '<button type="button" data-close-sheet class="lg-clear-chip full-cta" style="color:#E2E8F0;">Cancel</button>' +
          '</div>' +
        '</div>' +
      '</div>'
    );
  }

  function buildShutdownSheetHtml() {
    return (
      '<div class="lg-sheet-backdrop" data-close-backdrop>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<h2 class="sheet-title">Save & Exit Arena</h2>') +
          '<p class="sheet-sub">Saves simulated portfolio equity, fills, and genome state before closing TradeBot0.</p>' +
          '<div class="sheet-btn-stack">' +
            '<button type="button" id="btnConfirmShutdown" class="tb0-cta-pill lg-pill-prism full-cta" style="color:#FCA5A5;">Save & Exit</button>' +
            '<button type="button" data-close-sheet class="lg-clear-chip full-cta" style="color:#E2E8F0;">Keep Running</button>' +
          '</div>' +
        '</div>' +
      '</div>'
    );
  }

  function buildDeleteDataSheetHtml() {
    return (
      '<div class="lg-sheet-backdrop" data-close-backdrop>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<h2 class="sheet-title">Delete All Local Data?</h2>') +
          '<p class="sheet-sub">Deletes your encrypted Gemini API key from Android Keystore, clears local preferences, wipes WebView storage, and deletes all simulated arena state, exports, and caches.</p>' +
          '<div class="sheet-btn-stack">' +
            '<button type="button" id="btnConfirmDeleteAllData" class="tb0-cta-pill lg-pill-prism full-cta" style="color:#FCA5A5;">Delete All Local Data</button>' +
            '<button type="button" data-close-sheet class="lg-clear-chip full-cta" style="color:#E2E8F0;">Cancel</button>' +
          '</div>' +
        '</div>' +
      '</div>'
    );
  }

  function buildLegalSheetHtml() {
    return (
      '<div class="lg-sheet-backdrop" data-close-backdrop>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<h2 class="sheet-title">About &amp; Legal</h2>') +
          '<p class="sheet-sub">TradeBot0 for Android &middot; Developer: will095614 &middot; Simulation only (virtual funds, no real-money trading or financial advice).</p>' +
          '<div class="legal-tabs-row" role="tablist" aria-label="Legal documents">' +
            '<button type="button" class="legal-tab-chip is-active" data-legal-file="PRIVACY.md">Privacy</button>' +
            '<button type="button" class="legal-tab-chip" data-legal-file="TERMS.md">Terms</button>' +
            '<button type="button" class="legal-tab-chip" data-legal-file="THIRD_PARTY_LICENSES.md">Licenses</button>' +
            '<button type="button" class="legal-tab-chip" data-legal-file="LICENSE">MIT</button>' +
          '</div>' +
          '<pre id="legalDocViewer" class="legal-doc-pre" tabindex="0">Loading PRIVACY.md...</pre>' +
          '<div class="sheet-btn-stack">' +
            '<button type="button" id="btnLegalIssues" class="lg-clear-chip full-cta" style="color:#7DD3FC;">Support &amp; Issues (GitHub)</button>' +
            '<button type="button" data-close-sheet class="lg-clear-chip full-cta" style="color:#E2E8F0;">Close</button>' +
          '</div>' +
        '</div>' +
      '</div>'
    );
  }

  function bindArticleRetryButton() {
    const retryBtn = document.getElementById('btnRetryArticle');
    if (retryBtn && ui.selectedEventId && !retryBtn.dataset.boundRetry) {
      retryBtn.dataset.boundRetry = '1';
      retryBtn.addEventListener('click', function () {
        if (retryBtn.disabled) return;
        retryBtn.disabled = true;
        delete articleCache[ui.selectedEventId];
        fetchEventArticle(ui.selectedEventId);
      });
    }
  }

  async function runArenaReset() {
    if (ui.sheetActionBusy) return;
    ui.sheetActionBusy = true;
    const lbl = document.getElementById('resetSliderLabel');
    const confirmResetBtn = document.getElementById('btnConfirmResetFallback');
    if (lbl) {
      lbl.style.opacity = '1';
      lbl.textContent = 'Resetting...';
    }
    if (confirmResetBtn) confirmResetBtn.disabled = true;
    stateEpoch++;
    try {
      const st = await window.pywebview.api.reset_arena();
      mergeStateDelta(st);
      liveStartAttempted = false;
      maybeActivateLiveTrading(appState);
      if (ui.activeSheet === 'reset') closeSheet(true);
      renderCurrentView();
      showToast('Arena reset to $100,000.00 virtual cash');
    } catch (err) {
      showToast('Reset failed: ' + (err && err.message ? err.message : 'error'));
      if (ui.activeSheet === 'reset') closeSheet(true);
    } finally {
      ui.sheetActionBusy = false;
    }
  }

  function wireActiveSheetHandlers() {
    const host = document.getElementById('tb0SheetHost');
    if (!host) return;
    const backdrop = host.querySelector('[data-close-backdrop]');
    if (backdrop) {
      let downOnBackdrop = false;
      backdrop.addEventListener('pointerdown', function (e) {
        downOnBackdrop = (e.target === backdrop);
      });
      backdrop.addEventListener('click', function (e) {
        if (downOnBackdrop && e.target === backdrop) closeSheet();
        downOnBackdrop = false;
      });
    }
    host.querySelectorAll('[data-close-sheet]').forEach(function (btn) {
      btn.addEventListener('click', function () { closeSheet(); });
    });

    if (ui.activeSheet === 'article') {
      bindArticleRetryButton();
    }

    if (ui.activeSheet === 'aiDiag') {
      const refBtn = document.getElementById('btnSheetRefreshIntel');
      if (refBtn) {
        refBtn.addEventListener('click', function () {
          closeSheet();
          triggerIntelRefreshAction();
        });
      }
    }

    if (ui.activeSheet === 'aiSetup') {
      wireAiSetupSheet();
    }

    if (ui.activeSheet === 'reset') {
      wireResetSlider();
      const confirmResetBtn = document.getElementById('btnConfirmResetFallback');
      if (confirmResetBtn) {
        confirmResetBtn.addEventListener('click', runArenaReset);
      }
    }

    if (ui.activeSheet === 'deleteData') {
      const delConfirmBtn = document.getElementById('btnConfirmDeleteAllData');
      if (delConfirmBtn) {
        delConfirmBtn.addEventListener('click', async function () {
          if (ui.sheetActionBusy) return;
          ui.sheetActionBusy = true;
          delConfirmBtn.disabled = true;
          delConfirmBtn.textContent = 'Deleting...';
          stateEpoch++;
          try {
            if (window.tb0Android && typeof window.tb0Android.deleteAllLocalData === 'function') {
              await window.tb0Android.deleteAllLocalData();
            } else if (window.pywebview && window.pywebview.api) {
              await window.pywebview.api.delete_all_local_data();
            }
            if (window.tb0Android && typeof window.tb0Android.setKeepScreenOn === 'function') {
              window.tb0Android.setKeepScreenOn(false).catch(function () {});
            }
            try {
              if (window.localStorage) {
                window.localStorage.removeItem('tb0_ambient');
                window.localStorage.removeItem('tb0_masked');
                window.localStorage.removeItem('tb0_keep_screen');
              }
            } catch (_e) {}
            Object.keys(articleCache).forEach(function (k) { delete articleCache[k]; });
            setupStatus = Object.assign({}, setupStatus || {}, {
              onboarding_completed: false,
              gemini_key_configured: false,
              gemini_model: DEFAULT_MODEL,
              ai_online: false,
              preload_intel_articles: false,
            });
            ui.apiKeyDraft = '';
            ui.keyVisible = false;
            ui.setupProbeMsg = '';
            ui.setupProbeOk = null;
            ui.pendingUpdate = null;
            ui.updateStatusText = '';
            ui.masked = false;
            ui.keepScreen = false;
            liveStartAttempted = false;
            applyAmbient('ocean');
            writeStorage('tb0_ambient', 'ocean');
            applyMaskState(false, true);
            setSwitchUi('togKeepScreen', false);
            if (ui.activeSheet === 'deleteData') closeSheet(true);
            showToast('All local data deleted');
            pollState(true);
          } catch (err) {
            delConfirmBtn.disabled = false;
            delConfirmBtn.textContent = 'Delete All Local Data';
            showToast('Delete failed: ' + (err && err.message ? err.message : 'error'));
          } finally {
            ui.sheetActionBusy = false;
          }
        });
      }
    }

    if (ui.activeSheet === 'legal') {
      const loadLegalDoc = async function (filename) {
        const myReq = ++legalReqSeq;
        const viewer = document.getElementById('legalDocViewer');
        if (viewer) {
          viewer.textContent = 'Loading ' + filename + '...';
          viewer.scrollTop = 0;
        }
        document.querySelectorAll('.legal-tab-chip').forEach(function (chip) {
          chip.classList.toggle('is-active', chip.dataset.legalFile === filename);
        });
        try {
          const resp = await fetch('legal/' + filename);
          if (myReq !== legalReqSeq || ui.activeSheet !== 'legal') return;
          if (!resp.ok) throw new Error('HTTP ' + resp.status);
          const text = await resp.text();
          if (myReq !== legalReqSeq || ui.activeSheet !== 'legal') return;
          if (viewer) {
            viewer.textContent = text;
            viewer.scrollTop = 0;
          }
        } catch (err) {
          if (myReq !== legalReqSeq || ui.activeSheet !== 'legal') return;
          if (viewer) viewer.textContent = 'Could not load ' + filename + '. View at https://github.com/will095614/TradeBot0';
        }
      };
      document.querySelectorAll('.legal-tab-chip').forEach(function (chip) {
        chip.addEventListener('click', function () {
          loadLegalDoc(chip.dataset.legalFile || 'PRIVACY.md');
        });
      });
      const issuesBtn = document.getElementById('btnLegalIssues');
      if (issuesBtn) {
        issuesBtn.addEventListener('click', async function () {
          if (window.pywebview && window.pywebview.api) {
            try {
              const res = await window.pywebview.api.open_external_url('https://github.com/will095614/TradeBot0/issues');
              if (res && res.status === 'error') showToast(res.message || 'Unable to open browser');
            } catch (_err) {
              showToast('No browser available');
            }
          }
        });
      }
      loadLegalDoc('PRIVACY.md');
    }

    if (ui.activeSheet === 'shutdown') {
      const shutBtn = document.getElementById('btnConfirmShutdown');
      if (shutBtn) {
        shutBtn.addEventListener('click', async function () {
          if (ui.sheetActionBusy) return;
          ui.sheetActionBusy = true;
          shutBtn.disabled = true;
          shutBtn.textContent = 'Saving...';
          try {
            await window.pywebview.api.shutdown(true);
            if (pollTimer) {
              clearInterval(pollTimer);
              pollTimer = null;
            }
            if (ui.activeSheet === 'shutdown') closeSheet(true);
          } catch (err) {
            shutBtn.disabled = false;
            shutBtn.textContent = 'Save & Exit';
            showToast('Save & exit failed: ' + (err && err.message ? err.message : 'error'));
          } finally {
            ui.sheetActionBusy = false;
          }
        });
      }
    }
  }

  function updateProbePillInPlace() {
    const wrap = document.querySelector('[data-live="setup-probe-wrap"]');
    if (wrap) wrap.innerHTML = renderProbePillHtml();
  }

  function wireAiSetupSheet() {
    const inp = document.getElementById('inpGeminiKey');
    const sel = document.getElementById('selSetupModel');
    const toggleVis = document.getElementById('btnToggleKeyVis');
    const getKeyBtn = document.getElementById('btnGetGeminiKey');
    const testBtn = document.getElementById('btnTestKey');
    const preloadBtn = document.getElementById('togSetupPreload');
    const saveBtn = document.getElementById('btnSaveSetup');
    const skipBtn = document.getElementById('btnSkipSetup');

    if (inp) {
      inp.addEventListener('input', function () {
        ui.apiKeyDraft = inp.value;
      });
    }
    if (sel) {
      sel.addEventListener('change', function () {
        ui.setupModelDraft = sel.value;
      });
    }
    if (toggleVis && inp) {
      toggleVis.addEventListener('click', function () {
        ui.keyVisible = !ui.keyVisible;
        inp.type = ui.keyVisible ? 'text' : 'password';
        toggleVis.textContent = ui.keyVisible ? 'Hide' : 'Show';
      });
    }
    if (getKeyBtn) {
      getKeyBtn.addEventListener('click', async function () {
        try {
          const res = await window.pywebview.api.open_external_url('https://aistudio.google.com/apikey');
          if (res && res.status === 'error') showToast(res.message || 'Unable to open browser');
        } catch (_err) {
          showToast('No browser available');
        }
      });
    }
    if (testBtn) {
      testBtn.addEventListener('click', async function () {
        if (testBtn.disabled || ui.saveBusy) return;
        const keyVal = inp ? inp.value.trim() : ui.apiKeyDraft.trim();
        const modelVal = sel ? sel.value : ui.setupModelDraft;
        testBtn.disabled = true;
        testBtn.textContent = '...';
        try {
          const res = await window.pywebview.api.test_api_key('gemini', keyVal, modelVal);
          ui.setupProbeOk = Boolean(res && res.ok);
          ui.setupProbeMsg = (res && res.message) ? res.message : (ui.setupProbeOk ? 'Connected' : 'Verification failed');
        } catch (err) {
          ui.setupProbeOk = false;
          ui.setupProbeMsg = err && err.message ? err.message : 'Test failed';
        } finally {
          if (ui.activeSheet === 'aiSetup') {
            testBtn.disabled = false;
            testBtn.textContent = 'Test';
            updateProbePillInPlace();
          }
        }
      });
    }
    if (preloadBtn) {
      preloadBtn.addEventListener('click', function () {
        ui.setupPreloadDraft = !ui.setupPreloadDraft;
        setSwitchUi('togSetupPreload', ui.setupPreloadDraft);
      });
    }
    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        submitSetupSave(false);
      });
    }
    if (skipBtn) {
      skipBtn.addEventListener('click', function () {
        submitSetupSave(true);
      });
    }
  }

  async function submitSetupSave(skipKey) {
    if (ui.saveBusy) return;
    ui.saveBusy = true;
    ui.sheetActionBusy = true;
    const inp = document.getElementById('inpGeminiKey');
    const sel = document.getElementById('selSetupModel');
    const preloadBtn = document.getElementById('togSetupPreload');
    const saveBtn = document.getElementById('btnSaveSetup');
    const skipBtn = document.getElementById('btnSkipSetup');
    const testBtn = document.getElementById('btnTestKey');
    const keyVal = skipKey ? '' : (inp ? inp.value.trim() : ui.apiKeyDraft.trim());
    const modelVal = sel ? sel.value : (ui.setupModelDraft || DEFAULT_MODEL);
    const preloadVal = preloadBtn ? Boolean(preloadBtn.classList.contains('on')) : Boolean(ui.setupPreloadDraft);

    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = 'Saving...';
    }
    if (skipBtn) skipBtn.disabled = true;
    if (testBtn) testBtn.disabled = true;

    const statusLine = document.getElementById('setupSaveStatus');
    if (statusLine) {
      statusLine.classList.remove('hidden');
      statusLine.textContent = skipKey ? 'Entering Pure Math standby...' : 'Saving configuration...';
    }
    if (saveStatusTimer) clearInterval(saveStatusTimer);
    saveStatusTimer = setInterval(async function () {
      try {
        const st = await window.pywebview.api.get_save_launch_status();
        const curLine = document.getElementById('setupSaveStatus');
        if (st && st.message && curLine) curLine.textContent = st.message;
      } catch (_err) {}
    }, 350);

    try {
      const res = skipKey
        ? await window.pywebview.api.continue_without_key(modelVal, preloadVal)
        : await window.pywebview.api.save_and_launch({
          gemini: keyVal,
          model: modelVal,
          preload_articles: preloadVal,
        });
      if (res && res.ok) {
        ui.onboardingMandatory = false;
        ui.apiKeyDraft = '';
        ui.keyVisible = false;
        ui.setupProbeMsg = '';
        ui.setupProbeOk = null;
        setupStatus = Object.assign({}, setupStatus || {}, {
          onboarding_completed: true,
          gemini_key_configured: Boolean(res.gemini_key_configured),
          gemini_model: res.gemini_model || modelVal,
          preload_intel_articles: Boolean(res.preload_intel_articles),
          ai_online: Boolean(res.ai_online),
        });
        if (appState && appState.ui_prefs) {
          appState.ui_prefs.gemini_model = setupStatus.gemini_model;
          appState.ui_prefs.preload_intel_articles = setupStatus.preload_intel_articles;
        }
        stateEpoch++;
        liveStartAttempted = false;
        try {
          const st = await window.pywebview.api.start_live_trading();
          if (st && st.status !== 'blocked') mergeStateDelta(st);
        } catch (_err) {}
        if (ui.activeSheet === 'aiSetup') closeSheet(true);
        showToast(res.message || 'Setup saved.');
        pollState(true);
      } else {
        ui.setupProbeOk = false;
        ui.setupProbeMsg = (res && res.message) ? res.message : 'Save failed';
        if (ui.activeSheet === 'aiSetup') updateProbePillInPlace();
      }
    } catch (err) {
      ui.setupProbeOk = false;
      ui.setupProbeMsg = err && err.message ? err.message : 'Save failed';
      if (ui.activeSheet === 'aiSetup') updateProbePillInPlace();
    } finally {
      ui.saveBusy = false;
      ui.sheetActionBusy = false;
      clearInterval(saveStatusTimer);
      saveStatusTimer = null;
      if (ui.activeSheet === 'aiSetup') {
        const sb = document.getElementById('btnSaveSetup');
        const sk = document.getElementById('btnSkipSetup');
        const tb = document.getElementById('btnTestKey');
        const sl = document.getElementById('setupSaveStatus');
        if (sb) { sb.disabled = false; sb.textContent = 'Save & Launch'; }
        if (sk) sk.disabled = false;
        if (tb) tb.disabled = false;
        if (sl) sl.classList.add('hidden');
      }
    }
  }

  function wireResetSlider() {
    const track = document.getElementById('resetSliderTrack');
    const thumb = document.getElementById('resetSliderThumb');
    const fill = document.getElementById('resetSliderFill');
    const lbl = document.getElementById('resetSliderLabel');
    if (!track || !thumb) return;

    let active = false;
    let activePointerId = null;
    let startX = 0;
    let maxDx = 0;
    let dx = 0;

    const resetVisual = function () {
      track.classList.remove('is-dragging');
      thumb.style.transform = 'translateX(0px)';
      if (fill) fill.style.width = '0%';
      if (lbl) lbl.style.opacity = '1';
      track.setAttribute('aria-valuenow', '0');
    };

    track.addEventListener('pointerdown', function (e) {
      if (ui.sheetActionBusy || active) return;
      const trackW = track.clientWidth;
      const thumbW = thumb.clientWidth;
      maxDx = trackW - thumbW - 12;
      if (maxDx < 40) return;
      active = true;
      activePointerId = e.pointerId;
      startX = e.clientX;
      dx = 0;
      track.classList.add('is-dragging');
      try { if (track.setPointerCapture) track.setPointerCapture(e.pointerId); } catch (_err) {}
    });
    track.addEventListener('pointermove', function (e) {
      if (!active || e.pointerId !== activePointerId || maxDx < 40) return;
      dx = Math.max(0, Math.min(maxDx, e.clientX - startX));
      const pct = dx / maxDx;
      const fillPx = Math.min(track.clientWidth, dx + thumb.clientWidth + 6);
      thumb.style.transform = 'translateX(' + dx.toFixed(1) + 'px)';
      if (fill) fill.style.width = fillPx.toFixed(1) + 'px';
      if (lbl) lbl.style.opacity = String(Math.max(0.15, 1 - pct * 1.15));
      track.setAttribute('aria-valuenow', String(Math.round(pct * 100)));
    });
    track.addEventListener('pointerup', function (e) {
      if (!active || e.pointerId !== activePointerId) return;
      active = false;
      activePointerId = null;
      if (maxDx >= 40 && dx / maxDx >= 0.82) {
        track.classList.remove('is-dragging');
        track.setAttribute('aria-valuenow', '100');
        runArenaReset();
        return;
      }
      resetVisual();
    });
    track.addEventListener('pointercancel', function (e) {
      if (!active || e.pointerId !== activePointerId) return;
      active = false;
      activePointerId = null;
      resetVisual();
    });
    track.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        runArenaReset();
      }
    });
  }

  /* ------------------------------------------------------------------------
     Interactive Actions
     ------------------------------------------------------------------------ */
  async function fetchEventArticle(eventId) {
    const events = (appState && appState.intel_hub && appState.intel_hub.events) || [];
    ui.selectedEventId = eventId;
    ui.selectedEventObj = events.find(function (e) { return e.id === eventId; }) || null;
    if (articleCache[eventId] && articleCache[eventId].ok === false) {
      delete articleCache[eventId];
    }
    openSheet('article');
    if (articleCache[eventId] && articleCache[eventId].ok) return;

    const mySeq = ++articleReqSeq;
    let progInFlight = false;
    if (articleProgressTimer) clearInterval(articleProgressTimer);
    articleProgressTimer = setInterval(async function () {
      if (progInFlight || mySeq !== articleReqSeq) return;
      if (ui.activeSheet !== 'article' || ui.selectedEventId !== eventId) return;
      progInFlight = true;
      try {
        const prog = await window.pywebview.api.get_event_article_progress(eventId);
        if (mySeq !== articleReqSeq) return;
        if (prog && prog.ok && appState && appState.intel_hub && Array.isArray(appState.intel_hub.events)) {
          const item = appState.intel_hub.events.find(function (x) { return x.id === eventId; });
          if (item) {
            item.article_progress = prog.progress;
            item.article_stage = prog.stage;
          }
          if (ui.activeSheet === 'article' && ui.selectedEventId === eventId) {
            const stEl = document.querySelector('#tb0SheetHost [data-live="art-stage"]');
            const flEl = document.querySelector('#tb0SheetHost [data-live="art-fill"]');
            if (stEl) stEl.textContent = prog.stage || 'Generating English intelligence brief...';
            if (flEl) flEl.style.width = Math.max(10, finiteNum(prog.progress, 15)) + '%';
          }
        }
      } catch (_err) {
      } finally {
        progInFlight = false;
      }
    }, 600);

    try {
      const res = await window.pywebview.api.get_event_article(eventId);
      articleCache[eventId] = res || { ok: false, reason: 'Empty response' };
    } catch (err) {
      articleCache[eventId] = { ok: false, reason: err && err.message ? err.message : 'Article request failed' };
    } finally {
      if (mySeq === articleReqSeq) {
        clearInterval(articleProgressTimer);
        articleProgressTimer = null;
      }
      if (mySeq === articleReqSeq && ui.activeSheet === 'article' && ui.selectedEventId === eventId) {
        const bodyWrap = document.querySelector('#tb0SheetHost [data-live="art-body"]');
        const evt = ui.selectedEventObj || ((appState && appState.intel_hub && appState.intel_hub.events) || []).find(function (x) { return x.id === eventId; });
        if (bodyWrap && evt) {
          bodyWrap.innerHTML = renderArticleInnerBodyHtml(evt);
          bindArticleRetryButton();
        }
      }
    }
  }

  async function triggerIntelRefreshAction() {
    if (busy.intelRefresh) return;
    busy.intelRefresh = true;
    const btn = document.getElementById('btnIntelRefresh');
    if (btn) {
      clearTimeout(refreshSpinTimer);
      btn.classList.remove('is-spinning');
      void btn.offsetWidth;
      btn.classList.add('is-spinning');
      refreshSpinTimer = setTimeout(function () {
        btn.classList.remove('is-spinning');
      }, 600);
    }
    showToast('Refreshing live intelligence...');
    stateEpoch++;
    try {
      const st = await window.pywebview.api.refresh_intel_digest();
      mergeStateDelta(st);
      renderCurrentView();
    } catch (err) {
      showToast('Refresh failed: ' + (err && err.message ? err.message : 'error'));
    } finally {
      busy.intelRefresh = false;
    }
  }

  async function initAppInfoAndSetup() {
    try {
      if (window.tb0Android && typeof window.tb0Android.getAppInfo === 'function') {
        const info = await window.tb0Android.getAppInfo();
        if (info && info.versionName) {
          ui.appVersion = 'V' + String(info.versionName).replace(/^[vV]/, '');
          ui.allowSelfUpdate = Boolean(info.allowSelfUpdate);
        }
      }
      if (window.tb0Android && typeof window.tb0Android.setKeepScreenOn === 'function' && ui.keepScreen) {
        window.tb0Android.setKeepScreenOn(true).catch(function () {});
      }
    } catch (_err) {}

    try {
      if (window.pywebview && window.pywebview.api) {
        setupStatus = await window.pywebview.api.get_setup_status();
        if (setupStatus && !setupStatus.onboarding_completed && !setupStatus.skip_ai_mode) {
          ui.onboardingMandatory = true;
          openSheet('aiSetup');
        }
      }
    } catch (_err) {}
    if (appState) renderCurrentView();
  }

  function wireDomEvents() {
    applyAmbient(ui.ambient);
    applyMaskState(ui.masked);
    setSwitchUi('togKeepScreen', ui.keepScreen);
    syncSegGroup('#segTf', 'data-tf', ui.tf, '#segTfThumb', ['1m', '5m', '15m']);
    syncSegGroup('#segBars', 'data-bars', String(ui.bars), '#segBarsThumb', ['30', '60', '120']);
    setupChartScrubbing();

    document.querySelectorAll('#tb0TabBar .lg-tab-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        setTab(btn.dataset.tab);
      });
    });

    const liveBtn = document.getElementById('btnLivePill');
    const togLive = document.getElementById('togLiveFeed');
    const handleTogglePause = async function () {
      if (busy.pause) return;
      busy.pause = true;
      stateEpoch++;
      try {
        const st = await window.pywebview.api.toggle_pause();
        mergeStateDelta(st);
        renderCurrentView();
        showToast(st.paused ? 'Live feed paused' : 'Live feed resumed');
      } catch (err) {
        showToast('Toggle failed: ' + (err && err.message ? err.message : 'error'));
      } finally {
        busy.pause = false;
      }
    };
    if (liveBtn) liveBtn.addEventListener('click', handleTogglePause);
    if (togLive) togLive.addEventListener('click', handleTogglePause);

    document.querySelectorAll('#segTf .seg-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        ui.tf = btn.dataset.tf;
        ui.scrubIdx = null;
        ui.scrubTs = null;
        syncSegGroup('#segTf', 'data-tf', ui.tf, '#segTfThumb', ['1m', '5m', '15m']);
        drawPriceChart();
      });
    });

    document.querySelectorAll('#segBars .seg-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        ui.bars = Number(btn.dataset.bars) || 60;
        ui.scrubIdx = null;
        ui.scrubTs = null;
        syncSegGroup('#segBars', 'data-bars', String(ui.bars), '#segBarsThumb', ['30', '60', '120']);
        drawPriceChart();
      });
    });

    const jumpBots = document.getElementById('jumpBotsCard');
    if (jumpBots) jumpBots.addEventListener('click', function () { setTab('bots'); });
    const jumpIntel = document.getElementById('jumpIntelCard');
    if (jumpIntel) jumpIntel.addEventListener('click', function () { setTab('intel'); });

    const evolveBtn = document.getElementById('btnEvolveNow');
    if (evolveBtn) {
      evolveBtn.addEventListener('click', async function () {
        if (ui.evolveBusy || (appState && appState.evolution_running)) return;
        ui.evolveBusy = true;
        stateEpoch++;
        renderBots(appState || {});
        showToast('Running genetic evolution...');
        try {
          const st = await window.pywebview.api.evolve_now();
          mergeStateDelta(st);
        } catch (err) {
          showToast('Evolve failed: ' + (err && err.message ? err.message : 'error'));
        } finally {
          ui.evolveBusy = false;
          renderCurrentView();
        }
      });
    }

    document.querySelectorAll('#botsSeg .seg-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        const nextSub = btn.dataset.botssub;
        if (nextSub === ui.botsSub) return;
        ui.botsSub = nextSub;
        renderBots(appState || {});
        const viewEl = document.getElementById(nextSub === 'strategies' ? 'botsStrategiesView' : 'botsActivityView');
        if (viewEl) {
          viewEl.classList.remove('bots-sub-enter');
          void viewEl.offsetWidth;
          viewEl.classList.add('bots-sub-enter');
        }
      });
    });

    const btnMask = document.getElementById('btnBotsMask');
    const togMask = document.getElementById('togMask');
    const handleMask = function () {
      applyMaskState(!ui.masked);
      if (ui.tab === 'bots' && appState) renderBots(appState);
      if (ui.activeSheet === 'bot') updateOpenSheetLive();
    };
    if (btnMask) btnMask.addEventListener('click', handleMask);
    if (togMask) togMask.addEventListener('click', handleMask);

    const botsList = document.getElementById('botsList');
    if (botsList) {
      botsList.addEventListener('click', function (e) {
        const card = e.target.closest('[data-bot-id]');
        if (!card) return;
        ui.selectedBotId = card.dataset.botId;
        openSheet('bot');
      });
    }

    const aiDiagPill = document.getElementById('btnAiDiagPill');
    if (aiDiagPill) aiDiagPill.addEventListener('click', function () { openSheet('aiDiag'); });
    const intelRefBtn = document.getElementById('btnIntelRefresh');
    if (intelRefBtn) intelRefBtn.addEventListener('click', triggerIntelRefreshAction);

    document.querySelectorAll('#intelFilterRow .filter-chip').forEach(function (chip) {
      chip.addEventListener('click', function () {
        ui.intelFilter = chip.dataset.filter;
        if (appState) renderIntel(appState);
      });
    });

    const newsList = document.getElementById('newsList');
    if (newsList) {
      newsList.addEventListener('click', function (e) {
        const card = e.target.closest('[data-event-id]');
        if (!card) return;
        fetchEventArticle(card.dataset.eventId);
      });
    }

    const togAutoEvolve = document.getElementById('togAutoEvolve');
    if (togAutoEvolve) {
      togAutoEvolve.addEventListener('click', async function () {
        if (busy.autoEvolve) return;
        busy.autoEvolve = true;
        stateEpoch++;
        try {
          const st = await window.pywebview.api.toggle_auto_evolve();
          mergeStateDelta(st);
          renderCurrentView();
        } catch (err) {
          showToast('Toggle failed: ' + (err && err.message ? err.message : 'error'));
        } finally {
          busy.autoEvolve = false;
        }
      });
    }

    const selInt = document.getElementById('selEvolveInterval');
    if (selInt) {
      selInt.addEventListener('change', async function () {
        if (busy.evolveInterval) return;
        busy.evolveInterval = true;
        stateEpoch++;
        try {
          const st = await window.pywebview.api.set_evolve_interval(Number(selInt.value));
          mergeStateDelta(st);
          renderCurrentView();
          showToast('Auto-evolve interval updated');
        } catch (err) {
          showToast('Interval update failed: ' + (err && err.message ? err.message : 'error'));
          renderCurrentView();
        } finally {
          busy.evolveInterval = false;
        }
      });
    }

    const btnReset = document.getElementById('btnOpenReset');
    if (btnReset) btnReset.addEventListener('click', function () { openSheet('reset'); });

    const btnAiSetup = document.getElementById('btnOpenAiSetup');
    if (btnAiSetup) {
      btnAiSetup.addEventListener('click', async function () {
        if (busy.aiSetupOpen) return;
        busy.aiSetupOpen = true;
        try {
          setupStatus = await window.pywebview.api.get_setup_status();
        } catch (_err) {
        } finally {
          busy.aiSetupOpen = false;
        }
        ui.onboardingMandatory = false;
        ui.apiKeyDraft = '';
        ui.keyVisible = false;
        ui.setupProbeMsg = '';
        ui.setupProbeOk = null;
        ui.setupModelDraft = (setupStatus && setupStatus.gemini_model) || DEFAULT_MODEL;
        ui.setupPreloadDraft = setupStatus ? Boolean(setupStatus.preload_intel_articles) : false;
        openSheet('aiSetup');
      });
    }

    const togPreload = document.getElementById('togPreload');
    if (togPreload) {
      togPreload.addEventListener('click', async function () {
        if (busy.preload) return;
        busy.preload = true;
        const next = !togPreload.classList.contains('on');
        stateEpoch++;
        try {
          const res = await window.pywebview.api.update_ai_preferences(null, next);
          if (res && res.ok) {
            const applied = Boolean(res.preload_intel_articles);
            setSwitchUi('togPreload', applied);
            if (!setupStatus) setupStatus = {};
            setupStatus.preload_intel_articles = applied;
            if (appState) {
              if (!appState.ui_prefs) appState.ui_prefs = {};
              appState.ui_prefs.preload_intel_articles = applied;
            }
            showToast(applied ? 'Background preload enabled' : 'Background preload disabled');
          } else {
            showToast((res && res.error) || 'Failed to update preference');
          }
        } catch (err) {
          showToast('Preference update failed');
        } finally {
          busy.preload = false;
        }
      });
    }

    const togKeep = document.getElementById('togKeepScreen');
    if (togKeep) {
      togKeep.addEventListener('click', function () {
        ui.keepScreen = !ui.keepScreen;
        writeStorage('tb0_keep_screen', ui.keepScreen ? '1' : '0');
        setSwitchUi('togKeepScreen', ui.keepScreen);
        if (window.tb0Android && typeof window.tb0Android.setKeepScreenOn === 'function') {
          window.tb0Android.setKeepScreenOn(ui.keepScreen).catch(function () {});
        }
      });
    }

    document.querySelectorAll('#segAmbient .seg-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        applyAmbient(btn.dataset.ambient);
      });
    });

    const handleExport = async function (fmt) {
      if (busy.exportJournal) return;
      busy.exportJournal = true;
      const btnCsvEl = document.getElementById('btnExportCsv');
      const btnJsonEl = document.getElementById('btnExportJson');
      if (btnCsvEl) btnCsvEl.disabled = true;
      if (btnJsonEl) btnJsonEl.disabled = true;
      try {
        const res = await window.pywebview.api.export_trade_journal(fmt);
        if (res && res.ok) showToast('Exported ' + finiteNum(res.count, 0) + ' trades (' + fmt.toUpperCase() + ')');
        else showToast((res && res.error) || 'Export cancelled');
      } catch (err) {
        showToast('Export failed: ' + (err && err.message ? err.message : 'error'));
      } finally {
        busy.exportJournal = false;
        if (btnCsvEl) btnCsvEl.disabled = false;
        if (btnJsonEl) btnJsonEl.disabled = false;
      }
    };
    const btnCsv = document.getElementById('btnExportCsv');
    const btnJson = document.getElementById('btnExportJson');
    if (btnCsv) btnCsv.addEventListener('click', function () { handleExport('csv'); });
    if (btnJson) btnJson.addEventListener('click', function () { handleExport('json'); });

    const btnLogs = document.getElementById('btnExportLogs');
    if (btnLogs) {
      btnLogs.addEventListener('click', async function () {
        if (busy.exportLogs) return;
        if (!window.tb0Android || typeof window.tb0Android.exportDebugLogs !== 'function') return;
        busy.exportLogs = true;
        try {
          const res = await window.tb0Android.exportDebugLogs();
          showToast(res && res.ok ? 'Debug logs exported' : ((res && res.error) || 'Log export cancelled'));
        } catch (err) {
          showToast('Log export error: ' + (err && err.message ? err.message : 'error'));
        } finally {
          busy.exportLogs = false;
        }
      });
    }

    const btnUpdates = document.getElementById('btnCheckUpdates');
    if (btnUpdates) {
      btnUpdates.addEventListener('click', async function () {
        if (busy.checkUpdates) return;
        busy.checkUpdates = true;
        ui.updateStatusText = 'Checking for updates...';
        renderSettings(appState || {});
        try {
          const res = await window.pywebview.api.check_for_updates();
          if (res && res.status === 'update_available' && res.download_url) {
            ui.pendingUpdate = res;
            ui.updateStatusText = 'Available: ' + res.latest_version;
          } else if (res && res.status === 'up_to_date') {
            ui.pendingUpdate = null;
            ui.updateStatusText = 'Up to date (' + (res.current_version || ui.appVersion) + ')';
          } else {
            ui.pendingUpdate = null;
            ui.updateStatusText = 'Status: ' + (res && res.status ? res.status : 'unavailable');
          }
          renderSettings(appState || {});
        } catch (_err) {
          ui.pendingUpdate = null;
          ui.updateStatusText = 'Update check failed';
          renderSettings(appState || {});
        } finally {
          busy.checkUpdates = false;
        }
      });
    }

    const btnInstallUpd = document.getElementById('btnInstallUpdate');
    if (btnInstallUpd) {
      btnInstallUpd.addEventListener('click', async function () {
        if (busy.installUpdate || !ui.pendingUpdate || !ui.pendingUpdate.download_url) return;
        busy.installUpdate = true;
        btnInstallUpd.disabled = true;
        showToast('Downloading & verifying APK...');
        try {
          const res = await window.tb0Android.downloadAndInstallUpdate(
            ui.pendingUpdate.download_url,
            ui.pendingUpdate.sha256 || ''
          );
          showToast((res && res.message) || 'Installer launched');
        } catch (err) {
          showToast('Update failed: ' + (err && err.message ? err.message : 'error'));
        } finally {
          busy.installUpdate = false;
          btnInstallUpd.disabled = false;
        }
      });
    }

    const btnShut = document.getElementById('btnShutdownArena');
    if (btnShut) btnShut.addEventListener('click', function () { openSheet('shutdown'); });

    const btnRemoveKey = document.getElementById('btnRemoveApiKey');
    if (btnRemoveKey) {
      btnRemoveKey.addEventListener('click', async function () {
        if (busy.removeKey) return;
        busy.removeKey = true;
        stateEpoch++;
        try {
          if (window.tb0Android && typeof window.tb0Android.removeApiKey === 'function') {
            await window.tb0Android.removeApiKey();
          } else if (window.pywebview && window.pywebview.api) {
            await window.pywebview.api.remove_api_key();
          }
          setupStatus = Object.assign({}, setupStatus || {}, { gemini_key_configured: false, ai_online: false });
          ui.apiKeyDraft = '';
          ui.setupProbeMsg = '';
          ui.setupProbeOk = null;
          renderSettings(appState || {});
          showToast('Stored Gemini API key removed');
          pollState(true);
        } catch (err) {
          showToast('Failed to remove key: ' + (err && err.message ? err.message : 'error'));
        } finally {
          busy.removeKey = false;
        }
      });
    }

    const btnDelAll = document.getElementById('btnDeleteAllData');
    if (btnDelAll) btnDelAll.addEventListener('click', function () { openSheet('deleteData'); });

    const btnLegal = document.getElementById('btnOpenLegal');
    if (btnLegal) btnLegal.addEventListener('click', function () { openSheet('legal'); });

    document.addEventListener('keydown', function (e) {
      if (!ui.activeSheet) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        closeSheet();
        return;
      }
      if (e.key === 'Tab') {
        const host = document.getElementById('tb0SheetHost');
        const dialog = host ? (host.querySelector('[role="dialog"]') || host) : null;
        const focusables = getSheetFocusables(dialog);
        if (!focusables.length) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
          e.preventDefault();
          first.focus();
        }
      }
    });

    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) pollState(true);
    });
    window.addEventListener('resize', scheduleChartDraw);
    window.addEventListener('tb0insets', scheduleChartDraw);
  }

  /* Android Hardware/Gesture Back Handler */
  window.tb0HandleAndroidBack = function () {
    if (ui.activeSheet) {
      if (ui.onboardingMandatory || ui.sheetActionBusy) return 'handled';
      closeSheet();
      return 'handled';
    }
    if (ui.tab !== 'market') {
      setTab('market');
      return 'handled';
    }
    openSheet('shutdown');
    return 'handled';
  };

  function boot() {
    wireDomEvents();
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(function () {
        scheduleChartDraw();
      });
    }
    if (window.pywebview && window.pywebview.api) {
      initAppInfoAndSetup();
      startPolling();
    } else {
      window.addEventListener('pywebviewready', function () {
        initAppInfoAndSetup();
        startPolling();
      }, { once: true });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
