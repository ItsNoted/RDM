window.RdmLibraryShell = (() => {
 const icons = {
  magazines:'M4 5h13a3 3 0 0 1 3 3v11H7a3 3 0 0 1 -3 -3zM7 19a3 3 0 0 1 0 -6h13M8 8h8',
  comics:'M4 5h16v14H4zM4 12h16M12 5v7m-2 0v7'
 };
 const tabs=[
  ['magazines','Magazines','/library?tab=magazines'],
  ['comics','Comics','/library/comics']
 ];
 return {
  header(active, section='library'){
   const sources=section==='sources';
   const choices=sources?[['magazines','Magazines','/admin/sources'],['comics','Comics','/admin/sources/comics']]:tabs;
   return '<div class="library-shared-head'+(sources?' sources-shared-head':'')+'"><h1>'+(sources?'Sources':'My Library')+'</h1><nav class="library-switch" aria-label="'+(sources?'Source type':'Library type')+'">'+choices.map(([id,label,href])=>
    '<a href="'+href+'"'+(id===active?' aria-current="page"':'')+'><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+icons[id]+'"/></svg><span>'+label+'</span></a>'
   ).join('')+'</nav></div>';
  }
 };
})();
