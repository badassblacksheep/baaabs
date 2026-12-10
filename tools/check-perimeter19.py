"""Check Rev 19 wall planes, brace contacts, matched bumper tubes and board extents."""
from collections import Counter
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from body_workshop import world_meshes
from field10 import INCH
from survey_deck import mesh_bounds
from survey_fit import ROOT

model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model'](Path(sys.argv[1]))
scene = model.doc['scenes'][model.doc['scene']]['extras']
config = json.loads((ROOT/'site'/scene['perimeter_design']).read_text())
origin = [scene['survey_stations_world_x_m'][0], 0, 0]
live = list(world_meshes(model))
items = {n['name']:(n,w) for n,w in live}
def box(name):
    return (mesh_bounds(model,*items[name])-origin)/INCH

def close(a,b):
    np.testing.assert_allclose(a,b,atol=.002,rtol=0)

roles = Counter(n.get('extras',{}).get('floor_role') for n,w in live)
assert [roles[r] for r in ('end stile','terminal side web','pink X brace','lower end chord','upper end chord')]==[4,4,12,6,2]
front,rear = (box('Rev 17 | front transverse beam'),box('Rev 19 | rear transverse beam'))
close(np.diff(front,axis=0),np.diff(rear,axis=0))
close(front[:,2],rear[:,2])
assert not roles['boxed toe']
tube = config['crossBrace']
for end,beam in [('front',front),('rear',rear)]:
    chord_name, = [n['name'] for n,w in live if n.get('extras',{}).get('floor_role')=='upper end chord'
                   and n['extras']['end']==end]
    wall = box(chord_name)[:,0].mean()
    lower = box(f'Rev 19 | {end} center lower transverse chord')
    close(lower[:,0].mean(),wall)
    close(beam[:,0].mean(),wall)
    for side,sign in [('driver',1),('passenger',-1)]:
        post = box(f'Rev 18 | {end} {side} corner tube')
        close(post[:,0].mean(),wall)
        close(box(f'Rev 17 | {end} {side} tube foot')[0,1],beam[1,1])
        axis = box(f'Rev 16 | {side.title()} straight pink lower chord')[:,2].mean()
        girder, = [mesh_bounds(model,n,w) for n,w in live if n.get('extras',{}).get('floor_role')=='Continuous side bearer' and sign*w[2,3]>0]
        close(axis,girder[:,2].mean()/INCH)
        close(box(f'Rev 19 | {end} {side} end stile')[:,2].mean(),axis)
        close(box(f'Rev 19 | {end} {side} terminal web')[:,2].mean(),axis)
        for k in range(1,9):
            for hand in ('forward','aft'):
                _,w = items[f'{side.title()} R{k} {hand} web']
                close([w[2,3]/INCH,w[2,0]], [axis,0])
    for hand in ('rising','falling'):
        brace = box(f'Rev 19 | {end} wall {hand} diagonal')
        close(brace[:,0],wall+np.array([-.5,.5])*tube['plateThickness'])
        close(brace[:,2],lower[:,2])

minimum_brace_height = box('Bus__Rolled roof')[1,1]+config['cabinBraceRoofClearanceIn']
for side in ('driver','passenger'):
    columns = [box(f'Rev 18 | {station} cabin {side} column') for station in ('forward','aft')]
    for hand in ('rising','falling'):
        brace = box(f'Rev 19 | {side} cabin bay {hand} diagonal')
        close(brace[:,0],[columns[0][1,0],columns[1][0,0]])
        close(np.diff(brace[:,2]),tube['plateThickness'])
        assert brace[0,1]>=minimum_brace_height and brace[1,1]<columns[0][1,1]
        assert columns[0][0,2]<brace[0,2]<brace[1,2]<columns[0][1,2]

for station in ('forward','aft'):
    header = box(f'Rev 18 | {station} cabin header')
    left,right = [box(f'Rev 18 | {station} cabin {side} column') for side in ('passenger','driver')]
    for hand in ('rising','falling'):
        brace = box(f'Rev 19 | {station} cabin bay {hand} diagonal')
        close(brace[:,2],[left[1,2],right[0,2]])
        close(brace[:,0].mean(),header[:,0].mean())
        close(np.diff(brace[:,0]),tube['plateThickness'])
        assert brace[0,1]>=minimum_brace_height and brace[1,1]<header[0,1]

base = json.loads((ROOT/'site/assets/earl-deck-model.json').read_text())['candidate']['deckWidthIn']
half = base/2-config['coreTrimPerSideIn']
close(box('Rev 16 | fixed front deck strip')[:,2],[-half,half])
wing_design = json.loads((ROOT/'site/structural/floor-09/design.json').read_text())
for side in ('Driver','Passenger'):
    for i in range(1,4):
        leaf = box(f'{side} wing {i} | event')
        close(sorted(abs(leaf[:,2])),[half,half+wing_design['wingProjectionIn']])
print('Verified four vertical walls, two end-wall Xs and four above-roof cabin Xs, two matching bumper beams and six deployed wing leaves.')
