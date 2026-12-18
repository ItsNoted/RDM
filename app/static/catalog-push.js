(() => {
  'use strict';
  const route = '/api/catalog-push';
  const worker = '/rdm-push-sw.js';
  const storageKey = 'rdm-push-device-id';

  async function api(path = '', body) {
    const options = body === undefined ? {cache:'no-store'} : {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body),
    };
    const response = await fetch(route + path, options);
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.detail || 'Could not update browser notifications.');
    }
    return response.json();
  }
  function decode(key) {
    return Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/') +
      '='.repeat((4 - key.length % 4) % 4)), c => c.charCodeAt(0));
  }
  function store(id) {
    try {
      if (id) localStorage.setItem(storageKey, id);
      else localStorage.removeItem(storageKey);
    } catch {}
  }
  function savedId() {
    try { return localStorage.getItem(storageKey); } catch { return null; }
  }
  async function idFor(endpoint) {
    const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint));
    return [...new Uint8Array(bytes)].map(b => b.toString(16).padStart(2, '0')).join('');
  }
  const section = () => '<section class="settings-section" aria-labelledby="catalog-push-title">' +
    '<h2 id="catalog-push-title">Catalog notifications</h2>' +
    '<p>Get a push on this device when new sources join the Catalog. Off until you turn it on.</p>' +
    '<p>Use RDM over HTTPS. On iPhone or iPad, add RDM to your Home Screen in Safari, then open it from there.</p>' +
    '<p>Your browser’s push provider delivers the encrypted count. No reading or download activity is sent.</p>' +
    '<p id="rdm-push-state" role="status"></p>' +
    '<button id="rdm-push-enable" type="button" disabled>Enable on this device</button> ' +
    '<button id="rdm-push-disable" type="button" hidden>Turn off on this device</button></section>';

  async function mount(root) {
    const status = root.querySelector('#rdm-push-state');
    const enable = root.querySelector('#rdm-push-enable');
    const disable = root.querySelector('#rdm-push-disable');
    const set = text => { status.textContent = text; };
    if (!window.isSecureContext || location.protocol !== 'https:') {
      set('Push needs an HTTPS connection. The in-app bell still works.');
      return;
    }
    if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
      set('Push is unavailable in this browser or tab.');
      return;
    }
    let registration, key, current, id = savedId();
    function buttons(enabled) {
      enable.disabled = enabled || Notification.permission === 'denied';
      disable.hidden = !enabled;
      disable.disabled = !enabled;
      set(enabled ? 'On for this device.' : Notification.permission === 'denied' ?
        'Notifications are blocked in browser settings.' : 'Off for this device.');
    }
    try {
      set('Checking this device…');
      await navigator.serviceWorker.register(worker, {scope:'/'});
      // ready can remain pending if browser policy denies activation. In that
      // case the buttons stay disabled rather than requesting permission early.
      registration = await navigator.serviceWorker.ready;
      current = await registration.pushManager.getSubscription();
      if (current) id = await idFor(current.endpoint);
      const [configuration, device] = await Promise.all([
        api(), id ? api('/status', {id}) : Promise.resolve({enabled:false}),
      ]);
      key = decode(configuration.public_key);
      if (device.enabled) store(id);
      buttons(device.enabled);
    } catch {
      set('Catalog push is unavailable. The in-app bell still works.');
      return;
    }
    enable.addEventListener('click', async () => {
      enable.disabled = true;
      set('Waiting for browser permission…');
      let created = false;
      try {
        // Subscribe directly from the button click, as required by Safari.
        if (!current) {
          current = await registration.pushManager.subscribe({userVisibleOnly:true, applicationServerKey:key});
          created = true;
        }
        const result = await api('/enable', current.toJSON());
        id = result.id;
        store(id);
        buttons(true);
      } catch (error) {
        if (created && current) {
          await current.unsubscribe().catch(() => {});
          current = null;
        }
        buttons(false);
        if (Notification.permission !== 'denied')
          set(error instanceof Error ? error.message : 'Could not enable notifications.');
      }
    });
    disable.addEventListener('click', async () => {
      disable.disabled = true;
      try {
        await api('/disable', {id});
        store(null);
        id = null;
        if (current) await current.unsubscribe().catch(() => {});
        current = null;
        buttons(false);
      } catch {
        disable.disabled = false;
        set('Could not turn off notifications. Try again.');
      }
    });
  }
  window.RdmCatalogPush = {section, mount};
})();
