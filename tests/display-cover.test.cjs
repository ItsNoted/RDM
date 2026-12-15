const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const test=require('node:test');
const staticDir=path.join(__dirname,'../app/static');
test('cover observer waits until visible, handles DPR, and keeps only the original fallback',()=>{
 const events={}, observed=new Set(), dropped=new Set();
 let callback, margin;
 const view={window:{devicePixelRatio:2},IntersectionObserver:class{
  constructor(fn,opts){callback=fn;margin=opts.rootMargin;}
  observe(x){observed.add(x);}
  unobserve(x){dropped.add(x);}
 }};
 vm.runInNewContext(fs.readFileSync(path.join(staticDir,'library-shell.js'),'utf8'),view);
 const image={dataset:{rdmCover:'/api/cover/42'},isConnected:true,style:{},getBoundingClientRect:()=>({width:150}),addEventListener:(event,fn)=>events[event]=fn};
 view.window.RdmLibraryShell.watchDisplayCovers({querySelectorAll:()=>[image]});
 assert.equal(margin,'100px 0px');
 assert.equal(image.src,undefined);
 assert.ok(observed.has(image));
 callback([{isIntersecting:false,target:image}]);assert.equal(image.src,undefined);
 callback([{isIntersecting:true,target:image}]);
 assert.equal(image.src,'/api/cover/42?thumb=384');
 events.error();assert.equal(image.src,'/api/cover/42');
 events.error();assert.equal(image.hidden,true);
 assert.ok(dropped.has(image));
});
