import {slot} from '../assets/model-viewer-scene.mjs';

// Rev 22. Placeholder centers in the Rev 21 mesh coordinate system (metres).
// Replace with independent survey offsets and profiles before checking fit.
export const stations = Array.from({length:15}, (_,i) => ({
  id: i === 0 ? 'F' : i === 14 ? 'A' : 'B'+String(i).padStart(2,'0'),
  end: i === 0 || i === 14,
  x: -6.135982 + .0254*(23 + 28*i),
  measured: false
}));

// Cross sections sampled on the displayed donor. All thicknesses are illustrative.
// Separate short curved clip, tapered stool and flat seat beneath the existing chord.
export function footer(station, side) {
  const p = [];
  function prism(x0,x1,ring) {
    const pts = (x,i) => [x,ring[i][1],side*ring[i][0]];
    function face(a,b,c) { p.push(...a,...b,...c); }
    for (let i=0;i<ring.length;i++) {
      const j=(i+1)%ring.length;
      face(pts(x0,i),pts(x1,i),pts(x1,j));
      face(pts(x0,i),pts(x1,j),pts(x0,j));
      if (i>0 && j) {
        face(pts(x0,0),pts(x0,i),pts(x0,j));
        face(pts(x1,0),pts(x1,j),pts(x1,i));
      }
    }
  }
  const z=[1,1.10037,1.1438,1.15539,1.1804,1.19435];
  const y=station.id==='F' ? [2.92725,2.87984,2.82339,2.80829,2.70525,2.61145]
    : [2.97098,2.92172,2.86252,2.84671,2.73869,2.64035];
  const {x}=station;
  const inner=z.map((v,i)=>[v,y[i]+(station.id==='F' ? .005 : .001)]);
  const outer=inner.map(([v,h],i)=>[v+[0,.003,.005,.006,.007,.007][i],h+[.007,.006,.004,.003,.001,0][i]]);
  for (let i=1;i<z.length;i++)
    prism(x-.05,x+.05,[inner[i-1],inner[i],outer[i],outer[i-1]]);
  const top=3.08671856;
  prism(x-.043,x+.043,[outer[1],outer[2],[outer[2][0],top-.009],[outer[1][0],top-.009]]);
  prism(x-.05,x+.05,[[1.099,top-.009],[1.171,top-.009],[1.171,top],[1.099,top]]);
  if (side<0) for (let i=0;i<p.length;i+=9)
    for (let j=i;j<i+3;j++) [p[j],p[j+3]]=[p[j+3],p[j]];
  return new Float32Array(p);
}

export function installFooters(viewer) {
  const scene=slot(viewer,'scene');
  const root=scene.model;
  if (root.userData.bowRevision===22) return;
  const old=[];
  root.traverse(m=>{
    if (m.isMesh && ['shoulder shoe','shoulder web','shoulder cap','rivet symbols'].includes(m.userData.floor_role)) old.push(m);
  });
  const template=old.find(m=>m.userData.floor_role==='shoulder shoe');
  if (!template) throw Error('Rev 21 shoulder meshes missing');
  const additions=[];
  for (const station of stations) for (const sign of [1,-1]) {
    const mesh=template.clone(false);
    const geo=new template.geometry.constructor();
    const attr=new template.geometry.attributes.position.constructor(footer(station,sign),3);
    geo.setAttribute('position',attr);
    geo.computeVertexNormals();
    geo.computeBoundingSphere();
    mesh.geometry=geo;
    const side=sign>0?'Driver':'Passenger';
    mesh.name='Rev 22 | '+station.id+' '+side+' saddle';
    mesh.userData={component:'deckframe',floor_pose:'fixed',floor_layer:'bow footers',
      floor_role:station.end?'end saddle':'regular saddle',side,bow:station.id,measured:false};
    additions.push(mesh);
  }
  const parent=template.parent;
  for (const mesh of old) mesh.removeFromParent();
  parent.add(...additions);
  root.userData.bowRevision=22;
  scene.queueRender();
}
