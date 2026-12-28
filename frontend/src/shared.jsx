import React,{useEffect,useLayoutEffect,useRef,useState} from "react";
import {createPortal} from "react-dom";
import {ActionIcon,Button,Checkbox,NativeSelect,TextInput,Switch,Progress,Paper,Text,Stack,Title} from "@mantine/core";
import {Search,ArrowRight} from "lucide-react";
let nextId=0;
const fixedTags=new Set(["path","circle","line","polyline","polygon","rect","ellipse","g"]);
const attrs={d:"d",cx:"cx",cy:"cy",r:"r",x:"x",y:"y",x1:"x1",x2:"x2",y1:"y1",y2:"y2",points:"points",width:"width",height:"height",rx:"rx",ry:"ry",fill:"fill",stroke:"stroke","stroke-width":"strokeWidth","stroke-linecap":"strokeLinecap","stroke-linejoin":"strokeLinejoin",transform:"transform"};
function iconTree(el,i){if(!fixedTags.has(el.localName))return null;const props={key:i};for(const [a,b] of Object.entries(attrs))if(el.hasAttribute(a))props[b]=el.getAttribute(a);return React.createElement(el.localName,props,[...el.children].map(iconTree))}
function Icon({source}){const svg=source.querySelector("svg");if(!svg)return null;return <svg width={16} height={16} viewBox={svg.getAttribute("viewBox")||"0 0 24 24"} fill={svg.getAttribute("fill")||"none"} stroke={svg.getAttribute("stroke")||"currentColor"} strokeWidth={svg.getAttribute("stroke-width")||"1.65"} aria-hidden="true">{[...svg.children].map(iconTree)}</svg>}
function labelFor(el,container){return el.getAttribute("aria-label")||el.labels?.[0]?.textContent.trim()||container?.textContent.trim()||el.getAttribute("title")||el.getAttribute("placeholder")||""}
function candidate(el){
 if(el.closest("[data-rdm-control-host], [data-mantine-ported], dialog, .pdfreader, .rdm-discover-mantine, .transfer-list, .source-pack-results, .source-list-page ul, #cards, .gb-list, .storage-list"))return null;
 if(el.matches("button")){
  if(el.closest("dialog")||el.getAttribute("role")==="switch")return null;
  const text=el.textContent.trim(),aria=el.getAttribute("aria-label")||el.title;
  if(!text&&!aria)return null;
  return {kind:"button",original:el,container:el};
 }
 if(el.matches("a.btn,a.source-catalog-action,a.library-shortcut,a.source-text")){
  if(!el.textContent.trim()||el.hasAttribute("download"))return null;
  return {kind:"anchor",original:el,container:el};
 }
 if(el.matches("select")&&!el.multiple&&el.options.length<300)return {kind:"select",original:el,container:el};
 if(el.matches('input[type="search"],input.search')&&!el.required)return {kind:"search",original:el,container:el};
 if(el.matches('input[type="checkbox"]')){
  const lab=el.closest("label");if(!lab||lab.querySelectorAll("input,select,button").length!==1||lab.textContent.trim().length>100||lab.querySelector("small,a"))return null;
  return {kind:el.closest(".settings-page")?"switch":"checkbox",original:el,container:lab};
 }
 if(el.matches("progress"))return {kind:"progress",original:el,container:el};
 return null;
}
function syncModel(entry){let {original:o,container:c,kind}=entry;return {kind,hidden:c.hidden||o.hidden||c.style.display==="none"||o.style.display==="none",disabled:!!o.disabled,label:labelFor(o,c),text:o.textContent.trim(),value:o.value??"",checked:!!o.checked,pressed:o.getAttribute("aria-pressed"),title:o.title,href:o.getAttribute("href"),target:o.getAttribute("target"),negative:/danger|delete|remove|clear-failed|queue-stop/.test(o.className)||o.dataset.transfer==="clear-failed",primary:/primary|current|is-added|queue-pause/.test(o.className)||o.getAttribute("aria-pressed")==="true",icon:!!o.querySelector("svg"),options:kind==="select"?[...o.options].map(a=>({value:a.value,label:a.textContent,disabled:a.disabled})):[],max:o.max||100,placeholder:o.placeholder||""}}
function Control({entry,model}){
 const {original:o,kind}=entry;const [value,V]=useState(model.value),[checked,C]=useState(model.checked);
 useEffect(()=>V(model.value),[model.value]);useEffect(()=>C(model.checked),[model.checked]);
 const change=(v,checkbox=false)=>{if(checkbox){o.checked=v;C(v)}else{o.value=v;V(v)};o.dispatchEvent(new Event(checkbox?"change":kind==="search"?"input":"change",{bubbles:true}))};
 const click=e=>{if(kind==="anchor"&&(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey))return;e.preventDefault();e.stopPropagation();if(!o.disabled)o.click()};
 const common={disabled:model.disabled,"aria-label":model.label||model.text,title:model.title||undefined};
 if(model.hidden)return null;
 if(kind==="button"||kind==="anchor"){
  const issueAction=!!o.closest(".issue-editorial__actions"),titleBulk=o.id==="titleBulk";
  if(issueAction&&kind==="anchor"&&/^\/downloads\/\d+$/.test(model.href||"")){
   const percent=/^(\d+)%$/.exec(model.text);
   return <Paper component="a" href={model.href} onClick={click} withBorder className="rdm-issue-transfer" aria-label={"View download: "+model.text}><div className="rdm-issue-transfer-label"><Text size="xs" c="dimmed" fw={600}>{percent?"Download progress":"Download status"}</Text><Text fw={700} size="sm" c="teal.3">{model.text}</Text></div>{percent&&<Progress value={Math.min(100,Number(percent[1]))} size="sm" color="teal" aria-label="Download progress"/>}<Text size="xs" c="dimmed">View download →</Text></Paper>
  }
  const color=model.negative?"red":model.primary||titleBulk||issueAction?"teal":"gray",variant=model.primary||titleBulk||issueAction?"light":"default";
  const extra=kind==="anchor"?{component:"a",href:model.href,target:model.target||undefined,rel:o.rel||undefined}:{type:"button"};
  if(!model.text&&model.icon)return <ActionIcon {...common} {...extra} variant="subtle" color={color} onClick={click} size={32}><Icon source={o}/></ActionIcon>;
  return <Button {...common} {...extra} onClick={click} color={color} variant={variant} size={titleBulk||issueAction?"sm":"compact-sm"} aria-pressed={model.pressed===null?undefined:model.pressed==="true"} leftSection={model.icon?<Icon source={o}/>:null} className={"rdm-shared-button"+(titleBulk?" rdm-title-bulk-button":issueAction?" rdm-issue-action-button":"")}>{model.text||model.label}</Button>
 }
 if(kind==="select")return <NativeSelect {...common} size="sm" value={value} data={model.options} onChange={e=>{e.stopPropagation();change(e.currentTarget.value)}}/>;
 if(kind==="search")return <TextInput {...common} size="sm" value={value} placeholder={model.placeholder} leftSection={o.closest(".gb-search")&&location.pathname!=="/files/books"?undefined:<Search size={16}/>} onChange={e=>{e.stopPropagation();change(e.currentTarget.value)}} maxLength={o.maxLength>0?o.maxLength:undefined}/>;
 if(kind==="checkbox"||kind==="switch"){const Component=kind==="switch"?Switch:Checkbox;return <Component {...common} label={model.label} checked={checked} size="sm" onChange={e=>{e.stopPropagation();change(e.currentTarget.checked,true)}}/>}
 if(kind==="progress")return <Progress value={Math.max(0,Math.min(100,100*Number(model.value)/(Number(model.max)||100)))} size="sm" color="teal" aria-label={model.label||"Progress"}/>;
 return null;
}
export function SharedMantineControls(){
 const [entries,setEntries]=useState([]);const map=useRef(new Map()),last=useRef("");
 useEffect(()=>{
  const content=document.getElementById("content");if(!content)return;
  let frame=0;
  function scan(){
   const existing=map.current;
   for(const [el,e] of existing)if(!el.isConnected||!e.host.isConnected){e.host.remove();existing.delete(el)}
   let candidates=[...content.querySelectorAll('button,select,input[type="search"],input.search,input[type="checkbox"],progress,a.btn,a.source-catalog-action,a.library-shortcut,a.source-text')];
   for(const el of candidates){
    if(existing.has(el))continue;if(el.id==="titleBulk"){const toolbar=el.closest(".publication-page")?.querySelector(".pub-toolbar");if(toolbar&&el.parentElement!==toolbar){toolbar.append(el);toolbar.classList.add("rdm-title-toolbar")}}const d=candidate(el);if(!d)continue;
    const {container:c,kind}=d;if(c.hidden||el.hidden||c.style.display==="none")continue;
    const host=document.createElement("span");host.dataset.rdmControlHost=kind;if(el.id==="titleBulk")host.classList.add("rdm-title-bulk-host");
    const display=getComputedStyle(c),parent=getComputedStyle(c.parentElement);
    if(parent.display.includes("flex")){host.style.flex=display.flex;host.style.alignSelf=display.alignSelf; if(kind==="select")host.style.flex="1 1 0"}
    if(parent.display.includes("grid")){host.style.gridColumn=display.gridColumn;host.style.gridRow=display.gridRow}
    if(kind==="search"||kind==="select"||kind==="progress"){host.style.minWidth="0";if(kind==="search")host.style.flexGrow="1"}
    if(kind==="switch")host.style.display="flex";
    c.before(host);c.dataset.rdmControlLegacy="true";
    existing.set(el,{...d,host,id:++nextId});
   }
   const list=[...existing.values()].map(e=>({...e,model:syncModel(e)}));
   const signature=JSON.stringify(list.map(e=>[e.id,e.model]));
   if(signature!==last.current){last.current=signature;setEntries(list)}
  }
  const observer=new MutationObserver(records=>{if(records.some(r=>!r.target.closest?.("[data-rdm-control-host],.transfer-list,.rdm-download-stats-host")&&!r.target.parentElement?.closest?.("[data-rdm-control-host],.transfer-list,.rdm-download-stats-host"))&&!frame)frame=requestAnimationFrame(()=>{frame=0;scan()})});
  observer.observe(content,{subtree:true,childList:true,attributes:true,characterData:true});
  scan();return()=>{observer.disconnect();if(frame)cancelAnimationFrame(frame);for(const e of map.current.values()){delete e.container.dataset.rdmControlLegacy;e.host.remove()}map.current.clear()};
 },[]);
 return entries.map(e=>createPortal(<Control entry={e} model={e.model}/>,e.host,e.id));
}
