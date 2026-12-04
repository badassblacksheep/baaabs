import {slot} from './model-viewer-scene.mjs?v=rev13-solid-hooves-black-earl-1';

const minPixels = 32, maxPixels = 76;
const dot = (a, b) => a.reduce((sum, x, i) => sum + x * b[i], 0);
const delta = (a, b) => a.map((x, i) => x - b[i]);
const lerp = (a, b, t) => a.map((x, i) => x + (b[i] - x) * t);

// The register's plane normals can have either sign. In particular the muzzle
// projects forward of the body, and each folded ear has its own interior.
function shellPart(p) {
  if (p.region === 'Ear') return p.side + ' ear';
  if (p.region === 'Body' || p.region === 'Hoof') return 'body';
  return 'head';
}

function insideConvex(point, loop, normal) {
  const signs = loop.map((a, i) => {
    const [x,y,z] = delta(loop[(i + 1) % loop.length], a);
    const [u,v,w] = delta(point, a);
    return dot([y*w-z*v, z*u-x*w, x*v-y*u], normal);
  });
  return signs.every(s => s >= -1e-10) || signs.every(s => s <= 1e-10);
}

function anchor(p) {
  const center = p.vertex_average_m;
  const hole = p.holes_m.find(loop => insideConvex(center, loop, p.normal));
  if (!hole) return center;
  // Through the eye aperture, find the widest strip between its rim and an
  // outside edge. Halfway across that strip puts the arrow on the sheet.
  let best = center, widest = 0;
  p.vertices_m.forEach((v, i) => {
    const edge = lerp(v, p.vertices_m[(i + 1) % p.vertices_m.length], .5);
    let lo = 0, hi = 1;
    for (let step = 0; step < 16; step++) {
      const t = (lo + hi) / 2;
      if (insideConvex(lerp(center, edge, t), hole, p.normal)) lo = t;
      else hi = t;
    }
    const width = (1 - hi) * Math.hypot(...delta(edge, center));
    const candidate = lerp(center, edge, (hi + 1) / 2);
    if (width > widest && !p.holes_m.some(loop => insideConvex(candidate, loop, p.normal))) {
      best = candidate;
      widest = width;
    }
  });
  return best;
}

export function panelNormals(panels) {
  const bounds = new Map();
  for (const p of panels) {
    const key = shellPart(p);
    if (!bounds.has(key)) bounds.set(key, [[Infinity, Infinity, Infinity], [-Infinity, -Infinity, -Infinity]]);
    const [lo, hi] = bounds.get(key);
    for (const v of p.vertices_m) for (let i = 0; i < 3; i++) {
      lo[i] = Math.min(lo[i], v[i]);
      hi[i] = Math.max(hi[i], v[i]);
    }
  }
  const areas = panels.map(p => p.net_area_m2);
  const min = Math.min(...areas), span = Math.max(...areas) - min;
  return new Map(panels.map(p => {
    const [lo, hi] = bounds.get(shellPart(p));
    const radial = delta(p.vertex_average_m, lerp(lo, hi, .5));
    const sign = dot(p.normal, radial) < 0 ? -1 : 1;
    const magnitude = Math.hypot(...p.normal);
    return [p.id, {
      normal: p.normal.map(x => sign * x / magnitude),
      origin: anchor(p),
      fraction: span ? (p.net_area_m2 - min) / span : .5
    }];
  }));
}

// Make one unit mesh along +Y using the viewer's pinned Three implementation.
function arrowGeometry(sample) {
  const shaft = [], tip = [];
  const ring = (r, y, a) => ({x: r * Math.cos(a), y, z: r * Math.sin(a)});
  const sides = 12, shoulder = .64;
  for (let i = 0; i < sides; i++) {
    const a = 2 * Math.PI * i / sides, b = 2 * Math.PI * (i + 1) / sides;
    const base = ring(.045, 0, a), nextBase = ring(.045, 0, b);
    const neck = ring(.045, shoulder, a), nextNeck = ring(.045, shoulder, b);
    const rim = ring(.14, shoulder, a), nextRim = ring(.14, shoulder, b);
    const lip = ring(.126, .676, a), nextLip = ring(.126, .676, b);
    shaft.push(ring(0, 0, a), base, nextBase,
      base, neck, nextBase, nextBase, neck, nextNeck,
      neck, rim, nextRim, neck, nextRim, nextNeck,
      rim, lip, nextRim, nextRim, lip, nextLip);
    tip.push(lip, ring(0, 1, a), nextLip);
  }
  const geometry = new sample.geometry.constructor().setFromPoints([...shaft, ...tip]);
  geometry.addGroup(0, shaft.length, 0);
  geometry.addGroup(shaft.length, tip.length, 1);
  geometry.computeVertexNormals();
  return geometry;
}

export function arrowScale(fraction, depth, projectionY, width, height) {
  const cap = Math.max(minPixels, Math.min(maxPixels, .16 * Math.min(width, height)));
  const pixels = minPixels + fraction * (cap - minPixels);
  return pixels * (2 * depth / projectionY) / height;
}

export function attachWorkshopNormals(viewer, panels) {
  const geometryById = panelNormals(panels);
  const scene = slot(viewer, 'scene');
  let arrows, current = [], visible = true;

  function build() {
    let sample;
    scene.model.traverse(node => {
      if (!sample && node.type === 'Mesh' && !node.isInstancedMesh && node.material?.isMeshStandardMaterial) sample = node;
    });
    if (!sample) return;
    const geometry = arrowGeometry(sample);
    // A dark shaft and lip outline the head even against the highlighted sheet.
    const shaft = new sample.material.constructor({color: 0x442e51, roughness: .5});
    arrows = [0xffbc64, 0x67dcf4].map((color, i) => {
      const material = new sample.material.constructor({color, emissive: color, emissiveIntensity: .28, roughness: .6});
      const mesh = new sample.constructor(geometry, [shaft, material]);
      mesh.name = i ? 'Comparison panel normal' : 'Selected panel normal';
      mesh.raycast = () => {};
      scene.target.add(mesh);
      return mesh;
    });
  }

  function update() {
    if (!scene?.model || !viewer.clientHeight) return;
    if (!arrows) build();
    if (!arrows) return;
    const camera = scene.getCamera();
    camera.updateWorldMatrix(true, false);
    arrows.forEach((mesh, i) => {
      const data = geometryById.get(current[i]?.id);
      mesh.visible = visible && Boolean(data);
      if (!mesh.visible) return;
      const [x,y,z] = data.origin, [nx,ny,nz] = data.normal;
      mesh.position.set(x, z, -y);
      const direction = mesh.up.clone().set(nx, nz, -ny);
      mesh.quaternion.setFromUnitVectors(mesh.up, direction);
      const depth = -mesh.getWorldPosition(direction).applyMatrix4(camera.matrixWorldInverse).z;
      mesh.visible = depth > camera.near;
      if (mesh.visible) mesh.scale.setScalar(arrowScale(data.fraction, depth, camera.projectionMatrix.elements[5], viewer.clientWidth, viewer.clientHeight));
    });
    scene.queueRender();
  }
  viewer.addEventListener('load', update);
  viewer.addEventListener('camera-change', update);
  new ResizeObserver(update).observe(viewer);
  return {
    normal: p => geometryById.get(p.id).normal,
    select(primary, comparison) { current = [primary, comparison]; update(); },
    setVisible(value) { visible = value; update(); }
  };
}
