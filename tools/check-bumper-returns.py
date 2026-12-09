"""Check the released pickup steel against Earl, allowing only the modeled mating faces."""
from pathlib import Path
import runpy
import sys

import numpy as np

from body_workshop import world_meshes, surfaces
from survey_fit import ROOT


def inspect(model):
    clearance = runpy.run_path(str(ROOT/'tools/check-panel-clearance.py'))
    penetrations, eps = clearance['penetrations'], clearance['EPS']
    parts = {}
    for node,world in world_meshes(model):
        name = node['name']
        if not name.startswith(('Bus__','Rev 17 |')) and not name.endswith(('corner angle','corner tube','rear transverse beam')):
            continue
        t = np.concatenate([tri for _,tri in surfaces(model,node,world)])
        t = t[np.linalg.norm(np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]),axis=1)>1e-10]
        if len(t):
            parts[name] = t,t.min(1),t.max(1)
    donors = {name:data for name,data in parts.items() if name.startswith('Bus__')}
    changes = {name:data for name,data in parts.items() if name not in donors}
    upgraded = 'cabin_station_design' in model.doc['scenes'][model.doc['scene']]['extras']
    perimeter = 'perimeter_design' in model.doc['scenes'][model.doc['scene']]['extras']
    assert len(changes) == (20 if perimeter else 21 if upgraded else 19)
    for name,(mesh,mins,maxs) in changes.items():
        contacts = set()
        for obstacle,(other,lo,hi) in donors.items():
            if np.any(hi.max(0)<mins.min(0)-eps) or np.any(lo.min(0)>maxs.max(0)+eps):
                continue
            for tri,low,high in zip(mesh,mins,maxs):
                near = np.all((hi>=low-eps)&(lo<=high+eps),axis=1)
                if near.any() and penetrations(tri,other[near],mesh,lambda j:other).any():
                    contacts.add(obstacle)
                    break
        expected = set()
        if name.endswith('rail web plate'):
            side = 'driver' if 'driver' in name else 'passenger'
            expected = {'Bus__Front chassis section '+side}
        if name.endswith(('channel web doubler','channel saddle')):
            expected = {'Bus__Rear End channel'}
        assert contacts == expected, (name,contacts,expected)
    print(f'{len(changes)} corner-post and pickup parts checked against the donor surfaces.')


if __name__ == '__main__':
    Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    inspect(Model(Path(sys.argv[1])))
