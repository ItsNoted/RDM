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
   <div class="insight-foot"><div><a href="/admin/sources">Magazine sources</a><p>${num(s.enabled)} enabled out of ${num(s.total)} configured</p></div>
   <div><a href="/public-domain">Public domain</a><p>${num(m.public_domain)} issues, included in magazine totals</p></div></div></div>`;
 }).catch(()=>{content.innerHTML='<div class="insight-page">'+intro+'<p role="alert">Insights couldn’t load. <a href="/insights">Try again</a>.</p></div>';});
})();
