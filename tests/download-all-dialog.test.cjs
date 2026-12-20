const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {test}=require('node:test');
const vm=require('node:vm');
const app=readFileSync('app/static/app.js','utf8');
const implementation=app.slice(app.indexOf('function confirmTitleBulk('),app.indexOf('function remoteView('));
function setup(){
 let count=25,focused=0,dialog; const calls=[];
 const button={isConnected:true,focus(){focused++}};
 const document={body:{append(node){dialog=node;}},createElement(){
  const events={};
  return {returnValue:'',setAttribute(key,value){this[key]=value;},
   addEventListener(name,fn){events[name]=fn;},showModal(){this.open=true;},
   remove(){this.removed=true;this.open=false;},
   close(value){this.returnValue=value;events.close();}};
 }};
 const ctx=vm.createContext({document,bulkPending:false,bulkConfirming:false,
  root:'discover',id:27, titleDownloadable:()=>Array(count),syncTitleBulk(){},
  async api(...args){calls.push(args);return {queued:count}},async refresh(){},toast(){}});
 vm.runInContext(implementation,ctx);
 return {bulk:()=>ctx.bulk(button),get:()=>dialog,calls,focused:()=>focused,count(n){count=n;}};
}
test('download all opens a counted accessible dialog, cancel and escape do not queue',async()=>{
 for(const value of ['cancel','']){
  const env=setup(), pending=env.bulk(),dlg=env.get();
  assert.match(dlg.innerHTML,/Download 25 issues\?/);
  assert.match(dlg.innerHTML,/Queue 25 downloads/);
  assert.match(dlg.innerHTML,/value="cancel" autofocus/);
  assert.equal(dlg['aria-labelledby'],'title-bulk-heading');
  assert.equal(dlg['aria-describedby'],'title-bulk-description');
  assert.equal(env.calls.length,0);
  dlg.close(value);
  await pending;
  assert.equal(env.calls.length,0);
  assert.equal(env.focused(),1);
  assert.equal(dlg.removed,true);
 }
});
test('confirm queues exactly once, and a changed count requires confirmation again',async()=>{
 const env=setup(), work=env.bulk(), first=env.get();
 await env.bulk(); assert.equal(env.get(),first);
 env.count(1);first.close('queue');
 await Promise.resolve();
 const second=env.get();assert.notEqual(second,first);
 assert.match(second.innerHTML,/Download 1 issue\?/);assert.match(second.innerHTML,/Queue 1 download</);
 assert.equal(env.calls.length,0);
 second.close('queue');await work;
 assert.deepEqual(env.calls,[['/discover/27/download-all','POST']]);
});
test('no empty batch opens or queues',async()=>{
 const env=setup();env.count(0);await env.bulk();assert.equal(env.get(),undefined);assert.deepEqual(env.calls,[]);
});
