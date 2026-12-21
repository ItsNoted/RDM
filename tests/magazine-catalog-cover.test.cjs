const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');

const source = readFileSync(join(__dirname, '../app/static/app.js'), 'utf8');
const art = vm.runInNewContext(source.split('\n')[0] + '\n' +
 source.slice(source.indexOf('function recoverCover('), source.indexOf('function discoverTitleCategories(')) +
 '\n({magazineCatalogArt, discoverArt, recoverCover})');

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

test('public directory artwork replaces initials, with its credit and no referrer', () => {
 const public_cover='https://itsnoted.github.io/RDM/covers/architectural-record.webp?v=0e8ba725f1cd';
 const public_cover_link='https://itsnoted.github.io/RDM/?source=architectural-record';
 const shown=art.magazineCatalogArt({name:'Architectural Record',public_cover,public_cover_link,
   public_cover_credit:'Catalog illustration', preview_url:'/preview.webp'});
 assert.ok(shown.includes(public_cover));
 assert.match(shown, /Architectural Record catalog cover/);
 assert.match(shown, /referrerpolicy="no-referrer"/);
 assert.match(shown, /Catalog illustration<\/a>/);
 assert.match(shown, /title="Catalog artwork, not an issue cover" hidden/);
 const preferred=art.magazineCatalogArt({name:'Architectural Record',public_cover,curated_cover:'/original.webp'});
 assert.match(preferred, /src="\/original.webp"/);
 assert.ok(preferred.includes(public_cover));
 assert.doesNotMatch(art.magazineCatalogArt({name:'Unknown',public_cover:'https://evil.example/cover.webp'}), /<img/);
});

test('Discover grid and list reuse the same public cover as Source Catalog', () => {
 const source={name:'Aerospace America',public_cover:'https://itsnoted.github.io/RDM/covers/aerospace-america.webp?v=123456789abc',covers:['/api/cover/123']};
 for(const mini of [false,true]){
  const html=art.discoverArt([],mini,source);
  assert.ok(html.includes('src="'+source.public_cover+'"'));
  assert.match(html, /Aerospace America catalog cover/);
  assert.match(html, /data-cover-queue="\[&quot;\/api\/cover\/123&quot;\]"/);
  assert.match(html, /discover-cover-default tone-\d+" hidden/);
 }
 assert.ok(art.magazineCatalogArt(source).includes('src="'+source.public_cover+'"'));
 const noMatch=art.discoverArt([],false,{name:'Private Title',covers:['/api/cover/5'],public_cover:'https://elsewhere.invalid/cover.webp'});
 assert.match(noMatch, /src="\/api\/cover\/5"/);
 assert.doesNotMatch(noMatch, /elsewhere/);
 assert.doesNotMatch(art.discoverArt([],false,{name:'Private Title',covers:[]}), /<img/);
});
