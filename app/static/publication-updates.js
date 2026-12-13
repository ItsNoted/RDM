'use strict';
(function(global){
 function dateBounds(date){
  const m=/^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/.exec(date||'');
  if(!m)return null;
  const y=Number(m[1]), month=Number(m[2]), day=Number(m[3]);
  if(y<1000||month>12||m[2]==='00'||m[3]==='00')return null;
  const last=month?new Date(Date.UTC(y,month,0)).getUTCDate():31;
  if(day>last)return null;
  const start=y*10000+(month||1)*100+(day||1);
  const end=y*10000+(month||12)*100+(day||last);
  return [start,end];
 }
 function sequence(title){
  const m=/\b(?:volume|vol\.?)\s*(\d{1,5})\s*(?:[·,;:/–-]\s*)?(?:issue|no\.?)\s*#?\s*(\d{1,6})\b/i.exec(title||'');
  if(m)return [Number(m[1]),Number(m[2])];
  if(/\b(?:volume|vol\.)\b/i.test(title||''))return null;
  const i=/\b(?:issue|number|no\.)\s*#?\s*(\d{1,6})\b|(?:^|\s)#(\d{1,6})(?:\s|$)/i.exec(title||'');
  return i?[null,Number(i[1]||i[2])]:null;
 }
 function compare(candidate,saved){
  const a=dateBounds(candidate.date), b=dateBounds(saved.date);
  if(a&&b){if(a[0]>b[1])return 1;if(a[1]<b[0])return -1;}
  const x=sequence(candidate.title),y=sequence(saved.title);
  if(x&&y&&(x[0]===null)===(y[0]===null))return Math.sign((x[0]||0)-(y[0]||0)||x[1]-y[1]);
  if(a&&b&&a[0]===b[0]&&a[1]===b[1])return 0;
  return null;
 }
 function find(issues){
  const groups=new Map();
  for(const row of issues){if(!row.publication_id)continue;if(!groups.has(row.publication_id))groups.set(row.publication_id,{saved:[],other:[]});const group=groups.get(row.publication_id);if(row.downloaded)group.saved.push(row);else if(!row.rights)group.other.push(row);}
  const newer=new Map();
  for(const [id,{saved,other}] of groups){
   if(!saved.length)continue;
   const seen=new Set();
   const after=other.filter(row=>{
    const evidence=saved.map(old=>compare(row,old)).filter(x=>x!==null);
    if(!evidence.length||evidence.some(x=>x!==1))return false;
    const key=(row.date||'')+'|'+String(row.title||'').trim().toLowerCase();
    if(seen.has(key))return false;seen.add(key);return true;
   });
   if(after.length)newer.set(id,after);
  }
  return newer;
 }
 const api={find,compare,dateBounds,sequence};
 if(typeof module==='object'&&module.exports)module.exports=api;else global.MdmUpdates=api;
})(typeof globalThis==='undefined'?window:globalThis);
