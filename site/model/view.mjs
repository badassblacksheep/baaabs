import {installFooters, stations} from './bow-footers.mjs';
import {openingControls} from './openings.mjs?v=rev21-shoulder-1';
import {showBearerSteel} from './bearer-steel.mjs?v=rev21-shoulder-1&bow22=1';

import {earlFinish} from './paint/finish.mjs?v=rev21-shoulder-1';
import {playIntro, stopIntro} from './paint/intro.mjs?v=rev21-shoulder-1';

const paintButton = document.querySelector('#paint-black');
const donorControls = document.querySelector('#openings');
const viewer = document.querySelector('#earl');
const controls = document.querySelector('nav');
const status = document.querySelector('#status');
const morePanel = document.querySelector('#more-panel');
const moreToggle = document.querySelector('#more-toggle');
const steelLegend = document.querySelector('#steel-legend');
const views = {
  whole: {button: document.querySelector('#whole'), orbit: viewer.getAttribute('camera-orbit')},
  earl: {button: document.querySelector('#donor'), orbit: '-45deg 80deg 17m'},
  front: {button: document.querySelector('#front'), orbit: '-101deg 83deg 6.7m', fov: '32deg', donor: true},
  aft: {button: document.querySelector('#aft'), orbit: '104deg 82deg 6.7m', fov: '32deg', donor: true},
  'front-badge': {button: document.querySelector('#front-badge'), orbit: '-97deg 83deg 0.57m', fov: '30deg', donor: true},
  badge: {button: document.querySelector('#badge'), orbit: '97deg 83deg 0.56m', fov: '30deg', donor: true},
  passenger: {button: document.querySelector('#passenger'), orbit: '173deg 84deg 15m', fov: '47deg', donor: true},
  entry: {button: document.querySelector('#entry'), orbit: '-166deg 82deg 5.4m'},
  stepwell: {button: document.querySelector('#stepwell'), orbit: '-94deg 90deg 2.8m', fov: '34deg'},
  driver: {button: document.querySelector('#driver'), orbit: '136deg 46deg 1.42m', fov: '49deg', interior: true},
  'front-rows': {button: document.querySelector('#front-rows'), orbit: '165deg 53deg 1.52m', fov: '63deg', interior: true},
  wheelhouse: {button: document.querySelector('#wheelhouse'), orbit: '173deg 64deg 1.05m', fov: '59deg', interior: true},
  lounge: {button: document.querySelector('#lounge'), orbit: '-90deg 77deg 2.20m', fov: '60deg', interior: true},
  rear: {button: document.querySelector('#rear'), orbit: '-104deg 75deg 2.5m', fov: '50deg', interior: true},
  'rear-channel': {button: document.querySelector('#rear-channel'), orbit: '58deg 108deg 4.2m', fov: '42deg', underside: true},
  engine: {button: document.querySelector('#engine'), orbit: '89deg 111deg 2.2m', fov: '41deg', underside: true},
  underbody: {underside: true, button: document.querySelector('#underbody'), orbit: '-24deg 91deg 5.6m'},
  rack: {button: document.querySelector('#rack'), orbit: '-12deg 83deg 8m'},
  'corner-angles': {skeleton: true, button: document.querySelector('#corner-angles'), orbit: '-33deg 74deg 15.2m', fov: '37deg'},
  'front-supports': {pickup: true, button: document.querySelector('#front-supports'), orbit: '-53deg 103deg 3m', fov: '40deg'},
  'rear-supports': {pickup: true, button: document.querySelector('#rear-supports'), orbit: '52deg 103deg 2.8m', fov: '44deg'},
  'front-portal': {frame: true,button: document.querySelector('#front-portal'), orbit: '-143deg 81deg 6.5m', fov: '38deg'},
  dancefloor: {frame: true,button: document.querySelector('#dancefloor'), orbit: '-19deg 70deg 16m', fov: '36deg'},
  driving: {frame: true, button: document.querySelector('#driving'), orbit: '26deg 76deg 16m', fov: '36deg'},
  'cabin-bearer': {skeleton: true, button: document.querySelector('#cabin-bearer'), orbit: '-30deg 65deg 16m', fov: '38deg'},
  'flame-effects': {button: document.querySelector('#flame-effects'), orbit: '59deg 77deg 16m', fov: '39deg'},
  'flame-stop': {button: document.querySelector('#flame-stop'), orbit: '-145deg 44deg 0.85m', fov: '56deg'},
  generator: {button: document.querySelector('#generator'), orbit: '157deg 78deg 6m'}
};
let materials = [];
let openings;
let finish;
let donorBlack = false;
let kitInstalled = true;
let restoreSteel;

function leaveBearerView() {
  restoreSteel?.();
  restoreSteel = undefined;
}

function showBlack(on) {
  if (on) finish ??= earlFinish(viewer);
  finish?.show(on);
}

paintButton.addEventListener('click', () => {
  donorBlack = !donorBlack;
  showBlack(donorBlack);
  paintButton.setAttribute('aria-pressed', String(donorBlack));
  if (donorBlack) playIntro();
  else stopIntro();
});
window.addEventListener('pagehide', stopIntro);

function selectView(id) {
  const view = views[id];
  if (id !== 'cabin-bearer') leaveBearerView();
  if (id === 'earl' || id === 'driving') kitInstalled = false;
  if (id === 'whole' || id === 'flame-effects' || id === 'flame-stop') kitInstalled = true;
  const showEffect = ['whole', 'flame-effects', 'flame-stop'].includes(id) || (id === 'driver' && kitInstalled);
  for (const entry of materials) {
    let hide = false;
    if (view.skeleton) hide = !(entry.cornerStudy || entry.deckSteel);
    else if (view.pickup) hide = !(entry.cornerStudy || entry.underbody || entry.bumper);
    else if (view.steelOnly) hide = !(entry.donor || (entry.deckSteel && !entry.event));
    else if (view.frame) hide = !entry.frameStudy;
    else if (id === 'stepwell') hide = !entry.stepwell;
    else if (view.underside) hide = !entry.underbody;
    else if (id === 'earl' || id === 'entry' || view.interior || view.donor) hide = !entry.donor;
    else if (id === 'flame-stop') hide = !entry.donor && !entry.flame;
    else if (id !== 'whole' && id !== 'flame-effects') hide = entry.sheet;
    if (entry.flame) hide = !showEffect;
    if (entry.folded && id !== 'driving') hide = true;
    if (entry.event && id === 'driving') hide = true;
    const ghost = Boolean(view.pickup && entry.bumper);
    if (hide === entry.hidden && ghost === Boolean(entry.ghost)) continue;
    const {material, color, mode} = entry;
    material.setAlphaMode(hide || ghost ? 'BLEND' : entry.folded ? 'OPAQUE' : mode);
    material.pbrMetallicRoughness.setBaseColorFactor(hide ? [...color.slice(0, 3), 0] : ghost ? [...color.slice(0, 3), .2] : entry.folded ? [...color.slice(0, 3), 1] : color);
    entry.hidden = hide;
    entry.ghost = ghost;
  }
  openings?.view(id);
  paintButton.hidden = id !== 'earl';
  if (!openings || id === 'earl') donorControls.hidden = paintButton.hidden;
  const donorView = id === 'earl' || view.donor || id === 'entry' || view.interior;
  showBlack(id === 'whole' || id === 'flame-effects' || id === 'flame-stop' || view.frame || (Boolean(donorView) && donorBlack));
  if (id === 'cabin-bearer') restoreSteel ??= showBearerSteel(viewer, steelLegend);
  const eyesVisible = !view.skeleton && !view.pickup && !view.frame && !view.underside
    && !donorView && id !== 'stepwell' && id !== 'flame-stop';
  viewer.dataset.eyesVisible = String(eyesVisible);
  viewer.dispatchEvent(new Event('eye-visibility-change'));
  if (!donorView) stopIntro();
  window.updatePanelVisibility?.(viewer, true);
  viewer.cameraTarget = view.target ? view.target.map(m => m+'m').join(' ') : 'auto auto auto';
  viewer.cameraOrbit = view.orbit;
  viewer.fieldOfView = view.fov ?? 'auto';
  if (view.interior) viewer.jumpCameraToGoal();
  for (const [key, {button}] of Object.entries(views)) button.setAttribute('aria-pressed', String(key === id));
  moreToggle.setAttribute('data-detail', String(id !== 'whole' && id !== 'earl'));
  morePanel.hidePopover();
}

function resetPaint() {
  finish?.dispose();
  finish = undefined;
  donorBlack = false;
  paintButton.setAttribute('aria-pressed', 'false');
  stopIntro();
}

function ready() {
  leaveBearerView();
  resetPaint();
  kitInstalled = true;
  const gltf = viewer.originalGltfJson;
  const data = gltf.scenes[gltf.scene ?? 0].extras;
  views.driver.target = data?.cabin_furniture?.driver_target_m;
  views['front-rows'].target = data?.cabin_furniture?.front_rows_target_m;
  views.wheelhouse.target = data?.cabin_furniture?.front_wheelhouse_target_m;
  views.lounge.target = data?.cabin_furniture?.lounge_target_m;
  views.rear.target = data?.cabin_furniture?.rear_target_m;
  views.entry.target = data?.entry_door?.target_m;
  views.stepwell.target = data?.entry_door?.section_target_m;
  openings?.dispose();
  openings = data?.opening_clips && openingControls(viewer, document.querySelector('#openings'), data.opening_clips);
  views.front.target = data?.earl_exterior?.front_target_m;
  views.aft.target = data?.earl_exterior?.aft_target_m;
  views['front-badge'].target = data?.earl_exterior?.front_badge_target_m;
  views.badge.target = data?.earl_exterior?.badge_target_m;
  views['rear-channel'].target = data?.undercarriage?.rear_target_m;
  views.engine.target = data?.engine_bay?.target_m;
  views.underbody.target = data?.storage_bay?.target_m;
  views.rack.target = data?.sub_rack?.target_m;
  views['front-portal'].target = data?.corner_supports?.front_target_m ?? data?.front_portal?.target_m;
  const corners = data?.corner_supports;
  views['front-supports'].target = data?.bumper_returns?.front_target_m;
  views['rear-supports'].target = data?.bumper_returns?.rear_target_m ?? (corners && data?.undercarriage?.rear_target_m);
  views['corner-angles'].target = corners?.front_target_m?.map((v,i) => (v+corners.rear_target_m[i])/2);
  views.dancefloor.target = data?.seam_truss?.target_m;
  views.driving.target = data?.rail_station_design && views.dancefloor.target;
  views['cabin-bearer'].target = corners?.cabin_target_m && views['corner-angles'].target;
  if (data?.shoulder_rails) {
    const rail = data.shoulder_rails;
    installFooters(viewer);
    const target = data.seam_truss.target_m;
    // Keep the old entry points usable for saved model links.
    Object.assign(views['corner-angles'], {skeleton:false, frame:true, steelOnly:true, target, orbit:'-19deg 82deg 15.2m'});
    Object.assign(views['front-supports'], {pickup:false, frame:true, steelOnly:true, target:rail.front_target_m, orbit:'-155deg 86deg 4.5m'});
    Object.assign(views['rear-supports'], {pickup:false, frame:true, steelOnly:true, target:rail.rear_target_m, orbit:'28deg 83deg 4.0m'});
    Object.assign(views['front-portal'], {frame:true, steelOnly:true, target:[stations[7].x,2.91,1.14], orbit:'24deg 81deg 1.45m'});
    views['cabin-bearer'].target = target;
  }
  const study = data?.flame_study;
  const flameMaterials = new Set(study?.materials);
  views['flame-effects'].target = study?.target_m;
  const camera = study?.cockpit_camera;
  views['flame-stop'].target = camera?.target_m ?? study?.controls.driver;
  if (camera) {
    views['flame-stop'].orbit = camera.azimuth_deg+'deg '+camera.polar_deg+'deg '+camera.radius_m+'m';
    views['flame-stop'].fov = camera.fov_deg+'deg';
  }
  views.generator.target = data?.generator_hoist?.target_m;
  if (data?.survey_stations_world_x_m) {
    const [front,,,rear] = data.survey_stations_world_x_m;
    views.passenger.target = [(front+rear)/2,1.5,0];
    views.earl.target = [(front+rear)/2,1.55,0];
  }
  // The booth, mixer and couch are visible in every inspection view.
  materials = viewer.model.materials.filter(m => m.isLoaded && !m.name.startsWith('Workshop_equipment_DJ_')).map(material => ({
    material, color: [...material.pbrMetallicRoughness.baseColorFactor], mode: material.getAlphaMode(),
    flame: flameMaterials.has(material.name),
    bumper: material.name.startsWith('Workshop_bus_Bumper_'),
    cornerStudy: /^(Workshop_bus_(?:Chassis_|Wheel_)|Workshop_deckframe_(?:Corner15|Rail16)_fixed_|Workshop_deckframe_SeamTruss_fixed_hot pink$)/.test(material.name),
    deckSteel: /^(?:Workshop_deckframe_|Workshop_equipment_Rev12_event_guard$)/.test(material.name),
    frameStudy: /^(Workshop_bus_|Workshop_(?:deck|deckframe|rails)_(?:Corner15|SeamTruss|Shoulder21|Rail16|Rev12)_|Workshop_mounts_Field10_)/.test(material.name),
    folded: /_folded_/.test(material.name), event: /_event_/.test(material.name),
    stepwell: /^Workshop_bus_(Chassis_|Entry_(rubber|aluminum)$)/.test(material.name),
    underbody: /^Workshop_bus_(Chassis|Bay|Wheel|Engine)_/.test(material.name),
    donor: material.name.startsWith('Workshop_bus_'), sheet: material.name.startsWith('Panel_'),
    // The exported GLB starts with its folded meshes masked out.
    hidden: /_folded_/.test(material.name)
  }));
  for (const [key, view] of Object.entries(views)) view.button.hidden = key !== 'whole' && !view.target;
  status.hidden = true;
  controls.hidden = false;
  const key = location.hash.slice(1);
  const labels = {'bow-footers':'corner-angles','footer-detail':'front-portal','shoulder-rails':'corner-angles','front-overhang':'front-supports',
    'rear-overhang':'rear-supports','rivet-detail':'front-portal','steel':'cabin-bearer'};
  const requested = Object.hasOwn(labels, key) ? labels[key] : key;
  selectView(Object.hasOwn(views, requested) && !views[requested].button.hidden ? requested : 'whole');
}

for (const [key, {button}] of Object.entries(views)) button.addEventListener('click', () => selectView(key));
viewer.addEventListener('load', ready);
viewer.addEventListener('error', () => {
  leaveBearerView();
  resetPaint();
  openings?.dispose();
  openings = undefined;
  materials = [];
  document.querySelector('#openings').hidden = true;
  morePanel.hidePopover();
  controls.hidden = true;
  status.hidden = false;
  const retry = document.createElement('a');
  retry.href = location.href;
  retry.textContent = 'Reload';
  retry.addEventListener('click', event => { event.preventDefault(); location.reload(); });
  status.replaceChildren('The 3D model could not load. ', retry);
});
if (viewer.loaded) ready();
