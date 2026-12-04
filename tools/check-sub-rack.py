"""Verify the installed JBL bank, shelf contact and deck receivers on the exported event model."""
import runpy
import sys
from pathlib import Path

import numpy as np

from body_workshop import world_meshes
from skirt_fit import DESIGN
from survey_deck import mesh_bounds
from survey_fit import INCH, ROOT

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
model = Model(Path(sys.argv[1]))
cabinets, trays, rails, receivers, skins, beams = [], [], [], [], [], []
clearance = DESIGN['groundClearance']
audio_lows, hoof_lows, tire_lows = [], {}, []
for node, world in world_meshes(model):
    name, meta = node['name'], node.get('extras', {})
    if meta.get('component') in ('sound', 'sound_mount'):
        audio_lows.append(mesh_bounds(model, node, world)[0, 1])
    if meta.get('panel_id') in clearance['rearHoofPanels']:
        hoof_lows[meta['panel_id']] = mesh_bounds(model, node, world)[0, 1]
    if name in ('Bus__Front tire 1', 'Bus__Front tire -1', 'Bus__Rear tire 1', 'Bus__Rear tire -1'):
        tire_lows.append(mesh_bounds(model, node, world)[0, 1])
    if 'JBL_SRX' in name:
        cabinets.append((name, mesh_bounds(model, node, world)))
    elif name.endswith('_sub_shelf'):
        trays.append(mesh_bounds(model, node, world))
    elif meta.get('rack_role'):
        assert not meta['road_retained']
        if meta['rack_role'] == 'rail':
            rails.append(mesh_bounds(model, node, world))
        if meta['rack_role'] in ('Receiver brace', 'Lower receiver arm'):
            receivers.append(world[:3, 3] - world[:3, 0]/2)
    elif name.startswith('Bus__Driver lower skin '):
        skins.append(mesh_bounds(model, node, world))
    elif meta.get('floor_role') == 'Continuous side bearer' and world[2, 3] > 0:
        beams.append(mesh_bounds(model, node, world))

def close(actual, expected):
    np.testing.assert_allclose(actual, expected, rtol=0, atol=2e-6)

subs = [bounds for name, bounds in cabinets if name.endswith('918S')]
assert len(tire_lows) == 4 and set(hoof_lows) == set(clearance['rearHoofPanels'])
ground = min(tire_lows)
close(tire_lows, ground)
clearances_in = (np.array([min(audio_lows), *hoof_lows.values()]) - ground) / INCH
np.testing.assert_allclose(clearances_in, clearance['targetIn'], rtol=0, atol=2e-4)
print(f'Lowest audio member and both rear soles clear the tire plane by {min(clearances_in):.2f} in.')
assert len(subs) == len(trays) == 6 and len(cabinets) == 10
assert len(rails) == 2 and len(receivers) == 4 and len(beams) == 1
for _, (lo, hi) in cabinets:
    wall = max(skin[1, 2] for skin in skins if skin[0, 0] < hi[0] and skin[1, 0] > lo[0])
    close(lo[2], wall)
for (bottom, top), (back, front) in zip(sorted(trays, key=lambda b:b[0, 0]),
                                        sorted(subs, key=lambda b:b[0, 0]), strict=True):
    close(top[1], back[1])
    assert np.all(bottom[[0,2]] <= back[[0,2]] + 2e-6) and np.all(top[[0,2]] >= front[[0,2]] - 2e-6)
    for a, b in rails:
        close(b[1], bottom[1])
        assert 0 < a[1] and a[0] < bottom[0] < top[0] < b[0]
        assert bottom[2] <= (a[2]+b[2])/2 <= top[2]
lo, hi = beams[0]
for point in receivers:
    close(point[2], hi[2])
    assert np.all(lo[:2] < point[:2]) and np.all(point[:2] < hi[:2])
print('Verified ten cabinet backs on Earl, six supported sub trays and four fixed-deck receiver contacts.')
