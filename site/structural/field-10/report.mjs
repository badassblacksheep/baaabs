// Inspect the same installed parts as the workshop. Save the authored alpha for the event view.
const viewer = document.querySelector('#earl');
const status = document.querySelector('#field-status');
const buttons = [...document.querySelectorAll('[data-view]')];
let view = 'donor';
let originals;
function show() {
  for (const b of buttons) b.setAttribute('aria-pressed',String(b.dataset.view===view));
  if (!viewer.model || !originals) return;
  const extras = viewer.originalGltfJson.scenes[viewer.originalGltfJson.scene ?? 0].extras;
  const [front,,,rear] = extras.survey_stations_world_x_m;
  const rail = view==='rear' || view==='front';
  const mid = (front+rear)/2;
  const target = rail ? [extras.portal_x_world_m[view],1.01,0] : [mid,view==='roof'?3.1:view==='event'?2.9:1.55,0];
  viewer.cameraTarget = target.map(n=>n+'m').join(' ');
  viewer.cameraOrbit = ({donor:'-25deg 68deg 17m',roof:'-8deg 22deg 15m',front:'-76deg 74deg 4.3m',rear:'76deg 74deg 4.3m',event:'-28deg 68deg 22m'})[view];
  for (const [mat,color,mode,cutoff] of originals) {
    const visible = view==='event' || (rail ? mat.name.includes('_Field10_'+view) :
      mat.name.startsWith('Workshop_bus_') || (view==='donor' && mat.name.startsWith('Workshop_mounts_Field10_')));
    const alpha = visible ? mode : 'MASK';
    if (mat.getAlphaMode()!==alpha) mat.setAlphaMode(alpha);
    if (alpha==='MASK') mat.setAlphaCutoff(visible ? cutoff : .5);
    mat.pbrMetallicRoughness.setBaseColorFactor(visible ? color : [...color.slice(0,3),0]);
  }
  status.textContent = ({donor:'Earl with the shell and dance floor removed. Drag to orbit.',roof:'Eight transverse seams follow the rolled roof from the front edge aft.',front:'Front transverse sill and seats over the inward-opening channels.',rear:'Rear transverse sill and seats over the outward-opening channels.',event:'Both wings deployed, support arms extended and the safety railing in place.'})[view];
}
viewer.addEventListener('load',()=>{
  originals = viewer.model.materials.filter(m=>m.isLoaded).map(m=>[m,[...m.pbrMetallicRoughness.baseColorFactor],m.getAlphaMode(),m.getAlphaCutoff()]);
  show();
});
viewer.addEventListener('error',()=>{status.textContent='The interactive model could not load. The GLB download and field dimensions are available below.';});
for (const button of buttons) button.addEventListener('click',()=>{view=button.dataset.view;show();});
