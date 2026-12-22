// Extend shared navigation without overwriting the existing magazine/comic layouts.
(()=>{if(window.__rdmBookNav)return;window.__rdmBookNav=true;
 if(window.RdmDiscover?.overview){const old=RdmDiscover.overview;RdmDiscover.overview=(...a)=>old(...a).replace('>Comics</a></nav>','>Comics</a><a href="/discover/books">Books</a></nav>');}
 if(window.RdmLibraryShell?.header){const old=RdmLibraryShell.header;RdmLibraryShell.header=(active,section,...rest)=>{const html=old(active,section,...rest);return section==='sources'?html:html.replace('</nav>','<a href="/library/books"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" aria-hidden="true"><path d="M5 4h4l3 2 3-2h4v15h-4l-3 2-3-2H5zM12 6v15"/></svg><span>Books</span></a></nav>');};}
})();
(() => {
 const route = location.pathname;
 const common = '/discover/comics';
 const catalog = '/admin/sources/catalog/comics';
 const library = '/library/comics';
 const inSources = route === '/admin/sources/comics';
 const inFiles = route === '/files/comics';
 const readMatch = /^\/library\/comics\/([1-9][0-9]{0,5})\/read$/.exec(route);
 const seriesMatch = /^\/library\/comics\/series\/([a-z0-9-]+)$/.exec(route);
 const inLibrary = route === library || !!readMatch || !!seriesMatch;
 const seriesSlug = seriesMatch?.[1];
 const seriesURL = slug => library+'/series/'+encodeURIComponent(slug);
 const libraryBack = (href,label) => '<a class="pub-back" href="'+href+'">← '+esc(label)+'</a>';
 if (!(inFiles || inLibrary || inSources || route === catalog || route === common || route.startsWith(common + '/'))) return;
 document.documentElement.dataset.comics = 'true';
 const inCatalog = route === catalog;
 const discoveryOverview=route===common;
 const slug = inLibrary ? '' : route.slice(common.length + 1);
 const api = '/api/comics';
 const content = document.querySelector('#content');
 const esc = s => String(s ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch]);
 const icons = {
  read:'M3 5a10 10 0 0 1 9 2a10 10 0 0 1 9 -2v14a10 10 0 0 0 -9 2a10 10 0 0 0 -9 -2zM12 7v14',
  download:'M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1 -1v-2m-13 -6l5 5l5 -5m-5 5V4'
 };
 const icon = key => '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+icons[key]+'"/></svg>';
 let transferring=new Map(), transferPoll, bulkNotice='', bulkLink=false;
 const activeJob=job=>['queued','downloading','paused'].includes(job.status);
 function issueAction(issue){
  const action=issue.saved
   ? '<a class="pub-text-action" href="'+library+'/'+issue.number+'/read" aria-label="'+esc('Read '+issue.title)+'">'+icon('read')+'<span>Read</span></a>'
   : transferring.has(issue.number)?'<a class="pub-text-action" href="/downloads">'+icon('download')+'<span>'+(transferring.get(issue.number)==='queued'?'Queued':'Downloading')+'</span></a>'
   : '<button type="button" class="pub-text-action" data-comic-save="'+issue.number+'" aria-label="'+esc('Download '+issue.title)+'">'+icon('download')+'<span>Download</span></button>';
  return '<div class="pub-action comic-action">'+action+'</div>';
 }
 const plural = (n,w) => n + ' ' + w + (n === 1 ? '' : 's');
 const formatSize = n => n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(1)+' MB':n>=1024?(n/1024).toFixed(0)+' KB':Math.round(n||0)+' B';
 const comicCoverInitials = title => {
  const label = String(title||'').split(/:\s*/,2).pop();
  const words=label.match(/[\p{L}\p{N}]+/gu)||[];
  return (words.length>1?words.slice(0,2).map(w=>Array.from(w)[0]).join(''):Array.from(words[0]||'R').slice(0,2).join('')).toUpperCase();
 };
 const comicDefaultCover = (title,key,hidden) => {
  const tone=Array.from(key||title||'').reduce((n,c)=>(Math.imul(n,31)+c.codePointAt(0))>>>0,0)%4;
  return '<div class="magazine-catalog-cover-fallback tone-'+tone+'" aria-hidden="true" title="Catalog artwork, not an issue cover"'+(hidden?' hidden':'')+'><span>'+esc(comicCoverInitials(title))+'</span></div>';
 };
 const comicCoverImage=(url,title)=>url?'<img src="'+esc(url)+'" alt="'+esc(title)+' issue cover" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.hidden=true;this.nextElementSibling.hidden=false">':'';
 const comicCatalogArt = (url,title,key) => '<figure class="source-catalog-art"><div>'+comicCoverImage(url,title)+comicDefaultCover(title,key,!!url)+'</div></figure>';
 const image = (url,title) => !url?'<div class="comics-art" style="position:relative">'+comicDefaultCover(title,title,false)+'</div>': '<div class="comics-art"><img src="'+esc(url)+'" alt="'+esc(title)+' cover" loading="lazy" decoding="async"></div>';
 const tabs = (a,b) => '<nav class="comic-tabs" aria-label="'+(inLibrary?'Library type':inCatalog?'Source catalog type':'Discovery type')+'"><a href="'+a+'">Magazines</a><a href="'+b+'" aria-current="page">Comics</a>'+(['/discover','/library'].includes(a)?'<a href="'+a+'/books">Books</a>':'')+'</nav>';
 const request = async (path, method='GET', body) => {
  const response = await fetch(path,{method,headers:{'Accept':'application/json',...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined});
  if(response.redirected){location.assign(response.url);throw new Error('Please sign in again.');}
  const data = await response.json();
  if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'The request did not complete.');
  return data;
 };
 const layoutKey=inLibrary?'mdm-library-view':inCatalog?'rdm-source-catalog-layout':'mdm-discover-layout';
 let layout=inLibrary?'list':'grid', libraryQuery='';
 try {const savedLayout=localStorage.getItem(layoutKey);if(['grid','list'].includes(savedLayout))layout=savedLayout;} catch{}
 function renderLibraryMatches(){
  const tokens=libraryQuery.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
  const groups=new Map((live.series_list||[]).map(series=>[series.slug,{...series,issues:[],matches:[]}]));
  for(const issue of live.issues){
   const group=groups.get(issue.slug);
   if(!group)continue;
   group.issues.push(issue);
   const number=issue.issue_number||issue.number;
   const haystack=[group.title,group.run_year,issue.title,issue.filename,issue.edition,'Issue #'+String(number).padStart(3,'0'),'#'+number].join(' ').toLocaleLowerCase();
   if(tokens.every(token=>haystack.includes(token)))group.matches.push(issue);
  }
  const list=content.querySelector('[data-comic-library-list]');
  list.classList.toggle('library-grid',layout==='grid');
  const row=(href, cover, fallback, title, summary, action)=>'<li><a class="library-art" href="'+href+'" tabindex="-1" aria-hidden="true"><span class="library-thumb" aria-hidden="true"><span>'+esc(fallback)+'</span>'+(cover?'<img src="'+esc(cover)+'" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()">':'')+'</span></a><div class="library-row-text"><a class="library-title" href="'+href+'">'+esc(title)+'</a><span>'+esc(summary)+'</span></div><a class="library-open" href="'+href+'" aria-label="'+esc(action+' '+title)+'">'+action+' <span aria-hidden="true">›</span></a></li>';
  let rows='', count=0;
  if(seriesSlug){
   const issues=groups.get(seriesSlug)?.matches||[];
   count=issues.length;
   rows=issues.map(issue=>{
    const number=String(issue.issue_number||issue.number).padStart(3,'0');
    return row(library+'/'+Number(issue.number)+'/read',issue.cover,number,issue.title,(issue.edition||'#'+number)+' · '+plural(issue.pages,'page')+' · '+(issue.format||'CBZ'),'Read');
   }).join('');
  }else{
   const series=[...groups.values()].filter(s=>s.matches.length).sort((a,b)=>a.title.localeCompare(b.title));
   count=series.length;
   rows=series.map(s=>{
    const bytes=s.issues.reduce((total,issue)=>total+Number(issue.size_bytes||0),0);
    const cover=s.cover||s.issues.find(issue=>issue.cover)?.cover;
    return row(seriesURL(s.slug),cover,s.title.slice(0,2),s.title,plural(s.issues.length,'saved issue')+' · '+formatSize(bytes),'Open');
   }).join('');
  }
  content.querySelector('[data-comic-results]').textContent=seriesSlug?plural(count,'issue'):count+' comic series';
  list.innerHTML=rows||(tokens.length?'<li class="library-empty">No matches in your library.</li>':'<li class="library-empty">No saved comics yet. <a href="'+common+'">Discover comics</a>.</li>');
 }
 document.querySelector('#crumb').textContent=inFiles?'Files':inLibrary?'My Library':inCatalog?'Catalog':inSources?'My Sources':'Discover';
 RdmLibraryShell.setWorkspaceNav(inFiles?'files':inLibrary?'library':inCatalog?'source-catalog':inSources?'sources':'discover');
 let live=null;
 const titleURL = (series=live) => common+'/'+series.slug;
 const allSeries=()=>[live,...(live.series_list||[])];
 const sourcesNewestFirst=()=>allSeries().slice().sort((a,b)=>Number(Boolean(b.optional))-Number(Boolean(a.optional)));
 const issueById=number=>allSeries().flatMap(s=>s.issues||[]).find(issue=>issue.number===Number(number));
 function renderFileView(){
  const title=live.title+' ('+live.run_year+')';
  const icon='<svg class="storage-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 3h14v18H5zM5 10h14M12 3v7m0 0v11"/></svg>';
  content.innerHTML='<div class="storage-page"><div class="storage-header"><div><h1>Files</h1><p>'+plural(live.count,'saved comic')+(live.count?' · '+formatSize(live.saved_bytes):'')+'</p></div><a href="'+library+'">My Library ↗</a></div>'+
  '<nav class="comic-tabs files-format-tabs" aria-label="File type"><a href="/files">Magazines</a><a href="/files/comics" aria-current="page">Comics</a><a href="/files/books">Books</a>'+(document.body.dataset.webSnapshots?' <a href="/files/snapshots">Web Snapshots</a>':'')+'</nav>'+
  '<nav class="storage-crumb" aria-label="File folders"><ol><li><span>/comics</span></li>'+(live.issues.length&&live.issues.every(i=>(i.series||live.title)===live.title)?'<li><span aria-current="page">'+esc(title)+'</span></li>':'')+'</ol></nav>'+
  '<form class="files-live-search" role="search"><input class="search" type="search" maxlength="160" aria-label="Search saved comic files" placeholder="Search saved comic files…" autocomplete="off"></form><div data-comic-file-results></div></div>';
  const input=content.querySelector('.files-live-search input'), result=content.querySelector('[data-comic-file-results]');
  const normalize=s=>String(s||'').normalize('NFKC').toLocaleLowerCase();
  const entries=live.issues.map(issue=>({issue,search:normalize([issue.filename,issue.title,issue.series,issue.edition].join(' '))}));
  let limit=60;
  function show(){
   const tokens=normalize(input.value).trim().split(/\s+/).filter(Boolean);
   const selected=tokens.length?entries.filter(x=>tokens.every(t=>x.search.includes(t))):entries;
   const rows=selected.slice(0,limit).map(({issue})=>'<li><div class="storage-name">'+icon+'<div><a href="'+library+'/'+issue.number+'/read">'+esc(issue.filename)+'</a><small>'+formatSize(issue.size_bytes)+'</small></div></div><div class="storage-actions">'+issueAction(issue)+'</div></li>').join('');
   result.innerHTML=(tokens.length?'<p class="storage-empty" role="status">'+selected.length+' '+(selected.length===1?'match':'matches')+'</p>':'')+
    (rows?'<ul class="storage-list">'+rows+'</ul>':'<p class="storage-empty">'+(tokens.length?'No saved files match.':'No comic files saved yet.')+'</p>')+
    (selected.length>limit?'<div class="formactions"><button type="button" data-more-comic-files>Show more</button></div>':'');
  }
  input.addEventListener('input',()=>{limit=60;show()});
  input.form.addEventListener('submit',event=>event.preventDefault());
  result.addEventListener('click',event=>{if(event.target.closest('[data-more-comic-files]')){limit+=60;show();result.querySelector('[data-more-comic-files]')?.focus({preventScroll:true})}});
  show();
 }
 const freeComicTag=s=>(s.free===true?'<span class="tag free" title="Free to download">Free</span>':'')+(s.verified===true?' <span class="tag" title="Complete issues verified by download">Verified</span>':'');
 const downloadIssueTag=(item,wholeSource=false)=>item.download_issue===true
  ? '<span class="tag comic-download-issue" title="'+(wholeSource?'Downloads from this source may be unavailable':'This issue’s download may be unavailable')+'">Download issue</span>':'';
 const noticeSignature=body=>JSON.stringify([body,...(body.series_list||[])].flatMap(s=>{
  const affected=(s.issues||[]).filter(i=>i.download_issue===true).map(i=>i.number);
  return s.download_issue===true||affected.length?[[s.slug,s.download_issue===true,affected]]:[];
 }));
 const catalogIssueNotices=s=>{
  const affected=(s.issues||[]).filter(i=>i.download_issue===true);
  return affected.length?'<details class="comic-issue-notices"><summary>'+plural(affected.length,'issue')+' with a download problem</summary><ul>'+affected.map(i=>'<li>'+esc(i.title)+' '+downloadIssueTag(i)+'</li>').join('')+'</ul></details>':'';
 };
 function renderSources(){
  const sources=sourcesNewestFirst().filter(s=>s.added);
  const count=sources.length, issues=sources.reduce((n,s)=>n+Number(s.count),0);
  const summary='<strong>'+issues+'</strong> cataloged '+(issues===1?'issue':'issues')+' across <strong>'+count+'</strong> configured comic '+(count===1?'source':'sources');
  const rows=sources.map(s=>'<li><div class="source-list-name"><a href="'+titleURL(s)+'">'+esc(s.title)+'</a><small>'+(s.format==='PDF'?'Curated PDF archive':s.format==='Mixed'?'PDF and CBZ archive':'Publisher archive')+' · '+esc(s.license)+' '+freeComicTag(s)+'</small></div><div class="source-list-count">'+plural(Number(s.count),'issue')+'</div><div class="source-list-status">'+(s.slug===live.slug&&!s.count?'Not scanned':plural(Number(s.saved),'saved comic'))+'</div><div class="source-list-actions">'+(s.slug===live.slug?'<button class="source-text" type="button" data-comic-scan aria-label="Rescan '+esc(s.title)+'"><span>Rescan</span></button>':'')+'<a class="source-text" href="'+titleURL(s)+'">View issues</a></div></li>').join('');
  const row=rows?'<ul class="source-list comic-source-list" aria-label="Configured comic sources">'+rows+'</ul>':'<p class="source-list-note comic-sources-empty">No comic sources configured. <a href="'+catalog+'">Browse the comic catalog</a> to add one.</p>';
  content.innerHTML='<div class="source-list-page">'+RdmLibraryShell.header('comics','sources')+
    '<div class="source-list-header sources-shared-tools"><div><p id="sources-insight">'+summary+'</p></div><div class="source-list-actions"><a class="source-text" href="'+catalog+'">Browse Catalog</a></div></div>'+
    '<p class="source-list-note">Comic scans find issues without downloading them. Curated archives list individually verified files.</p>'+row+'<p class="source-list-note" role="status" data-comic-status></p></div>';
 }
 // Confirmed publisher activity or an announced next issue; absence does not mean expired.
 // This describes publishing status, not the health of any download or its release format.
 const ongoingComicSources=new Set([
  'amoeba-adventures', // #38 (2026): https://nikdirga.com/protoplasm-press/
  'brothers-keeper', // One more announced: https://northbridgelandmark.com/library/
  'fodongo', // Batch 3 starts with #25: https://fodongo.ca/
  'gotb-infrastructure-comics', // Recent releases: https://gotbconsulting.com/comics/library/
  'pepper-and-carrot', // Next episode in production: https://www.davidrevoy.com/article1189/monthly-production-report-for-november-2026
  'space-ranger-fred', // More issues announced: https://www.spacerangerfred.com/freebies/space-ranger-fred-comic-books/
  'veefriends', // Current print release: https://veefriends.com/comics/books/winners-circle
  'wolfs-head', // Latest creator-posted installment: https://wolfs-head.vonallan.com/
  'world-of-warcraft-recent-digital-comics', // Recent publisher comics: https://worldofwarcraft.blizzard.com/en-us/news/
 ]);
 const ongoingComicText=slug=>ongoingComicSources.has(slug)?' · <span class="comic-ongoing-text">Ongoing</span>':'';
 let catalogQuery='', catalogFilter='', catalogSort='added', multiple=null;
 const catalogConfirmations=new Map();
 function filterComicCatalog(){
  const list=content.querySelector('.source-pack-results');
  const {shown,available}=RdmLibraryShell.catalogVisibility(list,row=>
   !(catalogFilter==='available'&&row.dataset.added==='yes')&&!(catalogFilter==='configured'&&row.dataset.added!=='yes')
   &&row.dataset.match.includes(catalogQuery.toLowerCase().trim()));
  const status=content.querySelector('.source-catalog-match-status');
  status.textContent=shown?shown+' shown · '+available+' available':'No sources match these filters.';
  RdmLibraryShell.placeCatalogStatus(list,status,{shown,available});
 }
 function sortComicCatalog(){
  const list=content.querySelector('.source-pack-results');
  RdmLibraryShell.catalogOrder(list,catalogSort);
  filterComicCatalog();
 }
 const comicTitleLink=s=>'<a href="'+titleURL(s)+'">'+esc(s.title)+'</a>';
 const comicAddedLink=(s,state)=>'<a class="source-catalog-action is-added" href="'+titleURL(s)+'" aria-label="'+
   esc('View '+s.title+(state?' · '+RdmLibraryShell.catalogLabel(state):''))+'">'+RdmLibraryShell.catalogLabel(state)+'</a>';
 async function addComicCatalogSource(key,row,after=null){
  const isPublisher=key===live.slug;
  const result=await request(api+(isPublisher?'/scan':'/catalog/'+encodeURIComponent(key)+'/add'),'POST');
  const series=allSeries().find(s=>s.slug===key);
  if(!series||!row?.isConnected)return false;
  if(isPublisher)Object.assign(series,result);
  // A curated comic add enables an already-indexed local list. The Pepper & Carrot
  // path is synchronous and only counts as ready if its finished scan found issues.
  series.added=true;
  const state=Number(result.count)>0?'ready':'added';
  catalogConfirmations.set(key,state);
  const mark=()=>{
   row.dataset.added='yes';
   row.querySelector('button.source-catalog-action').outerHTML=comicAddedLink(series,state);
   row.querySelector('.source-catalog-name').innerHTML=comicTitleLink(series);
   row.querySelector('.source-select-checkbox')?.remove();
   if(isPublisher){
    row.querySelector('.source-catalog-count b').textContent=series.count?plural(Number(series.count),'issue'):'Issue count not yet checked';
    content.querySelector('[data-comic-catalog-total]').textContent=allSeries().reduce((n,s)=>n+Number(s.count||0),0);
   }
  };
  if(after)after(mark);else mark();
  return state;
 }
 function renderComicCatalog(){
  const grid='M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z';
  const list='M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01';
  const control=(mode,path,label)=>'<button type="button" aria-pressed="'+(layout===mode)+'" data-comic-layout="'+mode+'"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+path+'"/></svg><span>'+label+'</span></button>';
  const sources=sourcesNewestFirst();
  const total=sources.reduce((n,s)=>n+Number(s.count||0),0);
  const rows=sources.map((s,index)=>{
   let host='';try{host=new URL(s.source).hostname}catch{}
   const kind=s.format==='PDF'?'PDF archive':s.format==='Mixed'?'PDF and CBZ archive':'Publisher archive';
   const action=s.added?comicAddedLink(s,catalogConfirmations.get(s.slug)):
    s.slug===live.slug?'<button type="button" class="source-catalog-action" data-comic-scan aria-label="'+esc('Add '+s.title)+'"><span>Add</span></button>':
    '<button type="button" class="source-catalog-action" data-comic-add="'+esc(s.slug)+'" aria-label="'+esc('Add '+s.title)+'"><span>Add</span></button>';
   const cover=comicCatalogArt(s.cover,s.title,s.slug);
   const count=s.count?plural(Number(s.count),'issue'):'Issue count not yet checked';
   return '<li data-index="'+index+'" data-name="'+esc(s.title)+'" data-source-key="'+esc(s.slug)+'" data-year="'+Number(s.run_year||0)+'" data-added="'+(s.added?'yes':'')+'" data-tone="'+(s.format==='PDF'?'violet':'mint')+'" data-match="'+esc([s.title,host,s.description,s.license,s.run_year].join(' ').toLowerCase())+'"><div class="source-catalog-content">'+cover+'<div class="source-catalog-kicker"><span>'+kind+'</span>'+freeComicTag(s)+'</div><strong class="source-catalog-name">'+(s.added?comicTitleLink(s):esc(s.title))+'</strong>'+downloadIssueTag(s,true)+'<small class="source-catalog-host">'+esc(host)+'</small><p class="source-catalog-description">'+esc(s.description)+'</p>'+catalogIssueNotices(s)+'</div><div class="source-catalog-footer"><div class="source-catalog-count"><div class="source-catalog-issue-line"><b>'+count+'</b><span class="source-catalog-year" title="Series start year">· '+(s.run_year?'Started '+esc(s.run_year):'Year unknown')+ongoingComicText(s.slug)+'</span></div></div>'+action+'</div></li>';
  }).join('');
  content.innerHTML='<section class="source-pack-page" aria-labelledby="source-pack-title"><a class="source-detail-back" href="/admin/sources/comics">← All sources</a><div class="source-list-header"><div><h1 id="source-pack-title">Catalog</h1><p class="source-catalog-intro">Browse sources curated by the community. Add a source to find its issues in Discover.</p><p><strong data-comic-catalog-total>'+total+'</strong> issues across <strong>'+sources.length+'</strong> comic sources</p></div><div class="source-catalog-layout" role="group" aria-label="Catalog layout">'+control('grid',grid,'Grid')+control('list',list,'List')+'</div></div>'+tabs('/admin/sources/catalog',catalog)+'<div class="source-filter-row"><input class="search" type="search" aria-label="Search source catalog" placeholder="Search sources…" value="'+esc(catalogQuery)+'"><select data-comic-filter aria-label="Filter catalog by status"><option value="">All sources</option><option value="available">Available</option><option value="configured">Added</option></select><select data-comic-order aria-label="Sort source catalog"><option value="added">Recently added</option><option value="az">Title A–Z</option><option value="year-new">Start year: newest first</option><option value="year-old">Start year: oldest first</option></select>'+RdmLibraryShell.addAllToolbar+'</div><div class="source-catalog-results-status"><p class="source-list-note source-catalog-match-status" role="status" aria-live="polite"></p></div><p role="status" data-comic-status></p><ul class="source-pack-results" data-layout="'+layout+'">'+rows+'</ul></section>';
  content.querySelector('[data-comic-filter]').value=catalogFilter;
  content.querySelector('[data-comic-order]').value=catalogSort;
  sortComicCatalog();
  multiple?.sync();
 }
 const comicDiscoveryOptions=[['issues','Most issues'],['year-new','Year: newest first'],['year-old','Year: oldest first'],['az','Title A–Z']];
 const comicIssueOptions=[['new','Newest first'],['old','Oldest first'],['az','Title A–Z']];
 const urlSort=new URLSearchParams(location.search).get('sort');
 let discoverTitlesOnly=RdmDiscover.titlesOnly(),discoverQuery='',discoverSort=comicDiscoveryOptions.some(([key])=>key===urlSort)?urlSort:'issues',comicIssueSort='new';
 const searchTokens=value=>value.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
 const issueSearchText=issue=>[issue.title,issue.edition,issue.issue_number||issue.number].join(' ').toLocaleLowerCase();
 function discoveryArt(series,list){
  const cover=/^(?:https?:\/\/|\/api\/comics\/|\/static\/)/.test(series.cover||'')?series.cover:'';
  const words=series.title.match(/[\p{L}\p{N}]+/gu)||[];
  const marks=(words.length>1?words.slice(0,2).map(w=>Array.from(w)[0]).join(''):Array.from(words[0]||'R').slice(0,2).join('')).toUpperCase();
  return '<div class="discover-cover'+(list?' discover-cover-mini':'')+'">'+(cover?'<img src="'+esc(cover)+'" alt="'+esc(series.title)+' issue cover" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.hidden=true;this.nextElementSibling.hidden=false">':'')+'<div class="discover-cover-default"'+(cover?' hidden':'')+'><span class="rdm-cover-kicker">RDM / INDEX</span><b class="rdm-cover-mark" aria-hidden="true">'+esc(marks)+'</b><div class="rdm-cover-caption"><strong>'+esc(series.title)+'</strong><small>No cover available</small></div></div></div>';
 }
 function renderDiscoveryMatches(){
  const added=allSeries().filter(s=>s.added);
  const tokens=searchTokens(discoverQuery);
  const rows=added.filter(s=>{
   if(discoverTitlesOnly)return tokens.every(t=>s.title.toLocaleLowerCase().includes(t));
   const text=[s.title,s.run_year,s.format].join(' ').toLocaleLowerCase();
   return tokens.every(t=>text.includes(t))||(s.issues||[]).some(issue=>tokens.every(t=>(text+' '+issueSearchText(issue)).includes(t)));
  });
  const title=(a,b)=>a.title.localeCompare(b.title);
  rows.sort((a,b)=>{
   if(discoverSort==='az')return title(a,b);
   if(discoverSort.startsWith('year-')){
    const x=Number(a.run_year)||0,y=Number(b.run_year)||0;
    return x&&y?(discoverSort==='year-new'?y-x:x-y)||title(a,b):x?-1:y?1:title(a,b);
   }
   return b.count-a.count||title(a,b);
  });
  const cards=content.querySelector('#cards'),list=layout==='list';
  RdmDiscover.mode(cards,list);
  content.querySelector('#resultTitle').textContent=tokens.length?rows.length+' matching '+(rows.length===1?'title':'titles'):'Comics';
  content.querySelector('#stats').innerHTML=RdmDiscover.metrics(added.length,added.reduce((sum,s)=>sum+Number(s.saved||0),0),
   formatSize(added.flatMap(s=>s.issues||[]).reduce((sum,i)=>sum+Number(i.size_bytes||0),0)));
  cards.innerHTML=rows.map(series=>RdmDiscover.card({url:titleURL(series),title:series.title,art:discoveryArt(series,list),list,
   count:series.count,saved:series.saved,category:series.run_year?series.run_year+' run':series.format||'Comic',
   extra:downloadIssueTag(series,true)
  })).join('')||(tokens.length?'<div class="empty">No matching comics.</div>':'<div class="empty">No comic sources added yet. <a href="'+catalog+'">Browse the Catalog</a>.</div>');
 }
 const bulkIssues=series=>(series?.issues||[]).filter(issue=>!issue.saved&&!transferring.has(issue.number));
 function syncComicBulk(series){
  const button=content.querySelector('[data-comic-bulk]');
  if(!button)return;
  const count=bulkIssues(series).length;
  button.disabled=busy||!count;
  button.querySelector('span').textContent='Download All'+(count?' ('+count+')':'');
  button.title=count?'Queues newest first, one download at a time':'No more downloadable issues for this title';
 }
 function renderBulkNotice(){
  const msg=content.querySelector('[data-comic-status]');
  if(!msg)return;
  msg.textContent=bulkNotice;
  if(bulkLink){
   const link=document.createElement('a');
   link.href='/downloads';link.textContent='View Downloads';
   msg.append(' ',link);
  }
 }
 function renderComicIssues(series){
  syncComicBulk(series);
  const tokens=searchTokens(discoverQuery),issues=series.issues.filter(i=>tokens.every(t=>issueSearchText(i).includes(t)));
  const number=i=>i.issue_number||i.number;
  issues.sort((a,b)=>comicIssueSort==='az'?a.title.localeCompare(b.title):comicIssueSort==='old'?number(a)-number(b):number(b)-number(a));
  const output=content.querySelector('#cards');
  output.innerHTML=issues.map(issue=>{
   const label=issue.edition||'Issue #'+String(number(issue)).padStart(3,'0');
   const art=issue.cover?'<span class="library-thumb"><img data-rdm-cover="'+esc(issue.thumbnail||issue.cover)+'"'+(issue.thumbnail?' data-rdm-cover-fallback="'+esc(issue.cover)+'"':'')+' alt="" decoding="async" referrerpolicy="no-referrer"><span data-rdm-cover-placeholder hidden>'+icon('read')+'</span></span>':icon('read');
   return '<li><div class="pub-art" aria-hidden="true">'+art+'</div><div class="pub-info"><strong class="pub-issue-title">'+esc(issue.title)+'</strong><div class="pub-info-line"><span>'+esc(label)+' · '+esc(issue.format||'CBZ')+(issue.pages?' · '+issue.pages+' pages':'')+'</span>'+downloadIssueTag(issue)+'</div></div>'+issueAction(issue)+'</li>';
  }).join('');
  if(!issues.length)output.innerHTML='<li class="pub-empty">'+(tokens.length?'No matching issues.':'No issues available yet.')+'</li>';
  RdmLibraryShell.watchDisplayCovers(output);
 }
 function render(){
  if(inCatalog){renderComicCatalog();return;}
  if(inSources){renderSources();return;}
  if(inFiles){renderFileView();return;}
  const available=allSeries();
  const current=available.find(s=>s.slug===slug);
  if(inLibrary){
   const series=seriesSlug?(live.series_list||[]).find(s=>s.slug===seriesSlug):null;
   const saved=series?live.issues.filter(i=>i.slug===seriesSlug):live.issues;
   const bytes=series?saved.reduce((sum,i)=>sum+Number(i.size_bytes||0),0):live.saved_bytes;
   const header='<section class="library-page library-shared">'+RdmLibraryShell.header('comics');
   if(seriesSlug&&!series){
    content.innerHTML=header+libraryBack(library,'Comics library')+'<p class="library-empty">No saved issues for this series.</p></section>';
    return;
   }
   const seriesHeading=series?libraryBack(library,'Comics library')+'<h2>'+esc(series.title)+'</h2>':'';
   if(series)document.title=series.title+' · My Library · RDM';
   content.innerHTML=header+seriesHeading+
   '<div class="library-context"><div class="library-stats">'+plural(saved.length,'saved issue')+(saved.length?' · '+formatSize(bytes).replaceAll(' ','\u00a0'):'')+'</div><div class="library-nav-links"><a class="library-file-link" href="'+(series?titleURL(series):common)+'">'+(series?'Discover this series':'Discover comics')+' <span aria-hidden="true">›</span></a></div></div>'+
   '<div class="library-toolbar"><input class="search" id="search" type="search" aria-label="'+(series?'Search saved issues':'Search saved comics')+'" placeholder="'+(series?'Search issues…':'Search comics…')+'" value="'+esc(libraryQuery)+'"></div>'+
   '<div class="library-resultbar"><h2 class="library-result" data-comic-results aria-live="polite"></h2><div class="library-modes" role="group" aria-label="Library layout">'+['list','grid'].map(mode=>'<button type="button" data-comic-layout="'+mode+'" aria-pressed="'+(layout===mode)+'">'+(mode==='list'?'List':'Grid')+'</button>').join('')+'</div></div>'+
   '<ul class="library-list" data-comic-library-list></ul></section>';
   renderLibraryMatches();
   return;
  }
  if(discoveryOverview){
   const controls='<div class="discover-layout" role="group" aria-label="Discover layout">'+['grid','list'].map(mode=>'<button type="button" data-comic-layout="'+mode+'" aria-pressed="'+(layout===mode)+'">'+(mode==='grid'?'Grid':'List')+'</button>').join('')+'</div>';
   content.innerHTML=RdmDiscover.overview({comics:true,query:discoverQuery,only:discoverTitlesOnly,options:comicDiscoveryOptions,controls});
   content.querySelector('#sort').value=discoverSort;
   renderDiscoveryMatches();
  }else if(!current||!current.added) content.innerHTML='<h1>Comic series not found</h1><p><a href="'+catalog+'">Browse comic sources</a></p>';
  else{
   const bytes=current.issues.reduce((sum,i)=>sum+Number(i.size_bytes||0),0);
   content.innerHTML='<div class="publication-page comics-page"><a class="pub-back" href="'+common+'">← Discover comics</a><div class="pub-heading"><div><h1>'+esc(current.title)+'</h1><p>'+esc(current.description)+'</p><p>'+plural(current.count,'issue')+' · '+current.saved+' saved'+(current.saved?' · '+formatSize(bytes):'')+'</p><div class="pub-info-line"><span>'+esc(current.run_year)+' run · '+esc(current.license)+'</span>'+downloadIssueTag(current,true)+'<a href="'+esc(current.source)+'">Publisher &amp; credits</a></div></div><button type="button" class="pub-text-action pub-bulk" data-comic-bulk>'+icon('download')+'<span>Download All</span></button></div><div class="pub-toolbar"><input type="search" class="search" id="search" aria-label="Search this series" placeholder="Search issues…" maxlength="300" value="'+esc(discoverQuery)+'"><select id="sort" aria-label="Sort issues">'+comicIssueOptions.map(([key,label])=>'<option value="'+key+'">'+label+'</option>').join('')+'</select></div><p role="status" data-comic-status></p><ul id="cards" class="pub-issues" aria-label="Issues"></ul></div>';
   content.querySelector('#sort').value=comicIssueSort;
   renderComicIssues(current);
   renderBulkNotice();
  }
 }
 const inDiscovery=!inCatalog&&!inLibrary&&!inSources&&!inFiles;
 content.addEventListener('change',event=>{
  if(discoveryOverview&&event.target.id==='discoverTitlesOnly'){
   discoverTitlesOnly=event.target.checked;RdmDiscover.saveTitlesOnly(discoverTitlesOnly);renderDiscoveryMatches();return;
  }
  if(inDiscovery&&event.target.id==='sort'){
   if(discoveryOverview){discoverSort=event.target.value;renderDiscoveryMatches();}
   else{comicIssueSort=event.target.value;renderComicIssues(allSeries().find(s=>s.slug===slug));}
   return;
  }
  if(!inCatalog)return;
  if(event.target.matches('[data-comic-filter]')){catalogFilter=event.target.value;filterComicCatalog();}
  if(event.target.matches('[data-comic-order]')){catalogSort=event.target.value;sortComicCatalog();}
 });
 content.addEventListener('input',event=>{
  if(inCatalog&&event.target.matches('input.search')){catalogQuery=event.target.value;filterComicCatalog();return;}
  if(inDiscovery&&event.target.id==='search'){
   discoverQuery=event.target.value;
   if(discoveryOverview)renderDiscoveryMatches();else renderComicIssues(allSeries().find(s=>s.slug===slug));
   return;
  }
  if(inLibrary&&!readMatch&&event.target.id==='search'){libraryQuery=event.target.value;renderLibraryMatches();}
 });
 let busy=false;
 if(inCatalog)multiple=RdmLibraryShell.addAllSources(content,{
  keys:()=>allSeries().filter(s=>!s.added).map(s=>s.slug),
  blocked:()=>busy,changed:()=>multiple?.sync(),
  add:async keys=>{
   const result=await request(api+'/catalog/add-all','POST',{keys});
   live=await request(api);
   render();updateBadges();
   return {...result,note:'Curated issues are listed without downloads. Use Rescan in My Sources for the live publisher index.'};
  },
 });
 content.addEventListener('click',async event=>{
  const view=event.target.closest('[data-comic-layout]');
  if(view&&!busy&&!multiple?.running){layout=view.dataset.comicLayout;try{localStorage.setItem(layoutKey,layout);}catch{} render();content.querySelector('[data-comic-layout="'+layout+'"]')?.focus();return;}
  const bulk=event.target.closest('[data-comic-bulk]');
  if(bulk){
   const series=allSeries().find(s=>s.slug===slug);
   const count=bulkIssues(series).length;
   if(busy||!count||!confirm('Queue all '+count+' available issues for this title, including those outside your current filters? Comic downloads run one at a time, newest first.'))return;
   busy=true;bulkNotice='Queuing comic issues…';bulkLink=false;
   syncComicBulk(series);renderBulkNotice();
   try{
    const result=await request(api+'/series/'+encodeURIComponent(slug)+'/download-all','POST');
    for(const number of result.numbers)transferring.set(number,'queued');
    bulkNotice=result.queued?plural(result.queued,'issue')+' queued.':'No more issues to queue.';
    bulkLink=result.queued>0;
    try{live=await request(api);}catch{}
   }catch(error){bulkNotice=error.message;}
   finally{
    busy=false;
    const current=allSeries().find(s=>s.slug===slug);
    if(current?.added)renderComicIssues(current);
    renderBulkNotice();updateBadges();scheduleTransfers();
   }
   return;
  }
  const button=event.target.closest('[data-comic-scan],[data-comic-save],[data-comic-add]');
  if(!button||busy||multiple?.active)return;
  if(inCatalog){
   const row=button.closest('li'), list=row.parentElement;
   const focus=document.activeElement===button;
   const fallback=content.querySelector('input.search');
   const message=content.querySelector('[data-comic-status]');
   busy=true; button.disabled=true; multiple?.sync();
   try {
    const state=await addComicCatalogSource(row.dataset.sourceKey,row,mark=>
     RdmLibraryShell.keepCatalogPosition(list,()=>{mark();sortComicCatalog();},{button,focus,fallback}));
    if(state)RdmLibraryShell.catalogNotice(RdmLibraryShell.catalogLabel(state));
    message.textContent='';updateBadges();
   }catch(error){message.textContent=error.message;RdmLibraryShell.catalogNotice(error.message);button.disabled=false;}
   finally{busy=false;multiple?.sync();}
   return;
  }
  busy=true;bulkNotice='';bulkLink=false;multiple?.sync();
  const msg=content.querySelector('[data-comic-status]');
  const number=button.dataset.comicSave, add=button.dataset.comicAdd;
  button.disabled=true;
  msg.textContent=number?'Saving issue #'+(issueById(number)?.issue_number||number)+' to the server…':add?'Adding comic source…':'Scanning the publisher’s archive…';
  try{
   const result=await request(api+(number?'/issues/'+number+'/save':add?'/catalog/'+encodeURIComponent(add)+'/add':'/scan'),'POST');
   if(number&&!result.saved){
    transferring.set(Number(number),'queued');
    button.closest('.comic-action').outerHTML=issueAction(issueById(number));
    msg.replaceChildren(document.createTextNode('Comic queued. '));
    const link=document.createElement('a');link.href='/downloads';link.textContent='View Downloads';msg.append(link);
    updateBadges(); scheduleTransfers();
   }else{
    live=await request(api);render();updateBadges();
    content.querySelector('[data-comic-status]').textContent=number?'Issue already saved.':add?plural(result.count,'issue')+' added to Discovery. No files were downloaded.':plural(live.count,'episode')+' found. No files were downloaded.';
   }
  }catch(error){msg.textContent=error.message;button.disabled=false;}
  finally{busy=false;multiple?.sync();if(inDiscovery&&!discoveryOverview)syncComicBulk(allSeries().find(s=>s.slug===slug));}
 });
 function scheduleTransfers(delay=1000){
  clearTimeout(transferPoll);
  if(!readMatch)transferPoll=setTimeout(syncTransfers,delay);
 }
 async function syncTransfers(){
  try{
   const jobs=await request(api+'/transfers');
   const next=new Map(jobs.filter(activeJob).map(job=>[job.number,job.status]));
   if(!live){transferring=next;return;}
   if(!busy&&!multiple?.running&&live&&JSON.stringify([...next])!==JSON.stringify([...transferring])){
    const completed=[...transferring.keys()].some(number=>!next.has(number));
    transferring=next;
    if(inCatalog){updateBadges();return;}
    if(completed)live=await request((inLibrary||inFiles)?api+'/library':api);
    const focused=document.activeElement;
    const label=focused?.getAttribute('aria-label');
    if(discoveryOverview)renderDiscoveryMatches();
    else if(inDiscovery&&!completed){
     const series=allSeries().find(s=>s.slug===slug);
     if(series?.added)renderComicIssues(series);
    }else if(!inLibrary||completed)render();
    if(label){[...content.querySelectorAll('[aria-label]')].find(el=>el.getAttribute('aria-label')===label)?.focus({preventScroll:true});}
    updateBadges();
   }
  }catch{} finally{scheduleTransfers(transferring.size?1400:5500);}
 }
 async function openReader(){
  const number=Number(readMatch[1]);
  const endpoint=api+'/issues/'+number;
  const back=libraryBack(library,'Comics library');
  const comic=await request(endpoint+'/reader').catch(error=>{
   content.innerHTML=back+'<p role="alert">'+esc(error.message)+'</p>';
   return null;
  });
  if(!comic)return;
  document.title=comic.title+' · RDM';
  content.innerHTML='<section class="comic-reader">'+(comic.slug?libraryBack(seriesURL(comic.slug),comic.series):back)+'<h1>'+esc(comic.title)+'</h1><p>'+esc(comic.series)+' · '+esc(comic.edition||'Issue #'+String(comic.number).padStart(3,'0'))+'</p><div class="comic-reader-controls"><button type="button" data-page-prev>← Previous</button><label>Page <select aria-label="Page">'+Array.from({length:comic.pages},(_,n)=>'<option value="'+(n+1)+'">'+(n+1)+' of '+comic.pages+'</option>').join('')+'</select></label><button type="button" data-page-next>Next →</button></div><p class="comic-reader-error" role="status" hidden></p><div class="comic-reader-stage"><img decoding="async" alt=""></div></section>';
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
 else request((inLibrary||inFiles)?api+'/library':inCatalog?api+'?catalog=1':api).then(body=>{
  live=body;render();
  if(inCatalog&&body.catalog_refreshing){
   let attempts=0;
   const refresh=()=>request(api+'?catalog=1').then(next=>{
    if(next.catalog_refreshing&&++attempts<8)setTimeout(refresh,1000);
    else if(!busy&&(next.series_list.length!==live.series_list.length||noticeSignature(next)!==noticeSignature(live))){live=next;render();}
   }).catch(()=>{});
   setTimeout(refresh,1000);
  }
 }).catch(err=>{content.textContent=err.message;});
 function updateBadges(){request('/api/activity').then(state=>{
  document.querySelector('#libCount').textContent=Number(state.library_count||0)+Number(state.comic_library_count||0);
  document.querySelector('#jobCount').textContent=state.active_jobs.length+transferring.size;
  document.querySelector('#sideFolder').textContent='/comics';
 }).catch(()=>{});}
 updateBadges();
 scheduleTransfers(0);
})();
