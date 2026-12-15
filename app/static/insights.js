(() => {
 if (location.pathname !== '/insights') return;
 document.documentElement.dataset.comics = 'true';
 document.title = 'Insights · RDM';
 document.querySelector('#crumb').textContent = 'Insights';
 const nav = document.querySelector('#nav');
 nav.querySelectorAll('a').forEach(a => a.classList.remove('selected'));
 const selected = nav.querySelector('[data-view="insights"]');
 selected.classList.add('selected');
 selected.setAttribute('aria-current','page');
 const content = document.querySelector('#content');
 const nf = new Intl.NumberFormat();
 const num = v => nf.format(Number(v) || 0);
 const bytes = b => { let n = Number(b) || 0; for (const unit of ['B','KB','MB','GB','TB']) { if (n < 1024 || unit === 'TB') return new Intl.NumberFormat(undefined,{maximumFractionDigits:1}).format(n)+' '+unit; n /= 1024; } };
 const part = (label, row, path, type) => {
  const ratio = row.issues ? Math.min(100,Math.max(0,100*row.saved/row.issues)) : 0;
  return `<div class="insight-line">
    <div><h3><a href="${path}">${label}</a></h3><p>${num(row.titles)} ${row.titles === 1 ? (type==='series'?'series':'title') : type} · ${num(row.issues)} ${row.issues===1?'issue':'issues'} cataloged</p></div>
    <div class="insight-saved"><span><strong>${num(row.saved)}</strong> of ${num(row.issues)} issues saved</span>
    <progress max="100" value="${ratio}" aria-label="${label} issues saved"></progress></div>
    <div class="insight-bytes"><strong>${bytes(row.bytes)}</strong><span>on disk</span></div>
   </div>`;
 };
 const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
  '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;',
 }[ch]));
 const pct = new Intl.NumberFormat(undefined,{style:'percent',maximumFractionDigits:1});
 const rate = (n,total) => total ? pct.format(n/total) : '—';
 const plural = (n,s,other=s+'s') => num(n)+' '+(n===1?s:other);
 const period = (days, r) => `<article class="reliability-period">
  <h3>Last ${days} days</h3>
  <p class="reliability-rate"><strong>${rate(r.completed,r.decided)}</strong> <span>completion rate</span></p>
  <p class="reliability-denom">${num(r.completed)} completed out of ${plural(r.decided,'resolved download')}</p>
  <dl class="reliability-outcomes"><div><dt>Completed</dt><dd>${num(r.completed)}${r.decided ? ' <span>('+rate(r.completed,r.decided)+')</span>' : ''}</dd></div>
  <div><dt>Failed</dt><dd>${num(r.failed)}${r.decided ? ' <span>('+rate(r.failed,r.decided)+')</span>' : ''}</dd></div>
  <div><dt>Canceled</dt><dd>${num(r.canceled)}</dd></div><div><dt>Interrupted</dt><dd>${num(r.interrupted)}</dd></div></dl>
  <p class="reliability-retries">${r.resolved_retries ? `<strong>${num(r.recovered)} of ${num(r.resolved_retries)}</strong> retried downloads recovered <span>(${rate(r.recovered,r.resolved_retries)})</span>`
    : 'No resolved retries recorded.'}</p>
 </article>`;
 const sources = r => r.breakdown.length ? `<ul class="reliability-sources">${r.breakdown.map(x=>`<li>
   <div class="reliability-source-title"><strong>${escape(x.label)}</strong><small>${escape(x.kind)}</small></div>
   <div class="reliability-source-rate">${x.decided ? '<strong>'+rate(x.completed,x.decided)+'</strong> completed' : 'No resolved downloads'}</div>
   <div class="reliability-source-counts">${num(x.completed)} of ${num(x.decided)} completed · ${num(x.failed)} failed${x.canceled ? ' · '+num(x.canceled)+' canceled' : ''}${x.interrupted ? ' · '+num(x.interrupted)+' interrupted' : ''}</div>
  </li>`).join('')}</ul>` : '<p>No download outcomes recorded for this period.</p>';
 const reliability = r => `<section class="insight-reliability" aria-labelledby="reliability-title">
   <div class="reliability-heading"><h2 id="reliability-title">Download reliability</h2><a href="/downloads">View downloads</a></div>
   <p>Completion rate uses completed and failed downloads only. Queued, active, canceled and interrupted downloads aren’t part of the rate.</p>
   <div class="reliability-periods">${period(7,r['7'])}${period(30,r['30'])}</div>
   <div class="reliability-heading reliability-breakdown-heading"><h3>By source or title</h3>
    <label class="reliability-filter">Period <select id="reliability-period"><option value="30">Last 30 days</option><option value="7">Last 7 days</option></select></label>
   </div>
   <div id="reliability-sources" aria-live="polite">${sources(r['30'])}</div>
   <details class="reliability-notes"><summary>How these numbers are counted</summary>
    <p>These are rolling 7- and 30-day windows by when each job was queued (UTC), using the latest recorded result. They count download jobs, not every attempt. Hiding rows from Downloads doesn’t erase them from these totals.</p>
    <p>Retry recovery counts resolved jobs marked as retried. Re-adding something as a new download isn’t counted as a retry. Older and preexisting comic completions without a recorded download marker are excluded${r['30'].unmarked_comic_completions ? ' ('+num(r['30'].unmarked_comic_completions)+' in the last 30 days)' : ''}.</p>
   </details>
  </section>`;
 const intro = '<div class="insight-head"><p class="eyebrow">YOUR COLLECTION</p><h1>Insights</h1><p>See what’s in your catalog, what you’ve saved, and how much space it uses.</p></div>';
 content.innerHTML = '<div class="insight-page">'+intro+'<p role="status">Loading insights…</p></div>';
 fetch('/api/insights',{headers:{Accept:'application/json'}}).then(r=>{
  if(r.redirected){location.assign(r.url); return null;}
  if(!r.ok)throw Error('Request failed');
  return r.json();
 }).then(data=>{
  if(!data)return;
  const {magazines:m, comics:c, sources:s, source_issues:si}=data;
  const sourceTotal=si.issues+c.issues, sourceSaved=si.saved+c.saved;
  const sourceRatio=sourceTotal ? Math.min(100,100*sourceSaved/sourceTotal) : 0;
  content.innerHTML='<div class="insight-page">'+intro+
   `<div class="insight-hero"><div><div class="insight-total">${num(m.saved+c.saved)}</div><div>Issues saved to your library</div></div><div class="insight-hero-size"><strong>${bytes(m.bytes+c.bytes)}</strong><span>Total library storage</span></div></div>
   <div class="insight-breakdown"><h2>Catalog &amp; library</h2>${part('Magazines',m,'/discover','titles')}${part('Comics',c,'/discover/comics','series')}</div>
   <div class="insight-source"><h2>Added source progress</h2><div class="insight-saved"><span><strong>${num(sourceSaved)}</strong> of ${num(sourceTotal)} source issues downloaded</span><progress max="100" value="${sourceRatio}" aria-label="Issues downloaded from added sources"></progress></div><p>Counts only issues from sources you’ve added, including scanned comic sources.</p></div>
   ${data.download_reliability ? reliability(data.download_reliability) : ''}
   <div class="insight-foot"><div><a href="/admin/sources">Magazine sources</a><p>${num(s.enabled)} enabled out of ${num(s.total)} configured</p></div>
   <div><a href="/public-domain">Public domain</a><p>${num(m.public_domain)} issues, included in magazine totals</p></div></div></div>`;
  const filter = document.getElementById('reliability-period');
  if (filter) filter.addEventListener('change', () => {
   const result = data.download_reliability[filter.value];
   if (result) document.getElementById('reliability-sources').innerHTML = sources(result);
  });
 }).catch(()=>{content.innerHTML='<div class="insight-page">'+intro+'<p role="alert">Insights couldn’t load. <a href="/insights">Try again</a>.</p></div>';});
})();
