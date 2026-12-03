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
  const viewer = Object.assign(control(), {getAttribute: () => 'home orbit', model: {materials: [panel]},
    originalGltfJson: {scenes: [{extras: {sub_rack: {target_m: [-1, 2, 1.5]}}}]}});
  const elements = {'#earl': viewer, nav: control(), '#status': control(), '#rack': control(), '#whole': control()};
  runInNewContext(read('model/view.mjs'), {document: {querySelector: key => elements[key]}, location: {hash: '#rack'}, window: {}});
  viewer.load();
  assert.equal(viewer.cameraTarget, '-1m 2m 1.5m');
  assert.equal(panel.mode, 'BLEND');
  assert.equal(panel.pbrMetallicRoughness.baseColorFactor[3], 0);
  elements['#whole'].click();
  assert.equal(viewer.cameraOrbit, 'home orbit');
  assert.equal(panel.mode, 'MASK');
  assert.deepEqual([...panel.pbrMetallicRoughness.baseColorFactor], color);
});
