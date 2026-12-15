const assert = require('node:assert/strict');
const fs = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');

const code = fs.readFileSync(require('node:path').join(__dirname,'../app/static/app.js'),'utf8');
const start = code.indexOf('let indexCountRequest;');
const stop = code.indexOf('async function loadRemoteIndex(){',start);
assert.ok(start>=0 && stop>start);

function fixture(page=1){
 const calls=[],pending=[],state={more:null, labels:[]};
 const host={querySelectorAll:()=>state.labels,set innerHTML(v){
  state.labels.forEach(x=>x.isConnected=false);
  state.labels=state.nextLabels;
  state.nextLabels=[];
  state.html=v;
 }};
 state.nextLabels=[];
 const c=vm.createContext({URLSearchParams,AbortController,indexLoading:false,indexReload:false,
  indexParams:new URLSearchParams({q:'é test',page}),
  $:()=>host,indexIssueRow:()=>'<tr>row</tr>',empty:x=>x,
  pager:(_,more,label)=>{state.more=more;state.nextLabels.push({textContent:label,isConnected:true});return label;},
  api:(url,_method,_body,signal)=>{
   calls.push({url,signal});
   return new Promise(resolve=>pending.push(resolve));
  }});
 vm.runInContext(code.slice(start,stop),c);
 return {state,calls,pending,load:()=>vm.runInContext('loadIndex()',c)};
}

test('first page paints exact next control before deferred count; new request aborts stale count',async()=>{
 const f=fixture(), first=f.load();
 assert.equal(new URLSearchParams(f.calls[0].url.split('?')[1]).get('count'),'deferred');
 f.pending.shift()({items:[{}],limit:1,page:1,has_more:true});
 await first;
 assert.ok(f.state.html.includes('<tr>row</tr>'));
 assert.equal(f.state.more,true);
 assert.equal(f.state.labels[0].textContent,'1 shown · Page 1');
 assert.equal(new URLSearchParams(f.calls[1].url.split('?')[1]).get('count'),'only');
 const original=f.state.labels[0];
 const second=f.load();
 assert.equal(f.calls[1].signal.aborted,true);
 f.pending.shift()({total:812});
 f.pending.shift()({items:[{}],limit:1,page:1,has_more:false});
 await second;
 assert.equal(f.state.more,false);
 assert.equal(f.state.labels[0].textContent,'1 issues · Page 1');
 assert.equal(original.textContent,'1 shown · Page 1');
 assert.equal(f.calls.length,3);
});

test('empty out-of-range page fetches count instead of inventing a total',async()=>{
 const f=fixture(7), first=f.load();
 f.pending.shift()({items:[],limit:50,page:7,has_more:false});
 await first;
 assert.equal(f.state.more,false);
 f.pending.shift()({total:12});
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(f.state.labels[0].textContent,'12 issues · Page 7');
});
