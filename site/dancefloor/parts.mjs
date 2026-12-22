// Triangle blocks follow deck_wings16.py and bow-footers.mjs. Keep pose
// alternatives out of the active register. IDs follow the donor's node order.
const parts = {
  'wing hinge': [['Front knuckle',60],['Center knuckle',60],['Aft knuckle',60],['Hinge pin',60],['Fixed hinge leaf',12]],
  'brace anchor': [['Front anchor ear',12],['Aft anchor ear',12]],
  'leaf fittings': [['Pivot pin',60],['Pivot lug A',12],['Pivot lug B',12],['Pivot saddle',12],['Stow saddle',12]],
  'regular saddle': [['Curved shoe',60],['Seat web',12],['Chord seat',12]],
  'end saddle': [['Curved shoe',60],['Seat web',12],['Chord seat',12]]
};
export function family(role) {
  if (/saddle/.test(role)) return 'Bow footers';
  if (/guard|gate/i.test(role)) return 'Guards';
  if (/leaf|hinge|travel|brace|swing/.test(role)) return 'Wings';
  if (/strap|seam|joist|bearer/.test(role)) return 'Floor';
  return 'Trusses';
}
export function collect(root) {
  const register=[];
  const nodes=[];
  root.traverse(m=>{if(m.isMesh && m.userData.floor_role && /^Workshop_(deckframe_|equipment_Rev12_event_guard)/.test(m.material.name)) nodes.push(m)});
  for (const m of nodes) {
    const {floor_role:role,floor_pose:pose}=m.userData;
    const name=(m.userData.name || m.name).replace(/^Rev \d+ \| /,'').replace(/ \| (fixed|folded|event)$/,'');
    let blocks=parts[role];
    if(role==='leaf fittings' && pose==='folded') blocks=[...blocks,['Stow pin',60]];
    const g=m.geometry;
    if(blocks && blocks.reduce((a,b)=>a+b[1]*3,0)!==(g.index?.count??g.attributes.position.count))
      throw new Error('Review changed geometry for '+name);
    let offset=0;
    for(const [component,count] of blocks||[[null,0]]) {
      let mesh=m;
      if(blocks) {
        mesh=m.clone(false);
        mesh.geometry=new g.constructor();
        for(const [k,a] of Object.entries(g.attributes)) mesh.geometry.setAttribute(k,a);
        mesh.geometry.setIndex(g.index ? new g.index.constructor(g.index.array.slice(offset,offset+count*3),1)
          : Array.from({length:count*3},(_,i)=>offset+i));
        offset+=count*3;
        m.parent.add(mesh);
      }
      mesh.updateMatrix();
      const geometry=mesh.geometry, p=geometry.attributes.position;
      const lo=[Infinity,Infinity,Infinity],hi=lo.map(x=>-x),point=mesh.position.clone();
      for(let j=0;j<(geometry.index?.count??p.count);j++){
        point.fromBufferAttribute(p,geometry.index?.getX(j)??j).applyMatrix4(mesh.matrix);
        point.toArray().forEach((v,i)=>{lo[i]=Math.min(lo[i],v);hi[i]=Math.max(hi[i],v)});
      }
      const center=lo.map((v,i)=>(v+hi[i])/2);
      const dims=lo.map((v,i)=>(hi[i]-v)/.0254);
      const group=family(role);
      const id=group[0]+String(register.length+1).padStart(3,'0');
      const title=component||name;
      const location=component?name:(m.userData.side||'');
      register.push({id,mesh,title,location,group,role,pose,center,dims,original:mesh.material});
    }
    if(blocks) m.removeFromParent();
  }
  return register;
}
export function shown(name,road,shop) {
  if (!shop && /^Workshop_bus_/.test(name)) return true;
  if (!/^Workshop_(deckframe_|equipment_Rev12_event_guard)/.test(name) &&
      (shop || !name.startsWith('Workshop_deck_'))) return false;
  return !name.includes(road?'_event_':'_folded_');
}
