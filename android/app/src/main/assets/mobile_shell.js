/* TradeBot0 for Android V1.0.2 — Portrait Mobile Shell & Navigation
 * Loaded after app.js; wires 4-tab mobile navigation, chart bar-count presets,
 * Controls tab actions, and Android Back button modal/tab handling.
 */
(function () {
  'use strict';

  let activeMobileTab = 'arena';
  let pendingUpdateInfo = null;

  function initMobileShell() {
    if (!document.body || document.getElementById('tb0BottomNav')) return;
    document.documentElement.classList.add('tb0-android');
    document.body.classList.add('tb0-android');
    document.body.setAttribute('data-mobile-tab', activeMobileTab);

    injectChartZoomBar();
    injectControlsView();
    injectBottomNav();
    refreshControlsUi();

    setInterval(refreshControlsUi, 2000);
  }

  function injectChartZoomBar() {
    const tools = document.querySelector('.spatial-center-chart .panel-tools');
    if (!tools || document.getElementById('tb0ZoomStrip')) return;
    const strip = document.createElement('div');
    strip.id = 'tb0ZoomStrip';
    strip.className = 'tb0-zoom-strip';
    strip.setAttribute('role', 'group');
    strip.setAttribute('aria-label', 'Visible candle count');

    [30, 60, 120].forEach(function (count) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tb0-zoom-btn' + (Number(window.__TB0_MOBILE_CANDLE_LIMIT) === count ? ' is-active' : '');
      btn.textContent = count + 'b';
      btn.addEventListener('click', function () {
        window.__TB0_MOBILE_CANDLE_LIMIT = count;
        strip.querySelectorAll('.tb0-zoom-btn').forEach(function (b) {
          b.classList.toggle('is-active', b === btn);
        });
        if (typeof window.drawPriceChart === 'function' && window.latestState) {
          window.drawPriceChart(window.latestState);
        }
        if (typeof window.triggerSmoothResize === 'function') {
          window.triggerSmoothResize();
        }
      });
      strip.appendChild(btn);
    });
    tools.appendChild(strip);
  }

  function injectControlsView() {
    const host = document.getElementById('viewStageHost');
    if (!host || document.getElementById('tb0MobileControlsView')) return;

    const section = document.createElement('section');
    section.id = 'tb0MobileControlsView';
    section.innerHTML = [
      '<div class="tb0-controls-card">',
      '  <div class="tb0-controls-title">Arena Execution Controls</div>',
      '  <div class="tb0-controls-grid">',
      '    <button type="button" class="tb0-ctrl-btn tb0-ctrl-btn--primary" id="mBtnEvolve">Evolve Now</button>',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnPause">Pause / Resume</button>',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnAutoEvolve">Auto-Evolve: ON</button>',
      '    <button type="button" class="tb0-ctrl-btn tb0-ctrl-btn--danger" id="mBtnReset">Reset Arena</button>',
      '  </div>',
      '  <div class="tb0-ctrl-row">',
      '    <span>Auto-Evolve Interval</span>',
      '    <select id="mSelectInterval" class="tb0-ctrl-select">',
      '      <option value="3600">1 hour</option>',
      '      <option value="7200">2 hours</option>',
      '      <option value="14400">4 hours</option>',
      '      <option value="21600" selected>6 hours</option>',
      '      <option value="43200">12 hours</option>',
      '      <option value="86400">24 hours</option>',
      '    </select>',
      '  </div>',
      '</div>',
      '<div class="tb0-controls-card">',
      '  <div class="tb0-controls-title">AI, Display &amp; Device</div>',
      '  <div class="tb0-controls-grid">',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnAiSetup">AI Key &amp; Model</button>',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnPrivate">Mask Balances</button>',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnBackdrop">Backdrop Mode</button>',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnKeepScreen">Keep Screen On: OFF</button>',
      '  </div>',
      '</div>',
      '<div class="tb0-controls-card">',
      '  <div class="tb0-controls-title">Exports &amp; Diagnostics</div>',
      '  <div class="tb0-controls-grid">',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnExportCsv">Export CSV</button>',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnExportJson">Export JSON</button>',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnExportLogs">Export Logs</button>',
      '    <button type="button" class="tb0-ctrl-btn" id="mBtnCheckUpdates">Check Updates</button>',
      '  </div>',
      '  <div id="mUpdateStatus" class="tb0-ctrl-status">TradeBot0 for Android V1.0.2</div>',
      '  <button type="button" class="tb0-ctrl-btn tb0-ctrl-btn--primary" id="mBtnInstallUpdate" style="display:none;">Download &amp; Install Update</button>',
      '</div>',
      '<div class="tb0-controls-card">',
      '  <div class="tb0-controls-title">Session</div>',
      '  <button type="button" class="tb0-ctrl-btn tb0-ctrl-btn--danger" id="mBtnShutdown">Save &amp; Exit Arena</button>',
      '</div>',
    ].join('\n');

    host.appendChild(section);

    document.getElementById('mBtnEvolve').addEventListener('click', function () {
      if (typeof window.triggerEvolution === 'function') window.triggerEvolution();
    });
    document.getElementById('mBtnPause').addEventListener('click', function () {
      if (typeof window.togglePause === 'function') window.togglePause();
    });
    document.getElementById('mBtnAutoEvolve').addEventListener('click', function () {
      if (typeof window.toggleAutoEvolve === 'function') window.toggleAutoEvolve();
    });
    document.getElementById('mBtnReset').addEventListener('click', function () {
      if (typeof window.requestResetArena === 'function') window.requestResetArena();
    });
    document.getElementById('mSelectInterval').addEventListener('change', function (e) {
      if (typeof window.selectEvolveInterval === 'function') window.selectEvolveInterval(e.target.value);
    });
    document.getElementById('mBtnAiSetup').addEventListener('click', function () {
      if (typeof window.openSetupWizardModal === 'function') window.openSetupWizardModal(true);
    });
    document.getElementById('mBtnPrivate').addEventListener('click', function () {
      if (typeof window.togglePrivateBalance === 'function') window.togglePrivateBalance();
    });
    document.getElementById('mBtnBackdrop').addEventListener('click', function () {
      if (typeof window.cycleBackdropMode === 'function') window.cycleBackdropMode();
    });

    let keepOn = false;
    const keepBtn = document.getElementById('mBtnKeepScreen');
    keepBtn.addEventListener('click', function () {
      keepOn = !keepOn;
      keepBtn.textContent = 'Keep Screen On: ' + (keepOn ? 'ON' : 'OFF');
      if (window.tb0Android && typeof window.tb0Android.setKeepScreenOn === 'function') {
        window.tb0Android.setKeepScreenOn(keepOn).catch(function () {});
      }
    });

    document.getElementById('mBtnExportCsv').addEventListener('click', function () {
      if (typeof window.exportTradeJournal === 'function') window.exportTradeJournal('csv');
    });
    document.getElementById('mBtnExportJson').addEventListener('click', function () {
      if (typeof window.exportTradeJournal === 'function') window.exportTradeJournal('json');
    });
    document.getElementById('mBtnExportLogs').addEventListener('click', function () {
      const statusEl = document.getElementById('mUpdateStatus');
      if (window.tb0Android && typeof window.tb0Android.exportDebugLogs === 'function') {
        window.tb0Android.exportDebugLogs().then(function (r) {
          if (statusEl) statusEl.textContent = (r && r.ok) ? 'Debug logs exported.' : ((r && r.error) || 'Log export cancelled.');
        }).catch(function (err) {
          if (statusEl) statusEl.textContent = 'Log export error: ' + err.message;
        });
      }
    });

    document.getElementById('mBtnCheckUpdates').addEventListener('click', function () {
      const statusEl = document.getElementById('mUpdateStatus');
      const installBtn = document.getElementById('mBtnInstallUpdate');
      if (statusEl) statusEl.textContent = 'Checking for updates...';
      window.pywebview.api.check_for_updates().then(function (res) {
        if (!res) return;
        if (res.status === 'update_available' && res.download_url) {
          pendingUpdateInfo = res;
          if (statusEl) {
            statusEl.textContent = 'Update available: ' + res.latest_version + (res.notes ? ' — ' + res.notes : '');
          }
          if (installBtn) installBtn.style.display = 'flex';
        } else if (res.status === 'up_to_date') {
          if (statusEl) statusEl.textContent = 'Up to date (' + (res.current_version || 'V1.0.2') + ').';
          if (installBtn) installBtn.style.display = 'none';
        } else {
          if (statusEl) statusEl.textContent = 'Update status: ' + (res.status || 'unavailable');
        }
      }).catch(function (err) {
        if (statusEl) statusEl.textContent = 'Update check failed: ' + err.message;
      });
    });

    document.getElementById('mBtnInstallUpdate').addEventListener('click', function () {
      const statusEl = document.getElementById('mUpdateStatus');
      if (!pendingUpdateInfo || !pendingUpdateInfo.download_url) return;
      if (statusEl) statusEl.textContent = 'Downloading & verifying APK...';
      window.tb0Android.downloadAndInstallUpdate(
        pendingUpdateInfo.download_url,
        pendingUpdateInfo.sha256 || ''
      ).then(function (res) {
        if (statusEl) statusEl.textContent = (res && res.message) ? res.message : 'Installer launched.';
      }).catch(function (err) {
        if (statusEl) statusEl.textContent = 'Update failed: ' + err.message;
      });
    });

    document.getElementById('mBtnShutdown').addEventListener('click', function () {
      if (typeof window.requestShutdown === 'function') window.requestShutdown();
    });
  }

  function injectBottomNav() {
    const nav = document.createElement('nav');
    nav.id = 'tb0BottomNav';
    nav.className = 'tb0-bottom-nav';
    nav.setAttribute('aria-label', 'Mobile navigation');

    const tabs = [
      { id: 'arena', label: 'Arena', icon: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/></svg>' },
      { id: 'orderflow', label: 'Orderflow', icon: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 7h16M4 12h16M4 17h10"/></svg>' },
      { id: 'intel', label: 'Intel Hub', icon: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>' },
      { id: 'controls', label: 'Controls', icon: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c0 .66.39 1.26 1 1.51.31.13.65.2.99.2H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>' },
    ];

    tabs.forEach(function (t) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tb0-nav-btn' + (t.id === activeMobileTab ? ' is-active' : '');
      btn.dataset.tab = t.id;
      btn.innerHTML = t.icon + '<span>' + t.label + '</span>';
      btn.addEventListener('click', function () {
        setMobileTab(t.id);
      });
      nav.appendChild(btn);
    });

    document.body.appendChild(nav);
  }

  function setMobileTab(tab) {
    activeMobileTab = tab;
    document.body.setAttribute('data-mobile-tab', tab);
    document.querySelectorAll('#tb0BottomNav .tb0-nav-btn').forEach(function (b) {
      b.classList.toggle('is-active', b.dataset.tab === tab);
    });
    if (typeof window.switchMainView === 'function') {
      window.switchMainView(tab === 'intel' ? 'intel' : 'arena');
    }
    if (tab === 'arena' && typeof window.triggerSmoothResize === 'function') {
      setTimeout(window.triggerSmoothResize, 40);
    }
    window.scrollTo(0, 0);
    document.documentElement.scrollTop = 0;
    document.body.scrollTop = 0;
  }
  window.tb0MobileSetTab = setMobileTab;

  function refreshControlsUi() {
    const st = window.latestState;
    if (!st) return;
    const pauseBtn = document.getElementById('mBtnPause');
    if (pauseBtn) {
      pauseBtn.textContent = st.paused ? 'Resume Feed' : 'Pause Feed';
    }
    const autoBtn = document.getElementById('mBtnAutoEvolve');
    if (autoBtn) {
      autoBtn.textContent = 'Auto-Evolve: ' + (st.auto_evolve_enabled ? 'ON' : 'OFF');
    }
    const sel = document.getElementById('mSelectInterval');
    if (sel && st.auto_evolve_interval_sec && document.activeElement !== sel) {
      sel.value = String(st.auto_evolve_interval_sec);
    }
  }

  function isVisible(id) {
    const el = document.getElementById(id);
    return Boolean(el && el.style.display !== 'none' && getComputedStyle(el).display !== 'none');
  }

  window.tb0HandleAndroidBack = function () {
    if (isVisible('wizardCloseConfirmModal') && typeof window.closeWizardCloseConfirm === 'function') {
      window.closeWizardCloseConfirm();
      return 'handled';
    }
    if (isVisible('strategyDetailModal') && typeof window.closeStrategyDetailModal === 'function') {
      window.closeStrategyDetailModal();
      return 'handled';
    }
    if (isVisible('resetConfirmModal') && typeof window.closeResetModal === 'function') {
      window.closeResetModal();
      return 'handled';
    }
    if (isVisible('commandPaletteModal') && typeof window.closeCommandPalette === 'function') {
      window.closeCommandPalette();
      return 'handled';
    }
    if (isVisible('setupWizardModal')) {
      if (typeof window.requestCloseSetupWizardModal === 'function') {
        window.requestCloseSetupWizardModal();
      } else if (typeof window.closeSetupWizardModal === 'function') {
        window.closeSetupWizardModal();
      }
      return 'handled';
    }
    if (isVisible('shutdownModal') && typeof window.closeShutdownModal === 'function') {
      window.closeShutdownModal();
      return 'handled';
    }
    if (activeMobileTab !== 'arena') {
      setMobileTab('arena');
      return 'handled';
    }
    if (typeof window.promptShutdownSave === 'function') {
      window.promptShutdownSave();
      return 'handled';
    }
    return 'exit';
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initMobileShell);
  } else {
    initMobileShell();
  }
})();
