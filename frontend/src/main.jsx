import React,{useEffect,useState} from "react";
import {closedNavLogo,openNavLogo} from "./nav-logo.js";
import {createRoot} from "react-dom/client";
import {createPortal} from "react-dom";
import {MantineProvider,createTheme,AppShell,ActionIcon,Badge,Burger,Drawer,Group,NavLink,ScrollArea,Stack,Text,Tooltip,Divider} from "@mantine/core";
import {BookOpen,Library,Search,CalendarDays,ChartNoAxesCombined,FolderOpen,BookMarked,Download,Settings,Info,Database,PanelLeftClose,PanelLeftOpen,ExternalLink} from "lucide-react";
import "@mantine/core/styles.css";
import shellCss from "./shell.css?inline";
const themeStyle=document.createElement("style");themeStyle.id="rdm-current-shell-styles";themeStyle.textContent=shellCss;document.head.append(themeStyle);
import {DiscoverMantine,DiscoverBooksToggle} from "./discover.jsx";
import {SourcesMantine} from "./sources.jsx";
import {MissingMantine} from "./missing.jsx";
import {CatalogMantine} from "./catalog.jsx";
import {LibraryMantine} from "./library.jsx";
import {SharedMantineControls} from "./shared.jsx";
import {FilesMantine} from "./files.jsx";
import {DownloadsMantine} from "./downloads.jsx";
const theme=createTheme({primaryColor:"teal",defaultRadius:"sm",fontFamily:"system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"});
const definitions=[
 {label:"Library",items:[["discover","Discover",BookOpen],["library","My library",Library],["source-catalog","Catalog",BookMarked],["whats-new","What’s New",CalendarDays],["indexer","Search Archive",Search]]},
 {label:"Activity",items:[["downloads","Downloads",Download],["insights","Insights",ChartNoAxesCombined],["files","Files",FolderOpen]]},
 {label:"System",items:[["sources","My Sources",Database],["settings","Settings",Settings],["about","About",Info]]},
];
const [root,sub,leaf]=location.pathname.split("/").filter(Boolean);
const activeView=root==="admin"?(sub==="sources"&&leaf==="catalog"?"source-catalog":sub||"sources"):root||"discover";
const oldLinks=new Map(Array.from(document.querySelectorAll("[data-view]")).map(a=>[a.dataset.view,a]));
const badge=key=>document.querySelector(key==="library"?"#libCount":"#jobCount")?.textContent.trim()||"";
function Brand({collapsed=false,mobileHeader=false}){return <a href="/discover" className="rdm-mantine-brand" aria-label="Reading Discovery Manager home">{(collapsed||mobileHeader)?<img className="rdm-brand-closed-logo" src={closedNavLogo} alt="RDM" width={48} height={19}/>:<img className="rdm-brand-open-logo" src={openNavLogo} alt="Reading Discovery Manager" width={168} height={24}/>}</a>}
function Shell(){
 const [collapsed,setCollapsed]=useState(()=>{try{return localStorage.getItem("rdm-mantine-sidebar")==="yes"}catch{return false}});
 const [open,setOpen]=useState(false);
 const [counts,setCounts]=useState(()=>({library:badge("library"),downloads:badge("downloads")}));
 useEffect(()=>{document.body.classList.add("rdm-mantine-ready");document.body.dataset.rdmRoute=location.pathname;document.body.dataset.rdmFolder=new URLSearchParams(location.search).has("folder")?"yes":"no";document.body.dataset.rdmCollapsed=String(collapsed);try{localStorage.setItem("rdm-mantine-sidebar",collapsed?"yes":"no")}catch{}},[collapsed]);
 useEffect(()=>{let refresh=()=>setCounts({library:badge("library"),downloads:badge("downloads")});let observer=new MutationObserver(refresh);for(const id of ["libCount","jobCount"]){let node=document.getElementById(id);if(node)observer.observe(node,{childList:true,subtree:true,characterData:true})}refresh();return()=>observer.disconnect()},[]);
 const links=(mini=false)=>definitions.map(({label,items})=><Stack gap={3} key={label}>
 {mini?<Divider color="dark.4" my={5}/>:<Text className="rdm-nav-caption" size="xs" c="dimmed" fw={600}>{label}</Text>}
 {items.map(([key,title,Icon])=>{let old=oldLinks.get(key);if(!old)return null;let count=counts[key];let selected=key===activeView||old.classList.contains("selected")||old.getAttribute("aria-current")==="page";return <Tooltip label={title} position="right" disabled={!mini} key={key} withArrow><NavLink component="a" href={old.getAttribute("href")} aria-label={title} aria-current={selected?"page":undefined} active={selected} label={mini?undefined:title} leftSection={<Icon size={19} strokeWidth={1.7}/>} rightSection={!mini&&count?<Badge variant="light" size="xs" color="teal">{count}</Badge>:undefined} className={"rdm-mantine-link"+(mini?" rdm-mini-link":"")} onClick={()=>setOpen(false)}/></Tooltip>})}
 </Stack>);
 const footer=(mini=false)=><Tooltip label="RDM on GitHub" disabled={!mini} position="right"><NavLink component="a" href="https://github.com/ItsNoted/RDM" target="_blank" rel="noopener noreferrer" aria-label="RDM on GitHub" leftSection={<ExternalLink size={19} strokeWidth={1.7}/>} label={mini?undefined:"GitHub"} className={"rdm-mantine-link"+(mini?" rdm-mini-link":"")}/></Tooltip>;
 return <>{(location.pathname==="/"||location.pathname==="/discover")?<DiscoverMantine/>:location.pathname==="/discover/books"?<DiscoverBooksToggle/>:location.pathname==="/library"?<LibraryMantine/>:location.pathname==="/library/books"?<DiscoverBooksToggle base="/library"/>:location.pathname==="/admin/sources/catalog"?<CatalogMantine/>:location.pathname==="/admin/sources"?<SourcesMantine/>:location.pathname==="/library/missing"&&!new URLSearchParams(location.search).has("title")?<MissingMantine/>:root==="files"?<FilesMantine/>:root==="downloads"&&!sub?<DownloadsMantine/>:<SharedMantineControls/>}<AppShell navbar={{width:collapsed?64:224,breakpoint:"sm",collapsed:{mobile:true}}} padding={0} className="rdm-mantine-appshell">
 <AppShell.Navbar p={collapsed?7:12} className="rdm-mantine-nav">
  <Group className={"rdm-brand-row"+(collapsed?" rdm-brand-collapsed":"")} justify="space-between" wrap="nowrap"><Brand collapsed={collapsed}/><Tooltip label={collapsed?"Expand sidebar":"Collapse sidebar"} position="right"><ActionIcon variant="subtle" color="gray" size={30} aria-label={collapsed?"Expand sidebar":"Collapse sidebar"} onClick={()=>setCollapsed(v=>!v)}>{collapsed?<PanelLeftOpen size={19}/>:<PanelLeftClose size={19}/>}</ActionIcon></Tooltip></Group>
  <AppShell.Section grow component={ScrollArea} type={collapsed?"never":"hover"} scrollbarSize={4}><Stack gap={17}>{links(collapsed)}</Stack></AppShell.Section>
  <AppShell.Section mt={8}><Divider mb={7}/>{footer(collapsed)}</AppShell.Section>
 </AppShell.Navbar>
 </AppShell>
 {createPortal(<Group gap={8} wrap="nowrap" className="rdm-mobile-brand"><Burger opened={open} onClick={()=>setOpen(v=>!v)} size="sm" aria-label="Open navigation"/><Brand mobileHeader/></Group>,document.getElementById("rdm-mobile-brand-mount"))}
 <Drawer opened={open} onClose={()=>setOpen(false)} title={<Brand/>} size={270} padding="md" zIndex={400} classNames={{content:"rdm-mantine-drawer",header:"rdm-drawer-header"}}><Stack gap={17}>{links(false)}<Divider/>{footer(false)}</Stack></Drawer>
 </>;
}
createRoot(document.getElementById("rdm-mantine-root")).render(<MantineProvider theme={theme} forceColorScheme="dark"><Shell/></MantineProvider>);
