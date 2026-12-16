/* Shared Magazine and Comic Discovery presentation. */
window.RdmDiscover=(()=>{
 const e=s=>String(s??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch]);
 const paths={
  sources:'M20 11a8 8 0 1 0 -2 6m2 -12v6h-6',
  read:'M3 5a10 10 0 0 1 9 2a10 10 0 0 1 9 -2v14a10 10 0 0 0 -9 2a10 10 0 0 0 -9 -2zM12 7v14',
  download:'M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1 -1v-2m-13 -6l5 5l5 -5m-5 5V4',
  storage:'M4 6h16v12H4zM7 14h.01M10 14h7'
 };
 const icon=kind=>'<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[kind]+'"/></svg>';
 const tabs=comics=>'<nav class="comic-tabs" aria-label="Discovery type"><a href="/discover"'+(comics?'':' aria-current="page"')+'>Magazines</a><a href="/discover/comics"'+(comics?' aria-current="page"':'')+'>Comics</a></nav>';
 const searchPref='rdm-discover-titles-only';
 const titlesOnly=()=>{try{return localStorage.getItem(searchPref)==='1'}catch{return false}};
 const saveTitlesOnly=checked=>{try{localStorage.setItem(searchPref,checked?'1':'0')}catch{}};
 const overview=({comics=false,query,options,controls,start='',only=false})=>{
  const type=comics?'comics':'magazines', title=comics?'Comics':'Magazines';
  return '<div class="discover-overview discover-page"><div class="discover-head discover-topline"><h1>Discover '+type+'</h1><a class="discover-manage" href="/admin/sources'+(comics?'/comics':'')+'" aria-label="Manage My Sources">'+icon('sources')+'<span class="discover-manage-full">Manage My Sources</span><span class="discover-manage-short" aria-hidden="true">My Sources</span></a></div>'+tabs(comics)+start+'<dl class="discover-insights" id="stats" aria-label="Catalog and library totals"></dl><div class="toolbar discover-toolbar"><input type="search" class="search" id="search" aria-label="Search '+type+'" placeholder="Search '+type+'…" maxlength="300" value="'+e(query)+'"><label class="discover-title-search"><input id="discoverTitlesOnly" type="checkbox"'+(only?' checked':'')+'><span>Titles only</span></label><select id="sort" aria-label="Sort '+type+'">'+options.map(([key,label])=>'<option value="'+e(key)+'">'+e(label)+'</option>').join('')+'</select></div><div class="discover-resultbar"><h2 id="resultTitle">'+title+'</h2>'+controls+'</div><div id="cards" class="grid"></div></div>';
 };
 const metrics=(titles,saved,size)=>[['Titles',titles,'read'],['Issues Downloaded',saved,'download'],['Library size',size,'storage']].map(([label,value,kind])=>'<div><dt>'+icon(kind)+'<span>'+label+'</span></dt><dd>'+e(value.toLocaleString())+'</dd></div>').join('');
 const mode=(cards,list)=>{
  cards.classList.toggle('grid',!list);
  cards.classList.toggle('discover-title-list',list);
  if(list)cards.setAttribute('role','list');else cards.removeAttribute('role');
 };
 const card=({url,title,art,list,count,saved,category,extra='',detail=''})=>{
  count=count+' '+(count===1?'issue':'issues');
  const browse='<a class="discover-browse" href="'+e(url)+'" aria-label="'+e('Browse issues of '+title)+'">'+icon('read')+'<span>'+(list?'Browse':'Browse issues')+'</span></a>';
  const cat='<span class="discover-category">'+e(category)+'</span>'+detail;
  const savedText=saved?'<span class="discover-saved"> · '+e(saved)+' saved</span>':'';
  return list?'<article role="listitem" class="discover-title-row"><a tabindex="-1" aria-hidden="true" href="'+e(url)+'">'+art+'</a><div class="discover-title-text"><a href="'+e(url)+'">'+e(title)+'</a><span>'+cat+' · '+count+savedText+'</span></div>'+browse+'</article>':
   '<article class="mag publication"><a class="coverlink" href="'+e(url)+'">'+art+'<span class="issuecount">'+count+'</span></a><h3><a href="'+e(url)+'">'+e(title)+'</a></h3><p>'+cat+savedText+'</p>'+extra+browse+'</article>';
 };
 return {overview,metrics,mode,card,titlesOnly,saveTitlesOnly};
})();
