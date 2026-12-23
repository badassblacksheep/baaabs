import {spec as finish, bodyColor, rimColor, photoMask} from '../../model/paint/coating.mjs?v=rev22-bows-1';
import {loadDonorPhoto} from '../donor-photo.mjs?v=rev22-bows-1';
import {loadPanelSkin, panelFragment, panelShader} from '../panel-skin.mjs?v=rev22-bows-1';

const canvas = document.querySelector('#home-sheep');
const poster = document.querySelector('#home-poster');
const rotateButton = document.querySelector('#rotation-toggle');
const skinButton = document.querySelector('#skin-toggle');
const shoeLink = document.querySelector('#show-shoes');
const inspection = document.querySelector('#shoe-inspection');
const flipButton = document.querySelector('#flip-shoes');
const exitButton = document.querySelector('#exit-shoes');
const eyeButton = document.querySelector('[data-eye-pause]');
const motion = matchMedia('(prefers-reduced-motion: reduce)');
const base = new URL(import.meta.url);
let rotate = !motion.matches, animateEyes = !motion.matches;
let angle = -.49, tilt = .24, zoom = 1, eyeTime = 0;
let lastTime = 0, lastDrag = -Infinity, frame = 0, visible = false;
let gl, program, uniforms, attributes, atlas, atlasReady = false, generation = 0;
let batches = [];
let showSkin = true, skinReady = false;
let flameMap, flameQuad, fireReady=false, showTime=0;
const pointers = new Map();

// Both cameras orbit the same buffers. Center the lower viewpoint on the roof line.
const overview = {target:[.35,5.5,0], vertical:.151, horizontal:.102};
const shoes = {target:[-.55,2.75,0], vertical:.32, horizontal:.154};
let projection = overview, previousView;
const defaultLabel = canvas.getAttribute('aria-label');
let panelViewRange;

const vertex = `
attribute vec3 pos, color;
attribute vec2 uv;
attribute float eye;
uniform vec2 viewport;
uniform vec3 target;
uniform vec2 framing;
uniform vec2 orbit;
uniform float zoom;
uniform mediump float age;
uniform vec3 outlet;
varying vec3 paint;
varying vec2 eyeUV;
varying float eyeSide;
varying float panelViewHeight;
void main(){
  vec3 p = pos * .001;
  float s = sin(orbit.x), c = cos(orbit.x);
  if(eye == 3.){
    float rise = smoothstep(0.,.32,age);
    float lift = smoothstep(.44,1.,age);
    float width = (.3+.9*rise+.65*lift);
    float height = .18+3.1*rise+.5*lift;
    p = outlet + vec3(c,0.,-s)*pos.x*width + vec3(.21,1.,0.)*(pos.y*height+lift*1.15);
  }
  p -= target;
  float horizontal = c*p.x - s*p.z;
  float depth = s*p.x + c*p.z;
  float vertical = cos(orbit.y)*p.y - sin(orbit.y)*depth;
  float forward = sin(orbit.y)*p.y + cos(orbit.y)*depth;
  float aspect = viewport.x / viewport.y;
  float scale = min(framing.x, aspect*framing.y)*zoom;
  float w = 1.-forward/60.;
  panelViewHeight = 2. * w / scale;
  gl_Position = vec4(horizontal*scale/aspect, vertical*scale, -forward/24., w);
  paint = color; eyeUV = eye == 5. ? uv * (65535. / 256. * .0254) : uv; eyeSide = eye;
}`;
const fragment = `
precision highp float;
${panelFragment}
varying vec3 paint;
varying vec2 eyeUV;
varying float eyeSide;
uniform sampler2D atlas, flameMap, busPhoto, shopPhoto, woolSign;
uniform vec2 orbit;
${photoMask}
vec3 glossyPaint(vec3 color, vec3 packedNormal) {
  vec3 n = normalize(packedNormal * 2. - 1.);
  vec3 eye = vec3(sin(orbit.x)*cos(orbit.y), sin(orbit.y), cos(orbit.x)*cos(orbit.y));
  vec3 sun = normalize(vec3(-.36,.85,.38));
  float facing = abs(dot(n,eye));
  float sky = .40 + .50*abs(dot(n,sun)) + .18*max(0.,n.y);
  float shine = pow(abs(dot(n,normalize(sun+eye))), 2./${finish.roughness}/${finish.roughness});
  return pow(color*sky + vec3(.035*pow(1.-facing,3.)+.42*shine), vec3(1./2.2));
}
uniform bool showSkin;
uniform mediump float age;
uniform float seed;
uniform float tile;
uniform bool textured;
void main(){
  vec3 rgb = paint;
  if(eyeSide > 11.5){
    vec2 signUV = (65535.*eyeUV - 32768.) / 4096.;
    float ink = texture2D(woolSign, signUV).a;
    if(ink < .35)discard;
    gl_FragColor = vec4(.96,.96,.96,1.);return;
  }
  if(eyeSide > 9.5){
    gl_FragColor = vec4(glossyPaint(eyeSide > 10.5 ? ${rimColor} : ${bodyColor}, paint),1.);return;
  }
  if(eyeSide > 8.5){
    vec3 ink = pow(texture2D(shopPhoto,eyeUV).rgb,vec3(2.2));
    gl_FragColor = vec4(pow(mix(ink,earlPhotoCoat(ink),earlYellow(ink)),vec3(1./2.2)),1.);return;
  }
  if(eyeSide > 7.5 && showSkin)discard;
  if(!showSkin && ((eyeSide > .5 && eyeSide < 2.5) || (eyeSide > 4.5 && eyeSide < 7.5)))discard;
  if(eyeSide > 5.5){gl_FragColor=vec4(paint,1.);return;}
  if(eyeSide > 4.5){
    gl_FragColor = vec4(steelColor(eyeUV,paint),1.);return;
  }
  if(eyeSide > 3.5 && eyeSide < 4.5){
    gl_FragColor = vec4(texture2D(busPhoto,eyeUV).rgb,1.);return;
  }
  if(eyeSide > 2.5 && eyeSide < 3.5){
    vec2 q=eyeUV;
    float h=q.y, phase=age*12.+seed;
    // Warp a real flame photograph. The neck stays pinned while the crown rolls and sheds wisps.
    q.x += h*(.023*sin(h*10.-phase)+.016*sin(h*21.-phase*1.4+q.x*4.));
    q.y += .016*h*sin(q.x*18.+h*5.+phase);
    vec3 photo=texture2D(flameMap,vec2(q.x,1.-q.y)).rgb;
    float hot=smoothstep(.20,.57,photo.g+.24*photo.b);
    float edge=smoothstep(0.,.11,q.x)*smoothstep(0.,.11,1.-q.x)*smoothstep(0.,.07,1.-q.y);
    float release=smoothstep(.42,.97,age);
    float base=smoothstep(-.025,.08,h-.42*release);
    float opacity=edge*hot*base*(1.-smoothstep(.58,1.,age))*smoothstep(0.,.045,age);
    vec3 radiance=mix(photo*vec3(1.5,.91,.60),vec3(1.,.97,.82),smoothstep(.50,.78,photo.b)*.93);
    float blue=(1.-smoothstep(.025,.17,h))*(1.-smoothstep(.01,.10,abs(q.x-.51)));
    radiance=mix(radiance,vec3(.36,.60,1.),blue*.9);
    gl_FragColor=vec4(radiance,opacity);return;
  }
  if(eyeSide > .5 && eyeSide < 2.5){
    if(textured){
      float index = mod(tile + (eyeSide > 1.5 ? 8. : 0.),192.);
      vec2 cell = vec2(mod(index,16.),floor(index/16.));
      rgb = texture2D(atlas,(cell+(eyeUV*31.+.5)/32.)/vec2(16.,12.)).rgb;
    }else{
      vec2 p = eyeUV*2.-1.;
      float pupil = smoothstep(.2,.3,length(p/vec2(1.55,.65)));
      rgb = mix(vec3(.02,.008,.004),vec3(.95,.32,.035),pupil);
    }
  }
  gl_FragColor = vec4(rgb,1.);
}`;

function initProgram(){
  const p = gl.createProgram();
  for(const [type, source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,panelShader(gl,fragment)]]){
    const shader = gl.createShader(type);
    gl.shaderSource(shader,source); gl.compileShader(shader);
    if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));
    gl.attachShader(p,shader); gl.deleteShader(shader);
  }
  gl.linkProgram(p);
  if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));
  gl.useProgram(p);
  return p;
}
function schedule(){
  if(!frame && skinReady && visible && !document.hidden && batches.length) frame=requestAnimationFrame(draw);
}
function draw(now){
  frame=0;
  const dt=lastTime ? Math.min(.1,(now-lastTime)/1000) : 0;
  lastTime=now;
  if(rotate && !pointers.size && now-lastDrag>1200) angle+=dt*14*Math.PI/180;
  if(previousView){
    const label=Math.cos(angle)>0?'Passenger side':'Driver side';
    if(flipButton.textContent!==label)flipButton.textContent=label;
  }
  if(rotate && !motion.matches)showTime=(showTime+dt)%6.8;
  if(animateEyes)eyeTime=(eyeTime+dt)%16;
  const ratio=Math.min(devicePixelRatio,1.75);
  const w=Math.max(1,Math.round(canvas.clientWidth*ratio)), h=Math.max(1,Math.round(canvas.clientHeight*ratio));
  if(canvas.width!==w || canvas.height!==h){canvas.width=w;canvas.height=h;}
  gl.viewport(0,0,w,h);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  gl.uniform3fv(uniforms.target,projection.target);
  gl.uniform2f(uniforms.framing,projection.vertical,projection.horizontal);
  gl.uniform2f(uniforms.viewport,w,h);gl.uniform2f(uniforms.orbit,angle,tilt);
  gl.uniform1f(uniforms.zoom,zoom);gl.uniform1f(uniforms.tile,Math.floor(eyeTime*12));
  gl.uniform1i(uniforms.textured,atlasReady);
  gl.uniform1i(uniforms.showSkin,showSkin);
  for(const b of batches){
    gl.bindBuffer(gl.ARRAY_BUFFER,b.vertices);
    gl.vertexAttribPointer(attributes.pos,3,gl.SHORT,false,14,0);
    gl.vertexAttribPointer(attributes.color,3,gl.UNSIGNED_BYTE,true,14,6);
    gl.vertexAttribPointer(attributes.uv,2,gl.UNSIGNED_SHORT,true,14,10);
    gl.vertexAttribPointer(attributes.eye,1,gl.UNSIGNED_BYTE,false,14,9);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,b.indices);
    gl.drawElements(gl.TRIANGLES,b.count,gl.UNSIGNED_SHORT,0);
  }
  if(showSkin && fireReady && !motion.matches)drawFire();
  poster.hidden=true;
  if(rotate || (showSkin && animateEyes && atlasReady))schedule();
}
function drawFire(){
  // Back-to-front order for the translucent plumes. Opaque vehicle depth still occludes them.
  const sides=Math.cos(angle)>0?[-1,1]:[1,-1];
  gl.enable(gl.BLEND);gl.blendFuncSeparate(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA,gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
  gl.depthMask(false);gl.bindBuffer(gl.ARRAY_BUFFER,flameQuad);
  gl.vertexAttribPointer(attributes.pos,2,gl.FLOAT,false,16,0);
  gl.vertexAttribPointer(attributes.uv,2,gl.FLOAT,false,16,8);
  for(const name of ['color','eye'])gl.disableVertexAttribArray(attributes[name]);
  gl.vertexAttrib1f(attributes.eye,3);
  for(const side of sides){
    const age=(showTime-(side<0?.78:1.03))/1.55;
    if(age<0 || age>=1)continue;
    gl.uniform1f(uniforms.age,age);gl.uniform1f(uniforms.seed,side*2.4);
    gl.uniform3f(uniforms.outlet,7.27,8.34,side*1.25);
    gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
  }
  for(const name of ['color','eye'])gl.enableVertexAttribArray(attributes[name]);
  gl.depthMask(true);gl.disable(gl.BLEND);
}
function loadFire(version){
  const image=new Image();
  image.onload=()=>{
    if(version!==generation)return;
    gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,flameMap);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB,gl.RGB,gl.UNSIGNED_BYTE,image);
    gl.activeTexture(gl.TEXTURE0);fireReady=true;schedule();
  };
  image.src=new URL('flame.jpg',base);
}
async function loadMesh(name,version){
  const response=await fetch(new URL(name + base.search,base));
  if(!response.ok)throw Error(name+' returned '+response.status);
  const data=await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  if(version!==generation)return;
  const view=new DataView(data);
  function buffer(target,offset,size){
    const b=gl.createBuffer();gl.bindBuffer(target,b);gl.bufferData(target,new Uint8Array(data,offset,size),gl.STATIC_DRAW);
    return b;
  }
  for(let offset=0;offset<data.byteLength;){
    const vertices=view.getUint32(offset,true), count=view.getUint32(offset+4,true);
    offset+=8;
    const v=buffer(gl.ARRAY_BUFFER,offset,vertices*14);offset+=vertices*14;
    const i=buffer(gl.ELEMENT_ARRAY_BUFFER,offset,count*2);offset+=count*2;
    batches.push({vertices:v,indices:i,count});
  }
  schedule();
}
function loadAtlas(version){
  const image=new Image();
  image.onload=()=>{
    if(version!==generation)return;
    gl.bindTexture(gl.TEXTURE_2D,atlas);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB,gl.RGB,gl.UNSIGNED_BYTE,image);
    atlasReady=true;schedule();
  };
  image.src=new URL('ovine.jpg',base);
}
function buttons(){
  rotateButton.textContent=rotate?'Pause rotation':'Resume rotation';
  eyeButton.textContent=animateEyes?'Pause eyes':'Play eyes';
  eyeButton.setAttribute('aria-pressed',String(!animateEyes));
}
async function start(){
  const version=++generation;
  skinReady=false;
  try{
    gl=canvas.getContext('webgl',{alpha:true,antialias:true});
    if(!gl)throw Error('WebGL unavailable');
    program=initProgram();gl.enable(gl.DEPTH_TEST);
    uniforms=Object.fromEntries(['viewport','target','framing','orbit','zoom','tile','textured','age','seed','outlet','flameMap','busPhoto','showSkin'].map(k=>[k,gl.getUniformLocation(program,k)]));
    attributes=Object.fromEntries(['pos','color','uv','eye'].map(k=>[k,gl.getAttribLocation(program,k)]));
    for(const id of Object.values(attributes))gl.enableVertexAttribArray(id);
    atlas=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,atlas);
    for(const param of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,param,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB,1,1,0,gl.RGB,gl.UNSIGNED_BYTE,new Uint8Array([0,0,0]));
    flameQuad=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,flameQuad);
    gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,0,0,0, 1,0,1,0, -1,1,0,1, 1,1,1,1]),gl.STATIC_DRAW);
    flameMap=gl.createTexture();gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,flameMap);
    for(const param of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,param,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB,1,1,0,gl.RGB,gl.UNSIGNED_BYTE,new Uint8Array([0,0,0]));
    gl.uniform1i(uniforms.flameMap,1);gl.activeTexture(gl.TEXTURE0);
    const current = () => version === generation;
    for (const [sampler, unit, name] of [['busPhoto',2,'earl-photo.jpg'], ['shopPhoto',4,'earl-shop.jpg']]) {
      loadDonorPhoto(gl,program,sampler,unit,new URL(name + base.search,base),current).then(schedule).catch(console.warn);
    }
    const signURL = new URL('../../model/paint/wool-bus.svg', base);
    const [range] = await Promise.all([loadPanelSkin(gl,program,current),loadMesh('shell.mesh',version),
      loadDonorPhoto(gl,program,'woolSign',5,signURL,current,true)]);
    if(version!==generation)return;
    panelViewRange=range;skinReady=true;schedule();
    buttons();rotateButton.hidden=false;eyeButton.disabled=false;
    loadAtlas(version);loadFire(version);
    loadMesh('details.mesh',version).then(()=>{
      if(!current())return;
      skinButton.hidden=false;
      shoeLink.href='#shoes';
      syncInspection();
    }).catch(console.warn);
  }catch(err){console.warn('Homepage model:',err);document.querySelector('#model-hint').textContent='3D preview unavailable';}
}
function faceShoes(side){
  angle=side;
  tilt=0;
  zoom=1;
  schedule();
}
function syncInspection(){
  if(skinButton.hidden)return;
  const active=location.hash==='#shoes';
  if(active===!!previousView)return;
  document.querySelector('#model').classList.toggle('inspecting',active);
  inspection.hidden=!active;
  if(active){
    previousView={angle,tilt,zoom,rotate,showSkin};
    projection=shoes;
    rotate=showSkin=false;
    canvas.setAttribute('aria-label','Proposed roof shoes in teal. Drag to orbit or use the arrow keys. Use plus and minus to zoom.');
    faceShoes(0);
    exitButton.focus({preventScroll:true});
  }else{
    ({angle,tilt,zoom,rotate,showSkin}=previousView);
    previousView=undefined;
    projection=overview;
    canvas.setAttribute('aria-label',defaultLabel);
    buttons();
    schedule();
  }
}
flipButton.onclick=()=>faceShoes(Math.cos(angle)>0?Math.PI:0);
exitButton.onclick=()=>{
  history.replaceState(history.state,'',location.pathname+location.search);
  syncInspection();
  (shoeLink.getClientRects().length?shoeLink:canvas).focus({preventScroll:true});
};
window.addEventListener('hashchange',syncInspection);
window.addEventListener('keydown',event=>{
  if(previousView && event.key==='Escape')exitButton.click();
});
skinButton.onclick=()=>{
  showSkin=!showSkin;
  skinButton.textContent=showSkin?'Show road configuration':'Show sheep panels';
  schedule();
};
rotateButton.onclick=()=>{rotate=!rotate;buttons();schedule();};
eyeButton.onclick=()=>{animateEyes=!animateEyes;buttons();schedule();};
motion.addEventListener('change',()=>{
  animateEyes=!motion.matches;
  if(previousView)previousView.rotate=animateEyes;
  else rotate=animateEyes;
  buttons();schedule();
});
function setTilt(v){tilt=Math.max(-1.38,Math.min(1.38,v));}
function setZoom(v){
  if (!panelViewRange || !canvas.clientHeight) return;
  const scale=Math.min(projection.vertical, canvas.clientWidth/canvas.clientHeight*projection.horizontal);
  const closeZoom=2/(scale*panelViewRange.fullPerforations);
  zoom=Math.max(.55,Math.min(closeZoom,v));
}
function spread(){const [a,b]=pointers.values();return Math.max(1,Math.hypot(a.x-b.x,a.y-b.y));}
canvas.addEventListener('pointerdown',e=>{
  if(e.button!==0 || pointers.size>=2)return;
  pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener('pointermove',e=>{
  const old=pointers.get(e.pointerId);if(!old)return;
  const gap=pointers.size===2?spread():0;
  pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
  if(gap)setZoom(zoom*spread()/gap);
  else{angle-=(e.clientX-old.x)*.008;setTilt(tilt+(e.clientY-old.y)*.008);}
  lastDrag=performance.now();schedule();
});
for(const event of ['pointerup','pointercancel','lostpointercapture']){
  canvas.addEventListener(event,e=>{if(pointers.delete(e.pointerId)){lastDrag=performance.now();schedule();}});
}
canvas.addEventListener('wheel',e=>{e.preventDefault();setZoom(zoom*Math.exp(-e.deltaY*.001));schedule();},{passive:false});
canvas.addEventListener('keydown',e=>{
  switch(e.key){
    case 'ArrowLeft':angle-=.12;break;case 'ArrowRight':angle+=.12;break;
    case 'ArrowUp':setTilt(tilt+.1);break;case 'ArrowDown':setTilt(tilt-.1);break;
    case '+':case '=':setZoom(zoom*1.1);break;case '-':setZoom(zoom/1.1);break;default:return;
  }
  e.preventDefault();lastDrag=performance.now();schedule();
});
new ResizeObserver(schedule).observe(canvas);
let started = false;
function resumeVisiblePreview(){
  lastTime=0;
  if (!visible || document.hidden) {
    cancelAnimationFrame(frame); frame=0;
    return;
  }
  if (!started) { started=true; start(); }
  else schedule();
}
new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;resumeVisiblePreview();}).observe(canvas);
document.addEventListener('visibilitychange',resumeVisiblePreview);
canvas.addEventListener('webglcontextlost',e=>{
  e.preventDefault();generation++;batches=[];skinReady=atlasReady=fireReady=false;poster.hidden=false;skinButton.hidden=true;
  rotateButton.hidden=true;eyeButton.disabled=true;cancelAnimationFrame(frame);frame=0;
});
canvas.addEventListener('webglcontextrestored',()=>{started=false;resumeVisiblePreview();});
