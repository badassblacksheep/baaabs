const viewer = document.querySelector('#earl');
const controls = document.querySelector('nav');
const status = document.querySelector('#status');
const whole = document.querySelector('#whole');
const rack = document.querySelector('#rack');
const wholeOrbit = viewer.getAttribute('camera-orbit');
let sheets = [];
let rackTarget;

function selectView(closeup) {
  for (const {material, color, mode} of sheets) {
    material.setAlphaMode(closeup ? 'BLEND' : mode);
    material.pbrMetallicRoughness.setBaseColorFactor(closeup ? [...color.slice(0, 3), 0] : color);
  }
  if (!closeup) window.updatePanelVisibility?.(viewer, true);
  viewer.cameraTarget = closeup ? rackTarget.map(m => m+'m').join(' ') : 'auto auto auto';
  viewer.cameraOrbit = closeup ? '-12deg 83deg 8m' : wholeOrbit;
  viewer.fieldOfView = 'auto';
  whole.setAttribute('aria-pressed', String(!closeup));
  rack.setAttribute('aria-pressed', String(closeup));
}

function ready() {
  const gltf = viewer.originalGltfJson;
  rackTarget = gltf.scenes[gltf.scene ?? 0].extras?.sub_rack?.target_m;
  rack.hidden = !rackTarget;
  sheets = viewer.model.materials.filter(m => m.isLoaded && m.name.startsWith('Panel_')).map(material => ({
    material, color: [...material.pbrMetallicRoughness.baseColorFactor], mode: material.getAlphaMode()
  }));
  status.hidden = true;
  controls.hidden = false;
  if (location.hash === '#rack' && rackTarget) selectView(true);
}
whole.addEventListener('click', () => selectView(false));
rack.addEventListener('click', () => selectView(true));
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
