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
