import {stations,footer} from '../site/model/bow-footers.mjs';
import {shown} from '../site/dancefloor/parts.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

const site = new URL('../site/', import.meta.url);
const read = path => readFileSync(new URL(path, site), 'utf8');
test('the standalone viewer uses the active release and the local viewer bundle', () => {
  const release = JSON.parse(read('assets/vehicle-release.json'));
  const html = read('model/index.html');
  assert.ok(html.includes('src="/assets/models/'+release.glb.replace('.glb','-web.glb')+'?v='+release.assetVersion+'&amp;fe='+release.flameEffectStudy+'"'));
  assert.match(html, /assets\/vendor\/model-viewer-/);
  assert.match(read('the_build.html'), /href="\/model\/"/);
});

test('the rack deep link reveals the cradle, and the baaabs view restores the assembly with glossy Earl', () => {
  function control() {
    return {dataset: {}, dispatchEvent() {}, addEventListener(event, callback) { this[event] = callback; },
      setAttribute(key, value) { this[key] = value; }};
  }
  const color = [.04, .04, .04, 1];
  const panel = {isLoaded: true, name: 'Panel_B-D-001', getAlphaMode: () => 'MASK',
    setAlphaMode(mode) { this.mode = mode; },
    pbrMetallicRoughness: {baseColorFactor: color, setBaseColorFactor(value) { this.baseColorFactor = value; }}};
  const part = name => ({...panel, name, pbrMetallicRoughness: {...panel.pbrMetallicRoughness}});
  const dj = ['Console', 'Controls', 'Platter', 'Lounge'].map(name => part('Workshop_equipment_DJ_' + name));
  const stop = part('Workshop_equipment_event_Stop case');
  const mast = part('Workshop_equipment_Chrome_EXHAUST-D');
  const rail = part('Workshop_bus_Chassis_painted_steel');
  const web = part('Workshop_deckframe_SeamTruss_fixed_electric lime');
  const steps = part('Workshop_bus_Entry_rubber');
  const sideSheet = part('Workshop_bus_Entry_steel');
  const bay = part('Workshop_bus_Bay_corrugated_floor');
  const engine = part('Workshop_bus_Engine_core');
  const angle = part('Workshop_deckframe_Corner15_fixed_hot pink');
  const wheel = part('Workshop_bus_Wheel_tire');
  const skin = part('Workshop_bus_Shop_photographs');
  const foldedWing = part('Workshop_deck_Rev12_folded_plywood');
  foldedWing.pbrMetallicRoughness.baseColorFactor = [.1,.1,.1,0];
  const fixedBoard = part('Workshop_deck_Rev12_fixed_plywood');
  const openFrame = part('Workshop_deckframe_SeamTruss_event_hot pink');
  const foldedFrame = part('Workshop_deckframe_SeamTruss_folded_hot pink');
  foldedFrame.pbrMetallicRoughness.baseColorFactor = [.1,.1,.1,0];
  const openWing = part('Workshop_deck_Rev12_event_plywood');
  const viewer = Object.assign(control(), {jumpCameraToGoal() {}, getAttribute: () => 'home orbit', model: {materials: [stop, mast, foldedWing, openWing, fixedBoard, openFrame, foldedFrame, panel, ...dj, web, angle, rail, steps, sideSheet, bay, wheel, engine, skin]},
    originalGltfJson: {scenes: [{extras: {flame_study: {target_m:[6,5,0],controls:{driver:[-5,1.8,1]},materials:[stop.name,mast.name]}, rail_station_design: 'rail-16', bumper_returns: {front_target_m:[-5.9,.6,.4],rear_target_m:[4.6,.6,.6]}, corner_supports: {cabin_target_m:[-.5,2.4,0],front_target_m:[-5.6,2.1,0],rear_target_m:[4.7,.55,0]}, seam_truss: {target_m:[-.7,3.4,0]}, entry_door: {section_target_m:[-5.4,.77,-.73]}, earl_exterior: {front_target_m:[-6,1.65,0],aft_target_m:[4.6,1.7,0],badge_target_m:[4.7,1.4,.02],front_badge_target_m:[-6.1,1.1,.02]}, undercarriage: {rear_target_m:[4.5,.4,0]}, engine_bay: {target_m:[3.7,.52,-.2]}, cabin_furniture: {front_rows_target_m:[-4,1.7,0], front_wheelhouse_target_m:[-4,1.3,.74], lounge_target_m:[1.6,1.65,0], driver_target_m: [-5.4,1.7,.5], rear_target_m: [4,1.6,0]}, survey_stations_world_x_m: [-6,-4,2,4.7], storage_bay: {target_m: [-.3,.7,0]}, generator_hoist: {target_m:[1,1.5,-1.7]}, sub_rack: {target_m: [-1, 2, 1.5]}}}]}});
  const paintButton = control();
  const morePanel = {open: true, hidePopover() { this.open = false; }};
  const moreToggle = control();
  const finish = {show(on) { this.on = on; }, dispose() { this.on = false; }};
  let plays = 0;
  const elements = {'#more-panel': morePanel, '#more-toggle': moreToggle, '#paint-black': paintButton, '#openings': control(), '#earl': viewer, '#front': control(), '#aft': control(), '#badge': control(), '#front-badge': control(), '#passenger': control(), nav: control(), '#status': control(), '#rack': control(), '#whole': control(), '#donor': control(), '#generator': control(), '#flame-effects': control(), '#flame-stop': control(), '#dancefloor': control(), '#driving': control(), '#cabin-bearer': control(), '#front-portal': control(), '#entry': control(), '#stepwell': control(), '#driver': control(), '#front-rows': control(), '#wheelhouse': control(), '#lounge': control(), '#rear': control(), '#corner-angles': control(), '#front-supports': control(), '#rear-supports': control(), '#rear-channel': control(), '#engine': control(), '#underbody': control()};
  const location = {hash: '#rack'};
  let bearerKeys = 0;
  runInNewContext(read('model/view.mjs').replace(/^import .*;$/gm, ''), {stations, installFooters: instance => assert.equal(instance,viewer), document: {querySelector: key => elements[key]}, Event, location, window: control(),
    showBearerSteel() { bearerKeys++; return () => { bearerKeys--; }; },
    earlFinish: () => finish, playIntro: () => ++plays, stopIntro() {}});
  assert.match(read('model/index.html'), /id="paint-black"[^>]*hidden>Paint it Black</);
  viewer.load();
  assert.equal(viewer.cameraTarget, '-1m 2m 1.5m');
  assert.equal(panel.mode, 'BLEND');
  assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3], 0);
  assert.equal(moreToggle['data-detail'], 'true');
  assert.equal(morePanel.open, false);
  morePanel.open = true;
  for (const id of ['#flame-effects', '#flame-stop', '#donor', '#driving', '#whole']) {
    elements[id].click();
    const visible = ['#flame-effects', '#flame-stop', '#whole'].includes(id);
    for (const item of [stop, mast]) assert.equal(item.pbrMetallicRoughness.baseColorFactor[3], visible ? 1 : 0, id);
  }
  for (const [mode, alpha] of [['#whole',1], ['#donor',0], ['#flame-stop',1], ['#driving',0]]) {
    elements[mode].click();
    elements['#driver'].click();
    assert.equal(stop.pbrMetallicRoughness.baseColorFactor[3],alpha,mode+' cockpit');
  }
  elements['#front-portal'].click();
  assert.equal(viewer.cameraTarget, '-5.6m 2.1m 0m');
  assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3],0);
  assert.equal(web.pbrMetallicRoughness.baseColorFactor[3],1);
  elements['#corner-angles'].click();
  assert.equal(angle.pbrMetallicRoughness.baseColorFactor[3],1);
  assert.equal(rail.pbrMetallicRoughness.baseColorFactor[3],1);
  assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],0);
  assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3],0);
  elements['#front-supports'].click();
  assert.equal(viewer.cameraTarget,'-5.9m 0.6m 0.4m');
  elements['#rear-supports'].click();
  assert.equal(viewer.cameraTarget,'4.6m 0.6m 0.6m');
  for (const part of [angle, rail, engine]) assert.equal(part.pbrMetallicRoughness.baseColorFactor[3],1);
  assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],0);
  elements['#dancefloor'].click();
  assert.equal(viewer.cameraTarget,'-0.7m 3.4m 0m');
  assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3],0);
  assert.equal(web.pbrMetallicRoughness.baseColorFactor[3],1);
  assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],1);
  elements['#driving'].click();
  assert.equal(foldedWing.pbrMetallicRoughness.baseColorFactor[3],1);
  assert.equal(openWing.pbrMetallicRoughness.baseColorFactor[3],0);
  elements['#cabin-bearer'].click();
  elements['#cabin-bearer'].click();
  assert.equal(bearerKeys, 1);
  for (const p of [angle,rail,web,openFrame]) assert.equal(p.pbrMetallicRoughness.baseColorFactor[3],1);
  for (const p of [skin,panel,fixedBoard,openWing,foldedWing,foldedFrame]) assert.equal(p.pbrMetallicRoughness.baseColorFactor[3],0);
  elements['#dancefloor'].click();
  assert.equal(bearerKeys, 0);
  assert.equal(foldedWing.pbrMetallicRoughness.baseColorFactor[3],0);
  assert.equal(openWing.pbrMetallicRoughness.baseColorFactor[3],1);
  elements['#generator'].click();
  assert.equal(morePanel.open, false);
  assert.equal(viewer.cameraTarget,'1m 1.5m -1.7m');
  assert.ok(paintButton.hidden);
  elements['#donor'].click();
  assert.equal(paintButton.hidden, false);
  assert.equal(moreToggle['data-detail'], 'false');
  paintButton.click();
  assert.equal(finish.on, true);
  assert.equal(plays, 1);
  assert.equal(paintButton['aria-pressed'], 'true');
  assert.equal(panel.mode,'BLEND');
  assert.equal(elements['#donor']['aria-pressed'],'true');
  for (const [id, target] of [['driver','-5.4m 1.7m 0.5m'], ['rear','4m 1.6m 0m'], ['front-rows','-4m 1.7m 0m'], ['wheelhouse','-4m 1.3m 0.74m'], ['lounge','1.6m 1.65m 0m']]) {
    elements['#'+id].click();
    assert.equal(viewer.cameraTarget, target);
    assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3], 0);
    assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3], 1);
  }
  for (const [id, target] of [['front','-6m 1.65m 0m'],['aft','4.6m 1.7m 0m'],['badge','4.7m 1.4m 0.02m'],['front-badge','-6.1m 1.1m 0.02m'],['passenger','-0.6499999999999999m 1.5m 0m']]) {
    elements['#'+id].click();
    assert.equal(viewer.cameraTarget,target);
    assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3],0);
    assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],1);
  }
  assert.equal(finish.on, true);
  assert.ok(paintButton.hidden);
  elements['#rear-channel'].click();
  assert.equal(viewer.cameraTarget,'4.5m 0.4m 0m');
  assert.equal(rail.pbrMetallicRoughness.baseColorFactor[3],1);
  elements['#engine'].click();
  assert.equal(finish.on, false);
  assert.equal(viewer.cameraTarget,'3.7m 0.52m -0.2m');
  assert.equal(engine.pbrMetallicRoughness.baseColorFactor[3],1);
  assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],0);
  elements['#stepwell'].click();
  assert.equal(viewer.cameraTarget, '-5.4m 0.77m -0.73m');
  for (const material of [rail, steps]) assert.equal(material.pbrMetallicRoughness.baseColorFactor[3], 1);
  for (const material of [sideSheet, skin, bay]) assert.equal(material.pbrMetallicRoughness.baseColorFactor[3], 0);
  elements['#underbody'].click();
  assert.equal(viewer.cameraTarget,'-0.3m 0.7m 0m');
  for (const part of [rail,bay,wheel,engine]) assert.equal(part.pbrMetallicRoughness.baseColorFactor[3],1);
  assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],0);
  assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3],0);
  elements['#whole'].click();
  assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],1);
  assert.equal(viewer.cameraOrbit, 'home orbit');
  assert.equal(finish.on, true);
  elements['#donor'].click();
  assert.equal(finish.on, true);
  paintButton.click();
  assert.equal(finish.on, false);
  assert.equal(plays, 1);
  assert.equal(paintButton['aria-pressed'], 'false');
  elements['#whole'].click();
  assert.equal(finish.on, true);
  assert.equal(panel.mode, 'MASK');
  assert.deepEqual([...panel.pbrMetallicRoughness.baseColorFactor], color);
  location.hash = '';
  viewer.load();
  assert.equal(elements['#whole']['aria-pressed'], 'true');
  assert.equal(finish.on, true);
  assert.equal(plays, 1);
  elements['#donor'].click();
  assert.equal(finish.on, false);
  assert.equal(paintButton['aria-pressed'], 'false');
  location.hash = '#earl';
  viewer.load();
  assert.equal(elements['#donor']['aria-pressed'], 'true');
  assert.equal(paintButton['aria-pressed'], 'false');
  assert.equal(finish.on, false);
  assert.equal(plays, 1);
  // Simulate a freshly loaded Rev 21 GLB, not the preceding Earl-only pose.
  const shoe = part('Workshop_deckframe_Shoulder21_fixed_electric teal');
  viewer.model.materials.push(shoe);
  const railStudy = viewer.originalGltfJson.scenes[0].extras;
  delete railStudy.corner_supports;
  delete railStudy.bumper_returns;
  railStudy.shoulder_rails = {front_target_m:[-5,3,-1],rear_target_m:[4,3,1],detail_target_m:[-4,3,1]};
  for (const [hash,button,target] of [
    ['shoulder-rails','corner-angles',railStudy.seam_truss.target_m],
    ['front-overhang','front-supports',railStudy.shoulder_rails.front_target_m],
    ['rear-overhang','rear-supports',railStudy.shoulder_rails.rear_target_m],
    ['rivet-detail','front-portal',[stations[7].x,2.91,1.14]],
    ['footer-detail','front-portal',[stations[7].x,2.91,1.14]],
    ['bow-footers','corner-angles',railStudy.seam_truss.target_m],
  ]) {
    for (const piece of [shoe,web,skin,fixedBoard]) piece.pbrMetallicRoughness.baseColorFactor = [...color];
    location.hash = '#'+hash;
    viewer.load();
    assert.equal(elements['#'+button]['aria-pressed'],'true');
    assert.equal(viewer.cameraTarget,target.map(v=>v+'m').join(' '));
    assert.equal(shoe.pbrMetallicRoughness.baseColorFactor[3],1);
    assert.equal(fixedBoard.pbrMetallicRoughness.baseColorFactor[3],0);
    assert.equal(web.pbrMetallicRoughness.baseColorFactor[3],1);
    assert.equal(skin.pbrMetallicRoughness.baseColorFactor[3],1);
  }
  const visibleDJ = () => {
    for (const material of dj) assert.equal(material.pbrMetallicRoughness.baseColorFactor[3], 1, material.name);
  };
  visibleDJ();
  location.hash = '#cabin-bearer';
  viewer.load();
  assert.equal(bearerKeys, 1);
  for (const key of Object.keys(elements).filter(key => elements[key]['aria-pressed'] !== undefined && key !== '#paint-black')) {
    elements[key].click();
    visibleDJ();
  }
});

test('the model dock keeps only two primary views and a native light-dismiss More popover', () => {
  const html = read('model/index.html');
  const nav = html.match(/<nav[^>]*>([\s\S]*?)<\/nav>/)[1];
  const primary = nav.split('<div id="more-panel"')[0];
  assert.deepEqual([...primary.matchAll(/<button[^>]*id="([^"]+)"/g)].map(m => m[1]), ['whole', 'donor', 'more-toggle']);
  assert.match(nav, /popovertarget="more-panel"/);
  assert.match(nav, /id="more-panel" popover="auto"/);
  for (const group of ['Exterior', 'Interior', 'Underside', 'Equipment']) assert.ok(nav.includes('<h2>'+group+'</h2>'));
  assert.ok(nav.indexOf('id="openings"') > nav.indexOf('id="more-panel"'));
});

test('More can open and close the windows and storage bays from the default and interior views', () => {
  const buttons = ['entry', 'windows', 'exits', 'bays'].map(group => ({
    dataset: {group, open: 'Open', close: 'Close'}
  }));
  const panel = {querySelectorAll: () => buttons};
  const clips = new Map(buttons.map(({dataset: {group}}) => [group, {name: group, duration: 1}]));
  const actions = new Map();
  class Mixer {
    clipAction(clip) {
      const action = {play() {}, time: 0};
      actions.set(clip.name, action);
      return action;
    }
    update() {}
    stopAllAction() {}
  }
  const scene = {mixer: new Mixer(), animationsByName: clips, queueShadowRender() {}, queueRender() {}};
  const env = {slot: () => scene, matchMedia: () => ({matches: true}), performance, cancelAnimationFrame() {}};
  const create = runInNewContext(read('model/openings.mjs').replace(/^import .*;$/m, '')
    .replace('export function openingControls', 'function openingControls')+'\nopeningControls', env);
  const controls = create({}, panel, Object.fromEntries([...clips.keys()].map(k => [k, k])));
  const shared = buttons.filter(b => ['windows', 'bays'].includes(b.dataset.group));
  controls.view('whole');
  assert.equal(panel.hidden, false);
  for (const button of shared) {
    assert.equal(button.hidden, false);
    button.onclick();
    assert.equal(actions.get(button.dataset.group).time, 1);
  }
  controls.view('lounge');
  for (const button of shared) {
    assert.equal(button.hidden, false);
    assert.equal(button.textContent, 'Close');
    button.onclick();
    assert.equal(actions.get(button.dataset.group).time, 0);
    button.onclick();
  }
  controls.view('whole');
  for (const button of shared) {
    assert.equal(button.hidden, false);
    assert.equal(actions.get(button.dataset.group).time, 0);
  }
  controls.dispose();
});

test('Phase 1 shows disjoint Party and Road poses and 15 pairs of provisional footers', () => {
  assert.equal(stations.filter(s=>s.end).length,2);
  assert.equal(stations.filter(s=>!s.end).length,13);
  assert.equal(new Set(stations.map(s=>s.id)).size,15);
  for(const station of stations){
    assert.equal(station.measured,false);
    for(const sign of [1,-1]){
      const p=footer(station,sign);
      assert.equal(p.length,84*9);
      assert.ok(p.every(Number.isFinite));
      assert.ok(p.every((n,i)=>i%3!==2||sign*n>0));
    }
  }
  for(const road of [true,false]) for(const workshop of [true,false]){
    assert.equal(shown('Panel_01',road,workshop),false);
    assert.equal(shown('Workshop_bus_Exterior_enamel',road,workshop),!workshop);
    assert.equal(shown('Workshop_deckframe_Shoulder21_fixed_joint',road,workshop),true);
    assert.equal(shown('Workshop_deckframe_Rail16_folded_hot pink',road,workshop),road);
    assert.equal(shown('Workshop_equipment_Rev12_event_guard',road,workshop),!road);
  }
});
