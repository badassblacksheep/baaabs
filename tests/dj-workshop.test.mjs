import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const site = new URL('../site/', import.meta.url);
const html = fs.readFileSync(new URL('the_build.html', site), 'utf8');
const {panels, panel_count, omitted} = JSON.parse(html.match(/const DATA=(.*);\n/)[1]);
const script = html.match(/<script>\s*(const DATA=[\s\S]*?)<\/script>/)[1];

class Element {
  children = [];
  events = new Map();
  classList = {toggle(){}};
  dataset = {};
  style = {};
  checked = false;
  value = '';
  addEventListener(type, listener) {
    this.events.set(type, [...(this.events.get(type) || []), listener]);
  }
  emit(type) { for (const fn of this.events.get(type) || []) fn({ target: this }); }
  before() {}
  append(...items) { this.children.push(...items); }
  remove() {}
  replaceChildren(...items) { this.children = items; }
  setAttribute(key, value) { this[key] = String(value); }
}

function workshop() {
  const elements = new Map();
  const q = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  for (const id of ['#inspect-vertices','#layer-panels','#layer-bus','#layer-equipment']) q(id).checked = true;
  const window = new Element();
  const location = {hash:'#dj-booth'};
  const document = Object.assign(new Element(), {
    querySelector:q, querySelectorAll:()=>[], createTextNode:text=>text, createElement:()=>new Element(), createElementNS:()=>new Element()
  });
  const cx = vm.createContext({
    window, document, location, matchMedia:()=>({matches:true}), setTimeout:()=>1,
    clearTimeout(){}, requestAnimationFrame:()=>1, cancelAnimationFrame(){}
  });
  vm.runInContext(script, cx);
  vm.runInContext(fs.readFileSync(new URL('panel-inspector.js', site), 'utf8'), cx);
  return {q, window, location, cx};
}

test('booth deep link and interior button set opposite sightlines at the same target', () => {
  const {q} = workshop();
  const model = q('#model');
  model.emit('load');
  assert.match(model.cameraOrbit, /^0deg 90deg/);
  const target = model.cameraTarget;
  q('#booth-interior').emit('click');
  assert.equal(model.cameraTarget,target);
  assert.match(model.cameraOrbit,/^180deg 90deg/);
  assert.equal(q('#inspect-vertices').checked,false);
  const release=JSON.parse(fs.readFileSync(new URL('assets/vehicle-release.json',site),'utf8'));
  assert.ok(html.includes('assets/models/'+release.blend));
});

test('DJ booth controls follow the register and bring the camera back into view', () => {
  assert.match(html, /id="rows"[\s\S]*<fieldset class="booth-controls" id="booth-controls">[\s\S]*?<\/fieldset>\s*<\/main>/);
  const {q} = workshop();
  const model = q('#model');
  let scrolled = false, focused = false;
  model.scrollIntoView = () => { scrolled = true; };
  model.focus = () => { focused = true; };
  const [click] = q('#booth-controls').events.get('click');
  click({target:{closest:()=>q('#booth-interior')}});
  assert.ok(scrolled && focused);
});

test('the register reports 48 × 120 in stock cuts and catalog skin weights', () => {
  const {stock,finish,solidHooves} = JSON.parse(fs.readFileSync(new URL('assets/panel-skin.json',site),'utf8'));
  assert.deepEqual([stock.widthInches,stock.lengthInches,stock.weightLbPerSqFt],[48,120,.78]);
  assert.ok(panels.some(p=>p.stock_piece_count>1));
  assert.equal(panels.length,panel_count);
  assert.equal(new Set(panels.map(p=>p.id)).size,panel_count);
  for(const p of panels){
    const v=p.vertices_m;
    assert.equal(new Set(v.map(point=>point.join(','))).size,v.length,p.id);
    assert.equal(v.length,p.flat_vertices_m.length,p.id);
    assert.equal(p.stock_piece_count,p.stock_blanks.length);
    assert.ok(p.stock_piece_count>=1 && p.stock_margin_in>=0,p.id);
    for(const blank of p.stock_blanks){
      assert.ok(blank.length_in>0 && blank.length_in<=stock.lengthInches+1e-5,p.id);
      assert.ok(blank.width_in>0 && blank.width_in<=stock.widthInches+1e-5,p.id);
    }
    const solid = p.region === 'Hoof';
    const rate = solid ? p.thickness_in*.0254*solidHooves.densityKgPerM3*.09290304/.45359237 : stock.weightLbPerSqFt;
    assert.ok(Math.abs(p.stock_weight_lb_ft2-rate)<1e-7,p.id);
    if (solid) assert.ok(p.material.includes(solidHooves.alternateGauge + ' gauge alternate'),p.id);
    assert.ok(Math.abs(p.bare_steel_lb-p.net_area_m2/.09290304*rate)<1e-7,p.id);
    assert.ok(p.material.includes(solid ? solidHooves.name : stock.itemNumber),p.id);
    assert.equal(p.finish,finish);
    assert.equal(p.thickness_in,stock.thicknessInches);
    assert.equal(p.open_area_fraction,solid ? 0 : stock.openAreaFraction);
    assert.ok(p.edge_lengths_m.every(s=>s>1e-7),p.id);
    const area=loop=>Math.abs(loop.reduce((sum,a,i)=>{
      const b=loop[(i+1)%loop.length];
      return sum+a[0]*b[1]-a[1]*b[0];
    },0))/2;
    const holes=p.flat_holes_m.reduce((sum,h)=>sum+area(h),0);
    assert.ok(Math.abs(area(p.flat_vertices_m)-holes-p.net_area_m2)<1e-6,p.id);
  }
  // Bound the handling assumptions used by the preceding workshop release.
  assert.ok(panels.every(p=>p.handling_half_lb <= 41.01 && p.handling_one_lb <= 53.23));
});

test('workshop downloads use the stock master, complete assembly and selected panel ID', () => {
  const {q,cx}=workshop();
  assert.match(html,/href="assets\/models\/perforated-stock\.glb" download/);
  assert.match(html,/href="assets\/models\/perforated-assembly\.glb" download/);
  vm.runInContext("select(lookupPanel('H-C-002'),false)",cx);
  assert.equal(q('#download-panel').href,'assets/models/perforated-panels/H-C-002.glb');
  assert.equal(q('#download-panel').hidden,false);
  vm.runInContext("locateSpecial(DATA.special_items[0])",cx);
  assert.equal(q('#download-panel').hidden,true);
});

test('the installed vertices and openings reconstruct from each registered flat cut pattern', () => {
  const layout=JSON.parse(fs.readFileSync(new URL('assets/earl-panel-layout.json',site),'utf8'));
  assert.equal(layout.panel_count,panel_count);
  const modeled=new Map(layout.pieces.map(p=>[p.id,p]));
  for(const p of panels){
    const model=modeled.get(p.id);
    assert.deepEqual(model.vertices_m,p.vertices_m);
    assert.deepEqual(model.holes_m,p.holes_m);
    assert.equal(p.folds_m?.length||0,0,p.id);
    assert.equal(p.formed_angle_deg||0,0,p.id);
    const world=[p.vertices_m,...p.holes_m];
    const cut=[p.flat_vertices_m,...p.flat_holes_m];
    for(let i=0;i<world.length;i++)for(let j=0;j<world[i].length;j++){
      const [u,v]=cut[i][j];
      const residual=world[i][j].map((x,axis)=>x-p.origin_m[axis]-u*p.u_axis[axis]-v*p.v_axis[axis]);
      assert.ok(Math.hypot(...residual)<=1e-6,p.id+' misses its cutting plane');
    }
  }
});

test('all exterior blanks are strictly convex simple polygons with three to six corners', () => {
  for(const p of panels){
    const v=p.flat_vertices_m;
    assert.ok(v.length >= 3 && v.length <= 6, p.id);
    // Every non-endpoint corner must lie strictly on the same side of every
    // directed edge. This catches reflex corners, retraced edges and star paths.
    let orientation;
    for(let i=0;i<v.length;i++){
      const j=(i+1)%v.length;
      const dx=v[j][0]-v[i][0], dy=v[j][1]-v[i][1];
      for(let k=0;k<v.length;k++){
        if(k===i || k===j)continue;
        const distance=(dx*(v[k][1]-v[i][1])-dy*(v[k][0]-v[i][0]))/Math.hypot(dx,dy);
        orientation ??= Math.sign(distance);
        assert.ok(orientation*distance > 1e-7,p.id+' edge '+i);
      }
    }
  }
});

test('rear soles clear the ground while hoof tops and circular openings retain their fit', () => {
  const original=JSON.parse(fs.readFileSync(new URL('../reference/panels/earl-before-dj.json',site),'utf8')).panels;
  const layout = JSON.parse(fs.readFileSync(new URL('assets/earl-panel-layout.json', site), 'utf8'));
  const {groundClearance} = JSON.parse(fs.readFileSync(new URL('structural/skirt-13/design.json', site), 'utf8'));
  const sole = groundClearance.targetIn * 0.0254;
  const hooves=entries=>entries.filter(p=>p.region==='Hoof').map(p=>[p.id,p.vertices_m]);
  assert.equal(hooves(panels).length,6);
  for(const [id,vertices] of hooves(panels)){
    const prior=original.find(p=>p.id===id).vertices_m;
    const fitted = groundClearance.rearHoofPanels.includes(id) ? layout.untrimmed[id] : vertices;
    if (fitted !== vertices) {
      assert.equal(vertices.length, fitted.length);
      assert.equal(vertices.filter(p => Math.abs(p[2]-sole) < 1e-7).length, 2, id);
      assert.ok(vertices.every(p => p[2] >= sole-1e-7), id);
      for (const point of fitted.filter(p => p[2] > sole)) {
        assert.ok(vertices.some(v => v.every((c,i) => Math.abs(c-point[i]) < 1e-7)), id);
      }
    }
    const dx=fitted[0][0]-prior[0][0];
    fitted.forEach(([x,y,z],i)=>{
      assert.ok(Math.abs(x-prior[i][0]-dx)<1e-7,id);
      assert.equal(y,prior[i][1]); assert.equal(z,prior[i][2]);
    });
  }
  const openings=entries=>entries.flatMap(p=>p.holes_m.map(h=>JSON.stringify(h))).sort();
  assert.deepEqual(openings(panels),openings(original));
});

test('inspector displays each flat window piece and its interior holes', () => {
  const {q,window,location}=workshop();
  const inspection=panels.filter(p=>p.dj_booth || p.holes_m.length);
  for(const id of ['B-D-048','B-D-050']){
    assert.ok(inspection.some(p=>p.id===id),id);
  }
  for(const p of inspection){
    location.hash='#'+p.id;
    window.emit('hashchange');
    assert.match(q('#title').textContent,new RegExp(p.id));
    const svg=q('#shape');
    assert.equal(svg.children[0].d.match(/Z/g).length,1+p.holes_m.length);
    const edges=q('#edge-a').children.map(el=>el.textContent);
    assert.equal(edges.length,p.vertices_m.length);
    assert.equal(edges.at(-1),edges.length+'–1');
    assert.equal(svg.children.filter(el=>el['stroke-dasharray']).length,0);
  }
});

const cornerGroups=svg=>svg.children.filter(el=>el['data-corner']);

test('the selected sheet drawing sits directly beneath the 3D model',()=>{
  assert.match(html,/<svg id="edge-overlay"[^>]*><\/svg><\/div>\s*<section class="detail" aria-label="Selected panel">/);
  assert.ok(html.indexOf('id="shape"')<html.indexOf('class="booth-controls"'));
});

test('drawn angles match the installed edges and the polygon angle sum', () => {
  const {q,window,location}=workshop();
  const distance=(a,b)=>Math.hypot(...a.map((x,j)=>x-b[j]));
  for(const p of panels){
    location.hash='#'+p.id;
    window.emit('hashchange');
    const vertices=p.vertices_m, n=vertices.length;
    const groups=cornerGroups(q('#shape'));
    assert.equal(groups.length,n,p.id);
    assert.equal(q('#angle-total').hidden,false);
    assert.equal(q('#angle-total').textContent,'Interior angles · '+((n-2)*180).toFixed(2)+'° total',p.id);
    vertices.forEach((corner,i)=>{
      const prev=vertices[(i+n-1)%n], next=vertices[(i+1)%n];
      const a=distance(prev,corner), b=distance(corner,next), c=distance(prev,next);
      const expected=Math.acos((a*a+b*b-c*c)/(2*a*b))*180/Math.PI;
      const group=groups[i], [id,value]=group.children.slice(-2);
      assert.equal(id.textContent,'A'+(i+1));
      assert.match(value.textContent,/^\d+\.\d{2}°$/);
      assert.ok(Math.abs(parseFloat(value.textContent)-expected)<.0051,p.id+' '+id.textContent);
      if(p.id==='H-C-002'||p.id==='F-C-005'){
        assert.equal(n,4);
        assert.ok(Math.abs(expected-90)<1e-9);
        assert.equal(value.textContent,'90.00°');
        assert.match(group.children[0].d,/^M[^A]+ L[^A]+ L[^A]+$/);
      }else{
        assert.match(group.children[0].d,/ A/);
      }
    });
  }
});

test('the center nose is a centered square in the installed and cut outlines', () => {
  const {squareNose} = JSON.parse(fs.readFileSync(new URL('structural/skirt-13/design.json',site)));
  const layout = JSON.parse(fs.readFileSync(new URL('assets/earl-panel-layout.json',site)));
  const nose = panels.find(p=>p.id===squareNose.panel);
  assert.equal(nose.outline_shape,'square');
  const side = squareNose.sideIn * .0254;
  const original = layout.untrimmed[nose.id];
  for(const j of [0,1,2]){
    const center = vertices=>vertices.reduce((sum,v)=>sum+v[j],0)/4;
    assert.ok(Math.abs(center(nose.vertices_m)-center(original))<1e-8);
  }
  for(const outline of [nose.vertices_m,nose.flat_vertices_m]){
    for(const [i,corner] of outline.entries()){
      const next = outline[(i+1)%4];
      assert.ok(Math.abs(Math.hypot(...next.map((x,j)=>x-corner[j]))-side)<2e-8);
    }
  }
  assert.ok(Math.abs(nose.net_area_m2-side*side)<2e-8);
  const {q,window,location} = workshop();
  location.hash='#'+nose.id;
  window.emit('hashchange');
  const details=Object.fromEntries(q('#details').children.map(row=>row.children.map(el=>el.textContent)));
  assert.equal(details['Exterior outline'],'Square');
  assert.equal(details['Flat blank'],squareNose.sideIn+' × '+squareNose.sideIn+' in');
});

test('Up distinguishes the world vertical from its projection on the sheet',()=>{
  const {q,window,location}=workshop();
  const depthSigns=new Set();
  for(const p of panels){
    location.hash='#'+p.id;window.emit('hashchange');
    const reverse=(p.side==='Passenger'&&p.normal[1]<0)||(p.side==='Driver'&&p.normal[1]>0);
    const z=(reverse?-1:1)*p.normal[2]/Math.hypot(...p.normal);
    const caption=q('#up-caption').textContent;
    const [start,end]=q('#up-arrow').d.slice(1).split(' L').map(v=>v.split(',').map(Number));
    if(Math.abs(z)>.01){
      assert.equal(Math.sign(end[0]-start[0]),Math.sign(z),p.id);
      assert.match(caption,z>0?/toward you/:/away from you/);
      depthSigns.add(Math.sign(z));
    }else if(Math.abs(z)<1e-6){
      assert.ok(end[1]<start[1],p.id+' vertical panel');
      assert.match(caption,/In the sheet plane/);
    }
  }
  assert.equal(depthSigns.size,2);
});

test('angle labels fit the drawing without colliding on phones and desktops',()=>{
  const {q,window,location}=workshop(), svg=q('#shape');
  for(const [width,height] of [[284,255],[600,330],[1180,410]]){
    svg.getBoundingClientRect=()=>({width,height});
    for(const p of panels){
      location.hash='#'+p.id; window.emit('hashchange');
      const outline=svg.children[0].d.split('Z')[0].trim().split(/ *[ML]/).filter(Boolean).map(x=>x.split(',').map(Number));
      const boxes=[];
      const dimensions=svg.children.filter(el=>el['data-edge']);
      assert.equal(dimensions.length,outline.length,p.id+' edge lengths');
      const world=p.vertices_m, heights=world.map(v=>v[2]),screenY=outline.map(v=>v[1]);
      const low=heights.indexOf(Math.min(...heights)),high=heights.indexOf(Math.max(...heights));
      if(heights[high]-heights[low]>1e-6){
        assert.ok(screenY[low]>screenY[high],p.id+' installed up');
        const scale=(screenY[low]-screenY[high])/(heights[high]-heights[low]);
        for(const [i,h] of heights.entries())assert.ok(Math.abs(screenY[i]-screenY[low]+scale*(h-heights[low]))<.01,p.id+' flat elevation');
      }
      let pixelsPerMeter;
      dimensions.forEach((group,i)=>{
        const next=(i+1)%outline.length, meters=Math.hypot(...world[i].map((x,k)=>world[next][k]-x));
        const [line,value]=group.children;
        assert.equal(value.textContent,(meters/.0254).toFixed(p.outline_shape==='square'?3:2)+'″');
        const onScreen=Math.hypot(...outline[i].map((x,k)=>outline[next][k]-x));
        pixelsPerMeter??=onScreen/meters;
        assert.ok(Math.abs(onScreen-pixelsPerMeter*meters)<.01,p.id+' undistorted lengths');
        assert.equal(Number(line.x1),(outline[i][0]+outline[next][0])/2);
        assert.equal(Number(line.y1),(outline[i][1]+outline[next][1])/2);
        const x=Number(value.x),y=Number(value.y),w=value.textContent.length*4.2+2;
        const box=[x-w,y-8,x+w,y+8];
        assert.ok(box[0]>=0&&box[1]>=0&&box[2]<=width&&box[3]<=height,p.id+' dimension fits');
        assert.ok(boxes.every(([l,t,r,b])=>box[2]<=l||box[0]>=r||box[3]<=t||box[1]>=b),p.id+' dimension collision');
        boxes.push(box);
      });
      for(const group of cornerGroups(svg)){
        const i=Number(group['data-corner'])-1, [id,value]=group.children.slice(-2);
        const x=Number(value.x),y=Number(value.y),size=Number(value['font-size']);
        const w=value.textContent.length*size*.31+1,h=size/2+2;
        const context=p.id+' A'+(i+1)+' at '+width;
        const ix=Number(id.x),iy=Number(id.y);
        for(const [left,top,right,bottom] of [[x-w,y-h,x+w,y+h],[ix-8,iy-6,ix+8,iy+6]]){
          assert.ok(left>=0&&top>=0&&right<=width&&bottom<=height,context);
          assert.ok(boxes.every(([l,t,r,b])=>right<=l||left>=r||bottom<=t||top>=b),context);
          boxes.push([left,top,right,bottom]);
        }
        if(group['data-placement']==='inside'){
          for(const u of [x-w,x+w])for(const v of [y-h,y+h]){
            const signs=outline.map(([ax,ay],k)=>{
              const [bx,by]=outline[(k+1)%outline.length];
              return Math.sign((bx-ax)*(v-ay)-(by-ay)*(u-ax));
            });
            assert.ok(signs.every(s=>s===signs[0]),context);
          }
        }else{
          const leader=group.children[1];
          assert.deepEqual([Number(leader.x1),Number(leader.y1)],outline[i],context);
          assert.ok(Number.isFinite(Number(leader.x2))&&Number.isFinite(Number(leader.y2)),context);
        }
      }
    }
  }
});

test('corner readings stay with the selected sheet and clear for special items', () => {
  const {q,window,location}=workshop();
  location.hash='#B-D-074';window.emit('hashchange');
  const readings=()=>cornerGroups(q('#shape')).map(group=>group.children.at(-1).textContent);
  const selected=readings();
  q('#compare-panel').value=q('#compare-panel').children[1].value;
  q('#compare-panel').emit('change');
  assert.deepEqual(readings(),selected);
  assert.equal(cornerGroups(q('#comparison-shape')).length,0);
  location.hash='#DJ-FRAME';window.emit('hashchange');
  assert.equal(q('#angle-total').hidden,true);
  assert.deepEqual(readings(),[]);
  location.hash='#B-D-074';window.emit('hashchange');
  assert.equal(q('#angle-total').hidden,false);
  assert.deepEqual(readings(),selected);
});

test('a retired seam ID links to its surviving sheet', () => {
  const ids=new Set(panels.map(p=>p.id));
  const combined=panels.find(p=>p.merged_from_ids?.some(id=>!ids.has(id)));
  assert.ok(combined);
  const retired=combined.merged_from_ids.find(id=>!ids.has(id));
  const {q,window,location}=workshop();
  location.hash='#'+retired;
  window.emit('hashchange');
  assert.match(q('#title').textContent,new RegExp(combined.id));
});


test('the workshop registers precisely the crown sheets retained around the Rev 09 floor', () => {
  const original=JSON.parse(fs.readFileSync(new URL('../reference/panels/earl-before-dj.json',site),'utf8')).panels;
  const crowns=original.filter(p=>p.id.startsWith('B-')&&p.name.includes(' Crown '));
  assert.equal(crowns.length,16);
  const floor=JSON.parse(fs.readFileSync(new URL('structural/floor-09/design.json',site),'utf8'));
  const body=JSON.parse(fs.readFileSync(new URL('structural/skirt-13/design.json',site)));
  assert.deepEqual(new Set(omitted),new Set([...floor.omitCrownIds,...body.removed.filter(id=>crowns.some(c=>c.id===id))]));
  const {q,window,location}=workshop();
  for(const crown of crowns){
    location.hash='#'+crown.id;
    window.emit('hashchange');
    const active=panels.find(p=>p.id===crown.id)||panels.find(p=>p.prior_ids?.includes(crown.id)||p.merged_from_ids?.includes(crown.id));
    if(omitted.includes(crown.id)){assert.equal(active,undefined,crown.id);continue;}
    assert.ok(active,crown.id);
    assert.match(q('#title').textContent,new RegExp(active.id));
  }
});

test('one flat triangle spans the entire top of the DJ opening', () => {
  const {q,location,window}=workshop();
  const header=panels.find(p=>p.id==='B-D-074');
  assert.equal(header.vertices_m.length,3);
  assert.ok(header.dj_booth);
  const base=header.vertices_m.filter(v=>Math.abs(v[2]-2.55)<1e-6).sort((a,b)=>a[0]-b[0]);
  assert.equal(base.length,2);
  assert.ok(Math.abs(base[0][0]+1.55)<1e-6 && Math.abs(base[1][0]+.67)<1e-6);
  const apex=header.vertices_m.find(v=>v[2]>2.55);
  assert.ok(apex);
  const neighbors=panels.filter(p=>p.id!==header.id).flatMap(p=>p.vertices_m.map((v,i)=>[v,p.vertices_m[(i+1)%p.vertices_m.length]]));
  function edgeDistance(point,[a,b]){
    const edge=b.map((x,i)=>x-a[i]);
    const offset=point.map((x,i)=>x-a[i]);
    const t=Math.max(0,Math.min(1,edge.reduce((sum,x,i)=>sum+x*offset[i],0)/edge.reduce((sum,x)=>sum+x*x,0)));
    return Math.hypot(...offset.map((x,i)=>x-t*edge[i]));
  }
  for(const corner of base)for(const t of [.1,.5,.9]){
    const sample=apex.map((x,i)=>x+t*(corner[i]-x));
    assert.ok(neighbors.some(edge=>edgeDistance(sample,edge)<2e-6),'open joint along header');
  }
  for(const [id,replacement] of Object.entries({
    'B-D-073':'B-D-074','B-D-086':'B-D-074','B-D-090':'B-D-074',
    'B-D-085':'B-D-031','B-D-089':'B-D-031',
  })){
    assert.ok(!panels.some(p=>p.id===id),id);
    location.hash='#'+id;
    window.emit('hashchange');
    assert.match(q('#title').textContent,new RegExp(replacement));
    assert.match(q('#viewer-status').textContent,new RegExp(id+'.*'+replacement));
    if(replacement===header.id)assert.equal(q('#edge-a').children.length,3);
  }
});


test('bare steel preview restores the paint and layer toggles preserve the perforations', () => {
  const {q, cx} = workshop();
  const spec = JSON.parse(fs.readFileSync(new URL('assets/panel-skin.json', site)));
  const panel = {
    name:'Panel_B-D-049', mode:'OPAQUE', emissiveFactor:[0,0,0],
    getAlphaMode(){return this.mode;}, getAlphaCutoff(){return this.cutoff;},
    setAlphaMode(mode){this.mode=mode; this.cutoff=mode==='MASK' ? .5 : undefined;},
    setAlphaCutoff(value){this.cutoff=value;}, setEmissiveFactor(){},
    pbrMetallicRoughness:{
      baseColorFactor:[...spec.baseColorFactor], metallicFactor:spec.metallic, roughnessFactor:spec.roughness,
      setBaseColorFactor(value){this.baseColorFactor=Array.from(value);},
      setMetallicFactor(value){this.metallicFactor=value;},
      setRoughnessFactor(value){this.roughnessFactor=value;}
    }
  };
  const preview=q('#preview-bare-steel');
  const input=html.match(/<input id="preview-bare-steel"[^>]*>/)[0];
  assert.doesNotMatch(input,/\bchecked\b/);
  preview.dataset.metallic=input.match(/data-metallic="([^"]+)"/)[1];
  preview.dataset.roughness=input.match(/data-roughness="([^"]+)"/)[1];
  // Bind by the registered model component, independently of material naming.
  const frame={...panel,name:'Solid aperture trim',mode:'OPAQUE',
    pbrMetallicRoughness:{...panel.pbrMetallicRoughness,baseColorFactor:[.018,.020,.024,1]}};
  const donor={...frame,name:'Workshop_bus_DJ_Glazing',
    pbrMetallicRoughness:{...frame.pbrMetallicRoughness,baseColorFactor:[.2,.2,.2,.4]}};
  const item=JSON.parse(fs.readFileSync(new URL('assets/earl-panel-layout.json',site))).special_items[0];
  q('#model').originalGltfJson={materials:[{name:frame.name},{name:donor.name}],
    nodes:[{mesh:0,extras:{component:item.component}}],meshes:[{primitives:[{material:0}]}]};
  q('#model').model = {materials:[panel,frame,donor]};
  vm.runInContext(fs.readFileSync(new URL('panel-layers.js', site),'utf8'),cx);
  const pbr=panel.pbrMetallicRoughness;
  const finish=()=>[pbr.baseColorFactor,pbr.metallicFactor,pbr.roughnessFactor];
  assert.deepEqual(finish(),[spec.baseColorFactor,spec.metallic,spec.roughness]);
  preview.checked=true; preview.emit('change');
  assert.deepEqual(finish(),[[1,1,1,1],spec.bareSteel.metallic,spec.bareSteel.roughness]);
  assert.deepEqual(frame.pbrMetallicRoughness.baseColorFactor,[.018,.020,.024,1]);
  preview.checked=false; preview.emit('change');
  assert.deepEqual(finish(),[spec.baseColorFactor,spec.metallic,spec.roughness]);
  assert.equal(panel.mode,'OPAQUE');
  const toggle=q('#layer-panels');
  toggle.checked=false; toggle.emit('change');
  assert.equal(panel.mode,'BLEND');
  assert.equal(frame.pbrMetallicRoughness.baseColorFactor[3],0);
  assert.equal(donor.pbrMetallicRoughness.baseColorFactor[3],.4);
  toggle.checked=true; toggle.emit('change');
  assert.equal(panel.mode,'OPAQUE');
  assert.equal(frame.mode,'OPAQUE');
  assert.deepEqual(frame.pbrMetallicRoughness.baseColorFactor,[.018,.020,.024,1]);
  assert.deepEqual(finish(),[spec.baseColorFactor,spec.metallic,spec.roughness]);
});

test('the wing material poses follow panel visibility and the isolated support preset', () => {
  const {q,cx}=workshop();
  q('#model').hasAttribute=key=>key==='data-folding-floor';
  for(const group of ['deckframe','mounts','panels','equipment','deck','bus'])q('#layer-'+group).checked=true;
  function material(pose) {
    return {name:'Workshop_deckframe_Rev09_'+pose,mode:pose==='folded'?'MASK':'OPAQUE',
      emissiveFactor:[0,0,0], getAlphaMode(){return this.mode},getAlphaCutoff(){return .5},
      setAlphaMode(mode){this.mode=mode}, setAlphaCutoff(){},setEmissiveFactor(){},
      pbrMetallicRoughness:{baseColorFactor:[.5,.4,.1,pose==='folded'?0:1],
        setBaseColorFactor(v){this.baseColorFactor=Array.from(v)}}};
  }
  const poses=['fixed','event','folded'], materials=poses.map(material);
  q('#model').originalGltfJson={nodes:[],materials:materials.map((m,i)=>({name:m.name,extras:{floor_pose:poses[i]}}))};
  q('#model').model={materials};
  vm.runInContext(fs.readFileSync(new URL('panel-layers.js',site),'utf8'),cx);
  const shown=()=>materials.map(m=>m.pbrMetallicRoughness.baseColorFactor[3]);
  assert.deepEqual(shown(),[1,1,0]);
  q('#layer-panels').checked=false;q('#layer-panels').emit('change');
  assert.deepEqual(shown(),[1,0,1]);
  q('#inspect-wing-supports').emit('click');assert.deepEqual(shown(),[1,1,0]);
  q('#restore-layers').emit('click');assert.deepEqual(shown(),[1,1,0]);
  // Native buttons ignore clicks while their fieldset is still disabled on first GLB load.
  cx.location.hash='#wing-supports';q('#workshop-layers').disabled=true;
  assert.equal(vm.runInContext('openLinkedView()',cx),true);
  assert.match(q('#rear-frame-status').textContent,/Support detail/);
  cx.location.hash='#road';vm.runInContext('openLinkedView()',cx);
  assert.match(q('#rear-frame-status').textContent,/Road configuration/);
});

test('rear tote inspection aims at the baked fit and uncovers both assemblies', () => {
  const {q,cx,location}=workshop();
  const viewer=q('#model');
  viewer.originalGltfJson={scene:0,scenes:[{extras:{tote_fit:{inspection_target_m:[5.5,1.3,0]}}}],nodes:[],materials:[]};
  viewer.model={materials:[]};
  vm.runInContext(fs.readFileSync(new URL('panel-layers.js',site),'utf8'),cx);
  location.hash='#rear-totes';
  vm.runInContext('openLinkedView()',cx);
  assert.equal(viewer.cameraTarget,'5.5m 1.3m 0m');
  assert.equal(q('#layer-panels').checked,false);
  assert.equal(q('#layer-equipment').checked,true);
  assert.equal(q('#layer-bus').checked,true);
  q('#layer-panels').checked=true;
  q('#layer-panels').emit('change');
  assert.equal(viewer.cameraTarget,'5.5m 1.3m 0m');
});

test('archived photographic panels close their mask at whole-sheep scale', () => {
  const {q,cx}=workshop();
  const spec=JSON.parse(fs.readFileSync(new URL('../reference/panels/field11-skin.json',site)));
  const viewer=q('#model'), sheet={name:'Panel_B-D-033',mode:'MASK',cutoff:spec.alphaCutoff,
    getAlphaMode(){return this.mode;},getAlphaCutoff(){return this.cutoff;},setAlphaCutoff(v){this.cutoff=v;}};
  const range=spec.viewHeightMeters;
  let span=range.opaquePanels*2;
  viewer.model={materials:[sheet,{name:'Workshop_bus_DJ_Glazing'}]};
  viewer.originalGltfJson={asset:{extras:{panelVisibility:{...range,alphaCutoff:spec.alphaCutoff}}}};
  viewer.getFieldOfView=()=>60;
  viewer.getCameraOrbit=()=>({radius:span/(2*Math.tan(Math.PI/6))});
  vm.runInContext(fs.readFileSync(new URL('assets/panel-view-detail.js',site),'utf8'),cx);
  cx.window.attachPanelVisibility(viewer);
  assert.equal(sheet.cutoff,0);
  span=(range.fullPerforations+range.opaquePanels)/2;
  viewer.emit('camera-change');
  assert.ok(Math.abs(sheet.cutoff-spec.alphaCutoff/2)<.001);
  span=range.fullPerforations/2;
  viewer.emit('camera-change');
  assert.equal(sheet.cutoff,spec.alphaCutoff);
  sheet.mode='BLEND';
  span=range.opaquePanels*2;
  viewer.emit('camera-change');
  assert.equal(sheet.cutoff,spec.alphaCutoff);
  sheet.mode='MASK';
  cx.window.updatePanelVisibility(viewer,true);
  assert.equal(sheet.cutoff,0);
});

test('the register lists the booth frame as a searchable driver-side special item', () => {
  const {q}=workshop();
  q('#search').value='DJ-FRAME';
  q('#search').emit('input');
  const rows=q('#rows').children;
  assert.equal(rows.length,1);
  assert.equal(rows[0].children[0].children[0].href,'#DJ-FRAME');
  assert.match(rows[0].children[1].textContent,/DJ booth frame · special item/);
  assert.equal(q('#count').textContent,`0 of ${panel_count} panels · 1 special item`);
  q('#side').value='Passenger';
  q('#side').emit('change');
  assert.equal(q('#rows').children.length,0);
});

test('exhaust picks focus their own side and clear the former sheet crossings',()=>{
  const {q,location,window} = workshop();
  for(const [side,id,panel] of [['Driver','EXHAUST-D','B-D-059'],['Passenger','EXHAUST-P','B-P-015']]){
    location.hash='#'+id;window.emit('hashchange');
    assert.equal(q('#title').textContent,side+' side exhaust pipe');
    assert.equal(q('#current-row').children[0].children[0].children[0].textContent,id);
    assert.equal(q('.inspection').hidden,true);
    const center=q('#model').cameraTarget.split(' ').map(parseFloat);
    assert.ok(side==='Driver'?center[2]>0:center[2]<0);
    assert.ok(q('#panel-note').children.includes('Chrome exterior · no panel intersections'));
    assert.ok(q('#panel-note').children.every(el=>!el.href));
    location.hash='#'+panel;window.emit('hashchange');
    assert.equal(q('.inspection').hidden,false);
    assert.ok(q('#shape').children.every(el=>el.stroke!=='#42f4ee'));
    assert.ok(q('#panel-note').children.every(el=>el.href!=='#'+id));
  }
  location.hash='#B-D-053';window.emit('hashchange');
  assert.ok(q('#shape').children.every(el=>el.stroke!=='#42f4ee'));
});

test('panel normals start on metal, point outward, and scale by registered sheet area', async () => {
  const {panelNormals, arrowScale} = await import('../site/assets/workshop-normals.mjs');
  const normals = panelNormals(panels);
  const dot = (a,b) => a.reduce((sum,x,i) => sum + x*b[i], 0);
  const minus = (a,b) => a.map((x,i) => x-b[i]);
  const areas = panels.map(p => p.net_area_m2);
  const lo = Math.min(...areas), hi = Math.max(...areas);
  for (const p of panels) {
    const {normal, origin, fraction} = normals.get(p.id);
    assert.ok(Math.abs(Math.hypot(...normal)-1) < 1e-12, p.id);
    assert.equal(fraction, (p.net_area_m2-lo)/(hi-lo), p.id);
    for (const v of p.vertices_m) assert.ok(Math.abs(dot(minus(v,origin),normal)) < 1e-6, p.id);
    // Test containment independently in the sheet's developed coordinates.
    const uv = [p.u_axis, p.v_axis].map(axis => dot(minus(origin,p.origin_m),axis));
    const inside = loop => {
      let hits = 0;
      for (const [i,[x,y]] of loop.entries()) {
        const [xx,yy] = loop[(i+1)%loop.length];
        if ((y>uv[1]) !== (yy>uv[1]) && uv[0] < x+(xx-x)*(uv[1]-y)/(yy-y)) hits++;
      }
      return hits%2 === 1;
    };
    assert.ok(inside(p.flat_vertices_m) && !p.flat_holes_m.some(inside), p.id);
  }
  for (const [id, expected] of [
    ['B-D-001',[-1,0,0]], ['B-D-060',[1,0,0]], ['B-D-080',[0,-1,0]],
    ['B-P-052',[0,1,0]], ['H-C-002',[0,0,1]], ['F-C-006',[0,0,-1]],
    ['F-C-001',[-1,0,0]], ['F-D-007',[-1,0,0]], ['E-D-001',[0,0,-1]],
    ['E-D-002',[-1,0,0]], ['E-D-005',[1,0,0]], ['E-P-006',[0,-1,0]]
  ]) assert.ok(dot(normals.get(id).normal,expected) > .6, id);

  for (const [w,h] of [[360,400],[1100,700]]) for (const depth of [1,30]) {
    const pixels = f => arrowScale(f,depth,2,w,h)*h/depth;
    assert.ok(Math.abs(pixels(0)-32) < 1e-10);
    assert.ok(Math.abs(pixels(1)-Math.min(76, .16*Math.min(w,h))) < 1e-10);
    assert.ok(pixels(.5) > pixels(0) && pixels(.5) < pixels(1));
  }
});

test('model, comparison and special selections update the normal arrows', () => {
  const {q,cx,window} = workshop();
  const selections = [];
  window.workshopNormals = {
    normal: p => p.normal,
    select: (a,b) => selections.push([a?.id,b?.id])
  };
  vm.runInContext("select(panelById.get('B-D-074'))",cx);
  assert.deepEqual(selections.at(-1), ['B-D-074',undefined]);
  const compare = q('#compare-panel');
  const neighbor = compare.children.find(o=>o.value);
  compare.value = neighbor.value;
  compare.emit('change');
  assert.deepEqual(selections.at(-1), ['B-D-074',neighbor.value]);
  q('#inspect-vertices').checked = false;
  q('#inspect-vertices').emit('change');
  assert.deepEqual(selections.at(-1), ['B-D-074',neighbor.value]);
  vm.runInContext("locateSpecial(DATA.special_items[0])",cx);
  assert.deepEqual(selections.at(-1), [undefined,undefined]);
});
