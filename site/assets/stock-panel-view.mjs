// model-viewer 4.1 owns Three's scene and renderer. Keep this adapter on its pinned
// copy of Three, including the glTF loader that supports EXT_mesh_gpu_instancing.
import {panelPunchDimensions, stockCutout} from './panel-skin.mjs?v=rev20-fixed-floor-1';

import {slot} from './model-viewer-scene.mjs?v=rev20-fixed-floor-1';

const punchedMaterials = new WeakSet();

function punchProxy(material, spec) {
  if (punchedMaterials.has(material)) return;
  punchedMaterials.add(material);
  const {pitch, rowStep, radius, firstCenter, lastRow} = panelPunchDimensions(spec);
  const originalCompile = material.onBeforeCompile;
  const originalCacheKey = material.customProgramCacheKey();
  // Cut-mesh GLBs have no UV attribute. Their drilled sidewalls and openings
  // are actual triangles. Only the lightweight registered faces carry stock UV.
  material.defaultAttributeValues = {...material.defaultAttributeValues, uv: [-1, -1]};
  material.flatShading = true;
  material.onBeforeCompile = function(shader, renderer) {
    originalCompile.call(this, shader, renderer);
    Object.assign(shader.uniforms, {
      panelPunch: {value: [pitch, rowStep, radius, firstCenter]},
      panelLastRow: {value: lastRow},
      minimumPitchPixels: {value: spec.minimumDisplayPitchPixels}
    });
    const varyings = '\nvarying vec2 stockUV;\nvarying float stockViewHeight;\n';
    shader.vertexShader = shader.vertexShader.replace('#include <common>', '#include <common>' + varyings)
      .replace('#include <project_vertex>', '#include <project_vertex>\nstockUV = uv;\n' +
        'stockViewHeight = -2.0 * mvPosition.z / projectionMatrix[1][1];');
    shader.fragmentShader = shader.fragmentShader.replace('#include <common>', '#include <common>' +
      varyings + '\n#define STOCK_DERIVATIVES\n' + stockCutout)
      .replace('#include <alphatest_fragment>', '#include <alphatest_fragment>\n' +
        'if (stockUV.y >= 0.0) diffuseColor.rgb *= stockWeb(stockUV, stockViewHeight);');
  };
  material.customProgramCacheKey = () => originalCacheKey + '/mcnichols-stock';
  material.needsUpdate = true;
}

// Use the projected bounds of the panel vertices. Panels at the edge of the
// screen can fill the viewport even when their centroid lies outside it.
export function screenPriority(mesh, camera, limit, retained) {
  const xyz = mesh.geometry.attributes.position;
  const point = mesh.position.clone();
  const localToView = camera.matrixWorldInverse.clone().multiply(mesh.matrixWorld);
  let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity;
  let nearest = Infinity, farthest = 0;
  for (let i = 0; i < xyz.count; i++) {
    point.fromBufferAttribute(xyz, i).applyMatrix4(localToView);
    const depth = -point.z;
    nearest = Math.min(nearest, depth);
    farthest = Math.max(farthest, depth);
    if (depth <= camera.near) continue;
    point.applyMatrix4(camera.projectionMatrix);
    left = Math.min(left, point.x);
    right = Math.max(right, point.x);
    bottom = Math.min(bottom, point.y);
    top = Math.max(top, point.y);
  }
  if (farthest <= camera.near || nearest >= camera.far) return Infinity;
  const height = 2 * Math.max(camera.near, nearest) / camera.projectionMatrix.elements[5];
  if (height > limit * (retained ? 1.15 : 1)) return Infinity;
  if (nearest > camera.near && (left > 1 || right < -1 || bottom > 1 || top < -1)) return Infinity;
  const x = Math.max(0, left, -right), y = Math.max(0, bottom, -top);
  return (Math.hypot(x, y) + height / limit) * (retained ? .85 : 1);
}

function disposeGeometry(group, discardMaterials = false) {
  const geometries = new Set();
  const materials = new Set();
  group.traverse(node => {
    if (node.isInstancedMesh) node.dispose();
    if (node.geometry) geometries.add(node.geometry);
    if (discardMaterials && node.material) materials.add(node.material);
  });
  for (const geometry of geometries) geometry.dispose();
  for (const material of materials) material.dispose();
}

export function showCut(mesh, group) {
  const originalMask = mesh.layers.mask;
  const materials = new Set();
  group.traverse(node => {
    if (!node.isMesh) return;
    materials.add(node.material);
    node.material = mesh.material;
    node.castShadow = mesh.castShadow;
    node.receiveShadow = mesh.receiveShadow;
    node.raycast = () => {};
  });
  for (const material of materials) if (material !== mesh.material) material.dispose();
  // model-viewer's public picker correlates hits by original Three mesh identity.
  // Keep the original convex panel as the pick target even between tiny holes.
  group.raycast = (raycaster, hits) => mesh.raycast(raycaster, hits);
  mesh.add(group);
  mesh.layers.disableAll();
  return () => {
    mesh.layers.mask = originalMask;
    group.removeFromParent();
    disposeGeometry(group);
  };
}

export function attachStockView(viewer, spec, version) {
  const scene = slot(viewer, 'scene');
  const loader = slot(slot(viewer, 'renderer')?.loader, 'loader');
  if (!scene?.model || !loader?.parseAsync) throw Error('Panel detail requires model-viewer 4.1');
  const panels = [];
  scene.model.traverse(mesh => {
    const id = mesh.material?.name?.match(/^Panel_([A-Z]+-[A-Z]+-\d+)/)?.[1];
    if (!id || !mesh.geometry.attributes.uv) return;
    if (!mesh.material.userData?.solid_sheet) punchProxy(mesh.material, spec);
    panels.push({id, mesh, retryAfter: 0});
  });
  const base = new URL(viewer.getAttribute('src'), document.baseURI);
  function assetURL(id) {
    const url = new URL('perforated-panels/' + id + '.glb', base);
    url.searchParams.set('v', version);
    return url;
  }
  let candidates = new Set(), active = true, loads = 0, frame = 0;
  function pump() {
    for (const panel of candidates) {
      if (loads >= 2) return;
      if (panel.hide || panel.pending || panel.retryAfter > Date.now()) continue;
      const controller = new AbortController();
      panel.pending = controller;
      ++loads;
      const url = assetURL(panel.id);
      (async () => {
        const response = await fetch(url, {signal: controller.signal});
        if (!response.ok) throw Error('HTTP ' + response.status);
        const bytes = await response.arrayBuffer();
        if (controller.signal.aborted) return;
        const gltf = await loader.parseAsync(bytes, url.href);
        const group = gltf.scenes[0]; // Viewer-local transform compensates for the installed node's scale.
        if (active && !controller.signal.aborted && candidates.has(panel)) {
          panel.hide = showCut(panel.mesh, group);
          scene.queueRender();
        } else disposeGeometry(group, true);
      })().catch(error => {
        if (controller.signal.aborted) return;
        panel.retryAfter = Date.now() + 30000;
        console.warn('Could not load the physical cut for ' + panel.id, error);
      }).finally(() => {
        delete panel.pending;
        --loads;
        if (active) pump();
      });
    }
  }
  function refresh() {
    frame = 0;
    if (!active) return;
    const camera = scene.getCamera();
    // Only the panel ancestry and camera are relevant to this distance test.
    camera.updateWorldMatrix(true, false);
    const ranked = [];
    for (const panel of panels) {
      if (!onScreen || document.hidden || suspended) break;
      if (panel.mesh.material.opacity <= 0) continue;
      panel.mesh.updateWorldMatrix(true, false);
      const score = screenPriority(panel.mesh, camera, spec.viewHeightMeters.fullPerforations,
        Boolean(panel.hide || panel.pending));
      if (Number.isFinite(score)) ranked.push({panel, score});
    }
    ranked.sort((a, b) => a.score - b.score);
    const budget = viewer.clientWidth < 650 ? 2 : 4;
    const next = new Set(ranked.slice(0, budget).map(entry => entry.panel));
    for (const panel of candidates) {
      if (next.has(panel)) continue;
      panel.pending?.abort();
      if (panel.hide) {
        panel.hide();
        delete panel.hide;
        scene.queueRender();
      }
    }
    candidates = next;
    pump();
  }
  const update = () => { if (!frame && active) frame = requestAnimationFrame(refresh); };
  let onScreen = true, suspended = false;
  const visibility = () => {
    cancelAnimationFrame(frame);
    refresh();
  };
  const hide = () => { suspended = true; visibility(); };
  const show = () => { suspended = false; update(); };
  const intersection = new IntersectionObserver(([entry]) => { onScreen = entry.isIntersecting; visibility(); });
  intersection.observe(viewer);
  document.addEventListener('visibilitychange', visibility);
  window.addEventListener('pagehide', hide);
  window.addEventListener('pageshow', show);
  const resize = new ResizeObserver(update);
  resize.observe(viewer);
  update();
  scene.queueRender();
  return {
    update,
    dispose() {
      active = false;
      resize.disconnect();
      intersection.disconnect();
      document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('pagehide', hide);
      window.removeEventListener('pageshow', show);
      cancelAnimationFrame(frame);
      for (const panel of panels) {
        panel.pending?.abort();
        panel.hide?.();
      }
    }
  };
}
