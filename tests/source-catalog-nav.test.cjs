const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const test=require('node:test');
const vm=require('node:vm');

const root=path.join(__dirname,'../app/static');
const load=name=>fs.readFileSync(path.join(root,name),'utf8');

test('shared navigation links directly from Discover to the magazine Source Catalog',()=>{
 const html=load('index.html');
 assert.match(html, /data-view="discover".*?<a href="\/admin\/sources\/catalog" data-view="source-catalog".*?<span>Source Catalog<\/span><\/a><a href="\/indexer"/s);
 assert.equal([...html.matchAll(/data-view="source-catalog"/g)].length,1);
 assert.match(html, /href="\/admin\/sources" data-view="sources"/);
});

test('magazine and comic catalog views use the same accessible sidebar active state',()=>{
 const links=['discover','source-catalog','sources'].map(view=>{
  const state={};
  return {state,dataset:{view},classList:{toggle:(key,on)=>state[key]=on},
   setAttribute:(key,value)=>state[key]=value,removeAttribute:key=>delete state[key]};
 });
 const context={window:{},document:{querySelectorAll:selector=>{
  assert.equal(selector,'#nav [data-view]');
  return links;
 }}};
 vm.runInNewContext(load('library-shell.js'),context);
 for(const active of ['discover','source-catalog','sources']){
  context.window.RdmLibraryShell.setWorkspaceNav(active);
  for(const link of links){
   assert.equal(link.state.selected,link.dataset.view===active);
   assert.equal(link.state['aria-current'],link.dataset.view===active?'page':undefined);
  }
 }
 assert.match(load('app.js'),/section==='sources'&&mode==='catalog'\?'source-catalog':section/);
 assert.match(load('comics.js'),/inCatalog\?'source-catalog':inSources\?'sources':'discover'/);
});
