const viewer = document.querySelector('#earl');
const controls = document.querySelector('nav');
const status = document.querySelector('#status');
const views = {
  whole: {button: document.querySelector('#whole'), orbit: viewer.getAttribute('camera-orbit')},
  earl: {button: document.querySelector('#donor'), orbit: '-45deg 80deg 17m'},
  underbody: {button: document.querySelector('#underbody'), orbit: '-24deg 91deg 5.6m'},
  rack: {button: document.querySelector('#rack'), orbit: '-12deg 83deg 8m'},
  generator: {button: document.querySelector('#generator'), orbit: '157deg 78deg 6m'}
};
let materials = [];

function selectView(id) {
  const view = views[id];
  for (const entry of materials) {
    let hide = false;
    if (id === 'underbody') hide = !entry.underbody;
    else if (id === 'earl') hide = !entry.donor;
    else if (id !== 'whole') hide = entry.sheet;
    if (hide === entry.hidden) continue;
    const {material, color, mode} = entry;
    material.setAlphaMode(hide ? 'BLEND' : mode);
    material.pbrMetallicRoughness.setBaseColorFactor(hide ? [...color.slice(0, 3), 0] : color);
    entry.hidden = hide;
  }
  if (id === 'whole') window.updatePanelVisibility?.(viewer, true);
  viewer.cameraTarget = view.target ? view.target.map(m => m+'m').join(' ') : 'auto auto auto';
  viewer.cameraOrbit = view.orbit;
  viewer.fieldOfView = 'auto';
  for (const [key, {button}] of Object.entries(views)) button.setAttribute('aria-pressed', String(key === id));
}

function ready() {
  const gltf = viewer.originalGltfJson;
  const data = gltf.scenes[gltf.scene ?? 0].extras;
  views.underbody.target = data?.storage_bay?.target_m;
  views.rack.target = data?.sub_rack?.target_m;
  views.generator.target = data?.generator_hoist?.target_m;
  if (data?.survey_stations_world_x_m) {
    const [front,,,rear] = data.survey_stations_world_x_m;
    views.earl.target = [(front+rear)/2,1.55,0];
  }
  materials = viewer.model.materials.filter(m => m.isLoaded).map(material => ({
    material, color: [...material.pbrMetallicRoughness.baseColorFactor], mode: material.getAlphaMode(),
    underbody: /^Workshop_bus_(Chassis|Bay|Wheel)_/.test(material.name),
    donor: material.name.startsWith('Workshop_bus_'), sheet: material.name.startsWith('Panel_'), hidden: false
  }));
  for (const [key, view] of Object.entries(views)) view.button.hidden = key !== 'whole' && !view.target;
  status.hidden = true;
  controls.hidden = false;
  const requested = location.hash.slice(1);
  selectView(Object.hasOwn(views, requested) && !views[requested].button.hidden ? requested : 'whole');
}

for (const [key, {button}] of Object.entries(views)) button.addEventListener('click', () => selectView(key));
viewer.addEventListener('load', ready);
viewer.addEventListener('error', () => {
  controls.hidden = true;
  status.hidden = false;
  const retry = document.createElement('a');
  retry.href = location.href;
  retry.textContent = 'Reload';
  retry.addEventListener('click', event => { event.preventDefault(); location.reload(); });
  status.replaceChildren('The 3D model could not load. ', retry);
});
if (viewer.loaded) ready();
