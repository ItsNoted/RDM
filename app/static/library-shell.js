window.RdmLibraryShell = (() => {
 const icons = {
  magazines:'M4 5h13a3 3 0 0 1 3 3v11H7a3 3 0 0 1 -3 -3zM7 19a3 3 0 0 1 0 -6h13M8 8h8',
  comics:'M4 5h16v14H4zM4 12h16M12 5v7m-2 0v7'
 };
 const tabs=[
  ['magazines','Magazines','/library?tab=magazines'],
  ['comics','Comics','/library/comics']
 ];
 const multipleToolbar='<div class="source-multiple-tools" role="group" aria-label="Add multiple sources"><button type="button" data-multiple-start>Add multiple</button><button type="button" data-multiple-commit hidden disabled>Add selected (0)</button><button type="button" data-multiple-cancel hidden>Cancel</button><span data-multiple-status role="status"></span></div>';
 const multipleCheckbox=(key,name,escape)=>'<label class="source-select-checkbox" hidden><input type="checkbox" data-multiple-key="'+escape(key)+'" aria-label="'+escape('Select '+name)+'"><span>Select</span></label>';
 function multipleSources(page,{add,finished,blocked=()=>false,changed=()=>{}}){
  const cap=25, selected=new Set();
  let active=false,running=false,message='';
  const find=selector=>page.querySelector(selector);
  const controls=()=>find('.source-multiple-tools');
  const boxes=()=>Array.from(page.querySelectorAll('[data-multiple-key]'));
  const sync=()=>{
   if(!controls())return;
   page.classList.toggle('source-multiple-active',active);
   find('[data-multiple-start]').hidden=active;
   find('[data-multiple-start]').disabled=blocked();
   find('[data-multiple-cancel]').hidden=!active;
   find('[data-multiple-cancel]').disabled=running;
   const commit=find('[data-multiple-commit]');
   commit.hidden=!active;commit.disabled=running||blocked()||!selected.size;
   commit.textContent=running?'Adding…':'Add selected ('+selected.size+')';
   find('[data-multiple-status]').textContent=message;
   for(const box of boxes()){
    box.closest('label').hidden=!active;
    box.checked=selected.has(box.dataset.multipleKey);
    box.disabled=running||blocked()||(!box.checked&&selected.size>=cap);
   }
  };
  page.addEventListener('change',e=>{
   const box=e.target.closest('[data-multiple-key]');
   if(!box||!active||running||blocked())return;
   if(box.checked&&selected.size<cap)selected.add(box.dataset.multipleKey);
   else selected.delete(box.dataset.multipleKey);
   message=selected.size===cap?'25 selected. Add these before selecting more.':'';
   sync();
  });
  page.addEventListener('click',async e=>{
   const button=e.target.closest('[data-multiple-start],[data-multiple-cancel],[data-multiple-commit]');
   if(!button||button.disabled||running||blocked())return;
   if(button.hasAttribute('data-multiple-start')){
    active=true;message='';sync();changed();
    boxes().find(b=>!b.closest('li').hidden&&!b.disabled)?.focus();return;
   }
   if(button.hasAttribute('data-multiple-cancel')){
    selected.clear();active=false;message='';sync();changed();find('[data-multiple-start]').focus();return;
   }
   if(!selected.size)return;
   running=true;message='';sync();changed();
   let added=0,failed=0;
   try{
    for(const key of selected){
     if(!page.isConnected)break;
     try{const result=await add(key);selected.delete(key);if(result!==false)added++;}
     catch{failed++;}
    }
    if(page.isConnected)await finished();
   }catch{
    message='Could not refresh the catalog. Reload to see the latest source status. ';
   }finally{
    const available=new Set(boxes().map(box=>box.dataset.multipleKey));
    for(const key of selected)if(!available.has(key))selected.delete(key);
    running=false;active=selected.size>0;
    message+=added+' added'+(failed?' · '+failed+' could not be added. Try again.':'')+'';
    sync();changed();
    if(page.isConnected&&(typeof document==='undefined'||document.activeElement===document.body||document.activeElement===button))
     (active?find('[data-multiple-commit]'):find('[data-multiple-start]'))?.focus({preventScroll:true});
   }
  });
  return {sync,get active(){return active},get running(){return running}};
 }
 const catalogRows=list=>Array.from(list.children).filter(row=>row.hasAttribute('data-index'));
 const addAllToolbar='<div class="source-multiple-tools" role="group" aria-label="Add all catalog sources"><button type="button" data-add-all-start disabled>Add all</button><div data-add-all-confirmation hidden><p data-add-all-copy></p><button type="button" data-add-all-cancel>Cancel</button> <button type="button" class="primary" data-add-all-commit>Confirm</button></div><span data-add-all-status role="status"></span></div>';
 function addAllSources(root,{keys,blocked,changed,add}){
  let approved=null,running=false,bound=null;
  function sync(){
   const group=root.querySelector('[data-add-all-start]')?.parentElement;
   if(!group)return;
   const button=group.querySelector('[data-add-all-start]'), panel=group.querySelector('[data-add-all-confirmation]');
   const text=group.querySelector('[data-add-all-copy]'), cancel=group.querySelector('[data-add-all-cancel]');
   const commit=group.querySelector('[data-add-all-commit]'), status=group.querySelector('[data-add-all-status]');
   button.disabled=running||!!approved||blocked()||!keys().length;
   panel.hidden=!approved;
   button.setAttribute('aria-expanded',String(!!approved));
   cancel.disabled=commit.disabled=running;
   if(approved)text.textContent='Add '+approved.length.toLocaleString()+' '+(approved.length===1?'source':'sources')+' to My Sources? This includes entries outside your current filters. Nothing will scan or download.';
   if(bound===group)return;
   bound=group;
   button.onclick=()=>{
    if(button.disabled)return;
    approved=keys();
    status.textContent='';
    changed();
    cancel.focus();
   };
   cancel.onclick=()=>{approved=null;changed();button.focus();};
   commit.onclick=async ()=>{
    if(!approved||running||blocked())return;
    running=true;status.textContent='Adding sources…';changed();
    let message='';
    try{
     const result=await add(approved);
     message=result.added?result.added.toLocaleString()+' '+(result.added===1?'source added.':'sources added.'):'These sources are already added.';
     if(result.note)message+=' '+result.note;
    }catch(error){message=error.message;}
    finally{
     running=false;approved=null;changed();
     const target=root.querySelector('[data-add-all-status]');
     if(target)target.textContent=message;
     const control=root.querySelector('[data-add-all-start]');
     if(control&&!control.disabled)control.focus({preventScroll:true});
    }
   };
  }
  return {sync,get active(){return !!approved||running;},get running(){return running;}};
 }
 const catalogLabel=state=>state==='queued'?'Added · Scan queued':state==='ready'?'Added · Ready':'Added';
 const catalogResult=result=>result.queued?'queued':result.ready?'ready':'added';
 const catalogGroupNames={available:'Not added',added:'Added'};
 function catalogOrder(list,mode){
  const rows=catalogRows(list);
  const heading=key=>{
   let node=list.querySelector('[data-catalog-group="'+key+'"]');
   if(!node){
    node=document.createElement('li');
    node.dataset.catalogGroup=key;
    node.setAttribute('role','presentation');
    node.innerHTML='<h2>'+catalogGroupNames[key]+'</h2>';
   }
   return node;
  };
  const byOrder=(a,b)=>{
   const years=mode==='year-old'||mode==='year-new';
   const lhs=Number(a.dataset.year),rhs=Number(b.dataset.year);
   const yearDiff=years&&lhs!==rhs?(!lhs?1:!rhs?-1:mode==='year-old'?lhs-rhs:rhs-lhs):0;
   return (mode==='az'?a.dataset.name.localeCompare(b.dataset.name):yearDiff)||Number(a.dataset.index)-Number(b.dataset.index);
  };
  const active=document.activeElement;
  const ordered=[heading('available'),...rows.filter(r=>r.dataset.added!=='yes').sort(byOrder),
                 heading('added'),...rows.filter(r=>r.dataset.added==='yes').sort(byOrder)];
  let at=list.firstElementChild;
  for(const row of ordered){
   if(row!==at)list.insertBefore(row,at);
   at=row.nextElementSibling;
  }
  if(list.contains(active)&&active!==document.activeElement)active.focus({preventScroll:true});
 }
 function catalogVisibility(list, matches){
  let shown=0,available=0;
  for(const row of catalogRows(list)){
   row.hidden=!matches(row);
   if(!row.hidden){shown++; if(row.dataset.added!=='yes')available++;}
  }
  list.querySelector('[data-catalog-group=available]').hidden=!available;
  list.querySelector('[data-catalog-group=added]').hidden=shown===available;
  return {shown,available};
 }
 function placeCatalogStatus(list,status,{shown,available}){
  const fallback=list.parentElement.querySelector('.source-catalog-results-status');
  const row=shown?list.querySelector(available?'[data-catalog-group=available]':'[data-catalog-group=added]'):fallback;
  if(status.parentElement!==row)row.append(status);
 }
 function keepCatalogPosition(list,update,{button,focus=false,fallback}={}){
  const top=window.scrollY,left=window.scrollX;
  const prior=button?.getBoundingClientRect().top??0;
  update();
  if(window.scrollY!==top||window.scrollX!==left)window.scrollTo({top,left,behavior:'instant'});
  if(!focus||!(document.activeElement===document.body||document.activeElement===button))return;
  const actions=catalogRows(list).filter(row=>!row.hidden).map(row=>row.querySelector('.source-catalog-action')).filter(node=>{
   if(!node||node.disabled)return false;
   const rect=node.getBoundingClientRect();
   return rect.bottom>0&&rect.top<window.innerHeight;
  });
  actions.sort((a,b)=>Math.abs(a.getBoundingClientRect().top-prior)-Math.abs(b.getBoundingClientRect().top-prior));
  (actions[0]||fallback)?.focus({preventScroll:true});
 }
 let noticeTimer;
 function catalogNotice(text){
  const toast=document.querySelector('#toast');
  toast.textContent=text;
  toast.classList.add('show');
  clearTimeout(noticeTimer);
  noticeTimer=setTimeout(()=>toast.classList.remove('show'),4500);
 }
 // Limit display covers to just ahead of the viewport; native lazy loading can
 // initiate several more rows at once. Reader and original links do not use this.
 const coverObserver=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{
  for(const entry of entries)if(entry.isIntersecting){
   const image=entry.target;coverObserver.unobserve(image);
   if(image.isConnected)loadDisplayCover(image);
  }
 },{rootMargin:'100px 0px'}):null;
 const observedCovers=new Set();
 function loadDisplayCover(image){
  const width=image.getBoundingClientRect().width || image.parentElement?.getBoundingClientRect().width || 192;
  const url=image.dataset.rdmCover;
  const local=/^\/api\/cover\/\d+$/.test(url);
  const thumb=width*(window.devicePixelRatio||1)<=192?192:384;
  image.addEventListener('error',()=>{
   if(image.dataset.rdmTriedOriginal!=='yes'&&(local||image.dataset.rdmCoverFallback)){
    image.dataset.rdmTriedOriginal='yes';
    image.src=image.dataset.rdmCoverFallback||url;
   }else{
    image.hidden=true;
    image.style.display='none';
    const placeholder=image.parentElement?.querySelector('[data-rdm-cover-placeholder]');
    if(placeholder)placeholder.hidden=false;
   }
  });
  image.src=local?url+'?thumb='+thumb:url;
 }
 function watchDisplayCovers(parent){
  for(const image of observedCovers)if(!image.isConnected){
   coverObserver?.unobserve(image);observedCovers.delete(image);
  }
  for(const image of parent.querySelectorAll('img[data-rdm-cover]')){
   if(observedCovers.has(image))continue;
   observedCovers.add(image);
   if(coverObserver)coverObserver.observe(image);else loadDisplayCover(image);
  }
 }
 return {
  multipleToolbar,multipleCheckbox,multipleSources,watchDisplayCovers,
  addAllToolbar,addAllSources,catalogRows,catalogLabel,catalogResult,catalogOrder,catalogVisibility,placeCatalogStatus,keepCatalogPosition,catalogNotice,
  setWorkspaceNav(view){
   document.querySelectorAll('#nav [data-view]').forEach(link=>{
    const current=link.dataset.view===view;
    link.classList.toggle('selected',current);
    if(current)link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
   });
  },
  header(active, section='library'){
   const sources=section==='sources';
   const choices=sources?[['magazines','Magazines','/admin/sources'],['comics','Comics','/admin/sources/comics']]:tabs;
   const landing=!sources&&/^\/library(?:\/comics)?\/?$/.test(location.pathname);
   return '<div class="library-shared-head'+(sources?' sources-shared-head':'')+'"><div><h1>'+(sources?'My Sources':'My Library')+'</h1>'+(landing?'<p class="library-shared-description">The magazines and comics you’ve saved on this server, ready to read.</p>':'')+'</div><nav class="library-switch" aria-label="'+(sources?'Source type':'Library type')+'">'+choices.map(([id,label,href])=>
    '<a href="'+href+'"'+(id===active?' aria-current="page"':'')+'><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+icons[id]+'"/></svg><span>'+label+'</span></a>'
   ).join('')+'</nav></div>';
  }
 };
})();
