/* Keep the shared header badges fresh even when a page's own refresh is
 * delayed, or when a specialized page does not poll magazine transfers. */
(() => {
 const jobs = document.getElementById('jobCount');
 const library = document.getElementById('libCount');
 if (!jobs) return;
 let timer, busy = false, authorized = true;
 const active = j => ['queued','downloading','processing','paused'].includes(j.status);
 const read = async (path, signal) => {
  const response = await fetch(path, {cache:'no-store',signal,headers:{Accept:'application/json'}});
  if (response.status === 401 || response.status === 403) authorized = false;
  if (!response.ok || response.redirected) throw Error('Unavailable');
  return response.json();
 };
 const schedule = () => {
  clearTimeout(timer);
  if (!document.hidden && authorized) timer=setTimeout(refresh, Number(jobs.textContent)>0 ? 5000 : 12000);
 };
 async function refresh() {
  clearTimeout(timer);
  if (document.hidden || busy || !authorized) return;
  // The normal workspace poll already returns authoritative counts.
  // Only use the fallback when that poll has not updated them recently.
  if (Date.now()-(window.__rdmBadgeUpdated||0)<6500) { schedule(); return; }
  busy=true;
  const started=Date.now(), controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),10000);
  try {
   const state=await read('/api/activity?compact_jobs=true',controller.signal);
   if (!Array.isArray(state.active_jobs)) throw Error('Invalid response');
   if ((window.__rdmBadgeUpdated||0)>started) return; // A newer page poll won.
   jobs.textContent=String(state.active_jobs.length);
   if (library) library.textContent=String(Number(state.library_count||0));
   window.__rdmBadgeUpdated=Date.now();
  } catch {} finally {clearTimeout(timeout);busy=false;schedule();}
 }
 document.addEventListener('visibilitychange',()=>{if(document.hidden)clearTimeout(timer);else refresh();});
 if (location.pathname==='/insights'||location.pathname==='/about'||document.documentElement.dataset.comics==='true') refresh();
 else timer=setTimeout(refresh,6500);
})();
/* Shared sidebar repository link. Keep the legacy path value hidden for
 * older workspace scripts that still update #sideFolder. */
(() => {
 const footer = document.querySelector('body > aside > .sidebottom');
 const nav = document.getElementById('nav');
 if (!footer || !nav || footer.querySelector('.rdm-github-link')) return;
 const oldValue = document.getElementById('sideFolder');
 const link = document.createElement('a');
 link.className = 'rdm-github-link';
 link.href = 'https://github.com/ItsNoted/RDM';
 link.target = '_blank';
 link.rel = 'noopener noreferrer';
 link.setAttribute('aria-label', 'RDM on GitHub (opens in a new tab)');
 link.innerHTML = '<svg aria-hidden="true" viewBox="0 0 16 16" width="18" height="18" fill="currentColor"><path d="M8 0C3.58 0 0 3.58 0 8a8 8 0 0 0 5.47 7.59c.4.07.55-.17.55-.38v-1.49c-2.22.48-2.69-1.07-2.69-1.07-.36-.92-.89-1.17-.89-1.17-.73-.5.06-.49.06-.49.81.06 1.23.83 1.23.83.71 1.23 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.77-.2-3.64-.89-3.64-3.95 0-.87.31-1.58.82-2.14-.08-.2-.36-1.01.08-2.1 0 0 .67-.21 2.2.82A7.65 7.65 0 0 1 8 3.77c.68 0 1.36.09 2 .27 1.53-1.03 2.2-.82 2.2-.82.44 1.09.16 1.9.08 2.1.51.56.82 1.27.82 2.14 0 3.07-1.87 3.75-3.65 3.95.29.25.54.74.54 1.49v2.31c0 .21.15.46.55.38A8 8 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg><span>GitHub</span>';
 link.style.cssText = 'display:inline-flex;align-items:center;gap:9px;color:var(--muted);font-size:13px;font-weight:500;text-decoration:none;padding:4px 2px;';
 const retained = document.createElement('span');
 retained.id = 'sideFolder';
 retained.hidden = true;
 retained.style.display = 'none';
 retained.textContent = oldValue?.textContent || '';
 footer.replaceChildren(link, retained);
 const mobileLink = link.cloneNode(true);
 mobileLink.className = 'rdm-github-mobile';
 mobileLink.removeAttribute('style');
 nav.append(mobileLink);
 const mobile = matchMedia('(max-width: 720px)');
 const sync = () => { mobileLink.style.display = mobile.matches ? '' : 'none'; };
 sync();
 mobile.addEventListener('change', sync);
})();
/* Keep the shared legacy controls in the classic script's global scope. */
(() => {
 if (location.pathname === '/public-domain') { location.replace('/admin/sources/catalog?status=public-domain'); return; }
 const archivedNav = document.querySelector('#nav [data-view="public-domain"]');
 archivedNav?.remove();
 const searchNav = document.querySelector('#nav [data-view="indexer"] span');
 if(searchNav)searchNav.textContent='Search Archive';
 const about=document.getElementById('aboutContent')?.content;
 const searchAbout=about?.querySelector('a[href="/indexer"]');
 if(searchAbout)searchAbout.textContent='Search Archive';
 const pdAbout=about?.querySelector('a[href="/public-domain"]');
 if(pdAbout){pdAbout.href='/admin/sources/catalog?status=public-domain';const dd=pdAbout.closest('dt')?.nextElementSibling;if(dd)dd.textContent='Use the Public domain only filter in Catalog to browse verified public-domain sources.';}
 if (location.pathname === '/insights') return;
 if (document.documentElement.dataset.comics === 'true') return;
 const script = document.createElement('script');
 script.src = '/static/app.js?v=rdm-mantine-dec28-release-4';
 script.addEventListener('error', () => {
  const content = document.querySelector('#content');
  if (content) content.textContent = 'RDM did not finish loading. Refresh to try again.';
 });
 document.body.append(script);
})();
