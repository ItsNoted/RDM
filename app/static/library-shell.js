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
     try{await add(key);selected.delete(key);added++;}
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
    if(page.isConnected)(active?find('[data-multiple-commit]'):find('[data-multiple-start]'))?.focus();
   }
  });
  return {sync,get active(){return active},get running(){return running}};
 }
 return {
  multipleToolbar,multipleCheckbox,multipleSources,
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
   return '<div class="library-shared-head'+(sources?' sources-shared-head':'')+'"><h1>'+(sources?'Sources':'My Library')+'</h1><nav class="library-switch" aria-label="'+(sources?'Source type':'Library type')+'">'+choices.map(([id,label,href])=>
    '<a href="'+href+'"'+(id===active?' aria-current="page"':'')+'><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+icons[id]+'"/></svg><span>'+label+'</span></a>'
   ).join('')+'</nav></div>';
  }
 };
})();
