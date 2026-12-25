'use strict';
/* Android transport. Desktop browsers keep their normal HTTP transport. */
(() => {
  const bridge = window.DaykeepNative;
  if (!bridge || typeof bridge.request !== 'function') return;
  document.documentElement.classList.add('native-app');
  const pending = new Map();
  let sequence = 0;
  const message = detail => window.dispatchEvent(new CustomEvent('daykeep-native', {detail}));
  window.DaykeepGetNativeStatus = () => {
    try {
      if (typeof bridge.nativeStatus !== 'function') return {};
      const value = bridge.nativeStatus();
      const result = typeof value === 'string' ? JSON.parse(value) : value;
      return result && typeof result === 'object' ? result : {};
    } catch (_) { return {}; }
  };
  window.DaykeepNativeResult = (id, payload) => {
    const request = pending.get(String(id));
    if (!request) return;
    pending.delete(String(id));
    clearTimeout(request.timer);
    request.cleanup();
    try {
      const response = typeof payload === 'string' ? JSON.parse(payload) : payload;
      if (!response || !Number.isInteger(response.status) || response.status < 200 || response.status > 599) {
        throw new Error('Daykeep returned an unexpected response. Close and reopen the app, then try again.');
      }
      const body = [204, 205, 304].includes(response.status) ? null :
        (typeof response.body === 'string' ? response.body : JSON.stringify(response.body ?? {}));
      request.resolve(new Response(body, {status: response.status, headers: {'Content-Type': 'application/json', 'Cache-Control': 'no-store'}}));
    } catch (error) { request.reject(error); }
  };
  window.fetch = async (input, options = {}) => {
    const requestURL = new URL(typeof input === 'string' ? input : input.url, location.href);
    if (requestURL.origin !== location.origin || !/^\/api(?:\/|$)/.test(requestURL.pathname)) {
      throw new Error('This request is not available inside Daykeep. External pages open in your browser.');
    }
    const method = String(options.method || (typeof input === 'object' && input.method) || 'GET').toUpperCase();
    if (!['GET', 'POST', 'PATCH', 'DELETE', 'PUT'].includes(method)) throw new Error('Unsupported app request.');
    const body = options.body ?? (typeof input === 'object' && method !== 'GET' ? await input.clone().text() : '{}');
    if (typeof body !== 'string') throw new Error('Daykeep expects a JSON request.');
    const signal = options.signal || (typeof input === 'object' ? input.signal : undefined);
    if (signal?.aborted) throw new DOMException('Request cancelled.', 'AbortError');
    return new Promise((resolve, reject) => {
      const id = String(++sequence);
      const abort = () => {
        const request = pending.get(id);
        if (!request) return;
        pending.delete(id); clearTimeout(request.timer); request.cleanup();
        reject(new DOMException('Request cancelled.', 'AbortError'));
      };
      const cleanup = () => signal?.removeEventListener('abort', abort);
      const timer = setTimeout(() => {
        if (!pending.has(id)) return;
        pending.delete(id); cleanup();
        reject(new Error('Daykeep is taking too long to respond. Close and reopen the app before checking whether your change was saved.'));
      }, 180000);
      pending.set(id, {resolve, reject, timer, cleanup});
      signal?.addEventListener('abort', abort, {once: true});
      try { bridge.request(id, method, requestURL.pathname + requestURL.search, body); }
      catch (error) { pending.delete(id); clearTimeout(timer); cleanup(); reject(error); }
    });
  };
  window.DaykeepNativeEvent = payload => {
    try {
      const event = typeof payload === 'string' ? JSON.parse(payload) : payload;
      if (event && typeof event === 'object') message(event);
    } catch (_) { message({type: 'error', message: 'Could not finish that action. Please try again.'}); }
  };
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!link) return;
    const value = link.getAttribute('href');
    if (!value || value.startsWith('#')) return;
    let url;
    try { url = new URL(value, location.href); } catch (_) { return; }
    const exportPath = /^\/api\/(?:backup|export|calendar\.ics)$/.test(url.pathname) || /^\/api\/documents\/[A-Za-z0-9_-]+\/download$/.test(url.pathname);
    if (url.origin === location.origin && exportPath) {
      event.preventDefault(); event.stopImmediatePropagation();
      try { bridge.exportFile(url.pathname); }
      catch (_) { message({type: 'error', message: 'The file could not be saved. Please try again.'}); }
    } else if (url.origin !== location.origin && ['https:', 'http:'].includes(url.protocol)) {
      event.preventDefault(); event.stopImmediatePropagation();
      try { bridge.openExternal(url.href); }
      catch (_) { message({type: 'error', message: 'The page could not be opened. Please try again.'}); }
    } else if (url.pathname.startsWith('/api/')) {
      event.preventDefault(); event.stopImmediatePropagation();
    }
  }, true);
  // Android Back closes a sheet or returns to Today before leaving the app.
  window.DaykeepNativeBack = () => {
    const openDialog = document.querySelector('dialog[open]');
    if (openDialog) {
      if (window.DaykeepRequestClose) window.DaykeepRequestClose();
      else openDialog.close();
      return true;
    }
    if (location.hash && location.hash !== '#today') {
      const home = document.querySelector('[data-view="today"]');
      if (home) { home.click(); return true; }
    }
    return false;
  };
})();
