const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const {test}=require('node:test');
const vm=require('node:vm');
const src=readFileSync(join(__dirname,'../app/static/app.js'),'utf8');
const summary=vm.runInNewContext(src.slice(src.indexOf('function catalogOverviewTotals('),src.indexOf('async function renderSourceCatalog('))+'\ncatalogOverviewSummary');
test('combined total preserves deduplication and explicit magazine issue scope',()=>{
 const items=[{name:'A',issue_count:12},{name:'  a  ',issue_count:4},
  {name:'Shared Collection',kind:'public_archive',issue_count:6,titles:[{name:'B',issue_count:4}]}];
 assert.equal(summary(items,3),'<strong>22</strong> magazine issues · <strong>5</strong> listed titles (2 magazines and 3 comics) · Includes issues from shared archives');
});
test('unavailable comic count is not represented as zero or combined',()=>{
 assert.equal(summary([{name:'A'}],null),'<strong>0</strong> known magazine issues · <strong>1</strong> listed magazine title');
 assert.equal(summary([{name:'A',issue_count:1}],1),'<strong>1</strong> magazine issue · <strong>2</strong> listed titles (1 magazine and 1 comic)');
});
test('the shared counts determine title totals only; magazine issues remain local',()=>{
 assert.equal(summary([{name:'A',issue_count:17}],5,{schema_version:1,magazines:346,comics:55,total:401}),
  '<strong>17</strong> local magazine issues · <strong>401</strong> official catalog titles (346 magazines and 55 comics)');
 assert.equal(summary([{name:'A',issue_count:17}],1,{schema_version:1,magazines:1,comics:1,total:2}),
  '<strong>17</strong> magazine issues · <strong>2</strong> listed titles (1 magazine and 1 comic)');
});
