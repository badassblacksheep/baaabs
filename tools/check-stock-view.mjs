// Exercise the deployed viewer and its real WebGL program with the runner's Chrome.
// Usage: node tools/check-stock-view.mjs .generated-models
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createReadStream} from 'node:fs';
import {mkdtemp, rm, stat} from 'node:fs/promises';
import {createServer} from 'node:http';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {setTimeout as sleep} from 'node:timers/promises';

const site = fileURLToPath(new URL('../site/', import.meta.url));
const models = path.resolve(process.argv[2] || '.generated-models');
const served = new Set();
const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://localhost');
    const name = url.pathname.endsWith('/') ? url.pathname + 'index.html' : url.pathname;
    const candidates = [];
    if (name.startsWith('/assets/models/')) candidates.push(path.join(models, name.slice('/assets/models/'.length)));
    candidates.push(path.join(site, name));
    for (const file of candidates) {
      if (!(await stat(file).catch(() => null))?.isFile()) continue;
      const mime = {'.mjs':'text/javascript', '.js':'text/javascript', '.html':'text/html', '.css':'text/css',
        '.json':'application/json', '.glb':'model/gltf-binary', '.svg':'image/svg+xml'}[path.extname(file)] || 'application/octet-stream';
      res.setHeader('Content-Type', mime);
      res.setHeader('Content-Length', (await stat(file)).size);
      const stream = createReadStream(file);
      res.on('close', () => stream.destroy());
      stream.pipe(res);
      served.add(name);
      return;
    }
    res.writeHead(404).end();
  } catch {
    res.writeHead(500).end();
  }
});
await new Promise((resolve, reject) => server.once('error', reject).listen(0, '127.0.0.1', resolve));
const profile = await mkdtemp(path.join(tmpdir(), 'baaabs-stock-view-'));
const chrome = spawn(process.env.CHROME_BIN || 'google-chrome', ['--headless', '--no-sandbox', '--disable-dev-shm-usage',
  '--no-first-run', '--no-default-browser-check', '--use-gl=angle', '--use-angle=swiftshader',
  '--enable-unsafe-swiftshader', '--window-size=800,600', '--remote-debugging-pipe', '--user-data-dir='+profile],
  {stdio:['ignore','ignore','pipe','pipe','pipe']});
const stopped = new Promise(resolve => chrome.once('exit', resolve).once('error', resolve));
let sequence = 0, remainder = '', closed = false, stderr = '';
const pending = new Map(), shaderErrors = [];
chrome.stderr.on('data', chunk => {stderr = (stderr + chunk).slice(-1600);});
chrome.stdio[4].setEncoding('utf8');
chrome.stdio[4].on('data', chunk => {
  remainder += chunk;
  let end;
  while ((end = remainder.indexOf('\0')) >= 0) {
    const packet = JSON.parse(remainder.slice(0, end));
    remainder = remainder.slice(end + 1);
    if (pending.has(packet.id)) {
      const {resolve, reject} = pending.get(packet.id);
      pending.delete(packet.id);
      if (packet.error) reject(Error(packet.error.message)); else resolve(packet.result);
    } else if (packet.method === 'Runtime.consoleAPICalled') {
      const message = packet.params.args.map(a => a.value || a.description || '').join(' ');
      if (/THREE.WebGLProgram: Shader Error|Could not (load the physical cut|attach the panel stock viewer)/.test(message)) {
        shaderErrors.push(message);
      }
    }
  }
});
stopped.then(() => {
  closed = true;
  for (const {reject} of pending.values()) reject(Error('Chrome exited. ' + stderr));
  pending.clear();
});
chrome.stdio[3].on('error', () => {});
function call(method, params = {}, sessionId) {
  if (closed) return Promise.reject(Error('Chrome exited. ' + stderr));
  const id = ++sequence;
  return new Promise((resolve, reject) => {
    pending.set(id, {resolve, reject});
    chrome.stdio[3].write(JSON.stringify({id, method, params, sessionId}) + '\0');
  });
}
const timeout = setTimeout(() => chrome.kill('SIGKILL'), 320000);
try {
  const {targetId} = await call('Target.createTarget', {url:'about:blank'});
  const {sessionId} = await call('Target.attachToTarget', {targetId, flatten:true});
  const cdp = (command, params) => call(command, params, sessionId);
  await cdp('Runtime.enable');
  const modelUrl = 'http://127.0.0.1:'+server.address().port+'/model/';
  async function evaluate(expression) {
    const result = await cdp('Runtime.evaluate', {expression, returnByValue:true, awaitPromise:true});
    if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
    return result.result.value;
  }
  async function until(expression, description, seconds) {
    const end = Date.now() + seconds * 1000;
    while (Date.now() < end) {
      assert.equal(shaderErrors.length, 0, shaderErrors.join('\n'));
      if (await evaluate(expression)) return;
      await sleep(200);
    }
    throw Error('Timed out waiting for '+description);
  }
  // Inspect the loading status before the viewer bundle can start the model.
  await cdp('Network.enable');
  await cdp('Network.setBlockedURLs', {urls:['*model-viewer-*.min.js']});
  await cdp('Page.navigate', {url:modelUrl+'?loading-check'});
  await until("document.querySelector('#status img')?.naturalWidth > 0 && document.readyState === 'complete'", 'the loading wordmark', 15);
  for (const hash of ['', '#earl', '#rack']) {
    await evaluate('location.hash = '+JSON.stringify(hash));
    const label = await evaluate(`(() => {
      const status = document.querySelector('#status');
      const image = status.querySelector('img');
      const earl = status.querySelector('.loading-earl');
      return [image.getClientRects().length ? image.alt : '', earl.getClientRects().length ? earl.textContent : ''];
    })()`);
    assert.deepEqual(label, hash === '#earl' ? ['', 'Earl'] : ['baaabs', ''], 'loading status at '+modelUrl+hash);
  }
  await cdp('Network.setBlockedURLs', {urls:[]});
  await cdp('Page.navigate', {url:modelUrl+'#driving'});
  await until("document.querySelector('#earl')?.loaded", 'the vehicle GLB', 90);
  await until("!document.querySelector('#driving').hidden", 'the driving-deck view', 15);
  assert.ok(![...served].some(url => url.includes('-web-eyes/')), 'Structural entry must skip full-resolution eyes');
  assert.ok([...served].some(url => url.endsWith('-web.glb')), 'Viewer must request the browser GLB');
  const poses = await evaluate(`(() => {
    const viewer = document.querySelector('#earl');
    const plywood = pose => viewer.model.materials.find(m => m.isLoaded && m.name.endsWith('_'+pose+'_plywood'));
    const result = ['event','folded'].map(pose => plywood(pose).pbrMetallicRoughness.baseColorFactor[3]);
    for (const view of ['dancefloor','driving']) {
      document.getElementById(view).click();
      result.push(...['event','folded'].map(pose => plywood(pose).pbrMetallicRoughness.baseColorFactor[3]));
    }
    document.getElementById('whole').click();
    return result;
  })()`);
  assert.deepEqual(poses, [0,1,1,0,0,1], 'Both wing surfaces must switch with the selected deck pose');
  const steel = await evaluate(`(async () => {
    const {slot} = await import('/assets/model-viewer-scene.mjs');
    const scene = slot(document.querySelector('#earl'), 'scene');
    const braces = [], angles = [], regularFeet = [], gussets = [], endFeet = [];
    scene.model.traverse(mesh => {
      if (!mesh.isMesh) return;
      const role = mesh.userData.floor_role;
      if (role === 'plan tension strap') braces.push(mesh);
      if (role === 'center seam angle') angles.push(mesh);
      if (role === 'regular saddle') regularFeet.push(mesh);
      if (role === 'truss gusset') gussets.push(mesh);
      if (role === 'end saddle') endFeet.push(mesh);
      if (['shoulder shoe','shoulder web','shoulder cap','rivet symbols'].includes(role)) throw Error('Retired shoulder geometry still visible');
    });
    const originals = [...braces, ...angles, ...regularFeet, ...gussets, ...endFeet].map(mesh => [mesh, mesh.material]);
    document.querySelector('#cabin-bearer').click();
    const legend = document.querySelector('#steel-legend');
    const rows = [...legend.querySelectorAll('button')];
    const allHaveColor = (meshes, color) => meshes.every(mesh => mesh.material.color.getHexString() === color);
    const defaultColors = () => allHaveColor(braces, 'ff585c') && allHaveColor(angles, 'ff871e') &&
      allHaveColor(regularFeet, '00edcf') && allHaveColor(gussets, 'ba60ff') && allHaveColor(endFeet, 'ffda48');
    const colorsMatch = defaultColors();
    const braceButton = rows.find(button => button.textContent.startsWith('Flat-bar X-braces'));
    braceButton.click();
    const highlighted = allHaveColor(braces, 'ff585c') && !legend.hidden &&
      [angles, regularFeet, gussets, endFeet].every(group => allHaveColor(group, '444149'));
    braceButton.click();
    const reset = defaultColors() && braceButton.getAttribute('aria-pressed') === 'false';
    document.querySelector('#whole').click();
    return [braces.length, angles.length, regularFeet.length, gussets.length, endFeet.length, rows.length, colorsMatch, highlighted, reset, legend.hidden,
      originals.every(([mesh, material]) => mesh.material === material)];
  })()`);
  assert.deepEqual(steel, [12, 18, 26, 18, 4, 11, true, true, true, true, true], 'Bearer legend and rendered steel must agree');
  const count = await evaluate(`(() => {
    const v = document.querySelector('#earl');
    function slot(o, key) {
      for (let p=o; p; p=Object.getPrototypeOf(p)) {
        const s=Object.getOwnPropertySymbols(p).find(s=>s.description===key);
        if (s) return o[s];
      }
    }
    const scene=slot(v,'scene'), renderer=slot(v,'renderer').threeRenderer;
    const originals=[];
    scene.model.traverse(n=>{if(n.isMesh && n.geometry.attributes.uv && /^Panel_/.test(n.material?.name)) originals.push(n)});
    v.pause(); v.shadowIntensity=0; v.jumpCameraToGoal();
    window.inspection={v,scene,renderer,originals,cuts:()=>originals.filter(n=>n.layers.mask===0)};
    return originals.length;
  })()`);
  assert.equal(count, 206, 'registered proxy materials');
  const punchedKey = '/mcnichols-stock';
  await until(`inspection.originals.some(mesh => mesh.material.customProgramCacheKey().endsWith('${punchedKey}'))`,
    'the stock shaders', 15);
  const hoofMaterials = await evaluate(`inspection.originals.map(({material}) => ({
    id: material.name.split('_')[1],
    solid: !!material.userData.solid_sheet,
    punched: material.customProgramCacheKey().endsWith('${punchedKey}')
  })).filter(sheet => sheet.solid || !sheet.punched).sort((a,b) => a.id.localeCompare(b.id))`);
  assert.deepEqual(hoofMaterials, ['K-D-001','K-D-002','K-D-003','K-P-001','K-P-002','K-P-003']
    .map(id => ({id, solid:true, punched:false})), 'Only the six solid hoof plates bypass the punched stock shader');
  const signsVisible = visible => ['Front', 'Rear'].map(end =>
    `inspection.scene.model.getObjectByName('${end}_WOOL_BUS')?.visible === ${visible}`).join(' && ');
  await until(signsVisible(true), 'the WOOL BUS signs on the assembled vehicle', 15);
  assert.ok(await evaluate("document.querySelector('#whole img[alt=baaabs]')?.naturalWidth > 0"), 'baaabs wordmark loaded');
  const changedPixels = await evaluate(`(async () => {
    const {v,scene,originals}=inspection;
    async function frame() {
      scene.queueRender();
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
      const bitmap=await createImageBitmap(await v.toBlob());
      const ctx=new OffscreenCanvas(bitmap.width,bitmap.height).getContext('2d');
      ctx.drawImage(bitmap,0,0);
      bitmap.close();
      return ctx.getImageData(0,0,ctx.canvas.width,ctx.canvas.height).data;
    }
    const punched=await frame();
    const painted=originals.map(mesh=>mesh.material);
    // Three clones the paint parameters but leaves the custom punch shader behind.
    for(const mesh of originals) mesh.material=mesh.material.clone();
    const solid=await frame();
    originals.forEach((mesh,i)=>{mesh.material.dispose();mesh.material=painted[i]});
    let changed=0;
    for(let i=0;i<solid.length;i+=4) {
      if(Math.abs(solid[i]-punched[i])+Math.abs(solid[i+1]-punched[i+1])+Math.abs(solid[i+2]-punched[i+2])>30) changed++;
    }
    return changed;
  })()`);
  assert.ok(changedPixels > 250, 'Perforations should visibly change the default whole-sheep frame: '+changedPixels);
  console.log('Whole-sheep perforations changed '+changedPixels+' pixels versus solid steel.');
  await evaluate(`(() => {
    const {v,scene,originals}=inspection;
    const selected=originals.find(n=>n.material.name.startsWith('Panel_B-D-033_'));
    selected.geometry.computeBoundingSphere();
    const at=scene.model.worldToLocal(selected.localToWorld(selected.geometry.boundingSphere.center.clone()));
    v.pause(); v.shadowIntensity=0; v.cameraTarget=at.toArray().map(m=>m+'m').join(' ');
    v.cameraOrbit='0deg 85deg 1.6m'; v.fieldOfView='25deg'; v.jumpCameraToGoal();
  })()`);
  await until('inspection.cuts().length > 0', 'physical panel streaming', 45);
  const detail = await evaluate(`(() => {
    const {v,scene,renderer,cuts}=inspection;
    const active=cuts();
    let cells=0, actualPick=false, same=true;
    for (const p of active) p.traverse(n=>{
      if(n.isInstancedMesh){cells+=n.count;same=same&&n.material===p.material}
    });
    const rect=v.getBoundingClientRect();
    // The picked triangle must be correlated to a registered panel after the LOD swap.
    for (const x of [0,-.3,.3,-.6,.6]) for (const y of [0,.3,-.3,.6,-.6]) {
      const hit=scene.hitFromPoint({x,y});
      if(!hit || !active.includes(hit.object)) continue;
      const picked=v.materialFromPoint(rect.left+(x+1)*rect.width/2,rect.top+(1-y)*rect.height/2);
      if(picked?.name===hit.object.material.name) actualPick=true;
    }
    const program=renderer.info.programs.some(p=>p.cacheKey?.includes('/mcnichols-stock'));
    return {cells,same,actualPick,program};
  })()`);
  assert.ok(detail.cells > 0 && detail.same && detail.actualPick && detail.program, JSON.stringify(detail));
  assert.ok([...served].some(url => url.includes('/perforated-panels/')), 'served actual cut GLBs');
  const hidden = await evaluate(`(() => {
    const cuts=inspection.cuts();
    document.querySelector('#donor').click();
    return cuts.every(mesh=>mesh.material.opacity===0);
  })()`);
  assert.ok(hidden, 'the donor-only control hides the streamed geometry');
  assert.ok(await evaluate(signsVisible(false)), 'stock Earl has no WOOL BUS lettering');
  await evaluate("document.querySelector('#whole').click(); inspection.v.jumpCameraToGoal()");
  assert.ok(await evaluate(signsVisible(true)), 'baaabs restores the black finish and lettering');
  await until('inspection.cuts().length === 0', 'whole-sheep detail eviction', 15);
  // Sample the actual glTF nodes after clicking, including the two opposing hinges.
  await evaluate(`(() => {
    const groups = {};
    inspection.scene.model.traverse(node => {
      const motion = node.userData?.earlMotion;
      if (!motion) return;
      (groups[motion.group] ??= []).push({node, motion, position: node.position.clone(), rotation: node.quaternion.clone()});
    });
    inspection.openPose = (group, open) => groups[group]?.every(({node, motion, position, rotation}) => {
      if (motion.translation) {
        const goal = position.clone();
        if (open) goal.add(position.clone().fromArray(motion.translation));
        return node.position.distanceTo(goal) < 1e-5;
      }
      const goal = rotation.clone();
      if (open) goal.multiply(rotation.clone().setFromAxisAngle(position.clone().fromArray(motion.axis), motion.angle));
      return node.quaternion.angleTo(goal) < .001;
    });
    document.querySelector('#entry').click();
    document.querySelector('[data-group="entry"]').click();
  })()`);
  await until("inspection.openPose('entry',true)", 'both entrance leaves reaching their open stops', 12);
  await evaluate("document.querySelector('[data-group=entry]').click()");
  await until("inspection.openPose('entry',false)", 'entrance sealing on both jambs', 12);
  await evaluate("document.querySelector('#donor').click()");
  for (const group of ['windows','exits','bays']) {
    await evaluate(`document.querySelector('[data-group="${group}"]').click()`);
    await until(`inspection.openPose('${group}',true)`, group+' opening', 12);
  }
  await evaluate("document.querySelector('#whole').click()");
  await until("['entry','windows','exits','bays'].every(k => inspection.openPose(k,false))", 'closed travel pose', 8);
  // Open the same controls from the default assembly view via the actual More popover.
  await evaluate("document.querySelector('#more-toggle').click()");
  for (const group of ['windows','bays']) {
    const selector = '[data-group="'+group+'"]';
    assert.ok(await evaluate(`document.querySelector('${selector}').getClientRects().length > 0`), group+' visible in More');
    for (const open of [true,false]) {
      await evaluate(`document.querySelector('${selector}').click()`);
      await until(`inspection.openPose('${group}',${open})`, group+' reaching its stop from More', 12);
    }
  }
  // Measure retained resources in the same resting view after warm-up and after
  // repeated mode changes. Heap snapshots themselves would affect these counts.
  async function cycle(loops) {
    await evaluate(`(async () => {
      for (let i = 0; i < ${loops}; ++i) {
        for (const id of ['cabin-bearer','donor','whole']) {
          document.getElementById(id).click();
          inspection.v.jumpCameraToGoal();
          await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        }
      }
    })()`);
  }
  async function retained() {
    await cdp('HeapProfiler.collectGarbage');
    const {usedSize} = await cdp('Runtime.getHeapUsage');
    const {nodes, jsEventListeners} = await cdp('Memory.getDOMCounters');
    const gpu = await evaluate('({...inspection.renderer.info.memory})');
    return {heapMiB: Math.round(usedSize / 1048576 * 10) / 10, nodes, jsEventListeners, ...gpu};
  }
  await cdp('Emulation.setEmulatedMedia', {features:[{name:'prefers-reduced-motion', value:'reduce'}]});
  await cycle(3);
  const warm = await retained();
  await cycle(12);
  const after = await retained();
  console.log('Viewer retention (warm / after 12 more cycles):', JSON.stringify({warm, after}));
  assert.ok(after.heapMiB < warm.heapMiB + 8 && after.nodes <= warm.nodes + 15 &&
    after.jsEventListeners <= warm.jsEventListeners + 6 && after.geometries <= warm.geometries + 2 &&
    after.textures <= warm.textures + 2, 'Repeated views retain growing browser or WebGL resources');
  await evaluate(`(() => {
    const {v, scene} = inspection;
    const eye = scene.model.getObjectByName('Eye_L_animated_bowl');
    const target = scene.model.worldToLocal(eye.getWorldPosition(eye.position.clone()));
    v.cameraTarget = target.toArray().map(m => m+'m').join(' ');
    v.cameraOrbit = '-90deg 83deg 2m'; v.fieldOfView = '32deg'; v.jumpCameraToGoal();
    inspection.largeEyePages = () => {
      const pages = new Set();
      scene.model.traverse(n => {
        if (n.material?.userData?.eye_page && n.material.map.image.width > 256) pages.add(n.material.map);
      });
      return pages.size;
    };
  })()`);
  await until('inspection.largeEyePages() > 0', 'full-resolution close-up eye frames', 30);
  assert.ok(await evaluate('inspection.largeEyePages() <= 4'), 'Bound close-up eye sheets');
  await evaluate("document.querySelector('#cabin-bearer').click()");
  await until('inspection.largeEyePages() === 0 && inspection.v.paused', 'inspection releases eye sheets and stops playback', 5);
  await cdp('Emulation.setEmulatedMedia', {features:[]});
  await cdp('Page.navigate', {url:new URL('/',modelUrl).href});
  await until("document.querySelector('#home-poster')?.hidden && document.querySelector('#skin-toggle')?.hidden === false",
    'the painted homepage model, lettering and road configuration control', 35);
  await evaluate("document.querySelector('#skin-toggle').click()");
  await until("document.querySelector('#skin-toggle').textContent === 'Show sheep panels'", 'black Earl in road configuration', 5);
  await evaluate("document.querySelector('#show-shoes').click()");
  await until("location.hash === '#shoes' && !document.querySelector('#shoe-inspection').hidden",
    'homepage shoe inspection', 5);
  await evaluate("document.querySelector('#flip-shoes').click()");
  await until("document.querySelector('#flip-shoes').textContent === 'Driver side'", 'passenger side', 5);
  await evaluate("document.querySelector('#exit-shoes').click()");
  assert.ok(await evaluate("document.querySelector('#shoe-inspection').hidden && document.querySelector('#skin-toggle').textContent === 'Show sheep panels'"),
    'Closing the inspection must return to the previous road view');
  await cdp('Page.navigate', {url:new URL('/dancefloor/#road',modelUrl).href});
  await until("document.querySelector('#deck.ready') && document.querySelector('#width')?.textContent.includes('94')", 'Phase 1 road view', 60);
  await evaluate("document.querySelector('#party').click()");
  await until("document.querySelector('#width').textContent.includes('142')", 'party floor', 5);
  await cdp('Page.navigate', {url:new URL('/dancefloor-workshop/',modelUrl).href});
  await until("document.querySelectorAll('#rows .row').length === 518", 'party steel register', 60);
  await evaluate("document.querySelector('#road').click()");
  await until("document.querySelectorAll('#rows .row').length === 476", 'road steel register', 5);
  const isolated = await evaluate(`(async () => {
    const {slot} = await import('/assets/model-viewer-scene.mjs');
    const scene = slot(document.querySelector('#deck'), 'scene');
    const search = document.querySelector('#search');
    search.value = 'B07';
    search.dispatchEvent(new Event('input'));
    const matches = document.querySelectorAll('#rows .row');
    matches[0].click();
    document.querySelector('#isolate').click();
    let visible = 0;
    scene.model.traverseVisible(m => {if(m.isMesh) visible++});
    return [matches.length,visible];
  })()`);
  assert.deepEqual(isolated,[6,1]);
  assert.deepEqual(shaderErrors, []);
  console.log(`Chrome WebGL verified ${count} selectable panels, ${detail.cells} streamed cells, physical-detail picking, donor isolation and all four opening controls.`);
} finally {
  clearTimeout(timeout);
  chrome.kill('SIGKILL');
  await stopped;
  server.closeAllConnections();
  server.close();
  await rm(profile, {recursive:true, force:true, maxRetries:3});
}
