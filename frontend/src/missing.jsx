import React,{useEffect,useRef,useState} from "react";
import {createPortal} from "react-dom";
import {ActionIcon,Anchor,Badge,Button,Card,Group,Loader,Paper,Progress,Select,SimpleGrid,Stack,Text,TextInput,Title} from "@mantine/core";
import {ArrowLeft,ArrowRight,ChevronLeft,ChevronRight,Search,X,BookOpen} from "lucide-react";
const q=(p,s)=>p?.querySelector(s),txt=(p,s)=>q(p,s)?.textContent.trim()||"";
const number=s=>Number((s.match(/[\d,]+/)?.[0]||"0").replaceAll(",",""));
function read(old){
 const input=q(old,"#missing-search"),select=q(old,"#missing-filter"),list=q(old,".library-gap-rows");if(!input||!select||!list)return null;
 const rows=[...list.querySelectorAll(":scope>li")].map(row=>{
  const a=q(row,"strong a"),href=a?.getAttribute("href"),meta=txt(row,"small"),label=txt(row,".btn");
  if(!href?.startsWith("/library/missing?"))return null;
  return {title:a.textContent,href,meta,saved:number(meta),missing:number(label),label};
 }).filter(Boolean);
 const pager=q(old,".library-gap-pager");
 return {query:input.value,filter:select.value,options:[...select.options].map(o=>({value:o.value,label:o.textContent})),status:txt(old,"[data-missing-status]"),rows,pager:pager&&!pager.hidden?{label:txt(pager,"span"),prev:!!q(pager,"[data-gap-prev]")?.disabled,next:!!q(pager,"[data-gap-next]")?.disabled}:null};
}
export function MissingMantine(){
 const [mount,setMount]=useState(null),[state,setState]=useState(null);const old=useRef(null),host=useRef(null),last=useRef("");
 useEffect(()=>{const c=document.getElementById("content");if(!c)return;let raf=0;const sync=()=>{const node=q(c,".library-missing-page");if(!node)return;const snap=read(node);if(!snap)return;if(node!==old.current||!host.current?.isConnected){old.current=node;const h=document.createElement("div");h.className="rdm-discover-mantine rdm-missing-mantine";node.before(h);host.current=h;setMount(h);node.dataset.mantinePorted="true";last.current=""}const json=JSON.stringify(snap);if(json!==last.current){last.current=json;setState(snap)}};const observer=new MutationObserver(records=>{if(records.some(r=>!host.current?.contains(r.target))&&!raf)raf=requestAnimationFrame(()=>{raf=0;sync()})});observer.observe(c,{subtree:true,childList:true,attributes:true,characterData:true});sync();return()=>{observer.disconnect();if(raf)cancelAnimationFrame(raf)}},[]);
 function update(key,selector,value){const el=q(old.current,selector);if(!el)return;el.value=value;el.dispatchEvent(new Event(key==="query"?"input":"change",{bubbles:true}));setState(s=>({...s,[key]:value}))}
 if(!mount||!state)return null;
 const loading=state.status.startsWith("Checking");
 return createPortal(<Stack gap={12}><Title order={1} className="rdm-visually-hidden">Missing issues</Title>
 <Paper withBorder p="sm" radius="md"><div className="rdm-missing-toolbar"><TextInput aria-label="Search catalog titles" placeholder="Search titles…" value={state.query} leftSection={<Search size={17}/>} onChange={e=>update("query","#missing-search",e.currentTarget.value)} rightSection={state.query?<ActionIcon variant="subtle" color="gray" aria-label="Clear search" onClick={()=>update("query","#missing-search","")}><X size={15}/></ActionIcon>:undefined}/><Select aria-label="Filter missing titles" value={state.filter} data={state.options} allowDeselect={false} onChange={v=>v&&update("filter","#missing-filter",v)}/></div><Group mt={9} gap={8}><Text size="xs" c="dimmed">Imported-only titles aren’t included. Incomplete source listings can leave gaps.</Text></Group></Paper>
 <Group justify="space-between"><Text size="sm" fw={600}>{loading?<Group gap={6}><Loader size="xs"/>Checking titles…</Group>:state.status}</Text>{state.pager&&<Text size="xs" c="dimmed">Page {state.pager.label}</Text>}</Group>
 {state.rows.length?<SimpleGrid cols={{base:1,lg:2}} spacing={8}>{state.rows.map(row=><Card key={row.href} radius="sm" padding="sm" withBorder className="rdm-missing-card"><Group wrap="nowrap" gap={12}><Stack gap={5} className="rdm-missing-copy"><Anchor href={row.href} fw={650} underline="never" c="gray.1" size="sm" truncate>{row.title}</Anchor><Group gap={5} wrap="nowrap"><Text c="dimmed" size="xs" truncate>{row.meta}</Text><Progress value={row.saved+row.missing?row.saved*100/(row.saved+row.missing):0} size="xs" color="teal" className="rdm-missing-progress" aria-label="Regular issues saved"/></Group></Stack><Button component="a" href={row.href} variant="light" color={row.missing?"yellow":"teal"} size="compact-sm" rightSection={<ArrowRight size={14}/>}>{row.label}</Button></Group></Card>)}</SimpleGrid>:<Paper p="lg" withBorder ta="center"><Text c="dimmed">{loading?"Checking indexed issues…":state.status}</Text></Paper>}
 {state.pager&&<Group justify="center"><Button variant="default" size="compact-sm" leftSection={<ChevronLeft size={16}/>} disabled={state.pager.prev} onClick={()=>q(old.current,"[data-gap-prev]")?.click()}>Previous</Button><Text size="xs" c="dimmed">{state.pager.label}</Text><Button variant="default" size="compact-sm" rightSection={<ChevronRight size={16}/>} disabled={state.pager.next} onClick={()=>q(old.current,"[data-gap-next]")?.click()}>Next</Button></Group>}
 </Stack>,mount)
}
