'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const script = fs.readFileSync(path.join(__dirname, '../app/static/workspace-activity.js'), 'utf8');
const ids = [...'abcd'].map(char => char.repeat(24));
function harness(saved = new Map()) {
  const elements = new Map();
  const element = () => {
    const handlers = {}, classes = new Set();
    const el = {handlers, classes, textContent:'', hidden:false, open:false,
      attributes:{}, classList:{toggle:(key,on)=>on ? classes.add(key) : classes.delete(key)},
      addEventListener:(name,fn)=>{handlers[name]=fn;},
      setAttribute:(name,value)=>{el.attributes[name]=value;},
      focus(){}, querySelector:()=>el, contains:()=>false, replaceChildren(){}, append(){}};
    return el;
  };
  const get = id => {if (!elements.has(id)) elements.set(id,element()); return elements.get(id);};
  const events={}; let payload={}; let cleared=0; let scheduled;
  vm.runInNewContext(script,{
    document:{getElementById:get,addEventListener:(name,fn)=>{events[name]=fn;}, createElement:element},
    window:{addEventListener:(name,fn)=>{events[name]=fn;}},
    localStorage:{getItem:key=>saved.get(key) ?? null,setItem:(key,value)=>saved.set(key,value)},
    AbortController,URLSearchParams,clearTimeout(){},setTimeout:fn=>{scheduled=fn;return 1;},
    fetch:async url=>{
      if (url.endsWith('/errors/clear')) {cleared++; payload.alerts={count:0};return {ok:true};}
      return {ok:true,json:async()=>payload};
    },
  });
  return {get,saved,cleared:()=>cleared,
    async refresh(catalog_source_ids,count=0,details=false,catalog_recent_ids=[]) {
      payload={counts:{running:0,waiting:0},alerts:{count,...(details?{rows:[]}:{})},catalog_source_ids,catalog_recent_ids};
      await events.visibilitychange();
    }};
}
test('first usable feed is baseline, then one and two additions are counted once', async()=>{
  const a=harness();
  await a.refresh(undefined);
  assert.equal(a.saved.size,0);
  await a.refresh([ids[0],ids[1]]);
  assert.equal(a.get('alertCount').hidden,true);
  await a.refresh([ids[0],ids[1],ids[2]]);
  assert.equal(a.get('alertCount').textContent,1);
  assert.equal(a.get('catalogAlertText').textContent,'1 new source added');
  await a.refresh([ids[3],ids[2],ids[1],ids[0],ids[3]]);
  await a.refresh([ids[0],ids[1],ids[2],ids[3]]);
  assert.equal(a.get('alertCount').textContent,2);
  assert(a.get('workspaceAlerts').classes.has('has-catalog-updates'));
  const reload=harness(a.saved);
  await reload.refresh([ids[0],ids[1],ids[2],ids[3]]);
  assert.equal(reload.get('alertCount').textContent,2);
});
test('errors win the badge; opening Catalog and clearing errors are independent', async()=>{
  const a=harness();
  await a.refresh([ids[0]]);
  await a.refresh([ids[0],ids[1],ids[2]],1);
  assert.equal(a.get('alertCount').textContent,1);
  assert(a.get('workspaceAlerts').classes.has('has-errors'));
  assert(!a.get('workspaceAlerts').classes.has('has-catalog-updates'));
  assert.equal(a.get('catalogAlertText').textContent,'2 new sources added');
  a.get('viewCatalogAlert').handlers.click();
  assert.equal(a.get('catalogAlerts').hidden,true);
  assert(a.get('workspaceAlerts').classes.has('has-errors'));
  assert.equal(a.cleared(),0);
  await a.refresh([ids[0],ids[1],ids[2],ids[3]],1);
  await a.get('clearAlerts').handlers.click();
  assert.equal(a.cleared(),1);
  assert.equal(a.get('alertCount').textContent,1);
  assert(a.get('workspaceAlerts').classes.has('has-catalog-updates'));
});
test('metadata-only feeds, reordering, or returning a previously seen ID do not notify', async()=>{
  const a=harness();
  await a.refresh([ids[0],ids[1]]);
  await a.refresh([ids[1],ids[0]]);
  await a.refresh([ids[0]]);
  await a.refresh([ids[0],ids[1]]);
  assert.equal(a.get('alertCount').hidden,true);
});

test('a new browser only catches up on recently published Catalog sources', async()=> {
  const a = harness();
  await a.refresh([ids[0], ids[1], ids[2]],0,false,[ids[2],ids[3]]);
  assert.equal(a.get('alertCount').textContent,1);
  await a.refresh([ids[0],ids[1],ids[2],ids[3]],0,false,[]);
  assert.equal(a.get('alertCount').textContent,2);
  a.get('viewCatalogAlert').handlers.click();
  assert.equal(a.get('alertCount').hidden,true);
  await a.refresh([ids[0],ids[1],ids[2],ids[3]],0,false,[ids[2]]);
  assert.equal(a.get('alertCount').hidden,true);
});
test('migration preserves unread feed notices without flooding old catalog entries', async()=> {
  const saved = new Map([['rdm-catalog-notices-v1',JSON.stringify({known:[ids[0],ids[1]],pending:[ids[1]]})]]);
  const a = harness(saved);
  await a.refresh([ids[0],ids[1],ids[2],ids[3]],0,false,[ids[0],ids[2]]);
  assert.equal(a.get('alertCount').textContent,2);
  await a.refresh([ids[0],ids[3]]);
  assert.equal(a.get('alertCount').textContent,2);
});
