const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');

const source = readFileSync(join(__dirname, '../app/static/app.js'), 'utf8');
const art = vm.runInNewContext(source.split('\n')[0] + '\n' +
 source.slice(source.indexOf('function recoverCover('), source.indexOf('function discoverArt(')) +
 '\n({magazineCatalogArt, recoverCover})');

test('every magazine has distinct local artwork when no real cover is available', () => {
 const render = art.magazineCatalogArt({key:'air-pilot', name:'Air Pilot'});
 assert.match(render, /Catalog artwork, not an issue cover"><span>AP<\/span>/);
 assert.doesNotMatch(render, /<img| hidden/);
 assert.doesNotMatch(art.magazineCatalogArt({name:'<img onerror=x>'}), /<img/);
});

test('curated, issue, publisher and preview images precede the fallback', () => {
 const render = art.magazineCatalogArt({name:'Air Pilot', curated_cover:'/curated.webp',
   issue_covers:['/issue.webp','/curated.webp'], cover_url:'/publisher.webp', preview_url:'/preview.webp'});
 assert.match(render, /src="\/curated.webp"/);
 assert.match(render, /data-cover-queue="\[&quot;\/issue.webp&quot;,&quot;\/publisher.webp&quot;,&quot;\/preview.webp&quot;\]"/);
 assert.match(render, /title="Catalog artwork, not an issue cover" hidden/);
 const img = {dataset:{coverQueue:'["/issue.webp"]'}, nextElementSibling:{hidden:true}};
 art.recoverCover(img);
 assert.equal(img.src, '/issue.webp');
 assert.equal(img.nextElementSibling.hidden, true);
 art.recoverCover(img);
 assert.equal(img.hidden, true);
 assert.equal(img.nextElementSibling.hidden, false);
});
