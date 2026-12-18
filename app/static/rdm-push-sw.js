/* Push only: never intercept or cache Reading Discovery Manager pages or files. */
'use strict';
const target = '/admin/sources/catalog';
self.addEventListener('push', event => {
  let count;
  try { count = event.data?.json().count; } catch { return; }
  if (!Number.isInteger(count) || count < 1 || count > 10000) return;
  event.waitUntil(self.registration.showNotification('RDM Catalog', {
    body: count + (count === 1 ? ' new source added' : ' new sources added'),
    icon: '/static/rdm-icon-192.png',
  }));
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const href = new URL(target, self.location.origin).href;
    for (const tab of await self.clients.matchAll({type:'window', includeUncontrolled:true})) {
      if (new URL(tab.url).origin !== self.location.origin) continue;
      try {
        const opened = await tab.navigate(href);
        if (opened) return opened.focus();
      } catch {}
    }
    return self.clients.openWindow(href);
  })());
});
