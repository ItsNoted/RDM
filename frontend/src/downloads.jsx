import React,{useEffect,useState} from "react";
import {createPortal} from "react-dom";
import {Paper,Group,Text,ThemeIcon,Badge} from "@mantine/core";
import {Download,ListOrdered,Gauge} from "lucide-react";
import {SharedMantineControls} from "./shared.jsx";
function LiveMetrics({legacy,sectionCount,countHost}){
 const read=()=>[...legacy.querySelectorAll("dd")].map(e=>e.textContent.trim());
 const [values,setValues]=useState(read);
 useEffect(()=>{const update=()=>{let v=read();setValues(prev=>prev.join("|")===v.join("|")?prev:v)};const observer=new MutationObserver(update);observer.observe(legacy,{subtree:true,childList:true,characterData:true});update();return()=>observer.disconnect()},[legacy]);
 const entries=[["Active",values[0],Download],["Queued",values[1],ListOrdered],["Speed",values[2],Gauge]];
 return <>{<Paper withBorder className="rdm-discover-metrics rdm-download-metrics"><div className="rdm-metric-grid">{entries.map(([label,value,Icon])=><Group className="rdm-metric-cell" key={label} wrap="nowrap" justify="space-between"><div><Text size="xs" c="dimmed" fw={600}>{label}</Text><Text fw={750} className={"rdm-metric-value"+(label==="Speed"?" rdm-download-speed":"")}>{value||"–"}</Text></div><ThemeIcon className="rdm-metric-icon" color="teal" variant="light" size={38} radius="md"><Icon size={20}/></ThemeIcon></Group>)}</div></Paper>}{countHost&&createPortal(<Badge variant="light" color="teal" size="sm">{values[0]||"0"}</Badge>,countHost)}</>;
}
export function DownloadsMantine(){
 const [mount,setMount]=useState(null);
 useEffect(()=>{let page=null;const content=document.getElementById("content");if(!content)return;const sync=()=>{let next=content.querySelector(".transfer-page");if(!next)return;for(const status of next.querySelectorAll('[data-download-part="active-list"] .transfer-status')){const downloading=status.textContent.trim()==="Downloading";if((status.dataset.rdmDownloading==="true")!==downloading){if(downloading)status.dataset.rdmDownloading="true";else delete status.dataset.rdmDownloading}}if(page===next)return;page=next;let head=page.querySelector(".transfer-head"),legacy=head?.querySelector("dl");if(!legacy)return;page.classList.add("rdm-downloads-unified");const host=document.createElement("div");host.className="rdm-download-stats-host";head.before(host);head.classList.add("rdm-download-hidden-summary");const count=page.querySelector('[data-download-part="active-count"]');let countHost=null;if(count){countHost=document.createElement("span");countHost.className="rdm-download-active-count";count.before(countHost);count.classList.add("rdm-visually-hidden")}setMount({host,legacy,countHost})};const observer=new MutationObserver(sync);observer.observe(content,{childList:true,subtree:true});sync();return()=>observer.disconnect()},[]);
 return <><SharedMantineControls/>{mount&&createPortal(<LiveMetrics legacy={mount.legacy} countHost={mount.countHost}/>,mount.host)}</>;
}
