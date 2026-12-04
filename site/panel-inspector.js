/* Coordinates and edge comparisons use the same numbered register as the workbook. */
(()=>{
 const q=s=>document.querySelector(s),viewer=q('#model'),NS='http://www.w3.org/2000/svg';
 const state={reference:'',edgeA:0,edgeB:0,lastId:null,neighbors:new Set(),markers:[],frame:0};
 const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),length=v=>Math.hypot(...v),degrees=r=>r*180/Math.PI;
 const ref=()=>panelById.get(state.reference),enabled=()=>(typeof selectedItem==="undefined"||!selectedItem)&&q('#inspect-vertices').checked;
 const angleTotal=q('#angle-total');
 // Nearby boundaries include imperfect seams; audited crossings remain available for repair.
 const neighborTolerance=.0254,neighborCache=new Map();
 const auditNeighbors=DATA.revision==='v24'?[...window.PANEL_ALIGNMENT_AUDIT.corrected,...window.PANEL_ALIGNMENT_AUDIT.reviewPairs]:[];
 function pointSegmentDistance(p,a,b){
  const v=sub(b,a),w=sub(p,a),vv=dot(v,v),t=vv?Math.max(0,Math.min(1,dot(w,v)/vv)):0;
  return length(w.map((x,i)=>x-t*v[i]));
 }
 function segmentDistance(p,q,r,s){
  const u=sub(q,p),v=sub(s,r),w=sub(p,r),a=dot(u,u),b=dot(u,v),c=dot(v,v),d=dot(u,w),e=dot(v,w),den=a*c-b*b;
  let distance=Math.min(pointSegmentDistance(p,r,s),pointSegmentDistance(q,r,s),pointSegmentDistance(r,p,q),pointSegmentDistance(s,p,q));
  if(den>1e-12*a*c){const t=(b*e-c*d)/den,k=(a*e-b*d)/den;if(t>=0&&t<=1&&k>=0&&k<=1)distance=Math.min(distance,length(w.map((x,i)=>x+t*u[i]-k*v[i])))}
  return distance;
 }
 function neighbors(p){
  if(!neighborCache.has(p.id))neighborCache.set(p.id,DATA.panels.filter(other=>other.id!==p.id&&(
   auditNeighbors.some(pair=>(pair.a===p.id&&pair.b===other.id)||(pair.b===p.id&&pair.a===other.id))||
   p.vertices_m.some((a,i)=>other.vertices_m.some((b,j)=>segmentDistance(a,p.vertices_m[nextVertex(p,i)],b,other.vertices_m[nextVertex(other,j)])<=neighborTolerance))
  )));
  return neighborCache.get(p.id);
 }
 function comparisonOptions(){
  const nearby=neighbors(selected);state.neighbors=new Set(nearby.map(p=>p.id));choose.replaceChildren();
  const none=text('option',nearby.length?'None':'No neighboring panels');none.value='';choose.append(none);
  for(const p of nearby){const o=text('option',`${p.id} · ${p.name}`);o.value=p.id;choose.append(o)}
  choose.disabled=!nearby.length;
 }

 const nextVertex=(p,i)=>(i+1)%p.vertices_m.length;
 const edge=(p,i)=>sub(p.vertices_m[nextVertex(p,i)],p.vertices_m[i]);
 const angle=(a,b)=>length(a)<1e-10||length(b)<1e-10?null:degrees(Math.acos(Math.min(1,Math.max(0,Math.abs(dot(a,b)/(length(a)*length(b)))))));
 const num=n=>n.toFixed(2),inches=n=>num(n/.0254),edgeName=(p,i)=>`${i+1}–${nextVertex(p,i)+1}`;
 const edgeInches=(p,meters)=>p.outline_shape==='square'?(meters/.0254).toFixed(3):inches(meters);
 const text=(tag,value)=>{const el=document.createElement(tag);el.textContent=value;return el};
 const svgEl=(tag,attrs)=>{const el=document.createElementNS(NS,tag);for(const [k,v]of Object.entries(attrs))el.setAttribute(k,v);return el};
 function interiorAngle(points,i){
  const corner=points[i];
  const previous=sub(points[(i+points.length-1)%points.length],corner);
  const next=sub(points[(i+1)%points.length],corner);
  if(!length(previous)||!length(next))return null;
  const cross=previous[0]*next[1]-previous[1]*next[0];
  return degrees(Math.atan2(Math.abs(cross),dot(previous,next)));
 }
 const unit=v=>v.map(x=>x/length(v));
 const offset=(point,direction,distance)=>point.map((x,i)=>x+direction[i]*distance);
 const cross2=(a,b)=>a[0]*b[1]-a[1]*b[0];
 function boxAt([x,y],halfWidth,halfHeight){
  return {left:x-halfWidth,right:x+halfWidth,top:y-halfHeight,bottom:y+halfHeight};
 }
 const overlaps=(a,b)=>a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top;
 function drawMeasurements(svg,p,points,holes,width,height,color,prefix){
  const winding=Math.sign(points.reduce((area,v,i)=>area+cross2(v,points[(i+1)%points.length]),0));
  const edges=points.map((v,i)=>{
   const [dx,dy]=unit(sub(points[(i+1)%points.length],v));
   return {v,inward:[-dy*winding,dx*winding]};
  });
  const occupied=holes.map(loop=>({
   left:Math.min(...loop.map(v=>v[0])),right:Math.max(...loop.map(v=>v[0])),
   top:Math.min(...loop.map(v=>v[1])),bottom:Math.max(...loop.map(v=>v[1]))
  }));
  const corners=points.map((v,i)=>{
   const prev=sub(points[(i+points.length-1)%points.length],v),next=sub(points[(i+1)%points.length],v);
   const a=unit(prev),b=unit(next),bisector=unit(a.map((x,j)=>x+b[j]));
   const shortest=Math.min(length(prev),length(next));
   const radius=Math.min(17,.24*shortest);
   const start=offset(v,a,radius),end=offset(v,b,radius);
   const right=p.outline_shape==='rectangle'||p.outline_shape==='square';
   const mark=right ? `M${start} L${offset(start,b,radius)} L${end}` :
    `M${start} A${radius},${radius} 0 0 ${cross2(a,b)>0?1:0} ${end}`;
   const arc=svgEl('path',{d:mark,
    fill:'none',stroke:color,'stroke-width':1.5});
   const angle=interiorAngle(p.flat_vertices_m,i),value=num(angle)+'°';
   const fontSize=width<420?14:16;
   return {i,v,bisector,shortest,radius:right?radius*Math.SQRT2:radius,arc,angle,value,fontSize,halfWidth:value.length*fontSize*.31+1};
  });
  // The signed distance to each edge includes the full horizontal text box.
  function fits(center,w,h,inside){
   const rect=boxAt(center,w,h);
   if(rect.left<2||rect.right>width-2||rect.top<2||rect.bottom>height-2||occupied.some(b=>overlaps(rect,b)))return false;
   const clearances=edges.map(({v,inward})=>{
    const padding=Math.abs(inward[0])*w+Math.abs(inward[1])*h;
    return dot(sub(center,v),inward)+(inside?-padding:padding);
   });
   return inside?clearances.every(d=>d>=2):clearances.some(d=>d<=-1);
  }
  function reserve(center,w,h){
   occupied.push(boxAt(center,w+2,h+2));
   return center;
  }
  function outside(c,w,h){
   const outward=Math.atan2(-c.bisector[1],-c.bisector[0]);
   for(const gap of [5,12,22,36,55,82]){
    for(const turn of [0,1,-1,2,-2,3,-3,4]){
     const theta=outward+turn*Math.PI/4,dir=[Math.cos(theta),Math.sin(theta)];
     const extent=Math.min(w/Math.abs(dir[0]),h/Math.abs(dir[1]));
     const candidate=offset(c.v,dir,gap+extent);
     const center=[Math.max(w+2,Math.min(width-w-2,candidate[0])),Math.max(h+2,Math.min(height-h-2,candidate[1]))];
     if(fits(center,w,h,false))return reserve(center,w,h);
    }
   }
   // A dense cluster can occupy all eight directions. Use the nearest free margin.
   let best=null,distance=Infinity;
   for(let y=h+2;y<=height-h-2;y+=6)for(let x=w+2;x<=width-w-2;x+=6){
    const d=length(sub([x,y],c.v));
    if(d<distance&&fits([x,y],w,h,false)){best=[x,y];distance=d}
   }
   return best?reserve(best,w,h):null;
  }
  const angles=prefix==='A'?corners:[];
  for(const c of angles){
   const h=c.fontSize/2+2, tangent=[-c.bisector[1],c.bisector[0]];
   const limit=Math.min(105,.8*c.shortest);
   inner: for(let d=c.radius+8;d<=limit;d+=3){
    const middle=offset(c.v,c.bisector,d);
    for(const shift of [0,5,-5,10,-10,16,-16]){
     const center=offset(middle,tangent,shift);
     if(fits(center,c.halfWidth,h,true)){c.center=reserve(center,c.halfWidth,h);break inner}
    }
   }
  }
  for(const c of angles.filter(c=>!c.center)){
   c.outside=true;
   c.center=outside(c,c.halfWidth,17)??c.v;
  }

  for(const c of corners){
   if(prefix!=='A'){
    const at=outside(c,10,7);
    if(at){
     const id=svgEl('text',{x:at[0],y:at[1],'text-anchor':'middle','dominant-baseline':'central',fill:color,'font-size':12});
     id.textContent=prefix+(c.i+1);svg.append(id);
    }
    continue;
   }
   const [x,y]=c.center,group=svgEl('g',{'data-corner':c.i+1,'data-placement':c.outside?'outside':'inside'});
   group.append(c.arc);
   if(c.outside){
    const dir=unit(sub(c.v,c.center));
    const extent=Math.min(c.halfWidth/Math.abs(dir[0]),17/Math.abs(dir[1]));
    const end=offset(c.center,dir,extent);
    group.append(svgEl('line',{x1:c.v[0],y1:c.v[1],x2:end[0],y2:end[1],stroke:color,'stroke-width':1.25}));
   }
   const idCenter=c.outside?[x,y-10]:outside(c,9,7);
   if(idCenter){
    const id=svgEl('text',{x:idCenter[0],y:idCenter[1],'dominant-baseline':'central','text-anchor':'middle',fill:color,'font-size':12});
    id.textContent='A'+(c.i+1);group.append(id);
   }
   const value=svgEl('text',{x,y:c.outside?y+7:y,'dominant-baseline':'central','text-anchor':'middle',fill:'#f5f1e8','font-size':c.fontSize});
   value.textContent=c.value;group.append(value);svg.append(group);
  }
  const dimensions=edges.map(({v,inward},i)=>{
   const next=points[(i+1)%points.length],mid=v.map((x,k)=>(x+next[k])/2);
   const label=edgeInches(p,length(edge(p,i)))+'″',half=label.length*4.2+2;
   const at=outside({v:mid,bisector:inward},half,8);
   if(at){
    const [x,y]=at,dir=unit(sub(mid,at));
    const end=offset(at,dir,Math.min(half/Math.abs(dir[0]),8/Math.abs(dir[1])));
    const group=svgEl('g',{'data-edge':i+1});
    group.append(svgEl('line',{x1:mid[0],y1:mid[1],x2:end[0],y2:end[1],stroke:'#83cdbf','stroke-width':1}));
    const value=svgEl('text',{x,y,'text-anchor':'middle','dominant-baseline':'central',fill:'#b7eadf','font-size':13});
    value.textContent=label;group.append(value);svg.append(group);
   }
   return prefix+(i+1)+'–'+prefix+(nextVertex(p,i)+1)+' '+label;
  });
  if(prefix!=='A'){
   svg.setAttribute('aria-label',p.id+' as installed. Edge lengths: '+dimensions.join(', '));
   return;
  }
  angleTotal.hidden=false;
  angleTotal.textContent='Interior angles · '+num(corners.reduce((sum,c)=>sum+c.angle,0))+'° total';
  svg.setAttribute('aria-label',p.id+' interior angles. '+corners.map(c=>'A'+(c.i+1)+' '+c.value).join(', ')+'. Edge lengths: '+dimensions.join(', '));
 }
 function normal(p){if(window.workshopNormals)return window.workshopNormals.normal(p);const n=[...p.normal];if((p.side==='Passenger'&&n[1]<0)||(p.side==='Driver'&&n[1]>0))for(let i=0;i<3;i++)n[i]*=-1;return n}
 function modelPoint(p){return `${p[0]}m ${p[2]}m ${-p[1]}m`}
 function options(node,p,index){node.replaceChildren();node.disabled=!p;if(!p)return;for(let i=0;i<p.vertices_m.length;i++){const o=text('option',edgeName(p,i));o.value=String(i);node.append(o)}node.value=String(index)}
 // Change the drawing basis only. A face-on orthonormal view preserves sheet dimensions.
 function installedView(p){
  const n=unit(normal(p)),cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const rise=Math.hypot(n[0],n[1]),level=rise<1e-7;
  const right=unit(cross(level?[-1,0,0]:[0,0,1],n)),up=cross(n,right);
  const project=v=>[dot(v,right),dot(v,up)];
  return {project,level,vertical:[right[2],up[2],n[2]]};
 }
 function showUp(view){
  // Oblique inset of the local sheet plane. Positive depth comes toward the viewer.
  const project=([x,y,z])=>[56+.8*x+.6*z,49+.18*x-.954*y-.24*z];
  const base=project([0,0,0]),tip=project(view.vertical.map(v=>v*35));
  q('#up-plane').setAttribute('points',[[-27,-17,0],[27,-17,0],[27,17,0],[-27,17,0]].map(project).join(' '));
  q('#up-arrow').setAttribute('d','M'+base+' L'+tip);
  const depth=view.vertical[2],angle=degrees(Math.asin(Math.min(1,Math.abs(depth))));
  q('#up-caption').textContent=view.level?'Level sheet · front at top':
   angle<.05?'In the sheet plane':angle.toFixed(1)+'° out of plane · '+(depth>0?'toward you':'away from you');
 }
 function renderFlat(svg,p,index,prefix,color){
  svg.replaceChildren();if(!p)return;
  const installed=angleTotal&&DATA.revision!=='v24',view=installed?installedView(p):null;
  const pts=installed?p.vertices_m.map(view.project):p.flat_vertices_m;
  const holes=installed?p.holes_m.map(loop=>loop.map(view.project)):
   (p.flat_holes_m??p.holes_m.map(loop=>loop.map(v=>{const d=sub(v,p.origin_m);return[dot(d,p.u_axis),dot(d,p.v_axis)]})));
  const xs=pts.map(v=>v[0]),ys=pts.map(v=>v[1]),lo=[Math.min(...xs),Math.min(...ys)],hi=[Math.max(...xs),Math.max(...ys)];
  const viewport=installed?svg.getBoundingClientRect?.():null;
  const width=viewport?.width||600,height=viewport?.height||330;
  if(installed)svg.setAttribute('viewBox',`0 0 ${width} ${height}`);
  const marginX=installed?Math.min(126,width*.34):100;
  const scale=Math.min((width-marginX)/Math.max(hi[0]-lo[0],.001),(height-90)/Math.max(hi[1]-lo[1],.001));
  const map=v=>[width/2+(v[0]-(lo[0]+hi[0])/2)*scale,height/2-(v[1]-(lo[1]+hi[1])/2)*scale];
  if(installed&&prefix==='A')showUp(view);
  const d=[pts,...holes].map(loop=>loop.map((v,i)=>(i?'L':'M')+map(v).join(',')).join(' ')+'Z').join(' ');
  svg.append(svgEl('path',{d,fill:'#35243e','fill-rule':'evenodd',stroke:color,'stroke-width':2}));
  for(const {segments} of p.mesh_crossings||[]){
   const point=uv=>map(installed?view.project(p.origin_m.map((v,i)=>v+p.u_axis[i]*uv[0]+p.v_axis[i]*uv[1])):uv);
   const d=segments.map(([a,b])=>'M'+point(a).join(',')+'L'+point(b).join(',')).join(' ');
   svg.append(svgEl('path',{d,fill:'none',stroke:'#42f4ee','stroke-width':3}));
  }
  const a=map(pts[index]),b=map(pts[nextVertex(p,index)]);svg.append(svgEl('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:color,'stroke-width':installed?4:7}));
  if(installed){drawMeasurements(svg,p,pts.map(map),holes.map(loop=>loop.map(map)),width,height,color,prefix);return}
  pts.forEach((v,i)=>{const xy=map(v),label=svgEl('text',{x:xy[0]+8,y:xy[1]-8,fill:color,'font-size':20});label.textContent=prefix+(i+1);svg.append(label)});
 }
 function readings(){
  const p=selected,b=ref(),a=edge(p,state.edgeA),box=q('#edge-comparison');box.replaceChildren();
  box.append(text('div',`A · ${p.id} · edge ${edgeName(p,state.edgeA)} · ${edgeInches(p,length(a))} in`));
  if(b){const v=edge(b,state.edgeB),full=angle(a,v),side=angle([a[0],a[2]],[v[0],v[2]]);
   box.append(text('div',`B · ${b.id} · edge ${edgeName(b,state.edgeB)} · ${edgeInches(b,length(v))} in`));
   box.append(text('strong',`3D angle: ${full===null?'undefined':num(full)+'°'} · Side-view angle: ${side===null?'undefined':num(side)+'°'}`));
   box.append(text('div','0° means parallel. Side view uses X/Z only; 3D also includes depth. Edge direction is ignored.'));
  }else box.append(text('div','Choose a comparison panel to measure the angle between two edges.'));
  const coords=q('#vertex-coordinates');coords.replaceChildren();for(const [item,prefix]of [[p,'A'],[b,'B']])if(item)item.vertices_m.forEach((v,i)=>{const tr=document.createElement('tr');for(const val of [prefix+(i+1),...v.map(inches)])tr.append(text('td',val));coords.append(tr)});
  renderFlat(q('#shape'),p,state.edgeA,'A','#ffbc64');renderFlat(q('#comparison-shape'),b,state.edgeB,'B','#67dcf4');
 }
 function overlays(){
  const overlay=q('#edge-overlay');overlay.replaceChildren();if(!enabled())return;
  const box=viewer.getBoundingClientRect();overlay.setAttribute('viewBox',`0 0 ${box.width} ${box.height}`);
  for(const [p,prefix,index,color]of [[selected,'A',state.edgeA,'#ffbc64'],[ref(),'B',state.edgeB,'#67dcf4']]){
   if(!p)continue;const points=p.vertices_m.map((_,i)=>viewer.queryHotspot?.(`hotspot-inspect-${prefix}-${i}`)?.canvasPosition);
   for(let i=0;i<points.length;i++){const a=points[i],b=points[nextVertex(p,i)];if(!a||!b||Math.abs(a.z)>1||Math.abs(b.z)>1)continue;
    overlay.append(svgEl('line',{x1:a.x,y1:a.y,x2:b.x,y2:b.y,stroke:color,'stroke-width':i===index?5:1.5,opacity:i===index?1:.65}));
   }
  }
 }
 function scheduleOverlay(){cancelAnimationFrame(state.frame);state.frame=requestAnimationFrame(()=>{state.frame=0;overlays()})}
 function markers(){
  window.workshopNormals?.select(selectedItem ? null : selected, selectedItem ? null : ref());
  for(const m of state.markers)m.remove();state.markers=[];
  if(enabled())for(const [p,prefix,index]of [[selected,'A',state.edgeA],[ref(),'B',state.edgeB]]){
   if(!p)continue;const n=normal(p);
   p.vertices_m.forEach((v,i)=>{const el=text('button',prefix+(i+1));el.className='vertex-marker'+(prefix==='B'?' reference':'')+(i===index?' active':'');el.slot=`hotspot-inspect-${prefix}-${i}`;el.dataset.position=modelPoint(v);el.dataset.normal=modelPoint(n);el.dataset.inspector='true';el.setAttribute('aria-label',`${p.id} vertex ${i+1}, select outgoing edge`);
    el.addEventListener('pointerenter',stopPicking);
    for(const t of ['pointerdown','pointerup','pointermove'])el.addEventListener(t,e=>e.stopPropagation());
    el.addEventListener('click',e=>{e.stopPropagation();if(prefix==='A')state.edgeA=i;else state.edgeB=i;refresh()});viewer.append(el);state.markers.push(el);
   });
  }
  scheduleOverlay();
 }
 function orientation(){const o=viewer.getCameraOrbit?.();if(!o)return;q('#camera-orientation').textContent=`Camera rotation ${num(degrees(o.theta))}° · elevation ${num(90-degrees(o.phi))}°`}
 function fit(theta,phi){
  const pts=[...selected.vertices_m,...(ref()?.vertices_m||[])],lo=[0,1,2].map(i=>Math.min(...pts.map(p=>p[i]))),hi=[0,1,2].map(i=>Math.max(...pts.map(p=>p[i]))),center=lo.map((x,i)=>(x+hi[i])/2);
  viewer.cameraTarget=modelPoint(center);viewer.cameraOrbit=`${theta}deg ${phi}deg ${Math.max(2.5,length(sub(hi,lo))*2)}m`;scheduleOverlay();
 }
 function rotate(theta,phi){const o=viewer.getCameraOrbit?.();if(!o)return;viewer.cameraOrbit=`${degrees(o.theta)+theta}deg ${Math.max(5,Math.min(175,degrees(o.phi)+phi))}deg ${o.radius}m`}
 function refresh(){
  if(typeof selectedItem!=="undefined"&&selectedItem){markers();paintHighlights();return}
  if(state.lastId!==selected.id){state.edgeA=0;state.lastId=selected.id;comparisonOptions()}
  if(!state.neighbors.has(state.reference)){state.reference='';state.edgeB=0}q('#compare-panel').value=state.reference;
  options(q('#edge-a'),selected,state.edgeA);options(q('#edge-b'),ref(),state.edgeB);readings();markers();paintHighlights();orientation();
 }
 window.inspectionPanelColors=()=>enabled()?new Map([[selected.id,[1,.58,.16,1]],...(ref()?[[ref().id,[.12,.78,.95,1]]]:[])]):new Map();
 window.refreshPanelInspector=refresh;
 const choose=q('#compare-panel');
 choose.addEventListener('change',()=>{state.reference=choose.value;state.edgeB=0;refresh()});q('#inspect-vertices').addEventListener('change',refresh);
 for(const [id,key]of [['#edge-a','edgeA'],['#edge-b','edgeB']])q(id).addEventListener('change',e=>{state[key]=Number(e.target.value);refresh()});
 q('#view-face').addEventListener('click',()=>{const n=normal(selected);fit(degrees(Math.atan2(n[0],-n[1])),degrees(Math.acos(Math.max(-1,Math.min(1,n[2])))))});
 q('#view-passenger').addEventListener('click',()=>fit(180,90));q('#view-driver').addEventListener('click',()=>fit(0,90));q('#view-top').addEventListener('click',()=>fit(0,5));
 for(const [id,t,p]of [['#rotate-left',-15,0],['#rotate-right',15,0],['#rotate-up',0,-15],['#rotate-down',0,15]])q(id).addEventListener('click',()=>rotate(t,p));
 q('#entrance-example').addEventListener('click',()=>{select(panelById.get('B-P-052'));state.reference='B-P-033';state.edgeA=0;state.edgeB=2;q('#inspect-vertices').checked=true;refresh();fit(180,90)});
 if (window.PANEL_ALIGNMENT_AUDIT) {
  const audit=window.PANEL_ALIGNMENT_AUDIT,pairs=[...audit.corrected,...audit.reviewPairs];
  q('#audit-summary').textContent=`All ${audit.panelCount} panel surfaces audited, including ${audit.triangleCount} triangles and the merged crown panels. ${audit.reviewPairs.length} existing surface-crossing pairs remain for review; no new junction pairs after matching changed panel IDs. The audit now also includes quadrilateral-to-quadrilateral crossings.`;
  pairs.forEach((pair,i)=>{const o=text('option',`${i<audit.corrected.length?'Corrected':'Review'} · ${pair.a} / ${pair.b}`);o.value=String(i);q('#audit-pair').append(o)});q('#audit-pair').value='0';
  q('#inspect-audit-pair').addEventListener('click',()=>{const pair=pairs[Number(q('#audit-pair').value)];if(!pair)return;select(panelById.get(pair.a));state.reference=pair.b;state.edgeA=pair.edgeA;state.edgeB=pair.edgeB;q('#inspect-vertices').checked=true;refresh();fit(selected.side==='Driver'?0:180,90)});
  q('#handling-example').addEventListener('click',()=>{const pair=audit.handlingExample;select(panelById.get(pair.a));state.reference=pair.b;state.edgeA=pair.edgeA;state.edgeB=pair.edgeB;q('#inspect-vertices').checked=true;refresh();fit(180,90)});
 }
 viewer.addEventListener('camera-change',()=>{orientation();scheduleOverlay()});viewer.addEventListener('load',()=>{refresh();requestAnimationFrame(scheduleOverlay)});window.addEventListener('resize',scheduleOverlay);
 if(angleTotal&&typeof ResizeObserver!=='undefined'){
  const shape=q('#shape');
  new ResizeObserver(()=>{
   if(!selectedItem)renderFlat(shape,selected,state.edgeA,'A','#ffbc64');
  }).observe(shape);
  const comparison=q('#comparison-shape');
  new ResizeObserver(()=>renderFlat(comparison,ref(),state.edgeB,'B','#67dcf4')).observe(comparison);
 }
 refresh();
})();
