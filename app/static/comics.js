(() => {
 const route = location.pathname;
 const common = '/discover/comics';
 const catalog = '/admin/sources/catalog/comics';
 const library = '/library/comics';
 const inFiles = route === '/files/comics';
 const readMatch = /^\/library\/comics\/([1-9][0-9]?)\/read$/.exec(route);
 const inLibrary = route === library || !!readMatch;
 if (!(inFiles || inLibrary || route === catalog || route === common || route.startsWith(common + '/'))) return;
 document.documentElement.dataset.comics = 'true';
 const inCatalog = route === catalog;
 const slug = inLibrary ? '' : route.slice(common.length + 1);
 const api = '/api/comics';
 const content = document.querySelector('#content');
 const esc = s => String(s ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch]);
 const icons = {
  read:'M3 5a10 10 0 0 1 9 2a10 10 0 0 1 9 -2v14a10 10 0 0 0 -9 2a10 10 0 0 0 -9 -2zM12 7v14',
  download:'M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1 -1v-2m-13 -6l5 5l5 -5m-5 5V4'
 };
 const icon = key => '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+icons[key]+'"/></svg>';
 let transferring=new Map(), transferPoll;
 const activeJob=job=>['queued','downloading'].includes(job.status);
 function issueAction(issue){
  const action=issue.saved
   ? '<a class="pub-text-action" href="'+library+'/'+issue.number+'/read" aria-label="'+esc('Read '+issue.title)+'">'+icon('read')+'<span>Read</span></a>'
   : transferring.has(issue.number)?'<a class="pub-text-action" href="/downloads">'+icon('download')+'<span>'+(transferring.get(issue.number)==='queued'?'Queued':'Downloading')+'</span></a>'
   : '<button type="button" class="pub-text-action" data-comic-save="'+issue.number+'" aria-label="'+esc('Download '+issue.title)+'">'+icon('download')+'<span>Download</span></button>';
  return '<div class="pub-action comic-action">'+action+'</div>';
 }
 const plural = (n,w) => n + ' ' + w + (n === 1 ? '' : 's');
 const formatSize = n => n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(1)+' MB':n>=1024?(n/1024).toFixed(0)+' KB':Math.round(n||0)+' B';
 const image = (url,title) => '<div class="comics-art"><img src="'+esc(url)+'" alt="'+esc(title)+' cover" loading="lazy" decoding="async"></div>';
 const tabs = (a,b) => '<nav class="comic-tabs" aria-label="'+(inLibrary?'Library type':inCatalog?'Source catalog type':'Discovery type')+'"><a href="'+a+'">Magazines</a><a href="'+b+'" aria-current="page">Comics</a></nav>';
 const request = async (path, method='GET') => {
  const response = await fetch(path,{method,headers:{'Accept':'application/json'}});
  if(response.redirected){location.assign(response.url);throw new Error('Please sign in again.');}
  const data = await response.json();
  if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'The request did not complete.');
  return data;
 };
 const layoutKey=inLibrary?'mdm-library-view':'rdm-comics-layout';
 let layout=inLibrary?'list':'grid', libraryQuery='';
 try {const savedLayout=localStorage.getItem(layoutKey);if(['grid','list'].includes(savedLayout))layout=savedLayout;} catch{}
 function renderLibraryMatches(){
  const tokens=libraryQuery.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
  const issues=live.issues.filter(issue=>{
   const number=String(issue.number).padStart(3,'0');
   const haystack=[live.title, live.run_year, issue.title, issue.filename,'Issue #'+number,'#'+issue.number].join(' ').toLocaleLowerCase();
   return tokens.every(token=>haystack.includes(token));
  });
  document.querySelector('[data-comic-results]').textContent=plural(issues.length,'issue');
  const list=document.querySelector('[data-comic-library-list]');
  list.classList.toggle('library-grid',layout==='grid');
  list.innerHTML=issues.map(issue=>{
   const href=library+'/'+Number(issue.number)+'/read', number=String(issue.number).padStart(3,'0');
   const summary='#'+number+' · '+plural(issue.pages,'page')+' · CBZ';
   return '<li><a class="library-art" href="'+href+'" tabindex="-1" aria-hidden="true"><span class="library-thumb" aria-hidden="true"><span>'+number+'</span><img src="'+esc(issue.cover)+'" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()"></span></a><div class="library-row-text"><a class="library-title" href="'+href+'">'+esc(issue.title)+'</a><span>'+esc(summary)+'</span></div><a class="library-open" href="'+href+'" aria-label="'+esc('Read '+issue.title)+'">Read <span aria-hidden="true">›</span></a></li>';
  }).join('')||(tokens.length?'<li class="library-empty">No matches in your library.</li>':'<li class="library-empty">No saved comics yet. <a href="'+common+'">Discover comics</a>.</li>');
 }
 document.querySelector('#crumb').textContent=inFiles?'Files':inLibrary?'My Library':inCatalog?'Source Catalog':'Discover';
 document.querySelectorAll('#nav [data-view]').forEach(a=>a.classList.toggle('selected',a.dataset.view===(inFiles?'files':inLibrary?'library':inCatalog?'sources':'discover')));
 let live=null;
 const titleURL = () => common+'/'+live.slug;
 function renderFileView(){
  const title=live.title+' ('+live.run_year+')';
  const icon='<svg class="storage-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 3h14v18H5zM5 10h14M12 3v7m0 0v11"/></svg>';
  const rows=live.issues.map(issue=>'<li><div class="storage-name">'+icon+'<div><a href="'+library+'/'+issue.number+'/read">'+esc(issue.filename)+'</a><small>'+formatSize(issue.size_bytes)+'</small></div></div><div class="storage-actions">'+issueAction(issue)+'</div></li>').join('');
  content.innerHTML='<div class="storage-page"><div class="storage-header"><div><h1>Files</h1><p>'+plural(live.count,'saved comic')+(live.count?' · '+formatSize(live.saved_bytes):'')+'</p></div><a href="'+library+'">My Library ↗</a></div>'+
  '<nav class="comic-tabs files-format-tabs" aria-label="File type"><a href="/files">Magazines</a><a href="/files/comics" aria-current="page">Comics</a></nav>'+
  '<nav class="storage-crumb" aria-label="File folders"><ol><li><span>/comics</span></li>'+(rows?'<li><span aria-current="page">'+esc(title)+'</span></li>':'')+'</ol></nav>'+
  (rows?'<ul class="storage-list">'+rows+'</ul>':'<p class="storage-empty">No comic files saved yet.</p>')+'</div>';
 }
 function render(){
  if(inFiles){renderFileView();return;}
  const controls = '<div class="discover-layout" role="group" aria-label="Comics layout">'+['grid','list'].map(mode=>'<button type="button" data-comic-layout="'+mode+'" aria-pressed="'+(layout===mode)+'">'+(mode==='grid'?'Grid':'List')+'</button>').join('')+'</div>';
  const outer = '<section class="discover-overview comics-page"><div class="discover-head discover-topline"><h1>'+(inCatalog?'Source Catalog':slug?esc(live.title):'Discover comics')+'</h1><a class="discover-manage" href="'+(inCatalog?common:catalog)+'">'+(inCatalog?'Discover comics':'Browse comic sources')+'</a></div>';
  const run = '<span class="comic-kicker">'+live.run_year+' run · '+esc(live.license)+'</span>';
  const source = '<a href="'+esc(live.source)+'">Publisher &amp; credits</a>';
  const listClass = layout==='grid'?'grid comics-grid':'comics-list';
  const entry = '<article class="comic-entry"><a class="comic-entry-cover" href="'+(inCatalog?esc(live.source):titleURL())+'">'+image(live.cover,live.title)+'</a><div>'+run+'<h3><a href="'+(inCatalog?esc(live.source):titleURL())+'">'+esc(live.title)+'</a></h3><p>'+esc(live.description)+'</p><p>'+ (live.added?plural(live.count,'episode')+' · '+live.saved+' saved':'Publisher-hosted full issues')+'</p>'+(inCatalog?(live.added?'<a href="'+titleURL()+'">View series</a> <button type="button" data-comic-scan>Rescan</button>':'<button class="primary" type="button" data-comic-scan>Add source</button>'):'<a href="'+titleURL()+'">Browse issues</a>')+'</div></article>';
  if(inLibrary){
   content.innerHTML='<section class="library-page library-shared">'+RdmLibraryShell.header('comics')+
   '<div class="library-context"><div class="library-stats">'+plural(live.count,'saved comic')+(live.count?' · '+formatSize(live.saved_bytes).replaceAll(' ','\u00a0'):'')+'</div><div class="library-nav-links"><a class="library-file-link" href="'+common+'">Discover comics <span aria-hidden="true">›</span></a></div></div>'+
   '<div class="library-toolbar"><input class="search" id="search" type="search" aria-label="Search saved comics" placeholder="Search comics…" value="'+esc(libraryQuery)+'"></div>'+
   '<div class="library-resultbar"><h2 class="library-result" data-comic-results aria-live="polite"></h2><div class="library-modes" role="group" aria-label="Library layout">'+['list','grid'].map(mode=>'<button type="button" data-comic-layout="'+mode+'" aria-pressed="'+(layout===mode)+'">'+(mode==='list'?'List':'Grid')+'</button>').join('')+'</div></div>'+
   '<ul class="library-list" data-comic-library-list></ul></section>';
   renderLibraryMatches();
   return;
  }
  if(inCatalog) content.innerHTML=outer+tabs('/admin/sources/catalog',catalog)+'<div class="discover-resultbar"><h2>Comic sources</h2>'+controls+'</div><div class="'+listClass+'">'+entry+'</div><p role="status" data-comic-status></p></section>';
  else if(!slug) content.innerHTML=outer+tabs('/discover',common)+'<div class="discover-resultbar"><h2>'+(live.added?'1 series':'0 series')+'</h2>'+controls+'</div><div class="'+listClass+'">'+(live.added?entry:'<p>No comic sources added yet. <a href="'+catalog+'">Browse the Source Catalog</a>.</p>')+'</div></section>';
  else if(slug!==live.slug||!live.added) content.innerHTML='<h1>Comic series not found</h1><p><a href="'+catalog+'">Browse comic sources</a></p>';
  else content.innerHTML=outer+'<a class="pub-back" href="'+common+'">← Discover comics</a><div class="comic-series-description">'+run+'<p>'+esc(live.description)+'</p>'+source+'</div><div class="discover-resultbar"><h2>'+plural(live.count,'episode')+'</h2>'+controls+'</div><p role="status" data-comic-status></p><div class="'+listClass+'">'+live.issues.map(issue=>{
    return '<article class="comic-entry">'+image(issue.cover,issue.title)+'<div><span class="comic-kicker">Issue #'+String(issue.number).padStart(3,'0')+' · CBZ</span><h3>'+esc(issue.title)+'</h3><p>'+issue.pages+' pages incl. cover'+'</p>'+issueAction(issue)+'</div></article>';
  }).join('')+'</div></section>';
 }
 content.addEventListener('input',event=>{
  if(inLibrary&&!readMatch&&event.target.id==='search'){libraryQuery=event.target.value;renderLibraryMatches();}
 });
 let busy=false;
 content.addEventListener('click',async event=>{
  const view=event.target.closest('[data-comic-layout]');
  if(view&&!busy){layout=view.dataset.comicLayout;try{localStorage.setItem(layoutKey,layout);}catch{} render();content.querySelector('[data-comic-layout="'+layout+'"]')?.focus();return;}
  const button=event.target.closest('[data-comic-scan],[data-comic-save]');
  if(!button||busy)return;
  busy=true;
  const msg=content.querySelector('[data-comic-status]');
  const number=button.dataset.comicSave;
  button.disabled=true;
  msg.textContent=number?'Saving issue #'+number+' to the server…':'Scanning the publisher’s archive…';
  try{
   const result=await request(api+(number?'/issues/'+number+'/save':'/scan'),'POST');
   if(number&&!result.saved){
    transferring.set(Number(number),'queued');
    button.closest('.comic-action').outerHTML=issueAction(live.issues.find(issue=>issue.number===Number(number)));
    msg.replaceChildren(document.createTextNode('Comic queued. '));
    const link=document.createElement('a');link.href='/downloads';link.textContent='View Downloads';msg.append(link);
    updateBadges(); scheduleTransfers();
   }else{
    live=await request(api);render();updateBadges();
    content.querySelector('[data-comic-status]').textContent=number?'Issue already saved.':plural(live.count,'episode')+' found. No files were downloaded.';
   }
  }catch(error){msg.textContent=error.message;button.disabled=false;}
  finally{busy=false;}
 });
 function scheduleTransfers(delay=1000){
  clearTimeout(transferPoll);
  if(!readMatch)transferPoll=setTimeout(syncTransfers,delay);
 }
 async function syncTransfers(){
  try{
   const jobs=await request(api+'/transfers');
   const next=new Map(jobs.filter(activeJob).map(job=>[job.number,job.status]));
   if(!busy&&live&&JSON.stringify([...next])!==JSON.stringify([...transferring])){
    const completed=[...transferring.keys()].some(number=>!next.has(number));
    transferring=next;
    if(completed)live=await request((inLibrary||inFiles)?api+'/library':api);
    const focused=document.activeElement;
    const label=focused?.getAttribute('aria-label');
    if(!inLibrary||completed)render();
    if(label){[...content.querySelectorAll('[aria-label]')].find(el=>el.getAttribute('aria-label')===label)?.focus({preventScroll:true});}
    updateBadges();
   }
  }catch{} finally{scheduleTransfers(transferring.size?1400:5500);}
 }
 async function openReader(){
  const number=Number(readMatch[1]);
  const endpoint=api+'/issues/'+number;
  const back='<a class="pub-back" href="'+library+'">← My Library</a>';
  const comic=await request(endpoint+'/reader').catch(error=>{
   content.innerHTML=back+'<p role="alert">'+esc(error.message)+'</p>';
   return null;
  });
  if(!comic)return;
  document.title=comic.title+' · RDM';
  content.innerHTML='<section class="comic-reader">'+back+'<h1>'+esc(comic.title)+'</h1><p>'+esc(comic.series)+' · Issue #'+String(comic.number).padStart(3,'0')+'</p><div class="comic-reader-controls"><button type="button" data-page-prev>← Previous</button><label>Page <select aria-label="Page">'+Array.from({length:comic.pages},(_,n)=>'<option value="'+(n+1)+'">'+(n+1)+' of '+comic.pages+'</option>').join('')+'</select></label><button type="button" data-page-next>Next →</button></div><p class="comic-reader-error" role="status" hidden></p><div class="comic-reader-stage"><img decoding="async" alt=""></div></section>';
  const prev=content.querySelector('[data-page-prev]'),next=content.querySelector('[data-page-next]'), select=content.querySelector('select'), pageImage=content.querySelector('img'), error=content.querySelector('.comic-reader-error');
  let page=1;
  function go(value){
   if(!Number.isInteger(value)||value<1||value>comic.pages)return;
   page=value;select.value=String(page);prev.disabled=page===1;next.disabled=page===comic.pages;
   pageImage.alt='Page '+page+' of '+comic.title;error.hidden=true;
   pageImage.src=endpoint+'/pages/'+page;
  }
  pageImage.onerror=()=>{error.textContent='This page couldn’t load.';error.hidden=false;};
  prev.onclick=()=>go(page-1); next.onclick=()=>go(page+1);
  select.onchange=()=>go(Number(select.value));
  document.addEventListener('keydown',event=>{
   if(event.altKey||event.metaKey||event.ctrlKey||event.shiftKey||event.target.closest('input,textarea,select,[contenteditable]'))return;
   if(event.key==='ArrowLeft'||event.key==='ArrowRight'){event.preventDefault();go(page+(event.key==='ArrowRight'?1:-1));}
  });
  go(1);
 }
 content.textContent='Loading comics…';
 if(readMatch)openReader();
 else request((inLibrary||inFiles)?api+'/library':api).then(body=>{live=body;render();}).catch(err=>{content.textContent=err.message;});
 function updateBadges(){request('/api/activity').then(state=>{
  document.querySelector('#libCount').textContent=Number(state.library_count||0)+Number(state.comic_library_count||0);
  document.querySelector('#jobCount').textContent=state.active_jobs.length+transferring.size;
  document.querySelector('#sideFolder').textContent='/comics';
 }).catch(()=>{});}
 updateBadges();
 scheduleTransfers(0);
})();
