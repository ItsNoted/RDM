(() => {
  'use strict';
  const activity = document.getElementById('workspaceActivity');
  if (!activity) return;
  const summary = activity.querySelector('summary');
  const count = document.getElementById('activityCount');
  const status = document.getElementById('activityStatus');
  const rate = document.getElementById('activityRate');
  const setBusy = busy => activity.classList.toggle('has-work', Boolean(busy));
  const rows = document.getElementById('activityRows');
  const allowed = new Set(['/downloads', '/admin/sources', '/admin/sources/comics',
    '/admin/sources/catalog', '/admin/sources/catalog/comics', '/library/import']);
  let timer, rateTimer, controller, authorized = true, lastRows = '';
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
  function render(data, detailed) {
    const {running, waiting} = data.counts;
    const label = [running ? running + ' running' : '', waiting ? waiting + ' waiting' : '']
      .filter(Boolean).join(' · ');
    setBusy(running || waiting);
    setText(count, label);
    summary.setAttribute('aria-label', label ? 'Activity: ' + label : 'Activity');
    if (!detailed || !activity.open) return;
    setRate(data.download_bytes_per_second);
    setText(status, running || waiting ? '' : 'Nothing running or waiting right now.');
    status.hidden = Boolean(running || waiting);
    const key = JSON.stringify([data.running, data.waiting, data.failures, running, waiting]);
    if (key === lastRows || rows.contains(document.activeElement)) return;
    lastRows = key;
    const content = document.createDocumentFragment();
    for (const [title, items, total] of [
      ['Running', data.running, running],
      ['Waiting', data.waiting, waiting],
      ['Recent failures', data.failures, data.failures.length],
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
    const detailed = activity.open;
    const timeout = setTimeout(() => ours.abort('timeout'), 8000);
    try {
      const response = await fetch('/api/workspace-activity' + (detailed ? '?details=true' : ''), {
        cache: 'no-store', signal: ours.signal,
      });
      if (response.status === 401 || response.status === 403) {
        authorized = false;
        setBusy(false);
        setText(count, '');
        setRate(0);
        summary.setAttribute('aria-label', 'Activity');
        if (activity.open) {status.hidden = false; setText(status, "Sign in again to see activity.");}
        return;
      }
      if (!response.ok) throw new Error('Activity unavailable');
      const data = await response.json();
      if (controller === ours && !ours.signal.aborted) render(data, detailed);
    } catch {
      if (controller === ours && (!ours.signal.aborted || ours.signal.reason === 'timeout') && activity.open) {
        setRate(0);
        status.hidden = false;
        setText(status, 'Could not refresh activity.');
      }
    } finally {
      clearTimeout(timeout);
      if (controller === ours && !document.hidden && authorized) {
        timer = setTimeout(refresh, activity.open ? 2500 : (count.textContent ? 3000 : 4000));
      }
    }
  }
  activity.addEventListener('toggle', refresh);
  document.addEventListener('visibilitychange', refresh);
  document.addEventListener('click', event => {
    if (activity.open && !activity.contains(event.target)) {
      activity.open = false;
      if (activity.contains(document.activeElement)) summary.focus();
    }
  });
  document.addEventListener('keydown', event => {
    if (activity.open && event.key === 'Escape' && activity.contains(document.activeElement)) {
      event.preventDefault();
      activity.open = false;
      summary.focus();
    }
  });
  // Counts are lightweight; get them even when the details are closed.
  refresh();
})();
