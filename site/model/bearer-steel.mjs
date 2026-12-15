import {slot} from '../assets/model-viewer-scene.mjs';

// The exported meshes carry floor_role even when several sections share one finish.
const groups = [
  ['#00edcf', 'Shoulder rails', 'Formed shoes, webs and caps. Bow connections unverified.', ['shoulder shoe','shoulder web','shoulder cap']],
  ['#ba60ff', 'Mild-steel gussets', 'Inboard joint concepts', ['truss gusset']],
  ['#ffda48', 'Rivet symbols', 'Illustrative heads only. No fastener schedule.', ['rivet symbols']],
  ['#ff269d', 'Perimeter & wing frames', 'Side girders, chords and folding leaf frames',
    ['Continuous side bearer', 'continuous lower chord', 'lower end chord', 'upper end chord', 'upper girder extension', 'leaf-frame']],
  ['#529bff', 'Floor joists & front header', '6 × 3 × ⅛ in tube at the front', ['floor joist', 'combined front header']],
  ['#ff585c', 'Flat-bar X-braces', 'Floor bays and end walls', ['plan tension strap', 'pink X brace']],
  ['#ff871e', 'Plywood seam angles', '2 × 2 × ⅛ in angle under the center joint', ['center seam angle']],
  ['#bcff00', 'Truss webs & wing stays', 'Diagonals, cantilever knees, stiles and swing-down bars',
    ['diagonal web', 'cantilever knee', 'rail end upright', 'end stile', 'swing bar']],
  ['#86a6bc', 'Wing fittings and lap tabs', 'Hinges, stays, retainers and floor strap plates',
    ['strap lap tab','wing hinge','brace anchor','travel latch tab','travel keeper','leaf fittings','brace bolt']],
  ['#f3f0e6', 'Guards & gate', 'Perimeter rails, posts and rear access gate', ['Perimeter guard', 'Guard post', 'Rear access gate']],
  ['#60646b', 'Earl’s chassis steel', 'Factory rails, axles and recovery hardware', ['donor steel']]
];
const byRole = new Map(groups.flatMap(group => group[3].map(role => [role, group])));

function steelGroup(mesh) {
  const {floor_pose, floor_role, floor20_family} = mesh.userData;
  if (floor_pose === 'folded') return;
  if (floor20_family === 'header') return byRole.get('combined front header');
  if (floor_role?.startsWith('Transverse floor joist ')) return byRole.get('floor joist');
  if (/^Workshop_bus_Chassis_(painted_steel|steel|forging|hardware)$/.test(mesh.material.name)) return byRole.get('donor steel');
  return byRole.get(floor_role);
}

export function showBearerSteel(viewer, legend) {
  const scene = slot(viewer, 'scene');
  const originals = new Map();
  const finishes = new Map();
  scene.model.traverse(mesh => {
    if (!mesh.isMesh) return;
    const group = steelGroup(mesh);
    if (!group) return;
    if (!finishes.has(group)) {
      const finish = mesh.material.clone();
      finish.color.set(group[0]);
      finish.metalness = .12;
      finish.roughness = .65;
      finishes.set(group, finish);
    }
    originals.set(mesh, mesh.material);
    mesh.material = finishes.get(group);
  });
  const list = legend.querySelector('ul');
  const buttons = new Map();
  let selected;
  function highlight(group) {
    selected = selected === group ? undefined : group;
    for (const [key, finish] of finishes) {
      finish.color.set(selected && selected !== key ? '#444149' : key[0]);
      buttons.get(key).setAttribute('aria-pressed', String(selected === key));
    }
    scene.queueRender();
  }
  for (const group of groups.filter(group => finishes.has(group))) {
    const [color, name, description] = group;
    const item = document.createElement('li');
    const button = document.createElement('button');
    const detail = document.createElement('small');
    button.type = 'button';
    button.style.setProperty('--steel-color', color);
    button.setAttribute('aria-pressed', 'false');
    button.append(name);
    detail.textContent = description;
    button.append(detail);
    button.addEventListener('click', () => highlight(group));
    buttons.set(group, button);
    item.append(button);
    list.append(item);
  }
  legend.hidden = !finishes.size;
  scene.queueRender();
  return () => {
    legend.hidden = true;
    list.replaceChildren();
    for (const [mesh, original] of originals) mesh.material = original;
    for (const finish of finishes.values()) finish.dispose();
    scene.queueRender();
  };
}
