const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');
const app = readFileSync('app/static/app.js','utf8');

function fixture(coverUrl, pathname='/discover/42') {
 const content = {};
 const slot = {dataset:{},hidden:true,innerHTML:''};
 const title = {id:42,name:'Electronic Gaming Monthly',public_cover:coverUrl};
 const escape = text => String(text).replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;');
 const elements = {'#publicationTitleCover':slot,'#pubSummary':{},'#resultTitle':{},
  '#cards':{classList:{toggle(){}},innerHTML:''}};
 const ctx = vm.createContext({
  $: key => elements[key], id:42, root:pathname.split('/')[1], base:'/discover', query:'', decade:'',
  data:{publications:[title],issues:[]}, recentOnly:false, e:escape,
  publicationDescription:()=>'<p>Console game reviews</p>', pubIcon:()=>'<svg></svg>',
  RdmLibraryShell:{watchDisplayCovers(){}}
 });
 vm.runInContext(app.slice(app.indexOf('function publicCatalogCover('),app.indexOf('function magazineCatalogArt(')),ctx);
 vm.runInContext(app.slice(app.indexOf('function publicationCatalogNotice('),app.indexOf('const discoverModeKey=')),ctx);
 content.markup = ctx.publicationView(title);
 ctx.renderPublicationIssues([]);
 return {slot,markup:content.markup,ctx,title};
}

test('Discover issue listing displays one catalog title cover in the header',()=>{
 const cover = 'https://itsnoted.github.io/RDM/covers/electronic-gaming-monthly.webp?v=123456789abc';
 const {slot,markup,ctx,title} = fixture(cover);
 assert.equal(slot.hidden,false);
 assert.match(markup, /class="pub-heading"[\s\S]*id="publicationTitleCover"[\s\S]*<h1>Electronic Gaming Monthly<\/h1>[\s\S]*Download All/);
 assert.match(markup, /aria-label="Search this title"/);
 assert.match(markup, /aria-label="Issues"/);
 assert.equal((slot.innerHTML.match(/<img\b/g)||[]).length,1);
 assert.ok(slot.innerHTML.includes('src="'+cover+'"'));
 assert.ok(slot.innerHTML.includes('alt="Electronic Gaming Monthly catalog cover"'));
 // Do not replace an already loaded image on each issue sort/refresh.
 slot.innerHTML='unchanged';
 ctx.renderPublicationTitleCover(title);
 assert.equal(slot.innerHTML,'unchanged');
});

test('No placeholder or external cover is inserted without a catalog match',()=>{
 for(const bad of [undefined,null,'','https://example.com/cover.webp','/api/cover/1']){
  const {slot} = fixture(bad);
  assert.equal(slot.hidden,true);
  assert.equal(slot.innerHTML,'');
 }
});
