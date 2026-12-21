(() => {
  'use strict';
  const activity = document.getElementById('workspaceActivity');
  if (!activity) return;
  const controls = activity.closest('.workspace-controls');
  const header = controls?.parentElement;
  const brand = document.querySelector('body > aside > .brand');
  const aside = brand?.parentElement;
  const nav = aside?.querySelector('#nav');
  if (header && brand && nav && typeof HTMLDialogElement !== 'undefined' && typeof HTMLDialogElement.prototype.showModal === 'function') {
    const mobile = window.matchMedia('(max-width: 720px)');
    const icon = '<svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h16"/></svg>';
    const menu = document.createElement('button');
    menu.type = 'button';
    menu.className = 'mobile-nav-trigger';
    menu.setAttribute('aria-label','Open navigation');
    menu.setAttribute('aria-controls','mobileNavDrawer');
    menu.setAttribute('aria-expanded','false');
    menu.innerHTML = icon;
    const drawer = document.createElement('dialog');
    drawer.id = 'mobileNavDrawer';
    drawer.className = 'mobile-nav-drawer';
    drawer.setAttribute('aria-labelledby','mobileNavHeading');
    drawer.innerHTML = '<div class="mobile-nav-head"><h2 id="mobileNavHeading">Navigation</h2><button type="button" aria-label="Close navigation"><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div>';
    const close = drawer.querySelector('button');
    const navHome = document.createComment('desktop navigation position');
    nav.before(navHome);
    menu.addEventListener('click', () => {
      for (const details of controls.querySelectorAll('details[open]')) details.open = false;
      drawer.showModal();
      menu.setAttribute('aria-expanded','true');
      close.focus();
    });
    close.addEventListener('click', () => drawer.close());
    drawer.addEventListener('click', event => { if (event.target === drawer) drawer.close(); });
    drawer.addEventListener('close', () => {
      menu.setAttribute('aria-expanded','false');
      if (mobile.matches) menu.focus({preventScroll:true});
    });
    nav.addEventListener('click', event => {
      if (drawer.open && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey && event.target.closest('a[href]')) drawer.close();
    });
    const place = () => {
      const focused = controls.contains(document.activeElement) || nav.contains(document.activeElement) ? document.activeElement : null;
      if (mobile.matches && controls.parentElement !== brand) {
        brand.prepend(menu);
        brand.append(controls);
        document.body.append(drawer);
        drawer.append(nav);
        document.body.classList.add('mobile-nav-ready');
        if (focused && nav.contains(focused)) menu.focus({preventScroll:true});
        else if (focused) focused.focus({preventScroll:true});
      } else if (!mobile.matches && controls.parentElement !== header) {
        if (drawer.open) drawer.close();
        navHome.after(nav);
        header.append(controls);
        menu.remove();
        drawer.remove();
        document.body.classList.remove('mobile-nav-ready');
        if (focused) focused.focus({preventScroll:true});
      }
    };
    place();
    mobile.addEventListener('change', place);
  }
  const summary = activity.querySelector('summary');
  const count = document.getElementById('activityCount');
  const status = document.getElementById('activityStatus');
  const rate = document.getElementById('activityRate');
  const alerts = document.getElementById('workspaceAlerts');
  const bell = alerts.querySelector('summary');
  const alertCount = document.getElementById('alertCount');
  const alertStatus = document.getElementById('alertStatus');
  const alertRows = document.getElementById('alertRows');
  const clearAlerts = document.getElementById('clearAlerts');
  const catalogAlerts = document.getElementById('catalogAlerts');
  const catalogAlertText = document.getElementById('catalogAlertText');
  const viewCatalogAlert = document.getElementById('viewCatalogAlert');
  const catalogKey = 'rdm-catalog-notices-v2';
  const legacyCatalogKey = 'rdm-catalog-notices-v1';
  let errorCount = 0, catalog = null;
  const validId = id => typeof id === 'string' && /^[a-f0-9]{24}$/.test(id);
  function readCatalog() {
    try {
      const saved = JSON.parse(localStorage.getItem(catalogKey));
      if (Array.isArray(saved?.known) && Array.isArray(saved?.pending) &&
          saved.known.every(validId) && saved.pending.every(validId)) return saved;
    } catch {}
    return catalog;
  }
  function saveCatalog(next) {
    catalog = next;
    try { localStorage.setItem(catalogKey, JSON.stringify(next)); } catch {}
  }
  function observeCatalog(ids, recent) {
    if (!Array.isArray(ids) || !ids.every(validId)) return;
    catalog = readCatalog();
    const current = new Set(ids);
    if (!catalog) {
      let legacy = null;
      try { legacy = JSON.parse(localStorage.getItem(legacyCatalogKey)); } catch {}
      const oldKnown = new Set(Array.isArray(legacy?.known) ? legacy.known.filter(validId) : []);
      const pending = new Set(Array.isArray(legacy?.pending)
        ? legacy.pending.filter(id => validId(id) && current.has(id)) : []);
      if (Array.isArray(recent)) {
        for (const id of recent) if (validId(id) && current.has(id) && !oldKnown.has(id)) pending.add(id);
      }
      saveCatalog({known:[...current], pending:[...pending]});
      return;
    }
    const known = new Set(catalog.known);
    const pending = [...catalog.pending];
    for (const id of current) if (!known.has(id)) {known.add(id); pending.push(id);}
    if (known.size !== catalog.known.length || pending.length !== catalog.pending.length) {
      saveCatalog({known:[...known], pending});
    }
  }
  function renderBell() {
    const unseen = authorized ? (catalog?.pending.length || 0) : 0;
    const badge = errorCount || unseen;
    alertCount.hidden = !badge;
    setText(alertCount, badge > 99 ? '99+' : (badge || ''));
    alerts.classList.toggle('has-errors', errorCount > 0);
    alerts.classList.toggle('has-catalog-updates', !errorCount && unseen > 0);
    const errors = errorCount ? errorCount + (errorCount === 1 ? ' error' : ' errors') : '';
    const updates = unseen ? unseen + (unseen === 1 ? ' new catalog source' : ' new catalog sources') : '';
    bell.setAttribute('aria-label', [errors,updates].filter(Boolean).join(', ') || 'Notifications');
    catalogAlerts.hidden = !unseen;
    setText(catalogAlertText, unseen === 1 ? '1 new source added' : unseen + ' new sources added');
  }
  viewCatalogAlert.addEventListener('click', () => {
    catalog = readCatalog();
    if (catalog?.pending.length) saveCatalog({known:catalog.known, pending:[]});
    renderBell();
    alerts.open = false;
  });
  window.addEventListener('storage', event => {
    if (event.key === catalogKey || event.key === null) {
      catalog = readCatalog();
      renderBell();
    }
  });
  const setBusy = busy => activity.classList.toggle('has-work', Boolean(busy));
  const rows = document.getElementById('activityRows');
  const allowed = new Set(['/downloads', '/admin/sources', '/admin/sources/comics',
    '/admin/sources/catalog', '/admin/sources/catalog/comics', '/library/import']);
  let timer, rateTimer, controller, authorized = true, lastRows = '', lastAlerts = '', clearing = false;
  const setText = (node, text) => { if (node.textContent !== text) node.textContent = text; };
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text) el.textContent = text;
    return el;
  };
  const byteLabel = number => number >= 1048576 ? (number / 1048576).toFixed(1) + ' MB'
    : number >= 1024 ? Math.floor(number / 1024) + ' KB' : number + ' B';
  function setRate(number) {
    clearTimeout(rateTimer);
    const text = Number.isFinite(number) && number > 0 ? byteLabel(number) + '/s' : '';
    setText(rate, text);
    rate.hidden = !text;
    if (text) rateTimer = setTimeout(() => setRate(0), 3500);
  }
  function renderAlerts(data) {
    if (!data) return;
    const {count, rows: items} = data;
    errorCount = count;
    renderBell();
    if (!alerts.open || !items) return;
    clearAlerts.hidden = !count;
    clearAlerts.disabled = clearing;
    alertStatus.hidden = Boolean(count);
    setText(alertStatus, count ? '' : 'No new errors.');
    const key = JSON.stringify([count, items]);
    if (key === lastAlerts || alertRows.contains(document.activeElement)) return;
    lastAlerts = key;
    const list = node('ul');
    for (const item of items) {
      const li = node('li');
      const title = node(allowed.has(item.href) ? 'a' : 'strong', item.title);
      if (title.tagName === 'A') title.href = item.href;
      const date = new Date(item.at * 1000);
      const kind = item.kind + (Number.isFinite(date.valueOf()) ? ' · ' + date.toLocaleTimeString([], {hour:'numeric', minute:'2-digit'}) : '');
      li.append(node('div', kind, 'activity-kind'), title, node('div', item.detail, 'activity-detail'));
      list.append(li);
    }
    alertRows.replaceChildren(list);
    if (count > items.length) alertRows.append(node('p', '+' + (count - items.length) + ' more', 'activity-more'));
  }
  function render(data) {
    observeCatalog(data.catalog_source_ids, data.catalog_recent_ids);
    renderAlerts(data.alerts);
    const {running, waiting} = data.counts;
    const label = [running ? running + ' running' : '', waiting ? waiting + ' waiting' : '']
      .filter(Boolean).join(' · ');
    setBusy(running || waiting);
    setText(count, label);
    summary.setAttribute('aria-label', label ? 'Activity: ' + label : 'Activity');
    if (!activity.open || !data.running) return;
    setRate(data.download_bytes_per_second);
    setText(status, running || waiting ? '' : 'Nothing running or waiting right now.');
    status.hidden = Boolean(running || waiting);
    const key = JSON.stringify([data.running, data.waiting, running, waiting]);
    if (key === lastRows || rows.contains(document.activeElement)) return;
    lastRows = key;
    const content = document.createDocumentFragment();
    for (const [title, items, total] of [
      ['Running', data.running, running],
      ['Waiting', data.waiting, waiting],
    ]) {
      if (!items.length) continue;
      content.append(node('h3', title));
      const list = node('ul');
      for (const item of items) {
        const li = node('li');
        const titleEl = node(allowed.has(item.href) ? 'a' : 'strong', item.title);
        if (titleEl.tagName === 'A') titleEl.href = item.href;
        li.append(node('div', item.kind + (item.retry ? ' · Retry' : ''),'activity-kind'), titleEl,
          node('div', item.detail,'activity-detail'));
        if (title === 'Running' && item.total > 0) {
          const progress = node('progress');
          progress.max = item.total;
          progress.value = item.done;
          progress.setAttribute('aria-label', item.title + ' progress');
          const value = item.unit === 'bytes' ? byteLabel(item.done) + ' / ' + byteLabel(item.total)
            : item.done + ' / ' + item.total + ' ' + item.unit;
          const line = node('div', '', 'activity-progress');
          line.append(progress, node('span', value));
          li.append(line);
        }
        list.append(li);
      }
      content.append(list);
      if (total > items.length) content.append(node('p', '+' + (total - items.length) + ' more', 'activity-more'));
    }
    rows.replaceChildren(content);
  }

  async function refresh() {
    clearTimeout(timer);
    controller?.abort();
    if (!activity.open || document.hidden || !authorized) setRate(0);
    if (document.hidden || !authorized) return;
    const ours = new AbortController();
    controller = ours;
    const params = new URLSearchParams({alerts:'true'});
    if (activity.open) params.set('details','true');
    if (alerts.open) params.set('alert_details','true');
    const timeout = setTimeout(() => ours.abort('timeout'), 8000);
    try {
      const response = await fetch('/api/workspace-activity?' + params, {
        cache: 'no-store', signal: ours.signal,
      });
      if (response.status === 401 || response.status === 403) {
        authorized = false;
        setBusy(false);
        setText(count, '');
        setRate(0);
        renderAlerts({count:0, rows:[]});
        if (alerts.open) {alertStatus.hidden = false; setText(alertStatus, 'Sign in again to see errors.');}
        summary.setAttribute('aria-label', 'Activity');
        if (activity.open) {status.hidden = false; setText(status, "Sign in again to see activity.");}
        return;
      }
      if (!response.ok) throw new Error('Activity unavailable');
      const data = await response.json();
      if (controller === ours && !ours.signal.aborted) render(data);
    } catch {
      if (controller === ours && (!ours.signal.aborted || ours.signal.reason === 'timeout')) {
        if (activity.open) {setRate(0); status.hidden = false; setText(status, 'Could not refresh activity.');}
        if (alerts.open) {alertStatus.hidden = false; setText(alertStatus, 'Could not refresh errors.');}
      }
    } finally {
      clearTimeout(timeout);
      if (controller === ours && !document.hidden && authorized) {
        timer = setTimeout(refresh, activity.open || alerts.open ? 2500 : (count.textContent ? 3000 : 4000));
      }
    }
  }
  for (const [menu, other, trigger] of [[activity, alerts, summary], [alerts, activity, bell]]) {
    menu.addEventListener('toggle', () => {
      if (menu.open && other.open) other.open = false;
      if (menu===activity && activity.open) activity.querySelector('.activity-panel')?.scrollTo(0, 0);
      refresh();
    });
    document.addEventListener('click', event => {
      if (menu.open && !menu.contains(event.target)) {
        const focused = menu.contains(document.activeElement);
        menu.open = false;
        if (focused && !other.contains(event.target)) trigger.focus();
      }
    });
    document.addEventListener('keydown', event => {
      if (menu.open && event.key === 'Escape' && menu.contains(document.activeElement)) {
        event.preventDefault(); menu.open = false; trigger.focus();
      }
    });
  }
  clearAlerts.addEventListener('click', async () => {
    if (clearing) return;
    clearing = true;
    clearAlerts.disabled = true;
    try {
      const response = await fetch('/api/workspace-activity/errors/clear', {method:'POST'});
      if (!response.ok) throw new Error('Could not clear');
      if (alerts.open) bell.focus();
      renderAlerts({count:0, rows:[]});
      refresh();
    } catch {
      alertStatus.hidden = false;
      setText(alertStatus, 'Could not clear errors. Try again.');
    } finally {
      clearing = false;
      clearAlerts.disabled = false;
    }
  });
  document.addEventListener('visibilitychange', refresh);
  refresh();
})();

/* RDM sidebar imprint: book mark and full name, independent of navigation controls. */
(() => {
  'use strict';
  const brand = document.querySelector('body > aside > .brand');
  const oldMark = brand?.querySelector(':scope > .mark');
  const oldWordmark = oldMark?.nextElementSibling;
  if (!oldWordmark?.querySelector('small')) return;
  const imprint = document.createElement('div');
  imprint.className = 'rdm-side-imprint';
  imprint.innerHTML = '<span class="rdm-side-lockup"><svg class="rdm-side-book" aria-hidden="true" viewBox="0 0 44 34" width="44" height="34" fill="currentColor"><path d="M2 11c7 0 13 3 18 8v13c-5-4-11-6-18-7zM42 11c-7 0-13 3-18 8v13c5-4 11-6 18-7z"/><path fill="#b1eedb" d="M9 3c6 2 10 6 12 13-4-4-8-6-12-7zm26 0c-6 2-10 6-12 13 4-4 8-6 12-7z"/></svg><span class="rdm-side-name">RDM</span></span><span class="rdm-side-fullname">READING DISCOVERY MANAGER</span>';
  oldMark.replaceWith(imprint);
  oldWordmark.remove();
})();
