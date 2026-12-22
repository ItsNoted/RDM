(function client(){
const $=s=>document.querySelector(s), rows=$("#rows"), detail=$("#detail"), search=$("#search"), cats=$("#cats"), sort=$("#sort");
const data=window.RDM_DATA, byId=new Map(data.map(x=>[x.id,x])), per=12;
const byTitle=(a,b)=>a.name.localeCompare(b.name);
const byNewest=(a,b)=>(b.addedDate||"").localeCompare(a.addedDate||"")||(b.catalogDate||"").localeCompare(a.catalogDate||"")||byTitle(a,b);
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
const date=x=>x.from&&x.to&&x.from!==x.to?x.from+"–"+x.to:x.from?String(x.from):x.to?"Up to "+x.to:"Not listed";
const count=x=>x.count?x.count.toLocaleString():"—";
const addedFormat=new Intl.DateTimeFormat("en-US",{month:"short",day:"numeric",year:"numeric",timeZone:"UTC"});
function added(x,cls="",fallback="Not recorded"){
 const day=x.addedDate?.slice(0,10),d=day&&new Date(day+"T00:00:00Z");
 if(!d||!Number.isFinite(d.getTime()))return el("span",fallback,cls);
 const t=el("time",addedFormat.format(d),cls);t.dateTime=day;
 if(x.addedDateBasis==="history")t.title="First recorded in the catalog’s Git history";
 return t;
}
let type="",cat="",page=0,source="",sel=null,searching=false,inferPage=false;
function readURL(){
 const q=new URLSearchParams(location.search), n=Number(q.get("page"));
 type=["Comic","Magazine","Directory"].includes(q.get("type"))?q.get("type"):"";
 cat=q.get("category")||""; page=Number.isSafeInteger(n)&&n>0?n-1:0;
 const requested=q.get("source");
 const canonical=requested==="wolf-s-head-2017"?"wolfs-head-2017":requested;
 source=byId.has(canonical)?canonical:"";
 if(byId.get(source)?.directoryOnly)type="Directory";
 inferPage=!!source&&!q.has("page");
 search.value=q.get("q")||""; sort.value=["title","count"].includes(q.get("sort"))?q.get("sort"):"newest";
}
function url(selected=source){
 const q=new URLSearchParams();
 if(selected)q.set("source",selected);
 if(type)q.set("type",type);
 if(cat)q.set("category",cat);
 if(search.value)q.set("q",search.value);
 if(sort.value!=="newest")q.set("sort",sort.value);
 if(page)q.set("page",String(page+1));
 return location.pathname+(q.size?"?"+q.toString():"")+location.hash;
}
function save(replace=false){
 const next=url();
 if(next!==location.pathname+location.search+location.hash)history[replace?"replaceState":"pushState"](null,"",next);
}
function navigate(change,replace=false){change();render();save(replace)}
function resetList(){page=0;source="";inferPage=false}
function closeDetail(){navigate(()=>{source=""});rows.querySelector('[aria-current="true"]')?.focus()}
const addable=data.filter(x=>!x.directoryOnly);
const magazineCount=addable.filter(x=>x.type==="Magazine").length,comicCount=addable.filter(x=>x.type==="Comic").length;
const directoryOnlyCount=data.length-addable.length;
$("#total").textContent=addable.length.toLocaleString();
$("#type-counts").textContent=magazineCount.toLocaleString()+" magazine sources · "+comicCount.toLocaleString()+" comic sources";
$("#directory-count").textContent=directoryOnlyCount?directoryOnlyCount.toLocaleString()+" reference titles listed separately":"";
const matchesType=x=>type==="Directory"?!!x.directoryOnly:!x.directoryOnly&&(!type||type===x.type);

function sidebar(){
 cats.replaceChildren();const t=data.filter(matchesType), list=["",...new Set(t.map(x=>x.category).sort())];
 for(const c of list){
  const b=el("button");b.type="button";b.setAttribute("aria-pressed",String(cat===c));
  b.append(el("span",c||"All categories"),el("b",String(c?t.filter(x=>x.category===c).length:t.length)));
  b.onclick=()=>{searching=false;navigate(()=>{cat=c;resetList()})};cats.append(b);
 }
}
function drawDetail(){
 detail.classList.toggle("is-open",!!source&&!!sel);detail.replaceChildren();
 if(!sel){detail.append(el("div","Source details","small"),el("p","Choose a title to see its listing.","hint"));return}
 const close=el("button","Close","close");close.type="button";close.onclick=closeDetail;
 detail.append(close,el("div",sel.type+(sel.directoryOnly?" / directory only":" / source details"),"small"),el("h2",sel.name));
 const c=window.RDM_COVER_EXAMPLES?.[sel.id==='wolfs-head-2017'?'wolf-s-head-2017':sel.id];
 if(c){const fig=el("figure",undefined,"cover-example"), img=el("img");img.src=c[0];img.alt=(c[1].startsWith("AI-generated catalog artwork")?"Catalog artwork for ":"Cover of ")+sel.name;img.decoding="async";fig.append(img,el("figcaption",c[1]));detail.append(fig)}
 detail.append(el("p",sel.blurb||"No description listed for this source.","blurb"));
 const dl=el("dl");for(const [k,v] of [["Category",sel.category],["Coverage",date(sel)],[sel.directoryOnly?"Listed issues":"Indexed issues",count(sel)]]){const row=el("div");row.append(el("dt",k),el("dd",v));dl.append(row)}
 dl.append(el("dt","Added"),el("dd"));dl.lastElementChild.append(added(sel));
 if(sel.updatedDate){dl.append(el("dt","Updated"),el("dd"));dl.lastElementChild.append(added({addedDate:sel.updatedDate}));}
 detail.append(dl,el("p",sel.directoryOnly?"Listed for reference only. No source is available to add in RDM.":"Available to add in RDM. This directory doesn’t host downloads.","hint"));
}
function render(){
 const q=search.value.toLocaleLowerCase().trim();
 let visible=data.filter(x=>matchesType(x)&&(!cat||cat===x.category)&&(!q||[x.name,x.blurb,x.category,date(x)].join(" ").toLocaleLowerCase().includes(q)));
 if(sort.value==="newest")visible.sort(byNewest);
 else if(sort.value==="count")visible.sort((a,b)=>b.count-a.count||byTitle(a,b));
 else visible.sort(byTitle);
 const selection=visible.findIndex(x=>x.id===source);
 if(inferPage&&selection>=0)page=Math.floor(selection/per);
 inferPage=false;
 page=Math.max(0,Math.min(page,Math.ceil(visible.length/per)-1));
 const now=visible.slice(page*per,(page+1)*per);sel=byId.get(source)||now[0];rows.replaceChildren();
 if(!now.length)rows.append(el("p","No matches. Try another title or clear the search.","none"));
 for(const x of now){
  const a=el("a",undefined,"row");a.href=url(x.id);if(x.id===sel?.id)a.setAttribute("aria-current","true");
  const ident=el("span");ident.append(el("span",x.name,"name"),el("span",x.type==="Comic"?"Comic series":x.category,"category"));
  if(x.directoryOnly)ident.append(el("span","Directory only","category"));
  const mobileAdded=el("span",x.addedDate?"Added ":"","added-mobile");
  mobileAdded.append(added(x,"",x.addedDate?"":"Added date not recorded"));
  ident.append(mobileAdded);
  a.append(ident,added(x,"added-date","—"),el("span",date(x),"date"),el("span",count(x),"num"));
  a.onclick=e=>{
   if(e.defaultPrevented||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
   e.preventDefault();searching=false;source=x.id;save();
   for(const node of rows.querySelectorAll(".row")){if(node===a)node.setAttribute("aria-current","true");else node.removeAttribute("aria-current")}
   sel=x;drawDetail();if(matchMedia("(max-width:670px)").matches)detail.querySelector("button").focus();
  };
  rows.append(a)
 }
 $("#count").textContent=visible.length?String(page*per+1)+"–"+Math.min((page+1)*per,visible.length)+" of "+visible.length:"0 listings";
 $("#prev").disabled=page===0;$("#next").disabled=(page+1)*per>=visible.length;
 for(const b of $("#tabs").children)b.setAttribute("aria-pressed",String(b.dataset.type===type));
 sidebar();drawDetail();
}
$("#tabs").addEventListener("click", e=>{const b=e.target.closest("button");if(!b)return;searching=false;navigate(()=>{type=b.dataset.type;cat="";resetList()})});
search.addEventListener("input",()=>{navigate(resetList,searching);searching=true});
search.addEventListener("blur",()=>{searching=false});
sort.addEventListener("change",()=>{searching=false;navigate(resetList)});
$("#prev").onclick=()=>{searching=false;navigate(()=>{page--;source=""})};
$("#next").onclick=()=>{searching=false;navigate(()=>{page++;source=""})};
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&source)closeDetail()});
window.addEventListener("popstate",()=>{searching=false;readURL();render()});
readURL();render();
})();
