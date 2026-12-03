// Regenerate static configuration projections; keep no-JS navigation and checkout.
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve, posix } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';
import { DRIVE_CONFIG, speedLimitWords } from '../site/test-drive/drive-config.mjs';

import { buildPatchPages } from './build-patch-pages.mjs';
import { buildCostPages, costLedger } from './build-cost-pages.mjs';

const root = fileURLToPath(new URL('../site/', import.meta.url));
const read = p => readFileSync(resolve(root,p),'utf8');
const nav = JSON.parse(read('assets/navigation.json'));
const structuralTabs = JSON.parse(read('structural/navigation.json'));
const escape = value => String(value).replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const changes = new Map();
const source = p => changes.get(p) ?? read(p);
function replace(p, pattern, replacement) {
  const html = source(p);
  if (!pattern.test(html)) throw Error(p + ': generated region not found: ' + pattern);
  changes.set(p,html.replace(pattern,()=>replacement));
}
function mainNavigation(page) {
  const links = nav.links.map(({href,label,external,page:target})=>{
    const url = external || href.startsWith('/') ? href : posix.relative(posix.dirname(page),href);
    return '<a href="'+escape(url)+'"'+((target ?? href)===page?' aria-current="page"':'')+(external?' target="_blank" rel="noopener"':'')+'>'+escape(label)+'</a>';
  }).join('');
  return '<nav aria-label="Main navigation">'+links+'</nav>';
}
for (const page of nav.pages) {
  replace(page,/<nav aria-label="Main navigation">[\s\S]*?<\/nav>/,mainNavigation(page));
}
for (const [page, html] of buildCostPages(costLedger, mainNavigation)) {
  changes.set(page, html);
}
// Historical report data stay untouched; only the shared navigation is generated.
for (const [page] of structuralTabs) {
  const links = structuralTabs.map(([href,label])=>'<a href="'+href+'"'+(href===page?' aria-current="page"':'')+'>'+label+'</a>').join('');
  replace('structural/'+page,/<nav class="design-tabs" aria-label="Structural design iterations">[\s\S]*?<\/nav>/,
    '<nav class="design-tabs" aria-label="Structural design iterations">'+links+'</nav>');
}

const skin = JSON.parse(read('assets/panel-skin.json'));
replace('the_build.html', /<input id="preview-bare-steel"[^>]*>/,
  '<input id="preview-bare-steel" type="checkbox" data-metallic="'+skin.bareSteel.metallic+'" data-roughness="'+skin.bareSteel.roughness+'">');
replace('the_build.html', /<a data-panel-material[^>]*>/,
  '<a data-panel-material data-finish="'+escape(skin.name)+'" href="assets/'+escape(skin.reference)+'">');

// Project the Eye Lab screenshot into static share cards and the loading poster.
const eyePreview = JSON.parse(read('assets/eye-preview.json'));
const eyePage = source('eyes.html');
const eyeTitle = eyePage.match(/<title>([^<]+)<\/title>/)[1];
const eyeDescription = eyePage.match(/<meta name="description" content="([^"]+)">/)[1];
const eyeImage = escape(new URL(eyePreview.image, eyePreview.page).href);
replace('eyes.html', /<!-- Eye preview -->[\s\S]*?<!-- \/Eye preview -->/, `<!-- Eye preview -->
<link rel="canonical" href="${escape(eyePreview.page)}">
<meta property="og:type" content="website">
<meta property="og:title" content="${eyeTitle}">
<meta property="og:description" content="${eyeDescription}">
<meta property="og:url" content="${escape(eyePreview.page)}">
<meta property="og:image" content="${eyeImage}">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="${eyePreview.width}">
<meta property="og:image:height" content="${eyePreview.height}">
<meta property="og:image:alt" content="${escape(eyePreview.alt)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="${eyeTitle}">
<meta name="twitter:description" content="${eyeDescription}">
<meta name="twitter:image" content="${eyeImage}">
<meta name="twitter:image:alt" content="${escape(eyePreview.alt)}">
<!-- /Eye preview -->`);
replace('eyes.html', /<model-viewer id="eye-model" poster="[^"]*"/,
  '<model-viewer id="eye-model" poster="' + escape(eyePreview.image) + '"');

// Keep active model consumers, including static poster fallbacks, on one asset revision.
const release = JSON.parse(read('assets/vehicle-release.json'));
const fieldPage = 'structural/iteration-10.html';
const survey = JSON.parse(read(release.survey));
const modelPage = 'structural/iteration-'+release.revision+'.html';
const openArea = Math.PI / (2*Math.sqrt(3)) * (skin.holeDiameterInches/skin.nearestCenterInches)**2;
const inches = n => {
  for (const denominator of [1,2,4,8,16,32,64]) {
    if (Number.isInteger(n*denominator)) return denominator===1?String(n):(n*denominator)+'/'+denominator;
  }
  return String(n);
};
replace('structural/iteration-11.html',/<p id="skin-pattern">[\s\S]*?<\/p>/,'<p id="skin-pattern">The working McNichols pattern has '+
  inches(skin.holeDiameterInches)+' in round holes on '+inches(skin.nearestCenterInches)+' in staggered centers, giving '+
  (100*openArea).toFixed(1)+'% open area. The painted web retains fine grain from the reference photograph.</p>');
replace('the_build.html',/Download Rev \d+ GLB/,'Download Rev '+release.revision+' GLB');
const readings = new Map(survey.measurements.map(m=>[m.id,m]));
const value = id=>readings.get(id).value;
const row = cells=>'<tr><th scope="row">'+escape(cells[0])+'</th>'+
  cells.slice(1).map(cell=>'<td>'+escape(cell)+'</td>').join('')+'</tr>';
const sections = survey.inferences.chassis_rail_geometry;
replace(fieldPage,/<tbody id="rail-readings">[\s\S]*?<\/tbody>/,'<tbody id="rail-readings">'+
  ['front','rear'].map(end=>{
    const r=sections[end];
    return row([end==='front'?'Front':'Rear',r.opening,...[r.outside_width,r.inside_width,r.height,r.flange_width].map(n=>n+' in')]);
  }).join('')+'</tbody>');
let lastRange;
const roofRows = Array.from({length:value('ROOF-001')},(_,i)=>{
  const id = 'ROOF-'+String(i<6?i+2:i+3).padStart(3,'0');
  const m = readings.get(id);
  const interval = i<6 ? m.range ?? [m.value,m.value] : lastRange.map(x=>x+m.value);
  lastRange=interval;
  const span=interval[0]===interval[1]?String(interval[0]):interval.join('–');
  return row(['R'+(i+1),span+' in'+(i<6?'':' · chained'),(interval[0]+interval[1])/2+' in']);
});
replace(fieldPage,/<tbody id="roof-readings">[\s\S]*?<\/tbody>/,'<tbody id="roof-readings">'+roofRows.join('')+'</tbody>');
replace(fieldPage,/<p id="wheel-reading">[\s\S]*?<\/p>/,'<p id="wheel-reading">The photographed '+
  escape(survey.inferences.tire_geometry.observed_size)+' tire sets the wheel model to about '+value('WH-001')+
  ' in outside diameter with a '+value('WH-002')+' in bead seat. All six tire positions use that envelope. The '+
  survey.inferences.tire_geometry.provisional_loaded_radius+' in hub height is an estimate. The axle centers retain Earl’s measured '+
  value('EXT-002')+' in wheelbase.</p>');
const currentAsset=/(earl-dj-panel-register\.csv|earl-survey-fit\.glb|BAAABS-Animated-Eyes\.blend|baaabs-earl-iteration\d+\.(?:glb|blend)|earl-front-x-hero\.jpg|earl-symmetric\.jpg|earl-pitch-\d+\.jpg|earl-painted-panel-detail\.jpg|home-model\/(?:viewer\.js|shell\.mesh|poster\.jpg)|drive-model\.mesh|(?:script|game|renderer)\.js|panel-skin\.mjs|donor-photo\.mjs|view\.mjs)\?v=[\w.-]+/g;
for(const page of ['index.html','pitch.html','eyes.html','the_build.html','model/index.html','script.js',modelPage,'assets/home-model/viewer.js',
  'test-drive/index.html','test-drive/game.js','test-drive/renderer.js']){
  changes.set(page,source(page).replace(currentAsset,(_,asset)=>{
    const file = asset.endsWith('.glb')?release.glb:asset.endsWith('.blend')?release.blend:asset;
    return file+'?v='+release.assetVersion;
  }));
}

const fieldScriptHash=createHash('sha256').update(read('structural/field-10/report.mjs')).digest('hex').slice(0,10);
replace(fieldPage,/field-10\/report\.mjs\?v=[\w.-]+/,'field-10/report.mjs?v='+fieldScriptHash);
const inspectorHash=createHash('sha256').update(read('panel-inspector.js')).digest('hex').slice(0,10);
replace('the_build.html',/panel-inspector\.js\?v=[\w.-]+/,'panel-inspector.js?v='+inspectorHash);
const layerHash=createHash('sha256').update(read('panel-layers.js')).digest('hex').slice(0,10);
replace('the_build.html',/panel-layers\.js\?v=[\w.-]+/,'panel-layers.js?v='+layerHash);

const sandbox = {window:{}, module:{exports:{}}, URL};
runInNewContext(read('assets/patch-config.js'),sandbox);
runInNewContext(read('assets/patch.js'),sandbox);
const patch = sandbox.window.BAAABS_PATCH;
for (const [page, html] of buildPatchPages(patch, sandbox.module.exports.checkoutLink, mainNavigation)) {
  changes.set(page, html);
}

const drive = 'test-drive/index.html', mph=DRIVE_CONFIG.speedLimitMph;
replace(drive,/<small>MPH &nbsp;\/&nbsp; LIMIT [\d.]+<\/small>/,'<small>MPH &nbsp;/&nbsp; LIMIT '+mph+'</small>');
replace(drive,/<span><kbd>5<\/kbd> Cruise at [\d.]+<\/span>/,'<span><kbd>5</kbd> Cruise at '+mph+'</span>');
replace(drive,/<button data-key="Digit5" id="cruise-button" aria-label="Cruise at [\d.]+ mph" aria-pressed="false">Cruise [\d.]+<\/button>/,'<button data-key="Digit5" id="cruise-button" aria-label="Cruise at '+mph+' mph" aria-pressed="false">Cruise '+mph+'</button>');
replace(drive,/<p id="copy">One black sheep\. Two rear poofers\.<br>Keep it at [^<]+ miles an hour\.<\/p>/,'<p id="copy">One black sheep. Two rear poofers.<br>Keep it at '+speedLimitWords+' miles an hour.</p>');
for(const property of ['og','twitter']){
  const attribute=property==='og'?'property':'name';
  const pattern=new RegExp('<meta '+attribute+'="'+property+':description" content="Drive baaabs across deep playa, fire the poofers, and keep it at [^"]+ miles an hour\\.">');
  replace(drive,pattern,'<meta '+attribute+'="'+property+':description" content="Drive baaabs across deep playa, fire the poofers, and keep it at '+speedLimitWords+' miles an hour.">');
}

const write=process.argv.includes('--write');
let stale=0;
for(const [p,html] of changes){
  const target = resolve(root,p);
  if(existsSync(target) && html===read(p))continue;
  stale++;
  if(write){
    mkdirSync(dirname(target),{recursive:true});
    writeFileSync(target,html);
  }
  console.log((write?'Updated ':'Stale ')+p);
}
if(stale&&!write){console.error('Run node tools/sync-site-config.mjs --write and commit the generated pages.');process.exitCode=1;}
else console.log('Site configuration projections verified.');
