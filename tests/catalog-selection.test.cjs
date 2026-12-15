const assert = require('node:assert/strict');
const {test} = require('node:test');
const vm = require('node:vm');
const fs = require('node:fs');
const {join} = require('node:path');
const window = {};
const source = p => fs.readFileSync(join(__dirname, '..', 'app', 'static', p), 'utf8');
vm.runInNewContext(source('library-shell.js'), {window});
const shell = window.RdmLibraryShell;

function fixture(count, add) {
 const listeners = {};
 const fields = {};
 const button = name => ({
  hidden:false,disabled:false,textContent:'',
  focus(){this.focused=true},
  closest(){return this},
  hasAttribute(attr){return name===attr}
 });
 for (const n of ['start','cancel','commit','status']) fields['[data-multiple-'+n+']']=button('data-multiple-'+n);
 const rows=Array.from({length:count},(_,i)=>{
  const label={hidden:false}, row={hidden:false};
  return {label,row,checked:false,dataset:{multipleKey:String(i)},disabled:false,focus(){this.focused=true},closest(sel){return sel==='li'?row:sel==='label'?label:this}};
 });
 const page={classList:{toggle(){}},isConnected:true,querySelector:k=>k==='.source-multiple-tools'?true:fields[k],querySelectorAll:()=>rows,addEventListener:(n,fn)=>listeners[n]=fn};
 const ctl=shell.multipleSources(page,{add:async key=>{
  await add(key);
  const i=rows.findIndex(x=>x.dataset.multipleKey===key);
  rows.splice(i,1);
 },finished:async()=>{}});
 const get=n=>fields['[data-multiple-'+n+']'];
 const click=n=>listeners.click({target:get(n)});
 const tick=(i,checked=true)=>{rows[i].checked=checked;listeners.change({target:rows[i]});};
 return {ctl,rows,get,click,tick};
}
test('initially hidden and empty; only checked keys processed in sequence',async()=>{
 const calls=[];let active=0;
 const f=fixture(4,async key=>{assert.equal(++active,1);await Promise.resolve();calls.push(key);active--;});
 f.ctl.sync();assert.ok(f.rows.every(x=>x.label.hidden));await f.click('start');
 assert.ok(f.rows.every(x=>!x.label.hidden&&!x.checked));
 f.tick(1);f.tick(3);assert.equal(f.get('commit').textContent,'Add selected (2)');
 f.rows[1].row.hidden=true;f.ctl.sync();assert.ok(f.rows[1].checked);
 await f.click('commit');assert.deepEqual(calls,['1','3']);
 assert.equal(f.get('status').textContent,'2 added');assert.equal(f.ctl.active,false);
});
test('cancel clears choices; failed sources can be retried without replaying successes',async()=>{
 let fail=true;const calls=[];
 const f=fixture(3,async key=>{calls.push(key);if(fail&&key==='1')throw new Error('retry');});
 await f.click('start');f.tick(1);await f.click('cancel');await f.click('start');
 assert.equal(f.get('commit').textContent,'Add selected (0)');
 f.tick(1);f.tick(2);await f.click('commit');
 assert.equal(f.get('commit').textContent,'Add selected (1)');
 fail=false;await f.click('commit');assert.deepEqual(calls,['1','2','1']);
});
test('selection cap is 25 and both actual catalog entry scripts use the controller',async()=>{
 const f=fixture(26,async()=>{});await f.click('start');for(let i=0;i<25;i++)f.tick(i);
 assert.equal(f.get('commit').textContent,'Add selected (25)');assert.ok(f.rows[25].disabled);
 for(const p of ['comics.js','app.js']){
  assert.match(source(p),/RdmLibraryShell\.multipleToolbar/);
  assert.match(source(p),/RdmLibraryShell\.multipleCheckbox/);
  assert.match(source(p),/RdmLibraryShell\.multipleSources\(/);
 }
});
