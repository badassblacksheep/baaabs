import {slot} from '../assets/model-viewer-scene.mjs';

// The exported meshes carry floor_role even when several sections share one finish.
const groups = [
  ['#529bff', 'Cabin bearers', 'W4×13 wide-flange columns and headers', ['cabin post', 'cabin header']],
  ['#ff585c', 'Corner posts', '2 × 2 × 3/16 in square tube', ['corner tube post']],
  ['#ff269d', 'Perimeter & wing frames', 'Side girders, chords and folding leaf frames',
    ['Continuous side bearer', 'continuous lower chord', 'lower end chord', 'upper end chord', 'upper girder extension', 'leaf-frame']],
  ['#00edcf', 'Floor joists & front header', '6 × 3 × ⅛ in tube at the front', ['floor joist', 'combined front header']],
  ['#ba60ff', 'Flat-bar X-braces', '1¼ × ¼ in steel across floor bays and upright faces', ['plan tension strap', 'pink X brace']],
  ['#ff871e', 'Plywood seam angles', '2 × 2 × ⅛ in angle under the center joint', ['center seam angle']],
  ['#bcff00', 'Truss webs & wing stays', 'Side diagonals, end stiles and swing-down bars',
    ['diagonal web', 'terminal side web', 'end stile', 'swing bar']],
  ['#ffda48', 'Chassis crossmembers & returns', 'Added beams and boxed returns at the bumpers',
    ['front crossmember', 'rear crossmember', 'boxed chassis return']],
  ['#86a6bc', 'Seats, plates & fittings', 'Roof feet, rail shoes, hinges and 3/16 in brace tabs',
    ['curved foot', 'bearing seat', 'strap lap tab', 'corner foot', 'channel web doubler', 'saddle arm', 'wing hinge',
     'brace anchor', 'travel latch tab', 'upper bearer seat', 'cabin shoe', 'provisional bolt-on web plate',
     'rear channel saddle', 'cabin joist seat', 'leaf fittings', 'brace bolt']],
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
