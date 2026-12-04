"""Check that Earl's downloadable glTF carries the same working joints as the viewer."""
from collections import Counter
import math
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_windshield import verify as verify_windshield
from earl_windows import verify_windows
from survey_fit import ROOT

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
model = Model(Path(sys.argv[1]))
doc = model.doc
scene = doc['scenes'][doc['scene']]
motions = {i:n for i,n in enumerate(doc['nodes']) if 'earlMotion' in n.get('extras',{})}
counts = Counter(n['extras']['earlMotion']['group'] for n in motions.values())
assert counts == {'entry':2, 'windows':24, 'exits':3, 'bays':4}, counts
targets = set()
for group, name in scene['extras']['opening_clips'].items():
    clip, = [a for a in doc['animations'] if a['name'] == name]
    assert len(clip['channels']) == counts[group]
    for channel in clip['channels']:
        i = channel['target']['node']
        assert i not in targets
        targets.add(i)
        n = motions[i]
        motion = n['extras']['earlMotion']
        assert motion['group'] == group and n['extras']['road_retained']
        sampler = clip['samplers'][channel['sampler']]
        times = read_accessor(model,sampler['input']).ravel()
        goal = read_accessor(model,sampler['output'])
        assert times[0] == 0 and times[-1] == 1 and np.all(np.diff(times) > 0)
        assert len(times) == len(goal) and sampler['interpolation'] == 'LINEAR'
        path = channel['target']['path']
        if 'translation' in motion:
            assert path == 'translation'
            rest = np.array(n.get('translation',[0.,0.,0.]))
            opened = rest + motion['translation']
        else:
            assert path == 'rotation'
            rest = np.array([0.,0.,0.,1.])
            half = motion['angle']/2
            opened = np.r_[np.array(motion['axis'])*math.sin(half), math.cos(half)]
        start, end = motion.get('range',[0.,1.])
        for t,v in zip(times,goal,strict=True):
            np.testing.assert_allclose(v, rest if t < end-1e-6 else opened, atol=1e-6, rtol=0)
        np.testing.assert_allclose(times, sorted({0.,start,end,1.}),atol=1e-6,rtol=0)
assert targets == motions.keys()
verify_windshield(model)
verify_windows(model)
print('Verified 33 independent hinge and sash tracks in four glTF clips.')

# Inspect world positions in the exported donor, including the existing translations.
donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
fixtures = {doc['nodes'][i]['name']:doc['nodes'][i] for i in donor['children']}
def points(label):
    n = fixtures['Bus__'+label]
    return np.concatenate([read_accessor(model,p['attributes']['POSITION'])
                           for p in doc['meshes'][n['mesh']]['primitives']]) + n.get('translation',[0,0,0])

floor = points('Underside')[:,1].max()
seat, pedals = points('Driver seat cushion'), points('Driver pedals')
wheel, cluster = points('Driver steering wheel and column'), points('Driver instrument cluster')
switches = points('Driver side switch console')
assert min(seat[:,2]) > 0 and max(pedals[:,0]) < min(seat[:,0])
assert max(cluster[:,0]) < np.median(wheel[:,0]) < np.median(seat[:,0])
assert min(switches[:,2]) > max(seat[:,2]) and min(seat[:,1]) > floor
np.testing.assert_allclose(points('Driver seat tracks')[:,1].min(),floor,atol=1e-6)
bench, shelf = points('Rear bench seat and backrest'), points('Rear emergency exit sill')
cover, jamb = points('Rear engine compartment cover'), points('Rear emergency window jamb')
assert bench[:,2].min() < -.9 and bench[:,2].max() > .9
assert bench[:,0].mean() < shelf[:,0].mean() < jamb[:,0].min()
assert cover[:,1].max() <= shelf[:,1].max() < jamb[:,1].min()
assert bench[:,1].max() < jamb[:,1].min()
np.testing.assert_allclose(cover[:,1].min(),floor,atol=1e-6)
leaf = fixtures['Bus__Rear emergency window']
origin = np.array(leaf['translation'])
relative = points('Rear emergency window')-origin
for angle in np.linspace(0.,leaf['extras']['earlMotion']['angle'],31):
    bottom = origin[1]+(relative[:,0]*math.sin(angle)+relative[:,1]*math.cos(angle)).min()
    assert bottom > max(bench[:,1].max(),shelf[:,1].max())
print('Verified cabin floor bearings, driver controls and rear exit swing above the bench and sill.')

# Both stationary thresholds meet the slab across the full side opening.
# Sweep the moving lower door skin past the outermost edge of each threshold.
slab = points('Underside')
for label, sign in (('Driver emergency exit',1),('Curb emergency exit',-1)):
    leaf = fixtures['Bus__'+label]
    sill = points(label+' threshold')
    walk = sill[np.isclose(sill[:,1],floor,atol=1e-6)]
    a,b,_,_ = leaf['extras']['opening_m']
    np.testing.assert_allclose([walk[:,0].min(),walk[:,0].max()], [a,b], atol=1e-6)
    np.testing.assert_allclose((sign*walk[:,2]).min(), (sign*slab[:,2]).max(), atol=1e-6)
    jamb = points(label+' jamb')
    np.testing.assert_allclose([sill[:,1].min(),sill[:,1].max()], [jamb[:,1].min(),floor], atol=1e-6)
    # Clip all door triangles to the height band swept by the fixed apron.
    # The rotation axis is vertical, so their height is constant during travel.
    band = []
    for p in doc['meshes'][leaf['mesh']]['primitives']:
        xyz = read_accessor(model,p['attributes']['POSITION'])
        for face in xyz[read_accessor(model,p['indices']).reshape(-1,3)]:
            height = face[:,1]+leaf['translation'][1]
            band.extend(face[height<=floor])
            for i,j in ((0,1),(1,2),(2,0)):
                if (height[i]-floor)*(height[j]-floor) < 0:
                    band.append(face[i]+(face[j]-face[i])*((floor-height[i])/(height[j]-height[i])))
    band = np.asarray(band)
    for angle in np.linspace(0,leaf['extras']['earlMotion']['angle'],101):
        z = leaf['translation'][2]-np.sin(angle)*band[:,0]+np.cos(angle)*band[:,2]
        assert (sign*z).min() > (sign*sill[:,2]).max(), label+' clips its threshold'
print('Verified walking thresholds at both side exits through the full outward swing.')
