'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../app/static/app.js'), 'utf8');
const sort = vm.runInNewContext(source.match(/function comparePublicationIssues[\s\S]*?\n\}/)[0]
  + '\ncomparePublicationIssues');
test('optional archive extras follow the numbered issues in every title sort', () => {
  const rows = [{id:1,publication:'All About History',title:'Optional extra: Annual 2021',date:'2021'},
    {id:2,publication:'All About History',title:'Issue #1',date:'2013'},
    {id:3,publication:'All About History',title:'Issue #111',date:'2021'}];
  for (const mode of ['new','old','az']) {
    const ordered = [...rows].sort((a,b)=>sort(a,b,mode,true));
    assert.equal(ordered[2].id,1);
  }
  assert.deepEqual([...rows].sort((a,b)=>sort(a,b,'new',true)).map(x=>x.id),[3,2,1]);
  assert.deepEqual([...rows].sort((a,b)=>sort(a,b,'old',true)).map(x=>x.id),[2,3,1]);
});
