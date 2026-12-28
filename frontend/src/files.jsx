import React,{useEffect,useState} from "react";
import {createPortal} from "react-dom";
import {SegmentedControl,TextInput,Button,Paper,Group,Text} from "@mantine/core";
import {Link2,Search,BookmarkPlus} from "lucide-react";
import {SharedMantineControls} from "./shared.jsx";
function SnapshotInputs({page,saveMount,searchMount}){
 const form=page.querySelector("#websnap-save"),field=page.querySelector("#websnap-url"),button=form.querySelector("button"),search=page.querySelector("#websnap-search");
 const [url,setUrl]=useState(field.value),[query,setQuery]=useState(search.value),[busy,setBusy]=useState(button.disabled);
 useEffect(()=>{const obs=new MutationObserver(()=>{setBusy(button.disabled);setUrl(field.value);setQuery(search.value)});obs.observe(button,{attributes:true,attributeFilter:["disabled"]});return()=>obs.disconnect()},[button,field,search]);
 const submit=e=>{e.preventDefault();if(!button.disabled){field.value=url;form.requestSubmit(button)}};
 return <>{createPortal(<Paper component="form" onSubmit={submit} withBorder className="rdm-file-toolbar rdm-snap-capture">
 <TextInput type="url" required maxLength={3000} value={url} onChange={e=>{setUrl(e.currentTarget.value);field.value=e.currentTarget.value}} placeholder="https://example.com/article" aria-label="Page URL" leftSection={<Link2 size={17}/>} label="Save a web page" description="Keep a single offline copy of a public page."/>
 <Button type="submit" disabled={busy} loading={busy} leftSection={<BookmarkPlus size={16}/>} size="sm">Save page</Button>
 </Paper>,saveMount)}
 {createPortal(<TextInput value={query} type="search" maxLength={180} aria-label="Search saved pages" placeholder="Search saved pages" leftSection={<Search size={16}/>} onChange={e=>{let v=e.currentTarget.value;setQuery(v);search.value=v;search.dispatchEvent(new Event("input",{bubbles:true}))}}/>,searchMount)}</>;
}
export function FilesMantine(){
 const [mounted,setMounted]=useState(null);
 const snapshots=location.pathname==="/files/snapshots";
 useEffect(()=>{const content=document.getElementById("content");if(!content)return;let seen=null;const sync=()=>{const page=content.querySelector(".storage-page");if(!page||seen===page)return;const nav=page.querySelector(".files-format-tabs");if(!nav)return;
  if(snapshots&&!page.querySelector("#websnap-save"))return;
  seen=page;page.classList.add("rdm-unified-files");const navMount=document.createElement("div");navMount.className="rdm-files-toggle-host";nav.before(navMount);nav.hidden=true;
  const data=[...nav.querySelectorAll("a")].map(a=>({label:a.textContent.trim(),value:a.getAttribute("href")}));
  let saveMount=null,searchMount=null;
  if(snapshots){const form=page.querySelector("#websnap-save"),search=page.querySelector(".snap-search");saveMount=document.createElement("div");saveMount.className="rdm-snap-save-host";form.before(saveMount);form.classList.add("rdm-files-legacy-hidden");searchMount=document.createElement("div");searchMount.className="rdm-snap-search-host";search.before(searchMount);search.classList.add("rdm-files-legacy-hidden")}
  setMounted({page,navMount,data,saveMount,searchMount});
 };const obs=new MutationObserver(sync);obs.observe(content,{childList:true,subtree:true});sync();return()=>obs.disconnect()},[snapshots]);
 return <>{!snapshots&&<SharedMantineControls/>}{mounted&&createPortal(<SegmentedControl className="rdm-discover-type-toggle rdm-files-toggle" value={location.pathname} data={mounted.data} onChange={v=>location.assign(v)} size="sm" aria-label="File type"/>,mounted.navMount)}{snapshots&&mounted&&<SnapshotInputs page={mounted.page} saveMount={mounted.saveMount} searchMount={mounted.searchMount}/>}</>;
}
