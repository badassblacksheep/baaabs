import {slot} from '../assets/model-viewer-scene.mjs';
import {installFooters} from '../model/bow-footers.mjs';
import {earlFinish} from '../model/paint/finish.mjs';
import {collect,shown} from './parts.mjs';

const $=id=>document.getElementById(id);
const viewer=$('deck'), shop=!!$('rows');
let scene,items=[],active=[],selected,isolated=false,group='All',road=false;
const register=new Map(), finishes=new Map();
const colors={'Bow footers':'#55dec8',Floor:'#83afff',Wings:'#ff9b55',Trusses:'#ef78bc',Guards:'#e9e3ce'};
const note={
  'Bow footers':'The curved shoe follows the shoulder. The web rises to a flat seat below the lower chord. Survey position and joint design remain open.',
  Floor:'The joists support the fixed boards. Angles support the plywood seams and crossed straps brace the floor in its own plane.',
  Wings:'The leaf rotates at the hinge. The stay braces it when open and folds beneath it for travel.',
  Trusses:'The two side trusses and end frames carry the floor. Check local chord bending between bow seats and truss nodes.',
  Guards:'The guard set comes off for travel. Its connections and lateral resistance still need review.'
};
function camera(az=-23,polar=67,part=null) {
  const [x,y,z]=part?.center||[-.48,shop?3.8:2.35,0];
  const width=part?Math.max(.14,Math.hypot(...part.dims)*.0254):13.8;
  const aspect=viewer.clientWidth/Math.max(viewer.clientHeight,1);
  const distance=width*1.86/Math.min(part?1:shop?2.65:2.1,aspect);
  viewer.cameraTarget=x+'m '+y+'m '+z+'m';
  viewer.cameraOrbit=az+'deg '+polar+'deg '+Math.min(44,distance)+'m';
  viewer.fieldOfView='32deg';
}
function mark(button,on){button.setAttribute('aria-pressed',String(on))}
function paint(){
  for(const item of items){
    const {mesh,original}=item;
    const on=shown(original.name,road,true);
    mesh.visible=on&&(!isolated||selected===item);
    const key=selected===item?'chosen':selected?'other':item.group;
    if(!finishes.has(key)){
      const mat=original.clone();
      mat.color.set(colors[key]|| (key==='chosen'?'#fff294':'#716d79'));
      mat.transparent=key==='other';mat.opacity=mat.transparent ? .22 : 1;
      mat.depthWrite=!mat.transparent;mat.alphaTest=0;mat.metalness=.08;mat.roughness=.62;
      if(key==='chosen')mat.emissive?.set('#856500');
      finishes.set(key,mat);
    }
    mesh.material=finishes.get(key);
    if(item.row)mark(item.row,item===selected);
  }
  scene.queueRender();
}
function choose(item,scroll=false){
  selected=item;
  if(!item)isolated=false;
  mark($('isolate'),isolated);
  $('isolate').disabled=$('focus').disabled=!item;
  $('detail').innerHTML=item?'<small>'+item.id+' · '+item.group+' · '+(item.pose==='fixed'?'Fixed':road?'Road':'Party')+'</small><h2></h2><p></p><p></p>':'<h2>Pick a piece</h2><p>Tap the steel or choose a row. Colors distinguish assemblies.</p>';
  if(item){
    $('detail').querySelector('h2').textContent=[item.title,item.location].filter(Boolean).join(' · ');
    const [length,height,width]=item.dims.map(v=>v.toFixed(2));
    const side=Math.abs(item.center[2])<.01?'Center':item.center[2]>0?'Driver':'Passenger';
    $('detail').querySelector('p').textContent=side+' · Model envelope in inches · '+length+' fore–aft × '+width+' across × '+height+' high';
    $('detail').lastChild.textContent=note[item.group];
    if(scroll) {
      if(!item.row?.isConnected){group='All';$('search').value='';list()}
      $('rows').scrollTop=item.row.offsetTop-$('rows').firstChild.offsetTop-$('rows').clientHeight/2;
    }
  }
  paint();
}
function list(){
  const q=$('search').value.toLowerCase().trim();
  const matches=active.filter(p=>[p.id,p.group,p.title,p.location,p.role].join(' ').toLowerCase().includes(q));
  const rows=matches.filter(p=>group==='All'||p.group===group);
  $('count').textContent=rows.length+' / '+active.length;
  $('groups').replaceChildren(...['All',...Object.keys(colors)].map(key=>{
    const b=document.createElement('button');mark(b,key===group);
    b.textContent=key+' '+(key==='All'?matches.length:matches.filter(p=>p.group===key).length);
    b.style.borderBottomColor=colors[key]||'#ddd';
    b.onclick=()=>{group=key;list()};return b;
  }));
  $('rows').replaceChildren(...rows.map(item=>{
    const b=document.createElement('button');
    b.className='row';mark(b,item===selected);
    const x=(item.center[0]+6.2)*8,w=Math.max(2,item.dims[0]*.0254*8);
    b.innerHTML='<span>'+item.id+'</span><span></span><svg aria-hidden="true" viewBox="0 0 100 14"><path d="M1 7H99" stroke="#756b7b"/><rect x="'+(x-w/2)+'" y="3" width="'+w+'" height="8" fill="'+colors[item.group]+'"/></svg>';
    b.children[1].textContent=item.title;
    if(item.location){const s=document.createElement('small');s.textContent=item.location;b.children[1].append(s)}
    b.onclick=()=>{choose(item);if(isolated)camera(-30,66,item);if(innerWidth<=840)viewer.scrollIntoView({block:'start'})};
    item.row=b;return b;
  }));
  $('rows').scrollTop=0;
}
function mode(){
  road=location.hash==='#road';
  mark($('party'),!road);mark($('road'),road);
  $('caption').textContent=road?'Road study · Six wings folded up, stays stowed, keepers in and guards removed. The 94″ center floor remains. Overall travel width is unverified.':'Party study · All six wings open with their stays deployed. The guards and rear gate surround a 142″ wide floor.';
  if(!shop)$('width').textContent=road?'94″ fixed':'142″';
  if(!scene)return;
  if(shop){
    active=items.filter(p=>shown(p.original.name,road,true));
    group='All';$('search').value='';choose(null);list();
  }else{
    scene.model.traverse(m=>{if(m.isMesh && !m.name.endsWith('_WOOL_BUS'))m.visible=shown(m.material.name,road,false)});
    scene.queueRender();
  }
}
function failed(){ $('status').hidden=false;$('status').textContent='Model unavailable. Reload or open the design notes.' }
$('party').onclick=()=>location.hash='party';
$('road').onclick=()=>location.hash='road';
window.addEventListener('hashchange',mode);
$('reset').onclick=()=>camera();
$('side').onclick=()=>camera(0,90);
$('top').onclick=()=>camera(0,1);
mode();
viewer.addEventListener('error',failed);
viewer.addEventListener('load',()=>{
  try{
    installFooters(viewer);
    scene=slot(viewer,'scene');
    scene.model.traverse(m=>{if(m.isMesh)m.visible=shown(m.material.name,road,shop)});
    if(shop){
      items=collect(scene.model);
      for(const item of items)register.set(item.mesh,item);
      $('bottom').onclick=()=>camera(0,179);
      $('focus').onclick=()=>camera(-30,66,selected);
      $('clear').onclick=()=>{choose(null);camera()};
      $('isolate').onclick=()=>{isolated=!isolated;choose(selected);camera(-30,66,isolated?selected:null)};
      $('search').oninput=list;
      let start;
      viewer.addEventListener('pointerdown',e=>start=[e.clientX,e.clientY]);
      viewer.addEventListener('pointerup',e=>{
        if(!start||Math.hypot(e.clientX-start[0],e.clientY-start[1])>5)return;
        const hit=scene.hitFromPoint(scene.getNDC(e.clientX,e.clientY),scene.model);
        const item=register.get(hit?.object);
        if(item)choose(item,true);
      });
    }else{
      for(const m of viewer.model.materials.filter(m=>m.isLoaded&&m.name.includes('_folded_')&&shown(m.name,true,false))){
        m.setAlphaMode('OPAQUE');
        m.pbrMetallicRoughness.setBaseColorFactor([...m.pbrMetallicRoughness.baseColorFactor.slice(0,3),1]);
      }
      earlFinish(viewer).show(true);
    }
    mode();camera();viewer.jumpCameraToGoal();
    viewer.classList.add('ready');$('status').hidden=true;
  }catch(err){console.error(err);failed()}
});
new ResizeObserver(()=>{if(scene) camera(-23,67,isolated?selected:null)}).observe(viewer);
viewer.src='/assets/models/baaabs-earl-iteration21-web.glb?v=rev21-shoulder-1&fe=02';
