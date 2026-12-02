const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const path=require('node:path'),site=path.resolve(__dirname,'../site');
const html=fs.readFileSync(path.join(site,'panels-bluebird-v24.html'),'utf8');
const script=html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
class Element {
 constructor(tag='div'){this.tagName=tag.toUpperCase();this.children=[];this.events={};this.style={};this.dataset={};this.value='';this.hidden=false;this._text='';this.checked=false;this.parentNode=null;this.classList={toggle(){}};}
 before(){}
 before(){}
 addEventListener(type,fn){(this.events[type]??=[]).push(fn)}
 emit(type,props={}){for(const fn of this.events[type]||[])fn({target:this,pointerId:1,pointerType:'mouse',buttons:0,clientX:100,clientY:100,detail:1,stopPropagation(){},preventDefault(){},...props})}
 append(...items){for(const item of items){item.parentNode=this;this.children.push(item)}}
 remove(){if(this.parentNode)this.parentNode.children=this.parentNode.children.filter(x=>x!==this)}
 closest(){return this.slot?.startsWith('hotspot-')?this:null}
 replaceChildren(...items){this.children=items;this._text=''}
 setAttribute(k,v){this[k]=v}
 set textContent(s){this._text=String(s);this.children=[]}
 get textContent(){return this._text+this.children.map(c=>c.textContent).join('')}
 getBoundingClientRect(){return this===model?{width:800,height:480}:{width:220,height:36}}
}
const els=new Map();const el=id=>{if(!els.has(id))els.set(id,new Element());return els.get(id)};
const doc=new Element(),win=new Element();doc.querySelector=el;doc.querySelectorAll=()=>[];doc.createTextNode=s=>{const n=new Element();n.textContent=s;return n};doc.querySelectorAll=()=>[];doc.createTextNode=s=>{const n=new Element();n.textContent=s;return n};doc.createElement=t=>new Element(t);doc.createElementNS=(ns,t)=>new Element(t);
const model=el('#model');model.model={materials:[]};let hit='B-P-050';model.materialFromPoint=()=>hit?{name:'Panel_'+hit+'_skin'}:null;model.updateHotspot=()=>{};model.cameraOrbit='0deg 75deg 24m';
model.getCameraOrbit=()=>{const [t,p,r]=model.cameraOrbit.split(' ').map(parseFloat);return {theta:t*Math.PI/180,phi:p*Math.PI/180,radius:r}};
model.queryHotspot=name=>{const m=model.children.find(x=>x.slot===name);if(!m)return null;const [x,y,z]=m.dataset.position.split(' ').map(parseFloat);return {canvasPosition:{x:400+x*25,y:400-y*35,z:0},facingCamera:true}};
el('#inspect-vertices').checked=true;
let next=1;const frames=new Map();const context=vm.createContext({document:doc,window:win,innerWidth:1000,innerHeight:700,requestAnimationFrame:f=>{const id=next++;frames.set(id,f);return id},cancelAnimationFrame:id=>frames.delete(id),setTimeout:()=>1,clearTimeout(){},console});
vm.runInContext(script,context);function flush(){for(const [id,f]of[...frames]){frames.delete(id);f()}}
const data=vm.runInContext('DATA',context),panel=id=>data.panels.find(p=>p.id===id),row=id=>el('#rows').children.find(r=>r.children[0].textContent===id),current=()=>el('#current-row').children[0].children[0].textContent;
let checks=0;function check(name,f){f();checks++;console.log('PASS',name)}
check('table hover preserves current and shows only name',()=>{row('B-P-049').emit('pointerenter');assert.equal(current(),'H-D-001');assert.equal(el('#panel-tooltip').textContent,panel('B-P-049').name);assert.equal(el('#panel-tooltip').hidden,false)});
check('tooltip follows pointer and stays on screen',()=>{row('B-P-049').emit('pointermove',{clientX:990,clientY:690});assert.equal(el('#panel-tooltip').style.left,'756px');assert.equal(el('#panel-tooltip').style.top,'640px')});
check('keyboard focus does not select, button click does',()=>{row('B-P-049').children[0].children[0].emit('focus');assert.equal(current(),'H-D-001');row('B-P-049').children[0].children[0].emit('click');assert.equal(current(),'B-P-049');assert.match(el('#title').textContent,/B-P-049/)});
check('model hover preserves selection',()=>{model.emit('pointermove');flush();assert.equal(current(),'B-P-049');assert.equal(el('#panel-tooltip').textContent,panel('B-P-050').name)});
check('model click selects picked panel',()=>{model.emit('pointerdown');model.emit('pointerup');model.emit('click');flush();assert.equal(current(),'B-P-050');assert.equal(el('#panel-tooltip').hidden,true)});
check('camera dragging never selects',()=>{hit='B-P-052';model.emit('pointerdown');model.emit('pointermove',{buttons:1,clientX:150});model.emit('pointerup',{clientX:150});model.emit('click',{clientX:150});flush();assert.equal(current(),'B-P-050')});
check('touch tap selects without hover tooltip',()=>{model.emit('pointerdown',{pointerType:'touch'});model.emit('pointerup',{pointerType:'touch'});model.emit('click',{pointerType:'touch'});flush();assert.equal(current(),'B-P-052');assert.equal(el('#panel-tooltip').hidden,true)});
check('multi-touch orbit never selects',()=>{hit='B-P-051';model.emit('pointerdown',{pointerType:'touch'});model.emit('pointerdown',{pointerId:2,pointerType:'touch'});model.emit('pointerup',{pointerId:2,pointerType:'touch'});model.emit('pointerup',{pointerType:'touch'});model.emit('click');assert.equal(current(),'B-P-052')});
check('empty model space hides tooltip without changing selection',()=>{hit=null;model.emit('pointermove');flush();assert.equal(el('#panel-tooltip').hidden,true);assert.equal(current(),'B-P-052')});
for(const type of ['pointerleave','scroll','resize','Escape'])check(type+' dismisses tooltip',()=>{hit='B-P-051';model.emit('pointermove');flush();assert.equal(el('#panel-tooltip').hidden,false);if(type==='Escape')doc.emit('keydown',{key:'Escape'});else(type==='pointerleave'?model:win).emit(type);assert.equal(el('#panel-tooltip').hidden,true);assert.equal(current(),'B-P-052')});
check('row click selects panel',()=>{row('B-P-065').emit('click');assert.equal(current(),'B-P-065')});
console.log(checks+' workshop behavior checks passed');


vm.runInContext(fs.readFileSync(path.join(site,'panel-audit.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(site,'panel-inspector.js'),'utf8'),context);
check('entrance example loads correct edges and preserves vertical jamb',()=>{
 el('#entrance-example').emit('click');flush();assert.equal(current(),'B-P-052');assert.equal(el('#compare-panel').value,'B-P-033');assert.equal(el('#edge-a').value,'0');assert.equal(el('#edge-b').value,'2');assert.match(el('#edge-comparison').textContent,/Side-view angle: 0.00°/);assert.match(el('#edge-comparison').textContent,/3D angle: 8.00°/);assert.equal(model.children.filter(x=>x.slot?.startsWith('hotspot-inspect')).length,6);
 const p=panel('B-P-052').vertices_m;assert.ok(Math.abs(p[1][0]-p[2][0])<1e-6);assert.ok(Math.abs(p[1][1]-p[2][1])<1e-6);
});
check('projected edge overlays match both triangles',()=>{flush();assert.equal(el('#edge-overlay').children.length,6);assert.equal(el('#edge-overlay').children.filter(l=>l['stroke-width']===5).length,2)});
check('comparison vertex click changes edge without changing current panel',()=>{model.children.find(x=>x.slot==='hotspot-inspect-B-1').emit('click');assert.equal(current(),'B-P-052');assert.equal(el('#edge-b').value,'1')});
check('inspector keeps hover tooltips name-only and selection unchanged',()=>{hit='B-P-049';model.emit('pointermove');flush();assert.equal(current(),'B-P-052');assert.equal(el('#panel-tooltip').textContent,panel('B-P-049').name);model.children.find(x=>x.slot==='hotspot-inspect-A-0').emit('pointerenter');assert.equal(el('#panel-tooltip').hidden,true)});
check('vertex visibility toggle removes and restores markers and edges',()=>{el('#inspect-vertices').checked=false;el('#inspect-vertices').emit('change');flush();assert.equal(model.children.filter(x=>x.slot?.startsWith('hotspot-inspect')).length,0);assert.equal(el('#edge-overlay').children.length,0);el('#inspect-vertices').checked=true;el('#inspect-vertices').emit('change');flush();assert.equal(model.children.filter(x=>x.slot?.startsWith('hotspot-inspect')).length,6)});
check('camera presets and incremental rotation use current orientation',()=>{el('#view-passenger').emit('click');assert.match(model.cameraOrbit,/^180deg 90deg /);el('#rotate-right').emit('click');assert.match(model.cameraOrbit,/^195deg 90deg /);el('#rotate-up').emit('click');assert.match(model.cameraOrbit,/ 75deg /);el('#view-driver').emit('click');assert.match(model.cameraOrbit,/^0deg 90deg /);el('#view-top').emit('click');assert.match(model.cameraOrbit,/^0deg 5deg /);el('#view-face').emit('click');assert.match(model.cameraOrbit,/ 90deg /)});
check('audit loads review pair and retains all findings',()=>{assert.equal(el('#audit-pair').children.length,win.PANEL_ALIGNMENT_AUDIT.corrected.length+win.PANEL_ALIGNMENT_AUDIT.reviewPairs.length);el('#audit-pair').value='3';el('#inspect-audit-pair').emit('click');assert.equal(current(),'B-P-007');assert.equal(el('#compare-panel').value,'B-P-017');assert.ok(el('#audit-summary').textContent.includes(win.PANEL_ALIGNMENT_AUDIT.reviewPairs.length+' existing surface-crossing pairs'))});
check('corrected tapered seam measures parallel in full 3D',()=>{el('#audit-pair').value='2';el('#inspect-audit-pair').emit('click');assert.equal(current(),'B-P-053');assert.match(el('#edge-comparison').textContent,/3D angle: 0.00°/);assert.equal(el('#vertex-coordinates').children.length,6)});
check('comparing a panel with itself clears comparison',()=>{el('#compare-panel').value='B-P-053';el('#compare-panel').emit('change');assert.equal(el('#compare-panel').value,'');assert.equal(el('#edge-b').disabled,true)});
check('material highlighting restores originals when inspector is hidden',()=>{
 const material={name:'Panel_B-P-053',pbrMetallicRoughness:{baseColorFactor:[.1,.1,.1,1],setBaseColorFactor(v){this.baseColorFactor=v}},emissiveFactor:[0,0,0],setEmissiveFactor(v){this.emissiveFactor=v}};model.model.materials=[material];vm.runInContext('clearFlash();paintHighlights()',context);assert.equal(material.pbrMetallicRoughness.baseColorFactor[0],1);el('#inspect-vertices').checked=false;el('#inspect-vertices').emit('change');assert.deepEqual([...material.pbrMetallicRoughness.baseColorFactor],[.1,.1,.1,1]);
});
console.log(checks+' total workshop and inspector checks passed');

check('retired crown ID resolves to its merged quadrilateral',()=>{el('#search').value='B-P-018';el('#search').emit('input');assert.equal(el('#rows').children.length,1);assert.equal(el('#rows').children[0].children[0].textContent,'B-P-017');assert.equal(panel('B-P-017').vertices_m.length,4)});
check('source ID search finds both lighter pieces',()=>{el('#search').value='B-P-061';el('#search').emit('input');assert.deepEqual(el('#rows').children.map(r=>r.children[0].textContent),['B-P-061','B-P-067']);el('#search').value='';el('#search').emit('input')});
check('lighter-panel shortcut compares the shared split seam',()=>{el('#handling-example').emit('click');assert.equal(current(),'B-P-061');assert.equal(el('#compare-panel').value,'B-P-067');assert.match(el('#edge-comparison').textContent,/3D angle: 0.00°/)});
check('16 crown merges and 16 side splits preserve 206 distinct panels',()=>{const audit=win.PANEL_ALIGNMENT_AUDIT;assert.equal(data.panels.length,206);assert.equal(new Set(data.panels.map(p=>p.id)).size,206);assert.equal(audit.crownMerges.length,16);assert.equal(audit.sideSplits.length,16);for(const m of audit.crownMerges){assert.equal(panel(m.retained_id).vertices_m.length,4);assert.equal(panel(m.retired_id),undefined)}for(const p of audit.sideSplits){assert.ok(Math.abs(panel(p.result_ids[0]).net_area_m2-panel(p.result_ids[1]).net_area_m2)<.00015)}});
console.log(checks+' total workshop, geometry-data and inspector checks passed');

function layerMaterial(name,color=[.1,.2,.3,1],alpha='OPAQUE'){
 return {name,alpha,getAlphaCutoff(){return .5},setAlphaCutoff(){},pbrMetallicRoughness:{setMetallicFactor(){},setRoughnessFactor(){},baseColorFactor:color,setBaseColorFactor(v){this.baseColorFactor=v}},emissiveFactor:[0,0,0],setEmissiveFactor(v){this.emissiveFactor=v},getAlphaMode(){return this.alpha},setAlphaMode(v){this.alpha=v}};
}
const layers=['subframe','deckframe','panels','bus','deck','equipment'];for(const g of layers)el('#layer-'+g).checked=true;
const skin=layerMaterial('Panel_B-P-061',[.1,.1,.1,1],'MASK'),frame=layerMaterial('Workshop_subframe_steel'),roof=layerMaterial('Workshop_deckframe_steel'),bus=layerMaterial('Workshop_bus_paint');
vm.runInContext('restoreHighlights()',context);model.model.materials=[skin,frame,roof,bus];
vm.runInContext(fs.readFileSync(path.join(site,'panel-layers.js'),'utf8'),context);
check('frame-only view hides skin and bus while showing both frames',()=>{
 el('#show-framing').emit('click');assert.equal(skin.alpha,'BLEND');assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],0);assert.equal(bus.pbrMetallicRoughness.baseColorFactor[3],0);assert.equal(frame.pbrMetallicRoughness.baseColorFactor[3],1);assert.equal(roof.pbrMetallicRoughness.baseColorFactor[3],1);assert.equal(current(),'B-P-061');
});
check('hidden skin stays hidden through highlighting and cannot be picked',()=>{
 vm.runInContext('paintHighlights()',context);assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],0);hit='B-P-050';model.emit('pointermove');flush();assert.equal(el('#panel-tooltip').hidden,true);model.emit('pointerdown');model.emit('pointerup');model.emit('click');assert.equal(current(),'B-P-061');
});
check('table selection reveals skin and restores original alpha mode',()=>{
 row('B-P-050').emit('click');assert.equal(current(),'B-P-050');assert.equal(el('#layer-panels').checked,true);assert.equal(skin.alpha,'MASK');assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],1);assert.equal(bus.pbrMetallicRoughness.baseColorFactor[3],0);
});
check('frame controls act independently and all-layers restores visibility',()=>{
 el('#layer-deckframe').checked=false;el('#layer-deckframe').emit('change');assert.equal(roof.pbrMetallicRoughness.baseColorFactor[3],0);assert.equal(frame.pbrMetallicRoughness.baseColorFactor[3],1);el('#restore-layers').emit('click');assert.equal(bus.pbrMetallicRoughness.baseColorFactor[3],1);assert.equal(roof.alpha,'OPAQUE');assert.equal(roof.pbrMetallicRoughness.baseColorFactor[3],1);
});
console.log(checks+' total workshop checks passed');

const comparisonIds=()=>el('#compare-panel').children.map(o=>o.value).filter(Boolean);
check('comparison list contains local seam neighbors and excludes remote panels and self',()=>{
 el('#handling-example').emit('click');const ids=comparisonIds();assert.ok(ids.includes('B-P-067'));assert.ok(!ids.includes('B-P-061'));assert.ok(!ids.includes('H-D-001'));assert.ok(!ids.includes('B-D-053'));assert.ok(ids.length<20);
});
check('changing current panel rebuilds neighbors and clears a stale comparison',()=>{
 row('B-P-052').emit('click');assert.equal(el('#compare-panel').value,'');assert.equal(el('#edge-b').disabled,true);assert.ok(comparisonIds().includes('B-P-033'));assert.ok(!comparisonIds().includes('B-P-067'));
 el('#compare-panel').value='B-P-033';el('#compare-panel').emit('change');assert.equal(el('#compare-panel').value,'B-P-033');el('#edge-a').value='1';el('#edge-a').emit('change');assert.equal(el('#compare-panel').value,'B-P-033');
});
check('non-neighbor references cannot persist after refresh',()=>{
 el('#compare-panel').value='H-D-001';el('#compare-panel').emit('change');assert.equal(el('#compare-panel').value,'');assert.equal(el('#edge-b').disabled,true);
});
check('all audited crossing neighbors remain reachable from the inspector',()=>{
 for(let i=0;i<el('#audit-pair').children.length;i++){el('#audit-pair').value=String(i);el('#inspect-audit-pair').emit('click');assert.ok(comparisonIds().includes(el('#compare-panel').value));assert.ok(el('#compare-panel').value)}
});
console.log(checks+' total workshop checks passed');

// Model-viewer exposes unused GLB materials too, but their rendering getters throw.
const glb=fs.readFileSync(path.join(site,'assets/models/baaabs-workshop-v24-six-station.glb'));
const gltf=JSON.parse(glb.subarray(20,20+glb.readUInt32LE(12)).toString());
const usedMaterials=new Set(gltf.nodes.filter(n=>n.mesh!==undefined).flatMap(n=>gltf.meshes[n.mesh].primitives.map(p=>p.material)));
const realMaterials=gltf.materials.map((m,i)=>{
 if(usedMaterials.has(i))return Object.assign(layerMaterial(m.name,m.pbrMetallicRoughness?.baseColorFactor||[1,1,1,1],m.alphaMode||'OPAQUE'),{isLoaded:true,isActive:true});
 return {name:m.name,isLoaded:false,isActive:false,get pbrMetallicRoughness(){throw new Error('Material '+m.name+' has not been loaded')}};
});
// Keep a matching unused material even after asset cleanup, to cover future imports.
realMaterials.unshift({name:'Panel_B-P-052_unused',isLoaded:false,isActive:false,get pbrMetallicRoughness(){throw new Error('Unused panel material accessed')}});
vm.runInContext('restoreHighlights()',context);model.model.materials=realMaterials;
model.materialFromPoint=()=>realMaterials.find(m=>m.isLoaded&&m.name.match(/^Panel_([A-Z]-[DPC]-\d{3})(?:_|$)/)?.[1]===hit)||null;
check('actual GLB material catalog loads without accessing unused materials',()=>{assert.doesNotThrow(()=>model.emit('load'))});
check('hover and click work with the real model material names and unloaded entries',()=>{
 row('B-P-050').emit('click');hit='B-P-052';model.emit('pointermove');flush();assert.equal(current(),'B-P-050');assert.equal(el('#panel-tooltip').textContent,panel('B-P-052').name);assert.deepEqual([...model.materialFromPoint().pbrMetallicRoughness.baseColorFactor],[1,.025,.38,1]);
 model.emit('pointerdown');model.emit('pointerup');model.emit('click');flush();assert.equal(current(),'B-P-052');assert.ok(comparisonIds().includes('B-P-033'));
});
check('layer changes and table selection tolerate unloaded model materials',()=>{
 assert.doesNotThrow(()=>el('#show-framing').emit('click'));row('B-P-061').emit('click');assert.equal(current(),'B-P-061');assert.ok(comparisonIds().includes('B-P-067'));assert.doesNotThrow(()=>el('#restore-layers').emit('click'));
});
console.log(checks+' total workshop checks passed');

// The current workshop must pick the individual Earl plates it actually serves.
const currentHtml = fs.readFileSync(path.join(site, 'the_build.html'), 'utf8');
const currentScript = currentHtml.match(/<script>\s*(const DATA=[\s\S]*?)<\/script>/)[1];
const earl = vm.createContext({ ...context, matchMedia:()=>({matches:false}), location: { hash: '#K-D-003' } });
vm.runInContext(currentScript, earl);
const modelPath = currentHtml.match(/<model-viewer[^>]* id="model" src="([^"]+)"/)[1].split('?')[0];
const bytes = fs.readFileSync(path.join(site, modelPath));
const catalog = JSON.parse(bytes.subarray(20, 20 + bytes.readUInt32LE(12)));
check('Earl workshop opens the linked plate and picks all six plates independently', () => {
 assert.equal(vm.runInContext('selected.id', earl), 'K-D-003');
 for (const node of catalog.nodes.filter(n => n.extras?.hoof_assembly_id)) {
  const materialIndex = catalog.meshes[node.mesh].primitives[0].material;
  model.materialFromPoint = () => catalog.materials[materialIndex];
  const record = vm.runInContext('panelAt(0, 0)', earl);
  const assembly = node.extras.hoof_assembly_id;
  const expected = node.extras.sheet_role === 'aft outer' ? assembly.slice(0, 4) + '003' : assembly;
  assert.equal(record.id, expected);
  assert.equal(record.vertices_m.length, assembly.endsWith('002') ? 5 : 4);
 }
 assert.equal(vm.runInContext("DATA.panels.filter(p=>p.region==='Hoof').length", earl), 6);
 assert.equal(vm.runInContext('panelById.size', earl), vm.runInContext('DATA.panel_count',earl));
});
