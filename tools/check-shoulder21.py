"""Compare the mounted and archived exports. Check geometry only, never capacity."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH
from seam_truss import roof_height
from survey_deck import mesh_bounds
from survey_fit import ROOT

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
before, after = [Model(Path(p)) for p in sys.argv[1:3]]
release = json.loads((ROOT/'site/assets/vehicle-release.json').read_text())
cfg = json.loads((ROOT/'site'/release['shoulderRails']).read_text())
scene = after.doc['scenes'][after.doc['scene']]['extras']
meta = scene['shoulder_rails']
assert meta['design']==release['shoulderRails']
assert not {'corner_supports','cabin_station_design','bumper_returns','end_connection_design'} & scene.keys()
assert after.doc['asset']['extras']['model_revision']==str(cfg['revision'])
origin = np.array([scene['survey_stations_world_x_m'][0],0,0])
live = list(world_meshes(after))
items = {n['name']:(n,w) for n,w in live}
roles = Counter(n.get('extras',{}).get('floor_role') for n,_ in live)

def retained(model):
    # Include both poses and every built-in donor mesh, including factory recovery gear.
    kept = Counter()
    for n,w in world_meshes(model):
        m = n.get('extras',{})
        if (m.get('floor_layer') in ('wing','guard','deck','primary','fixed floor')
            or m.get('floor_role') in ('swing bar','leaf fittings','wing hinge','brace anchor','brace bolt',
              'travel keeper','travel latch tab','continuous lower chord','front floor strip','upper girder extension')
            or n['name'].startswith('Bus__')):
            digest = hashlib.sha256()
            for _,tri in surfaces(model,n,w):
                digest.update(tri.tobytes())
            kept[n['name'],m.get('floor_pose'),digest.hexdigest()] += 1
    return kept

assert retained(before)==retained(after)
for role in ('curved foot','saddle arm','bearing seat','corner tube post','corner foot','cabin post',
             'cabin header','cabin shoe','cabin joist seat','boxed chassis return','channel web doubler',
             'upper bearer seat','rear channel saddle','provisional bolt-on web plate','front crossmember','rear crossmember'):
    assert not roles[role], role
assert roles['shoulder shoe']==roles['shoulder cap']==roles['shoulder web']==2
assert roles['diagonal web']==4*cfg['bays']
assert roles['cantilever knee']==roles['rail end upright']==roles['end stile']==4
assert roles['lower end chord']==2 and roles['pink X brace']==4
assert roles['rivet symbols']==roles['truss gusset']==2*(cfg['bays']+1)
assert roles['swing bar']==24
def bounds(name):
    return (mesh_bounds(after,*items[name])-origin)/INCH
def cloud(name):
    return np.vstack([tri for _,tri in surfaces(after,*items[name])])
def close(a,b):
    np.testing.assert_allclose(a,b,atol=.002,rtol=0)

roof = (cloud('Bus__Rolled roof')-origin)/INCH
first = bounds(f"Transverse floor joist {cfg['firstJoist']} | fixed")[0,0]
last = bounds(f"Transverse floor joist {cfg['lastJoist']} | fixed")[1,0]
close(last-first,meta['rail_span_in'])
assert first>bounds('Bus__Entrance fixed jamb and stops')[1,0]
for side in ('Driver','Passenger'):
    def name(label):
        return f'Rev 21 | {side} '+label
    chord = bounds(f'Rev 16 | {side} straight pink lower chord')
    shoe = bounds(name('formed shoe'))
    web = bounds(name('rail web'))
    cap = bounds(name('rail cap'))
    for component in (shoe,web,cap):
        close(component[:,0],[first,last])
    close(web[:,2].mean(),chord[:,2].mean())
    close(cap[:,2],chord[:,2])
    close([web[1,1],cap[1,1]],[cap[0,1],chord[0,1]])
    assert chord[0,0]<first<last<chord[1,0]
    vertices = np.unique(((cloud(name('formed shoe'))-origin)/INCH).reshape(-1,3),axis=0)
    for x in (first,last):
        rim = vertices[np.isclose(vertices[:,0],x,rtol=0,atol=.002)]
        assert len(rim)>=6
        for z in np.unique(rim[:,2]):
            close(rim[rim[:,2]==z,1].min(),roof_height(roof,x,z))
    for k in range(1,cfg['bays']+2):
        assert items[name(f'joint {k} symbols')][0]['extras']['symbolic']
    for end,edge in [('front',first),('rear',last)]:
        knee = bounds(name(end+' knee'))
        assert knee[0,0]<edge<knee[1,0]
        close(knee[0,1],chord[1,1])
        close(knee[1,1],bounds('Continuous side bearer | fixed')[0,1])
        assert bounds('Rev 21 | '+end+' full tie')[0,2] <= chord[0,2]+.002
        assert bounds('Rev 21 | '+end+' full tie')[1,2] >= chord[1,2]-.002
print(f'Two {last-first:.1f} in trial rails at ±{meta["axis_in"]:.3f} in. Both end walls, four knees and all frame symbols verified.')
print('Donor geometry, fixed floor, swing hardware and both sets of wing poses match Rev 20. No post or body capacity inferred.')

# Unlike the panel test, include both folded and deployed hardware. Check each
# pose independently against the new fixed members, never against one another.
penetrations = runpy.run_path(str(ROOT/'tools/check-panel-clearance.py'))['penetrations']
parts = [n['name'] for n,w in live if n.get('extras',{}).get('floor_layer')=='shoulder rails']
others = [n['name'] for n,w in live if n.get('extras',{}).get('floor_role') in
          ('swing bar','travel latch tab','brace anchor','brace bolt','travel keeper','leaf fittings','wing hinge')
          or n.get('extras',{}).get('floor_layer')=='wing' or n['name'].startswith('Bus__Roof seam')]

def triangles(k):
    a = cloud(k)
    return a[np.linalg.norm(np.cross(a[:,1]-a[:,0],a[:,2]-a[:,0]),axis=1)>1e-10]

cache = {k:triangles(k) for k in parts+others}
boxes = {k:(v.min((0,1)),v.max((0,1))) for k,v in cache.items()}
for k in parts:
    low,high = boxes[k]
    for j in others:
        if (low>boxes[j][1]).any() or (high<boxes[j][0]).any():
            continue
        a,b = cache[k],cache[j]
        lo,hi = b.min(1),b.max(1)
        for tri in a:
            mask = ((hi>=tri.min(0)-2e-6)&(lo<=tri.max(0)+2e-6)).all(1)
            if mask.any() and penetrations(tri,b[mask],a,lambda i:b).any():
                raise ValueError(f'{k} intersects {j}')
print('No new intersections with the roof seam strips or wing hardware in either endpoint pose.')
# Only these three plate components have closed, thickness-specific meshes.
# Never use the solid tube display envelopes as an installed steel takeoff.
density = json.loads((ROOT/'site/structural/iteration-06-materials.json').read_text())['densityKgM3']
volume = Counter()
for n,w in live:
    role = n.get('extras',{}).get('floor_role')
    if role in ('shoulder shoe','shoulder web','shoulder cap'):
        a,b,c = (cloud(n['name'])-origin).transpose(1,0,2)
        v = np.sum(np.cross(a,b)*c)/6
        assert v>0
        volume[role] += v
mass = {role:float(v*density/.45359237) for role,v in volume.items()}
print('Both shoulders, lb at display thickness:', {k:round(v,2) for k,v in mass.items()},round(sum(mass.values()),2))
page = (ROOT/'site/structural/iteration-21.html')
if page.exists():
    assert f'{sum(mass.values()):.0f} lb' in page.read_text()
