const viewer = document.querySelector('#kit');
const container = viewer.closest('.inspector');
const toolbar = container.querySelector('.toolbar');
const status = container.querySelector('.model-status');
const buttons = [...toolbar.querySelectorAll('button')];

function select(view) {
  const {controls, bays} = viewer.originalGltfJson.scenes[0].extras;
  const center = viewer.getBoundingBoxCenter();
  const target = view === 'kit' ? [center.x,center.y,center.z] :
    view === 'controls' ? controls.driver.map((v,i) => (v + controls.operator[i])/2) :
    bays;
  viewer.cameraTarget = target.map(v => v+'m').join(' ');
  viewer.cameraOrbit = {kit:'57deg 78deg auto', bays:'52deg 75deg 7m', controls:'58deg 40deg .95m'}[view];
  viewer.fieldOfView = view === 'kit' ? '31deg' : '37deg';
  for (const [role, position] of Object.entries(controls)) {
    const name = 'hotspot-' + role;
    const pin = viewer.querySelector('[slot="' + name + '"]');
    pin.hidden = view !== 'controls';
    viewer.updateHotspot({name, position:position.map(v => v+'m').join(' ')});
  }
  buttons.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.view === view)));
}

function ready() {
  container.classList.add('ready');
  toolbar.hidden = false;
  status.textContent = '';
  select('kit');
}
buttons.forEach(b => b.addEventListener('click', () => select(b.dataset.view)));
viewer.addEventListener('load', ready);
viewer.addEventListener('error', () => {
  container.classList.remove('ready');
  toolbar.hidden = true;
  status.textContent = 'The interactive view could not load. The illustration and GLB download are available.';
});
if (viewer.loaded) ready();
