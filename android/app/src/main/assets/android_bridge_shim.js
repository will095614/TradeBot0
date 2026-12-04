/* TradeBot0 for Android — Async WebMessage Bridge Shim
 * Loaded before mobile_app.js; exposes window.pywebview.api and window.tb0Android.
 */
(function () {
  'use strict';

  window.__TB0_ANDROID__ = true;

  let nextCallId = 1;
  const pending = new Map();
  const LONG_TIMEOUT_METHODS = new Set([
    'get_event_article',
    'save_and_launch',
    'continue_without_key',
    'test_api_key',
    'reset_arena',
    'delete_all_local_data',
    'check_for_updates',
    'export_trade_journal',
    'exportDebugLogs',
    'downloadAndInstallUpdate',
    'shutdown',
  ]);
  const STANDARD_TIMEOUT_MS = 15000;
  const LONG_TIMEOUT_MS = 95000;
  const RESERVED_PROXY_PROPS = new Set(['then', 'catch', 'finally', 'toJSON', 'constructor', 'valueOf']);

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
        clearTimeout(entry.timer);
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
      const dispatch = function () {
        if (!window.tb0Native || typeof window.tb0Native.postMessage !== 'function') {
          reject(new Error('Android WebMessage bridge unavailable'));
          return;
        }
        const id = nextCallId++;
        const timeoutMs = LONG_TIMEOUT_METHODS.has(method) ? LONG_TIMEOUT_MS : STANDARD_TIMEOUT_MS;
        const timer = setTimeout(function () {
          const entry = pending.get(id);
          if (!entry) return;
          pending.delete(id);
          entry.reject(new Error('Native bridge call timed out: ' + method));
        }, timeoutMs);
        pending.set(id, { resolve: resolve, reject: reject, timer: timer });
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
          clearTimeout(timer);
          reject(err);
        }
      };

      if (window.tb0Native && typeof window.tb0Native.postMessage === 'function') {
        dispatch();
        return;
      }

      const started = Date.now();
      const pollWait = setInterval(function () {
        attachReceiver();
        if (window.tb0Native && typeof window.tb0Native.postMessage === 'function') {
          clearInterval(pollWait);
          dispatch();
        } else if (Date.now() - started >= 3000) {
          clearInterval(pollWait);
          reject(new Error('Android WebMessage bridge unavailable'));
        }
      }, 50);
    });
  }

  const apiProxy = new Proxy(
    {},
    {
      get: function (_target, prop) {
        if (typeof prop !== 'string' || RESERVED_PROXY_PROPS.has(prop)) return undefined;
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
