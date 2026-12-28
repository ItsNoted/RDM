import React,{useEffect,useRef,useState} from "react";
import {createPortal} from "react-dom";
import {useMediaQuery} from "@mantine/hooks";
import {ActionIcon,Anchor,AspectRatio,Badge,Button,Card,Group,Loader,Modal,Paper,SegmentedControl,Select,SimpleGrid,Stack,Text,TextInput,Title,Tooltip} from "@mantine/core";
import {ArrowLeft,ArrowRight,BookOpen,Check,ExternalLink,LayoutGrid,List,Plus,RefreshCw,Search,ShieldCheck,SlidersHorizontal,X} from "lucide-react";
import {Cover,Metrics} from "./discover.jsx";
const q=(p,s)=>p?.querySelector(s),txt=(p,s)=>q(p,s)?.textContent.trim()||"";
const isCover=x=>typeof x==="string"&&/^(https?:\/\/|\/api\/(?:cover|title-cover)\/|\/static\/starter-magazine-covers\/)/.test(x);
const isSource=x=>typeof x==="string"&&/^\/discover\/source\/\d+$/.test(x);
const isExternal=x=>typeof x==="string"&&/^https?:\/\//.test(x);
const options=s=>s?[...s.options].map(o=>({value:o.value,label:o.textContent})):[];

function snapshot(old){
 const filters=q(old,".source-filter-row"),search=q(filters,"input"),list=q(old,".source-pack-results");if(!search||!list)return null;
 const category=q(filters,'[aria-label="Filter catalog by category"]'),status=q(filters,'[aria-label="Filter catalog by status"]'),sort=q(filters,'[aria-label="Sort source catalog"]');
 const sourceRows=[...list.querySelectorAll(":scope>li[data-catalog-key]")];
 const rows=sourceRows.filter(el=>!el.hidden).map(el=>{
  const img=q(el,".source-catalog-art img"),credit=q(el,".source-catalog-art figcaption a"),button=q(el,".source-catalog-action");let fallbacks=[];try{fallbacks=JSON.parse(img?.dataset.coverQueue||"[]")}catch{}
  const link=q(el,"[data-catalog-title] a")?.getAttribute("href")||button?.getAttribute("href");
  return {key:el.dataset.catalogKey,title:el.dataset.name||txt(el,"[data-catalog-title]"),category:el.dataset.category,desc:txt(el,".source-catalog-description"),host:txt(el,".source-catalog-host"),count:txt(el,".source-catalog-count b"),year:txt(el,".source-catalog-year").replace(/^·\s*/,""),checked:txt(el,".source-catalog-count small"),covers:[...new Set([img?.getAttribute("src"),...fallbacks].filter(isCover))],credit:credit&&isExternal(credit.href)?{href:credit.href,label:credit.textContent}:null,href:isSource(link)?link:null,added:el.dataset.added==="yes",new:el.dataset.new==="yes",pd:el.dataset.publicDomain==="yes",unverified:!!q(el,".tag.unknown"),action:button?.textContent.trim()||"Add",disabled:!!button?.disabled,featured:[...el.querySelectorAll("details li")].map(n=>n.textContent.trim())};
 });
 const metrics=txt(old,"#source-catalog-insight"),total=sourceRows.length,added=sourceRows.filter(el=>el.dataset.added==="yes").length,issues=metrics.match(/([\d,]+)\s+(?:known\s+)?issues/)?.[1]||"—";
 const add=q(old,"[data-add-all-start]"),confirm=q(old,"[data-add-all-confirmation]"),check=q(old,".source-catalog-check");
 return {query:search.value,category:category?.value||"",status:status?.value||"",sort:sort?.value||"added",categoryOptions:options(category),statusOptions:options(status),sortOptions:options(sort),loading:filters.hidden,mode:list.dataset.layout==="list"?"list":"grid",rows,total,added,issues,update:txt(old,".source-catalog-update-state"),result:txt(old,".source-catalog-match-status"),checkDisabled:!!check?.disabled,checkLabel:check?.textContent||"Check for updates",addDisabled:!add||add.disabled,confirm:!!confirm&&!confirm.hidden,confirmText:txt(old,"[data-add-all-copy]"),busy:!!q(old,"[data-add-all-commit]")?.disabled,addStatus:txt(old,"[data-add-all-status]"),directory:!!q(old,"#source-catalog-insight a")};
}

function Tile({item,showDetails,act,list=false}){
 const action=<Button component={item.href?"a":"button"} href={item.href||undefined} size={list?"compact-sm":"xs"} variant={item.added?"subtle":"light"} color="teal" disabled={item.disabled} leftSection={item.added?<Check size={14}/>:<Plus size={14}/>} onClick={item.href?undefined:()=>act(item.key)} aria-label={item.added?"Browse "+item.title:"Add "+item.title}>{item.added?"Browse":item.action}</Button>;
 const badges=<Group gap={4} wrap="wrap">{item.new&&<Badge size="xs" color="teal" variant="light">New</Badge>}{item.pd&&<Tooltip label="Verified public domain (US)"><Badge size="xs" color="teal" variant="light" leftSection={<ShieldCheck size={11}/>}>PD</Badge></Tooltip>}{item.unverified&&<Badge size="xs" color="gray" variant="light">Unverified</Badge>}</Group>;
 const art=<button className="rdm-catalog-cover-button" type="button" aria-label={"Details for "+item.title} onClick={()=>showDetails(item.key)}><Cover item={item} mini={list}/></button>;
 if(list)return <Card className="rdm-mantine-title-row rdm-catalog-list-row" radius="sm" padding={8} withBorder><Group wrap="nowrap" gap="sm">{art}<Stack gap={3} className="rdm-mantine-row-copy"><button type="button" className="rdm-catalog-title-button" onClick={()=>showDetails(item.key)}>{item.title}</button><Text className="rdm-catalog-list-category" c="dimmed" size="xs" truncate>{item.category||"Magazine"}</Text><Text className="rdm-catalog-list-mobile-meta" c="dimmed" size="xs" truncate>{[item.count,item.category,item.year].filter(Boolean).join(" · ")}</Text>{badges}</Stack><Stack className="rdm-catalog-list-details" gap={2}><Text size="sm" fw={650}>{item.count}</Text><Text c="dimmed" size="xs">{item.year}</Text></Stack>{action}</Group></Card>;
 return <Card className="rdm-mantine-title-card rdm-catalog-card" radius="md" padding={0} withBorder><div className="rdm-catalog-art">{art}{item.added&&<Badge className="rdm-catalog-owned" color="teal" variant="filled" size="xs" leftSection={<Check size={11}/>}>Added</Badge>}</div><Stack gap={5} p={10} className="rdm-catalog-card-copy"><button type="button" className="rdm-catalog-title-button" title={item.title} onClick={()=>showDetails(item.key)}>{item.title}</button><Text c="dimmed" size="xs" truncate>{item.category||"Magazine"}</Text><Text size="xs" truncate>{[item.count,item.year].filter(Boolean).join(" · ")}</Text>{badges}<div className="rdm-catalog-card-action">{action}</div></Stack></Card>;
}

export function CatalogMantine(){
 const [mount,setMount]=useState(null),[state,setState]=useState(null),[limit,setLimit]=useState(60),[selected,select]=useState(null);
 const legacy=useRef(null),host=useRef(null),last=useRef("");
 const mobile=useMediaQuery("(max-width: 767px)"),[filtersOpen,setFiltersOpen]=useState(false);
 useEffect(()=>{const content=document.getElementById("content");if(!content)return;let raf=0;const sync=()=>{
  const old=content.querySelector(".source-pack-page");if(!old)return;const snap=snapshot(old);if(!snap)return;
  if(old!==legacy.current||!host.current?.isConnected){legacy.current=old;const el=document.createElement("div");el.className="rdm-discover-mantine rdm-catalog-mantine";old.before(el);host.current=el;setMount(el);old.dataset.mantinePorted="true";last.current=""}
  const str=JSON.stringify(snap);if(str!==last.current){last.current=str;setState(snap)}
 };const o=new MutationObserver(records=>{if(records.some(r=>!host.current?.contains(r.target))&&!raf)raf=requestAnimationFrame(()=>{raf=0;sync()})});o.observe(content,{subtree:true,childList:true,attributes:true,characterData:true});sync();return()=>{o.disconnect();if(raf)cancelAnimationFrame(raf)}},[]);
 const click=sel=>q(legacy.current,sel)?.click();
 const update=(field,sel,value)=>{const el=q(legacy.current,sel);if(!el)return;el.value=value;el.dispatchEvent(new Event(field==="query"?"input":"change",{bubbles:true}));setState(s=>({...s,[field]:value}));setLimit(60)};
 const layout=value=>{click('[data-catalog-layout="'+value+'"]');setState(s=>({...s,mode:value}));setLimit(60)};
 const act=key=>{const row=[...legacy.current.querySelectorAll("li[data-catalog-key]")].find(n=>n.dataset.catalogKey===key);q(row,"button.source-catalog-action")?.click()};
 if(!mount||!state)return null;
 const item=state.rows.find(x=>x.key===selected);
 const displayMode=mobile?"list":state.mode,activeFilters=Number(!!state.category)+Number(!!state.status)+Number(state.sort!=="added");
 const items=state.rows.slice(0,limit);
 const sets=[{title:"Available to add",rows:items.filter(x=>!x.added),count:state.rows.filter(x=>!x.added).length},{title:"Added to your sources",rows:items.filter(x=>x.added),count:state.rows.filter(x=>x.added).length}].filter(g=>g.rows.length);
 return createPortal(<Stack gap={14}>
  <Title className="rdm-visually-hidden" order={1}>Catalog</Title>
  <Metrics metrics={[{label:"Catalog sources",value:state.total.toLocaleString()},{label:"Added",value:state.added.toLocaleString()},{label:"Cataloged issues",value:state.issues}]}/>
  <Paper withBorder radius="md" p="sm" className="rdm-catalog-toolbar">
   <div className={"rdm-catalog-filter-grid"+(mobile&&filtersOpen?" is-expanded":"")}><TextInput className="rdm-mantine-search" aria-label="Search source catalog" leftSection={<Search size={17}/>} placeholder="Search sources…" value={state.query} onChange={e=>update("query",".source-filter-row input",e.currentTarget.value)} rightSection={state.query?<ActionIcon variant="subtle" color="gray" aria-label="Clear search" onClick={()=>update("query",".source-filter-row input","")}><X size={15}/></ActionIcon>:undefined}/>
    {mobile&&<Button className="rdm-catalog-filter-toggle" variant={filtersOpen||activeFilters?"light":"default"} color={filtersOpen||activeFilters?"teal":"gray"} leftSection={<SlidersHorizontal size={15}/>} aria-expanded={filtersOpen} onClick={()=>setFiltersOpen(v=>!v)}>Filters{activeFilters?" ("+activeFilters+")":""}</Button>}
    {(!mobile||filtersOpen)&&<>
    <Select aria-label="Filter catalog by category" placeholder="All categories" data={state.categoryOptions} value={state.category} allowDeselect={false} onChange={v=>v!==null&&update("category",'[aria-label="Filter catalog by category"]',v)} searchable/>
    <Select aria-label="Filter catalog by status" placeholder="All sources" data={state.statusOptions} value={state.status} allowDeselect={false} onChange={v=>v!==null&&update("status",'[aria-label="Filter catalog by status"]',v)}/>
    <Select aria-label="Sort source catalog" data={state.sortOptions} value={state.sort} allowDeselect={false} onChange={v=>v!==null&&update("sort",'[aria-label="Sort source catalog"]',v)}/>
    </>}
    {!mobile&&<SegmentedControl className="rdm-discover-view-toggle" aria-label="Catalog layout" size="xs" value={state.mode} onChange={layout} data={[{value:"grid",label:"Grid"},{value:"list",label:"List"}]}/>}
   </div>
   <Group justify="space-between" gap={8} className="rdm-catalog-toolbar-actions"><Text size="xs" c="dimmed" role="status">{state.update}</Text><Group gap={6}><Button size="compact-sm" variant="default" loading={state.checkDisabled&&state.checkLabel.includes("Checking")} disabled={state.checkDisabled} leftSection={<RefreshCw size={14}/>} onClick={()=>click(".source-catalog-check")}>{state.checkLabel}</Button><Button size="compact-sm" variant="light" color="teal" disabled={state.addDisabled} leftSection={<Plus size={14}/>} onClick={()=>click("[data-add-all-start]")}>Add all</Button></Group></Group>{state.addStatus&&<Text size="xs" role="status">{state.addStatus}</Text>}
  </Paper>
  {state.loading?<Paper p="xl" withBorder><Group justify="center"><Loader size="sm"/>Loading catalog…</Group></Paper>:sets.length?sets.map(g=><Stack gap={8} key={g.title}><Group justify="space-between"><Title order={3} size="h4">{g.title}</Title><Badge variant="light" color="gray">{g.count.toLocaleString()} sources</Badge></Group>{displayMode==="grid"?<SimpleGrid cols={{base:2,xs:3,sm:4,md:6,xl:6}} spacing={{base:10,md:14}} verticalSpacing="md">{g.rows.map(x=><Tile key={x.key} item={x} showDetails={select} act={act}/>)}</SimpleGrid>:<Stack gap={6}>{g.rows.map(x=><Tile key={x.key} item={x} showDetails={select} act={act} list/>)}</Stack>}</Stack>):<Paper withBorder p="xl" ta="center"><Text c="dimmed">{state.result||"No sources match your filters."}</Text></Paper>}
  {state.rows.length>limit&&<Group justify="center"><Button variant="light" onClick={()=>setLimit(n=>n+60)}>Show more ({Math.min(limit,state.rows.length)} of {state.rows.length})</Button></Group>}
  <Modal opened={state.confirm} onClose={()=>{if(!state.busy)click("[data-add-all-cancel]")}} title="Add all catalog sources?" centered closeOnClickOutside={!state.busy} closeOnEscape={!state.busy} withCloseButton={!state.busy}><Text size="sm">{state.confirmText}</Text><Group justify="flex-end" mt="md"><Button variant="default" disabled={state.busy} onClick={()=>click("[data-add-all-cancel]")}>Cancel</Button><Button loading={state.busy} onClick={()=>click("[data-add-all-commit]")}>Confirm</Button></Group></Modal>
  <Modal opened={!!item} onClose={()=>select(null)} title={item?.title} centered size={580} padding="md" classNames={{content:"rdm-catalog-modal",header:"rdm-catalog-modal-header",title:"rdm-catalog-modal-title",body:"rdm-catalog-modal-body"}}>{item&&<Stack gap={12}><div className="rdm-catalog-modal-hero"><div className="rdm-catalog-modal-cover"><Cover item={item}/></div><Stack gap={7} miw={0}><Group gap={5}><Badge color="teal" variant="light">{item.category||"Magazine"}</Badge>{item.added&&<Badge color="green" variant="light" leftSection={<Check size={11}/>}>Added</Badge>}</Group><Text fw={650} size="sm">{[item.count,item.year].filter(Boolean).join(" · ")}</Text><Text size="xs" c="dimmed">{[item.host,item.checked].filter(Boolean).join(" · ")}</Text>{item.desc&&<Text size="sm" className="rdm-catalog-modal-description">{item.desc}</Text>}{item.credit&&<Anchor size="xs" href={item.credit.href} target="_blank" rel="noopener noreferrer">{item.credit.label}</Anchor>}<Group mt={3}><Button size="compact-sm" color="teal" variant="light" component={item.href?"a":"button"} href={item.href||undefined} disabled={item.disabled} onClick={item.href?undefined:()=>act(item.key)} rightSection={<ArrowRight size={14}/>}>{item.added?"Browse issues":item.action}</Button></Group></Stack></div>{item.featured.length>0&&<><Title order={4}>Featured titles</Title>{item.featured.map((t,i)=><Text key={i} size="sm">{t}</Text>)}</>}</Stack>}</Modal>
 </Stack>,mount);
}
