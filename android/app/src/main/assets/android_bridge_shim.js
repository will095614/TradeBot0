/* TradeBot0 for Android V1.0.0 — Async WebMessage Bridge Shim
 * Loaded before app.js; exposes window.pywebview.api (22 methods) and window.tb0Android.
 */
(function () {
  'use strict';

  window.__TB0_ANDROID__ = true;
  window.__TB0_MOBILE_CANDLE_LIMIT = 30;

  let nextCallId = 1;
  const pending = new Map();

  function attachReceiver() {
    if (window.tb0Native && !window.tb0Native._tb0Bound) {
      window.tb0Native._tb0Bound = true;
      window.tb0Native.onmessage = function (event) {
        let msg;
        try {
          msg = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
        } catch (err) {
          return;
        }
        if (!msg || typeof msg.id === 'undefined') return;
        const entry = pending.get(msg.id);
        if (!entry) return;
        pending.delete(msg.id);
        if (msg.ok) {
          entry.resolve(msg.data);
        } else {
          entry.reject(new Error(msg.error || 'Native bridge call failed'));
        }
      };
    }
  }

  function invokeNative(kind, method, args) {
    attachReceiver();
    return new Promise(function (resolve, reject) {
      if (!window.tb0Native || typeof window.tb0Native.postMessage !== 'function') {
        reject(new Error('Android WebMessage bridge unavailable'));
        return;
      }
      const id = nextCallId++;
      pending.set(id, { resolve: resolve, reject: reject });
      try {
        window.tb0Native.postMessage(
          JSON.stringify({
            id: id,
            kind: kind,
            method: method,
            args: Array.isArray(args) ? args : [],
          })
        );
      } catch (err) {
        pending.delete(id);
        reject(err);
      }
    });
  }

  const apiProxy = new Proxy(
    {},
    {
      get: function (_target, prop) {
        if (typeof prop !== 'string') return undefined;
        return function () {
          const args = Array.prototype.slice.call(arguments);
          return invokeNative('bridge', prop, args);
        };
      },
    }
  );

  window.pywebview = {
    api: apiProxy,
  };

  window.tb0Android = {
    exportDebugLogs: function () {
      return invokeNative('android', 'exportDebugLogs', []);
    },
    removeApiKey: function () {
      return invokeNative('android', 'removeApiKey', []);
    },
    deleteAllLocalData: function () {
      return invokeNative('android', 'deleteAllLocalData', []);
    },
    setKeepScreenOn: function (enabled) {
      return invokeNative('android', 'setKeepScreenOn', [Boolean(enabled)]);
    },
    downloadAndInstallUpdate: function (url, sha256) {
      return invokeNative('android', 'downloadAndInstallUpdate', [String(url || ''), String(sha256 || '')]);
    },
    getAppInfo: function () {
      return invokeNative('android', 'getAppInfo', []);
    },
  };

  attachReceiver();
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      attachReceiver();
      window.dispatchEvent(new Event('pywebviewready'));
    });
  } else {
    setTimeout(function () {
      attachReceiver();
      window.dispatchEvent(new Event('pywebviewready'));
    }, 0);
  }
})();
