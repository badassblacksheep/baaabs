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

const parts = document.querySelector('#parts');
const tray = parts.closest('.parts-instrument');
const trayToolbar = tray.querySelector('.toolbar');
const partButtons = [...trayToolbar.querySelectorAll('button')];
const partStatus = document.querySelector('.parts-status');

function selectPart(key) {
  const target = parts.originalGltfJson.scenes[0].extras.labels[key];
  parts.cameraTarget = target ? target.map(value => value + 'm').join(' ') : 'auto auto auto';
  parts.cameraOrbit = target ? '16deg 63deg .8m' : '2deg 58deg auto';
  for (const button of partButtons) {
    button.setAttribute('aria-pressed', String(button.dataset.part === key));
  }
}

function partsReady() {
  tray.classList.add('ready');
  trayToolbar.hidden = false;
  partStatus.textContent = '';
  selectPart('all');
}

partButtons.forEach(button => button.addEventListener('click', () => selectPart(button.dataset.part)));
parts.addEventListener('load', partsReady);
parts.addEventListener('error', () => {
  tray.classList.remove('ready');
  trayToolbar.hidden = true;
  partStatus.textContent = 'The interactive tray could not load. The image and download are available.';
});
if (parts.loaded) partsReady();
