const byId = id => document.getElementById(id);
const viewer = byId('model');
const trial = byId('trial');
const context = byId('surroundings');
const labels = new Map([
  ['lower', ['New transverse beam envelope', '#c7f92a']],
  ['higher', ['Factory-height clearance envelope', '#f5763e']]
]);
let end;
let fit, loads;

function update() {
  const mode = trial.value;
  for (const material of viewer.model?.materials || []) {
    if (!material.isLoaded) continue;
    const group = material.name;
    const on = group === 'context' ? context.checked
      : group === 'guide' || group === 'lower' ? mode === 'lower'
      : group === 'higher' ? mode === 'higher' : group === 'post' ? mode !== 'stock' : true;
    const alpha = on ? (group === 'context' ? 0.30 : group === 'higher' ? 0.75 : 1) : 0;
    const pbr = material.pbrMetallicRoughness;
    material.setAlphaMode(alpha === 1 ? 'OPAQUE' : 'BLEND');
    pbr.setBaseColorFactor([...pbr.baseColorFactor.slice(0, 3), alpha]);
  }
  const key = byId('beam-key');
  key.hidden = mode === 'stock';
  byId('post-key').hidden = mode === 'stock';
  if (!key.hidden) {
    const [label, swatch] = labels.get(mode);
    key.textContent = label;
    key.style.setProperty('--swatch', swatch);
  }
  byId('guide-key').hidden = mode !== 'lower';
  if (!fit || !loads) return;
  const info = fit[end];
  const extra = end === 'rear'
    ? ' The nearest modeled rear hook is only '+info.hookForeAftGapIn+' in away along the bus. Hook and shackle access still need checking.'
    : ' The front hooks are owner-reported. Their geometry is absent from the donor mesh.';
  let note;
  if (mode === 'stock') {
    note = 'Teal identifies the existing channel. Its shape and mounting hardware are reconstructed. The dark rails above it are the intended structural destination.' + extra;
  } else if (mode === 'higher') {
    note = 'Extending the channel’s full outer envelope at its original height overlaps '+info.higherHits.map(s => s.toLowerCase()).join(', ')+'. Turn on the surroundings for selected context. These are envelope overlaps, not a test of every possible section.';
  } else {
    const contact = info.lowerHits.length ? 'It intersects '+info.lowerHits.join(', ')+'.' : 'The beam envelope clears the stationary donor meshes.';
    note = 'The '+info.spanIn+' in trial is centered under the posts, '+info.foreAftOffsetIn+' in toward the bumper from the channel center. Its underside is '+info.bottomIn+' in above the model ground. '+contact+' The trial uses the old outrigger’s depth and width as a space claim. Connections, suspension travel and road clearance remain open.'+extra;
  }
  byId('fit').textContent = note;
  const demand = loads.loadCases.find(c => c.id === 'deck-crowd-'+end+'-driver-2x').ends[end].oemCrossChannel;
  const kip = force => (Math.abs(force)/1000).toFixed(2);
  byId('demand').textContent = 'In the parked '+end+' driver-side crowd case, the beam loads one rail downward by '+kip(demand.driverRailLbf)+' kip and pulls upward on the opposite rail by '+kip(demand.passengerRailLbf)+' kip (1 kip = 1,000 lbf). This Rev 15 comparison assigns all deck load to the ends, uses twenty people and doubles the live load. Beam and connection capacities are undetermined.';
}
function selectEnd() {
  const selected = location.hash === '#rear' ? 'rear' : 'front';
  if (selected === end) return;
  end = selected;
  for (const side of ['front', 'rear']) byId(side).setAttribute('aria-pressed', String(side === end));
  const distance = window.matchMedia('(max-width: 600px)').matches ? '95%' : '65%';
  viewer.setAttribute('camera-orbit', (end === 'front' ? '-69' : '69')+'deg 95deg '+distance);
  viewer.setAttribute('src', end+'.glb');
  update();
}
for (const side of ['front', 'rear']) byId(side).onclick = () => { location.hash = side; };
trial.onchange = update;
context.onchange = update;
window.addEventListener('hashchange', selectEnd);
viewer.addEventListener('load', update);
const fail = text => { byId('failure').textContent = text; byId('failure').hidden = false; };
viewer.addEventListener('error', () => fail('The 3D cutaway could not load. The fit and rail reactions are given below.'));
selectEnd();
async function read(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(response.statusText);
  return response.json();
}
try {
  [fit, loads] = await Promise.all([read('fit.json'), read('/structural/corner-15/load-study.json')]);
  update();
} catch { fail('The calculated results could not load. Open the static mesh check and Rev 15 load assumptions below.'); }
