"""Check the installed roof saddles, truss connections, finishes and support gaps."""
from collections import Counter
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH, seams
from floor09_assembly import floor_recipe
from seam_truss import roof_height
from survey_deck import mesh_bounds
from survey_fit import ROOT

model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model'](Path(sys.argv[1]))
doc = model.doc
scene = doc['scenes'][doc['scene']]['extras']
config = json.loads((ROOT/'site'/scene['seam_truss']['design']).read_text())
live = list(world_meshes(model))
roof,world = next((n,w) for n,w in live if n['name']=='Bus__Rolled roof')
skin = np.vstack([tri for _,tri in surfaces(model,roof,world)])
close = np.testing.assert_allclose
lower, webs, chords, bearers, feet = {}, [], [], {}, {}
solid_volume = 0.
roles = Counter()
for n,w in live:
    meta = n.get('extras',{})
    role = meta.get('floor_role')
    assert not n['name'].startswith(('Body shore ','Provisional body landing |','Upper bearing plate |'))
    if role=='Continuous side bearer':
        bearers['Driver' if w[2,3]>0 else 'Passenger'] = mesh_bounds(model,n,w)
    if meta.get('floor_layer')!='seam truss':
        continue
    assert meta['road_retained'] and meta['floor_pose']=='fixed'
    roles[role]+=1
    side = meta['side']
    primitive, = doc['meshes'][n['mesh']]['primitives']
    material = doc['materials'][primitive['material']]
    color = {'curved foot':'electric teal','bearing seat':'electric teal',
             'diagonal web':'electric lime','lower chord':'hot pink'}[role]
    assert material['extras']=={'floor_pose':'fixed','deck_color':color}
    if role in ('diagonal web','lower chord'):
        ends = [w[:3,3]-w[:3,0]/2,w[:3,3]+w[:3,0]/2]
        (webs if role=='diagonal web' else chords).append((side,*ends))
        continue
    _,tri = next(surfaces(model,n,w))
    local = tri-tri.mean(axis=(0,1))
    solid_volume += abs(np.einsum('ij,ij->i',local[:,0],np.cross(local[:,1],local[:,2])).sum()/6)
    pts = np.unique(tri.reshape(-1,3),axis=0)
    lo,hi = pts.min(0),pts.max(0)
    x,_,z = (lo+hi)/2
    key = side,meta['seam']
    if role=='bearing seat':
        # Centerline sits half a lower-chord thickness above the flat seat.
        lower[key] = np.array([x,hi[1]+config['tubeEnvelopeIn']*INCH/2,z])
        continue
    assert key not in feet
    feet[key] = x
    station = int(meta['seam'][1:])-1
    close(x,scene['roof_front_world_x_m']+seams()[station]*INCH,atol=1e-6,rtol=0)
    close(z,(1 if side=='Driver' else -1)*config['footCenterFromCenterlineIn']*INCH,atol=1e-6)
    close((hi-lo)[[0,2]],np.array([config['footLengthAlongIn'],config['footWidthAcrossIn']])*INCH,atol=1e-6)
    for row in (lo[0],hi[0]):
        ring = pts[pts[:,0]==row]
        zs = np.unique(ring[:,2])
        underside = np.array([ring[ring[:,2]==k,1].min() for k in zs])
        heights = [roof_height(skin,row,k) for k in zs]
        close(underside,heights,atol=2e-6,rtol=0)
        # The transverse bearing has a crown and both longitudinal edges are straight in plan.
        chord = np.interp(zs,[zs[0],zs[-1]],underside[[0,-1]])
        assert (underside-chord).max()>.001
permanent = 'rail_station_design' in scene
assert roles==Counter({'curved foot':16,'bearing seat':16,'diagonal web':32,'lower chord':0 if permanent else 14})
if permanent:
    # The lower work points now lie over the outer saddle arms.
    for n,w in live:
        meta=n.get('extras',{})
        if meta.get('floor_role')=='continuous lower chord':
            bb=mesh_bounds(model,n,w)
            for key,p in lower.items():
                if key[0]==meta['side']: p[1:]=bb.mean(axis=0)[1:]

assert lower.keys()==feet.keys()
for side in bearers:
    nodes = [lower[side,'R'+str(k)] for k in range(1,9)]
    for a,b in ([] if permanent else zip(nodes,nodes[1:])):
        assert any(s==side and np.allclose(a,p) and np.allclose(b,q) for s,p,q in chords)
    for a in nodes:
        ends = [q for s,p,q in webs if s==side and np.allclose(a,p)]
        assert len(ends)==2 and ends[0][0]<ends[1][0]
        for q in ends:
            beam = bearers[side]
            assert beam[0,0]<q[0]<beam[1,0]
            close(q[1:],[beam[0,1],beam[:,2].mean()],atol=2e-6)
    anchors = sorted({round(q[0],6) for s,p,q in webs if s==side})
    assert len(anchors)==9

# Compare longitudinal support spacing under identical end-portal assumptions.
bumper = scene['survey_stations_world_x_m'][0]
prior = [p for p in floor_recipe(True,bumper,False)['parts'] if p['layer']=='shores']
old = sorted({p['points'][0][0]+bumper for p in prior if p['kind']=='line'})
assert len(old)==5
def gaps(xs):
    ends = scene['portal_x_world_m']
    points = sorted([ends['front'],*xs,ends['rear']])
    gap = lambda v: max(np.diff(v))/INCH
    return gap(points), max(gap([v for v in points if v!=inactive]) for inactive in xs)
old_gaps = gaps(old)
new_gaps = gaps(sorted(x for (s,_),x in feet.items() if s=='Driver'))
print('Longest support gap (all seated / any one intermediate seat inactive): '
      f'{old_gaps[0]:.1f} / {old_gaps[1]:.1f} in before, {new_gaps[0]:.1f} / {new_gaps[1]:.1f} in after.')
print('Verified 16 roof-contact footprints and 32 diagonal webs.')
if permanent:
    # The archived mass sensitivity below assumes the old segmented chords.
    sys.exit(0)

# Bare-steel sensitivity only. Use the same nominal wall convention as the
# five-pair study and the existing square web section for the trial trusses.
materials = json.loads((ROOT/'site/structural/iteration-06-materials.json').read_text())
frame = json.loads((ROOT/'site/assets/earl-deck-model.json').read_text())['candidate']
def tube_area(width,wall):
    return width**2-(width-2*wall)**2
shore = frame['shoreGeometry']
old_area = tube_area(shore['tubeWidthM'],shore['tubeWallM'])
prior_volume = 0.
for part in prior:
    a,b = np.asarray(part['points'])
    prior_volume += np.linalg.norm(b-a)*old_area if part['kind']=='line' else np.prod(abs(b-a))
web = next(m for m in frame['members'] if m['name']=='Truss vertical driver 1')
wall = web['wall']/materials['designWallFactor']
run = sum(np.linalg.norm(b-a) for _,a,b in webs+chords)
new_volume = solid_volume+run*tube_area(config['tubeEnvelopeIn']*INCH,wall)
weights = np.array([prior_volume,new_volume])*materials['densityKgM3']/.45359237
print(f'Changed steel only, assuming {wall/INCH:g} in tube walls: '
      f'{weights[0]:.0f} lb in five shore pairs and plates, {weights[1]:.0f} lb in trusses and feet.')
