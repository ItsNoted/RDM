const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const {test}=require('node:test');
const vm=require('node:vm');
const src=readFileSync(join(__dirname,'../app/static/app.js'),'utf8');
const summary=vm.runInNewContext(src.slice(src.indexOf('function catalogOverviewTotals('),src.indexOf('async function renderSourceCatalog('))+'\ncatalogOverviewSummary');
test('magazine totals preserve deduplication and issue scope',()=>{
 const items=[{name:'A',issue_count:12},{name:'  a  ',issue_count:4},
  {name:'Shared Collection',kind:'public_archive',issue_count:6,titles:[{name:'B',issue_count:4}]}];
 assert.equal(summary(items,null),'<strong>22</strong> magazine issues · <strong>2</strong> listed magazine titles · Includes issues from shared archives');
});
test('legacy public counts use magazine totals only',()=>{
 assert.equal(summary([{name:'A',issue_count:17}],{schema_version:1,magazines:346,comics:55,total:401}),
  '<strong>17</strong> local magazine issues · <strong>346</strong> official catalog magazine titles');
});
