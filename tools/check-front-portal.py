"""Measure Rev 14 from exported triangles and verify front interface geometry."""
from collections import defaultdict
from pathlib import Path
import runpy
import sys

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH
from survey_fit import ROOT, donor_datums
from survey_deck import mesh_bounds
from seam_truss import obstructed

model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model'](Path(sys.argv[1]))
live = list(world_meshes(model))
geom = defaultdict(list)
for node,w in live:
    geom[node['name']].append(mesh_bounds(model,node,w))
def only(name):
    b, = geom[name]
    return b
roles = defaultdict(list)
front = []
for n,w in live:
    if n.get('extras',{}).get('floor_layer')=='front portal':
        front.append((n,w))
        roles[n['extras']['floor_role']].append(mesh_bounds(model,n,w))
assert {k:len(v) for k,v in roles.items()} == dict(post=2,**{'trial rail cap':2,'trial hanger':4,
    'trial sill':1,'deck header':1,'lower tie':1,'cross brace':2,'nose strut':2,'backstay':2})
assert not any(n['name'].startswith(('Front post shoe','Transverse sill seat','Front corner post',
                                    'Front portal','Front transverse sill','Portal knee brace','Side knee brace')) for n,_ in live)
assert len([1 for n,_ in live if n.get('extras',{}).get('floor_role')=='curved foot'])==16
close = lambda x,y: np.testing.assert_allclose(x,y,rtol=0,atol=2e-6)
sill, = roles['trial sill']
header, = roles['deck header']
bumper = donor_datums(model.doc)[0]
station = sill[:,0].mean()
info = model.doc['scenes'][model.doc['scene']]['extras']
close(info['portal_x_world_m']['front'],station)
legs = np.array(roles['post'])
first,last = legs[:,0,0].min(),legs[:,1,0].max()
jamb = only('Bus__Entrance fixed jamb and stops')[1,0]
arch = min(only('Bus__Front wheelhouse '+i)[0,0] for i in ('1','-1'))
mirrors = [b for name,boxes in geom.items() if name.startswith('Bus__Mirror ') for b in boxes]
assert len(mirrors)==4
aft_mirror = max(b[1,0] for b in mirrors)
assert first>max(aft_mirror,jamb) and last<arch
close(legs[:,0,1],sill[1,1])
close(legs[:,1,1],header[0,1])
for cap,side in zip(roles['trial rail cap'],('driver','passenger')):
    rail=only('Bus__Front chassis section '+side)
    close(cap[0,1],rail[1,1])
    assert cap[0,2]<rail[0,2]<rail[1,2]<cap[1,2]
    for hanger in [b for b in roles['trial hanger'] if b[0,2]*cap[0,2]>0]:
        close(hanger[:,1],[sill[1,1],cap[0,1]])
        assert hanger[1,2]<rail[0,2] or hanger[0,2]>rail[1,2]
bearer=geom['Continuous side bearer | fixed'][0]
close(header[1,1],bearer[0,1])
# Every new element must clear Earl's fixed mesh, except the cap bearing faces.
# The bevelled diagonals have a lower bound above every mirror and door position.
obstacles=[(n,w) for n,w in live if n['name'].startswith('Bus__') or
           n.get('extras',{}).get('floor_pose') in ('folded','event')]
for n,w in front:
    role=n['extras']['floor_role']
    b=mesh_bounds(model,n,w)
    for k,v in obstacles:
        box=mesh_bounds(model,k,v)
        if np.any(b[0]>=box[1]-2e-6) or np.any(box[0]>=b[1]-2e-6):continue
        if role in ('nose strut','backstay'):
            raise AssertionError((n['name'],k['name'],'overlapping obstacle envelope'))
        for _,t in surfaces(model,k,v):
            if obstructed(w,t,(t.min(1),t.max(1))):raise AssertionError((n['name'],k['name']))
# The entry-door check separately exercises 101 positions inside its jamb stations.
runpy.run_path(str(ROOT/'tools/check-earl-entry-door.py'))['verify'](model)
for strut in roles['nose strut']:
    close(strut[0,0],bearer[0,0])
L=(station-bearer[0,0])/INCH
depth=(header[1,1]-roles['lower tie'][0][:,1].mean())/INCH
print(f'From front bumper: station {(station-bumper)/INCH:.2f} in; overhang {L:.2f} in; '
      f'local truss lever arm {depth:.2f} in.')
print(f'Longitudinal post gaps: mirror {(first-aft_mirror)/INCH:.2f}, door {(first-jamb)/INCH:.2f}, '
      f'wheelhouse {(arch-last)/INCH:.2f} in. Width {np.ptp(sill[:,2])/INCH:.2f}, static ground {sill[0,1]/INCH:.2f} in.')
# Free body of the transverse sill only, for a unit load on one post.
caps = sorted(b[:,2].mean() for b in roles['trial rail cap'])
post_z = max(b[:,2].mean() for b in roles['post'])
near = (post_z-caps[0])/(caps[1]-caps[0])
far = 1-near
assert near>1 and far<0
close(near*caps[1]+far*caps[0],post_z)
print(f'Sill only, one post loaded: near rail {near:+.3f} P, far rail {far:+.3f} P; '
      f'outboard arm {(post_z-caps[1])/INCH:.2f} in.')
print('Steel envelopes and fitted static donor checked. Hanger hardware, suspension travel and actual underbody fit remain open.')
