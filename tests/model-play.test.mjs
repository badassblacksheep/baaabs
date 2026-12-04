import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

const site = new URL('../site/', import.meta.url);
const read = path => readFileSync(new URL(path, site), 'utf8');
test('the standalone viewer uses the active release and the local viewer bundle', () => {
  const release = JSON.parse(read('assets/vehicle-release.json'));
  const html = read('model/index.html');
  assert.ok(html.includes('src="/assets/models/'+release.glb+'?v='+release.assetVersion+'"'));
  assert.match(html, /assets\/vendor\/model-viewer-/);
  assert.match(read('the_build.html'), /href="\/model\/"/);
});

test('the rack deep link reveals the cradle, and Whole sheep restores the materials and camera', () => {
  function control() {
    return {addEventListener(event, callback) { this[event] = callback; },
      setAttribute(key, value) { this[key] = value; }};
  }
  const color = [.04, .04, .04, 1];
  const panel = {isLoaded: true, name: 'Panel_B-D-001', getAlphaMode: () => 'MASK',
    setAlphaMode(mode) { this.mode = mode; },
    pbrMetallicRoughness: {baseColorFactor: color, setBaseColorFactor(value) { this.baseColorFactor = value; }}};
  const part = name => ({...panel, name, pbrMetallicRoughness: {...panel.pbrMetallicRoughness}});
  const rail = part('Workshop_bus_Chassis_painted_steel');
  const steps = part('Workshop_bus_Entry_rubber');
  const sideSheet = part('Workshop_bus_Entry_steel');
  const bay = part('Workshop_bus_Bay_corrugated_floor');
  const engine = part('Workshop_bus_Engine_core');
  const wheel = part('Workshop_bus_Wheel_tire');
  const skin = part('Workshop_bus_Shop_photographs');
  const viewer = Object.assign(control(), {jumpCameraToGoal() {}, getAttribute: () => 'home orbit', model: {materials: [panel, rail, steps, sideSheet, bay, wheel, engine, skin]},
    originalGltfJson: {scenes: [{extras: {entry_door: {section_target_m:[-5.4,.77,-.73]}, earl_exterior: {front_target_m:[-6,1.65,0],aft_target_m:[4.6,1.7,0],badge_target_m:[4.7,1.4,.02],front_badge_target_m:[-6.1,1.1,.02]}, engine_bay: {target_m:[3.7,.52,-.2]}, cabin_furniture: {driver_target_m: [-5.4,1.7,.5], rear_target_m: [4,1.6,0]}, survey_stations_world_x_m: [-6,-4,2,4.7], storage_bay: {target_m: [-.3,.7,0]}, generator_hoist: {target_m:[1,1.5,-1.7]}, sub_rack: {target_m: [-1, 2, 1.5]}}}]}});
  const elements = {'#earl': viewer, '#front': control(), '#aft': control(), '#badge': control(), '#front-badge': control(), '#passenger': control(), nav: control(), '#status': control(), '#rack': control(), '#whole': control(), '#donor': control(), '#generator': control(), '#entry': control(), '#stepwell': control(), '#driver': control(), '#rear': control(), '#engine': control(), '#underbody': control()};
  runInNewContext(read('model/view.mjs').replace(/^import .*;$/m, ''), {document: {querySelector: key => elements[key]}, location: {hash: '#rack'}, window: {}});
  viewer.load();
  assert.equal(viewer.cameraTarget, '-1m 2m 1.5m');
  assert.equal(panel.mode, 'BLEND');
  assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3], 0);
  elements['#generator'].click();
  assert.equal(viewer.cameraTarget,'1m 1.5m -1.7m');
  elements['#donor'].click();
  assert.equal(panel.mode,'BLEND');
  assert.equal(elements['#donor']['aria-pressed'],'true');
  for (const [id, target] of [['driver','-5.4m 1.7m 0.5m'], ['rear','4m 1.6m 0m']]) {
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
  elements['#engine'].click();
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
  assert.equal(panel.mode, 'MASK');
  assert.deepEqual([...panel.pbrMetallicRoughness.baseColorFactor], color);
});
