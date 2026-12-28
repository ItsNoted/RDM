import React,{useEffect,useRef,useState} from "react";
import {createPortal} from "react-dom";
import {useMediaQuery} from "@mantine/hooks";
import {ActionIcon,Anchor,AspectRatio,Badge,Box,Button,Card,Checkbox,Group,Image,Loader,Paper,Pagination,SegmentedControl,Select,SimpleGrid,Skeleton,Stack,Tabs,Text,TextInput,ThemeIcon,Title} from "@mantine/core";
import {BookOpen,Download,HardDrive,Search,LayoutGrid,List,FolderOpen,ArrowRight,RefreshCw,Book,Library,X} from "lucide-react";
const q=(p,s)=>p?.querySelector(s);
const txt=(p,s)=>q(p,s)?.textContent.trim()||"";
const href=a=>{let h=a?.getAttribute("href")||"";return /^\/discover\/\d+$/.test(h)?h:null};
const safeCover=url=>typeof url==="string"&&(/^(https?:\/\/|\/api\/(?:title-cover|cover)\/|\/static\/starter-magazine-covers\/)/.test(url));
function read(legacy){
 const cards=q(legacy,"#cards"), input=q(legacy,"#search"), sort=q(legacy,"#sort"), checkbox=q(legacy,"#discoverTitlesOnly");
 if(!cards||!input||!sort||!checkbox)return null;
 const list=cards.classList.contains("discover-title-list");
 const rows=[...cards.querySelectorAll("article")].map(node=>{
  const link=q(node,list?".discover-title-text>a":"h3>a");
  const dest=href(link);if(!dest)return null;
  const image=q(node,".discover-cover img");let queue=[];try{queue=JSON.parse(image?.dataset.coverQueue||"[]")}catch{}
  const covers=[...new Set([image?.getAttribute("src"),...queue].filter(safeCover))];
  const meta=txt(node,list?".discover-title-text>span":"p");
  const count=txt(node,".issuecount")||meta.match(/\b[\d,]+ issues?\b/i)?.[0]||"";
  const category=txt(node,".discover-category");
  const saved=txt(node,".discover-saved")||meta.match(/\b[\d,]+ saved\b/i)?.[0]||"";
  const badges=[...node.querySelectorAll(".tag")].map(x=>({label:x.textContent.trim(),pd:x.classList.contains("pd")}));
  return {href:dest,title:link.textContent.trim(),covers,category,meta,count,saved,badges};
 }).filter(Boolean);
 const more=q(legacy.parentElement,"#overviewMore");
 const shown=more?.textContent.match(/of ([\d,]+) shown/i);const fallbackMatches=shown?Number(shown[1].replaceAll(",","")):rows.length;
 const guide=q(legacy,"#discoverStart");
 return {page:Number(cards.dataset.rdmPage||1),pages:Number(cards.dataset.rdmPages||Math.max(1,Math.ceil(fallbackMatches/48))),matches:Number(cards.dataset.rdmMatches||fallbackMatches),query:input.value,sort:sort.value,only:checkbox.checked,options:[...sort.options].map(o=>({value:o.value,label:o.textContent})),mode:list?"list":"grid",title:txt(legacy,"#resultTitle")||"Magazines",metrics:[...legacy.querySelectorAll("#stats>div")].map(x=>({label:txt(x,"dt"),value:txt(x,"dd")})),rows,empty:txt(cards,".empty"),more:more&&!more.hidden?{label:more.textContent,disabled:more.disabled}:null,guide:guide&&!guide.hidden?{scan:!q(guide,"#discoverStartScan")?.hidden,busy:guide.dataset.busy==="yes"}:null};
}
export function Cover({item,mini=false}){
 const [idx,setIdx]=useState(0);const key=item.covers.join("|");
 useEffect(()=>setIdx(0),[key]);
 const initials=item.title.trim().split(/\s+/).slice(0,2).map(w=>w[0]).join("").toUpperCase();
 return <AspectRatio ratio={mini?0.7:0.75} className={mini?"rdm-mantine-list-cover":"rdm-mantine-cover"}>
 {item.covers[idx]?<Image src={item.covers[idx]} alt={item.title+" cover"} fit="cover" loading="lazy" referrerPolicy="no-referrer" radius="sm" onError={()=>setIdx(i=>i+1)}/>:<Box className="rdm-mantine-cover-fallback"><Text size={mini?"sm":"xl"} fw={800}>{initials}</Text>{!mini&&<Text size="xs" c="dimmed" lineClamp={2}>{item.title}</Text>}</Box>}
 </AspectRatio>;
}
const icons=[BookOpen,Download,HardDrive];
export function Metrics({metrics}){
 return <Paper className="rdm-discover-metrics" withBorder radius="md" p={0}>
 <div className="rdm-metric-grid">{(metrics.length?metrics:[{label:"Titles"},{label:"Indexed PDFs"},{label:"Library size"}]).map((m,i)=>{const Icon=icons[i]||Library;return <Group wrap="nowrap" justify="space-between" className="rdm-metric-cell" key={m.label}>
 <Stack gap={3} miw={0}><Text c="dimmed" fw={600} size="xs">{m.label}</Text>{m.value?<Text className="rdm-metric-value" fw={750}>{m.value}</Text>:<Skeleton width="65%" height={24}/>}</Stack>
 <ThemeIcon className="rdm-metric-icon" size={40} radius="md" color="teal" variant="light"><Icon size={22} strokeWidth={1.6}/></ThemeIcon>
 </Group>})}</div></Paper>;
}
function TitleCard({item,list}){
 if(list)return <Card className="rdm-mantine-title-row" radius="sm" padding={8} withBorder>
 <Group wrap="nowrap" gap="sm"><Anchor href={item.href} aria-label={"View "+item.title} className="rdm-mantine-mini-link"><Cover item={item} mini/></Anchor>
 <Stack gap={3} className="rdm-mantine-row-copy"><Anchor href={item.href} fw={600} size="sm" c="gray.1" underline="never" lineClamp={1}>{item.title}</Anchor><Text c="dimmed" size="xs" truncate>{item.meta}</Text></Stack>
 <Button component="a" href={item.href} variant="light" color="teal" size="compact-sm" className="rdm-mantine-browse" leftSection={<BookOpen size={14}/>} aria-label={"Browse issues of "+item.title}>Browse</Button></Group></Card>;
 return <Card className="rdm-mantine-title-card" padding={0} radius="md">
 <Anchor href={item.href} className="rdm-mantine-cover-link" aria-label={"View "+item.title}><Cover item={item}/>{item.count&&<Badge className="rdm-mantine-count" size="sm" color="dark" variant="filled">{item.count}</Badge>}</Anchor>
 <Stack gap={5} p={8} className="rdm-mantine-card-copy">
 <Anchor href={item.href} fw={650} size="sm" c="gray.1" underline="never" truncate title={item.title}>{item.title}</Anchor>
 <Text c="dimmed" size="xs" truncate>{[item.category,item.saved.replace(/^·\s*/,"")].filter(Boolean).join(" · ")}</Text>
 {item.badges.length>0&&<Group gap={4}>{item.badges.map(b=><Badge size="xs" variant="light" color={b.pd?"teal":"gray"} key={b.label}>{b.label}</Badge>)}</Group>}
 <Button component="a" href={item.href} variant="subtle" color="teal" justify="space-between" fullWidth size="xs" leftSection={<BookOpen size={15}/>} rightSection={<ArrowRight size={14}/>}>Browse issues</Button>
 </Stack></Card>;
}
export function DiscoverTypeToggle({value="magazines",base="/discover"}){
 return <SegmentedControl className="rdm-discover-type-toggle" aria-label="Discover content type" size="xs" value={value} onChange={v=>location.assign(v==="books"?base+"/books":base)} data={[{value:"magazines",label:"Magazines"},{value:"books",label:"Books"}]}/>;
}
export function DiscoverBooksToggle({base="/discover"}){
 const [host,H]=useState(null),[state,S]=useState(null);const old=useRef(null),last=useRef("");
 useEffect(()=>{const c=document.getElementById("content");if(!c)return;let frame=0;
 const sync=()=>{frame=0;const page=q(c,"#rdm-books"),search=q(page,"#gb-q");if(!page||!search)return;
  let mount=q(page,".rdm-discover-books-toggle-host");if(!mount){mount=document.createElement("div");mount.className="rdm-discover-books-toggle-host rdm-discover-mantine";page.prepend(mount);old.current=page;H(mount);last.current="";}
  const source=q(page,"#gb-source"),lang=q(page,"#gb-lang"),genre=q(page,"#gb-genre"),intro=txt(page,"#gb-intro"),status=txt(page,"#gb-count");const total=intro.match(/([\d,]+) catalog entr/),matches=status.match(/([\d,]+) matching entr/);
  const option=el=>({value:el.value,disabled:el.disabled,options:[...el.options].map(o=>({value:o.value,label:o.textContent}))});
  const snap={query:search.value,source:option(source),lang:option(lang),genre:option(genre),total:total?(intro.startsWith("At least")?total[1]+"+":total[1]):"",matches:matches?matches[1]:"",sourceCount:source.options.length-1,status};
  const key=JSON.stringify(snap);if(key!==last.current){last.current=key;S(snap)}
  };
 const observer=new MutationObserver(records=>{if(records.some(r=>!r.target.closest?.(".rdm-discover-books-toggle-host"))&&!frame)frame=requestAnimationFrame(sync)});observer.observe(c,{childList:true,subtree:true,attributes:true,characterData:true});sync();return()=>{observer.disconnect();if(frame)cancelAnimationFrame(frame)}},[]);
 const update=(field,id,value,kind)=>{const el=q(old.current,id);if(!el)return;el.value=value;el.dispatchEvent(new Event(kind,{bubbles:true}));S(s=>({...s,[field]:field==="query"?value:{...s[field],value},...(field==="source"?{genre:{...s.genre,value:q(old.current,"#gb-genre").value,disabled:q(old.current,"#gb-genre").disabled}}:{})}))};
 if(!host||!state)return null;
 return createPortal(<Stack gap={12}><Title className="rdm-visually-hidden" order={1}>Discover books</Title>
 <Metrics metrics={base==="/discover"?[{label:"Catalog entries",value:state.total},{label:"Matching books",value:state.matches},{label:"Selected sources",value:String(state.source.value==="all"?state.sourceCount:1)}]:[{label:"Matching saved books",value:state.matches},{label:"Selected sources",value:String(state.source.value==="all"?state.sourceCount:1)},{label:"Format",value:"EPUB"}]}/>
 <Paper className="rdm-discover-unified-toolbar" withBorder radius="md" p="sm"><div className="rdm-discover-new-toolbar rdm-book-discover-toolbar"><DiscoverTypeToggle base={base} value="books"/>
 <TextInput className="rdm-mantine-search" aria-label="Search by book title or author" placeholder="Search by title or author…" leftSection={<Search size={17}/>} value={state.query} maxLength={180} onChange={e=>update("query","#gb-q",e.currentTarget.value,"input")} rightSection={state.query?<ActionIcon aria-label="Clear search" variant="subtle" color="gray" onClick={()=>update("query","#gb-q","","input")}><X size={15}/></ActionIcon>:null}/>
 {[["source","#gb-source","Book source"],["lang","#gb-lang","Language"],["genre","#gb-genre","Genre"]].map(([field,id,label])=><Select key={field} aria-label={label} value={state[field].value} data={state[field].options} disabled={state[field].disabled} allowDeselect={false} onChange={v=>v!==null&&update(field,id,v,"change")}/>)}
 </div></Paper><Group justify="space-between" wrap="nowrap"><Title order={3} size="h4">Books</Title><Text size="xs" c="dimmed" role="status">{state.status}</Text></Group>
 </Stack>,host);
}
export function DiscoverMantine(){
 const [mount,setMount]=useState(null), [state,setState]=useState(null),[paging,setPaging]=useState(false);const pageRequest=useRef(false);
 const legacyRef=useRef(null), hostRef=useRef(null), last=useRef("");
 const mobile=useMediaQuery("(max-width: 767px)");
 useEffect(()=>{
  const content=document.getElementById("content");if(!content)return;
  let raf=0;
  function sync(){
   const old=content.querySelector(".discover-overview.discover-page");
   if(!old){setMount(null);return;}
   const snapshot=read(old);if(!snapshot)return;
   if(old!==legacyRef.current||!hostRef.current?.isConnected){
    legacyRef.current=old;const el=document.createElement("div");el.className="rdm-discover-mantine";old.before(el);hostRef.current=el;setMount(el);last.current="";
    old.dataset.mantinePorted="true";const more=q(content,"#overviewMore")?.parentElement;if(more)more.dataset.mantinePorted="true";
   }
   const serialized=JSON.stringify(snapshot);if(last.current!==serialized){last.current=serialized;setState(snapshot)}
  }
  const schedule=()=>{if(!raf)raf=requestAnimationFrame(()=>{raf=0;sync()})};
  const observer=new MutationObserver(records=>{if(records.some(r=>!hostRef.current?.contains(r.target)))schedule()});
  observer.observe(content,{childList:true,subtree:true,attributes:true,characterData:true});
  sync();return()=>{observer.disconnect();if(raf)cancelAnimationFrame(raf)};
 },[]);
 const update=(selector,value,event)=>{const el=q(legacyRef.current,selector);if(!el)return;if(el.type==="checkbox")el.checked=value;else el.value=value;el.dispatchEvent(new Event(event,{bubbles:true}));setState(s=>s?{...s,...(selector==="#search"?{query:value}:selector==="#sort"?{sort:value}:{only:value})}:s)};
 const click=selector=>q(legacyRef.current,selector)?.click();
 const changePage=async page=>{if(pageRequest.current||!window.rdmDiscoverGoToPage)return;pageRequest.current=true;setPaging(true);try{if(await window.rdmDiscoverGoToPage(page)){mount?.querySelector(".rdm-discover-results-heading")?.scrollIntoView({block:"start",behavior:"instant"})}}finally{pageRequest.current=false;setPaging(false)}};
 if(!mount||!state)return null;
 return createPortal(<Stack gap={12}>
 <Title className="rdm-visually-hidden" order={1}>Discover magazines</Title>

 {state.guide&&<Paper withBorder p="md"><Group justify="space-between"><Title order={3}>Start here</Title><ActionIcon aria-label="Dismiss" variant="subtle" onClick={()=>click("#discoverStart .discover-start-dismiss")}><X size={18}/></ActionIcon></Group><Text size="sm" c="dimmed" mb="sm">Scan starter sources to discover magazines, or browse the catalog to choose your own.</Text><Group gap={8}>{state.guide.scan?<Button loading={state.guide.busy} onClick={()=>click("#discoverStartScan")}>Scan starter sources</Button>:<Button component="a" href="/admin/sources">View My Sources</Button>}<Button component="a" href="/admin/sources/catalog" variant="light">Browse Catalog</Button></Group></Paper>}
 <Metrics metrics={state.metrics}/>
 <Paper className="rdm-discover-unified-toolbar" withBorder radius="md" p="sm"><div className="rdm-mantine-discover-toolbar rdm-discover-new-toolbar"><DiscoverTypeToggle/>
 <TextInput className="rdm-mantine-search" aria-label="Search magazines" placeholder="Search magazines…" leftSection={<Search size={17}/>} value={state.query} maxLength={300} onChange={event=>update("#search",event.currentTarget.value,"input")} rightSection={state.query?<ActionIcon aria-label="Clear search" variant="subtle" color="gray" onClick={()=>update("#search","","input")}><X size={15}/></ActionIcon>:null}/>
 <Checkbox label="Titles only" size="sm" checked={state.only} onChange={event=>update("#discoverTitlesOnly",event.currentTarget.checked,"change")}/>
 <Select aria-label="Sort magazines" value={state.sort} data={state.options} allowDeselect={false} onChange={value=>{if(value)update("#sort",value,"change")}} className="rdm-mantine-sort"/>
 {!mobile&&<SegmentedControl className="rdm-discover-view-toggle" aria-label="Discover layout" size="xs" value={state.mode} onChange={value=>{click('[data-discover-mode="'+value+'"]');setState(s=>({...s,mode:value}))}} data={[{value:"grid",label:"Grid"},{value:"list",label:"List"}]}/>}
 </div></Paper>
 <Group className="rdm-discover-results-heading" wrap="nowrap" justify="space-between"><Title order={3} size="h4">{state.title}</Title>{state.pages>1&&<Text size="xs" c="dimmed">Page {state.page} of {state.pages}</Text>}</Group>
 {state.rows.length?(!mobile&&state.mode==="grid"?<SimpleGrid cols={{base:2,xs:3,sm:4,md:6,xl:6}} spacing={{base:10,md:15}} verticalSpacing="md">{state.rows.map(row=><TitleCard key={row.href} item={row}/>)}</SimpleGrid>:<Stack gap={6}>{state.rows.map(row=><TitleCard key={row.href} item={row} list/>)}</Stack>):<Paper withBorder p="xl" ta="center">{state.empty.includes("Loading")?<Group justify="center"><Loader size="sm"/>Loading magazines…</Group>:<Text c="dimmed">{state.empty||"No matching magazines."}</Text>}</Paper>}
 {state.pages>1&&typeof window.rdmDiscoverGoToPage==="function"&&<Group className="rdm-discover-pagination" justify="center" gap={8}><Pagination value={state.page} total={state.pages} onChange={changePage} disabled={paging} color="teal" size="sm" siblings={mobile?0:1} boundaries={1} withEdges={!mobile} aria-label="Magazine result pages"/>{paging&&<Loader size={16}/>}</Group>}{state.more&&typeof window.rdmDiscoverGoToPage!=="function"&&<Group justify="center"><Button variant="light" loading={state.more.disabled} onClick={()=>document.getElementById("overviewMore")?.click()}>{state.more.label}</Button></Group>}
 </Stack>,mount);
}
