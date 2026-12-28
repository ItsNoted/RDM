import React,{useEffect,useRef,useState} from "react";
import {createPortal} from "react-dom";
import {ActionIcon,Anchor,Badge,Button,Card,Group,Paper,SegmentedControl,Select,SimpleGrid,Stack,Tabs,Text,TextInput,Title} from "@mantine/core";
import {BookOpen,Book,Clock,Archive,FolderOpen,ScanLine,Search,LayoutGrid,List,X,ArrowRight} from "lucide-react";
import {Cover,Metrics,DiscoverTypeToggle} from "./discover.jsx";
const q=(p,s)=>p?.querySelector(s);
const text=(p,s)=>q(p,s)?.textContent.trim()||"";
function snapshot(old){
 const cards=q(old,"#cards"),input=q(old,"#search"),sort=q(old,"#sort");if(!cards||!input||!sort)return null;
 const stat=text(old,"#stats"),total=text(old,"#resultTitle"),coverScan=q(old,"#scanLibraryCovers");
 const rows=[...cards.querySelectorAll(":scope>li")].map(row=>{
  const a=q(row,".library-title"),url=a?.getAttribute("href");
  if(!/^\/library\/\d+$/.test(url||""))return null;
  const image=q(row,".library-art img");const src=image?.getAttribute("src")||image?.dataset.rdmCover,backup=image?.dataset.rdmCoverFallback;
  const covers=[...new Set([src,backup].filter(x=>typeof x==="string"&&/^(https?:\/\/|\/api\/(?:cover|title-cover)\/)/.test(x)))];
  const missing=q(row,".library-missing-link"), meta=text(row,".library-row-meta>span")||text(row,".library-row-text>span");
  return {href:url,title:a.textContent.trim(),covers,meta,missing:missing?{href:missing.getAttribute("href"),label:missing.textContent.trim().replace(/\s*›$/,"")}:null};
 }).filter(Boolean);
 const more=q(old,"#overviewMore")||document.getElementById("overviewMore");
 return {query:input.value,sort:sort.value,options:[...sort.options].map(o=>({value:o.value,label:o.textContent,disabled:o.disabled})),mode:cards.classList.contains("library-grid")?"grid":"list",rows,stat,total,metrics:[{label:"Publications",value:total.match(/^[\d,]+/)?.[0]||"—"},{label:"Indexed PDFs",value:stat.match(/^[\d,]+/)?.[0]||"—"},{label:"Library size",value:stat.split(" · ")[1]||"—"}],scan:coverScan?.disabled??false,scanMessage:text(old,"#libraryCoverScanStatus"),empty:text(cards,".library-empty"),more:more&&!more.hidden?{label:more.textContent,disabled:more.disabled}:null};
}
function LibraryCard({item,list}){
 if(list)return <Card className="rdm-mantine-title-row" radius="sm" padding={8} withBorder>
  <Group wrap="nowrap" gap="sm"><Anchor href={item.href} className="rdm-mantine-mini-link" aria-label={"Open "+item.title}><Cover item={item} mini/></Anchor>
  <Stack gap={3} className="rdm-mantine-row-copy"><Anchor href={item.href} fw={600} c="gray.1" size="sm" underline="never" truncate>{item.title}</Anchor><Text c="dimmed" size="xs" truncate>{item.meta}</Text>{item.missing&&<Anchor c="teal.3" size="xs" href={item.missing.href}>{item.missing.label}</Anchor>}</Stack>
  <Button component="a" href={item.href} variant="light" size="compact-sm" leftSection={<BookOpen size={14}/>}>Browse</Button></Group>
 </Card>;
 return <Card className="rdm-mantine-title-card" padding={0} radius="md">
 <Anchor href={item.href} aria-label={"Open "+item.title}><Cover item={item}/></Anchor><Stack gap={5} p={8} className="rdm-mantine-card-copy">
 <Anchor href={item.href} fw={650} size="sm" underline="never" c="gray.1" truncate title={item.title}>{item.title}</Anchor><Text size="xs" c="dimmed" truncate>{item.meta}</Text>
 {item.missing&&<Badge component="a" href={item.missing.href} variant="light" color="yellow" size="xs" style={{cursor:"pointer"}}>{item.missing.label}</Badge>}
 <Button component="a" href={item.href} variant="subtle" fullWidth size="xs" leftSection={<BookOpen size={14}/>} rightSection={<ArrowRight size={14}/>} justify="space-between">Browse issues</Button>
 </Stack></Card>;
}
export function LibraryMantine(){
 const [mount,setMount]=useState(null),[state,setState]=useState(null);const oldRef=useRef(null),hostRef=useRef(null),last=useRef("");
 useEffect(()=>{const content=document.getElementById("content");if(!content)return;let raf=0;
  const sync=()=>{const old=content.querySelector(".library-page.library-shared");if(!old)return;const s=snapshot(old);if(!s)return;if(oldRef.current!==old||!hostRef.current?.isConnected){oldRef.current=old;let host=document.createElement("div");host.className="rdm-discover-mantine rdm-library-mantine";old.before(host);hostRef.current=host;setMount(host);last.current="";old.dataset.mantinePorted="true";const more=q(content,"#overviewMore")?.parentElement;if(more)more.dataset.mantinePorted="true"}let value=JSON.stringify(s);if(last.current!==value){last.current=value;setState(s)}};
  const o=new MutationObserver(rs=>{if(rs.some(r=>!hostRef.current?.contains(r.target))&&!raf)raf=requestAnimationFrame(()=>{raf=0;sync()})});o.observe(content,{childList:true,attributes:true,subtree:true,characterData:true});sync();return()=>{o.disconnect();if(raf)cancelAnimationFrame(raf)};
 },[]);
 function update(selector,value,event){const el=q(oldRef.current,selector);if(!el)return;el.value=value;el.dispatchEvent(new Event(event,{bubbles:true}));setState(s=>({...s,[selector==="#search"?"query":"sort"]:value}))}
 const choose=mode=>{q(oldRef.current,'[data-library-mode="'+mode+'"]')?.click();setState(s=>({...s,mode}))};
 if(!mount||!state)return null;
 return createPortal(<Stack gap={12}>

 <Title order={1} className="rdm-visually-hidden">My Library</Title>
 <Metrics metrics={state.metrics}/>

 <Paper className="rdm-discover-unified-toolbar" withBorder radius="md" p="sm"><div className="rdm-library-mantine-toolbar rdm-library-new-toolbar"><DiscoverTypeToggle base="/library"/><TextInput className="rdm-mantine-search" value={state.query} aria-label="Search saved magazines" placeholder="Search magazines…" leftSection={<Search size={17}/>} onChange={e=>update("#search",e.currentTarget.value,"input")} rightSection={state.query?<ActionIcon variant="subtle" color="gray" aria-label="Clear search" onClick={()=>update("#search","","input")}><X size={15}/></ActionIcon>:undefined}/><Select aria-label="Sort your library" value={state.sort} data={state.options} allowDeselect={false} onChange={v=>v&&update("#sort",v,"change")}/><SegmentedControl className="rdm-discover-view-toggle" aria-label="Library layout" size="xs" value={state.mode} onChange={choose} data={[{value:"grid",label:"Grid"},{value:"list",label:"List"}]}/></div></Paper>
 {state.rows.length?state.mode==="grid"?<SimpleGrid cols={{base:2,xs:3,sm:4,md:5,xl:6}} spacing={{base:10,md:15}} verticalSpacing="md">{state.rows.map(item=><LibraryCard item={item} key={item.href}/>)}</SimpleGrid>:<Stack gap={6}>{state.rows.map(item=><LibraryCard item={item} key={item.href} list/>)}</Stack>:<Paper withBorder p="xl" ta="center">{state.empty||"Loading library…"}</Paper>}
 {state.more&&<Group justify="center"><Button variant="light" loading={state.more.disabled} onClick={()=>document.getElementById("overviewMore")?.click()}>{state.more.label}</Button></Group>}
 </Stack>,mount);
}
