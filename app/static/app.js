// Extend shared navigation without overwriting the existing magazine layouts.
(()=>{if(window.__rdmBookNav)return;window.__rdmBookNav=true;
 if(window.RdmLibraryShell?.header){const old=RdmLibraryShell.header;RdmLibraryShell.header=(active,section,...rest)=>{const html=old(active,section,...rest);return section==='sources'?html:html.replace('</nav>','<a href="/library/books"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" aria-hidden="true"><path d="M5 4h4l3 2 3-2h4v15h-4l-3 2-3-2H5zM12 6v15"/></svg><span>Books</span></a></nav>');};}
})();
const $=s=>document.querySelector(s), e=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const active=j=>['queued','downloading','processing','paused'].includes(j.status), fmt=n=>n>=1073741824?(n/1073741824).toFixed(2)+' GB':n>=1048576?(n/1048576).toFixed(1)+' MB':n>=1024?(n/1024).toFixed(0)+' KB':Math.round(n||0)+' B';
const parts=location.pathname.split('/').filter(Boolean), root=parts[0]||'discover', section=root==='admin'?(parts[1]||'sources'):root, id=Number(root==='admin'?parts[2]:parts[1])||null, mode=parts[2]||'', isGroup=['discover','library','public-domain'].includes(root)&&parts[1]!=='search', base='/'+root;
const missingLibraryPage=root==='library'&&parts[1]==='missing';
const zipImportPage=root==='library'&&parts[1]==='import';
const organizePage=root==='library'&&id&&parts[2]==='organize';
const publicOverview=root==='public-domain'&&!id;
const booksPage=parts[1]==='books'&&['discover','library','files'].includes(root);
const discoveryOverview=!booksPage&&!id&&root==='discover';
const libraryOverview=!id&&root==='library'&&!zipImportPage&&parts.length===1;
const inlineIssuePage=root==='indexer'&&!parts[1]||Boolean(id&&['discover','public-domain'].includes(root)&&isGroup);
const requestedTitleSort=new URLSearchParams(location.search).get('sort');
const titleSorts=publicOverview?['issues','az','new','old']:['issues','added','new','old','year-new','year-old','az'];
const titleDefaultSort=titleSorts.includes(requestedTitleSort)?requestedTitleSort:(publicOverview?'issues':'added');
let data={issues:[],publications:[],sources:[],jobs:[],folder:'',root:''},query='',sort=discoveryOverview||publicOverview?titleDefaultSort:'new',matches=null,searchToken=0,timer,ready=false,decade='',remotePage=1,remoteResults=null,remoteBusy=false;
const link=(url,label,cls='')=>`<a class="btn ${cls}" href="${e(url)}">${label}</a>`;
const kinds={web:'Website',rss:'RSS feed',direct:'Direct PDF',raspberrypi:'Raspberry Pi archive',nested:'Nested archive',pdfmagaz:'PDFMagaz (catalog only)',freemagazinespdf:'Free Magazines PDF (catalog only)',publisher:'Publisher archive',publisher_nested:'Publisher issue pages',catalog_publisher:'Publisher archive',catalog_issue_index:'Curated issue index',nintendo_power_archive:'Unverified archive',unverified_archive_index:'Unverified archive',archive_metadata_only:'Unverified archive',public_archive:'Public-domain archive',modernist:'Modernist Journals'};
let signingIn=false;
async function api(url,method='GET',body,signal){const r=await fetch('/api'+url,{method,signal,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});if(r.status===401){if(!signingIn){signingIn=true;location.assign('/login')}throw Error('Sign in required')}if(!r.ok){const j=await r.json();const error=Error(typeof j.detail==='string'?j.detail:JSON.stringify(j.detail));error.status=r.status;throw error}return r.json()}
function toast(t){$('#toast').textContent=t;$('#toast').classList.add('show');clearTimeout(timer);timer=setTimeout(()=>$('#toast').classList.remove('show'),4500)}
async function act(fn){try{await fn();await refresh()}catch(err){toast(err.message)}}
function heading(k,t,sub,button=''){return `<div class="intro"><div><div class="eyebrow">${e(k)}</div><h1>${e(t)}</h1><p>${e(sub)}</p></div>${button}</div>`}
function empty(t){return `<div class="empty" style="grid-column:1/-1">${e(t)}</div>`}
function stat(label,n){return `<div class="stat"><span>${e(label)}</span><strong>${e(n)}</strong></div>`}
const isStarterMagazineArt=x=>typeof x==='string'&&/^\/static\/starter-magazine-covers\/(?:nasa-spinoff-2025|[a-f0-9]{24})\.webp$/.test(x);
function cover(i){return `<div class="cover">${i.image&&(isStarterMagazineArt(i.image)||/^(https?:\/\/|\/api\/cover\/)/.test(i.image))?`<img src="${e(i.image)}" alt="${e(i.publication+' '+i.title)} cover" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.display='none';this.nextElementSibling.style.display='flex'"><div class="placeholder" style="display:none">`:'<div class="placeholder">'}<small>PUBLICATION</small><div>${e(i.publication)}</div><small>${e(i.title)}</small></div>${i.downloaded?'<span class="pill">IN LIBRARY</span>':''}</div>`}
function magazineIssueDetail(i,back){
 const job=data.jobs.find(j=>j.issue_id===i.id&&active(j));
 const transferStatus=job?({queued:'Queued',downloading:'Downloading',processing:'Processing',paused:'Paused'})[job.status]:'';
 const status=i.downloaded?[i.pages>0?i.pages+' pages':'',i.size>0?fmt(i.size):''].filter(Boolean).join(' · '):i.catalog_only?'':transferStatus||'Available for download';
 const original=i.page&&!i.catalog_only&&/^https?:[/][/]/.test(i.page)?`<a class="issue-editorial__publisher" href="${e(i.page)}" target="_blank" rel="noopener noreferrer">Original archive / publisher <span aria-hidden="true">↗</span></a>`:'';
 return `<article class="issue-editorial" aria-labelledby="magazineIssueTitle"><nav class="issue-editorial__back" aria-label="Publication">${back}</nav>
 <div class="issue-editorial__layout"><div class="issue-editorial__art">${cover(i)}</div>
 <div class="issue-editorial__content"><div class="issue-editorial__publication">${e(i.publication)}</div><h1 id="magazineIssueTitle">${e(i.title)}</h1>
 <div class="issue-editorial__meta"><span>${e(i.date||'Date unavailable')}</span>${status?`<span>${e(status)}</span>`:''}${tags(i)}</div>
 ${i.description?`<p class="issue-editorial__description">${e(i.description)}</p>`:''}
 ${i.catalog_only&&!i.downloaded?`<p class="issue-editorial__description">Attach a publisher-authorized PDF to read this issue.</p>`:''}
 <div class="issue-editorial__actions">${issueAction(i)}${original}</div>
 ${i.rights||i.local_path?`<dl class="issue-editorial__details">${i.rights?`<div><dt>Public-domain metadata</dt><dd>${e(i.rights)}</dd></div>`:''}${i.local_path?`<div><dt>Saved location</dt><dd>${e(i.local_path)}</dd></div>`:''}</dl>`:''}
 </div></div></article>`;
}
function issueAction(i){const j=data.jobs.find(j=>j.issue_id===i.id&&active(j));return i.downloaded?link('/issues/'+i.id+'/read','Read','primary'):j?link('/downloads/'+j.id,j.total?Math.floor(j.received/j.total*100)+'%':e(j.status)):i.catalog_only?link('/issues/'+i.id+'/pdf','Attach PDF'):`<button onclick="queue(${i.id})">↓ Download</button>`}
function tags(i,hideFree=false){if(hideFree&&i.free&&!i.rights)return '';return `<span class="tags">${i.rights?'<span class="tag pd">Public Domain</span>':''}${i.free&&!hideFree?'<span class="tag free">Free</span>':''}${!i.free&&!i.rights?'<span class="tag unknown">'+(i.catalog_only?'Catalog only':'Unverified')+'</span>':''}</span>`}
function issueCard(i){return `<article class="mag"><a class="coverlink" href="/issues/${i.id}">${cover(i)}</a><h3><a href="/issues/${i.id}">${e(i.title)}</a></h3><p>${e(i.date||'Date unavailable')}</p>${tags(i)}<div class="actions">${issueAction(i)}${link('/issues/'+i.id,'Details')}</div></article>`}
function issueCoverChoices(items){
 const valid=x=>typeof x==='string'&&(isStarterMagazineArt(x)||/^https?:\/\//i.test(x)||/^\/api\/cover\/\d+$/.test(x));
 const newest=[...items].sort((a,b)=>(b.date||'').localeCompare(a.date||'')||Number(b.id)-Number(a.id));
 const urls=new Set();
 for(const item of newest){
  for(const url of [item.image,item.cover_backup])if(valid(url))urls.add(url);
  if(urls.size>=6)break;
 }
 return [...urls].slice(0,6);
}
function recoverCover(img){
 try{
  const rest=JSON.parse(img.dataset.coverQueue||'[]');
  if(rest.length){img.dataset.coverQueue=JSON.stringify(rest.slice(1));img.src=rest[0];return}
 }catch{}
 img.hidden=true;
 if(img.nextElementSibling)img.nextElementSibling.hidden=false;
 else if(img.closest('.source-catalog-art'))img.closest('.source-catalog-art').hidden=true;
}
function tileImage(urls,alt=''){
 if(!urls.length)return '';
 return '<img src="'+e(urls[0])+'" alt="'+e(alt)+'" loading="lazy" decoding="async" referrerpolicy="no-referrer" data-cover-queue="'+e(JSON.stringify(urls.slice(1)))+'" onerror="recoverCover(this)">';
}
function coverInitials(title){
 const words=title.match(/[\p{L}\p{N}]+/gu)||[];
 return (words.length>1?words.slice(0,2).map(w=>Array.from(w)[0]).join(''):Array.from(words[0]||'R').slice(0,2).join('')).toUpperCase();
}
function publicCatalogCover(url){
 return typeof url==='string'&&/^https:\/\/itsnoted\.github\.io\/RDM\/covers\/[a-z0-9-]+\.webp\?v=[a-f0-9]{12}$/.test(url)?url:'';
}
function magazineCatalogArt(x){
 const urls=[...new Set([x.curated_cover,...(x.issue_covers||[])].filter(Boolean))];
 if(x.cover_url&&!urls.includes(x.cover_url))urls.push(x.cover_url);
 const publicCover=publicCatalogCover(x.public_cover);
 if(publicCover&&!urls.includes(publicCover))urls.push(publicCover);
 if(x.preview_url&&!urls.includes(x.preview_url))urls.push(x.preview_url);
 const usePublic=Boolean(publicCover&&urls[0]===publicCover);
 const credit=usePublic?x.public_cover_credit:x.cover_credit;
 const creditLink=usePublic&&/^https:\/\/itsnoted\.github\.io\/RDM\/\?source=[a-z0-9-]+$/.test(x.public_cover_link||'')?x.public_cover_link:usePublic?'':x.cover_link;
 const img=tileImage(urls,x.name+(usePublic?' catalog cover':' issue cover'));
 const tone=(Array.from(x.key||x.name).reduce((n,c)=>(Math.imul(n,31)+c.codePointAt(0))>>>0,0)>>>0)%4;
 const fallback='<div class="magazine-catalog-cover-fallback tone-'+tone+'" aria-hidden="true" title="Catalog artwork, not an issue cover"'+(img?' hidden':'')+'><span>'+e(coverInitials(x.name))+'</span></div>';
 return '<figure class="source-catalog-art"><div>'+img+fallback+'</div>'+
  (credit&&creditLink?'<figcaption><a href="'+e(creditLink)+'" target="_blank" rel="noopener noreferrer">'+e(credit)+'</a></figcaption>':'')+'</figure>';
}
const titleCoverLink=url=>publicCatalogCover(url)||(typeof url==='string'&&/^\/api\/title-cover\/\d+$/.test(url)?url:'');
function discoverArt(items,mini=false,summary=null){
 const title=summary?.name||items[0]?.publication||'Untitled';
 const tint=Math.abs(Array.from(title).reduce((n,c)=>(Math.imul(n,31)+c.codePointAt(0))|0,0))%4;
 const publicCover=titleCoverLink(summary?.public_cover);
 const urls=[...new Set([publicCover,...(summary?.covers||issueCoverChoices(items))].filter(Boolean))];
 const img=tileImage(urls,title+(publicCover?' catalog cover':' issue cover'));
 return '<div class="discover-cover'+(mini?' discover-cover-mini':'')+'">'+img+'<div class="discover-cover-default tone-'+tint+'"'+(img?' hidden':'')+'><span class="rdm-cover-kicker">RDM / INDEX</span><b class="rdm-cover-mark" aria-hidden="true">'+e(coverInitials(title))+'</b><div class="rdm-cover-caption"><strong>'+e(title)+'</strong><small>No cover available</small></div></div></div>';
}
function discoverTitleCategories(issues,sources){
 const general='General Collections',bySource=new Map(sources.map(s=>[Number(s.id),s.category]));
 const picks=new Map();
 for(const issue of issues){
  if(issue.rights||!issue.publication_id)continue;
  const sid=Number(issue.source_id),category=bySource.get(sid);
  if(!category)continue;
  const old=picks.get(issue.publication_id),rank=category===general?1:0;
  if(!old||rank<old.rank||(rank===old.rank&&sid<old.sid))picks.set(issue.publication_id,{category,rank,sid});
 }
 return new Map([...picks].map(([id,v])=>[id,v.category]));
}
function discoverMeta(category,saved){
 return '<span class="discover-category">'+e(category||'General Collections')+'</span>'+(saved?'<span class="discover-saved"> · '+saved+' saved</span>':'');
}
function groupCard(items,category=''){let i=items.find(i=>i.image)||items[0], count=items.length, dest=base+'/'+i.publication_id;return `<article class="mag publication"><a class="coverlink" href="${dest}">${root==='discover'||publicOverview?discoverArt(items):cover(i)}<span class="issuecount">${count} issue${count===1?'':'s'}</span></a><h3><a href="${dest}">${e(i.publication)}</a></h3><p>${root==='discover'?discoverMeta(category,items.filter(x=>x.downloaded).length):publicOverview?(items.some(x=>x.downloaded)?items.filter(x=>x.downloaded).length+' saved':''):items.filter(x=>x.downloaded).length+' downloaded · '+count+' available'}</p>${publicOverview?'':tags({rights:items.some(x=>x.rights),free:items.some(x=>x.free),catalog_only:items.every(x=>x.catalog_only)},root==='discover')}${root==='discover'||publicOverview?'<a class="discover-browse" href="'+dest+'">'+pubIcon('read')+'<span>Browse issues</span></a>':link(dest,'Browse issues →')}</article>`}
const recentOnly = root==='discover' && !!id && new URLSearchParams(location.search).get('newer')==='1';
let libraryUpdates=new Map(), autoTitleSettings=null, autoDownloadPending=false;
const newerHref=pid=>'/discover/'+Number(pid)+'?newer=1';
function newerLabel(n){return n+' newer '+(n===1?'issue':'issues')}
function newerLink(pid){
 const n=libraryUpdates.get(pid)?.length||0;
 return n?'<a class="newer-link" href="'+newerHref(pid)+'">'+newerLabel(n)+' <span aria-hidden="true">›</span></a>':'';
}
function timestamp(value){
 if(!value)return 0;
 const v=String(value), n=Date.parse(v.includes('T')?v:v.replace(' ','T')+'Z');
 return Number.isFinite(n)?n:0;
}
function whenLocal(value){
 const time=timestamp(value);
 return time?new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'}).format(time):'';
}
function whenMarkup(value){
 const text=whenLocal(value);
 return text?'<time datetime="'+e(value)+'">'+e(text)+'</time>':'';
}
function transferAttribution(job){
 const via=job.origin==='automatic'?'Automatic':'Manual';
 const time=whenMarkup(job.completed_at);
 return '<span class="transfer-origin">'+via+'</span>'+(time?' <span class="transfer-when">· '+time+'</span>':'');
}
function whatsNew(c){
 libraryUpdates=MdmUpdates.find(data.issues);
 const byName=new Map(data.publications.map(p=>[p.id,p.name]));
 const titles=(data.newer_titles||Array.from(libraryUpdates,([pid,list])=>({pid,name:byName.get(pid)||list[0].publication,n:list.length}))).sort((a,b)=>a.name.localeCompare(b.name));
 const recent=data.jobs.filter(j=>j.status==='complete').slice().sort((a,b)=>timestamp(b.completed_at||b.created)-timestamp(a.completed_at||a.created)||b.id-a.id).slice(0,30);
 const newRows=titles.map(({pid,name,n})=>'<li><a class="update-title" href="'+newerHref(pid)+'">'+e(name)+'</a><span>'+newerLabel(n)+'</span><a href="'+newerHref(pid)+'">Browse <span aria-hidden="true">›</span></a></li>').join('');
 const downloadRows=recent.map(j=>'<li><a class="update-title" href="/downloads/'+Number(j.id)+'">'+e(j.publication+' · '+j.title)+'</a><span>'+transferAttribution(j)+'</span></li>').join('');
 c.innerHTML='<div class="publication-page whats-new"><div class="pub-heading"><div><h1>What’s New</h1><p class="publication-description">Newer issues for titles in your library and recent PDF downloads.</p></div><a href="/admin/settings#auto-downloads">Download settings <span aria-hidden="true">›</span></a></div><section class="update-section"><h2>Newer issues <span>'+titles.reduce((n,t)=>n+t.n,0)+'</span></h2><p>Compared with the issues you’ve already saved.</p>'+(newRows?'<ul class="update-list">'+newRows+'</ul>':'<p>No newer issues found for your library titles.</p>')+'</section><section class="update-section"><h2>Recent downloads</h2>'+(downloadRows?'<ul class="update-list download-updates">'+downloadRows+'</ul>':'<p>No completed downloads to show.</p>')+'<p><a href="/downloads">View download history <span aria-hidden="true">›</span></a></p></section></div>';
}
function autoSettingsBlock(){
 return '<section class="settings-subsection auto-settings" id="auto-downloads" aria-labelledby="automatic-downloads-title"><h3 id="automatic-downloads-title">Automatic downloads</h3><p>One switch for My Library. When enabled, a scheduled scan downloads future issues of titles with at least one saved PDF, where a publisher offers a free direct download. It does not grab back issues.</p><p id="daily-catalog-status"></p><div class="auto-global-row"><label class="auto-title-switch"><input id="auto-global-switch" type="checkbox" aria-label="Enable automatic downloads" onchange="toggleAutoDownload(this)" disabled><span>Enable automatic downloads</span></label><span id="auto-global-summary" role="status">Loading settings…</span></div></section>';
}
function scanStatus(){
 const el=$('#daily-catalog-status');if(!el)return;
 const run=data.daily_scan||{};
 const next=whenLocal(run.next_at), previous=whenLocal(run.completed_at||run.last_completed_at);
 el.textContent=run.running?'Catalog scan is running.':(previous?'Last scan: '+previous+'. ':'')+(next?'Next scan: '+next+'.':'Scans every six hours.');
}
function showAutoDownload(){
 const input=$('#auto-global-switch'), note=$('#auto-global-summary');if(!input||!note||!autoTitleSettings)return;
 const n=(autoTitleSettings.eligible_ids||[]).length;
 input.checked=!!autoTitleSettings.enabled;
 input.disabled=autoDownloadPending;
 note.textContent=(autoTitleSettings.enabled?'On':'Off')+' · '+n+' eligible library '+(n===1?'title':'titles');
}
async function loadAutoTitles(){
 scanStatus();
 try{autoTitleSettings=await api('/auto-downloads');showAutoDownload()}catch(err){const note=$('#auto-global-summary');if(note)note.textContent='Could not load automatic download settings.'}
}
async function toggleAutoDownload(input){
 if(autoDownloadPending||!autoTitleSettings)return;
 const enabled=input.checked;
 if(enabled&&!window.confirm('Enable automatic downloads for eligible titles in My Library? Existing back issues will not be queued.')){input.checked=false;return;}
 autoDownloadPending=true;input.disabled=true;
 try{
  autoTitleSettings=await api('/auto-downloads','PUT',{enabled});
  toast(enabled?'Automatic downloads enabled for My Library.':'Automatic downloads are off. Existing downloads were not canceled.');
 }catch(err){toast(err.message)}
 finally{autoDownloadPending=false;showAutoDownload()}
}
const optionalExtra=i=>/^\s*Optional extra:\s+/i.test(i.title||'');
function comparePublicationIssues(a,b,order,extrasLast){
 const group=extrasLast ? Number(optionalExtra(a))-Number(optionalExtra(b)) : 0;
 return group||(order==='az'?(a.publication+' '+a.title).localeCompare(b.publication+' '+b.title):order==='old'?a.date.localeCompare(b.date):b.date.localeCompare(a.date)||b.id-a.id);
}
function visibleIssues(){const recent=recentOnly?new Set((libraryUpdates.get(id)||[]).map(i=>i.id)):null;return data.issues.filter(i=>(root!=='library'||i.downloaded)&&(root!=='public-domain'||!!i.rights)&&(root!=='discover'||!i.rights)&&(!decade||(Number(i.date.slice(0,4))>=Number(decade)&&Number(i.date.slice(0,4))<Number(decade)+10))&&(!id||i.publication_id===id)&&(!recent||recent.has(i.id))&&(!query.trim()||(matches?matches.has(i.id):[i.publication,i.title,i.date,i.description].join(' ').toLowerCase().includes(query.trim().toLowerCase())))).sort((a,b)=>comparePublicationIssues(a,b,sort,!!id))}
function latestYear(issues){
 return issues.reduce((best,i)=>Math.max(best,Number(/^(\d{4})(?:$|-)/.exec(i.date||'')?.[1])||0),0);
}
function compareYears(a,b,mode){
 if(a===b)return 0;
 if(!a)return 1;
 if(!b)return -1;
 return mode==='year-old'?a-b:b-a;
}
function discoverTitleOrder(groups,mode){
 const rows=[...groups.values()];
 const byAdded=(a,b)=>Number(b[0].publication_id)-Number(a[0].publication_id);
 const byTitle=(a,b)=>a[0].publication.localeCompare(b[0].publication)||byAdded(a,b);
 if(mode==='issues')return rows.sort((a,b)=>b.length-a.length||byTitle(a,b));
 if(mode==='az')return rows.sort(byTitle);
 if(mode==='year-new'||mode==='year-old'){
  const years=new Map(rows.map(items=>[items,latestYear(items)]));
  return rows.sort((a,b)=>compareYears(years.get(a),years.get(b),mode)||byTitle(a,b));
 }
 if(mode==='new'||mode==='old'){
  const dates=new Map(rows.map(items=>[items,items.reduce((best,i)=>i.date&&(!best||(mode==='new'?i.date>best:i.date<best))?i.date:best,'')]));
  return rows.sort((a,b)=>{
   const x=dates.get(a),y=dates.get(b);
   return x&&y?(mode==='new'?y.localeCompare(x):x.localeCompare(y))||byAdded(a,b):x?-1:y?1:byAdded(a,b);
  });
 }
 return rows.sort(byAdded);
}
function renderCards(){if(!$('#cards'))return;if(libraryOverview){renderLibrarySummaries();return;}if(discoveryOverview){renderDiscoverSummaries();return;}if(root==='library'||recentOnly)libraryUpdates=MdmUpdates.find(data.issues);syncTitleBulk();const list=visibleIssues(),groups=new Map();for(const i of list){if(!groups.has(i.publication_id))groups.set(i.publication_id,[]);groups.get(i.publication_id).push(i)}if(root==='library'){
 const n=id?list.length:groups.size;
 const all=data.issues.filter(x=>x.downloaded&&(!id||x.publication_id===id));
 $('#resultTitle').textContent=n+' '+(id?(n===1?'issue':'issues'):(n===1?'publication':'publications'));
 $('#cards').innerHTML=(id?list.map(i=>libraryRow([i])):[...groups.values()].map(libraryRow)).join('')||'<li class="library-empty">'+(query?'No matches in your library.':'No downloaded issues yet.')+'</li>';
 $('#library-title-updates')?.replaceChildren(document.createRange().createContextualFragment(newerLink(id)));
 const savedLabel=all.length.toLocaleString()+' saved '+(all.length===1?'issue':'issues');
 const savedBytes=fmt(all.reduce((sum,i)=>sum+(i.size||0),0)).replaceAll(' ','\u00a0');
 $('#stats').textContent=all.length?savedLabel+' · '+savedBytes:savedLabel;
 return;
 }if(id){renderPublicationIssues(list);return;}$('#resultTitle').textContent=id?`${list.length} issues`:`${groups.size} magazine titles`;const cards=$('#cards'), discoverList=(root==='discover'||publicOverview)&&discoverMode==='list';if(root==='discover'||publicOverview){cards.classList.toggle('grid',!discoverList);cards.classList.toggle('discover-title-list',discoverList);if(discoverList)cards.setAttribute('role','list');else cards.removeAttribute('role')}const categories=root==='discover'?discoverTitleCategories(data.issues,data.sources):new Map();cards.innerHTML=(id?list.map(issueCard):((root==='discover'||publicOverview)?discoverTitleOrder(groups,sort):[...groups.values()]).map(items=>(discoverList?discoverTitleRow:groupCard)(items,categories.get(items[0].publication_id)))).join('')||empty(query?'No matching magazines.':root==='library'?'No downloaded magazines yet.':'Scan a source to discover magazines.');const saved=list.filter(i=>i.downloaded);if(publicOverview){$('#resultTitle').textContent=groups.size+' '+(groups.size===1?'title':'titles');return}if($('#gaps'))$('#gaps').innerHTML=id&&root==='public-domain'?gapNotice(list):'';if(root==='discover'){$('#resultTitle').textContent=query.trim()?(groups.size+' matching '+(groups.size===1?'title':'titles')):'Magazines';$('#stats').innerHTML=discoverTotals();return}$('#stats').innerHTML=stat(id?'Issues':'Magazine titles',id?list.length:groups.size)+stat('Downloaded',saved.length)+stat('Library size',fmt(saved.reduce((n,i)=>n+i.size,0)))}

const overviewPageSize=48;
let titleLimit=overviewPageSize, libraryQueryResult=null;
let libraryMissingCounts=null, libraryMissingRevision='', libraryMissingRequest=null, libraryMissingRetry=0;
function refreshLibraryMissingCounts(){
 const rev=JSON.stringify(['issues','sources','publications'].map(k=>data.revisions?.[k]));
 if(libraryMissingRevision===rev||libraryMissingRequest||Date.now()<libraryMissingRetry)return;
 libraryMissingRequest=api('/library/missing-counts').then(result=>{
  if(!Array.isArray(result.counts))throw new Error('Invalid library counts');
  libraryMissingCounts=new Map(result.counts.filter(pair=>Array.isArray(pair)&&pair.length===2&&
   Number.isSafeInteger(pair[0])&&pair[0]>0&&Number.isSafeInteger(pair[1])&&pair[1]>=0));
  libraryMissingRevision=rev;
  if(libraryOverview&&$('#cards'))renderLibrarySummaries();
 }).catch(()=>{libraryMissingRetry=Date.now()+30000}).finally(()=>{libraryMissingRequest=null});
}
function setTitleMore(n,shown=titleLimit){
 const more=$('#overviewMore');
 if(!more)return;
 more.hidden=n<=shown;
 more.textContent='Show '+Math.min(overviewPageSize,Math.max(0,n-shown))+' more · '+Math.min(n,shown).toLocaleString()+' of '+n.toLocaleString()+' shown';
}
async function showMoreTitles(){
 if(discoveryOverview&&discoverSummaries?.page){
  const more=$('#overviewMore');
  if(!more||more.disabled)return;
  const first=discoverSummaries.titles.length;
  more.disabled=true;
  try{
   await lookupIssues(searchToken,discoverSummaries.page+1);
   $('#cards')?.children[first]?.querySelector('a:not([tabindex="-1"])')?.focus({preventScroll:true});
  }finally{more.disabled=false}
  return;
 }
 const first=titleLimit;
 titleLimit+=overviewPageSize;
 renderCards();
 $('#cards')?.children[first]?.querySelector('a:not([tabindex="-1"])')?.focus({preventScroll:true});
}
function renderLibrarySummaries(){
 const snapshot=data.library_titles, cards=$('#cards');
 if(!snapshot)return;
 refreshLibraryMissingCounts();
 const order=$('#sort option[value="missing"]');
 if(order)order.disabled=!libraryMissingCounts;
 const results=query.trim()?libraryQueryResult:null;
 const rows=[...(results?.titles??(query.trim()?snapshot.titles.filter(t=>t.name.toLowerCase().includes(query.trim().toLowerCase())):snapshot.titles))];
 const byName=(a,b)=>a.name.localeCompare(b.name)||a.id-b.id;
 rows.sort((a,b)=>sort==='missing'?((libraryMissingCounts?.get(b.id)??-1)-(libraryMissingCounts?.get(a.id)??-1)||byName(a,b)):sort==='az'?byName(a,b):sort==='old'?
  a.oldest.localeCompare(b.oldest)||b.oldest_id-a.oldest_id: b.newest.localeCompare(a.newest)||b.newest_id-a.newest_id);
 $('#stats').textContent=snapshot.saved.toLocaleString()+' indexed '+(snapshot.saved===1?'PDF':'PDFs')+(snapshot.saved?' · '+fmt(snapshot.saved_bytes):'');
 $('#resultTitle').textContent=rows.length.toLocaleString()+' '+(rows.length===1?'publication':'publications');
 cards.innerHTML=rows.slice(0,titleLimit).map(t=>{
  const page='/library/'+Number(t.id), title=e(t.name);
  const missingCount=libraryMissingCounts?.get(t.id);
  const missing=Number.isSafeInteger(missingCount)?'<a class="library-missing-link" href="/library/missing?title='+Number(t.id)+'" aria-label="'+e(missingCount.toLocaleString()+' missing issues for '+t.name)+'">'+missingCount.toLocaleString()+' missing <span aria-hidden="true">›</span></a>':'';
  return '<li><a class="library-art" href="'+page+'" tabindex="-1" aria-hidden="true">'+libraryCover(t,t.name)+'</a><div class="library-row-text"><a class="library-title" href="'+page+'">'+title+'</a><div class="library-row-meta"><span>'+t.count.toLocaleString()+' indexed '+(t.count===1?'PDF':'PDFs')+' · '+fmt(t.size)+'</span>'+missing+'</div></div><a class="library-open" href="'+page+'" aria-label="Browse issues of '+title+'">Browse issues <span aria-hidden="true">›</span></a></li>';
 }).join('')||'<li class="library-empty">'+(query?'No matches in your library.':'No downloaded issues yet.')+'</li>';
 setTitleMore(rows.length);
}

const libraryViewKey='mdm-library-view';
let libraryMode='list';
try{if(localStorage.getItem(libraryViewKey)==='grid')libraryMode='grid'}catch{}
function setLibraryMode(mode){
 if(!['list','grid'].includes(mode))return;
 libraryMode=mode;
 try{localStorage.setItem(libraryViewKey,mode)}catch{}
 document.querySelectorAll('[data-library-mode]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.libraryMode===mode)));
 $('#cards')?.classList.toggle('library-grid',mode==='grid');
}
function libraryModeButtons(){
 return '<div class="library-modes" role="group" aria-label="Library layout">'+['list','grid'].map(mode=>'<button type="button" data-library-mode="'+mode+'" aria-pressed="'+(libraryMode===mode)+'" onclick="setLibraryMode(this.dataset.libraryMode)">'+(mode==='list'?'List':'Grid')+'</button>').join('')+'</div>';
}
function libraryCover(i,name,scheduled=false){
 const image=i.image&&/^(https?:\/\/|\/api\/(?:cover|title-cover)\/)/.test(i.image);
 const fallback='<span aria-hidden="true">'+e((name.match(/[A-Za-z0-9]/g)||['?']).slice(0,2).join('').toUpperCase())+'</span>';
 const art=scheduled?'<img data-rdm-cover="'+e(i.image)+'"'+(/^\/api\/cover\/\d+$/.test(i.cover_backup||'')?' data-rdm-cover-fallback="'+e(i.cover_backup)+'"':'')+' alt="" decoding="async" referrerpolicy="no-referrer">':'<img src="'+e(i.image)+'" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">';
 return '<span class="library-thumb" aria-hidden="true">'+fallback+(image?art:'')+'</span>';
}
function libraryRow(items){
 const first=items[0], i=items.find(x=>x.image)||first, grouped=!id;
 const title=grouped?first.publication:first.title, page=grouped?'/library/'+first.publication_id:'/issues/'+first.id, read='/issues/'+first.id+'/read';
 const summary=grouped?items.length+' saved '+(items.length===1?'issue':'issues')+' · '+fmt(items.reduce((total,x)=>total+(x.size||0),0)):[first.date,first.pages>0?first.pages+' pages':'',fmt(first.size)].filter(Boolean).join(' · ');
 return '<li><a class="library-art" href="'+(grouped?page:read)+'" tabindex="-1" aria-hidden="true">'+libraryCover(i,title)+'</a><div class="library-row-text"><a class="library-title" href="'+page+'">'+e(title)+'</a><span>'+e(summary)+'</span>'+(grouped?newerLink(first.publication_id):'')+'</div><a class="library-open" href="'+(grouped?page:read)+'" aria-label="'+e((grouped?'Browse issues of ':'Read ')+title)+'">'+(grouped?'Browse issues':'Read PDF')+' <span aria-hidden="true">›</span></a></li>';
}
function publicationDescription(p){
 const pencil='<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m14 6 4 4M4 20l4.4-1 11-11a2.8 2.8 0 0 0-4-4l-11 11L4 20z"/></svg>';
 const description=(p?.description||'');
 return '<div class="publication-description-edit"><p class="publication-description"'+(description?'':' style="display:none"')+'>'+e(description)+'</p><button type="button" class="pub-description-edit-button" aria-label="Edit magazine description" title="Edit magazine description" data-publication-id="'+Number(p.id)+'" onclick="openPublicationDescription(this)">'+pencil+'</button></div>';
}
function openPublicationDescription(button){
 const id=Number(button.dataset.publicationId),line=button.closest('.publication-description-edit'), summary=line.querySelector('.publication-description');
 const dialog=document.createElement('dialog');dialog.className='pub-description-dialog';dialog.setAttribute('aria-labelledby','pub-description-label');
 dialog.innerHTML='<form><h2 id="pub-description-label">Edit magazine description</h2><textarea aria-labelledby="pub-description-label" maxlength="1200" rows="5"></textarea><p>Clear the text to use the catalog description again.</p><p role="status" aria-live="polite"></p><div class="pub-description-actions"><button type="button" data-cancel-description>Cancel</button><button type="submit">Save</button></div></form>';
 const form=dialog.querySelector('form'),input=form.querySelector('textarea'),save=form.querySelector('[type="submit"]'),cancel=form.querySelector('[data-cancel-description]'),status=form.querySelector('[role="status"]');
 input.value=summary.textContent;let saving=false;
 cancel.addEventListener('click',()=>dialog.close());
 dialog.addEventListener('cancel',event=>{if(saving)event.preventDefault()});
 dialog.addEventListener('close',()=>{dialog.remove();button.focus({preventScroll:true})},{once:true});
 form.addEventListener('submit',async event=>{
  event.preventDefault();if(saving)return;saving=true;save.disabled=true;cancel.disabled=true;input.readOnly=true;status.textContent='';
  try{
   const result=await api('/publications/'+id+'/description','PATCH',{description:input.value});
   const description=result.description||'';summary.textContent=description;summary.style.display=description?'':'none';
   const publication=data.publications.find(p=>Number(p.id)===id);if(publication)publication.description=description;
   dialog.close();
  }catch(err){status.textContent=err.message||'Could not save the description.';}
  finally{saving=false;save.disabled=false;cancel.disabled=false;input.readOnly=false;}
 });
 document.body.append(dialog);dialog.showModal();input.focus();
}

let libraryCoverScanTimer;
function showLibraryCoverScanStatus(status){
 const button=$('#scanLibraryCovers'), message=$('#libraryCoverScanStatus');
 if(!button||!message)return;
 clearTimeout(libraryCoverScanTimer);
 const busy=status.state==='running', wasRunning=button.disabled;
 button.disabled=busy;
 if(busy){
  message.textContent=status.total?'Scanning titles: '+status.checked+' of '+status.total+' · '+status.added+' covers added':'Finding imported titles…';
  libraryCoverScanTimer=setTimeout(watchLibraryCoverScan,1600);
 }else if(status.state==='done'){
  message.textContent=status.added+' '+(status.added===1?'cover':'covers')+' added'+(status.existing?' · '+status.existing+' already had a cover':'')+(status.unavailable?' · '+status.unavailable+' had no readable PDF':'');
  if(wasRunning&&status.added)refresh().catch(()=>{});
 }else{
  message.textContent=status.state==='failed'?'The cover scan stopped. You can try again.':'';
 }
}
async function watchLibraryCoverScan(){
 if(!$('#scanLibraryCovers'))return;
 try{showLibraryCoverScanStatus(await api('/library/cover-scan'))}
 catch(err){if(!signingIn)$('#libraryCoverScanStatus').textContent=err.message}
}
async function startLibraryCoverScan(){
 const button=$('#scanLibraryCovers');if(!button||button.disabled)return;
 button.disabled=true;
 try{showLibraryCoverScanStatus(await api('/library/cover-scan','POST'))}
 catch(err){button.disabled=false;if(!signingIn)toast(err.message)}
}

function libraryShortcutIcon(name){return '<svg class="library-shortcut-icon" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+({
  new:'M12 6v6l4 2M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0 -18',
  missing:'M4 6h16v14H4zM3 3h18v3H3zM9 12h6',
  files:'M5 4h4l3 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1 -2 2H5a2 2 0 0 1 -2 -2V6a2 2 0 0 1 2 -2z',
  import:'M12 16V4m-4 4l4 -4l4 4M4 16v4h16v-4',
  scan:'M8 4H4v4m12 -4h4v4M4 16v4h4m12 -4v4h-4M8 12h8',
  add:'M12 5v14M5 12h14',
  organize:'M4 7h16M4 12h16M4 17h10',
  settings:'M4 8h16M4 16h16M9 5v6M15 13v6'
 })[name]+'"/></svg>';
}
function libraryShortcut(url,name,label){
 return '<a class="library-shortcut" href="'+e(url)+'">'+libraryShortcutIcon(name)+'<span>'+e(label)+'</span></a>';
}
function libraryLibraryActions(){
 const shortcut=libraryShortcut;
 return '<div class="library-overview-actions"><nav class="library-destinations" aria-label="My Library pages">'+
   shortcut('/whats-new','new','What’s New')+shortcut('/library/missing','missing','Missing')+shortcut('/files','files','Files')+
   '</nav><div class="library-maintenance" role="group" aria-label="Library tools">'+
   '<button class="library-shortcut" type="button" id="scanLibraryCovers" onclick="startLibraryCoverScan()">'+libraryShortcutIcon('scan')+'<span>Scan for covers</span></button></div></div>';
}
function libraryView(p){
 if(!id)return '<section class="library-page library-shared">'+RdmLibraryShell.header('magazines')+
  '<div class="library-context library-overview-context"><div id="stats" class="library-stats"></div>'+libraryLibraryActions()+'<p id="libraryCoverScanStatus" class="small" role="status"></p></div>'+
  '<div class="library-toolbar"><input class="search" id="search" type="search" aria-label="Search saved magazines" placeholder="Search magazines…" value="'+e(query)+'"><select id="sort" aria-label="Sort your library"><option value="new">Newest first</option><option value="old">Oldest first</option><option value="az">Title A–Z</option><option value="missing" disabled>Most missing</option></select></div>'+
  '<div class="library-resultbar"><h2 id="resultTitle" class="library-result"></h2>'+libraryModeButtons()+'</div><ul id="cards" class="library-list'+(libraryMode==='grid'?' library-grid':'')+'"></ul></section>';

 const addIssue='/issues/new?publication='+Number(id), organize='/library/'+Number(id)+'/organize';
 const settings='/admin/settings#auto-downloads';
 const nav='<nav class="library-overview-actions library-title-nav" aria-label="Magazine navigation">'+
  '<div class="library-destinations" role="group" aria-label="Browse the library">'+libraryShortcut('/whats-new','new','What’s New')+libraryShortcut('/files','files','View files')+'</div>'+
  '<div class="library-maintenance" role="group" aria-label="Manage this magazine">'+libraryShortcut(addIssue,'add','Add missing issue')+libraryShortcut(organize,'organize','Organize files')+libraryShortcut(settings,'settings','Automatic downloads')+'</div></nav>';
 return '<div class="library-page library-magazine-detail"><a class="library-back" href="/library">← My library</a><div class="library-head library-title-head"><div><div class="pub-title-identity">'+publicationTitleCover(p)+'<h1>'+e(p.name)+'</h1></div>'+(p?.import_category?'<p class="small">'+e(p.import_category)+'</p>':'')+publicationDescription(p)+'<div id="stats" class="library-stats"></div><div id="library-title-updates"></div></div></div>'+nav+''+'<div class="library-toolbar"><input class="search" id="search" type="search" aria-label="Search your library" placeholder="Search your library…" value="'+e(query)+'"><select id="sort" aria-label="Sort your library"><option value="new">Newest first</option><option value="old">Oldest first</option><option value="az">Title A–Z</option></select></div><div class="library-resultbar"><h2 id="resultTitle" class="library-result"></h2>'+libraryModeButtons()+'</div><ul id="cards" class="library-list'+(libraryMode==='grid'?' library-grid':'')+'"></ul></div>';
}
function renderLibraryMissing(c){
 if(c.querySelector('.library-missing-page'))return;
 const params=new URLSearchParams(location.search);
 const pid=/^\d{1,12}$/.test(params.get('title')||'')?Number(params.get('title')):0;
 const fromQuery=(params.get('q')||'').slice(0,100);
 const show=params.get('show')==='all'?'all':'missing';
 const back='/library/missing'+((show==='all'||fromQuery)?'?'+new URLSearchParams({show,q:fromQuery}):'');
 c.innerHTML='<section class="library-page library-missing-page"><a class="library-back" href="'+e(pid?back:'/library?tab=magazines')+'">← '+(pid?'All missing titles':'My Library')+'</a>'+
  '<h1 id="missing-heading">Missing</h1>'+ (pid?'<p class="missing-title-count" data-missing-title-count aria-live="polite" hidden></p>':'')+'<p>Compare your saved issues with issues already indexed from catalog sources you’ve added. Imported-only titles don’t appear here. Incomplete source listings may leave gaps.</p>'+
  (pid?'<div class="library-toolbar missing-title-tools"><label for="missing-extras">Issue type</label> <select id="missing-extras"><option value="regular">Regular issues</option><option value="extras">Optional extras</option></select><button type="button" class="primary missing-download-all" data-missing-download-all disabled><svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5l0 14"/><path d="M18 13l-6 6"/><path d="M6 13l6 6"/></svg><span>Download all</span></button></div><div class="missing-bulk-confirm" data-missing-bulk-confirm hidden><span data-missing-bulk-text></span><button type="button" data-missing-bulk-cancel>Cancel</button><button type="button" class="primary" data-missing-bulk-submit>Queue downloads</button></div>':
   '<div class="library-toolbar"><input id="missing-search" class="search" type="search" placeholder="Search catalog titles…" aria-label="Search catalog titles" maxlength="100"><select id="missing-filter" aria-label="Filter missing titles"><option value="missing">Titles with missing issues</option><option value="all">All indexed catalog titles</option></select></div>')+
  '<p class="small" data-missing-status role="status"></p><ul class="library-gap-rows"></ul><div class="library-gap-pager" aria-label="Missing pages"><button type="button" data-gap-prev>Previous</button><span></span><button type="button" data-gap-next>Next</button></div></section>';
 const page=c.querySelector('.library-missing-page'), status=page.querySelector('[data-missing-status]'), list=page.querySelector('.library-gap-rows');
 const search=page.querySelector('#missing-search'), filter=page.querySelector('#missing-filter'), extras=page.querySelector('#missing-extras');
 if(search)search.value=fromQuery;
 if(filter)filter.value=show;
 if(extras&&params.get('issues')==='extras')extras.value='extras';
 const pager=page.querySelector('.library-gap-pager'), prev=pager.querySelector('[data-gap-prev]'), next=pager.querySelector('[data-gap-next]');
 let pageNo=1, timer, controller;
 const bulk=page.querySelector('[data-missing-download-all]');
 const confirmBulk=page.querySelector('[data-missing-bulk-confirm]');
 const cancelBulk=page.querySelector('[data-missing-bulk-cancel]');
 const submitBulk=page.querySelector('[data-missing-bulk-submit]');
 let downloadable=0, bulkPending=false, allowAttachPdf=false;
 if(bulk){
  bulk.onclick=()=>{
   if(!downloadable||bulkPending)return;
   const label=extras.value==='extras'?'optional extras':'missing regular issues';
   confirmBulk.querySelector('[data-missing-bulk-text]').textContent='Queue '+downloadable.toLocaleString()+' '+label+' across all pages?';
   confirmBulk.hidden=false;cancelBulk.focus();
  };
  cancelBulk.onclick=()=>{confirmBulk.hidden=true;bulk.focus()};
  submitBulk.onclick=async()=>{
   if(!downloadable||bulkPending||confirmBulk.hidden)return;
   bulkPending=true;bulk.disabled=submitBulk.disabled=cancelBulk.disabled=extras.disabled=true;
   try{
    const r=await api('/library/missing/'+pid+'/download-all?'+new URLSearchParams({issues:extras.value,expected:downloadable}),'POST');
    toast(r.queued?r.queued.toLocaleString()+' downloads queued':'Nothing new to queue');
   }catch(error){toast(error.message)}
   finally{bulkPending=false;submitBulk.disabled=cancelBulk.disabled=extras.disabled=false;await load(pageNo);}
  };
 }
 const pendingDownloads=new Set();
 const queuedDownloads=new Map();
 const queuedLink=path=>'<a class="pub-text-action" href="'+path+'">'+pubIcon('queue')+'<span>Queued</span></a>';
 function missingAction(i){
  const id=Number(i.id);
  const attach=allowAttachPdf&&!i.queued&&!queuedDownloads.has(id)?'<a class="pub-text-action" href="/issues/new?'+e(new URLSearchParams({publication:pid,missing:id,extras:extras?.value==='extras'?'1':'0'}).toString())+'"><span>Attach PDF</span></a>':'';
  if(i.catalog_only)return attach||'<small>No PDF link</small>';
  if(queuedDownloads.has(id))return queuedLink('/downloads/'+queuedDownloads.get(id));
  if(i.queued)return queuedLink('/downloads');
  return '<button class="pub-text-action" type="button" data-missing-download="'+id+'" aria-label="Download '+e(i.title)+'"'+(pendingDownloads.has(id)?' disabled':'')+'>'+pubIcon('download')+'<span>'+(pendingDownloads.has(id)?'Queuing…':'Download')+'</span></button>'+attach;
 }
 list.addEventListener('click',async event=>{
  const button=event.target.closest('button[data-missing-download]');
  if(!button||!list.contains(button))return;
  const id=Number(button.dataset.missingDownload);
  if(!Number.isSafeInteger(id)||id<=0||pendingDownloads.has(id)||queuedDownloads.has(id))return;
  pendingDownloads.add(id);
  button.disabled=true;button.querySelector('span').textContent='Queuing…';
  try{
   const job=await api('/download/'+id,'POST');
   const jid=Number(job.id);
   if(!Number.isSafeInteger(jid)||jid<=0)throw new Error('Could not confirm that the download was queued.');
   queuedDownloads.set(id,jid);
   const current=list.querySelector('button[data-missing-download="'+id+'"]');
   if(current)current.parentElement.innerHTML=queuedLink('/downloads/'+jid);
   toast('Download queued');
   if(downloadable>0){downloadable--;if(bulk)bulk.disabled=bulkPending||!downloadable;}
   if(confirmBulk)confirmBulk.hidden=true;
  }catch(error){
   const current=list.querySelector('button[data-missing-download="'+id+'"]');
   if(current){current.disabled=false;current.querySelector('span').textContent='Download';}
   toast(error.message);
  }finally{pendingDownloads.delete(id);}
 });
 async function load(number=1){
  controller?.abort();
  const current=controller=new AbortController();
  status.textContent='Checking indexed issues…';
  if(bulk){confirmBulk.hidden=true;bulk.disabled=true;}
  prev.disabled=next.disabled=true;
  const q=search?.value.trim()||'', view=filter?.value||show;
  try{
   const r=await api('/library/missing?'+new URLSearchParams({pid,page:number,q,show:view,issues:extras?.value||'regular'}),'GET',undefined,current.signal);
   if(current!==controller||!page.isConnected)return;
   pageNo=r.page;
   if(r.title){
    page.querySelector('h1').textContent=r.title.name+' · Missing';
    const headlineCount=page.querySelector('[data-missing-title-count]');
    const missing=Number(r.title.missing)||0;
    headlineCount.textContent=missing.toLocaleString()+(missing===1?' issue missing':' issues missing');
    headlineCount.hidden=false;
    allowAttachPdf=r.attach_pdf===true;
    const extra=extras.value==='extras';
    const total=extra?r.title.extras:r.title.missing;
    downloadable=Number(r.downloadable)||0;bulk.disabled=bulkPending||!downloadable;
    status.textContent=extra?(total?total.toLocaleString()+' optional extras not saved':'No unsaved optional extras.'):
     downloadable?downloadable.toLocaleString()+' available to download':total?'No additional issues available to queue.':'';
    list.innerHTML=r.items.map(i=>'<li><div><strong><a href="/issues/'+Number(i.id)+'">'+e(i.title)+'</a></strong>'+
     (i.date?'<small>'+e(i.date)+'</small>':'')+'</div>'+
     '<div class="pub-action missing-issue-action">'+missingAction(i)+'</div></li>').join('');
   }else{
    status.textContent=r.total?r.total.toLocaleString()+' '+(r.total===1?'title':'titles'):'No indexed catalog titles match. If you just added a source, scan it in My Sources first.';
    list.innerHTML=r.titles.map(t=>{
     const href='/library/missing?'+new URLSearchParams({title:t.id,...(q?{q}:{}),...(view==='all'?{show:view}:{})});
     return '<li><div><strong><a href="'+e(href)+'">'+e(t.name)+'</a></strong><small>'+
      t.saved.toLocaleString()+' saved'+(t.extras?' · '+t.extras.toLocaleString()+' optional extras not saved':'')+'</small></div><a class="btn" href="'+e(href)+'">'+t.missing.toLocaleString()+' missing</a></li>';
    }).join('');
   }
   pager.hidden=r.pages<=1;pager.querySelector('span').textContent=r.page+' of '+r.pages;
   prev.disabled=r.page<=1;next.disabled=r.page>=r.pages;
  }catch(error){
   if(error.name!=='AbortError'&&current===controller&&page.isConnected)status.textContent=error.message;
  }
 }
 pager.hidden=true;
 prev.onclick=()=>void load(pageNo-1);
 next.onclick=()=>void load(pageNo+1);
 search?.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>load(),250);});
 filter?.addEventListener('change',()=>{clearTimeout(timer);void load();});
 extras?.addEventListener('change',()=>void load());
 void load();
}
function pubIcon(kind){
 const paths={info:'M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0m9 -4h.01M11 12h1v4m-1 0h2',check:'M5 12l4 4l10 -10',storage:'M4 6h16v12H4zM7 14h.01M10 14h7',download:'M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1 -1v-2m-13 -6l5 5l5 -5m-5 5V4',read:'M3 5a10 10 0 0 1 9 2a10 10 0 0 1 9 -2v14a10 10 0 0 0 -9 2a10 10 0 0 0 -9 -2zM12 7v14',attach:'M15 7l-6 6a2 2 0 1 0 3 3l7 -7a4 4 0 0 0 -6 -6l-8 8a6 6 0 0 0 8 8l7 -7',queue:'M12 8v4l3 3m-12 -3a9 9 0 1 0 18 0a9 9 0 1 0 -18 0'};
 return '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[kind]+'"/></svg>';
}
function pubIssueAction(i){
 const job=data.jobs.find(j=>j.issue_id===i.id&&active(j));
 const action=(path,icon,text)=>'<a class="pub-text-action" href="'+path+'">'+pubIcon(icon)+'<span>'+e(text)+'</span></a>';
 if(i.downloaded)return action('/issues/'+i.id+'/read','read','Read');
 if(job||inlineDownloadPending.has(i.id))return '<span class="pub-text-action" role="status">'+pubIcon('queue')+'<span>'+(job?'Queued':'Queuing…')+'</span></span>';
 if(i.catalog_only)return action('/issues/'+i.id+'/pdf','attach','Attach PDF');
 return '<button type="button" class="pub-text-action" aria-label="'+e('Download '+i.title)+'" data-inline-download="'+i.id+'" onclick="queueInlineIssue(this)">'+pubIcon('download')+'<span>Download</span></button>';
}
function publicationCatalogNotice(gap){
 if(!gap||!Number.isSafeInteger(gap.missing)||gap.missing<1||!Number.isSafeInteger(gap.source_id)||gap.source_id<1)return '';
 const count=gap.missing;
 return count.toLocaleString()+' more '+(count===1?'issue':'issues')+' in the catalog. <a href="/admin/sources/'+gap.source_id+'">Scan source</a>';
}
function publicationTitleCover(p){
 const url=titleCoverLink(p?.public_cover);
 return url?'<img class="pub-title-cover-image" src="'+e(url)+'" alt="'+e(p.name+' catalog cover')+'" width="96" height="128" decoding="async" referrerpolicy="no-referrer" onerror="this.parentElement.hidden=true">':'';
}
function renderPublicationTitleCover(p){
 const slot=$('#publicationTitleCover'), url=titleCoverLink(p?.public_cover);
 if(!slot||slot.dataset.coverUrl===url)return;
 slot.dataset.coverUrl=url;
 slot.innerHTML=publicationTitleCover(p);
 slot.hidden=!url;
}
function publicationView(p){
 const archived=root==='public-domain';
 const years=archived?Array.from(new Set(data.issues.filter(i=>i.publication_id===id&&i.rights&&/^(?:18|19|20)\d{2}/.test(i.date)).map(i=>Math.floor(Number(i.date.slice(0,4))/10)*10))).sort((a,b)=>b-a):[];
 const options=years.length?'<select id="decade" aria-label="Issue decade"><option value="">All decades</option>'+years.map(y=>'<option value="'+y+'">'+y+'s</option>').join('')+'</select>':'';
 return '<div class="publication-page"><a class="pub-back" href="'+base+'">← '+(archived?'Public domain':'Discover magazines')+'</a><div class="pub-heading"><div class="pub-title-identity"><div id="publicationTitleCover" class="pub-title-cover" hidden></div><div class="pub-title-copy"><h1>' +e(p.name)+'</h1>'+publicationDescription(p)+'<p id="pubSummary"></p></div></div>'+(recentOnly?'<a href="/discover/'+id+'">Show all issues <span aria-hidden="true">›</span></a>':'<button type="button" class="pub-text-action pub-bulk" id="titleBulk" onclick="bulk(this)">'+pubIcon('download')+'<span>Download All</span></button>')+'</div>'+
 (root==='discover'?'<p id="publicationCatalogNotice" class="pub-catalog-note" hidden></p>':'')+
 '<div class="pub-toolbar"><input type="search" class="search" id="search" aria-label="Search this title" placeholder="Search issues or PDF text…" value="'+e(query)+'">'+options+
 '<select id="sort" aria-label="Sort issues"><option value="new">Newest first</option><option value="old">Oldest first</option><option value="az">Title A–Z</option></select></div><h2 id="resultTitle" class="pub-result" hidden></h2><div id="gaps"></div><ul id="cards" class="pub-issues" aria-label="Issues"></ul></div>';
}
function publicationIssue(i,art){
 const href='/issues/'+i.id, picture=i.image&&/^(https?:\/\/|\/api\/cover\/)/.test(i.image);
 const icon='<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3v4a1 1 0 0 0 1 1h4m-5 -5H7a2 2 0 0 0 -2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2V8zM9 13h6m-6 4h6"/></svg>';
 return '<li><a class="pub-art" href="'+href+'" tabindex="-1" aria-hidden="true">'+(picture?libraryCover(i,i.title,true):art?'<span class="library-thumb">'+icon+'</span>':icon)+'</a><div class="pub-info"><a href="'+href+'" class="pub-issue-title">'+e(i.title)+'</a><div class="pub-info-line">'+(i.date&&!i.title.includes(i.date)?'<span>'+e(i.date)+'</span>':'')+tags(i)+'</div></div><div class="pub-action">'+pubIssueAction(i)+'</div></li>';
}
function renderPublicationIssues(list){
 renderPublicationTitleCover(data.publications.find(p=>p.id===id));
 const notice=$('#publicationCatalogNotice');
 if(notice){const html=publicationCatalogNotice(data.catalog_gap);if(notice.innerHTML!==html)notice.innerHTML=html;notice.hidden=!html;}
 const items=data.issues.filter(i=>i.publication_id===id&&(root==='public-domain'?!!i.rights:!i.rights));
 const saved=items.filter(i=>i.downloaded), art=items.length>0&&items.filter(i=>i.image&&/^(https?:\/\/|\/api\/cover\/)/.test(i.image)).length*2>=items.length;
 $('#pubSummary').textContent=items.length+' '+(items.length===1?'issue':'issues')+' · '+saved.length+' saved'+(saved.length?' · '+fmt(saved.reduce((n,i)=>n+(i.size||0),0)):'')+(root==='public-domain'?' · Public domain':'');
 const heading=$('#resultTitle'), filtered=query.trim()||decade;
 heading.hidden=!filtered&&!recentOnly;
 heading.textContent=recentOnly?newerLabel(list.length):list.length+' of '+items.length+' issues';
 const c=$('#cards');c.classList.toggle('pub-art-grid',root!=='discover'&&art);
 c.innerHTML=list.map(i=>publicationIssue(i,art)).join('')||'<li class="pub-empty">'+(filtered?'No matching issues.':recentOnly?'No newer issues are available for this title.':'No issues available yet.')+'</li>';
 RdmLibraryShell.watchDisplayCovers(c);
 if(root==='public-domain')$('#gaps').innerHTML=gapNotice(list);
}
const discoverModeKey=publicOverview?'rdm-public-domain-layout':'mdm-discover-layout';
let discoverMode='grid';
try{if(localStorage.getItem(discoverModeKey)==='list')discoverMode='list'}catch{}
function discoverModeControls(){
 return '<div class="discover-layout" role="group" aria-label="'+(publicOverview?'Public Domain':'Discover')+' layout">'+['grid','list'].map(mode=>'<button type="button" data-discover-mode="'+mode+'" aria-pressed="'+(discoverMode===mode)+'" onclick="setDiscoverMode(this.dataset.discoverMode)">'+(mode==='grid'?'Grid':'List')+'</button>').join('')+'</div>';
}
function setDiscoverMode(mode){
 if(!['grid','list'].includes(mode))return;
 discoverMode=mode;
 try{localStorage.setItem(discoverModeKey,mode)}catch{}
 document.querySelectorAll('[data-discover-mode]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.discoverMode===mode)));
 renderCards();
}
function discoverTitleRow(items,category){
 const first=items[0];
 const saved=items.filter(i=>i.downloaded).length, dest=base+'/'+Number(first.publication_id);
 return '<article role="listitem" class="discover-title-row"><a tabindex="-1" aria-hidden="true" href="'+dest+'">'+discoverArt(items,true)+'</a><div class="discover-title-text"><a href="'+dest+'">'+e(first.publication)+'</a><span>'+(publicOverview?'':'<span class="discover-category">'+e(category||'General Collections')+'</span> · ')+items.length+' '+(items.length===1?'issue':'issues')+(saved?' · '+saved+' saved':'')+'</span></div><a class="discover-browse" href="'+dest+'" aria-label="'+e('Browse issues of '+first.publication)+'">'+pubIcon('read')+'<span>Browse</span></a></article>';
}
const welcomePreviewKey='rdm-start-guide-preview';
let welcomePreview=new URLSearchParams(location.search).get('guide')==='1',guideDismissed=false;
try{
 if(welcomePreview)localStorage.setItem(welcomePreviewKey,'1');
 else welcomePreview=localStorage.getItem(welcomePreviewKey)==='1';
}catch{}
async function discoverStart(action){
 const panel=$('#discoverStart');
 if(!panel||panel.dataset.busy==='yes')return;
 panel.dataset.busy='yes';const buttons=panel.querySelectorAll('button');buttons.forEach(b=>b.disabled=true);
 try{
  if(action==='dismiss'){
   if(discoverSummaries?.show_starter_guide)await api('/discover/dismiss-start','POST');
   guideDismissed=true;welcomePreview=false;
   try{localStorage.removeItem(welcomePreviewKey)}catch{}
   const url=new URL(location.href);url.searchParams.delete('guide');history.replaceState(null,'',url);
   if(discoverSummaries){discoverSummaries.onboarding=false;discoverSummaries.show_starter_guide=false;}
   panel.hidden=true;$('#search')?.focus({preventScroll:true});return;
  }
  const result=await api('/discover/start','POST');
  if(discoverSummaries)discoverSummaries.onboarding=false;
  $('#discoverStartScan').hidden=true;
  const sources=$('#discoverStartSources');sources.hidden=false;sources.focus({preventScroll:true});
  toast(result.count?result.count+' starter sources queued. No downloads started.':'No starter sources need scanning.');
  await refresh();
 }catch(err){toast(err.message)}
 finally{delete panel.dataset.busy;buttons.forEach(b=>b.disabled=false);}
}
function discoverOverview(){
 const start=`<section class="discover-start" id="discoverStart" aria-labelledby="discoverStartTitle" hidden>
  <div class="discover-start-copy"><span class="discover-start-kicker">First steps</span><h2 id="discoverStartTitle">Start here</h2><p>Find something worth reading. Scan the starter sources to bring issues into Discover, or browse the catalog to choose your own. Nothing downloads until you choose it.</p></div>
  <div class="discover-start-actions"><button class="primary" type="button" id="discoverStartScan" onclick="discoverStart('scan')">Scan starter sources</button><a href="/admin/sources" id="discoverStartSources" hidden>View My Sources</a><a href="/admin/sources/catalog">Browse Catalog</a></div>
  <button type="button" class="discover-start-dismiss" onclick="discoverStart('dismiss')"><span aria-hidden="true">×</span> Dismiss</button></section>`;
 return RdmDiscover.overview({query,start,only:discoverTitlesOnly,controls:discoverModeControls(),options:[
  ['added','Recently added'],['issues','Most issues'],['new','Latest issue'],['old','Earliest issue'],
  ['year-new','Year: newest first'],['year-old','Year: oldest first'],['az','Title A–Z']
 ]});
}
let discoverSummaries=null;
function renderDiscoverSummaries(){
 const cards=$('#cards');
 if(!cards)return;
 const start=$('#discoverStart');
 if(start){
  const fresh=Boolean(discoverSummaries?.onboarding);
  start.hidden=guideDismissed||!(discoverSummaries?.show_starter_guide||welcomePreview);
  $('#discoverStartScan').hidden=!fresh;
  $('#discoverStartSources').hidden=fresh;
 }
 const list=discoverMode==='list';
 RdmDiscover.mode(cards,list);
 if(!discoverSummaries){delete cards.dataset.rdmPage;delete cards.dataset.rdmPages;delete cards.dataset.rdmMatches;cards.innerHTML=empty('Loading magazines…');return}
 cards.dataset.rdmPage=String(discoverSummaries.page||1);cards.dataset.rdmPages=String(discoverSummaries.pages||Math.max(1,Math.ceil((discoverSummaries.matches||discoverSummaries.titles.length)/overviewPageSize)));cards.dataset.rdmMatches=String(discoverSummaries.matches??discoverSummaries.titles.length);
 const rows=[...discoverSummaries.titles], added=(a,b)=>b.id-a.id;
 const title=(a,b)=>a.name.localeCompare(b.name)||added(a,b);
 if(!discoverSummaries.page)rows.sort((a,b)=>{
  if(sort==='issues')return b.count-a.count||title(a,b);
  if(sort==='az')return title(a,b);
  if(sort.startsWith('year-'))return compareYears(a.year,b.year,sort)||title(a,b);
  if(sort==='new'||sort==='old'){
   const x=sort==='new'?a.newest:a.oldest,y=sort==='new'?b.newest:b.oldest;
   return x&&y?(sort==='new'?y.localeCompare(x):x.localeCompare(y))||added(a,b):x?-1:y?1:added(a,b);
  }
  return added(a,b);
 });
 const found=discoverSummaries.matches??rows.length;
 $('#resultTitle').textContent=query.trim()?found+' matching '+(found===1?'title':'titles'):'Magazines';
 $('#stats').innerHTML=RdmDiscover.metrics(discoverSummaries.total,discoverSummaries.saved,fmt(discoverSummaries.saved_bytes));
 const pd='<span class="tag pd" title="Verified for the original issues in the United States">Public domain (U.S.)</span>';
 cards.innerHTML=(discoverSummaries.page?rows:rows.slice(0,titleLimit)).map(t=>RdmDiscover.card({url:'/discover/'+t.id,title:t.name,art:discoverArt([],list,t),
  list,count:t.count,saved:t.saved,category:t.category||'General Collections',
  detail:list&&t.public_domain_verified?' · '+pd:'',extra:t.public_domain_verified?'<span class="tags">'+pd+'</span>':tags(t,true)
 })).join('')||empty(query?'No matching magazines.':'Scan a source to discover magazines.');
 setTitleMore(found,discoverSummaries.page?rows.length:Math.min(titleLimit,rows.length));
}
function discoverTotals(){
 const titles=new Set(), saved=data.issues.filter(i=>i.downloaded);
 for(const i of data.issues){if(!i.rights&&i.publication_id)titles.add(i.publication_id)}
 const metrics=[['Titles',titles.size],['Issues Downloaded',saved.length],['Library size',fmt(saved.reduce((n,i)=>n+(Number(i.size)||0),0))]];
 return metrics.map(([label,value])=>'<div><dt>'+e(label)+'</dt><dd>'+e(typeof value==='number'?value.toLocaleString():value)+'</dd></div>').join('');
}
function publicDomainOverview(){
 const years=[...new Set(data.issues.filter(i=>i.rights&&/^\d{4}/.test(i.date)).map(i=>Math.floor(Number(i.date.slice(0,4))/10)*10))].sort((a,b)=>a-b);
 return `<div class="discover-overview public-domain-overview"><section class="discover-head pd-compact-head"><h1>Public Domain</h1><a class="btn pd-archive-link" href="/public-domain/search">Search archives</a></section><div class="toolbar discover-toolbar pd-toolbar"><input type="search" class="search" id="search" aria-label="Search public-domain titles" placeholder="Search titles or issues…" value="${e(query)}"><select id="decade" aria-label="Filter by decade"><option value="">All decades</option>${years.map(y=>`<option value="${y}">${y}s</option>`).join('')}</select><select id="sort" aria-label="Sort titles"><option value="issues">Most issues</option><option value="az">Title A–Z</option><option value="new">Latest issue</option><option value="old">Earliest issue</option></select></div><div class="discover-resultbar"><h2 id="resultTitle">Titles</h2>${discoverModeControls()}</div><div id="cards" class="grid"></div></div>`;
}
function groupView(){if(publicOverview)return publicDomainOverview();if(root==='discover'&&!id)return discoverOverview();const p=data.publications.find(x=>x.id===id);if(id&&!p)return empty('Publication not found.');if(root==='library')return libraryView(p);if(id)return publicationView(p);return (id?`<p class="back"><a href="${base}">← All ${root==='library'?'library titles':'magazines'}</a></p>`:'')+heading(root==='library'?'YOUR COLLECTION':'THE READING ROOM',id?p.name:root==='library'?'My library':root==='public-domain'?'Public domain':'Discover magazines',id?'Browse individual issues of this publication.':'Browse by publication. Select a cover to see its issues.',id&&root!=='library'?'<button class="primary" id="titleBulk" onclick="bulk(this)">↓ Download All</button>':root==='public-domain'&&!id?link('/public-domain/search','Search archives','primary'):id?'':link('/admin/sources','Manage sources'))+`<div class="stats" id="stats"></div><div class="toolbar"><input class="search" id="search" placeholder="Search titles, issues or PDF contents…" value="${e(query)}">${root==='public-domain'?`<select id="decade"><option value="">All decades</option>${Array.from(new Set(data.issues.filter(i=>i.rights&&i.date).map(i=>Math.floor(Number(i.date.slice(0,4))/10)*10))).filter(Number.isFinite).sort((a,b)=>b-a).map(y=>`<option value="${y}">${y}s</option>`).join('')}</select>`:''}<select id="sort"><option value="new">Newest first</option><option value="old">Oldest first</option><option value="az">Title A–Z</option></select></div><h2 id="resultTitle"></h2><div id="gaps"></div><div id="cards" class="grid"></div>`}
function removeDownloadControl(j,kind){
 const n=Number(j.id), label=e('Remove '+(j.title||kind+' download')+' from the download queue');
 return `<button type="button" class="queue-remove" data-transfer="cancel-${n}" aria-label="${label}" title="Remove from queue" onclick="removeDownload('${kind}',${n},this)"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V3h8v3m3 0-1 15H6L5 6m5 4v7m4-7v7"/></svg></button>`;
}
async function removeDownload(kind,id,button){
 if(button.disabled)return;
 button.disabled=true;
 try{
  const path='/jobs/';
  const result=await api(path+id+'/cancel','POST');
  await refresh();
  toast(result.cleanup_failed?'Removed from queue. The incomplete file could not be removed.':result.active_stopping?'Download is stopping.':'Removed from queue.');
 }catch(err){toast(err.message)}
 finally{button.disabled=false}
}
function magazineProgressMetrics(j){
 const received=Math.max(0,j.received||0), total=Math.max(0,j.total||0), speed=Math.max(0,j.speed||0);
 const fraction=total?Math.min(1,received/total):0;
 const eta=speed&&total?Math.max(0,Math.ceil((total-received)/speed)):null;
 const label=fmt(received)+(total?' / '+fmt(total)+' · '+Math.floor(fraction*100)+'%':'')
  +(speed?' · '+fmt(speed)+'/s':'')+(eta!==null?' · '+Math.floor(eta/60)+'m '+eta%60+'s left':'');
 return {label,fraction,total};
}
function paintMagazineProgress(j){
 const row=document.querySelector('[data-magazine-progress="'+j.id+'"]');
 if(!row||j.stopping)return;
 const stats=row.querySelector('[data-magazine-bytes]'), meter=row.querySelector('[data-magazine-meter]');
 if(!stats||!meter)return;
 const {label,fraction,total}=magazineProgressMetrics(j);
 if(stats.textContent!==label)stats.textContent=label;
 meter.classList.toggle('indeterminate',!total);
 meter.classList.toggle('resetting',fraction<Number(meter.dataset.fraction||0));
 meter.dataset.fraction=fraction;
 if(total){
  meter.setAttribute('aria-valuenow',String(Math.floor(fraction*100)));
  meter.style.setProperty('--download-fraction',fraction);
 }else{
  meter.removeAttribute('aria-valuenow');
  meter.style.removeProperty('--download-fraction');
 }
}
let liveMagazineProgress=null,liveMagazineProgressUnsupported=false;
function stopMagazineProgress(){
 if(liveMagazineProgress){liveMagazineProgress.close();liveMagazineProgress=null}
}
function paintMagazineSpeed(){
 const speed=$('[data-download-aggregate-speed]');
 if(speed)speed.textContent=fmt((data.active_jobs||[]).filter(active).reduce((n,j)=>n+(j.speed||0),0))+'/s';
}
function syncMagazineProgress(){
 if(root!=='downloads'||document.hidden||signingIn||!data.jobs.some(j=>j.status==='downloading'&&!j.stopping)){
  stopMagazineProgress();return;
 }
 if(liveMagazineProgress||liveMagazineProgressUnsupported||!window.EventSource)return;
 const stream=new window.EventSource('/api/jobs/progress');
 liveMagazineProgress=stream;
 stream.onmessage=event=>{
  if(liveMagazineProgress!==stream)return;
  let updates;
  try{updates=JSON.parse(event.data)}catch{return}
  if(!updates||typeof updates!=='object')return;
  for(const j of data.active_jobs||[]){
   const sample=updates[j.id];
   if(j.status!=='downloading'||j.stopping||!sample)continue;
   const {received,total,speed}=sample;
   if(![received,total,speed].every(v=>Number.isFinite(v)&&v>=0))continue;
   Object.assign(j,{received,total,speed});
   const visible=data.jobs.find(row=>row.id===j.id&&row.status==='downloading'&&!row.stopping);
   if(visible){Object.assign(visible,{received,total,speed});paintMagazineProgress(visible)}
  }
  paintMagazineSpeed();
 };
 stream.onerror=()=>{
  if(liveMagazineProgress===stream&&stream.readyState===2){
   liveMagazineProgressUnsupported=true;
   stopMagazineProgress();
  }
 };
}
function downloadRow(j,detail=false){
 const cooldown=!j.stopping&&j.status==='queued'&&Number(j.rate_limit_until)>Date.now()/1000;
 const status=j.stopping?'Stopping…':cooldown?'Rate limited':({queued:'Queued',downloading:'Downloading',processing:'Processing',complete:'Complete',cancelled:'Canceled',canceled:'Canceled',failed:'Failed',interrupted:'Interrupted'}[j.status]||j.status);
 const running=j.status==='downloading'||j.status==='processing';
 const meter=running&&!j.stopping?'<div class="magazine-transfer-meter" data-magazine-meter role="progressbar" aria-label="Transfer progress" aria-valuemin="0" aria-valuemax="100"><span></span></div>':'';
 const metrics=j.stopping?'':cooldown?'Retry after '+new Date(Number(j.rate_limit_until)*1000).toLocaleTimeString([], {hour:'numeric',minute:'2-digit'}):running?magazineProgressMetrics(j).label:j.received>0&&j.status!=='queued'?fmt(j.received):'';
 const action=j.stopping?'':active(j)?removeDownloadControl(j,'magazine'):j.status==='complete'?'<a data-transfer="read-'+j.id+'" href="/issues/'+j.issue_id+'/read">Read</a>':['failed','interrupted'].includes(j.status)?'<button data-transfer="retry-'+j.id+'" onclick="queue('+j.issue_id+')">Retry</button>':'';
 return '<li class="transfer-row'+(running?' transfer-running':'')+'" data-magazine-progress="'+j.id+'"><div class="transfer-issue">'+(detail?'<strong>':'<a data-transfer="job-'+j.id+'" href="/downloads/'+j.id+'">')+e(j.publication)+' · '+e(j.title)+(detail?'</strong>':'</a>')+'<div class="transfer-meta"><a data-transfer="issue-'+j.id+'" href="/issues/'+j.issue_id+'">Issue details</a>'+(detail?' <span>· '+e(j.destination)+'</span>':'')+' <span class="transfer-attribution">· '+transferAttribution(j)+'</span></div></div><div class="transfer-state"><span class="transfer-status '+(cooldown?'cooldown':running?'running':j.status==='complete'?'complete':j.error?'failed':'')+'">'+e(status)+'</span>'+(metrics?'<span class="transfer-size" data-magazine-bytes>'+e(metrics)+'</span>':'')+'</div><div class="transfer-action">'+action+'</div>'+meter+(j.error?'<p class="transfer-error">'+e(j.error)+'</p>':'')+'</li>';
}
const historyPending=new Set();
const clearableTransferStatuses=new Set(['complete','cancelled','canceled']);
function historyControls(history){
 const clear=history.some(j=>clearableTransferStatuses.has(j.status));
 const failed=history.some(j=>j.status==='failed');
 if(!clear&&!failed)return '';
 const button=(kind,label,handler,pending=kind)=>'<button type="button" class="transfer-clear" data-transfer="'+kind+'" onclick="'+handler+'" '+(historyPending.has(pending)?'disabled':'')+'>'+label+'</button>';
 return '<div class="transfer-history-actions">'+
  (failed?button('retry-failed','Retry failed','retryFailedHistory()','retry')+button('clear-failed','Clear failed',"clearHistory('failed')"):'')+
  (clear?button('clear-history','Clear history',"clearHistory('history')"):'')+'</div>';
}
async function retryFailedHistory(){
 if(historyPending.has('retry'))return;
 historyPending.add('retry');
 const selector='[data-transfer="retry-failed"]';
 const button=document.querySelector(selector);if(button)button.disabled=true;
 try{
  const result=await api('/jobs/retry-failed','POST');
  await refresh();
  toast(result.queued ? result.queued+' failed downloads queued again.' : 'No eligible failed downloads to retry.');
 }catch(err){toast(err.message)}
 finally{historyPending.delete('retry');const button=document.querySelector(selector);if(button)button.disabled=false}
}
async function clearHistory(kind){
 if(!['history','failed'].includes(kind))return;
 const action='clear-'+kind;
 if(historyPending.has(action))return;
 historyPending.add(action);
 const selector='[data-transfer="'+action+'"]', button=document.querySelector(selector);
 if(button)button.disabled=true;
 try{
  const result=await api('/jobs/'+action,'POST');
  await refresh();
  const label=kind==='history'?'Download history':'Failed downloads';
  toast(result.cleared ? label+' cleared. Files kept.' : 'No matching entries to clear.');
 }catch(err){toast(err.message)}
 finally{historyPending.delete(action);const button=document.querySelector(selector);if(button)button.disabled=false}
}
function queuePauseText(paused){
 const path=paused?'M8 5v14l11-7z':'M9 5v14m6-14v14';
 return '<button type="button" class="transfer-clear queue-pause" data-transfer="queue-pause" onclick="act(()=>api(\'/jobs/queue-pause\',\'POST\',{paused:'+!paused+'}))" title="'+(paused?'Resume processing queued downloads':'Running downloads finish; queued downloads wait')+'"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+path+'"/></svg><span>'+(paused?'Resume queue':'Pause queue')+'</span></button>';
}
let queueStopPending=false;
function stopQueueControl(count,stopping){
 return '<button type="button" class="transfer-clear queue-stop" data-transfer="stop-queue" onclick="stopAndClearQueue()" '+(!count||queueStopPending?'disabled':'')+'>'+(queueStopPending||(!count&&stopping)?'Stopping…':'Stop and clear queue')+'</button>';
}
async function stopAndClearQueue(){
 if(queueStopPending||!confirm('Stop current and queued magazine downloads? Incomplete files will be removed as they stop. Finished downloads and history will be kept.'))return;
 queueStopPending=true;
 downloadsView($('#content'));
 try{
  const result=await api('/jobs/stop-and-clear','POST');
  toast(result.cleanup_failed?'Queue cleared. Some incomplete files could not be removed.':result.active_stopping?'Queued items cleared. Active downloads are stopping.':result.stopped?'Queue cleared.':'No downloads were queued or running.');
  // Do not reuse a queue snapshot started before the server accepted Stop.
  await Promise.allSettled([refreshing].filter(Boolean));
  await Promise.allSettled([refresh()]);
 }catch(err){toast(err.message)}
 finally{queueStopPending=false;downloadsView($('#content'))}
}
const downloadPageSize=30, downloadViewCache=new WeakMap(), downloadMarkupCache=new WeakMap();
function downloadJobKey(j){return 'm'+j.id}
function downloadJobMarkup(j,detail=false){return downloadRow(j,detail)}
function downloadText(node,value){const text=String(value);if(node.textContent!==text)node.textContent=text}
function downloadHTML(node,value){
 if(downloadMarkupCache.get(node)===value)return;
 node.innerHTML=value;
 downloadMarkupCache.set(node,value);
}
function downloadHidden(node,on){
 const hidden=Boolean(on);
 if(node.hidden!==hidden)node.hidden=hidden;
 const display=hidden?'none':'';
 if(node.style.display!==display)node.style.display=display;
}
function downloadRowNode(html){
 const template=document.createElement('template');
 template.innerHTML=html;
 return template.content.firstElementChild;
}
function updateDownloadRow(row,j,detail){
 // Measured magazine bytes are painted separately without touching the meter DOM.
 const key=JSON.stringify([j.status,j.stopping,j.title,j.publication,j.issue_id,j.destination,j.origin,
  j.completed_at,j.error,j.rate_limit_until]);
 if(row.dataset.downloadState===key)return;
 const next=downloadRowNode(downloadJobMarkup(j,detail));
 row.dataset.downloadState=key;
 row.className=next.className;
 for(const selector of ['.transfer-issue','.transfer-state','.transfer-action','[data-magazine-meter],progress','.transfer-error']){
  const from=row.querySelector(selector), to=next.querySelector(selector);
  if(from&&to){
   if(from.matches('[data-magazine-meter]'))continue;
   if(from.tagName==='PROGRESS'){
    for(const attr of ['max','value']){
     if(to.hasAttribute(attr))from.setAttribute(attr,to.getAttribute(attr));
     else from.removeAttribute(attr);
    }
   }else if(from.innerHTML!==to.innerHTML)from.innerHTML=to.innerHTML;
  }else if(from)from.remove();
  else if(to)row.append(to);
 }
}
function mountDownloadRows(list,jobs,detail=false){
 const wanted=new Set(jobs.map(downloadJobKey));
 const old=new Map();
 for(const el of [...list.children]){
  if(wanted.has(el.dataset.downloadKey))old.set(el.dataset.downloadKey,el);
  else el.remove();
 }
 let cursor=list.firstElementChild;
 for(const job of jobs){
  const key=downloadJobKey(job);
  let row=old.get(key);
  if(!row){row=downloadRowNode(downloadJobMarkup(job,detail));row.dataset.downloadKey=key;}
  else updateDownloadRow(row,job,detail);
  if(row!==cursor)list.insertBefore(row,cursor);
  cursor=row.nextElementSibling;
  if(job.status==='downloading'||job.status==='processing')paintMagazineProgress(job);
 }
 downloadHidden(list,!jobs.length);
}
function transferPagerMarkup(kind,label){
 return '<nav class="transfer-history-actions" aria-label="'+label+' pages" data-download-part="'+kind+'-pager" hidden>'+
  '<button type="button" class="transfer-clear" data-transfer="'+kind+'-prev" onclick="changeDownloadPage(\''+kind+'\',-1)">Previous</button>'+
  '<span class="transfer-meta" data-download-part="'+kind+'-range"></span>'+
  '<button type="button" class="transfer-clear" data-transfer="'+kind+'-next" onclick="changeDownloadPage(\''+kind+'\',1)">Next</button></nav>';
}
function changeDownloadPage(kind,delta){
 const c=$('#content'), view=downloadViewCache.get(c);
 if(!view||!['waiting','history'].includes(kind))return;
 view.pages[kind]=Math.max(0,view.pages[kind]+delta);
 downloadsView(c);
}
function drawTransferPage(view,kind,jobs){
 const last=Math.max(0,Math.ceil(jobs.length/downloadPageSize)-1);
 const page=view.pages[kind]=Math.min(last,view.pages[kind]);
 const offset=page*downloadPageSize, part=view.part;
 const rows=jobs.slice(offset,offset+downloadPageSize);
 const list=part(kind+'-list'), pager=part(kind+'-pager');
 downloadHidden(list,!rows.length);
 downloadHTML(list,rows.map(j=>downloadJobMarkup(j)).join(''));
 downloadHidden(pager,!last);
 downloadText(part(kind+'-range'),jobs.length?(offset+1)+'–'+(offset+rows.length)+' of '+jobs.length.toLocaleString():'0 items');
 pager.querySelector('[data-transfer="'+kind+'-prev"]').disabled=page===0;
 pager.querySelector('[data-transfer="'+kind+'-next"]').disabled=page===last;
}
function downloadsView(c){
 const focused=document.activeElement, focus=c.contains(focused)?focused.dataset.transfer:null;
 let view=downloadViewCache.get(c);
 if(!view||!c.contains(view.page)){
  const detail='<a href="/downloads" class="transfer-back">← All downloads</a><h1>Download details</h1>'+
   '<ul class="transfer-list" data-download-part="active-list"></ul><p class="transfer-empty" data-download-part="empty-active">Download not found.</p>';
  const main='<div class="transfer-head"><h1>Downloads</h1><dl aria-label="Transfer summary">'+
   '<div><dt>Active</dt><dd data-download-part="active-total"></dd></div><div><dt>Queued</dt><dd data-download-part="waiting-total"></dd></div>'+
   '<div><dt>Speed</dt><dd data-download-aggregate-speed></dd></div></dl></div>'+
   '<section class="transfer-section"><div class="transfer-section-head"><h2>Current downloads <span data-download-part="active-count"></span></h2>'+
   '<div class="transfer-queue-actions" data-download-part="queue-actions"></div></div>'+
   '<p class="transfer-empty" data-download-part="empty-active"></p><ul class="transfer-list" data-download-part="active-list"></ul>'+
   '<p class="transfer-empty" role="status" data-download-part="stopping"></p><p class="transfer-empty" data-download-part="paused"></p></section>'+
   '<section class="transfer-section" data-download-part="waiting-section"><div class="transfer-section-head"><h2>Waiting <span data-download-part="waiting-count"></span></h2>'+
   transferPagerMarkup('waiting','Waiting queue')+'</div><ul class="transfer-list" data-download-part="waiting-list"></ul></section>'+
   '<section class="transfer-section"><div class="transfer-section-head"><h2>Download history <span data-download-part="history-count"></span></h2>'+
   '<div data-download-part="history-actions"></div></div>'+transferPagerMarkup('history','Download history')+
   '<ul class="transfer-list" data-download-part="history-list"></ul><p class="transfer-empty" data-download-part="empty-history">No download history to show.</p></section>';
  c.innerHTML='<div class="transfer-page">'+(id?detail:main)+'</div>';
  const page=c.firstElementChild;
  const parts=new Map([...page.querySelectorAll('[data-download-part]')].map(n=>[n.dataset.downloadPart,n]));
  view={page,pages:{waiting:0,history:0},part:name=>parts.get(name)};
  downloadViewCache.set(c,view);
 }
 const part=view.part;
 if(id){
  const item=data.jobs.find(j=>j.id===id);
  mountDownloadRows(part('active-list'),item?[item]:[],true);
  downloadHidden(part('empty-active'),item);
 }else{
  const all=data.jobs;
  const stamp=new Map(all.map(j=>[j,typeof j.created==='number'?j.created*1000:Date.parse(String(j.created||'').replace(' ','T')+'Z')||0]));
  const order=(x,y)=>stamp.get(x)-stamp.get(y)||x.id-y.id;
  const activeJobs=all.filter(active), running=activeJobs.filter(j=>j.status!=='queued').sort(order), waiting=activeJobs.filter(j=>j.status==='queued').sort(order);
  const activeKeys=new Set(activeJobs.map(downloadJobKey));
  const history=all.filter(j=>!active(j)&&!activeKeys.has(downloadJobKey(j))).sort((x,y)=>order(y,x));
  const stopping=activeJobs.filter(j=>j.stopping).length;
  for(const [key,total] of [['active-total',running.length],['waiting-total',waiting.length],['active-count',activeJobs.length],['waiting-count',waiting.length],['history-count',history.length]])downloadText(part(key),total.toLocaleString());
  downloadHTML(part('queue-actions'),queuePauseText(!!data.download_paused)+stopQueueControl(activeJobs.length-stopping,stopping));
  downloadHTML(part('history-actions'),historyControls(history));
  mountDownloadRows(part('active-list'),running);
  downloadHidden(part('empty-active'),running.length);
  downloadText(part('empty-active'),waiting.length?'Nothing downloading now.':data.download_paused?'Queue paused.':'Nothing downloading or queued.');
  downloadHidden(part('stopping'),!stopping);
  if(stopping)downloadText(part('stopping'),'Stopping '+stopping+' '+(stopping===1?'download':'downloads')+'. Incomplete files will be removed when the workers stop.');
  downloadHidden(part('paused'),!(data.download_paused&&activeJobs.length));
  if(!part('paused').hidden)downloadText(part('paused'),'Queue paused. Active downloads can finish; no new ones will start.');
  downloadHidden(part('waiting-section'),!waiting.length);
  drawTransferPage(view,'waiting',waiting);
  drawTransferPage(view,'history',history);
  downloadHidden(part('empty-history'),history.length);
  paintMagazineSpeed();
 }
 if(focus&&(!focused.isConnected||focused.disabled)){
  const buttons=[...c.querySelectorAll('[data-transfer]')];
  const restored=buttons.find(b=>b.dataset.transfer===focus&&!b.disabled);
  const fallback=/^(waiting|history)-(prev|next)$/.test(focus)?buttons.find(b=>b.dataset.transfer===focus.replace(/(prev|next)$/,x=>x==='prev'?'next':'prev')&&!b.disabled):null;
  (restored||fallback)?.focus({preventScroll:true});
 }
 syncMagazineProgress();
}

function sourceIcon(kind){
 const paths={add:'M12 5v14m-7 -7h14',scan:'M20 11a8 8 0 1 0 -2 6m2 -12v6h-6',link:'M13 5h6v6m0 -6l-9 9M10 5H5v14h14v-5',details:'M9 6l6 6l-6 6',disable:'M9 5v14m6-14v14',enable:'M8 5v14l11-7z'};
 return '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[kind]+'"/></svg>';
}
let sourceFilter='', sourceCategory='', sourceStatusMode='';
function sourceHasError(source){return source.enabled!==0&&/^(?:Error:|No matching|Scan interrupted)/i.test(source.status||'')}
function sourceCategoryOptions(){return (data.source_categories||[]).map(c=>'<option value="'+e(c)+'">'+e(c)+'</option>').join('')}
function applySourceFilter(){
 const input=$('#source-filter');if(!input)return;
 sourceFilter=input.value;
 const tokens=sourceFilter.normalize('NFKD').replace(/\p{Diacritic}/gu,'').toLowerCase().trim().split(/\s+/).filter(Boolean);
 let n=0;
 for(const row of document.querySelectorAll('.source-list [data-source-search]')){
  const found=(sourceStatusMode!=='errors-only'||row.dataset.sourceError==='true')&&(!sourceCategory||sourceCategory===row.dataset.sourceCategory)&&tokens.every(t=>row.dataset.sourceSearch.includes(t));
  row.hidden=!found;if(found)n++;
 }
 const status=$('#source-filter-count'), note=n+' of '+data.sources.length+' '+(data.sources.length===1?'source':'sources');
 if(status.textContent!==note)status.textContent=note;
 $('#source-filter-empty').hidden=n!==0||data.sources.length===0;
}
function renderSourceList(c){
 const focused=['source-filter','source-category-filter','source-status-mode'].includes(document.activeElement?.id)?document.activeElement.id:'';
 c.innerHTML=sourcesList();
 const input=$('#source-filter');
 input.addEventListener('input',applySourceFilter);
 const category=$('#source-category-filter');
 category.value=sourceCategory;category.addEventListener('change',()=>{sourceCategory=category.value;applySourceFilter()});
 const mode=$('#source-status-mode');
 mode.value=sourceStatusMode;mode.addEventListener('change',()=>{sourceStatusMode=mode.value;renderSourceList(c)});
 if(focused)document.getElementById(focused)?.focus({preventScroll:true});
 applySourceFilter();
}
function sourceEnabledAction(s){
 const enabled=s.enabled!==0, label=enabled?'Disable':'Enable';
 return '<button type="button" class="source-text source-toggle" aria-label="'+e(label+' '+s.name)+'" onclick="toggleSource('+s.id+','+!enabled+')">'+sourceIcon(enabled?'disable':'enable')+'<span>'+label+'</span></button>';
}
function toggleSource(id,enabled){act(async()=>{await api('/sources/'+id+'/enabled','PUT',{enabled});toast(enabled?'Source enabled.':'Source disabled. Existing issues and downloads are kept.');});}
function sourcesList(){
 const counts=new Map(data.source_counts.map(row=>[row.source_id,row.n]));
 const sourceCount=data.sources.length;
 const issueCount=data.sources.reduce((total,source)=>total+(counts.get(source.id)||0),0);
 const summary='<strong>'+issueCount.toLocaleString()+'</strong> cataloged '+(issueCount===1?'issue':'issues')+' across <strong>'+sourceCount.toLocaleString()+'</strong> configured '+(sourceCount===1?'source':'sources');
 const scanBatch=data.source_scan_batch;
 const scanMessage=scanBatch?.total?'<p class="source-list-note" role="status">'+scanBatch.finished.toLocaleString()+' of '+scanBatch.total.toLocaleString()+' sources finished'+(scanBatch.failed?' · '+scanBatch.failed+' failed':'')+(scanBatch.disabled?' · '+scanBatch.disabled+' disabled':'')+'</p>':'';
 const enabled=!scanBatch?.pending&&data.sources.some(s=>s.enabled!==0&&!['direct','freemagazinespdf','pdfmagaz','archive_metadata_only'].includes(s.kind)&&!['Queued','Scanning'].includes(s.status));
 const scanRank=s=>s.status==='Scanning'?0:s.status==='Queued'?1:2;
 const rows=[...data.sources].sort((a,b)=>(sourceStatusMode==='errors-first'?Number(sourceHasError(b))-Number(sourceHasError(a)):0)||scanRank(a)-scanRank(b)||b.id-a.id).map(s=>{
  const busy=['Queued','Scanning'].includes(s.status), failed=sourceHasError(s);
  let host='';try{host=new URL(s.url).hostname}catch{}
  const n=counts.get(s.id)||0;
  const manual=s.kind==='direct'||s.enabled===0?'':'<button type="button" class="source-text" '+(busy?'disabled ':'')+'aria-label="'+e(busy?s.status+' '+s.name:'Scan '+s.name)+'" onclick="act(()=>api(\'/sources/'+s.id+'/scan\',\'POST\'))">'+sourceIcon('scan')+'<span>'+e(busy?s.status:'Scan')+'</span></button>';
  const searchable=[s.name,s.url,s.category,kinds[s.kind]||s.kind].join(' ').normalize('NFKD').replace(/\p{Diacritic}/gu,'').toLowerCase();
  return '<li data-source-error="'+failed+'" data-source-search="'+e(searchable)+'" data-source-category="'+e(s.category)+'"><div class="source-list-name"><a href="/admin/sources/'+s.id+'">'+e(s.name)+'</a><small>'+e(s.category||kinds[s.kind]||s.kind)+(host?' · '+e(host):'')+'</small></div><div class="source-list-count">'+n+' '+(n===1?'issue':'issues')+'</div><div class="source-list-status"><span class="'+(s.enabled===0?'source-disabled':failed?'source-failed':busy?'source-busy':'')+'">'+e(s.enabled===0?(busy?'Disabled · finishing scan':'Disabled'):s.status)+'</span>'+(s.last_scan?'<small>Last scan '+e(s.last_scan)+'</small>':'')+'</div><div class="source-list-actions">'+manual+sourceEnabledAction(s)+'<a class="source-text source-detail-link" aria-label="'+e('Details for '+s.name)+'" href="/admin/sources/'+s.id+'">'+sourceIcon('details')+'<span>Details</span></a></div></li>';
 }).join('');
 return '<div class="source-list-page">'+RdmLibraryShell.header('magazines','sources')+'<div class="source-list-header sources-shared-tools"><div><p id="sources-insight">'+summary+'</p></div><div class="source-list-actions"><button type="button" class="source-text" '+(enabled?'':'disabled ')+' onclick="act(async()=>{const r=await api(\'/sources/scan-all\',\'POST\');toast(r.running?\'Scan all is already running.\':r.count+\' sources queued\')})">'+sourceIcon('scan')+'<span>Scan all</span></button><a class="source-text" href="/admin/sources/new">'+sourceIcon('add')+'<span>Add source</span></a><a class="source-text" href="/admin/sources/catalog">Browse Catalog</a></div></div><div class="source-filter-row"><input class="search" id="source-filter" type="search" aria-label="Search sources" placeholder="Search sources…" autocomplete="off" value="'+e(sourceFilter)+'"><select id="source-category-filter" aria-label="Filter by category"><option value="">All categories</option>'+sourceCategoryOptions()+'</select><select id="source-status-mode" aria-label="Sort or filter by source status"><option value="">Default order</option><option value="errors-first">Errors first</option><option value="errors-only">Errors only</option></select><span id="source-filter-count" role="status"></span></div><p class="source-list-note">Scans look for issues without downloading them. Scan all skips disabled and catalog-only sources. Use Scan on an Archive metadata source to refresh it individually.</p>'+scanMessage+'<ul class="source-list" aria-label="Configured magazine sources">'+(rows||'<li>No sources configured.</li>')+'</ul><p id="source-filter-empty" class="source-list-note" hidden>No sources match these filters.</p></div>';
}
function catalogOverviewTotals(items){
 const titleKeys=new Set();
 let issues=0,unknown=false,partial=false;
 const titleKey=name=>typeof name==='string'?name.normalize('NFKC').trim().replace(/\s+/g,' ').toLowerCase():'';
 for(const item of items){
  const count=Number.isSafeInteger(item.issue_count)&&item.issue_count>=0?item.issue_count:null;
  if(count===null)unknown=true;
  else issues+=count;
  const names=Array.isArray(item.titles)?item.titles:[];
  const archive=item.kind==='public_archive'||item.kind==='modernist';
  const named=names.map(t=>titleKey(t?.name)).filter(Boolean);
  if(archive){
   const namedIssues=names.reduce((n,t)=>n+(Number.isSafeInteger(t?.issue_count)&&t.issue_count>=0?t.issue_count:0),0);
   if(!named.length||count===null||namedIssues<count)partial=true;
  }else if(!named.length){
   const fallback=titleKey(item.name);
   if(fallback)named.push(fallback);
  }
  for(const name of named)titleKeys.add(name);
 }
 return {issues,titles:titleKeys.size,unknown,partial};
}
function catalogOverviewSummary(items, official){
 const {issues,unknown}=catalogOverviewTotals(items);
 const available=items.length, added=items.filter(item=>item.configured_id).length;
 const inApp='<strong>'+available.toLocaleString()+'</strong> magazine sources in RDM · <strong>'+added.toLocaleString()+'</strong> added';
 const directory=Number.isSafeInteger(official?.magazines)
  ?'<br><a href="https://itsnoted.github.io/RDM/" target="_blank" rel="noopener noreferrer">Public directory</a>: '+official.magazines.toLocaleString()+' magazine titles'+(official.magazines>available?' (includes listings you can’t add in RDM)':'')
  :'';
 return inApp+' · '+issues.toLocaleString()+' '+(unknown?'known ':'')+'issues'+directory;
}
async function renderSourceCatalog(c,restore={}){
 if(c.querySelector('.source-pack-page'))return;
 let layout='grid';
 try{if(localStorage.getItem('rdm-source-catalog-layout')==='list')layout='list'}catch{}
 const icon=(k)=>{
  const paths={grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',list:'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01'};
  return '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[k]+'"/></svg>';
 };
 c.innerHTML=`<section class="source-pack-page" aria-labelledby="source-pack-title">
  <a class="source-detail-back" href="/admin/sources">← All sources</a>
  <div class="source-list-header"><div><h1 id="source-pack-title">Catalog</h1><p class="source-catalog-intro">Browse sources curated by the community. Add a source to find its issues in Discover.</p>
   <p id="source-catalog-insight" role="status" hidden></p></div>
   <div class="source-catalog-layout" role="group" aria-label="Catalog layout">
    <button type="button" data-catalog-layout="grid">${icon('grid')}<span>Grid</span></button>
    <button type="button" data-catalog-layout="list">${icon('list')}<span>List</span></button>
   </div></div>

  <div class="source-filter-row" hidden><input class="search" type="search" aria-label="Search source catalog" placeholder="Search sources…">
   <select aria-label="Filter catalog by category"><option value="">All categories</option></select>
   <select aria-label="Filter catalog by status"><option value="">All sources</option><option value="available">Available</option><option value="configured">Added</option><option value="new">New</option><option value="public-domain">Public domain only</option></select>
   <select aria-label="Sort source catalog" hidden><option value="added">Recently added</option><option value="az">Title A–Z</option><option value="year-new">Year: newest first</option><option value="year-old">Year: oldest first</option></select>
  </div>
  <div class="source-catalog-updatebar"><p class="source-catalog-update-state" role="status" aria-live="polite">Reading update status…</p>
   <div class="source-catalog-update-actions"><button type="button" class="source-catalog-check">Check for updates</button>
   ${RdmLibraryShell.addAllToolbar}</div></div>
  <div class="source-catalog-results-status"><p class="source-list-note source-catalog-match-status" role="status" aria-live="polite">Loading source catalog…</p></div>
  <p class="source-catalog-empty small" role="status" hidden>No Catalog entries with fully verified public-domain coverage match these filters.</p>
  <ul class="source-pack-results"></ul>
 </section>`;
 const page=c.querySelector('.source-pack-page'), list=page.querySelector('ul'), status=page.querySelector('.source-catalog-match-status');
 const filters=page.querySelector('.source-filter-row'), search=filters.querySelector('input'), [category,mode]=filters.querySelectorAll('select');
 if(new URLSearchParams(location.search).get('status')==='public-domain')mode.value='public-domain';
 const check=page.querySelector('.source-catalog-check'), updateStatus=page.querySelector('.source-catalog-update-state');
 const toggles=page.querySelectorAll('[data-catalog-layout]'), order=filters.querySelector('[aria-label="Sort source catalog"]');
 let addingSingle=0, checking=false;
 let syncButtons=()=>{}, multiple=null;
 function showUpdate(feed){
  if(feed?.stale){
   updateStatus.textContent=feed.available?'Updates unavailable. Showing the last saved catalog.':'Updates unavailable. Showing the bundled catalog.';
   return;
  }
  if(feed?.checked_at){
   const when=new Date(feed.checked_at);
   updateStatus.textContent='Last checked '+when.toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'});
  }else updateStatus.textContent='Updates are checked daily.';
 }
 check.addEventListener('click',async ()=>{
  if(checking||addingSingle||multiple?.active)return;
  checking=true;check.disabled=true;check.textContent='Checking…';
  updateStatus.textContent='Checking for catalog updates…';syncButtons();
  try{
   const r=await api('/sources/catalog/check','POST');
   if(!page.isConnected)return;
   if(r.result==='busy'){updateStatus.textContent='A catalog check is already in progress.';return;}
   if(r.result==='offline'){showUpdate(r.feed);return;}
   const saved={query:search.value,category:category.value,mode:mode.value,order:order.value,focusCheck:true};
   c.replaceChildren();
   await renderSourceCatalog(c,saved);
   if(r.result==='updated')toast('Catalog updated. New sources are ready to review.');
  }catch(err){if(page.isConnected)updateStatus.textContent='Could not check for updates. Try again.';}
  finally{checking=false;check.disabled=false;check.textContent='Check for updates';syncButtons();}
 });
 const setLayout=next=>{
  layout=next;list.dataset.layout=layout;
  for(const toggle of toggles)toggle.setAttribute('aria-pressed',String(toggle.dataset.catalogLayout===layout));
 };
 setLayout(layout);
 for(const toggle of toggles)toggle.addEventListener('click',()=>{
  setLayout(toggle.dataset.catalogLayout);
  try{localStorage.setItem('rdm-source-catalog-layout',layout)}catch{}
 });
 try{
  const {items,feed,latest_batch,listed_counts,deferred_remote}=await api('/sources/catalog?defer_remote=true');
  if(!page.isConnected)return;
  showUpdate(feed);
  const summary=page.querySelector('#source-catalog-insight');
  const catalogItems=new Map(items.map(item=>[item.key,item]));
  let publicCounts=listed_counts;
  const showCatalogCounts=()=>{summary.innerHTML=catalogOverviewSummary(items,publicCounts);};
  showCatalogCounts();
  summary.hidden=false;
  const recency=sourceCatalogRecency;
  const sorted=items.sort(compareCatalogNewest);
  const latest=latest_batch||recency(sorted[0]);
  for(const name of [...new Set(items.map(x=>x.category).filter(Boolean))].sort((a,b)=>a.localeCompare(b))){
   const option=document.createElement('option');option.value=name;option.textContent=name;category.append(option);
  }
  const shownCount=(n)=>n.toLocaleString()+' '+(n===1?'issue':'issues');
  const discoveryHref=id=>'/discover/source/'+id;
  const titleLink=(id,name)=>`<a href="${e(discoveryHref(id))}">${e(name)}</a>`;
  const addedLink=(id,name,state)=>`<a class="source-catalog-action is-added" href="${e(discoveryHref(id))}" aria-label="${e('View '+name+(state?' · '+RdmLibraryShell.catalogLabel(state):''))}">${RdmLibraryShell.catalogLabel(state)}</a>`;
  list.innerHTML=sorted.map((x,index)=>{
   const isNew=latest!==''&&recency(x)===latest, titles=x.titles||[];
   const issueCount=Number.isSafeInteger(x.issue_count)&&x.issue_count>=0?shownCount(x.issue_count):'Issue count not yet checked';
   let host='';try{host=new URL(x.url).hostname}catch{}
   return `<li data-catalog-key="${e(x.key)}" data-index="${index}" data-public-domain="${x.public_domain_verified===true?'yes':''}" data-name="${e(x.name)}" data-year="${x.latest_issue_year||0}" data-match="${e([x.name,x.category,host,x.description,...titles.map(t=>t.name)].join(' ').toLowerCase())}" data-category="${e(x.category)}" data-new="${isNew?'yes':''}" data-tone="${['mint','blue','amber','violet'][Array.from(x.category||'').reduce((n,c)=>n+c.codePointAt(0),0)%4]}" data-added="${x.configured_id?'yes':''}">
    <div class="source-catalog-content">
     ${magazineCatalogArt(x)}
     <div class="source-catalog-kicker"><span>${e(x.category||kinds[x.kind]||'Archive')}</span>${['nintendo_power_archive','unverified_archive_index'].includes(x.kind)?'<span class="tag unknown">Unverified</span>':''}${isNew?'<span class="source-catalog-new">New</span>':''}</div>
     <strong class="source-catalog-name"><span data-catalog-title>${x.configured_id?titleLink(x.configured_id,x.name):e(x.name)}</span>${x.public_domain_verified===true?'<svg class="source-catalog-pd-mark" role="img" aria-label="Public domain (U.S.): original issues in this Catalog entry only" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><title>Public domain (U.S.): original issues in this Catalog entry only</title><path d="M12 3l8 4v5c0 4.3-2.7 7.2-8 9c-5.3-1.8-8-4.7-8-9V7zM9 12l2 2 4-4"/></svg>':''}</strong>
     <small class="source-catalog-host">${e(host)}</small>
     ${x.description?'<p class="source-catalog-description">'+e(x.description)+'</p>':''}
     ${titles.length>1?`<details><summary>Featured titles</summary><ul>${titles.map(t=>`<li><b>${e(t.name)}</b> · ${e(shownCount(t.issue_count))}<p>${e(t.description)}</p></li>`).join('')}</ul></details>`:''}
    </div>
    <div class="source-catalog-footer"><div class="source-catalog-count"><div class="source-catalog-issue-line"><b>${e(issueCount)}</b><span class="source-catalog-year" title="Latest known issue year">· ${x.latest_issue_year?'Latest '+e(x.latest_issue_year):'Year unknown'}</span></div>${x.checked_on?'<small>Checked '+e(x.checked_on)+'</small>':''}</div>${x.configured_id?addedLink(x.configured_id,x.name):`<button type="button" class="source-catalog-action" aria-label="${e('Add '+x.name)}" data-source-pack-key="${e(x.key)}">${sourceIcon('add')}<span>Add</span></button>`}</div>
   </li>`;
  }).join('');
  filters.hidden=false;order.hidden=false;
  if(deferred_remote){
   // Keep keyboard focus, scroll position, filters, and selection intact.
   void api('/sources/catalog/enrichment').then(result=>{
    if(!page.isConnected)return;
    if(result.listed_counts){publicCounts=result.listed_counts;showCatalogCounts();}
    for(const row of list.children){
     const key=row.dataset.catalogKey,item=catalogItems.get(key),extra=result.covers?.[key];
     if(!item||!extra)continue;
     const art=row.querySelector('.source-catalog-art');
     if(art&&!art.contains(document.activeElement)){
      const hydrated={...item,...extra};
      const markup=magazineCatalogArt(hydrated);
      if(markup!==magazineCatalogArt(item))art.outerHTML=markup;
     }
    }
   }).catch(()=>{});
  }
  const sortCatalog=()=>RdmLibraryShell.catalogOrder(list,order.value);
  order.addEventListener('change',()=>{sortCatalog();filter();});
  const updateButtons=()=>{
   check.disabled=checking||!!addingSingle||!!multiple?.active;
   multiple?.sync();
  };
  syncButtons=updateButtons;
  const filter=()=>{
   const query=search.value.toLowerCase().trim();
   const {shown,available}=RdmLibraryShell.catalogVisibility(list,row=>{
    const matchesMode=mode.value==='public-domain'?row.dataset.publicDomain==='yes':mode.value==='new'?row.dataset.new==='yes':mode.value==='available'?row.dataset.added!=='yes':mode.value==='configured'?row.dataset.added==='yes':true;
    return matchesMode&&row.dataset.match.includes(query)&&(!category.value||row.dataset.category===category.value);
   });
   const emptyPublicDomain=mode.value==='public-domain'&&!shown;
   page.querySelector('.source-catalog-empty').hidden=!emptyPublicDomain;
   status.textContent=emptyPublicDomain?'':shown?shown+' shown · '+available+' available':mode.value==='new'&&!latest?'No new batch has been published yet.':'No sources match these filters.';
   RdmLibraryShell.placeCatalogStatus(list,status,{shown,available});
  };
  const markAdded=(row,id,state)=>{
   const button=row.querySelector('button[data-source-pack-key]');
   if(button)button.outerHTML=addedLink(id,row.dataset.name,state);
   row.querySelector('[data-catalog-title]').innerHTML=titleLink(id,row.dataset.name);
   row.dataset.added='yes';
   const item=catalogItems.get(row.dataset.catalogKey);
   if(item)item.configured_id=id;
   row.querySelector('.source-select-checkbox')?.remove();
  };
  const reorder=()=>{sortCatalog();filter();showCatalogCounts();};
  multiple=RdmLibraryShell.addAllSources(page,{
   keys:()=>[...list.querySelectorAll('button[data-source-pack-key]')].map(b=>b.dataset.sourcePackKey),
   blocked:()=>checking||!!addingSingle,changed:updateButtons,
   add:async keys=>{
    const r=await api('/sources/catalog/add-all','POST',{keys});
    if(page.isConnected)RdmLibraryShell.keepCatalogPosition(list,()=>{
     for(const row of list.children){
      const id=r.source_ids[row.dataset.catalogKey];
      if(id&&row.dataset.added!=='yes')markAdded(row,id,'added');
     }
     reorder();
    });
    return {...r,note:r.added?'Use Scan all in My Sources when you’re ready.':''};
   },
  });
  search.value=restore.query||'';
  if(restore.category&&Array.from(category.options).some(option=>option.value===restore.category))category.value=restore.category;
  mode.value=restore.mode||'';order.value=restore.order||'added';sortCatalog();
  search.addEventListener('input',filter);category.addEventListener('change',filter);mode.addEventListener('change',()=>{filter();updateButtons()});filter();updateButtons();
  if(restore.focusCheck)check.focus({preventScroll:true});
  list.addEventListener('click',async event=>{
   const button=event.target.closest('button[data-source-pack-key]');
   if(!button||button.disabled||checking||multiple.active)return;
   const row=button.closest('li'), span=button.querySelector('span'), focus=document.activeElement===button;
   button.disabled=true;span.textContent='Adding…';addingSingle++;updateButtons();
   try{
    const r=await api('/sources/catalog/'+encodeURIComponent(button.dataset.sourcePackKey),'POST');
    if(!page.isConnected)return;
    const state=RdmLibraryShell.catalogResult(r);
    RdmLibraryShell.keepCatalogPosition(list,()=>{markAdded(row,r.id,state);reorder();},{button,focus,fallback:search});
    toast(r.added===false?'Already added':RdmLibraryShell.catalogLabel(state));
   }catch(err){button.disabled=false;span.textContent='Add';status.textContent=err.message;}
   finally{addingSingle--;updateButtons();}
  });
 }catch(err){status.textContent=err.message;}
}
function sourceDetail(s){
 const publications=data.source_titles;
 const issueCount=publications.reduce((sum,p)=>sum+p.n,0);
 const busy=['Queued','Scanning'].includes(s.status), disabled=s.enabled===0;
 const status=disabled?(busy?'Disabled · finishing scan':'Disabled'):s.status||'Not scanned';
 const failed=/^(?:Error:|No matching|Scan interrupted)/i.test(status);
 let website='';
 try{
  const url=new URL(s.url);
  if(['http:','https:'].includes(url.protocol))website='<a class="source-detail-website" href="'+e(url.href)+'" target="_blank" rel="noopener noreferrer">'+sourceIcon('link')+'<span>'+e(url.hostname)+'</span></a>';
 }catch{}
 const scan=s.kind==='direct'||disabled?'':'<button type="button" class="source-text source-detail-scan" '+(busy?'disabled ':'')+'onclick="act(()=>api(\'/sources/'+s.id+'/scan\',\'POST\'))">'+sourceIcon('scan')+'<span>'+e(busy?s.status+'…':'Scan source')+'</span></button>';
 const description=data.source_description;
 const rows=publications.map(p=>{
  const n=p.n;
  return '<li><a href="'+(p.public?'/public-domain/':'/discover/')+p.id+'"><span>'+e(p.name)+'</span><small>'+n.toLocaleString()+' '+(n===1?'issue':'issues')+'</small>'+sourceIcon('details')+'</a>'+(!description&&p.description?'<p class="source-title-description">'+e(p.description)+'</p>':'')+'</li>';
 }).join('');
 return `<article class="source-detail" aria-labelledby="source-detail-title">
  <a class="source-detail-back" href="/admin/sources">← All sources</a>
  <div class="source-detail-heading"><h1 id="source-detail-title">${e(s.name)}</h1>
  <div class="source-detail-meta"><span class="pill">${e(kinds[s.kind]||s.kind)}</span>${s.category?'<span>'+e(s.category)+'</span>':''}${website}</div>${description?'<p class="source-title-description">'+e(description)+'</p>':''}</div>
  <dl class="source-detail-summary">
   <div><dt>Cataloged issues</dt><dd><strong>${issueCount.toLocaleString()}</strong></dd></div>
   <div><dt>Last scan</dt><dd>${e(s.last_scan||'Not yet scanned')}</dd></div>
   <div class="source-detail-status"><dt>Status</dt><dd class="${failed?'source-detail-error':busy?'source-detail-active':''}">${e(status)}</dd></div>
  </dl>
  <div class="source-detail-actions" role="group" aria-label="Source actions"><div>${scan}${sourceEnabledAction(s)}</div><button type="button" class="source-text source-detail-remove" onclick="removeSource(${s.id})">Remove source</button></div>
  <section class="source-detail-titles" aria-labelledby="source-detail-titles"><h2 id="source-detail-titles">Publications</h2>${rows?'<ul>'+rows+'</ul>':'<p>No publications cataloged from this source yet.</p>'}</section>
 </article>`;
}
function sourceForm(){return heading('MANAGEMENT','Add source','Add an authorized magazine archive, feed or PDF.')+`<div class="source-add-layout"><div class="panel settings source-add-form"><form id="sourceForm"><label for="source-name">Name</label><input id="source-name" name="name" required placeholder="Publication name"><label for="source-url">Source URL</label><input id="source-url" name="url" type="url" required placeholder="https://publisher.example/issues"><label for="source-category">Category</label><select id="source-category" name="category" required><option value="">Choose a category</option>${sourceCategoryOptions()}</select><label for="source-kind">Source type</label><select id="source-kind" name="kind">${Object.entries(kinds).filter(([k])=>!['catalog_publisher','catalog_issue_index','nintendo_power_archive','unverified_archive_index','archive_metadata_only'].includes(k)).map(([k,v])=>`<option value="${k}">${e(v)}</option>`).join('')}</select><p class="small">New archives and feeds are scanned when saved. Direct PDFs are listed without downloading. Catalog-only sites still require a manual scan.</p><div class="formactions">${link('/admin/sources','Cancel')}<button class="source-add-save" type="submit">Save source</button></div></form></div>
 <section class="source-add-recent" aria-labelledby="source-add-recent-title">
  <h2 id="source-add-recent-title">New in the catalog</h2><p class="source-add-intro">Recently added sources you can add here.</p>
  <ul class="source-add-picks"></ul><p class="source-add-status" role="status" aria-live="polite">Loading sources…</p>
  <a class="source-add-catalog-link" href="/admin/sources/catalog">Browse the full catalog <span aria-hidden="true">→</span></a>
 </section></div>`}
function sourceCatalogRecency(item){return item?.catalog_batch||item?.added_on||''}
function compareCatalogNewest(a,b){
 return sourceCatalogRecency(b).localeCompare(sourceCatalogRecency(a))||
  (b.added_on||'').localeCompare(a.added_on||'')||a.name.localeCompare(b.name);
}
function recentAddableSources(items,added=new Set()){
 return items.filter(x=>!x.configured_id&&!added.has(x.key)&&sourceCatalogRecency(x)).sort(compareCatalogNewest).slice(0,5);
}
async function loadRecentSourcePicks(panel){
 const list=panel.querySelector('.source-add-picks'), status=panel.querySelector('.source-add-status');
 let items=[],busy=false;const added=new Set();
 const draw=()=>{
  const picks=recentAddableSources(items,added);
  list.innerHTML=picks.map(x=>{
   const count=Number.isSafeInteger(x.issue_count)&&x.issue_count>=0?x.issue_count.toLocaleString()+' '+(x.issue_count===1?'issue':'issues'):'';
   const warning=['nintendo_power_archive','unverified_archive_index'].includes(x.kind)?'Unverified':'';
   const details=[x.category,count].filter(Boolean).join(' · ');
   return '<li><div><strong>'+e(x.name)+'</strong><small>'+e(details)+(warning?' <span class="source-add-verification">· '+e(warning)+'</span>':'')+'</small></div><button type="button" class="source-add-pick" data-recent-source="'+e(x.key)+'" aria-label="'+e('Add '+x.name)+'">Add</button></li>';
  }).join('');
  return picks.length;
 };
 list.addEventListener('click',async event=>{
  const button=event.target.closest('button[data-recent-source]');
  if(!button||busy||!list.contains(button))return;
  const pick=recentAddableSources(items,added).find(x=>x.key===button.dataset.recentSource);
  if(!pick)return;
  busy=true;
  list.querySelectorAll('button').forEach(b=>b.disabled=true);
  button.textContent='Adding…';
  status.textContent='';
  try{
   const result=await api('/sources/catalog/'+encodeURIComponent(pick.key),'POST');
   if(!panel.isConnected)return;
   added.add(pick.key);
   const wasFocused=document.activeElement===button;
   const available=draw();
   status.textContent=pick.name+(result.queued?' added. Scan queued.':result.added?' added.':' is already added.')+(available?'':' No newer sources to add.');
   if(wasFocused)list.querySelector('button')?.focus({preventScroll:true});
  }catch{
   if(!panel.isConnected)return;
   button.textContent='Add';
   status.textContent='Could not add '+pick.name+'. Try again.';
  }finally{
   busy=false;
   if(panel.isConnected)list.querySelectorAll('button').forEach(b=>b.disabled=false);
  }
 });
 try{
  const r=await api('/sources/catalog');
  if(!panel.isConnected)return;
  items=Array.isArray(r.items)?r.items:[];
  status.textContent=draw()?'':'No newer sources to add.';
 }catch{
  if(panel.isConnected)status.textContent='Could not load the recent sources. You can still open the catalog.';
 }
}

function filesView(){
  const folder=new URLSearchParams(location.search).get('folder')||'';
  const prefix=folder?folder+'/':'';
  const origin=data.root.replace(/\/$/,'')+'/';
  const browse=path=>path?'/files?folder='+encodeURIComponent(path):'/files';
  const pdfs=data.issues.filter(i=>i.downloaded&&i.local_path?.startsWith(origin)).map(i=>({...i,relative:i.local_path.slice(origin.length)}));
  const folders=new Map(), files=[];
  for(const i of pdfs){
    if(!i.relative.startsWith(prefix))continue;
    const name=i.relative.slice(prefix.length);
    const slash=name.indexOf('/');
    if(slash<0){if(name)files.push({name,issue:i});continue;}
    const key=name.slice(0,slash);
    folders.set(key,(folders.get(key)||0)+1);
  }
  const pieces=folder.split('/').filter(Boolean);
  const pathLinks=['Files',...pieces].map((name,n,all)=>n===all.length-1?'<li><span aria-current="page">'+e(name)+'</span></li>':'<li><a href="'+e(browse(pieces.slice(0,n).join('/')))+'">'+e(name)+'</a></li>').join('');
  const icon=(path)=>'<svg class="storage-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+path+'"/></svg>';
  const folderIcon=icon('M5 4h4l3 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1 -2 2H5a2 2 0 0 1 -2 -2V6a2 2 0 0 1 2 -2z');
  const pdfIcon=icon('M14 3v4a1 1 0 0 0 1 1h4m-5 -5H7a2 2 0 0 0 -2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2V8zM9 13h6m-6 4h6');
  const listed=data.file_page;
  const dirs=(listed?.folders||[...folders].sort(([a],[b])=>a.localeCompare(b,undefined,{numeric:true}))).map(([name,n])=>'<li><a class="storage-folder" href="'+e(browse(prefix+name))+'">'+folderIcon+'<span>'+e(name)+'</span></a><small>'+n+' '+(n===1?'PDF':'PDFs')+'</small></li>').join('');
  const rows=(listed?.files?.map(i=>({name:i.name,issue:i}))||files.sort((a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true}))).map(({name,issue:i})=>
    '<li><div class="storage-name">'+pdfIcon+'<div><a href="/issues/'+i.id+'/read">'+e(name)+'</a><small>'+fmt(i.size)+'</small></div></div><div class="storage-actions"><a class="storage-open" href="/api/read/'+i.id+'" target="_blank" rel="noopener noreferrer">Open PDF ↗</a><button class="storage-delete" type="button" onclick="confirmDeletePDF('+Number(i.id)+')">Delete PDF</button></div></li>').join('');
  const count=listed?.count??pdfs.filter(x=>x.relative.startsWith(prefix)).length;
  const pageLink=n=>'/files?'+new URLSearchParams({...(folder?{folder}:{}),page:String(n)});
  const pager=listed?.pages>1?'<nav class="files-pager" aria-label="Files pagination">'+
    (listed.page>1?'<a class="btn" href="'+e(pageLink(listed.page-1))+'">Previous</a>':'')+
    '<span>Page '+Number(listed.page)+' of '+Number(listed.pages)+'</span>'+
    (listed.page<listed.pages?'<a class="btn" href="'+e(pageLink(listed.page+1))+'">Next</a>':'')+'</nav>':'';
  return '<div class="storage-page"><div class="storage-header"><div><h1>'+e(pieces.at(-1)||'Files')+'</h1><p>'+count+' saved '+(count===1?'PDF':'PDFs')+'</p></div><a href="/library">My library ↗</a></div>'+
     '<nav class="comic-tabs files-format-tabs" aria-label="File type"><a href="/files" aria-current="page">Magazines</a><a href="/files/books">Books</a>'+snapshotTab()+'</nav>'+
     '<nav class="storage-crumb" aria-label="File folders"><ol>'+pathLinks+'</ol></nav>'+
     '<form class="files-live-search" role="search"><input class="search" type="search" maxlength="160" aria-label="Search folders and saved magazine files" placeholder="'+(folder?'Search folders and files here…':'Search folders and files…')+'" autocomplete="off"></form><section data-files-browse>'+
     (dirs||rows?'<ul class="storage-list">'+dirs+rows+'</ul>':'<p class="storage-empty">'+(folder?'No downloaded PDFs in this folder.':'No PDFs downloaded yet.')+'</p>')+pager+'</section><section data-files-search-results hidden></section></div>';
}

function snapshotTab(){return document.body.dataset.webSnapshots?' <a href="/files/snapshots">Web Snapshots</a>':'';}
const snapshotProgressStyle=`
#websnap{max-width:920px;margin-inline:auto}
#websnap .storage-header{margin-bottom:.75rem}
#websnap .storage-header h1{font-size:clamp(1.48rem,4vw,1.95rem);letter-spacing:-.045em;line-height:1.15}
#websnap .storage-header p{font-size:.83rem;margin:.25rem 0 0;color:var(--muted)}
#websnap .snap-tools{display:flex;align-items:center;gap:.7rem;justify-content:space-between;margin:1rem 0 .45rem}
#websnap .snap-tools h2{letter-spacing:-.02em;font-size:.9rem;margin:0;font-weight:680;white-space:nowrap}
#websnap .snap-search{display:flex;align-items:center;gap:.4rem;padding:0 .55rem;border:1px solid var(--line);border-radius:7px;min-width:0;max-width:18rem}
#websnap .snap-search svg{width:15px;height:15px;color:var(--muted);flex:none}
#websnap .snap-search input,#websnap-save input{width:100%;min-width:0;font:inherit;font-size:16px;color:var(--text);background:transparent;border:0;outline:0;box-shadow:none;padding:.5rem 0;margin:0}
#websnap .snap-search input{font-size:16px}
#websnap .snap-search:focus-within,#websnap-save:focus-within{border-color:var(--accent)}
#websnap-save{display:flex;gap:.55rem;align-items:center;padding:3px 3px 3px .7rem;margin:.85rem 0 0;border:1px solid var(--line);border-radius:9px;background:var(--panel)}
#websnap-save input{flex:1}
#websnap-save button{white-space:nowrap;border:0;border-radius:6px;min-height:37px;margin:0;padding:.4rem .83rem;font-size:.82rem;font-weight:700;line-height:1.25;background:var(--accent);color:#142821;cursor:pointer}
#websnap-save button:disabled{opacity:.52}
#websnap .snap-rows{list-style:none;margin:0;padding:0;border-top:1px solid var(--line)}
#websnap .snap-row-line{display:grid;grid-template-columns:minmax(0,1fr) 44px;align-items:center;gap:.28rem}
#websnap .snap-row-trash{display:grid;place-items:center;width:44px;height:44px;padding:0;border:0;background:transparent;color:#f39995;border-radius:7px;cursor:pointer}
#websnap .snap-row-trash svg{width:18px;height:18px}
#websnap .snap-row-trash:hover,#websnap .snap-row-trash:focus-visible{background:#f399951a;color:#ffb1ab}
#websnap .snap-row-trash:focus-visible{outline:2px solid #f39995}
#websnap .snap-confirm{display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;padding:.2rem .25rem .75rem}
#websnap .snap-confirm span{color:var(--muted);font-size:.78rem;flex:1 1 8rem}
#websnap .snap-confirm button{padding:.44rem .66rem;margin:0;font-size:.76rem;min-height:34px}
#websnap .snap-confirm .snap-confirm-delete{color:#ffc5c1;background:#743d3b;border-color:#9c5451}
#websnap .snap-delete-note{font-size:.8rem;color:var(--muted);margin:.24rem 0}
#websnap .snap-delete-note:empty{display:none}
#websnap .snap-rows li{margin:0;border-bottom:1px solid var(--line);padding:0}
#websnap .snap-row{display:grid;grid-template-columns:32px minmax(0,1fr) 16px;align-items:center;gap:.7rem;padding:.66rem .25rem .66rem .16rem;min-height:55px;width:100%;border:0;border-radius:0;text-align:left;color:var(--text);background:transparent;box-shadow:none;font:inherit;cursor:pointer}
#websnap .snap-row:hover,#websnap .snap-row:focus-visible{background:var(--panel)}
#websnap .snap-row:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
#websnap .snap-row-icon{width:30px;height:32px;border-radius:7px;display:grid;place-items:center;color:var(--accent);background:color-mix(in srgb,var(--accent) 10%,transparent)}
#websnap .snap-row-icon svg{width:17px;height:17px}
#websnap .snap-row-title{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;line-height:1.31;overflow-wrap:anywhere;font-size:.92rem;font-weight:640}
#websnap .snap-row-meta{display:block;margin-top:.2rem;color:var(--muted);font-size:.73rem;line-height:1.25;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#websnap .snap-row-arrow{width:16px;height:16px;color:var(--muted)}
#websnap-reader{position:fixed;inset:0;width:100%;height:100%;height:100dvh;max-width:none;max-height:none;margin:0;padding:0;border:0;background:var(--bg);color:var(--text);overflow:hidden}
#websnap-reader:not([open]){display:none}#websnap-reader[open]{display:flex;flex-direction:column}
#websnap-reader::backdrop{background:#111519}
body:has(#websnap-reader[open]){overflow:hidden}
#websnap .snap-reader-bar{display:grid;grid-template-columns:44px minmax(0,1fr) 44px;align-items:center;gap:.6rem;min-height:56px;padding:0 .75rem;padding-left:max(.75rem,env(safe-area-inset-left));padding-right:max(.75rem,env(safe-area-inset-right));padding-top:env(safe-area-inset-top);background:var(--panel);border-bottom:1px solid var(--line)}
#websnap .snap-reader-info{min-width:0;text-align:center}
#websnap #websnap-title{font-size:.88rem;font-weight:680;margin:0;line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#websnap #websnap-reader-host{display:block;color:var(--muted);font-size:.69rem;line-height:1.4}
#websnap .snap-reader-action{display:grid;place-items:center;width:44px;height:44px;margin:0;padding:0;border:0;border-radius:7px;background:transparent;color:var(--text);cursor:pointer}
#websnap .snap-reader-action:hover,#websnap .snap-reader-action:focus-visible{background:var(--dim);color:var(--accent)}
#websnap .snap-reader-action svg{width:22px;height:22px}
#websnap #websnap-reader-note{margin:0;padding:.35rem .9rem;color:var(--muted);font-size:.74rem;text-align:center;border-bottom:1px solid var(--line);background:var(--panel)}
#websnap #websnap-frame{display:block;width:100%;border:0;background:#fff;flex:1 1 auto;min-height:0;height:0;margin:0}
#websnap .snap-open{margin-top:.45rem}
#websnap-results>.snap-empty{color:var(--muted);padding:.8rem .1rem;margin:0;border-top:1px solid var(--line)}
@media(max-width:480px){#websnap .snap-tools{gap:.5rem}#websnap .snap-search{max-width:57%}#websnap .snap-search input{padding:.4rem 0}#websnap .snap-row{gap:.58rem;min-height:53px}}
#websnap-progress{margin:.9rem 0 1.2rem;padding:clamp(14px,3vw,23px);border:1px solid var(--line);border-radius:15px;background:radial-gradient(ellipse at 4% 0%,#29534561,transparent 62%),var(--panel);overflow:hidden;--snap-accent:var(--accent)}
#websnap-progress[hidden]{display:none}#websnap-progress[data-stage=error]{--snap-accent:#f8aaa0}
.snap-head{display:grid;grid-template-columns:78px minmax(0,1fr);gap:1rem;align-items:center;min-height:78px}
.snap-sheet{width:57px;height:68px;margin:auto;border:1px solid color-mix(in srgb,var(--snap-accent) 57%,var(--line));border-radius:9px;position:relative;box-shadow:7px 6px 0 #61988729,13px 12px 0 #6198870e;background:#172824;overflow:hidden}
.snap-sheet:before{content:"";position:absolute;inset:8px 8px 0;background:linear-gradient(var(--snap-accent),var(--snap-accent)) 0 8px/72% 3px no-repeat,linear-gradient(#9fc1b466,#9fc1b466) 0 20px/95% 3px no-repeat,linear-gradient(#9fc1b466,#9fc1b466) 0 29px/81% 3px no-repeat,linear-gradient(#9fc1b466,#9fc1b466) 0 38px/91% 3px no-repeat,linear-gradient(#9fc1b466,#9fc1b466) 0 47px/54% 3px no-repeat}
.snap-sheet:after{content:"";position:absolute;inset:0;background:linear-gradient(transparent,#8cf1cf66,transparent);height:42%;animation:snap-scan 1.75s ease-in-out infinite}
@keyframes snap-scan{0%{transform:translateY(-105%);opacity:0}16%,75%{opacity:1}100%{transform:translateY(260%);opacity:0}}
#websnap-progress[data-stage=ready] .snap-sheet:after,#websnap-progress[data-stage=error] .snap-sheet:after{animation:none;opacity:0}
.snap-kicker{color:var(--snap-accent);font-size:.69rem;text-transform:uppercase;letter-spacing:.12em;font-weight:750;display:block;margin-bottom:.18rem}
#websnap-progress-name{display:block;font-size:clamp(1rem,2.8vw,1.25rem);line-height:1.25;overflow-wrap:anywhere}#websnap-status{color:var(--muted);display:block;margin-top:.25rem}#websnap-progress[data-stage=error] #websnap-status{color:var(--snap-accent)}
.snap-stages{padding:0;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:1rem 0 0;list-style:none}
.snap-stages li{color:var(--muted);font-size:.74rem;line-height:1.22;padding:.56rem .12rem 0;border-top:2px solid var(--line)}
.snap-stages li.current,.snap-stages li.done{border-color:var(--snap-accent);color:var(--text)}.snap-stages li.current{color:var(--snap-accent);font-weight:750}.snap-stages li.done:before{content:"✓ ";color:var(--snap-accent)}
@media(max-width:480px){.snap-head{grid-template-columns:60px minmax(0,1fr);gap:.7rem}.snap-sheet{transform:scale(.78)}.snap-stages li{font-size:.69rem}}
@media(prefers-reduced-motion:reduce){.snap-sheet:after{animation:none;opacity:0}}
`;
function webSnapshots(c){
 if(!document.body.dataset.webSnapshots){location.replace('/files');return;}
 if(c.querySelector('#websnap'))return;
 c.innerHTML='<div class="storage-page" id="websnap"><div class="storage-header"><div><h1>Web Snapshots</h1><p>Save a public page as one HTML file. Read it offline here.</p></div></div><nav class="comic-tabs files-format-tabs" aria-label="File type"><a href="/files">Magazines</a><a href="/files/books">Books</a><a href="/files/snapshots" aria-current="page">Web Snapshots</a></nav><form id="websnap-save"><input id="websnap-url" type="url" maxlength="3000" aria-label="Page URL" placeholder="Paste a page URL" autocomplete="off" required><button type="submit">Save page</button></form><section id="websnap-progress" hidden aria-label="Snapshot progress"><div class="snap-head"><div class="snap-sheet" aria-hidden="true"></div><div><span class="snap-kicker">Snapshot progress</span><strong id="websnap-progress-name"></strong><span id="websnap-status" role="status" aria-live="polite" aria-atomic="true"></span></div></div><ol class="snap-stages" aria-label="Capture stages"><li>Capture</li><li>Pack HTML</li><li>Index text</li><li>Ready</li></ol></section><dialog id="websnap-reader" aria-labelledby="websnap-title"><div class="snap-reader-bar"><button class="snap-reader-action" id="websnap-close" type="button" title="Close reader" aria-label="Close reader" autofocus><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg></button><div class="snap-reader-info"><h2 id="websnap-title"></h2><small id="websnap-reader-host"></small></div><a class="snap-reader-action" id="websnap-download" download="snapshot.html" title="Download HTML" aria-label="Download HTML"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m-4-4 4 4 4-4M5 16v4h14v-4"/></svg></a></div><p id="websnap-reader-note" hidden>Saved listing only. The embedded book viewer is not available offline.</p><iframe id="websnap-frame" title="Read-only saved page" sandbox="" referrerpolicy="no-referrer"></iframe></dialog><div class="snap-tools"><h2>Saved pages</h2><form class="snap-search" role="search"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6"></circle><path d="m15 15 5 5"/></svg><input type="search" maxlength="180" id="websnap-search" aria-label="Search saved pages" placeholder="Search…"></form></div><p id="websnap-delete-note" class="snap-delete-note" role="status"></p><section id="websnap-results" aria-label="Saved pages"></section></div>';
 const style=document.createElement('style');style.textContent=snapshotProgressStyle;c.querySelector('#websnap').prepend(style);
 const id=x=>c.querySelector('#websnap-'+x), field=id('search'), list=id('results'), status=id('status'), frame=id('frame');let rev=0,timer;
 const reader=id('reader');
 let readerReturn=null;
 function displayTitle(title){
  return title.replace(/\s*:\s*Free Download, Borrow, and Streaming\s*:\s*Internet Archive\s*$/i,'').replace(/\s*[|·]\s*Python\.org\s*$/i,'');
 }
 function show(item,returnTo){
  const u='/api/web-snapshots/'+item.id+'/file', source=new URL(item.url);
  readerReturn=returnTo||document.activeElement;
  id('title').textContent=displayTitle(item.title);id('reader-host').textContent=source.hostname.replace(/^www\./,'');
  id('reader-note').hidden=!(['archive.org','www.archive.org'].includes(source.hostname)&&source.pathname.startsWith('/details/'));
  frame.src=u+'?reader=true';id('download').href=u;if(!reader.open)reader.showModal();
 }
 id('close').onclick=()=>{if(reader.open)reader.close();};
 reader.addEventListener('close',()=>{frame.removeAttribute('src');if(readerReturn?.isConnected)readerReturn.focus({preventScroll:true});readerReturn=null;});
 async function refresh(page=1){
  const n=++rev;
  try{
   const r=await api('/web-snapshots?'+new URLSearchParams({q:field.value,page}));
   if(n!==rev||!list.isConnected)return;
   list.replaceChildren();
   if(!r.items.length){const p=document.createElement('p');p.className='snap-empty';p.textContent=field.value?'No matching snapshots.':'Saved pages will appear here.';list.append(p);}
   else{
    const ul=document.createElement('ul');ul.className='snap-rows';
    for(const item of r.items){
     const li=document.createElement('li'),btn=document.createElement('button');
     btn.type='button';btn.className='snap-row';btn.title=item.title;btn.onclick=()=>show(item,btn);
     btn.innerHTML='<span class="snap-row-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h6"/></svg></span><span><span class="snap-row-title"></span><span class="snap-row-meta"></span></span><svg class="snap-row-arrow" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6"/></svg>';
     const src=new URL(item.url).hostname.replace(/^www\./,'');
     const title=displayTitle(item.title);
     btn.querySelector('.snap-row-title').textContent=title;
     btn.querySelector('.snap-row-meta').textContent=src+' · '+new Date(item.saved).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'});
     const line=document.createElement('div'),trash=document.createElement('button');
     line.className='snap-row-line';trash.type='button';trash.className='snap-row-trash';
     trash.title='Delete snapshot';trash.setAttribute('aria-label','Delete '+title);trash.setAttribute('aria-expanded','false');
     trash.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M10 11v6m4-6v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>';
     trash.onclick=()=>{
      id('delete-note').textContent='';
      if(li.querySelector('.snap-confirm')){li.querySelector('.snap-confirm-cancel').click();return;}
      if(ul.querySelector('.snap-confirm-delete:disabled'))return;
      ul.querySelector('.snap-confirm-cancel')?.click();
      trash.setAttribute('aria-expanded','true');
      const panel=document.createElement('div');panel.className='snap-confirm';
      panel.innerHTML='<span>Delete this saved page?</span><button type="button" class="btn snap-confirm-cancel">Cancel</button><button type="button" class="btn snap-confirm-delete">Delete</button>';
      const cancel=panel.querySelector('.snap-confirm-cancel'),remove=panel.querySelector('.snap-confirm-delete');
      cancel.onclick=()=>{panel.remove();trash.setAttribute('aria-expanded','false');trash.focus({preventScroll:true});};
      remove.onclick=async()=>{
       remove.disabled=true;cancel.disabled=true;trash.disabled=true;
       try{
        await api('/web-snapshots/'+item.id,'DELETE');
        id('delete-note').textContent='Snapshot deleted.';
        await refresh(r.items.length===1&&page>1?page-1:page);
        (list.querySelector('.snap-row')||field).focus({preventScroll:true});
       }catch(err){
        id('delete-note').textContent=err.message||'The snapshot could not be deleted.';
        remove.disabled=false;cancel.disabled=false;trash.disabled=false;
       }
      };
      li.append(panel);cancel.focus({preventScroll:true});
     };
     line.append(btn,trash);li.append(line);ul.append(li);
    }list.append(ul);
   }
   if(page>1||r.has_more){const nav=document.createElement('nav');nav.className='files-pager';for(const [label,target,enabled] of [['Previous',page-1,page>1],['Next',page+1,r.has_more]]){if(!enabled)continue;const b=document.createElement('button');b.textContent=label;b.className='btn';b.onclick=()=>refresh(target);nav.append(b);}list.append(nav);}
  }catch(err){if(n===rev)list.textContent=err.message||'Could not load snapshots.';}
 }
 field.form.onsubmit=ev=>{ev.preventDefault();refresh();};
 field.oninput=()=>{clearTimeout(timer);++rev;timer=setTimeout(()=>refresh(),220);};
 const form=id('save'), button=form.querySelector('button'), progress=id('progress'), name=id('progress-name');
 const stages=['capture','pack','index','ready'];
 let seen='';
 function paint(job){
  const detail={capture:'Opening the page and collecting images and styles…',pack:'Packing the page into one HTML file…',index:'Indexing the text for search…',ready:'Saved '+(job.size?fmt(job.size)+' · ':'')+'One offline HTML file.',error:job.detail||'Capture failed.'}[job.stage];
  progress.hidden=false;progress.dataset.stage=job.stage;
  name.textContent=job.title||job.host||'Web snapshot';
  if(detail!==seen){status.textContent=detail;seen=detail;}
  progress.querySelectorAll('li').forEach((el,i)=>{
   const step=stages.indexOf(job.stage);
   el.classList.toggle('current',i===step);el.classList.toggle('done',i<step);
   if(i===step)el.setAttribute('aria-current','step');else el.removeAttribute('aria-current');
  });
 }
 form.onsubmit=async ev=>{
  ev.preventDefault();button.disabled=true;id('close').click();
  const url=id('url').value;let host;
  try{host=new URL(url).hostname;}catch{}
  paint({stage:'capture',host});
  try{
   let job=await api('/web-snapshots/jobs','POST',{url});
   const end=Date.now()+65000;
   for(;;){
    if(!c.querySelector('#websnap'))return;
    paint(job);
    if(job.stage==='error')return;
    if(job.stage==='ready'){
     id('url').value='';field.value='';await refresh();
     // Keep the finished card visible; open the reader when the viewer asks.
     const open=document.createElement('button');open.type='button';open.className='btn snap-open';open.textContent='Open snapshot';open.onclick=()=>show(job.item,open);status.parentElement.append(open);return;
    }
    if(Date.now()>end)throw Error('This is taking longer than expected. Check your saved snapshots in a moment.');
    await new Promise(resolve=>setTimeout(resolve,280));
    job=await api('/web-snapshots/jobs/'+job.id);
   }
  }catch(err){paint({stage:'error',host,detail:err.message});}
  finally{button.disabled=false;}
 };
 form.addEventListener('submit',()=>progress.querySelector('.snap-open')?.remove(),true);

 refresh();
}

function renderFilesPage(c){
 const existing=c.querySelector('.files-live-search');
 if(existing){
  const fresh=document.createElement('div');
  fresh.innerHTML=filesView();
  c.querySelector('[data-files-browse]').innerHTML=fresh.querySelector('[data-files-browse]').innerHTML;
  return;
 }
 c.innerHTML=filesView();
 const form=c.querySelector('.files-live-search'), field=form.querySelector('input');
 const browse=c.querySelector('[data-files-browse]'), results=c.querySelector('[data-files-search-results]');
 const folder=new URLSearchParams(location.search).get('folder')||'';
 const folderHref=path=>'/files?'+new URLSearchParams({folder:path});
 let timer, request;
 async function search(page=1){
  request?.abort();
  const query=field.value.trim();
  browse.hidden=!!query;results.hidden=!query;
  if(!query)return;
  const current=request=new AbortController();
  results.innerHTML='<p class="storage-empty" role="status">Searching saved files…</p>';
  try{
   const found=await api('/files/search?'+new URLSearchParams({q:query,folder,page}),'GET',undefined,current.signal);
   if(current!==request||!results.isConnected||field.value.trim()!==query)return;
   const rows=found.items.map(i=>{
    const id=Number(i.id), parts=i.relative.split('/'), name=parts.pop(), directory=parts.join('/');
    const bin=directory?'<a href="'+e(folderHref(directory))+'">'+e(directory)+'</a>':'';
    return '<li><div class="storage-name"><div><a href="/issues/'+id+'/read">'+e(name)+'</a><small>'+fmt(i.size)+(bin?' · '+bin:'')+'</small></div></div><div class="storage-actions"><a class="storage-open" href="/api/read/'+id+'" target="_blank" rel="noopener noreferrer">Open PDF ↗</a></div></li>';
   }).join('');
   const folders=(found.folders||[]).map(f=>{
    const end=f.path.lastIndexOf('/'), parent=end>=0?f.path.slice(0,end):'';
    return '<li><div class="storage-name"><div><a class="storage-folder" href="'+e(folderHref(f.path))+'">'+libraryShortcutIcon('files')+'<span>'+e(f.name)+'</span></a><small>'+e([parent,Number(f.count).toLocaleString()+' '+(f.count===1?'PDF':'PDFs')].filter(Boolean).join(' · '))+'</small></div></div></li>';
   }).join('');
   results.innerHTML=(!folders&&!rows?'<p class="storage-empty" role="status">No folders or files match.</p>':'')+
    (folders?'<section aria-label="Matching folders"><h2 class="file-search-section-title">Folders</h2><ul class="storage-list">'+folders+'</ul></section>':'')+
    (rows?'<section aria-label="Matching files"><h2 class="file-search-section-title">Files</h2><ul class="storage-list">'+rows+'</ul></section>':'')+
    (page>1||found.has_more?'<nav class="files-pager" aria-label="File search pages">'+(page>1?'<button type="button" data-search-page="'+(page-1)+'">Previous</button>':'')+'<span>Page '+page+'</span>'+(found.has_more?'<button type="button" data-search-page="'+(page+1)+'">Next</button>':'')+'</nav>':'');
  }catch(error){if(error.name!=='AbortError'&&current===request)results.textContent=error.message;}
 }
 field.addEventListener('input',()=>{clearTimeout(timer);request?.abort();timer=setTimeout(search,220);});
 form.addEventListener('submit',ev=>{ev.preventDefault();clearTimeout(timer);void search()});
 results.addEventListener('click',ev=>{
  const next=ev.target.closest('[data-search-page]');if(next){void search(Number(next.dataset.searchPage));return;}
 });
}


let opdsState=null,opdsPassword='',opdsPending=false,opdsMessage='';
function opdsSettings(){
 return '<section class="settings-section" aria-labelledby="opds-title"><h2 id="opds-title">OPDS</h2><p>Browse and download your saved library from compatible reading apps. Disabled by default.</p><label class="download-history-switch"><input id="opds-enabled" type="checkbox" disabled> Enable OPDS catalog</label><div id="opds-access" hidden><label for="opds-url">Catalog URL</label><input id="opds-url" readonly aria-label="Catalog URL"><div class="formactions"><button id="opds-copy" type="button" class="btn">Copy URL</button></div><p>Username: <strong>rdm</strong></p><div id="opds-new-key" hidden><label for="opds-password">Access password (shown once)</label><input id="opds-password" readonly autocomplete="off" spellcheck="false"><div class="formactions"><button id="opds-copy-password" type="button" class="btn">Copy password</button></div></div><p>Use this separate password in your reader. Generating a new one revokes the old one. Use HTTPS for remote access.</p><div class="formactions"><button id="opds-rotate" class="btn" type="button">Generate new password</button></div></div><p id="opds-status" class="small" role="status"></p></section>';
}
function mountOpds(c){
 const enabled=c.querySelector('#opds-enabled'), access=c.querySelector('#opds-access');
 if(!enabled||!access)return;
 const input=c.querySelector('#opds-url'),pw=c.querySelector('#opds-password'),newKey=c.querySelector('#opds-new-key'),status=c.querySelector('#opds-status'),rotate=c.querySelector('#opds-rotate');
 const refresh=()=>{
  if(!enabled.isConnected)return;
  enabled.disabled=opdsPending||!opdsState;
  enabled.checked=!!opdsState?.enabled;
  access.hidden=!opdsState?.enabled;
  input.value=location.origin+(opdsState?.path||'/opds');
  newKey.hidden=!opdsPassword;
  pw.value=opdsPassword;
  rotate.disabled=opdsPending;
  status.textContent=opdsMessage;
 };
 const current=()=>document.querySelector('#opds-enabled')===enabled;
 async function write(value,rotateKey=false){
  if(opdsPending)return;
  opdsPending=true;opdsMessage='Saving…';refresh();
  try{
   opdsState=await api('/opds/settings','PUT',{enabled:value,rotate:rotateKey});
   if(opdsState.password){opdsPassword=opdsState.password;delete opdsState.password;}
   if(!opdsState.enabled)opdsPassword='';
   opdsMessage=opdsState.enabled?'OPDS is enabled.':'OPDS is disabled.';
  }catch(err){opdsMessage=err.message||'Unable to save OPDS settings.';}
  finally{opdsPending=false;if(current())refresh();else{const node=document.querySelector('#content');if(node)mountOpds(node);}}
 }
 async function copy(field){
  try{await navigator.clipboard.writeText(field.value);opdsMessage='Copied.'}
  catch{field.focus();field.select();opdsMessage='Copy the selected text.'}
  refresh();
 }
 enabled.onchange=()=>write(enabled.checked);
 rotate.onclick=()=>write(true,true);
 c.querySelector('#opds-copy').onclick=()=>copy(input);
 c.querySelector('#opds-copy-password').onclick=()=>copy(pw);
 refresh();
 if(!opdsState&&!opdsPending){
  opdsPending=true;opdsMessage='Loading…';refresh();
  api('/opds/settings').then(result=>{opdsState=result;opdsMessage=''}).catch(err=>{opdsMessage=err.message||'Could not load OPDS settings.'}).finally(()=>{opdsPending=false;if(current())refresh();else{const node=document.querySelector('#content');if(node&&node.querySelector('#opds-enabled'))mountOpds(node);}});
 }
}

function downloadSettings(){
 const limit=data.download_parallelism||1;
 const options=[1,2,3].map(n=>'<option value="'+n+'"'+(limit===n?' selected':'')+'>'+n+' at a time</option>').join('');
 return '<section class="settings-section" aria-labelledby="download-settings-title"><h2 id="download-settings-title">Downloads</h2><form id="downloadSettingsForm"><label for="download-parallelism">Simultaneous downloads</label><select id="download-parallelism" name="limit">'+options+'</select><p>Lowering the limit lets active downloads finish before more start.</p><div class="formactions"><button class="primary" type="submit">Save download limit</button></div></form><form id="downloadSizeForm"><label for="max-download-mib">Maximum file download size (MiB)</label><input id="max-download-mib" name="mib" type="number" min="1" max="16384" step="1" required value="'+e(data.max_download_mib||2048)+'"><p>Magazine PDF downloads. The default is 2048 MiB (2 GiB). Changes apply to downloads that start after saving.</p><div class="formactions"><button class="primary" type="submit">Save maximum file size</button></div></form><form id="downloadHistoryForm"><label class="download-history-switch"><input type="checkbox" name="enabled" '+(data.auto_clear_completed_downloads?'checked':'')+'> Auto-clear completed download history</label><p>Hide existing and future completed downloads from history. Saved PDFs and other download history stay untouched.</p><div class="formactions"><button class="primary" type="submit">Save history setting</button></div></form>'+autoSettingsBlock()+'</section>';
}
function accountSettings(){
 return `<section class="settings-section account-settings" aria-labelledby="account-settings-title">
 <div><h2 id="account-settings-title">Account</h2><p>Signed in as <strong>admin</strong></p></div>
 <div class="account-settings-actions">
 <a class="btn" href="/account/password">Change password</a>
 <form method="post" action="/logout"><button class="btn" type="submit">Sign out</button></form>
 </div></section>`;
}
function gutenbergView(c){
 if(c.querySelector('#rdm-books'))return;
 const discovery=root==='discover', lang=discovery?'en':'';
 c.innerHTML='<div class="storage-page" id="rdm-books"><div class="storage-header"><div><h1>'+(discovery?'Books':root==='files'?'Book files':'My books')+'</h1><p id="gb-intro">'+(discovery?'Discover free ebooks':'Saved EPUBs')+'</p></div></div><nav class="comic-tabs'+(root==='files'?' files-format-tabs':'')+'" aria-label="Library type"><a href="/'+root+'">Magazines</a><a href="/'+root+'/books" aria-current="page">Books</a>'+(root==='files'?snapshotTab():'')+'</nav><form id="gb-filters" role="search"><div class="gb-search"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15 15 5 5"/></svg><input id="gb-q" type="search" autocomplete="off" aria-label="Search by book title or author" placeholder="Search by title or author" maxlength="180"></div><div class="gb-filter-line"><select id="gb-source" aria-label="Book source"><option value="all">All sources</option><option value="gutenberg">Project Gutenberg</option><option value="wikisource">Wikisource</option><option value="openlibrary">Open Library</option></select><select id="gb-lang" aria-label="Language"><option value="">All languages</option><option value="en">English</option><option value="fr">French</option><option value="de">German</option><option value="es">Spanish</option><option value="it">Italian</option><option value="pt">Portuguese</option></select><select id="gb-genre" aria-label="Genre"><option value="">All genres</option><option value="fiction">Fiction</option><option value="history">History</option><option value="science">Science</option><option value="biography">Biography</option><option value="poetry">Poetry</option><option value="mystery">Mystery</option><option value="adventure">Adventure</option><option value="philosophy">Philosophy</option><option value="travel">Travel</option></select></div></form><div class="gb-summary"><strong id="gb-count" role="status">Loading the catalog…</strong><small>EPUB</small></div><p id="gb-feedback" role="status"></p><section id="gb-results"></section><dialog id="gb-reader" aria-labelledby="gb-reader-title"><div class="gb-reader-bar"><button id="gb-reader-close" class="gb-reader-action" type="button" aria-label="Close reader" autofocus><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg></button><div class="gb-reader-title-wrap"><h2 id="gb-reader-title"></h2><small id="gb-reader-author"></small></div><a id="gb-reader-download" class="gb-reader-action" aria-label="Download EPUB" title="Download EPUB" download><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m-4-4 4 4 4-4M5 16v4h14v-4"/></svg></a></div><p id="gb-reader-status" role="status"></p><iframe id="gb-reader-page" title="Read-only book section" sandbox="" referrerpolicy="no-referrer"></iframe><div class="gb-reader-footer"><button id="gb-reader-prev" class="gb-reader-action" type="button" aria-label="Previous section">‹</button><div id="gb-reader-progress">Section 1</div><button id="gb-reader-next" class="gb-reader-action" type="button" aria-label="Next section">›</button></div></dialog></div>';
 const css=document.createElement('style');css.textContent='#rdm-books{max-width:960px;margin-inline:auto}#rdm-books h1{font-size:clamp(1.5rem,4.3vw,2rem);letter-spacing:-.04em;margin:0}#gb-intro{font-size:.83rem;margin:.2rem 0;color:var(--muted)}#gb-filters{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:.7rem;margin:1rem 0}#rdm-books .gb-search{display:flex;align-items:center;gap:.6rem;border:1px solid var(--line);border-radius:8px;background:var(--panel);padding:0 .6rem;min-width:0}#rdm-books .gb-search:focus-within{border-color:var(--accent)}#rdm-books .gb-search svg{width:17px;height:17px;color:var(--muted);flex:none}#gb-q{width:100%;min-width:0;border:0!important;outline:0;box-shadow:none;padding:.6rem 0;font-size:16px;background:transparent;color:var(--text)} .gb-filter-line{display:flex;gap:.45rem;min-width:0;align-items:center}.gb-filter-line select{min-width:0;padding:.54rem .5rem;font-size:.87rem;border-radius:7px}.gb-summary{display:flex;align-items:center;justify-content:space-between;padding:.45rem .1rem;color:var(--muted);font-size:.77rem}.gb-summary strong{color:var(--text);font-weight:640}#gb-feedback:empty{display:none}#gb-feedback{font-size:.81rem;color:var(--accent);margin:.2rem 0}.gb-list{list-style:none;margin:0;padding:0;border-top:1px solid var(--line)}.gb-row{display:grid;grid-template-columns:34px minmax(0,1fr) auto;align-items:center;gap:.7rem;padding:.64rem .15rem;border-bottom:1px solid var(--line);min-height:55px}.gb-mark{display:grid;place-items:center;width:32px;height:34px;border-radius:7px;background:color-mix(in srgb,var(--accent) 10%,transparent);color:var(--accent)}.gb-mark svg{width:18px;height:18px}.gb-title{display:block;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:.91rem;font-weight:650;line-height:1.3;overflow-wrap:anywhere}.gb-meta{display:block;margin-top:.21rem;font-size:.73rem;line-height:1.25;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.gb-action{display:inline-flex;align-items:center;gap:.3rem;justify-content:center;min-height:36px;padding:.3rem .48rem;border:0;border-radius:6px;background:transparent;color:var(--accent);font:inherit;font-size:.74rem;font-weight:650;text-decoration:none;cursor:pointer;white-space:nowrap}.gb-action:hover{background:var(--dim)}.gb-action svg{width:17px;height:17px}.gb-action:disabled{opacity:.6}.gb-empty{padding:.8rem 0;color:var(--muted);font-size:.85rem} @media(max-width:600px){#gb-filters{grid-template-columns:1fr;gap:.55rem} .gb-filter-line{display:grid;grid-template-columns:1fr 1fr;width:100%}#gb-source{grid-column:1/-1}.gb-filter-line>*{min-width:0;width:100%} .gb-row{gap:.53rem;grid-template-columns:30px minmax(0,1fr) auto} .gb-mark{width:28px;height:31px}.gb-filter-line select{font-size:16px}}';css.textContent+="#gb-reader{position:fixed;inset:0;width:100%;height:100%;height:100dvh;max-width:none;max-height:none;margin:0;padding:0;border:0;background:var(--panel);color:var(--text);overflow:hidden}#gb-reader:not([open]){display:none}#gb-reader[open]{display:flex;flex-direction:column}body:has(#gb-reader[open]){overflow:hidden}#gb-reader::backdrop{background:var(--bg)}\n#rdm-books .gb-reader-bar,#rdm-books .gb-reader-footer{display:grid;grid-template-columns:44px minmax(0,1fr) 44px;align-items:center;gap:.5rem;padding:.25rem .7rem;min-height:53px;background:var(--panel);border-bottom:1px solid var(--line)}\n#rdm-books .gb-reader-footer{border-top:1px solid var(--line);border-bottom:0;padding-bottom:max(.25rem,env(safe-area-inset-bottom))}\n#rdm-books .gb-reader-title-wrap{text-align:center;min-width:0}#gb-reader-title{font-size:.88rem;line-height:1.3;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#gb-reader-author{display:block;font-size:.69rem;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}\n#rdm-books .gb-reader-action{display:grid;place-items:center;width:44px;height:44px;padding:0;margin:0;border:0;border-radius:7px;background:transparent;color:var(--text);cursor:pointer;font-size:26px;text-decoration:none}#rdm-books .gb-reader-action svg{width:22px;height:22px}#rdm-books .gb-reader-action:hover,#rdm-books .gb-reader-action:focus-visible{background:var(--dim);color:var(--accent)}#rdm-books .gb-reader-action:disabled{opacity:.35}\n#gb-reader-page{display:block;flex:1 1 auto;width:100%;height:0;min-height:0;border:0;background:var(--panel)}#gb-reader-status{font-size:.8rem;color:var(--muted);text-align:center;margin:.35rem}#gb-reader-status:empty{display:none}#gb-reader-progress{font-size:.78rem;font-weight:650;text-align:center;color:var(--muted)}\n#rdm-books .gb-book-actions{display:flex;align-items:center;gap:.14rem}#rdm-books .gb-file-action{padding:.3rem;width:36px;justify-content:center;color:var(--muted)}#rdm-books .gb-read-action{color:var(--accent);padding:.3rem .42rem}#rdm-books .gb-download-progress{grid-column:2/-1;min-width:0;margin:-.25rem .2rem .15rem 0;display:grid;gap:.3rem}#rdm-books .gb-download-progress-label{display:flex;align-items:center;justify-content:space-between;gap:.5rem;font-size:.72rem;color:var(--muted)}#rdm-books .gb-download-progress-label strong{font-weight:650;color:var(--text);white-space:nowrap}#rdm-books .gb-download-progress progress{width:100%;height:5px;border:0;border-radius:5px;overflow:hidden;appearance:none;background:var(--line);accent-color:var(--accent)}#rdm-books .gb-download-progress progress::-webkit-progress-bar{background:var(--line);border-radius:5px}#rdm-books .gb-download-progress progress::-webkit-progress-value{background:var(--accent);border-radius:5px;transition:width .25s linear}#rdm-books .gb-download-progress progress::-moz-progress-bar{background:var(--accent);border-radius:5px}#rdm-books .gb-download-progress[data-state=error] progress{display:none}"; c.querySelector('#rdm-books').prepend(css);
 const el=n=>c.querySelector('#gb-'+n),search=el('q'),list=el('results'),status=el('feedback');el('lang').value=lang;el('source').value='all';
 const reader=el('reader'),chapterFrame=el('reader-page');let readerBook=null,sections=0,sectionNumber=1,openFrom=null,readerToken=0;
 function sectionShow(n){
  if(!readerBook||n<1||n>sections)return;
  sectionNumber=n;chapterFrame.src='/api/gutenberg/books/'+readerBook.id+'/reader/'+n;
  el('reader-progress').textContent='Section '+n+' of '+sections;
  el('reader-prev').disabled=n===1;el('reader-next').disabled=n===sections;
 }
 async function readBook(book,from){
  const token=++readerToken;readerBook=book;sections=0;openFrom=from;
  el('reader-title').textContent=book.title;el('reader-author').textContent=book.authors||'';
  el('reader-download').href='/api/gutenberg/books/'+book.id+'/file';el('reader-progress').textContent='Opening…';
  el('reader-status').textContent='Opening the EPUB…';el('reader-prev').disabled=true;el('reader-next').disabled=true;chapterFrame.removeAttribute('src');
  if(!reader.open)reader.showModal();
  try{
   const data=await api('/gutenberg/books/'+book.id+'/reader');
   if(token!==readerToken||!reader.open)return;
   sections=Number(data.chapters);el('reader-status').textContent='';sectionShow(1);
  }catch(err){if(token===readerToken)el('reader-status').textContent=err.message||'Unable to read this EPUB.';}
 }
 el('reader-prev').onclick=()=>sectionShow(sectionNumber-1);el('reader-next').onclick=()=>sectionShow(sectionNumber+1);
 el('reader-close').onclick=()=>reader.close();
 reader.addEventListener('close',()=>{++readerToken;chapterFrame.removeAttribute('src');readerBook=null;if(openFrom?.isConnected)openFrom.focus({preventScroll:true});openFrom=null;});
 let revision=0,timer,current;
 const symbol='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h4a3 3 0 0 1 3 3v13a3 3 0 0 0-3-3H5zM19 4h-4a3 3 0 0 0-3 3v13a3 3 0 0 1 3-3h4z"/></svg>';
 const downloadIcon='<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m-4-4 4 4 4-4M5 16v4h14v-4"/></svg>';
 async function refresh(page=1){
  const n=++revision;current?.abort();current=new AbortController();
  const pending=current;
  const params={q:search.value,language:el('lang').value,genre:el('genre').value,source:el('source').value,page,owned:!discovery};
  const valid=()=>n===revision&&list.isConnected;
  const get=source=>api('/gutenberg/books?'+new URLSearchParams({...params,source}),'GET',undefined,pending.signal);
  const show=(r,append=false,waiting=false)=>{
   if(!valid())return;
   const sourceName=({gutenberg:'Project Gutenberg',wikisource:'Wikisource',openlibrary:'Open Library',all:'All sources'})[el('source').value];
   el('intro').textContent=discovery?(r.total?(r.partial?'At least ':'')+r.total.toLocaleString()+' catalog entries · '+sourceName:sourceName+' · Free ebooks'):(root==='files'?'Your saved EPUB files':'Your downloaded EPUBs');
   el('count').textContent=r.refreshing&&!r.total?'Building the local catalog…':r.count.toLocaleString()+(r.count===1?' matching entry':' matching entries');
   if(waiting)el('count').textContent += ' · Searching Open Library…';
   if(r.error)status.textContent=r.error;
   if(!append)list.replaceChildren();
   else list.querySelectorAll('.gb-empty,.files-pager').forEach(node=>node.remove());
   const ul=append&&list.querySelector('.gb-list')||document.createElement('ul');ul.className='gb-list';
   for(const book of r.items){
    const row=document.createElement('li'),mark=document.createElement('span'),info=document.createElement('div'),title=document.createElement('strong'),meta=document.createElement('small');
    row.className='gb-row';row.dataset.bookId=book.id;mark.className='gb-mark';mark.innerHTML=symbol;title.className='gb-title';title.textContent=book.title;title.title=book.title;meta.className='gb-meta';meta.textContent=(book.authors||'Unknown author')+' · '+(({wikisource:'Wikisource',openlibrary:'Open Library',gutenberg:'Gutenberg'})[book.source]||'Book')+(root==='files'&&book.relative?' · '+fmt(book.size||0):'');info.style.minWidth='0';info.append(title,meta);if(book.source==='openlibrary'&&!book.relative){const availability=document.createElement('span');availability.className='gb-meta';availability.textContent=book.unavailable?'Unavailable: '+book.unavailable:'Public listing · EPUB checked when saving';availability.title=availability.textContent;info.append(availability);}if(['wikisource','openlibrary'].includes(book.source)&&book.origin){try{const u=new URL(book.origin);if(u.protocol==='https:'&&['en.wikisource.org','openlibrary.org'].includes(u.hostname)){const credit=document.createElement('a');credit.className='gb-meta';credit.href=u.href;credit.textContent=book.source==='openlibrary'?'Public edition & source':'Source & attribution';credit.target='_blank';credit.rel='noopener noreferrer';info.append(credit);}}catch{}}row.append(mark,info);
    if(book.relative){
     const actions=document.createElement('div'),read=document.createElement('button'),link=document.createElement('a');
     actions.className='gb-book-actions';read.type='button';read.className='gb-action gb-read-action';read.textContent='Read';read.onclick=()=>readBook(book,read);read.setAttribute('aria-label','Read '+book.title);
     link.className='gb-action gb-file-action';link.href='/api/gutenberg/books/'+book.id+'/file';link.innerHTML=downloadIcon;link.title='Download saved EPUB';link.setAttribute('aria-label','Download EPUB');link.download='';
     title.style.cursor='pointer';title.onclick=()=>readBook(book,read);actions.append(read,link);row.append(actions);
    }else if(book.unavailable){const unavailable=document.createElement('span');unavailable.className='gb-meta';unavailable.textContent='Unavailable';unavailable.title=book.unavailable;row.append(unavailable);
    }else{
     const button=document.createElement('button');button.type='button';button.className='gb-action';button.innerHTML=downloadIcon+' Save';button.setAttribute('aria-label','Save '+book.title);button.onclick=async()=>{
      button.disabled=true;button.textContent='Saving…';status.textContent='';
      row.querySelector('.gb-download-progress')?.remove();
      const panel=document.createElement('div');panel.className='gb-download-progress';panel.dataset.state='checking';
      const label=document.createElement('div');label.className='gb-download-progress-label';
      const stage=document.createElement('span'),measure=document.createElement('strong'),bar=document.createElement('progress');
      stage.textContent='Checking download…';bar.setAttribute('aria-label','Book download progress');
      label.append(stage,measure);panel.append(label,bar);row.append(panel);
      let active=true,polling=false,timerId,received=0,total=0;
      function paint(p,finished=false){
       if(!panel.isConnected)return;
       if(p.stage==='idle'||p.stage==='error'||(p.stage==='complete'&&!finished))return;
       const bytes=Number(p.received)||0,max=Number(p.total)||0;
       received=bytes;total=max;panel.dataset.state=p.stage;
       stage.textContent=p.stage==='checking'?'Checking source…':p.stage==='saving'?'Verifying and saving…':p.stage==='complete'?'Saved':'Downloading…';
       if(max>0){const percent=Math.min(100,Math.floor(bytes/max*100));bar.max=max;bar.value=Math.min(bytes,max);measure.textContent=percent+'% · '+fmt(bytes)+' / '+fmt(max);}
       else {bar.removeAttribute('value');measure.textContent=bytes>0?fmt(bytes)+' downloaded':'';}
      }
      async function poll(){
       if(!active||polling||!panel.isConnected)return;
       polling=true;
       try{const p=await api('/gutenberg/books/'+book.id+'/progress');if(active)paint(p);}
       catch{}finally{polling=false;}
      }
      timerId=setInterval(poll,450);
      try{
       await api('/gutenberg/books/'+book.id+'/download','POST',{});
       active=false;clearInterval(timerId);
       if(panel.isConnected){
        paint({stage:'complete',received:total||received||1,total:total||received||1},true);measure.textContent=total||received?'100% · '+fmt(total||received):'100%';
        status.textContent='Saved to My Library → Books.';await new Promise(resolve=>setTimeout(resolve,600));
       }
       if(list.isConnected)await refresh(page);
      }catch(err){
       active=false;clearInterval(timerId);panel.dataset.state='error';stage.textContent='Download failed';measure.textContent='';status.textContent=err.message||'Download failed';const unavailable=book.source==='openlibrary'&&[403,404,413].includes(err.status)&&!String(err.message).includes('Search for it again');if(unavailable){stage.textContent=err.message||'Unavailable';button.textContent='Unavailable';button.disabled=true;}else{button.innerHTML=downloadIcon+' Retry';button.disabled=false;}
      }
     };row.append(button);
    }
    ul.append(row);
   }
   if(!ul.isConnected)list.append(ul);
   if(!ul.children.length){const p=document.createElement('p');p.className='gb-empty';p.textContent=r.refreshing?'Refreshing the selected book catalog. This only happens occasionally.':search.value?'No matching books.':discovery?'No titles match these filters.':'Download a book in Discovery to get started.';list.append(p);}
   const pages=r.page_count||Math.max(1,Math.ceil(r.count/30));if(pages>1){const nav=document.createElement('nav');nav.className='files-pager';if(page>1){const b=document.createElement('button');b.className='btn';b.textContent='Previous';b.onclick=()=>refresh(page-1);nav.append(b);}const span=document.createElement('span');span.textContent='Page '+page+' of '+pages;nav.append(span);if(page<pages){const b=document.createElement('button');b.className='btn';b.textContent='Next';b.onclick=()=>refresh(page+1);nav.append(b);}list.append(nav);}
   if(r.refreshing&&!waiting){clearTimeout(timer);timer=setTimeout(()=>refresh(page),2200);}
  };
  try{
   if(discovery&&params.source==='all'){
    // The remote library can take up to 45s; let local sources render first.
    // Do not rebuild existing rows when the remote results arrive (a user may be saving a book).
    const settle=source=>get(source).then(r=>({r}),err=>({err,source}));
    const remote=settle('openlibrary');
    const localRequests=await Promise.all([settle('gutenberg'),settle('wikisource')]);
    if(!valid())return;
    const locals=localRequests.filter(x=>x.r).map(x=>x.r);
    const localErrors=localRequests.filter(x=>x.err&&x.err.name!=='AbortError').map(x=>x.source+': '+x.err.message);
    const rows=[];
    for(let i=0;i<Math.max(0,...locals.map(x=>x.items.length));i++)for(const result of locals){if(result.items[i])rows.push(result.items[i]);}
    if(!params.q)rows.sort((a,b)=>a.title.localeCompare(b.title,undefined,{sensitivity:'base'}));
    const totals={items:rows,total:locals.reduce((a,r)=>a+r.total,0),count:locals.reduce((a,r)=>a+r.count,0),
     page_count:Math.max(1,...locals.map(x=>x.page_count||1)),refreshing:locals.some(x=>x.refreshing),
     error:locals.map(x=>x.error).filter(Boolean).concat(localErrors).join(' '),partial:true};
    show(totals,false,true);
    const result=await remote;
    if(!valid())return;
    if(result.r){
     const r=result.r;
     show({...totals,items:r.items,total:totals.total+r.total,count:totals.count+r.count,
      page_count:Math.max(totals.page_count,r.page_count||1),partial:localErrors.length>0||locals.some(x=>x.partial)||Boolean(r.partial),
      error:[totals.error,r.error].filter(Boolean).join(' ')},true);
    }else{
     show({...totals,items:[],error:[totals.error,result.err?.message?'Open Library: '+result.err.message:'Open Library unavailable.'].filter(Boolean).join(' ')},true);
    }
   }else show(await get(params.source));
  }catch(err){if(valid()&&err.name!=='AbortError')el('count').textContent=err.message||'Could not load books';}
 }
 search.oninput=()=>{clearTimeout(timer);++revision;current?.abort();const remote=discovery&&['all','openlibrary'].includes(el('source').value);timer=setTimeout(()=>refresh(),remote?900:200)};el('lang').onchange=()=>{clearTimeout(timer);refresh();};el('genre').onchange=()=>{clearTimeout(timer);refresh();};el('source').onchange=()=>{clearTimeout(timer);const noGenre=['wikisource','openlibrary'].includes(el('source').value);el('genre').disabled=noGenre;if(noGenre)el('genre').value='';refresh();};el('filters').onsubmit=ev=>{ev.preventDefault();clearTimeout(timer);refresh();};refresh();
}

function render(){const c=$('#content');if(parts[1]==='books'&&['discover','library','files'].includes(root)){RdmLibraryShell.setWorkspaceNav(root);$('#crumb').textContent='Books';gutenbergView(c);return;}if(missingLibraryPage){RdmLibraryShell.setWorkspaceNav('library');$('#crumb').textContent='Missing';renderLibraryMissing(c);return;}const navView=section==='sources'&&mode==='catalog'?'source-catalog':section;RdmLibraryShell.setWorkspaceNav(navView);if(organizePage){$('#crumb').textContent='Organize Files';if(!$('#organizeFilesPage'))organizeFilesView(c);return;}if(zipImportPage){location.replace('/library?tab=magazines');return;}$('#crumb').textContent=({indexer:'Search Archive',discover:'Discover','public-domain':'Public domain',library:'My Library','whats-new':'What’s New',files:'Files',downloads:'Downloads',sources:'My Sources',settings:'Settings',issues:'Issue',about:'About','source-catalog':'Catalog'})[navView]||'Workspace';if(root==='about'){c.replaceChildren($('#aboutContent').content.cloneNode(true));return}if(root==='files'){if(parts[1]==='snapshots')webSnapshots(c);else renderFilesPage(c);return}if(root==='whats-new'){whatsNew(c);return}if(root==='indexer'){indexView();return}if(root==='public-domain'&&parts[1]==='search'){c.innerHTML=remoteView();return}if(isGroup){c.innerHTML=groupView();if(libraryOverview)watchLibraryCoverScan();if(discoveryOverview||libraryOverview)$('#cards')?.insertAdjacentHTML('afterend','<div class="formactions"><button id="overviewMore" type="button" hidden onclick="showMoreTitles()"></button></div>');if($('#search')){if($('#decade')){$('#decade').value=decade;$('#decade').onchange=ev=>{decade=ev.target.value;renderCards()}}$('#sort').value=sort;$('#sort').onchange=ev=>{sort=ev.target.value;titleLimit=overviewPageSize;if(discoveryOverview){discoverSummaries=null;searchRequest?.abort();void lookupIssues(++searchToken)}renderCards()};$('#search').oninput=ev=>{
 query=ev.target.value;matches=null;
 const token=++searchToken;
 titleLimit=overviewPageSize;libraryQueryResult=null;if(discoveryOverview)discoverSummaries=null;
 clearTimeout(searchDelay);searchRequest?.abort();
 renderCards();
 if(discoveryOverview||query.trim())searchDelay=setTimeout(()=>lookupIssues(token),250);
};
 if(discoveryOverview)$('#discoverTitlesOnly').onchange=ev=>{
  discoverTitlesOnly=ev.target.checked;RdmDiscover.saveTitlesOnly(discoverTitlesOnly);
  clearTimeout(searchDelay);searchRequest?.abort();discoverSummaries=null;renderCards();lookupIssues(++searchToken);
 };
 renderCards()}return}
if(section==='downloads'){downloadsView(c);return}
if(section==='sources'){if(parts[2]==='catalog'){renderSourceCatalog(c);return}if(parts[2]==='new'){if(c.querySelector('#sourceForm'))return;c.innerHTML=sourceForm();submit('#sourceForm',async x=>{const r=await api('/sources','POST',x);location.href='/admin/sources/'+r.id});void loadRecentSourcePicks(c.querySelector('.source-add-recent'));return}if(id){const s=data.sources.find(x=>x.id===id);c.innerHTML=s?sourceDetail(s):'<p><a href="/admin/sources">← All sources</a></p>'+empty('Source not found.');return}renderSourceList(c);return}
if(section==='settings'){c.innerHTML=`<div class="settings-page">`+heading('PREFERENCES','Settings','Manage your account and downloads.')+accountSettings()+downloadSettings()+opdsSettings()+RdmCatalogPush.section()+'</div>';void RdmCatalogPush.mount(c);mountOpds(c);loadAutoTitles();submit('#downloadSettingsForm',async x=>{await api('/jobs/parallelism','PUT',{limit:Number(x.limit)});toast('Download limit saved')});submit('#downloadHistoryForm',async x=>{const result=await api('/jobs/auto-clear-completed','PUT',{enabled:x.enabled==='on'});data.auto_clear_completed_downloads=result.enabled;toast('Download history setting saved')});submit('#downloadSizeForm',async x=>{const result=await api('/jobs/max-download-size','PUT',{mib:Number(x.mib)});data.max_download_mib=result.mib;toast('Maximum file size saved')});return}
if(root==='issues'){if(parts[1]==='new'){if(!$('#issueForm'))manualPdfView(c);return}let i=data.issues.find(x=>x.id===id);if(!i){c.innerHTML=empty('Issue not found.');return}let back=`<p><a href="/${i.rights?'public-domain':'discover'}/${i.publication_id}">← ${e(i.publication)}</a></p>`;if(mode==='read'){c.innerHTML=back+heading('READER',i.publication+' · '+i.title,'Read the downloaded PDF.',i.downloaded?link('/api/read/'+id,'Open PDF'):'')+(i.downloaded?`<iframe class="pdfreader" title="PDF reader" src="/api/read/${id}"></iframe>`:empty('Download this issue first.'));return}if(mode==='pdf'){c.innerHTML=back+heading('PDF SOURCE','Attach PDF',i.publication+' · '+i.title)+`<div class="panel settings"><form id="pdfForm"><label>Authorized direct PDF URL</label><input name="url" type="url" required><div class="formactions">${link('/issues/'+id,'Cancel')}<button class="primary">Attach PDF</button></div></form></div>`;submit('#pdfForm',async x=>{await api('/issues/'+id+'/pdf','POST',x);location.href='/issues/'+id});return}c.innerHTML=magazineIssueDetail(i,back);return}c.innerHTML=empty('Page not found.')}
function gapNotice(list){
 const nums=[...new Set(list.map(i=>i.title.match(/\bissue\s+#?(\d+)\b/i)?.[1]).filter(Boolean).map(Number))].sort((a,b)=>a-b);
 if(nums.length<2)return '';
 const gaps=[];for(let n=nums[0];n<nums.at(-1)&&gaps.length<20;n++){if(n-nums[0]>10000)break;if(!nums.includes(n))gaps.push(n)}
 return gaps.length?`<p class="small">Possible issue-number gaps in this view: ${gaps.join(', ')}${gaps.length===20?' …':''}. Numbering may restart by volume; archive completeness is not guaranteed.</p>`:'';
}
let bulkPending=false,bulkConfirming=false;
function titleDownloadable(){
  if(!id || !['discover','public-domain'].includes(root)) return [];
  const queued=new Set(data.jobs.filter(active).map(j=>j.issue_id));
  return data.issues.filter(i=>i.publication_id===id && !!i.rights===(root==='public-domain') &&
    !optionalExtra(i) && !i.catalog_only && !i.downloaded && !queued.has(i.id));
}
function syncTitleBulk(){
  const button=$('#titleBulk'); if(!button)return;
  const n=titleDownloadable().length;
  button.disabled=bulkPending||!n;
  (button.querySelector('span')||button).textContent=bulkPending?'Queuing…':'Download All'+(n?' ('+n+')':'');
  button.title=n?'Queues newest first, one download at a time':'No more downloadable issues for this title';
}
function confirmTitleBulk(count,button){
  const dialog=document.createElement('dialog');
  if(typeof dialog.showModal!=='function'){
    toast('This browser can’t show the download confirmation. Download issues individually.');
    return Promise.resolve(false);
  }
  const n=count.toLocaleString(), issue=count===1?'issue':'issues', download=count===1?'download':'downloads';
  dialog.className='title-bulk-dialog';
  dialog.setAttribute('aria-labelledby','title-bulk-heading');
  dialog.setAttribute('aria-describedby','title-bulk-description');
  dialog.innerHTML='<form method="dialog"><h2 id="title-bulk-heading">Download '+n+' '+issue+'?</h2>'+
    '<p id="title-bulk-description">Already downloaded or queued issues and optional extras are skipped. This includes issues outside your current filters.</p>'+
    '<div class="title-bulk-actions"><button value="cancel" autofocus>Cancel</button>'+
    '<button class="primary" value="queue">Queue '+n+' '+download+'</button></div></form>';
  return new Promise(resolve=>{
    dialog.addEventListener('close',()=>{
      const accepted=dialog.returnValue==='queue';
      dialog.remove();
      if(button.isConnected)button.focus({preventScroll:true});
      resolve(accepted);
    },{once:true});
    document.body.append(dialog);
    try {dialog.showModal();}
    catch {dialog.remove();toast('Could not open the download confirmation.');resolve(false);}
  });
}
async function bulk(button){
  let n=titleDownloadable().length;
  if(bulkPending||bulkConfirming||!n)return;
  bulkConfirming=true;
  try {
    while(n){
      if(!await confirmTitleBulk(n,button))return;
      const current=titleDownloadable().length;
      if(!current){toast('No more downloadable issues for this title.');return;}
      if(current!==n){n=current;continue;}
      bulkPending=true; button.disabled=true;syncTitleBulk();
      try {
        const r=await api('/'+root+'/'+id+'/download-all','POST');
        await refresh();
        toast(r.queued+' queued'+(r.unavailable?' · '+r.unavailable+' need a PDF link':'')+(r.skipped?' · '+r.skipped+' already saved or queued':''));
      } catch(e) { toast(e.message); }
      finally {bulkPending=false;syncTitleBulk();}
      return;
    }
  } finally {bulkConfirming=false;}
}
function remoteView(){return `<p><a href="/public-domain">← Public domain</a></p>`+heading('PUBLIC ARCHIVES','Search archives','Find historical PDFs without importing the entire archive. Each selection is checked against the original item metadata.')+`<div class="panel settings"><form id="archiveForm" onsubmit="event.preventDefault();remotePage=1;runRemote()"><label>Archive</label><select name="source">${data.sources.filter(s=>s.enabled!==0&&s.kind==='public_archive').map(s=>`<option value="${s.id}">${e(s.name)}</option>`).join('')}</select><label>Magazine or journal title</label><input name="q" placeholder="Popular Mechanics"><div class="toolbar"><div><label>From year</label><input name="lo" type="number" min="1700" max="${data.public_domain_cutoff}" value="1800"></div><div><label>Through year</label><input name="hi" type="number" min="1700" max="${data.public_domain_cutoff}" value="${data.public_domain_cutoff}"></div></div><button class="primary" type="submit">Search archive</button></form><p class="small">Results are candidates, not confirmed downloads. Items with missing rights or restricted files will be refused when added. Modernist Journals issues are found by scanning its source.</p></div><div class="toolbar" id="remoteNav"></div><div class="grid" id="remoteCards"></div>`}
async function runRemote(){if(remoteBusy)return;const f=$('#archiveForm');if(!f)return;const x=Object.fromEntries(new FormData(f));remoteBusy=true;$('#remoteCards').innerHTML='<p class="small archive-waiting" role="status">Searching archive…</p>' ;$('#remoteNav').innerHTML='';try{remoteResults=await api('/archives/'+Number(x.source)+'/search?'+new URLSearchParams({q:x.q,page:remotePage,lo:x.lo,hi:x.hi}));let r=remoteResults;$('#remoteNav').innerHTML=`<span>${r.total} candidate records · page ${r.page}</span><button ${r.page<=1?'disabled':''} onclick="remotePage--;runRemote()">Previous</button><button ${r.page*20>=r.total||r.page>=1000?'disabled':''} onclick="remotePage++;runRemote()">Next</button>`;$('#remoteCards').innerHTML=r.items.map((i,n)=>`<article class="mag">${cover({image:i.cover,publication:i.title,title:i.date})}<h3>${e(i.title)}</h3><p>${e(i.date)}</p><div class="actions"><button onclick="addRemote(${Number(x.source)},${n},this)">Add to catalog</button><a class="btn" href="${e(i.page)}" target="_blank" rel="noopener noreferrer">Archive ↗</a></div></article>`).join('')||empty('No matching candidates. Try another title or archive.')}catch(err){$('#remoteCards').innerHTML=empty(err.message)}finally{remoteBusy=false}}
async function addRemote(sid,n,button){const item=remoteResults?.items[n];if(!item)return;button.disabled=true;try{const r=await api('/archives/'+sid+'/import','POST',{key:item.key});button.outerHTML=link('/issues/'+r.id,'View issue','primary');toast('Verified issue added to catalog')}catch(err){button.disabled=false;toast(err.message)}}
function submit(sel,fn){$(sel).onsubmit=ev=>{ev.preventDefault();const x=Object.fromEntries(new FormData(ev.target));act(()=>fn(x))}}
function queue(id){act(async()=>{const j=await api('/download/'+id,'POST');toast('Download queued');location.href='/downloads/'+j.id})}
function removeSource(id){if(confirm('Remove this source? Existing issues and files are kept.'))act(async()=>{await api('/sources/'+id,'DELETE');location.href='/admin/sources'})}
const scope=missingLibraryPage?'meta':libraryOverview?'library-titles':(zipImportPage||organizePage)?'meta':section==='sources'?(id?'source':parts[2]?'meta':'sources'):
 root==='indexer'&&parts[1]==='find'?'meta':root==='indexer'||(root==='public-domain'&&!isGroup)?'index':
 root==='downloads'?'downloads':root==='whats-new'?'updates':
 root==='files'?'files':root==='issues'&&id?'issue':
 root==='library'?'library':discoveryOverview?'meta':isGroup?(id?'publication':publicOverview?'public':'discover'):'meta';
const stateParams=new URLSearchParams({scope,item:id||0,compact_jobs:"true"});
if(scope==='files'||scope==='updates')stateParams.set('fast_overviews','true');
if(scope==='files'){
 const fileParams=new URLSearchParams(location.search);
 stateParams.set('folder',fileParams.get('folder')||'');
 const page=fileParams.get('page')||'1';
 if(/^\d{1,8}$/.test(page))stateParams.set('file_page',page);
}
const isLarge=discoveryOverview||['public','library','library-titles','updates'].includes(scope);
const dependencies={
 sources:['sources','issues'],source:['sources','issues','publications'],
 discover:['issues','sources','covers'],public:['issues','covers'],
 publication:['issues','covers','publications'],library:['issues','covers','publications'],'library-titles':['issues','covers','publications'],
 issue:['issues','covers'],files:['issues'],updates:['issues','jobs'],downloads:['jobs'],
 index:['issues','sources'],
};
let searchDelay,searchRequest;
let discoverTitlesOnly=discoveryOverview&&RdmDiscover.titlesOnly();
async function enrichDiscoverArt(rows,token,signal){
 const ids=rows.map(row=>Number(row.id)).filter(id=>Number.isSafeInteger(id)&&id>0);
 if(!ids.length||ids.length>48)return;
 try{
  const art=await api('/discover-title-art?'+new URLSearchParams({ids:ids.join(',')}),'GET',undefined,signal);
  if(token!==searchToken||!discoverSummaries)return;
  const list=discoverMode==='list';
  for(const incoming of rows){
   const t=discoverSummaries.titles.find(x=>x.id===incoming.id);
   const cover=publicCatalogCover(art[incoming.id]);
   if(!t||!cover||cover===t.public_cover)continue;
   t.public_cover=cover;
   const link=$('#cards a[href="/discover/'+Number(t.id)+'"]');
   const view=link?.querySelector('.discover-cover');
   if(view)view.outerHTML=discoverArt([],list,t);
  }
 }catch{}
}
async function lookupIssues(token,page=1){
 const controller=new AbortController();
 searchRequest=controller;
 try{
  if(discoveryOverview){
   const summary=await api('/discover-titles?'+new URLSearchParams({q:query.trim(),titles_only:discoverTitlesOnly,page,order:sort,...(/^\d{1,12}$/.test(new URLSearchParams(location.search).get('source_id')||'')?{source_id:new URLSearchParams(location.search).get('source_id')}:{})}),'GET',undefined,controller.signal);
   if(token===searchToken){
    const fresh=summary.titles;
    discoverSummaries=summary;renderCards();
    if(summary.page)void enrichDiscoverArt(fresh,token,controller.signal);
   }
   return;
  }
  if(libraryOverview){
   const result=query.trim()?await api('/library-titles?'+new URLSearchParams({q:query.trim().slice(0,300)}),'GET',undefined,controller.signal):null;
   if(token===searchToken){libraryQueryResult=result;renderCards()}
   return;
  }
  const ids=await api('/search?'+new URLSearchParams({...Object.fromEntries(stateParams),q:query.trim()}),
    'GET',undefined,controller.signal);
  if(token===searchToken){matches=new Set(ids);renderCards()}
 }catch(err){if(err.name!=='AbortError'&&!signingIn)toast(err.message)}
}
window.rdmDiscoverGoToPage=async function(page){
 if(!discoveryOverview||!discoverSummaries||!Number.isSafeInteger(page)||page<1||page>Math.max(1,Number(discoverSummaries.pages)||Math.ceil(Number(discoverSummaries.matches??discoverSummaries.titles.length)/overviewPageSize)))return false;
 clearTimeout(searchDelay);searchRequest?.abort();
 const token=++searchToken;
 await lookupIssues(token,page);
 return token===searchToken&&Number(discoverSummaries?.page)===page;
};
let refreshing=null,pollTimer,polling=false,lastSnapshot=0,failures=0;
function updateBadges(snapshot){
 const count=Number(snapshot.library_count||0);
 $('#libCount').textContent=count;
 try{sessionStorage.setItem('rdm.libraryCount',String(count))}catch{}
 $('#jobCount').textContent=snapshot.active_jobs.length;
 window.__rdmBadgeUpdated=Date.now();
 $('#sideFolder').textContent=snapshot.folder;
}
function refresh(){
 if(refreshing)return refreshing;
 refreshing=(async()=>{
  try{
   if(!ready&&discoveryOverview){if(!$('#cards'))render();void lookupIssues(++searchToken)}
   const next=await api('/state?'+stateParams);
   if(scope!=='downloads'&&scope!=='updates')next.jobs=next.active_jobs||[];
   data=next;lastSnapshot=Date.now();
   updateBadges(next);
   if(!ready){ready=true;if(!discoveryOverview||!$('#cards'))render()}
   else if(root==='indexer'){if(!parts[1])loadIndex()}
   else if(isGroup&&$('#cards')){
    // Keep filter controls and their focus; refresh the public-domain decade choices.
    const filter=$('#decade');
    if(filter){
     const years=[...new Set(data.issues.filter(i=>i.rights&&/^\d{4}/.test(i.date)).map(i=>Math.floor(Number(i.date.slice(0,4))/10)*10))];
     years.sort((a,b)=>publicOverview?a-b:b-a);
     filter.replaceChildren(new Option('All decades',''),...years.map(y=>new Option(y+'s',y)));
     filter.value=decade;
     if(!filter.value)decade='';
    }
    renderCards();
    if(discoveryOverview?(discoverSummaries?.page||1)===1:query.trim()){clearTimeout(searchDelay);searchRequest?.abort();lookupIssues(++searchToken)}
   }
   else if(missingLibraryPage){}
   else if(section==='settings')scanStatus();
   else if(['sources','source','downloads','updates','files'].includes(scope)||(scope==='issue'&&!mode)||(isGroup&&!$('#cards')))render();
  }catch(err){
   if(!ready&&!signingIn&&(!discoveryOverview||!discoverSummaries))$('#content').textContent='Could not load RDM: '+err.message;
   throw err;
  }finally{refreshing=null}
 })();
 return refreshing;
}
const jobProgress=jobs=>JSON.stringify(jobs.map(j=>[j.id,j.status,j.total?Math.floor(j.received/j.total*100):0]));
function planPoll(){
 clearTimeout(pollTimer);
 if(!signingIn&&!document.hidden){
  const transferring=root==='downloads'&&data.active_jobs?.some(j=>j.status!=='queued');
  const watchingInline=inlineIssuePage&&data.active_jobs?.length;
  pollTimer=setTimeout(poll,Math.min(60000,(transferring||watchingInline?2000:root==='downloads'||data.active_jobs?.length?4000:8000)*2**failures));
 }
}
async function poll(){
 if(polling||signingIn||document.hidden)return;
 polling=true;
 try{
  if(!ready){await refresh();return}
  const current=data,requestEpoch=inlineDownloadEpoch;
  const snapshot=await api('/activity?'+new URLSearchParams({scan:section==='settings',compact_jobs:scope!=='downloads'}));
  updateBadges(snapshot);
  if(refreshing||data!==current||requestEpoch!==inlineDownloadEpoch)return;
  const stale=(dependencies[discoveryOverview?'discover':scope]||[]).some(key=>snapshot.revisions[key]!==data.revisions[key]);
  if(stale&&(!isLarge||Date.now()-lastSnapshot>=30000)){
   await refresh();
  }else{
   const compare=inlineIssuePage?jobs=>JSON.stringify(jobs.map(j=>j.issue_id)):jobProgress;
   const changed=scope!=='downloads'&&compare(data.active_jobs)!==compare(snapshot.active_jobs);
   data.active_jobs=snapshot.active_jobs;
   data.daily_scan=snapshot.daily_scan;
   data.download_paused=snapshot.download_paused;
   data.library_count=snapshot.library_count;
   data.folder=snapshot.folder;
   if(scope==='downloads'){
    data.jobs=[...snapshot.active_jobs.filter(j=>!id||j.id===id),...data.jobs.filter(j=>!active(j))];
    downloadsView($('#content'));
   }else if(scope!=='updates'){
    data.jobs=snapshot.active_jobs;
    if(changed){
     if(isGroup&&id)renderCards();
     else if(scope==='issue'&&!mode)render();
     else if(root==='indexer'&&!parts[1])loadIndex();
    }
   }
   if(section==='settings')scanStatus();
  }
  failures=0;
 }catch{failures=Math.min(failures+1,4)}
 finally{polling=false;planPoll()}
}
if(booksPage){
 // Books render from their own catalog; never wait for magazine state or covers.
 render();ready=true;
}else if(root==='about'){
 document.title='About RDM · Reading Discovery Manager';render();
 api('/activity').then(updateBadges).catch(()=>{});
}else{
 try{const n=sessionStorage.getItem('rdm.libraryCount');if(n!==null&&/^\d+$/.test(n))$('#libCount').textContent=n}catch{}
 refresh().catch(()=>{}).finally(planPoll);
 document.addEventListener('visibilitychange',()=>{
  clearTimeout(pollTimer);
  if(document.hidden)stopMagazineProgress();
  else poll();
 });
 window.addEventListener('pagehide',stopMagazineProgress);
}
const indexParams=new URLSearchParams(location.search);
const ix=(k,d='')=>indexParams.get(k)??d;
function opt(value,label,selected){return `<option value="${e(value)}" ${String(value)===String(selected)?'selected':''}>${e(label)}</option>`}
function indexTabs(current){
 return '<div class="indexTabs" role="navigation" aria-label="Search Archive modes">'+
  [['local','/indexer','Local catalog'],['remote','/indexer/remote','Remote archives'],['find','/indexer/find','Find magazines']]
  .map(([key,url,label])=>'<a href="'+url+'"'+(current===key?' class="current" aria-current="page"':'')+'>'+label+'</a>').join('')+'</div>';
}
function findMagazineView(){
 const q=ix('q'),host=$('#content');
 host.innerHTML=heading('CATALOG','Find magazines','Search Internet Archive for magazine titles, even if you haven’t added a source for them.')+
  indexTabs('find')+
  '<form class="indexFilters" action="/indexer/find"><input class="search" type="search" name="q" aria-label="Magazine title" placeholder="Magazine title, e.g. Edge" maxlength="120" required value="'+e(q)+'"><button class="primary">Search</button></form>'+
  '<div class="archive-access-note"><span>Listings are unverified.</span><span class="archive-access-help"><button id="archiveAccessHelp" type="button" aria-expanded="false" aria-describedby="archiveAccessTip">'+pubIcon('info')+'<span>About access</span></button><span id="archiveAccessTip" class="archive-access-tip" role="tooltip" hidden>RDM found the listing but hasn’t checked whether you can read, borrow, or download it, or whether it’s public domain. Select Open to see what’s available on Internet Archive.</span></span><small class="archive-responsibility">You’re responsible for checking what you’re allowed to download or share from sources you add.</small></div><div id="archiveMagazineResults" aria-live="polite"></div>';
 bindArchiveAccessHelp();
 if(q.trim())loadMagazineSearch();
}
let archiveAccessEvents;
function bindArchiveAccessHelp(){
 archiveAccessEvents?.abort();
 archiveAccessEvents=new AbortController();
 const trigger=$('#archiveAccessHelp'),tip=$('#archiveAccessTip'),help=trigger.parentElement;
 const on=(target,event,fn)=>target.addEventListener(event,fn,{signal:archiveAccessEvents.signal});
 let pinned=false;
 const show=open=>{tip.hidden=!open;trigger.setAttribute('aria-expanded',String(open))};
 const close=()=>{pinned=false;show(false)};
 on(trigger,'pointerenter',ev=>{if(ev.pointerType!=='touch')show(true)});
 on(help,'pointerleave',ev=>{if(ev.pointerType!=='touch'&&!pinned&&document.activeElement!==trigger)show(false)});
 on(trigger,'focus',()=>show(true));
 on(trigger,'blur',()=>{if(!pinned)show(false)});
 on(trigger,'click',()=>{pinned=!pinned;show(pinned)});
 on(document,'pointerdown',ev=>{if(!help.contains(ev.target))close()});
 on(document,'keydown',ev=>{if(ev.key==='Escape'&&!tip.hidden)close()});
}
async function loadMagazineSearch(){
 const host=$('#archiveMagazineResults'),q=ix('q').trim();
 const page=Math.max(1,Math.min(50,Number.parseInt(ix('page','1'),10)||1));
 const fallback='<a class="btn" href="https://archive.org/search?query='+e(encodeURIComponent(q))+'" target="_blank" rel="noopener noreferrer">Search on Internet Archive ↗</a>';
 host.innerHTML='<p class="small archive-waiting" role="status">Searching Internet Archive…</p>';
 try{
  const result=await api('/indexer/find?'+new URLSearchParams({q,page}));
  const rows=result.items.map(item=>{
   const labels=[item.kind,item.year,...(item.languages||[]),'Access not checked'].filter(Boolean);
   const configured=item.source_id?'<a class="archive-source-match" href="/admin/sources/'+Number(item.source_id)+'">Already in Sources</a>':'';
   const check=item.source_id?'':'<button class="archive-check-action" type="button" data-archive-item="'+e(item.url.split('/').at(-1))+'" onclick="checkArchiveSource(this)">'+pubIcon('check')+'<span>Check &amp; Add</span></button>';
   return '<li><div><a class="indexTitle" href="'+e(item.url)+'" target="_blank" rel="noopener noreferrer">'+e(item.title)+'</a>'+
    '<small class="archive-result-meta">'+labels.map(label=>'<span>'+e(label)+'</span>').join('')+configured+'</small></div><div class="archive-listing-actions">'+check+'<a href="'+e(item.url)+'" target="_blank" rel="noopener noreferrer" aria-label="'+e('Open '+item.title+' on Internet Archive')+'">Open ↗</a></div></li>';
  }).join('');
  const shown=result.items.length, total=result.total;
  const summary='<div class="archive-result-summary"><h2>Results</h2><p><strong>'+e(total.toLocaleString())+'</strong> '+(total===1?'match':'matches')+' · '+e(shown.toLocaleString())+' shown · Page '+e(result.page)+'</p></div>';
  host.innerHTML=summary+(rows?'<ul class="archive-magazines">'+rows+'</ul>':empty('No magazine matches were returned for this page.'))+
    (page>1||result.more?pager(page,result.more,'Page '+page):'')+fallback;
 }catch(err){host.innerHTML='<h2>Results</h2>'+empty(err.message)+'<div class="actions"><button type="button" id="archiveMagazineRetry">Retry</button>'+fallback+'</div>';
  $('#archiveMagazineRetry').onclick=loadMagazineSearch;
 }
}
async function checkArchiveSource(button){
 const dialog=$('#modal'),body=$('#modalBody'),controller=new AbortController();
 const close=`<button type="button" onclick="this.closest('dialog').close()">Close</button>`;
 const header='<div class="dialoghead"><h2 id="archiveReviewHeading">Check &amp; Add</h2>'+close+'</div>';
 dialog.setAttribute('aria-labelledby','archiveReviewHeading');
 body.innerHTML=header+'<p class="archive-waiting" role="status">Checking this listing for distinct issues…</p>';
 dialog.addEventListener('close',()=>{controller.abort();dialog.removeAttribute('aria-labelledby');button.focus()},{once:true});
 dialog.showModal();
 try{
  const review=await api('/indexer/find/'+encodeURIComponent(button.dataset.archiveItem)+'/check','GET',undefined,controller.signal);
  if(!dialog.open||controller.signal.aborted)return;
  if(review.source_id){
   body.innerHTML=header+'<p>This listing is already in Sources.</p>'+link('/admin/sources/'+Number(review.source_id),'Open source');
   return;
  }
  if(!review.token){
   body.innerHTML=header+'<p>'+(review.count?'Found '+e(review.count)+' distinct numbered '+(review.count===1?'issue.':'issues.'):'No distinct numbered issues found.')+' A source needs at least '+e(review.minimum)+' distinct issues and must offer public PDFs.</p>'+link(review.url,'Open Archive listing');
   return;
  }
  const sample=review.sample.map(row=>'<li>'+e(row.title)+(row.date?' · '+e(row.date):'')+'</li>').join('');
  body.innerHTML=header+'<p class="archive-review-summary"><strong>'+e(review.count)+' distinct numbered issues found</strong> · Unverified archive</p><ul class="archive-review-sample" aria-label="Example issues">'+sample+'</ul>'+
   '<form id="archiveReviewForm"><label for="archiveReviewName">Magazine title</label><input id="archiveReviewName" name="name" required maxlength="100" value="'+e(review.title)+'"><label for="archiveReviewURL">Source URL</label><input id="archiveReviewURL" value="'+e(review.url)+'" readonly><label for="archiveReviewCategory">Category</label><select id="archiveReviewCategory" name="category" required><option value="">Choose a category</option>'+sourceCategoryOptions()+'</select>'+
   '<p>Saving won’t download any PDFs. Use Download on an issue to check for a public PDF. Access and rights remain unverified.</p><p id="archiveReviewStatus" role="status"></p><div class="formactions"><button type="submit" class="primary">Save source</button></div></form>';
  const form=$('#archiveReviewForm');
  $('#archiveReviewName').focus();
  form.onsubmit=async ev=>{
   ev.preventDefault();
   const save=form.querySelector('button[type=submit]'),status=$('#archiveReviewStatus');
   save.disabled=true;status.textContent='Saving…';
   try{
    const fields=Object.fromEntries(new FormData(form));
    const r=await api('/sources/archive-review','POST',{...fields,token:review.token});
    location.href='/admin/sources/'+Number(r.id);
   }catch(err){status.textContent=err.message;save.disabled=false}
  };
 }catch(err){
  if(err.name!=='AbortError'&&dialog.open)body.innerHTML=header+'<p role="status">'+e(err.message)+'</p>';
 }
}
function indexView(){
 if(parts[1]==='find'){findMagazineView();return}
 const remote=parts[1]==='remote', selected=ix('source_id','0'), q=ix('q'),lo=ix('lo',remote?'1700':'0'),hi=ix('hi',remote?String(data.public_domain_cutoff):'9999');
 const sourceOptions=data.sources.filter(s=>!remote||(s.enabled!==0&&s.kind==='public_archive')).map(s=>opt(s.id,s.name,selected)).join('');
 $('#content').innerHTML=heading('CATALOG',remote?'Remote archive index':'Search Archive',remote?'Find public-domain issue candidates by title across the configured Internet Archive collections.':'Search and browse every cataloged issue across all sources, including extracted PDF text.')+indexTabs(remote?'remote':'local')+`<form class="indexFilters" action="${remote?'/indexer/remote':'/indexer'}" method="get"><input class="search" name="q" placeholder="${remote?'Magazine title or title keywords…':'Magazine title, issue or keyword…'}" value="${e(q)}" maxlength="${remote?120:300}"><select name="source_id">${opt('0','All sources',selected)}${sourceOptions}</select>${remote?'':`<select name="tag">${[['all','All rights'],['free','Free'],['public-domain','Public Domain'],['unknown','Unverified']].map(([v,l])=>opt(v,l,ix('tag','all'))).join('')}</select><select name="sort">${[['new','Newest first'],['old','Oldest first'],['az','Title A–Z']].map(([v,l])=>opt(v,l,ix('sort','new'))).join('')}</select>`}<label>From <input name="lo" type="number" min="0" max="9999" value="${e(lo)}"></label><label>To <input name="hi" type="number" min="0" max="9999" value="${e(hi)}"></label><button class="primary">Search</button>${link(remote?'/indexer/remote':'/indexer','Clear')}</form><p class="small">${remote?'Remote search checks Internet Archive title metadata, not the full text or current magazines. RDM confirms public-domain rights and file access before adding an issue. Other sources appear in Local catalog after you scan them.':'Free means a PDF is offered by a configured free publisher or a public-domain archive. Public Domain identifies archive rights metadata. Unverified items have no established free status.'}</p><div id="indexResults"${remote?'':' aria-live="polite"'}>${remote?'':empty('Loading results…')}</div>`;
 if(remote)loadRemoteIndex();else loadIndex();
}
function indexPage(page){const p=new URLSearchParams(location.search);p.set('page',page);return location.pathname+'?'+p.toString()}
function pager(page,more,label){return `<div class="indexPager"><span>${e(label)}</span><div class="actions">${page>1?link(indexPage(page-1),'← Previous'):''}${more?link(indexPage(page+1),'Next →'):''}</div></div>`}
let indexLoading=false,indexReload=false,inlineDownloadEpoch=0;
const inlineDownloadPending=new Set();
function indexIssueAction(i){
 const job=data.jobs.find(j=>j.issue_id===i.id&&active(j));
 const contents=(icon,label)=>pubIcon(icon)+'<span>'+e(label)+'</span>';
 const action=(href,icon,label)=>'<a class="index-action" href="'+href+'">'+contents(icon,label)+'</a>';
 if(i.downloaded)return action('/issues/'+i.id+'/read','read','Read');
 if(job||inlineDownloadPending.has(i.id))return '<span class="index-action index-queued" role="status">'+contents('queue',job?'Queued':'Queuing…')+'</span>';
 if(i.catalog_only)return action('/issues/'+i.id+'/pdf','attach','Attach PDF');
 // A download changes queue state, so keep a keyboard-accessible native control.
 return '<button type="button" class="index-action" data-inline-download="'+i.id+'" onclick="queueInlineIssue(this)">'+contents('download','Download')+'</button>';
}
async function queueInlineIssue(button){
 const id=Number(button.dataset.inlineDownload);
 if(!inlineIssuePage||!Number.isSafeInteger(id)||id<=0||inlineDownloadPending.has(id)||data.jobs.some(j=>j.issue_id===id&&active(j)))return;
 const cell=button.closest('.pub-action,td');
 if(!cell)return;
 const titleView=cell.classList.contains('pub-action');
 const action=()=>titleView?pubIssueAction(data.issues.find(i=>i.id===id)||{id,title:''}):indexIssueAction({id});
 inlineDownloadPending.add(id);
 cell.innerHTML=action();
 try{
  const job=await api('/download/'+id,'POST');
  inlineDownloadEpoch++;
  const queued={id:job.id,issue_id:id,status:'queued',received:0,total:0};
  data.jobs=[queued,...data.jobs.filter(j=>j.issue_id!==id)];
  data.active_jobs=[queued,...data.active_jobs.filter(j=>j.issue_id!==id)];
  updateBadges(data);
 }catch(err){
  toast(err.message);
  // Reconcile duplicate or already-completed requests from another tab.
  await refresh().catch(()=>{});
 }finally{
  inlineDownloadPending.delete(id);
  if(cell.isConnected)cell.innerHTML=action();
  if(titleView)syncTitleBulk();
  planPoll();
 }
}
function indexIssueRow(i){
 const owned=i.downloaded?'<span class="index-ownership is-owned">'+pubIcon('check')+'<span>In library</span></span>':'<span class="index-ownership">Not downloaded</span>';
 return `<tr><td><a class="indexTitle" href="/issues/${i.id}">${e(i.title)}</a><div class="index-row-meta"><a class="indexSub" href="/${i.rights?'public-domain':'discover'}/${i.publication_id}">${e(i.publication)}</a>${owned}</div></td><td>${e(i.date||'—')}</td><td>${i.source_id?`<a href="/admin/sources/${i.source_id}">${e(i.source_name)}</a>`:e(i.source_name)}</td><td>${tags(i)}</td><td>${i.downloaded?fmt(i.size):'—'}</td><td>${indexIssueAction(i)}</td></tr>`;
}
let indexCountRequest;
async function loadIndex(){
 const host=$('#indexResults');
 if(!host)return;
 if(indexLoading){indexReload=true;return;}
 indexCountRequest?.abort();
 indexLoading=true;
 try{
  const params=new URLSearchParams(indexParams);
  params.set('count','deferred');
  const r=await api('/indexer?'+params.toString());
  const rows=r.items.map(indexIssueRow).join('');
  const label=`${r.items.length.toLocaleString()} shown`;
  host.innerHTML=pager(r.page,r.has_more,`${label} · Page ${r.page}`)+(rows?`<div class="indexTable"><table><thead><tr><th>Title / issue</th><th>Date</th><th>Source</th><th>Rights / access</th><th>Size</th><th>Action</th></tr></thead><tbody>${rows}</tbody></table></div>`:empty('No matching issues. Scan more sources or change the filters.'))+pager(r.page,r.has_more,label);
  const labels=host.querySelectorAll('.indexPager > span');
  const putTotal=total=>{labels[0].textContent=`${total.toLocaleString()} issues · Page ${r.page}`;labels[1].textContent=`${total.toLocaleString()} issues`;};
  if(!r.has_more&&(r.page===1||r.items.length)){
   putTotal((r.page-1)*r.limit+r.items.length);
  }else{
   params.set('count','only');
   const controller=new AbortController();
   indexCountRequest=controller;
   api('/indexer?'+params.toString(),'GET',undefined,controller.signal)
    .then(({total})=>{if(indexCountRequest===controller&&!controller.signal.aborted&&labels[0]?.isConnected)putTotal(total);})
    .catch(()=>{}).finally(()=>{if(indexCountRequest===controller)indexCountRequest=undefined;});
  }
 }catch(err){host.innerHTML=empty(err.message)}finally{indexLoading=false;if(indexReload){indexReload=false;loadIndex();}}
}
async function loadRemoteIndex(){
 const host=$('#indexResults');
 if(!host)return;
 if(!indexParams.has('q')&&!indexParams.has('page')){
  host.innerHTML=empty('Enter a title or title keywords to search the archives.');
  return;
 }
 const page=Math.max(1,Math.min(1000,Number.parseInt(ix('page','1'),10)||1));
 const sid=Number(ix('source_id','0'));
 const sources=data.sources.filter(s=>s.enabled!==0&&s.kind==='public_archive'&&(!sid||s.id===sid));
 if(!sources.length){host.innerHTML=empty('No matching remote archive is configured.');return}
 host.innerHTML='<div id="remoteIndexPager"></div><p class="small archive-waiting" id="remoteIndexStatus" role="status">Searching '+sources.length+' '+(sources.length===1?'archive':'archives')+'…</p>'
   +sources.map(s=>'<section class="indexRemoteGroup" aria-busy="true" data-archive-source="'+s.id+'"><h2>'+e(s.name)+'</h2><p class="small archive-waiting">Searching…</p></section>').join('');
 const status=host.querySelector('#remoteIndexStatus'), pagerHost=host.querySelector('#remoteIndexPager');
 const sections=new Map(Array.from(host.querySelectorAll('[data-archive-source]'),el=>[Number(el.dataset.archiveSource),el]));
 const seen=new Set();
 let finished=0, count=0, more=false;
 for(const s of sources){
  const group=sections.get(s.id);
  const head='<h2>'+e(s.name);
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),9500);
  api('/archives/'+s.id+'/search?'+new URLSearchParams({q:ix('q'),page,lo:ix('lo','1700'),hi:ix('hi',String(data.public_domain_cutoff))}),'GET',undefined,controller.signal)
   .then(r=>{
    if(!group.isConnected)return;
    more=more||page*(r.limit||20)<r.total;
    const unique=r.items.filter(i=>{if(!i.key||seen.has(i.key))return false;seen.add(i.key);return true});
    count+=unique.length;
    group.innerHTML=head+' <span class="small">· '+r.total.toLocaleString()+' candidates</span></h2>'+
      (unique.length?'<div class="indexTable"><table><thead><tr><th>Title</th><th>Date</th><th>Rights / access</th><th>Action</th></tr></thead><tbody>'+
       unique.map(i=>'<tr><td><a href="'+e(i.page)+'" target="_blank" rel="noopener noreferrer">'+e(i.title)+'</a></td><td>'+e(i.date||'—')+'</td><td><span class="tag unknown">Pending verification</span></td><td><button data-source="'+s.id+'" data-key="'+e(i.key)+'" onclick="importIndex(this)">Verify &amp; add</button></td></tr>').join('')+'</tbody></table></div>'
       :empty(r.items.length?'These results already appear under another archive.':'No candidates on this page.'));
   })
   .catch(err=>{
    if(group.isConnected)group.innerHTML=head+'</h2>'+empty(err?.name==='AbortError'?'This archive took too long. Try again.':(err?.message||'Archive unavailable.'));
   })
   .finally(()=>{
    clearTimeout(timer);
    if(!status.isConnected)return;
    finished++;
    group.setAttribute('aria-busy','false');
    status.classList.toggle('archive-waiting',finished<sources.length);
    const countLabel=count.toLocaleString()+' '+(count===1?'candidate':'candidates')+' on page '+page;
    status.textContent=finished<sources.length?countLabel+' · '+finished+' of '+sources.length+' archives responded':countLabel;
    if(finished===sources.length&&(page>1||more))pagerHost.innerHTML=pager(page,more&&page<1000,'Page '+page);
   });
 }
}
async function importIndex(button){button.disabled=true;try{const r=await api('/archives/'+Number(button.dataset.source)+'/import','POST',{key:button.dataset.key});button.outerHTML=link('/issues/'+r.id,'View issue','primary');toast('Verified public-domain PDF added')}catch(err){button.disabled=false;toast(err.message)}}

async function importZipView(c){
 c.innerHTML='<div class="zip-import"><a class="library-back" href="/library">← My library</a>'+
   heading('MY LIBRARY','Import a magazine ZIP','Review the files before saving them to your library folder.')+
   '<form id="zipForm" class="zip-fields"><label>ZIP file<input name="zip" type="file" accept=".zip,application/zip" required><small id="zipLimit">Checking upload limit…</small></label>'+
   '<label>Add to<select name="publication"><option value="">Enter a magazine title</option></select></label>'+
   '<div class="zip-fields-pair" id="zipNew"><label>Magazine title<input name="title" maxlength="100" required></label>'+
   '<label>Edition (optional)<input name="edition" maxlength="24" placeholder="e.g. UK"></label></div>'+
   '<label>Category (optional)<select name="category"><option value="">No category</option></select></label>'+
   '<div><button class="primary" type="submit" disabled>Review ZIP</button></div></form>'+
   '<p class="small">Storage: '+e(data.folder)+' → magazine title → issue year (or Unknown year).</p><div id="zipWork" class="zip-work" hidden><progress id="zipBar" aria-label="ZIP import progress"></progress><div id="zipCurrent"></div></div><p id="zipStatus" role="status" aria-live="polite"></p><section id="zipReview"></section></div>';
 const form=$('#zipForm'), status=$('#zipStatus'), review=$('#zipReview');
 const submitButton=form.querySelector('button'),titleInput=form.elements.title;
 let maxBytes=0;
 try{
  let opts=await api('/library/import/titles');
  maxBytes=Number(opts.max_bytes);
  $('#zipLimit').textContent='Up to '+(maxBytes/1e9).toLocaleString(undefined,{maximumFractionDigits:2})+' GB per ZIP. RDM also checks free disk space.';
  form.elements.publication.append(...opts.titles.map(x=>new Option(x.name,x.id)));
  form.elements.category.append(...opts.categories.map(x=>new Option(x,x)));
  submitButton.disabled=false;
 }catch(err){status.textContent=err.message;return;}
 form.elements.publication.onchange=()=>{
  const existing=Boolean(form.elements.publication.value);
  $('#zipNew').hidden=existing;
  titleInput.required=!existing;
 };
 form.onsubmit=async ev=>{
  ev.preventDefault();
  const zip=form.elements.zip.files[0];if(!zip)return;
  if(zip.size>maxBytes){status.textContent='This ZIP exceeds the server’s upload limit.';return;}
  const data=new FormData(form);const headers={'Content-Type':'application/zip'};
  for(const key of ['title','publication','category','edition']) headers['X-Import-'+key]=encodeURIComponent(data.get(key)||'');
  submitButton.disabled=true;review.replaceChildren();status.textContent='Checking ZIP and reading the PDFs…';
  try{
   const result=await reviewZipWithProgress(zip,headers,status);
   if(!result)return;
   status.textContent='';
   const selectable=result.rows.filter(x=>!x.duplicate).length;
   const rows=result.rows.map(row=>'<div class="zip-review-row'+(row.duplicate?' is-skipped':'')+'" data-key="'+Number(row.key)+'">'+
     '<div class="zip-file-name" title="'+e(row.name)+'"><span>'+e(row.name)+'</span><small class="'+(row.duplicate?'zip-skip':'zip-ready')+'">'+e(row.duplicate||'Ready to import')+'</small></div>'+
     '<label class="zip-selection"><input type="checkbox" class="zip-include" '+(row.duplicate?'disabled':'checked')+'> <span>'+ (row.duplicate?'Skip':'Include')+'</span></label>'+
     '<label>Issue title<input class="zip-row-title" maxlength="150" value="'+e(row.title)+'" '+(row.duplicate?'disabled':'required')+'></label>'+
     '<label>Date <span class="zip-optional">(optional)</span><input class="zip-row-date" maxlength="10" value="'+e(row.date)+'" placeholder="YYYY or YYYY-MM" '+(row.duplicate?'disabled':'')+'></label></div>').join('');
   review.innerHTML='<h2>Review '+e(result.publication)+'</h2><p class="zip-review-summary"><strong id="zipSelected">'+e(selectable)+' selected</strong> <span>'+e(result.rows.length)+' readable PDFs'+
    (result.ignored?' · '+e(result.ignored)+' other files skipped':'')+(result.invalid?' · '+e(result.invalid)+' unreadable PDFs skipped':'')+'</span></p>'+
    '<form id="zipSave"><label class="zip-description">Magazine description <span class="zip-optional">(optional)</span>'+
    '<textarea name="description" maxlength="1200" rows="3" placeholder="What is this magazine about?">'+e(result.description||'')+'</textarea>'+
    '<small>Shown on this magazine’s My Library page.</small></label><div class="zip-results">'+rows+'</div>'+
    '<div class="formactions"><button type="submit" class="primary" '+(selectable?'':'disabled')+'>Import selected PDFs</button></div></form>';
   review.querySelector('h2').setAttribute('tabindex','-1');review.querySelector('h2').focus();
   const commit=$('#zipSave');
   for(const check of commit.querySelectorAll('.zip-include:not(:disabled)'))check.onchange=()=>{
    check.closest('.zip-review-row').querySelector('.zip-row-title').required=check.checked;
    const count=commit.querySelectorAll('.zip-include:checked').length;
    $('#zipSelected').textContent=count+' selected';
    commit.querySelector('button[type=submit]').disabled=!count;
   };
   commit.onsubmit=async event=>{
    event.preventDefault();
    const issues=Array.from(commit.querySelectorAll('.zip-review-row')).filter(row=>row.querySelector('.zip-include').checked)
     .map(row=>({key:Number(row.dataset.key),title:row.querySelector('.zip-row-title').value.trim(),date:row.querySelector('.zip-row-date').value.trim()}));
    if(!issues.length){status.textContent='Select at least one PDF.';return;}
    const button=commit.querySelector('button');button.disabled=true;submitButton.disabled=true;
    const start=performance.now(), run=saveZipWithProgress(status,issues.length,start);
    for(const input of commit.querySelectorAll('input,textarea'))input.readOnly=true;
    try{
     const response=await api('/library/import/save','POST',{token:result.token,issues,description:commit.elements.description.value,progress_key:run.key});
     review.replaceChildren();
     status.innerHTML=e(response.imported)+' imported · '+e(response.skipped)+' skipped · '+e(zipElapsed(start))+'. '+link('/library/'+Number(response.publication_id),'Open magazine');
     status.scrollIntoView({block:'center'});
    }catch(err){status.textContent=err.message;button.disabled=false;}
    finally{run.finish();submitButton.disabled=false;for(const input of commit.querySelectorAll('input,textarea'))input.readOnly=false}
   };
  }catch(err){status.textContent=err.message;}
  finally{submitButton.disabled=false;}
 };
}



async function manualPdfView(c){
 const params=new URLSearchParams(location.search), pid=params.get('publication')||'';
 const existing=/^[1-9][0-9]{0,8}$/.test(pid);
 const iid=existing&&/^[1-9][0-9]{0,11}$/.test(params.get('missing')||'')?params.get('missing'):'';
 const missingBack='/library/missing?'+new URLSearchParams({title:pid,...(params.get('extras')==='1'?{issues:'extras'}:{})});
 c.innerHTML=heading('MY LIBRARY',existing?'Add missing issue':'Add PDF',
   existing?'Upload a PDF you already have, or add a direct PDF URL.':'Add a direct PDF URL.')+
  '<form id="issueForm" class="zip-fields"><label>Magazine title<input name="publication" required '+(existing?'readonly':'')+'></label>'+
  '<label>Add from<select name="method">'+(existing?'<option value="upload">Upload PDF</option>':'')+'<option value="url">Use a URL</option></select></label>'+
  '<label>Issue title<input name="title" maxlength="150" required></label>'+
  '<label>Date (optional)<input name="date" maxlength="10" placeholder="YYYY or YYYY-MM"></label>'+
  '<label id="pdfUploadField">PDF file<input name="pdf" type="file" accept=".pdf,application/pdf"><small>Up to 256 MiB in this preview.</small></label>'+
  '<label id="pdfUrlField">Direct PDF URL<input name="url" type="url" maxlength="2048"></label>'+
  '<p id="pdfFolder" class="small"></p><p id="pdfEntryStatus" role="status"></p><div class="formactions">'+
  link(iid?missingBack:existing?'/library/'+Number(pid):'/library','Cancel')+'<button type="submit" class="primary" disabled>Add issue</button></div></form>';
 const form=$('#issueForm'), button=form.querySelector('button.primary'), status=$('#pdfEntryStatus');
 function toggle(){
  const upload=form.elements.method.value==='upload';
  for(const [label,field,show] of [['#pdfUploadField','pdf',upload],['#pdfUrlField','url',!upload]]){
   $(label).hidden=!show; form.elements[field].disabled=!show; form.elements[field].required=show;
  }
  button.textContent=upload?'Upload PDF':'Add PDF link';
  $('#pdfFolder').textContent=(upload?'Saved to: ':'Saved after download: ')+(data.folder||'your library folder')+' → magazine title → issue year (or Unknown year).';
 }
 toggle();
 form.elements.method.onchange=toggle;
 if(existing)try{
   const state=await api('/state?scope=meta&about='+Number(pid));
   const magazine=state.publications.find(x=>x.id===Number(pid));
   if(!magazine)throw Error('Magazine title not found.');
   form.elements.publication.value=magazine.name;
   if(iid){
    const candidate=await api('/library/issues/'+iid+'/pdf-target');
    if(candidate.publication_id!==Number(pid))throw Error('That issue belongs to another magazine.');
    form.elements.title.value=candidate.title;form.elements.title.readOnly=true;
    form.elements.date.value=candidate.date;form.elements.date.readOnly=true;
    form.elements.method.value='upload';form.elements.method.disabled=true;form.elements.method.closest('label').hidden=true;
    toggle();form.elements.title.required=false;
   }
 }catch(err){status.textContent=err.message;return}
 button.disabled=false;
 form.onsubmit=async ev=>{
  ev.preventDefault();button.disabled=true;
  const upload=form.elements.method.value==='upload';
  status.textContent=upload?'Uploading PDF…':'Saving PDF link…';
  const title=form.elements.title.value.trim(),date=form.elements.date.value.trim();
  try{
   let item;
   if(upload){
    const file=form.elements.pdf.files[0];if(!file)throw Error('Choose a PDF file.');
    const r=await fetch('/api/library/issues/upload',{method:'POST',body:file,headers:{
     'Content-Type':'application/pdf','X-Import-Title':encodeURIComponent(title),
     'X-Import-Date':date,'X-Import-Publication':pid,...(iid?{'X-Catalog-Issue':iid}:{})}});
    if(r.status===401){location.assign('/login');return}
    const result=await r.json().catch(()=>({}));
    if(!r.ok)throw Error(typeof result.detail==='string'?result.detail:'Could not upload this PDF.');
    item=result;
   }else{
    item=await api('/issues','POST',{publication:form.elements.publication.value,title,date,url:form.elements.url.value.trim()});
   }
   if(iid){
    if(Number(item.id)!==Number(iid))throw Error('RDM could not confirm the attachment matched this catalog issue.');
    location.href=missingBack;
   }else location.href='/issues/'+Number(item.id);
  }catch(err){status.textContent=err.message;button.disabled=false}
 };
}

function reviewZipWithProgress(file,headers,status){
 const key=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
 const work=$('#zipWork'), bar=$('#zipBar'), current=$('#zipCurrent');
 const controller=new AbortController();
 work.hidden=false;
 current.textContent=file.name;
 status.textContent='Uploading ZIP…';
 bar.max=Math.max(1,file.size);
 bar.value=0;
 let interval=null,polling=false;
 async function poll(){
  if(polling||controller.signal.aborted)return;
  polling=true;
  try{
   const step=await api('/library/import/progress/'+key,'GET',undefined,controller.signal);
   if(controller.signal.aborted)return;
   if(step.stage==='checking'){
    bar.max=Math.max(1,Number(step.total));
    const ratio=step.bytes_total?Math.min(.99,Number(step.bytes_done)/Number(step.bytes_total)):0;
    bar.value=Number(step.completed)+ratio;
    status.textContent='Checking PDF '+(Number(step.completed)+1)+' of '+Number(step.total)+' · '+Number(step.completed)+' checked';
    current.textContent=step.current||'';
   }else if(['reviewing','ready'].includes(step.stage)){
    if(step.total){bar.max=Number(step.total);bar.value=Number(step.total);}
    status.textContent='Preparing your review…';current.textContent='';
   }
  }catch(err){}
  finally{polling=false}
 }
 return new Promise((resolve,reject)=>{
  const request=new XMLHttpRequest();
  function finish(){
   controller.abort();if(interval)clearInterval(interval);
   work.hidden=true;
  }
  request.open('POST','/api/library/import/preview');
  request.responseType='json';
  headers['X-Import-Progress']=key;
  for(const [name,value] of Object.entries(headers))request.setRequestHeader(name,value);
  request.upload.onprogress=ev=>{
   bar.max=Math.max(1,ev.lengthComputable?ev.total:file.size);
   bar.value=ev.loaded;
   status.textContent='Uploading '+fmt(ev.loaded)+' of '+fmt(bar.max)+'…';
  };
  request.upload.onload=()=>{
   bar.removeAttribute('value');
   status.textContent='Opening ZIP…';
   poll();
   interval=setInterval(poll,450);
  };
  request.onload=()=>{
   finish();
   if(request.status===401){location.assign('/login');resolve(null);return}
   if(request.status<200||request.status>=300){
    reject(Error(typeof request.response?.detail==='string'?request.response.detail:'The ZIP could not be reviewed.'));
   }else if(request.response){resolve(request.response)}
   else{reject(Error('The server returned no review.'))}
  };
  request.onerror=request.onabort=()=>{finish();reject(Error('ZIP upload was interrupted.'))};
  request.send(file);
 });
}

function zipElapsed(start){
 const t=Math.max(0,Math.floor((performance.now()-start)/1000));
 return t<60?t+'s':Math.floor(t/60)+'m '+(t%60)+'s';
}
function saveZipWithProgress(status,total,start){
 const space=$('#zipWork'),bar=$('#zipBar'),current=$('#zipCurrent');
 const key=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
 const controller=new AbortController();
 space.hidden=false;bar.value=0;bar.max=total;current.textContent='';
 let latest={},busy=false;
 function paint(){
  const done=Number(latest.completed)||0;
  const ratio=latest.bytes_total?Math.min(.99,Number(latest.bytes_done)/Number(latest.bytes_total)):0;
  bar.value=latest.stage==='saved'?total:done+ratio;
  if(latest.stage==='saving'){
   current.textContent=[latest.current,latest.filename].filter(Boolean).join(' · ');
   status.textContent='Importing issue '+Math.min(done+1,total)+' of '+total+' · '+done+' processed · '+zipElapsed(start)+' elapsed';
  }else{
   current.textContent='';
   status.textContent=(latest.stage==='saved'?'Finalizing import':'Preparing '+total+' issues')+' · '+zipElapsed(start)+' elapsed';
  }
 }
 async function poll(){
  paint();
  if(busy||controller.signal.aborted)return;
  busy=true;
  try{
   const next=await api('/library/import/progress/'+key,'GET',undefined,controller.signal);
   if(controller.signal.aborted)return;
   latest=next;paint();
  }catch(err){}
  finally{busy=false}
 }
 paint();
 space.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
 const timer=setInterval(poll,350);
 return {key,finish(){clearInterval(timer);controller.abort();space.hidden=true;}};
}

async function loadOrganizeProgress(base,receive){
 const response=await fetch('/api'+base+'/organize/progress',{headers:{Accept:'application/x-ndjson'}});
 if(response.status===401){location.assign('/login');throw new Error('Sign in required');}
 if(!response.ok){
  const error=await response.json().catch(()=>({}));
  throw new Error(typeof error.detail==='string'?error.detail:'Could not build the preview.');
 }
 if(!response.body)return api(base+'/organize');
 const reader=response.body.getReader(), decoder=new TextDecoder();
 let buffer='', plan;
 try{
  for(;;){
   const {value,done}=await reader.read();
   buffer+=decoder.decode(value,{stream:!done});
   let split;
   while((split=buffer.indexOf('\n'))!==-1){
    const line=buffer.slice(0,split);buffer=buffer.slice(split+1);
    if(!line)continue;
    const event=JSON.parse(line);
    if(event.type==='complete')plan=event.plan;
    else receive(event);
   }
   if(done)break;
  }
 }finally{reader.releaseLock()}
 if(!plan)throw new Error('The preview stopped before it was ready. Reload this page to try again.');
 return plan;
}

async function organizeFilesView(c){
 const base='/library/'+Number(id);
 c.innerHTML='<section class="zip-import" id="organizeFilesPage"><a class="library-back" href="'+base+'">← Back to magazine</a>'+
  heading('MY LIBRARY','Organize Files','Preview cleaner issue names and year folders. No files change until you confirm.')+
  '<article class="organize-progress-card" aria-labelledby="organizeStage"><ol class="organize-steps" aria-label="Organize Files steps"><li data-organize-step="scan" aria-current="step"><span>1</span> Check files</li><li data-organize-step="review"><span>2</span> Review changes</li><li data-organize-step="apply"><span>3</span> Apply</li></ol>'+
  '<div class="organize-progress-title"><h2 id="organizeStage">Getting the file list</h2><strong id="organizeTally"></strong></div><progress id="organizeBar" aria-label="Files checked"></progress>'+
  '<p id="organizeCurrent" class="organize-current"></p><p id="organizeStatus" role="status">No files have been changed.</p></article><div id="organizeList"></div></section>';
 const status=$('#organizeStatus'), list=$('#organizeList'), stage=$('#organizeStage'), tally=$('#organizeTally');
 const bar=$('#organizeBar'), current=$('#organizeCurrent');
 const steps=c.querySelectorAll('[data-organize-step]');
 const setStep=(name)=>steps.forEach(node=>{
  if(node.dataset.organizeStep===name)node.setAttribute('aria-current','step');
  else node.removeAttribute('aria-current');
 });
 try{
  const plan=await loadOrganizeProgress(base,event=>{
   if(Number(event.total)>0){bar.max=event.total;bar.value=event.checked;tally.textContent=event.checked.toLocaleString()+' of '+event.total.toLocaleString()+' checked';}
   if(event.type==='reviewing'){stage.textContent='Checking for conflicts';current.textContent='';return;}
   stage.textContent=event.publication?'Checking '+event.publication:'Checking your files';
   current.textContent=event.current?'Now checking: '+event.current:'';
  });
  setStep('review');stage.textContent='Preview ready';bar.hidden=true;current.textContent='';
  const ready=plan.files.filter(row=>row.checked).length;
  const manual=plan.files.filter(row=>row.selectable&&!row.checked).length;
  const unchanged=plan.files.length-ready-manual;
  tally.textContent=plan.files.length.toLocaleString()+' checked';
  status.textContent=ready+' ready · '+manual+' need review · '+unchanged+' left as-is';
  if(!plan.files.length){list.innerHTML=empty('No saved files to organize.');return}
  list.innerHTML='<form id="organizeForm"><p><strong id="organizeCount"></strong> <small class="muted">Possible duplicates are not selected by default.</small></p>'+
   '<ul class="organize-list">'+plan.files.map(row=>'<li class="organize-row">'+
    '<label class="organize-check"><input type="checkbox" value="'+Number(row.id)+'" '+(!row.selectable?'disabled':row.checked?'checked':'')+
    ' aria-label="'+e('Organize '+row.old)+'"></label>'+
    '<div><span class="organize-before">'+e(row.old)+'</span>'+
    (row.new?'<span class="organize-after">'+e(row.new)+'</span>':'')+'</div><small class="'+(row.status.startsWith('Possible duplicate')?'zip-skip':'muted')+'">'+e(row.status)+'</small></li>').join('')+
   '</ul><div class="formactions">'+link(base,'Back')+'<button class="primary" type="submit">Rename selected files</button></div></form>';
  const form=$('#organizeForm'),button=form.querySelector('button[type="submit"]');
  const selected=()=>Array.from(form.querySelectorAll('input:checked')).map(x=>Number(x.value));
  function update(){const n=selected().length;$('#organizeCount').textContent=n+' selected';button.disabled=!n||!plan.token;}
  form.onchange=update;
  update();
  form.onsubmit=async ev=>{
   ev.preventDefault();const issues=selected();
   if(!issues.length||!confirm('Organize '+issues.length+' selected files? Existing files will not be overwritten.'))return;
   button.disabled=true;
   setStep('apply');stage.textContent='Applying selected changes';bar.hidden=false;bar.removeAttribute('value');
   status.textContent='Organizing '+issues.length+' selected files. Existing files will not be overwritten.';
   status.scrollIntoView({block:'center'});
   try{
    const r=await api(base+'/organize','POST',{token:plan.token,issues});
    list.replaceChildren();bar.hidden=true;stage.textContent='Changes applied';
    status.innerHTML=e(r.renamed)+' renamed · '+e(r.updated)+' issue records updated'+(r.kept?' · '+e(r.kept)+' original links retained':'')+'. '+link(base,'Open magazine');
   }catch(err){bar.hidden=true;stage.textContent='Could not apply changes';status.textContent=err.message+' Reload this page for a fresh preview.';}
  };
 }catch(err){bar.hidden=true;stage.textContent='Could not finish the preview';current.textContent='';status.textContent=err.message}
}

function confirmDeletePDF(issueId){
 const issue=data.issues.find(i=>i.id===issueId&&i.downloaded&&i.local_path);
 if(!issue)return;
 const dialog=$('#modal'),body=$('#modalBody'),trigger=document.activeElement;
 const filename=issue.local_path.split('/').at(-1);
 body.innerHTML='<div class="dialoghead"><h2 id="deletePdfHeading">Delete saved PDF?</h2>'+
  '<button type="button" id="deletePdfClose">Cancel</button></div>'+
  '<p class="storage-delete-file">'+e(filename)+'</p><p>This permanently removes the local PDF. The issue listing stays in RDM.</p>'+
  '<form id="deletePdfForm"><label class="storage-delete-ack"><input type="checkbox" required name="ack"> I understand this deletes the saved PDF.</label>'+
  '<p id="deletePdfStatus" role="status"></p><div class="formactions"><button type="submit" class="storage-delete" disabled>Delete PDF</button></div></form>';
 dialog.setAttribute('aria-labelledby','deletePdfHeading');
 const form=$('#deletePdfForm'),button=form.querySelector('button[type="submit"]'),cancel=$('#deletePdfClose');
 let busy=false;
 const protection=ev=>{if(busy)ev.preventDefault()};
 dialog.addEventListener('cancel',protection);
 dialog.addEventListener('close',()=>{dialog.removeEventListener('cancel',protection);dialog.removeAttribute('aria-labelledby');trigger?.focus()},{once:true});
 cancel.onclick=()=>dialog.close();
 form.elements.ack.onchange=()=>{button.disabled=!form.elements.ack.checked};
 form.onsubmit=async ev=>{
  ev.preventDefault();if(busy||!form.elements.ack.checked)return;
  busy=true;button.disabled=true;cancel.disabled=true;
  $('#deletePdfStatus').textContent='Deleting the saved PDF…';
  try{
   const result=await api('/files/'+issueId+'/delete','POST',{acknowledged:true,expected_path:issue.local_path});
   dialog.close();
   toast(result.deleted?'PDF deleted. Issue kept.':'Removed from Files, but the server retained a recovery copy.');
   await refresh();
  }catch(err){if(dialog.open)$('#deletePdfStatus').textContent=err.message;}
  finally{busy=false;button.disabled=!form.elements.ack.checked;cancel.disabled=false;}
 };
 dialog.showModal();
 cancel.focus();
}
