import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {gunzipSync} from 'node:zlib';

const resource = name => readFileSync(new URL('../site/assets/' + name, import.meta.url));

test('homepage geometry carries both eye channels, selectable skin and registered Earl photograph UVs', () => {
  const modes = new Set(), photoUVs = new Set(), panelUVs = new Set();
  for (const group of ['shell', 'details']) {
    const bytes = gunzipSync(resource('home-model/' + group + '.mesh'));
    let offset = 0;
    while (offset < bytes.length) {
      const vertices = bytes.readUInt32LE(offset), indices = bytes.readUInt32LE(offset + 4);
      offset += 8;
      for (let j = 0; j < vertices; j++) {
        const vertex = offset + j * 14, mode = bytes[vertex + 9];
        modes.add(mode);
        if (mode === 5) panelUVs.add(bytes.readUInt32LE(vertex + 10));
        if (mode === 9) photoUVs.add(bytes.readUInt32LE(vertex + 10));
      }
      offset += 14 * vertices + 2 * indices;
    }
    assert.equal(offset, bytes.length);
  }
  assert.deepEqual([...modes].sort((a,b)=>a-b), [0,1,2,5,6,7,8,9,10,11,12]);
  assert.ok(photoUVs.size > 100);
  assert.ok(panelUVs.size > 100, "panel geometry must carry developed repeat coordinates");
  const model = resource('models/earl-animated-eyes.glb'), jsonSize = model.readUInt32LE(12);
  const doc = JSON.parse(model.subarray(20, 20 + jsonSize));
  const photo = doc.images.find(image => image.name === 'Earl-atlas');
  const view = doc.bufferViews[photo.bufferView], start = 28 + jsonSize + view.byteOffset;
  assert.deepEqual(resource('home-model/earl-photo.jpg'), model.subarray(start, start + view.byteLength));
});

test('homepage and driving meshes include the revised sheet boundaries', () => {
  const surface = new Set(), solid = new Set(), driving = new Set();
  for (const group of ['shell','details']) {
    const mesh = gunzipSync(resource('home-model/' + group + '.mesh'));
    for (let offset = 0; offset < mesh.length;) {
      const count = mesh.readUInt32LE(offset), indices = mesh.readUInt32LE(offset + 4);
      offset += 8;
      for (let j = 0; j < count; j++) {
        const row = offset + 14*j;
        const set = mesh[row+9] === 5 ? surface : mesh[row+9] === 6 ? solid : null;
        set?.add([0,2,4].map(k => mesh.readInt16LE(row+k)).join(','));
      }
      offset += count*14 + indices*2;
    }
  }
  const vehicle = gunzipSync(readFileSync(new URL('../site/test-drive/drive-model.mesh',import.meta.url)));
  for (let pos = 24; pos < vehicle.length; pos += 24) {
    driving.add([0,4,8].map(k => Math.round(1000*vehicle.readFloatLE(pos+k))).join(','));
  }
  const plan = JSON.parse(resource('earl-panel-layout.json'));
  assert.equal(plan.pieces.length,plan.panel_count);
  let verified = 0;
  function near(set,x,y,z) {
    // Web and game use independent quantization steps of 1 mm and 0.1 mm.
    for (const dx of [0,1,-1]) for (const dy of [0,1,-1]) for (const dz of [0,1,-1]) {
      if (set.has([x+dx,y+dy,z+dz].join(','))) return true;
    }
    return false;
  }
  for (const sheet of plan.pieces) for (const [x,y,z] of [...sheet.vertices_m, ...sheet.holes_m.flat()]) {
    const pt = [x,z,-y].map(v => Math.round(1000*v));
    assert.ok(near(sheet.id.startsWith('K-') ? solid : surface,...pt), sheet.id+' absent from homepage at '+pt);
    assert.ok(near(driving,...pt), sheet.id+' absent from game at '+pt);
    verified++;
  }
  assert.ok(verified > 100);
});

test('compact panel shader centers complete rows on 48-inch stock and respects configured margins', async () => {
  const {panelPunchDimensions} = await import('../site/assets/panel-skin.mjs');
  const spec = JSON.parse(resource('panel-skin.json'));
  const inch = .0254;
  const {pitch,rowStep,radius,firstCenter,lastRow} = panelPunchDimensions(spec);
  assert.equal(pitch,11/16*inch);
  assert.equal(radius,1/4*inch);
  assert.equal(rowStep,pitch*Math.sqrt(3)/2);
  assert.equal(lastRow,79);
  assert.ok(Math.abs(firstCenter - (48*inch - (firstCenter + lastRow*rowStep))) < 1e-12);
  const trimmed = panelPunchDimensions({...spec,stock:{...spec.stock,sideMarginInches:1}});
  assert.ok(trimmed.firstCenter - radius >= inch && trimmed.lastRow < lastRow);
});


test('black Earl uses the same coating in both viewers and the workshop loads it silently', async () => {
  const {spec, rimColor, photoMask} = await import('../site/model/paint/coating.mjs');
  assert.equal(spec.rimSrgb, '#ff80ba');
  assert.match(rimColor, /^vec3\(1\.000000,/);
  assert.ok(photoMask.includes('earlYellow'));
  const workshop = readFileSync(new URL('../site/the_build.html',import.meta.url),'utf8');
  assert.match(workshop,/finish = earlFinish\(model\)/);
  assert.match(workshop,/model.addEventListener\('load', paintWorkshopEarl\)/);
  assert.doesNotMatch(workshop,/playIntro/);
  const home = resource('home-model/viewer.js').toString();
  assert.match(home,/from '..\/..\/model\/paint\/coating.mjs\?v=/);
});
