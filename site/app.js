(function client(){
const $=s=>document.querySelector(s), rows=$("#rows"), detail=$("#detail"), search=$("#search"), cats=$("#cats"), sort=$("#sort");
const data=window.RDM_DATA, featured=["the-spectrum-show-magazine","computer-gaming-world","the-magpi","the-crisis","the-smart-set","tape-op"];
let sel=data.find(x=>x.id===featured[0]), type="",cat="",page=0,mobileOpen=false;const per=12;
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
const date=x=>x.from&&x.to&&x.from!==x.to?x.from+"–"+x.to:x.from?String(x.from):x.to?"Up to "+x.to:"Not listed";
const count=x=>x.count?x.count.toLocaleString():"—";
$("#total").textContent=data.length.toLocaleString();
function sidebar(){cats.replaceChildren();const t=data.filter(x=>!type||x.type===type), list=["",...new Set(t.map(x=>x.category).sort())];for(const c of list){const b=el("button");b.type="button";b.setAttribute("aria-pressed",String(cat===c));b.append(el("span",c||"All categories"),el("b",String(c?t.filter(x=>x.category===c).length:t.length)));b.onclick=()=>{cat=c;page=0;render()};cats.append(b)}}
function drawDetail(){
 detail.classList.toggle("is-open",mobileOpen&&!!sel);detail.replaceChildren();
 if(!sel){detail.append(el("div","Source details","small"),el("p","Choose a title to see its listing.","hint"));return}
 const close=el("button","Close","close");close.type="button";close.onclick=()=>{mobileOpen=false;drawDetail();rows.querySelector('[aria-pressed="true"]')?.focus()};detail.append(close,el("div",sel.type+" / source details","small"),el("h2",sel.name),el("p",sel.blurb||"No description listed for this source.","blurb"));
 const dl=el("dl");for(const [k,v] of [["Category",sel.category],["Coverage",date(sel)],["Indexed issues",count(sel)]]){const row=el("div");row.append(el("dt",k),el("dd",v));dl.append(row)}
 detail.append(dl,el("p","This directory describes what RDM indexes. It doesn’t provide downloads.","hint"))}
function render(){
 const q=search.value.toLocaleLowerCase().trim();
 let visible=data.filter(x=>(!type||type===x.type)&&(!cat||cat===x.category)&&(!q||[x.name,x.blurb,x.category,date(x)].join(" ").toLocaleLowerCase().includes(q)));
 if(sort.value==="default")visible.sort((a,b)=>{const f=x=>featured.includes(x.id)?featured.indexOf(x.id):999;return f(a)-f(b)||a.name.localeCompare(b.name)});
 if(sort.value==="count")visible.sort((a,b)=>b.count-a.count||a.name.localeCompare(b.name));
 if(!visible.some(x=>x.id===sel?.id)){sel=visible[0];mobileOpen=false}
 const now=visible.slice(page*per,(page+1)*per);rows.replaceChildren();
 if(!now.length)rows.append(el("p","No matches. Try another title or clear the search.","none"));
 for(const x of now){const b=el("button",undefined,"row");b.type="button";b.setAttribute("aria-pressed",String(x.id===sel?.id));const ident=el("span");ident.append(el("span",x.name,"name"),el("span",x.type==="Comic"?"Comic series":x.category,"category"));b.append(ident,el("span",date(x),"date"),el("span",count(x),"num"));b.onclick=()=>{sel=x;mobileOpen=true;for(const node of rows.children)node.setAttribute("aria-pressed",String(node===b));drawDetail();if(matchMedia("(max-width:670px)").matches)detail.querySelector("button").focus()};rows.append(b)}
 $("#count").textContent=visible.length?String(page*per+1)+"–"+Math.min((page+1)*per,visible.length)+" of "+visible.length:"0 sources";
 $("#prev").disabled=page===0;$("#next").disabled=(page+1)*per>=visible.length;
 for(const b of $("#tabs").children)b.setAttribute("aria-pressed",String(b.dataset.type===type));
 sidebar();drawDetail()
}
$("#tabs").addEventListener("click", e=>{const b=e.target.closest("button");if(!b)return;type=b.dataset.type;cat="";page=0;mobileOpen=false;render()});
search.addEventListener("input",()=>{page=0;mobileOpen=false;render()});sort.addEventListener("change",()=>{page=0;render()});
$("#prev").onclick=()=>{page--;render()};$("#next").onclick=()=>{page++;render()};
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&mobileOpen){mobileOpen=false;drawDetail();rows.querySelector('[aria-pressed="true"]')?.focus()}});
render();
})();