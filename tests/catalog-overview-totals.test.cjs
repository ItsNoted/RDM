const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const {test}=require('node:test');
const vm=require('node:vm');
const src=readFileSync(join(__dirname,'../app/static/app.js'),'utf8');
const {summary,totals}=vm.runInNewContext(src.slice(src.indexOf('function catalogOverviewTotals('),src.indexOf('async function renderSourceCatalog('))+'\n({summary:catalogOverviewSummary,totals:catalogOverviewTotals})');
test('magazine totals preserve deduplication and issue scope',()=>{
 const items=[{name:'A',issue_count:12},{name:'  a  ',issue_count:4},
  {name:'Shared Collection',kind:'public_archive',issue_count:6,titles:[{name:'B',issue_count:4}]}];
 assert.equal(totals(items).titles,2);
 assert.equal(totals(items).issues,22);
 assert.equal(totals(items).partial,true);
 assert.equal(summary(items,null),'<strong>3</strong> magazine sources in RDM · <strong>0</strong> added · 22 issues');
});
test('legacy public counts use magazine totals only',()=>{
 assert.equal(summary([{name:'A',issue_count:17}],{schema_version:1,magazines:346,comics:55,total:401}),
  '<strong>1</strong> magazine sources in RDM · <strong>0</strong> added · 17 issues<br><a href="https://itsnoted.github.io/RDM/" target="_blank" rel="noopener noreferrer">Public directory</a>: 346 magazine titles (includes listings you can’t add in RDM)');
});
