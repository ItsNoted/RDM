const {strict: assert} = require('node:assert');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');
const app = readFileSync('app/static/app.js','utf8');
const code = app.slice(app.indexOf('function publicationCatalogNotice('),app.indexOf('function publicationView('));
const ctx = vm.createContext({});
vm.runInContext(code,ctx);
test('show only an exact missing count and link to the source',()=>{
 const f=ctx.publicationCatalogNotice;
 assert.equal(f({source_id:36,missing:20}),'20 more issues in the catalog. <a href="/admin/sources/36">Scan source</a>');
 assert.match(f({source_id:28,missing:1}),/^1 more issue in the catalog/);
 for (const gap of [null,undefined,{source_id:36,missing:0},{source_id:36,missing:'20'},{source_id:'javascript:',missing:3}]) assert.equal(f(gap),'');
});
