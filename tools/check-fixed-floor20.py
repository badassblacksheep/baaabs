"""Compare the exported fixed floors, verify bearing and clearance, and weigh the changed steel."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH
from seam_truss import obstructed
from survey_deck import mesh_bounds
from survey_fit import ROOT

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
before, after = [Model(Path(p)) for p in sys.argv[1:3]]
scene = after.doc['scenes'][after.doc['scene']]['extras']
config = json.loads((ROOT/'site'/scene['fixed_floor_design']).read_text())
origin = np.array([scene['survey_stations_world_x_m'][0],0,0])
materials = json.loads((ROOT/'site/structural/iteration-06-materials.json').read_text())
density = materials['densityKgM3']*INCH**3/0.45359237
old_floor = json.loads((ROOT/'site/structural/modular-07/design.json').read_text())['deck']
brace_wall = next(s['nominalWallM']/INCH for g in materials['groups'] for s in g['members']
                  if s['name']=='Roof bay 1 diagonal')
old_wall = old_floor['frameSectionIn'][2]

def close(a,b):
    np.testing.assert_allclose(a,b,atol=.002,rtol=0)

def old_group(name):
    if name in ('Transverse floor joist 1 | fixed','Rev 19 | front upper transverse chord'):
        return 'header'
    if name.startswith('Center seam block '):
        return 'angles'
    if name.startswith('Plan diagonal '):
        return 'straps'

def signatures(model):
    out = Counter()
    for n,w in world_meshes(model):
        if n.get('extras',{}).get('floor20_family') or old_group(n['name']):
            continue
        if 'floor_role' in n.get('extras',{}):
            digest = hashlib.sha256()
            for prim,t in surfaces(model,n,w):
                digest.update(t.tobytes())
                digest.update(model.doc['materials'][prim['material']]['name'].encode())
            out[n['name'],digest.digest()] += 1
    return out

assert signatures(before)==signatures(after), 'Retained floor or wing geometry changed'
old_mass, mass = defaultdict(float), defaultdict(float)
for n,w in world_meshes(before):
    key = old_group(n['name'])
    if not key:
        continue
    size = np.linalg.norm(w[:3,:3],axis=0)/INCH
    if n['name'].startswith('Rev 19'):
        size = np.ptp(mesh_bounds(before,n,w),axis=0)/INCH
    width,depth,length = sorted(size)
    wall = brace_wall if key=='straps' else old_wall  # Prior end chord wall assumed.
    old_mass[key] += length*(width*depth-(width-2*wall)*(depth-2*wall))*density

steel = {}
parts = []
candidate = list(world_meshes(after))
header_node = next((n,w) for n,w in candidate if n.get('extras',{}).get('floor20_family')=='header')
deck_height = ((mesh_bounds(after,*header_node)-origin)/INCH)[:,1]
for n,w in candidate:
    name = n['name']
    assert not old_group(name), f'Superseded member still installed: {name}'
    tag = n.get('extras',{})
    bbox = (mesh_bounds(after,n,w)-origin)/INCH
    if bbox[1,1] < deck_height[0]-.002 or bbox[0,1] > deck_height[1]+.002:
        continue
    triangles = (np.concatenate([t for _,t in surfaces(after,n,w)])-origin)/INCH
    family = tag.get('floor20_family')
    if family:
        assert tag['road_retained'] and tag['floor_pose']=='fixed'
        a = triangles-triangles.mean(axis=(0,1))
        vol = np.einsum('ij,ij->i',a[:,0],np.cross(a[:,1],a[:,2])).sum()/6
        assert vol > 0
        mass[family] += vol*density
    steel[name] = bbox
    parts.append((name,tag,triangles,bbox))

counts = Counter(e.get('floor20_family') for _,e,_,_ in parts)
assert [counts[k] for k in ('header','angles','straps','tabs')]==[1,18,12,24]
header = steel['Rev 20 | combined front floor joist and end chord']
floor = steel['Plywood face 1 | fixed']
close(header[1,1],floor[0,1])
assert header[0,0] < floor[0,0] < header[1,0]
joists = [header]+[steel[f'Transverse floor joist {i} | fixed'] for i in range(2,20)]
for i,(left,right) in enumerate(zip(joists,joists[1:]),1):
    angle = steel[f'Rev 20 | center seam angle {i}']
    close(angle[:,0],[left[1,0],right[0,0]])
    close(angle[1,1],floor[0,1])
    close(angle[:,2],[-config['seamAngle']['leg']/2,config['seamAngle']['leg']/2])
for bay in range(1,7):
    upper = steel[f'Rev 20 | bay {bay} driver tension strap']
    lower = steel[f'Rev 20 | bay {bay} passenger tension strap']
    close(upper[0,1]-lower[1,1],config['strap']['tierClearance']+config['endTab']['thickness'])
    for hand,strap in [('driver',upper),('passenger',lower)]:
        close(strap[:,2],header[:,2])
        for end in ('front','rear'):
            tab = steel[f'Rev 20 | bay {bay} {hand} {end} strap tab']
            close(tab[1,1],strap[0,1])
            assert any(abs(tab[i,2]-header[i,2])<.002 for i in (0,1))

# The fitted bars and tabs are sheared rectangular prisms. Test their interiors
# against the surrounding exported meshes in both poses. Face contact is intentional.
for name,tag,t,box in parts:
    if tag.get('floor20_family') not in ('tabs','straps'):
        continue
    points = t.reshape(-1,3)
    low,high = box
    ends = [points[np.isclose(points[:,2],z,atol=.002,rtol=0),0] for z in box[:,2]]
    centers = [(e.max()+e.min())/2 for e in ends]
    widths = [np.ptp(e) for e in ends]
    close(*widths)
    matrix = np.eye(4)
    matrix[:3,3] = [np.mean(centers),box[:,1].mean(),box[:,2].mean()]
    matrix[:3,:3] = np.array([[widths[0],0,centers[1]-centers[0]],
                              [0,high[1]-low[1],0],[0,0,high[2]-low[2]]])*.9999
    for other,_,obstacle,ob in parts:
        if other==name or np.any(ob[1]<=low+.001) or np.any(ob[0]>=high-.001):
            continue
        assert not obstructed(matrix,obstacle,(obstacle.min(1),obstacle.max(1))), (name,other)

for k in ('header','angles','straps','tabs'):
    print(f'{k}: {old_mass[k]:.2f} -> {mass[k]:.2f} lb')
print(f'Changed steel: {sum(old_mass.values()):.2f} -> {sum(mass.values()):.2f} lb')
