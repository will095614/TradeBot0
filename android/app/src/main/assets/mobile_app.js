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
    scrubIdx: null,
    keyVisible: false,
    apiKeyDraft: '',
    setupProbeMsg: '',
    setupProbeOk: null,
    onboardingMandatory: false,
    pendingUpdate: null,
    appVersion: 'V2.1.0',
    allowSelfUpdate: false,
    evolveBusy: false,
    saveBusy: false,
  };

  let appState = null;
  let setupStatus = null;
  let pollTimer = null;
  let pollInFlight = false;
  let articleProgressTimer = null;
  let saveStatusTimer = null;
  let toastTimer = null;
  let lastSheetTrigger = null;
  let flowInitPrice = false;
  let prevSpotPrice = null;
  let lastBotsSig = '';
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
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.classList.add('hidden');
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
        html += '<span class="nf-digit-mask" aria-hidden="true"><span class="nf-digit-stack" style="transform:translateY(-' + idx + 'em)">' + stack + '</span></span>';
      } else {
        html += '<span class="nf-sep" aria-hidden="true">' + escHtml(ch) + '</span>';
      }
    }
    return html;
  }

  function updateNumberFlowEl(el, newStr, dir, animateRoll) {
    if (!el) return;
    el.setAttribute('aria-label', newStr);
    const stacks = el.querySelectorAll('.nf-digit-stack');
    const digitChars = newStr.replace(/[^0-9]/g, '');
    if (!animateRoll || el.dataset.nfLen !== String(newStr.length) || stacks.length !== digitChars.length) {
      el.classList.add('nf-flow');
      el.dataset.nfLen = String(newStr.length);
      el.innerHTML = buildNumberFlowInner(newStr);
      return;
    }
    for (let i = 0; i < stacks.length; i++) {
      const d = parseInt(digitChars[i], 10);
      stacks[i].style.transform = 'translateY(-' + d + 'em)';
    }
    el.classList.remove('tick-up', 'tick-down');
    if (dir > 0) el.classList.add('tick-up');
    else if (dir < 0) el.classList.add('tick-down');
    clearTimeout(el._nfColorTimer);
    el._nfColorTimer = setTimeout(function () {
      el.classList.remove('tick-up', 'tick-down');
    }, 420);
  }

  /* ------------------------------------------------------------------------
     Bridge Delta Merging & Polling
     ------------------------------------------------------------------------ */
  function mergeStateDelta(delta) {
    if (!delta || typeof delta !== 'object') return appState;
    if (!appState) {
      appState = delta;
      return appState;
    }
    const prev = appState;
    const merged = Object.assign({}, prev, delta);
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

  async function pollState(forceFull) {
    if (document.hidden && !forceFull) return;
    if (pollInFlight || !window.pywebview || !window.pywebview.api) return;
    pollInFlight = true;
    try {
      const delta = await window.pywebview.api.get_state_delta(Boolean(forceFull));
      mergeStateDelta(delta);
      renderCurrentView();
    } catch (_err) {
      /* Next tick retries silently */
    } finally {
      pollInFlight = false;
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

  function applyMaskState(masked) {
    ui.masked = Boolean(masked);
    writeStorage('tb0_masked', ui.masked ? '1' : '0');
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

  /* ------------------------------------------------------------------------
     Tab Navigation (Directional Slide + Fade, Mounted Capsule Dock)
     ------------------------------------------------------------------------ */
  function setTab(nextTab) {
    if (TAB_ORDER.indexOf(nextTab) < 0) return;
    const prevIdx = TAB_ORDER.indexOf(ui.tab);
    const nextIdx = TAB_ORDER.indexOf(nextTab);
    if (nextTab !== ui.tab) {
      const dirCls = nextIdx > prevIdx ? 'is-enter-right' : 'is-enter-left';
      ui.tab = nextTab;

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
      window.scrollTo(0, 0);
    }
    renderCurrentView();
    if (nextTab === 'market') {
      requestAnimationFrame(function () {
        drawPriceChart();
      });
    }
  }

  /* ------------------------------------------------------------------------
     Market Renderer + Interactive HiDPI Candlestick Chart
     ------------------------------------------------------------------------ */
  function getActiveCandles(state) {
    if (!state) return [];
    let src = state.candles || [];
    if (ui.tf === '5m' && Array.isArray(state.candles_5m) && state.candles_5m.length) {
      src = state.candles_5m;
    } else if (ui.tf === '15m' && Array.isArray(state.candles_15m) && state.candles_15m.length) {
      src = state.candles_15m;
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
    const banner = document.getElementById('tb0OfflineBanner');
    if (banner) {
      const showOffline = (Date.now() - bootTs > 10000) && Boolean(q.is_offline) && price <= 0;
      banner.classList.toggle('hidden', !showOffline);
    }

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

    const regimeText = formatRegimeLabel(macro.regime || 'NORMAL');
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
    if (!canvas || !wrap) return;

    const candles = getActiveCandles(appState);
    if (emptyEl) emptyEl.classList.toggle('hidden', candles.length > 0);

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
      ctx.restore();
      return;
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

    /* Subtle horizontal grid + right axis price labels */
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

      ctx.fillStyle = '#94A3B8';
      ctx.fillText('$' + gp.toFixed(0), padL + plotW + 6, gy);
    }

    /* Reference levels: ORB-H & MEAN with overlap avoidance */
    const orbVal = finiteNum(ind.orb_high, 0);
    const meanVal = finiteNum(ind.typical_mean, 0);
    const orbVis = orbVal >= minP && orbVal <= maxP;
    const meanVis = meanVal >= minP && meanVal <= maxP;
    const orbY = orbVis ? toY(orbVal) : null;
    const meanY = meanVis ? toY(meanVal) : null;

    let orbOffset = -8;
    let meanOffset = -8;
    if (orbVis && meanVis && Math.abs(orbY - meanY) < 18) {
      if (orbY <= meanY) {
        orbOffset = -9;
        meanOffset = 10;
      } else {
        meanOffset = -9;
        orbOffset = 10;
      }
    }

    const drawRefLine = function (ry, val, color, label, labelOffset) {
      if (ry === null) return;
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(padL, ry);
      ctx.lineTo(padL + plotW, ry);
      ctx.stroke();
      ctx.setLineDash([]);
      const txt = label + ' $' + val.toFixed(1);
      const ty = Math.max(padT + 7, Math.min(h - padB - 7, ry + labelOffset));
      const tw = ctx.measureText(txt).width + 8;
      ctx.fillStyle = 'rgba(3, 9, 20, 0.72)';
      ctx.fillRect(padL + 2, ty - 6, tw, 12);
      ctx.fillStyle = color;
      ctx.fillText(txt, padL + 6, ty);
      ctx.restore();
    };
    drawRefLine(orbY, orbVal, 'rgba(167, 139, 250, 0.88)', 'ORB-H', orbOffset);
    drawRefLine(meanY, meanVal, 'rgba(251, 191, 36, 0.84)', 'MEAN', meanOffset);

    /* Spot price hairline */
    const spot = finiteNum(q.price, candles[candles.length - 1].c);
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

    /* Current spot right pill */
    if (spot > 0) {
      const pillY = Math.max(padT + 8, Math.min(h - padB - 8, toY(spot)));
      ctx.fillStyle = 'rgba(14, 165, 233, 0.92)';
      const rx = padL + plotW + 3;
      const rw = padR - 5;
      const rh = 16;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(rx, pillY - rh / 2, rw, rh, 8);
      else ctx.rect(rx, pillY - rh / 2, rw, rh);
      ctx.fill();
      ctx.fillStyle = '#FFFFFF';
      ctx.font = '700 9.5px "TB0Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(spot.toFixed(1), rx + rw / 2, pillY + 0.5);
    }

    /* Crosshair scrub overlay */
    const pill = document.getElementById('chartScrubPill');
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
          'O ' + finiteNum(sc.o).toFixed(1) + ' \u00b7 ' +
          'H ' + finiteNum(sc.h).toFixed(1) + ' \u00b7 ' +
          'L ' + finiteNum(sc.l).toFixed(1) + ' \u00b7 ' +
          '<span class="' + (up ? 'text-up' : 'text-down') + '">C ' + finiteNum(sc.c).toFixed(2) + '</span>';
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
    const handlePointer = function (e) {
      const candles = getActiveCandles(appState);
      if (!candles.length) return;
      const rect = wrap.getBoundingClientRect();
      const plotW = Math.max(60, rect.width - 62);
      const relX = Math.max(0, Math.min(plotW, (e.clientX - rect.left) - 8));
      const idx = Math.max(0, Math.min(candles.length - 1, Math.floor((relX / plotW) * candles.length)));
      ui.scrubIdx = idx;
      drawPriceChart();
    };
    const clearScrub = function () {
      if (ui.scrubIdx !== null) {
        ui.scrubIdx = null;
        drawPriceChart();
      }
    };
    wrap.addEventListener('pointerdown', handlePointer);
    wrap.addEventListener('pointermove', function (e) {
      if (e.buttons > 0 || e.pointerType === 'mouse' || ui.scrubIdx !== null) handlePointer(e);
    });
    wrap.addEventListener('pointerup', clearScrub);
    wrap.addEventListener('pointercancel', clearScrub);
    wrap.addEventListener('pointerleave', clearScrub);
  }

  /* ------------------------------------------------------------------------
     Bots Renderer (2-Row Zero-Truncation Cards + DOM Change Guards)
     ------------------------------------------------------------------------ */
  function sparkSvgHtml(hist, color) {
    const arr = Array.isArray(hist) ? hist : [];
    if (arr.length < 2) {
      return '<svg width="48" height="22" viewBox="0 0 60 36" fill="none"><line x1="4" y1="18" x2="56" y2="18" stroke="' + escHtml(color) + '" stroke-width="1.5" stroke-dasharray="3 3" opacity="0.35"/></svg>';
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
      totalPnlEl.className = 'equity-delta tb0-mono ' + (netUsd >= 0 ? 'text-up' : 'text-down');
    }

    const listEl = document.getElementById('botsList');
    if (listEl) {
      const sig = String(ui.masked) + '|' + strategies.map(function (b) {
        return [b.id, b.rank, Math.round(finiteNum(b.equity)), b.roi_pct, b.in_position, b.qty, b.entry_price, b.intent, (b.equity_history || []).length].join(':');
      }).join('|');
      if (sig !== lastBotsSig) {
        lastBotsSig = sig;
        if (!strategies.length) {
          listEl.innerHTML = '<div class="lg-glass empty-state">Waiting for arena strategies to initialize...</div>';
        } else {
          listEl.innerHTML = strategies.map(function (b) {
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
            const badgeHtml = inPos
              ? '<span class="bot-pos-badge ' + sideCls + ' tb0-mono">' + sideText + ' \u00b7 ' + escHtml(levNum) + '</span><span class="bot-detail tb0-mono">' + escHtml(detailText) + '</span>'
              : '<span class="bot-lev-quiet tb0-mono">' + escHtml(b.leverage_label || levNum) + ' \u00b7</span><span class="bot-detail">' + escHtml(detailText) + '</span>';

            return (
              '<button type="button" class="lg-glass bot-card" data-bot-id="' + escHtml(b.id) + '">' +
                '<div class="bot-row-1">' +
                  '<div class="bot-name-group">' +
                    '<span class="lg-clear-chip bot-rank tb0-mono" style="color:' + escHtml(b.color || '#E2E8F0') + '">#' + finiteNum(b.rank, 1) + '</span>' +
                    '<span class="bot-name">' + escHtml(cleanBotName(b.name || b.id)) + '</span>' +
                  '</div>' +
                  '<div class="bot-eq-group">' +
                    '<div class="bot-eq tb0-mono ' + (ui.masked ? 'tb0-blur' : '') + '" data-maskable>' + escHtml(fmtUsd(b.equity, 0)) + '</div>' +
                    '<div class="bot-roi tb0-mono ' + (roi >= 0 ? 'text-up' : 'text-down') + '">' + escHtml(fmtSignedPct(roi)) + '</div>' +
                  '</div>' +
                '</div>' +
                '<div class="bot-row-2">' +
                  '<div class="bot-status-group">' + badgeHtml + '</div>' +
                  '<div class="bot-spark">' + sparkSvgHtml(b.equity_history, b.color || '#00F2FE') + '</div>' +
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
      const fSig = fills.length + ':' + (topFill.seq || 0) + ':' + (topFill.time || '');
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
            return (
              '<div class="lg-glass fill-card">' +
                '<div class="fill-left">' +
                  '<div class="fill-top">' +
                    '<span class="lg-clear-chip chip-mono">' + escHtml(actionTxt) + '</span>' +
                    '<span class="fill-bot">' + escHtml(f.strategy || '') + '</span>' +
                  '</div>' +
                  '<div class="fill-meta">' + escHtml(f.reason || '') + ' \u00b7 ' + escHtml(f.time || '') + '</div>' +
                '</div>' +
                '<div class="fill-right">' +
                  '<div class="fill-qty tb0-mono">' + finiteNum(f.qty, 0).toFixed(2) + ' ETH @ ' + escHtml(fmtUsd(f.price, 2)) + '</div>' +
                  '<div class="fill-pnl tb0-mono ' + pnlCls + '">' + escHtml(pnlTxt) + '</div>' +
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
    const text = ((evt.headline || '') + ' ' + (evt.summary || '') + ' ' + (evt.tickers || []).join(' ')).toLowerCase();
    if (filter === 'crypto') return dom === 'crypto' || text.indexOf('eth') >= 0 || text.indexOf('btc') >= 0 || text.indexOf('crypto') >= 0;
    if (filter === 'macro') return dom === 'macro' || dom === 'fx' || text.indexOf('yield') >= 0 || text.indexOf('inflation') >= 0;
    if (filter === 'fed') return text.indexOf('fed') >= 0 || text.indexOf('fomc') >= 0 || text.indexOf('pce') >= 0 || text.indexOf('cpi') >= 0;
    if (filter === 'tech') return dom === 'tech' || text.indexOf('semi') >= 0 || text.indexOf('ai') >= 0 || text.indexOf('nvda') >= 0;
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
    if (hlEl && macro.active_headline) {
      hlEl.textContent = macro.active_headline;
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
      const nSig = ui.intelFilter + '|' + filtered.length + '|' + (filtered[0] ? (filtered[0].id + ':' + filtered[0].article_state) : 'empty');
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

    setSwitchUi('togAutoEvolve', Boolean(state.auto_evolve_enabled));
    const selInt = document.getElementById('selEvolveInterval');
    if (selInt && state.auto_evolve_interval_sec && document.activeElement !== selInt) {
      selInt.value = String(state.auto_evolve_interval_sec);
    }

    const prefs = state.ui_prefs || {};
    setSwitchUi('togPreload', Boolean(prefs.preload_intel_articles));
    setSwitchUi('togKeepScreen', ui.keepScreen);
    applyMaskState(ui.masked);

    const verBadge = document.getElementById('settingsVersionBadge');
    if (verBadge) verBadge.textContent = ui.appVersion;

    const aiKeySub = document.getElementById('setAiKeySub');
    if (aiKeySub) {
      const model = (setupStatus && setupStatus.gemini_model) || prefs.gemini_model || DEFAULT_MODEL;
      const aiOnline = Boolean(setupStatus && setupStatus.ai_online);
      const keyOk = Boolean(setupStatus && setupStatus.gemini_key_configured);
      const statusTxt = aiOnline ? 'Connected' : (keyOk ? 'Key Saved (Offline)' : 'Pure Math Standby');
      aiKeySub.textContent = statusTxt + ' \u00b7 ' + model;
    }

    const updSub = document.getElementById('setUpdateSub');
    const updRow = document.getElementById('updateInstallRow');
    if (updSub && !ui.pendingUpdate) {
      updSub.textContent = 'Current: ' + ui.appVersion;
    }
    if (updRow) {
      const canInstall = Boolean(ui.pendingUpdate && ui.pendingUpdate.download_url && ui.allowSelfUpdate);
      updRow.classList.toggle('hidden', !canInstall);
    }
  }

  function renderCurrentView() {
    if (!appState) return;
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
    clearTimersOnSheetClose();
    if (!ui.activeSheet && document.activeElement && document.activeElement !== document.body) {
      lastSheetTrigger = document.activeElement;
    }
    ui.activeSheet = kind;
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

  function closeSheet() {
    if (ui.onboardingMandatory) {
      ui.onboardingMandatory = false;
      submitSetupSave(true);
      return;
    }
    clearTimersOnSheetClose();
    ui.activeSheet = null;
    document.documentElement.classList.remove('has-sheet');
    document.body.classList.remove('has-sheet');
    const host = document.getElementById('tb0SheetHost');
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
    const evText = evKnown
      ? ('Monte Carlo Gate \u00b7 ' + String(b.mc_verdict) + ' (EV ' + (finiteNum(b.expected_r) >= 0 ? '+' : '') + finiteNum(b.expected_r).toFixed(2) + 'R \u00b7 Win ' + finiteNum(b.target_prob, 0).toFixed(0) + '%)')
      : ('Monte Carlo Gate \u00b7 ' + (b.mc_verdict || 'Awaiting next entry setup'));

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
    return {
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
    };
  }

  function updateOpenSheetLive() {
    if (!appState || !ui.activeSheet) return;
    const host = document.getElementById('tb0SheetHost');
    if (!host) return;

    if (ui.activeSheet === 'bot') {
      const strategies = appState.strategies || [];
      const b = strategies.find(function (x) { return x.id === ui.selectedBotId; }) || strategies[0];
      if (!b) return;
      const v = computeBotSheetValues(b);
      const statusEl = host.querySelector('[data-live="bot-status"]');
      const eqEl = host.querySelector('[data-live="bot-eq"]');
      const polyEl = host.querySelector('[data-live="bot-poly"]');
      const wrEl = host.querySelector('[data-live="bot-wrdd"]');
      const shpEl = host.querySelector('[data-live="bot-sharpe"]');
      const slEl = host.querySelector('[data-live="bot-sl"]');
      const tpEl = host.querySelector('[data-live="bot-tp"]');
      const evEl = host.querySelector('[data-live="bot-ev"]');
      if (statusEl) {
        statusEl.textContent = v.statusText;
        statusEl.className = v.statusCls;
      }
      if (eqEl) {
        eqEl.textContent = v.eqText;
        eqEl.className = 'tb0-mono ' + (v.roi >= 0 ? 'text-up' : 'text-down');
      }
      if (polyEl) polyEl.setAttribute('points', v.eqPts);
      if (wrEl) wrEl.textContent = v.wrDd;
      if (shpEl) shpEl.textContent = v.sharpe;
      if (slEl) slEl.textContent = v.sl;
      if (tpEl) tpEl.textContent = v.tp;
      if (evEl) {
        evEl.textContent = v.evText;
        evEl.className = 'sheet-ev-pill tb0-mono ' + v.evCls;
      }
    } else if (ui.activeSheet === 'aiDiag') {
      const ai = (appState.intel_hub && appState.intel_hub.ai) || {};
      const used = finiteNum(ai.tokens_used, 0);
      const saved = finiteNum(ai.tokens_saved, 0);
      const total = used + saved;
      const savedPct = total > 0 ? Math.round((saved / total) * 100) : 0;
      const reqEl = host.querySelector('[data-live="ai-req"]');
      const tokEl = host.querySelector('[data-live="ai-tokens"]');
      if (reqEl) reqEl.textContent = finiteNum(ai.successful_requests, 0) + ' OK \u00b7 ' + finiteNum(ai.failed_requests, 0) + ' Fail';
      if (tokEl) tokEl.textContent = used.toLocaleString('en-US') + ' used \u00b7 ' + savedPct + '% dedup saved';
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
          '<div class="lg-modal-panel" role="dialog" aria-modal="true">' +
            '<div class="modal-header">' +
              '<div class="modal-title-stack"><h2 class="sheet-title">Strategy</h2></div>' +
              '<button type="button" class="lg-clear-chip sheet-close-btn" data-close-sheet aria-label="Close">&times;</button>' +
            '</div>' +
            '<p class="sheet-sub" style="margin-bottom:0;">Loading telemetry...</p>' +
          '</div>' +
        '</div>'
      );
    }

    const v = computeBotSheetValues(b);
    const gp = b.genome_params || {};

    return (
      '<div class="lg-modal-backdrop" data-close-backdrop>' +
        '<div class="lg-modal-panel" role="dialog" aria-modal="true" style="--bot-accent:' + escHtml(b.color || '#00F2FE') + '">' +
          '<div class="modal-header">' +
            '<div class="modal-title-stack">' +
              '<div class="sheet-title-row">' +
                '<span class="lg-clear-chip bot-rank tb0-mono" style="color:' + escHtml(b.color || '#E2E8F0') + '">#' + finiteNum(b.rank, 1) + '</span>' +
                '<h2 class="sheet-title">' + escHtml(cleanBotName(b.name || b.id)) + '</h2>' +
              '</div>' +
              '<div class="modal-meta-row">' +
                '<span class="lg-clear-chip chip-mono">' + escHtml(v.levLabel) + '</span>' +
                '<span data-live="bot-status" class="' + v.statusCls + '">' + escHtml(v.statusText) + '</span>' +
              '</div>' +
            '</div>' +
            '<button type="button" class="lg-clear-chip sheet-close-btn" data-close-sheet aria-label="Close">&times;</button>' +
          '</div>' +
          '<div class="lg-glass sheet-card">' +
            '<div class="news-top" style="margin-bottom:6px;">' +
              '<span class="sheet-metric-label">Session equity curve</span>' +
              '<span data-live="bot-eq" class="tb0-mono ' + (v.roi >= 0 ? 'text-up' : 'text-down') + '">' + escHtml(v.eqText) + '</span>' +
            '</div>' +
            '<svg viewBox="0 0 280 62" style="width:100%;height:60px;display:block;" aria-hidden="true">' +
              '<polyline data-live="bot-poly" points="' + v.eqPts + '" fill="none" stroke="' + escHtml(b.color || '#00F2FE') + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>' +
            '</svg>' +
          '</div>' +
          '<div class="sheet-grid-2">' +
            '<div class="lg-glass sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Win / Max DD</div><div data-live="bot-wrdd" class="sheet-metric-val tb0-mono">' + escHtml(v.wrDd) + '</div></div>' +
            '<div class="lg-glass sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Sharpe Ratio</div><div data-live="bot-sharpe" class="sheet-metric-val tb0-mono">' + escHtml(v.sharpe) + '</div></div>' +
            '<div class="lg-glass sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Stop Loss</div><div data-live="bot-sl" class="sheet-metric-val text-danger tb0-mono">' + escHtml(v.sl) + '</div></div>' +
            '<div class="lg-glass sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Take Profit</div><div data-live="bot-tp" class="sheet-metric-val text-up tb0-mono">' + escHtml(v.tp) + '</div></div>' +
          '</div>' +
          '<div data-live="bot-ev" class="sheet-ev-pill tb0-mono ' + v.evCls + '">' + escHtml(v.evText) + '</div>' +
          '<div class="settings-section-label">Genome parameters</div>' +
          '<div class="sheet-grid-3 tb0-mono">' +
            '<div class="lg-clear-chip sheet-card" style="margin-bottom:0;padding:8px 9px;"><div class="sheet-metric-label">Risk/Trade</div><div class="sheet-metric-val">' + finiteNum(gp.risk_per_trade_pct, 1.0).toFixed(2) + '%</div></div>' +
            '<div class="lg-clear-chip sheet-card" style="margin-bottom:0;padding:8px 9px;"><div class="sheet-metric-label">Stop %</div><div class="sheet-metric-val">' + finiteNum(gp.stop_loss_pct, 1.5).toFixed(2) + '%</div></div>' +
            '<div class="lg-clear-chip sheet-card" style="margin-bottom:0;padding:8px 9px;"><div class="sheet-metric-label">News Sens</div><div class="sheet-metric-val">' + finiteNum(gp.news_sensitivity, 0.5).toFixed(2) + '</div></div>' +
          '</div>' +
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
    const pattern = new RegExp('(' + headings.map(function (h) { return h.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }).join('|') + ')', 'g');
    const matches = [];
    let m;
    while ((m = pattern.exec(src)) !== null) {
      matches.push({ heading: m[1], index: m.index, len: m[0].length });
    }
    if (!matches.length) {
      return src.split(/\n{2,}/).filter(Boolean).map(function (p) {
        return { title: 'Intelligence Brief', body: p.trim() };
      });
    }
    const sections = [];
    for (let i = 0; i < matches.length; i++) {
      const start = matches[i].index + matches[i].len;
      const end = (i + 1 < matches.length) ? matches[i + 1].index : src.length;
      const body = src.slice(start, end).replace(/^[:\s\-]+/, '').trim();
      if (body) sections.push({ title: matches[i].heading, body: body });
    }
    return sections;
  }

  function buildArticleSheetHtml() {
    const events = (appState && appState.intel_hub && appState.intel_hub.events) || [];
    const evt = events.find(function (e) { return e.id === ui.selectedEventId; });
    if (!evt) {
      return '<div class="lg-sheet-backdrop" data-close-backdrop><div class="lg-sheet-panel">' + sheetHeaderHtml('<h2 class="sheet-title">Intelligence Brief</h2>') + '<p class="sheet-sub">Event unavailable.</p></div></div>';
    }
    const cached = articleCache[evt.id];
    const sent = finiteNum(evt.sentiment, 0);
    const sentTxt = (sent >= 0 ? '+' : '') + sent.toFixed(2);
    const tickers = Array.isArray(evt.tickers) ? evt.tickers.slice(0, 5) : [];

    let bodyHtml = '';
    if (cached && cached.ok && cached.article) {
      const sections = parseArticleSections(cached.article);
      bodyHtml = sections.map(function (sec) {
        return '<div class="lg-glass sheet-card"><div class="sheet-metric-label" style="color:#7DD3FC;font-weight:600;margin-bottom:4px;">' + escHtml(sec.title) + '</div><p class="sheet-sub" style="margin:0;color:#E2E8F0;">' + escHtml(sec.body) + '</p></div>';
      }).join('');
    } else if (cached && cached.ok === false) {
      bodyHtml =
        '<div class="lg-glass sheet-card">' +
          '<div class="sheet-metric-label text-warn" style="font-weight:600;margin-bottom:4px;">Full brief unavailable</div>' +
          '<p class="sheet-sub" style="margin-bottom:8px;">' + escHtml(cached.reason || 'Gemini AI standby or offline.') + '</p>' +
          '<p class="sheet-sub" style="margin-bottom:10px;color:#E2E8F0;">Summary: ' + escHtml(evt.summary || '') + '</p>' +
          '<button type="button" id="btnRetryArticle" class="tb0-cta-pill lg-pill-prism full-cta">Retry Article</button>' +
        '</div>';
    } else {
      const pct = Math.max(10, finiteNum(evt.article_progress, 15));
      const stage = evt.article_stage || 'Generating English intelligence brief...';
      bodyHtml =
        '<div class="lg-glass sheet-card">' +
          '<div class="sheet-metric-label" style="color:#7DD3FC;margin-bottom:6px;">' + escHtml(stage) + '</div>' +
          '<div class="sync-track"><div class="sync-fill" style="width:' + pct + '%;"></div></div>' +
          '<p class="sheet-sub" style="margin-top:10px;margin-bottom:0;">Summary: ' + escHtml(evt.summary || '') + '</p>' +
        '</div>';
    }

    return (
      '<div class="lg-sheet-backdrop" data-close-backdrop>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<span class="sheet-metric-label">' + escHtml(evt.source || 'News') + ' \u00b7 ' + escHtml(evt.time || '') + '</span>') +
          '<h2 class="sheet-title" style="margin-bottom:8px;line-height:1.35;">' + escHtml(evt.headline || evt.raw_title || '') + '</h2>' +
          '<div class="ticker-row" style="margin-bottom:12px;">' +
            '<span class="lg-clear-chip ticker-chip tb0-mono">' + escHtml(sentTxt) + '</span>' +
            tickers.map(function (t) { return '<span class="lg-clear-chip ticker-chip tb0-mono">' + escHtml(t) + '</span>'; }).join('') +
          '</div>' +
          bodyHtml +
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
          (diagMsg ? '<div class="sheet-ev-pill sheet-ev-pill--block">' + escHtml(diagMsg) + '</div>' : '') +
          '<div class="sheet-grid-2">' +
            '<div class="lg-glass sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Model</div><div class="sheet-metric-val tb0-mono" style="font-size:11.5px;">' + escHtml(ai.model_commander || DEFAULT_MODEL) + '</div></div>' +
            '<div class="lg-glass sheet-card" style="margin-bottom:0;"><div class="sheet-metric-label">Requests</div><div data-live="ai-req" class="sheet-metric-val tb0-mono">' + finiteNum(ai.successful_requests, 0) + ' OK \u00b7 ' + finiteNum(ai.failed_requests, 0) + ' Fail</div></div>' +
          '</div>' +
          '<div class="lg-glass sheet-card" style="margin-top:10px;">' +
            '<div class="news-top" style="margin-bottom:6px;"><span class="sheet-metric-label">Token utilization</span><span data-live="ai-tokens" class="tb0-mono">' + used.toLocaleString('en-US') + ' used \u00b7 ' + savedPct + '% dedup saved</span></div>' +
            '<div class="sync-track" style="height:8px;display:flex;">' +
              '<div style="height:100%;width:' + usedPct + '%;background:#38BDF8;"></div>' +
              '<div style="height:100%;width:' + savedPct + '%;background:#10F5A0;"></div>' +
            '</div>' +
          '</div>' +
          '<button type="button" id="btnSheetRefreshIntel" class="tb0-cta-pill lg-pill-prism full-cta">Refresh News Analysis</button>' +
        '</div>' +
      '</div>'
    );
  }

  function buildAiSetupSheetHtml() {
    const models = (setupStatus && Array.isArray(setupStatus.allowed_models) && setupStatus.allowed_models.length)
      ? setupStatus.allowed_models
      : [DEFAULT_MODEL, 'gemini-2.5-flash', 'gemini-2.5-flash-lite'];
    const activeModel = (setupStatus && setupStatus.gemini_model) || DEFAULT_MODEL;
    const preloadOn = setupStatus ? Boolean(setupStatus.preload_intel_articles) : false;
    const keyConfigured = setupStatus ? Boolean(setupStatus.gemini_key_configured) : false;
    const aiOnline = setupStatus ? Boolean(setupStatus.ai_online) : false;

    const probePill = ui.setupProbeMsg
      ? '<div class="sheet-ev-pill ' + (ui.setupProbeOk ? 'sheet-ev-pill--pass' : 'sheet-ev-pill--block') + '" style="margin-top:8px;margin-bottom:0;">' + escHtml(ui.setupProbeMsg) + '</div>'
      : (aiOnline
          ? '<div class="sheet-ev-pill sheet-ev-pill--pass" style="margin-top:8px;margin-bottom:0;">Gemini AI Connected (Keystore)</div>'
          : (keyConfigured
              ? '<div class="sheet-ev-pill" style="margin-top:8px;margin-bottom:0;">Key saved in Android Keystore (offline or unverified)</div>'
              : '<div class="sheet-ev-pill" style="margin-top:8px;margin-bottom:0;">Optional: continue without a key for Pure Math Standby</div>'));

    return (
      '<div class="lg-sheet-backdrop" data-close-backdrop>' +
        '<div class="lg-sheet-panel" role="dialog" aria-modal="true" tabindex="-1">' +
          sheetHeaderHtml('<h2 class="sheet-title">TradeBot0 AI Setup</h2>', false) +
          '<p class="sheet-sub">Optional: your Gemini key is encrypted inside Android Keystore and used only for market news and regime analysis. Continue without a key to run Pure Math Standby.</p>' +
          '<div class="field-group">' +
            '<div class="field-label-row">' +
              '<label for="inpGeminiKey">Google Gemini API Key (Optional)</label>' +
              '<button type="button" id="btnGetGeminiKey" class="field-link">Get a key</button>' +
            '</div>' +
            '<div class="input-row">' +
              '<input id="inpGeminiKey" class="glass-input tb0-mono" type="' + (ui.keyVisible ? 'text' : 'password') + '" value="' + escHtml(ui.apiKeyDraft) + '" placeholder="' + (keyConfigured ? 'Saved in Keystore (enter new key to replace)' : 'AIzaSy... (optional)') + '" aria-label="Google Gemini API Key" autocomplete="off" spellcheck="false" />' +
              '<button type="button" id="btnToggleKeyVis" class="lg-clear-chip glass-input-btn">' + (ui.keyVisible ? 'Hide' : 'Show') + '</button>' +
              '<button type="button" id="btnTestKey" class="lg-clear-chip glass-input-btn">Test</button>' +
            '</div>' +
            probePill +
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

  function wireActiveSheetHandlers() {
    const host = document.getElementById('tb0SheetHost');
    if (!host) return;
    const backdrop = host.querySelector('[data-close-backdrop]');
    if (backdrop) {
      backdrop.addEventListener('click', function (e) {
        if (e.target === backdrop) closeSheet();
      });
    }
    host.querySelectorAll('[data-close-sheet]').forEach(function (btn) {
      btn.addEventListener('click', closeSheet);
    });

    if (ui.activeSheet === 'article') {
      const retryBtn = document.getElementById('btnRetryArticle');
      if (retryBtn && ui.selectedEventId) {
        retryBtn.addEventListener('click', function () {
          delete articleCache[ui.selectedEventId];
          fetchEventArticle(ui.selectedEventId);
        });
      }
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
        confirmResetBtn.addEventListener('click', async function () {
          confirmResetBtn.disabled = true;
          try {
            const st = await window.pywebview.api.reset_arena();
            mergeStateDelta(st);
            closeSheet();
            renderCurrentView();
            showToast('Arena reset to $100,000.00 virtual cash');
          } catch (err) {
            showToast('Reset failed: ' + (err && err.message ? err.message : 'error'));
            closeSheet();
          }
        });
      }
    }

    if (ui.activeSheet === 'deleteData') {
      const delConfirmBtn = document.getElementById('btnConfirmDeleteAllData');
      if (delConfirmBtn) {
        delConfirmBtn.addEventListener('click', async function () {
          delConfirmBtn.disabled = true;
          delConfirmBtn.textContent = 'Deleting...';
          try {
            if (window.tb0Android && typeof window.tb0Android.deleteAllLocalData === 'function') {
              await window.tb0Android.deleteAllLocalData();
            } else if (window.pywebview && window.pywebview.api) {
              await window.pywebview.api.delete_all_local_data();
            }
            try {
              if (window.localStorage) {
                window.localStorage.removeItem('tb0_ambient');
                window.localStorage.removeItem('tb0_masked');
                window.localStorage.removeItem('tb0_keep_screen');
              }
            } catch (_e) {}
            setupStatus = Object.assign({}, setupStatus || {}, {
              gemini_key_configured: false,
              ai_online: false,
              preload_intel_articles: false,
            });
            ui.apiKeyDraft = '';
            ui.masked = false;
            ui.keepScreen = false;
            applyAmbient('ocean');
            applyMaskState(false);
            closeSheet();
            showToast('All local data deleted');
            pollState(true);
          } catch (err) {
            showToast('Delete failed: ' + (err && err.message ? err.message : 'error'));
            closeSheet();
          }
        });
      }
    }

    if (ui.activeSheet === 'legal') {
      const loadLegalDoc = async function (filename) {
        const viewer = document.getElementById('legalDocViewer');
        if (viewer) viewer.textContent = 'Loading ' + filename + '...';
        document.querySelectorAll('.legal-tab-chip').forEach(function (chip) {
          chip.classList.toggle('is-active', chip.dataset.legalFile === filename);
        });
        try {
          const resp = await fetch('legal/' + filename);
          if (!resp.ok) throw new Error('HTTP ' + resp.status);
          const text = await resp.text();
          if (viewer) viewer.textContent = text;
        } catch (err) {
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
        issuesBtn.addEventListener('click', function () {
          if (window.pywebview && window.pywebview.api) {
            window.pywebview.api.open_external_url('https://github.com/will095614/TradeBot0/issues').catch(function () {});
          }
        });
      }
      loadLegalDoc('PRIVACY.md');
    }

    if (ui.activeSheet === 'shutdown') {
      const shutBtn = document.getElementById('btnConfirmShutdown');
      if (shutBtn) {
        shutBtn.addEventListener('click', async function () {
          shutBtn.disabled = true;
          shutBtn.textContent = 'Saving...';
          try {
            await window.pywebview.api.shutdown(true);
          } catch (_err) {}
          closeSheet();
        });
      }
    }
  }

  function wireAiSetupSheet() {
    const inp = document.getElementById('inpGeminiKey');
    if (inp) {
      inp.addEventListener('input', function () {
        ui.apiKeyDraft = inp.value;
      });
    }
    const toggleVis = document.getElementById('btnToggleKeyVis');
    if (toggleVis) {
      toggleVis.addEventListener('click', function () {
        ui.keyVisible = !ui.keyVisible;
        renderActiveSheetBody();
      });
    }
    const getKeyBtn = document.getElementById('btnGetGeminiKey');
    if (getKeyBtn) {
      getKeyBtn.addEventListener('click', function () {
        window.pywebview.api.open_external_url('https://aistudio.google.com/apikey').catch(function () {});
      });
    }
    const testBtn = document.getElementById('btnTestKey');
    if (testBtn) {
      testBtn.addEventListener('click', async function () {
        const keyVal = inp ? inp.value.trim() : ui.apiKeyDraft.trim();
        testBtn.disabled = true;
        testBtn.textContent = '...';
        try {
          const res = await window.pywebview.api.test_api_key('gemini', keyVal);
          ui.setupProbeOk = Boolean(res && res.ok);
          ui.setupProbeMsg = (res && res.message) ? res.message : (ui.setupProbeOk ? 'Connected' : 'Verification failed');
        } catch (err) {
          ui.setupProbeOk = false;
          ui.setupProbeMsg = err && err.message ? err.message : 'Test failed';
        }
        renderActiveSheetBody();
      });
    }
    const preloadBtn = document.getElementById('togSetupPreload');
    if (preloadBtn) {
      preloadBtn.addEventListener('click', function () {
        const next = !preloadBtn.classList.contains('on');
        if (!setupStatus) setupStatus = {};
        setupStatus.preload_intel_articles = next;
        setSwitchUi('togSetupPreload', next);
      });
    }
    const saveBtn = document.getElementById('btnSaveSetup');
    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        submitSetupSave(false);
      });
    }
    const skipBtn = document.getElementById('btnSkipSetup');
    if (skipBtn) {
      skipBtn.addEventListener('click', function () {
        submitSetupSave(true);
      });
    }
  }

  async function submitSetupSave(skipKey) {
    if (ui.saveBusy) return;
    ui.saveBusy = true;
    const inp = document.getElementById('inpGeminiKey');
    const sel = document.getElementById('selSetupModel');
    const preloadBtn = document.getElementById('togSetupPreload');
    const keyVal = skipKey ? '' : (inp ? inp.value.trim() : ui.apiKeyDraft.trim());
    const modelVal = sel ? sel.value : DEFAULT_MODEL;
    const preloadVal = preloadBtn ? Boolean(preloadBtn.classList.contains('on')) : false;

    const statusLine = document.getElementById('setupSaveStatus');
    if (statusLine) {
      statusLine.classList.remove('hidden');
      statusLine.textContent = 'Saving configuration...';
    }
    if (saveStatusTimer) clearInterval(saveStatusTimer);
    saveStatusTimer = setInterval(async function () {
      try {
        const st = await window.pywebview.api.get_save_launch_status();
        if (st && st.message && statusLine) statusLine.textContent = st.message;
      } catch (_err) {}
    }, 350);

    try {
      const res = await window.pywebview.api.save_and_launch({
        gemini: keyVal,
        model: modelVal,
        preload_articles: preloadVal,
      });
      if (res && res.ok) {
        ui.onboardingMandatory = false;
        ui.apiKeyDraft = '';
        ui.setupProbeMsg = '';
        setupStatus = Object.assign({}, setupStatus || {}, {
          onboarding_completed: true,
          gemini_key_configured: Boolean(res.gemini_key_configured),
          gemini_model: res.gemini_model || modelVal,
          preload_intel_articles: preloadVal,
          ai_online: Boolean(res.ai_online),
        });
        try {
          await window.pywebview.api.start_live_trading();
        } catch (_err) {}
        closeSheet();
        showToast(res.message || 'Setup saved.');
        pollState(true);
      } else {
        ui.setupProbeOk = false;
        ui.setupProbeMsg = (res && res.message) ? res.message : 'Save failed';
        renderActiveSheetBody();
      }
    } catch (err) {
      ui.setupProbeOk = false;
      ui.setupProbeMsg = err && err.message ? err.message : 'Save failed';
      renderActiveSheetBody();
    } finally {
      ui.saveBusy = false;
      clearInterval(saveStatusTimer);
      saveStatusTimer = null;
    }
  }

  function wireResetSlider() {
    const track = document.getElementById('resetSliderTrack');
    const thumb = document.getElementById('resetSliderThumb');
    const fill = document.getElementById('resetSliderFill');
    const lbl = document.getElementById('resetSliderLabel');
    if (!track || !thumb) return;

    let active = false;
    let startX = 0;
    let maxDx = 1;
    let dx = 0;

    track.addEventListener('pointerdown', function (e) {
      active = true;
      startX = e.clientX;
      maxDx = Math.max(1, track.clientWidth - thumb.clientWidth - 12);
      dx = 0;
      thumb.style.transition = 'none';
      if (track.setPointerCapture) track.setPointerCapture(e.pointerId);
    });
    track.addEventListener('pointermove', function (e) {
      if (!active) return;
      dx = Math.max(0, Math.min(maxDx, e.clientX - startX));
      const pct = dx / maxDx;
      thumb.style.transform = 'translateX(' + dx.toFixed(1) + 'px)';
      if (fill) fill.style.width = Math.min(100, pct * 100).toFixed(1) + '%';
      if (lbl) lbl.style.opacity = String(Math.max(0.15, 1 - pct * 1.15));
    });
    const finish = async function () {
      if (!active) return;
      active = false;
      if (dx / maxDx >= 0.82) {
        if (lbl) lbl.textContent = 'Resetting...';
        try {
          const st = await window.pywebview.api.reset_arena();
          mergeStateDelta(st);
          closeSheet();
          renderCurrentView();
          showToast('Arena reset to $100,000.00');
        } catch (err) {
          showToast('Reset failed: ' + (err && err.message ? err.message : 'error'));
          closeSheet();
        }
        return;
      }
      thumb.style.transition = 'transform 0.24s var(--ease-out)';
      thumb.style.transform = 'translateX(0px)';
      if (fill) fill.style.width = '0%';
      if (lbl) lbl.style.opacity = '1';
    };
    track.addEventListener('pointerup', finish);
    track.addEventListener('pointercancel', finish);
  }

  /* ------------------------------------------------------------------------
     Interactive Actions
     ------------------------------------------------------------------------ */
  async function fetchEventArticle(eventId) {
    ui.selectedEventId = eventId;
    openSheet('article');
    if (articleCache[eventId] && articleCache[eventId].ok) return;

    if (articleProgressTimer) clearInterval(articleProgressTimer);
    articleProgressTimer = setInterval(async function () {
      try {
        const prog = await window.pywebview.api.get_event_article_progress(eventId);
        if (prog && prog.ok && appState && appState.intel_hub && Array.isArray(appState.intel_hub.events)) {
          const item = appState.intel_hub.events.find(function (x) { return x.id === eventId; });
          if (item) {
            item.article_progress = prog.progress;
            item.article_stage = prog.stage;
          }
          if (ui.activeSheet === 'article' && ui.selectedEventId === eventId) {
            renderActiveSheetBody();
          }
        }
      } catch (_err) {}
    }, 600);

    try {
      const res = await window.pywebview.api.get_event_article(eventId);
      articleCache[eventId] = res || { ok: false, reason: 'Empty response' };
    } catch (err) {
      articleCache[eventId] = { ok: false, reason: err && err.message ? err.message : 'Article request failed' };
    } finally {
      clearInterval(articleProgressTimer);
      articleProgressTimer = null;
      if (ui.activeSheet === 'article' && ui.selectedEventId === eventId) {
        renderActiveSheetBody();
      }
    }
  }

  async function triggerIntelRefreshAction() {
    const btn = document.getElementById('btnIntelRefresh');
    if (btn) {
      btn.classList.add('is-spinning');
      setTimeout(function () { btn.classList.remove('is-spinning'); }, 620);
    }
    showToast('Refreshing live intelligence...');
    try {
      const st = await window.pywebview.api.refresh_intel_digest();
      mergeStateDelta(st);
      renderCurrentView();
    } catch (err) {
      showToast('Refresh failed: ' + (err && err.message ? err.message : 'error'));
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
      try {
        const st = await window.pywebview.api.toggle_pause();
        mergeStateDelta(st);
        renderCurrentView();
        showToast(st.paused ? 'Live feed paused' : 'Live feed resumed');
      } catch (_err) {}
    };
    if (liveBtn) liveBtn.addEventListener('click', handleTogglePause);
    if (togLive) togLive.addEventListener('click', handleTogglePause);

    document.querySelectorAll('#segTf .seg-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        ui.tf = btn.dataset.tf;
        ui.scrubIdx = null;
        syncSegGroup('#segTf', 'data-tf', ui.tf, '#segTfThumb', ['1m', '5m', '15m']);
        drawPriceChart();
      });
    });

    document.querySelectorAll('#segBars .seg-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        ui.bars = Number(btn.dataset.bars) || 60;
        ui.scrubIdx = null;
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
        ui.evolveBusy = true;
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
        ui.botsSub = btn.dataset.botssub;
        renderBots(appState || {});
      });
    });

    const btnMask = document.getElementById('btnBotsMask');
    const togMask = document.getElementById('togMask');
    const handleMask = function () {
      applyMaskState(!ui.masked);
      if (ui.tab === 'bots' && appState) renderBots(appState);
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
        try {
          const st = await window.pywebview.api.toggle_auto_evolve();
          mergeStateDelta(st);
          renderCurrentView();
        } catch (_err) {}
      });
    }

    const selInt = document.getElementById('selEvolveInterval');
    if (selInt) {
      selInt.addEventListener('change', async function () {
        try {
          const st = await window.pywebview.api.set_evolve_interval(Number(selInt.value));
          mergeStateDelta(st);
          renderCurrentView();
          showToast('Auto-evolve interval updated');
        } catch (_err) {}
      });
    }

    const btnReset = document.getElementById('btnOpenReset');
    if (btnReset) btnReset.addEventListener('click', function () { openSheet('reset'); });

    const btnAiSetup = document.getElementById('btnOpenAiSetup');
    if (btnAiSetup) {
      btnAiSetup.addEventListener('click', async function () {
        try {
          setupStatus = await window.pywebview.api.get_setup_status();
        } catch (_err) {}
        ui.onboardingMandatory = false;
        ui.setupProbeMsg = '';
        openSheet('aiSetup');
      });
    }

    const togPreload = document.getElementById('togPreload');
    if (togPreload) {
      togPreload.addEventListener('click', async function () {
        const next = !togPreload.classList.contains('on');
        try {
          const res = await window.pywebview.api.update_ai_preferences(null, next);
          if (res && res.ok) {
            setSwitchUi('togPreload', res.preload_intel_articles);
            if (setupStatus) setupStatus.preload_intel_articles = res.preload_intel_articles;
            showToast(next ? 'Background preload enabled' : 'Background preload disabled');
          }
        } catch (_err) {}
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
      try {
        const res = await window.pywebview.api.export_trade_journal(fmt);
        if (res && res.ok) showToast('Exported ' + finiteNum(res.count, 0) + ' trades (' + fmt.toUpperCase() + ')');
        else showToast((res && res.error) || 'Export cancelled');
      } catch (err) {
        showToast('Export failed: ' + (err && err.message ? err.message : 'error'));
      }
    };
    const btnCsv = document.getElementById('btnExportCsv');
    const btnJson = document.getElementById('btnExportJson');
    if (btnCsv) btnCsv.addEventListener('click', function () { handleExport('csv'); });
    if (btnJson) btnJson.addEventListener('click', function () { handleExport('json'); });

    const btnLogs = document.getElementById('btnExportLogs');
    if (btnLogs) {
      btnLogs.addEventListener('click', async function () {
        if (!window.tb0Android || typeof window.tb0Android.exportDebugLogs !== 'function') return;
        try {
          const res = await window.tb0Android.exportDebugLogs();
          showToast(res && res.ok ? 'Debug logs exported' : ((res && res.error) || 'Log export cancelled'));
        } catch (err) {
          showToast('Log export error: ' + (err && err.message ? err.message : 'error'));
        }
      });
    }

    const btnUpdates = document.getElementById('btnCheckUpdates');
    if (btnUpdates) {
      btnUpdates.addEventListener('click', async function () {
        const updSub = document.getElementById('setUpdateSub');
        if (updSub) updSub.textContent = 'Checking for updates...';
        try {
          const res = await window.pywebview.api.check_for_updates();
          if (res && res.status === 'update_available' && res.download_url) {
            ui.pendingUpdate = res;
            if (updSub) updSub.textContent = 'Available: ' + res.latest_version;
          } else if (res && res.status === 'up_to_date') {
            ui.pendingUpdate = null;
            if (updSub) updSub.textContent = 'Up to date (' + (res.current_version || ui.appVersion) + ')';
          } else {
            if (updSub) updSub.textContent = 'Status: ' + (res && res.status ? res.status : 'unavailable');
          }
          renderSettings(appState || {});
        } catch (err) {
          if (updSub) updSub.textContent = 'Update check failed';
        }
      });
    }

    const btnInstallUpd = document.getElementById('btnInstallUpdate');
    if (btnInstallUpd) {
      btnInstallUpd.addEventListener('click', async function () {
        if (!ui.pendingUpdate || !ui.pendingUpdate.download_url) return;
        showToast('Downloading & verifying APK...');
        try {
          const res = await window.tb0Android.downloadAndInstallUpdate(
            ui.pendingUpdate.download_url,
            ui.pendingUpdate.sha256 || ''
          );
          showToast((res && res.message) || 'Installer launched');
        } catch (err) {
          showToast('Update failed: ' + (err && err.message ? err.message : 'error'));
        }
      });
    }

    const btnShut = document.getElementById('btnShutdownArena');
    if (btnShut) btnShut.addEventListener('click', function () { openSheet('shutdown'); });

    const btnRemoveKey = document.getElementById('btnRemoveApiKey');
    if (btnRemoveKey) {
      btnRemoveKey.addEventListener('click', async function () {
        try {
          if (window.tb0Android && typeof window.tb0Android.removeApiKey === 'function') {
            await window.tb0Android.removeApiKey();
          } else if (window.pywebview && window.pywebview.api) {
            await window.pywebview.api.remove_api_key();
          }
          setupStatus = Object.assign({}, setupStatus || {}, { gemini_key_configured: false, ai_online: false });
          ui.apiKeyDraft = '';
          ui.setupProbeMsg = '';
          renderSettings(appState || {});
          showToast('Stored Gemini API key removed');
        } catch (err) {
          showToast('Failed to remove key: ' + (err && err.message ? err.message : 'error'));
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
    window.addEventListener('resize', function () {
      if (ui.tab === 'market') drawPriceChart();
    });
  }

  /* Android Hardware/Gesture Back Handler */
  window.tb0HandleAndroidBack = function () {
    if (ui.activeSheet) {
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
        if (ui.tab === 'market') drawPriceChart();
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
