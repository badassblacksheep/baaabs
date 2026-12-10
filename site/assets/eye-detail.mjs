import {slot} from './model-viewer-scene.mjs';

// Native glTF clips still choose the frames. Replace a preview sheet only when
// a visible eye is large enough on screen to resolve more than its preview.
export function eyeDetail(viewer, config) {
  const scene = slot(viewer, 'scene');
  const materials = new Map();
  scene.model.traverse(node => {
    const page = node.material?.userData?.eye_page;
    if (page) materials.set(page, node.material);
  });
  const eyes = [];
  for (const [look, count] of Object.entries(config.counts)) {
    const mode = look.split('_')[0];
    for (const side of ['L', 'R']) {
      const group = scene.model.getObjectByName('Eye_' + side + '_' + mode);
      const frame = group?.getObjectByName('Eye_' + side + '_' + look + '_00');
      if (frame) eyes.push({group, look, count, phase: frame.userData.phase_frames});
    }
  }
  const extras = viewer.originalGltfJson.asset.extras;
  const point = scene.position.clone();
  const base = new URL(viewer.getAttribute('src'), document.baseURI);
  const active = new Map();
  const retries = new Map();

  function release(page, entry) {
    entry.controller.abort();
    if (entry.texture) {
      materials.get(page).map = entry.preview;
      entry.texture.dispose();
      entry.texture.image.close();
      scene.queueRender();
    }
    active.delete(page);
  }

  async function load(page) {
    const material = materials.get(page);
    const entry = {controller: new AbortController(), preview: material.map};
    active.set(page, entry);
    try {
      const url = new URL(config.directory + '/' + page + '.png', base);
      url.search = base.search;
      const response = await fetch(url, {signal: entry.controller.signal});
      if (!response.ok) throw Error('HTTP ' + response.status);
      const bitmap = await createImageBitmap(await response.blob(), {colorSpaceConversion: 'none'});
      if (active.get(page) !== entry) { bitmap.close(); return; }
      const texture = entry.preview.clone();
      texture.source = new entry.preview.source.constructor(bitmap);
      texture.needsUpdate = true;
      material.map = entry.texture = texture;
      scene.queueRender();
    } catch (error) {
      if (active.get(page) !== entry) return;
      active.delete(page);
      retries.set(page, performance.now() + 30000);
      console.warn('Eye detail unavailable for ' + page, error);
    }
  }

  return {
    update(visible) {
      const desired = new Set();
      if (visible) {
        const camera = scene.getCamera();
        camera.updateWorldMatrix(true, false);
        const pixels = Math.min(devicePixelRatio, 2) * viewer.clientHeight;
        const tick = Math.floor(viewer.currentTime * extras.fire_fps);
        for (const {group, look, count, phase} of eyes) {
          if (!group.scale.x || !materials.get(look + '-0')?.opacity) continue;
          group.getWorldPosition(point).applyMatrix4(camera.matrixWorldInverse);
          if (point.z >= -camera.near) continue;
          const diameter = extras.aperture_diameter_m * camera.projectionMatrix.elements[5] / (-2 * point.z);
          if (diameter * pixels < config.previewPixels) continue;
          point.applyMatrix4(camera.projectionMatrix);
          if (Math.abs(point.x) > 1 + diameter / camera.aspect || Math.abs(point.y) > 1 + diameter) continue;
          // Prefetch across the next page boundary for both authored eye phases.
          for (const ahead of [0, Math.ceil(extras.fire_fps / 3)]) {
            const frame = (tick + phase + ahead) % count;
            desired.add(look + '-' + Math.floor(frame / config.framesPerPage));
          }
        }
      }
      for (const [page, entry] of active) if (!desired.has(page)) release(page, entry);
      for (const page of desired) {
        if (!active.has(page) && !(retries.get(page) > performance.now())) load(page);
      }
    },
    dispose() {
      for (const [page, entry] of active) release(page, entry);
    }
  };
}
