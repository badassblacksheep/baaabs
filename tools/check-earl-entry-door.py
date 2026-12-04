"""Verify entrance-door swing, clear width, step levels and mirror clearance in the export."""
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix, transform_points
from field10 import INCH, reading

ROOT = Path(__file__).resolve().parents[1]
Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']


def verify(model):
    doc, nodes = model.doc, model.doc['nodes']
    donor = next(n for n in nodes if n['name']=='DONOR_BUS')
    parts = {nodes[i]['name']:nodes[i] for i in donor['children']}
    def coords(node):
        return np.concatenate([transform_points(read_accessor(model,p['attributes']['POSITION']),node_matrix(node))
                               for p in doc['meshes'][node['mesh']]['primitives']])
    mirror_x = coords(parts['Bus__Mirror 1 housing'])[:,0].max()
    frame = coords(parts['Bus__Entrance fixed jamb and stops'])
    inner_jamb = np.unique(frame[:,0])[1:-1]
    assert len(inner_jamb)==2
    leafs = []
    for label in ('front','rear'):
        pivot = parts['Bus__Entrance '+label+' leaf pivot']
        motion = pivot['extras']['earlMotion']
        np.testing.assert_array_equal(motion['axis'], [0,1,0])
        assert motion['group']=='entry'
        glass, = [nodes[i] for i in pivot['children'] if 'tall glass' in nodes[i]['name']]
        primitive, = doc['meshes'][glass['mesh']]['primitives']
        assert doc['materials'][primitive['material']]['alphaMode']=='BLEND'
        assert np.ptp(coords(glass)[:,1]) > 1.75
        assert len(np.unique(coords(glass),axis=0))==4
        leafs.append((np.concatenate([coords(nodes[i]) for i in pivot['children']]),
                      np.array(pivot['translation']), motion))
    # Exercise the time-offset motion in both directions. The outside corners of
    # the forward extrusion must clear the real mirror throughout travel.
    for progress in np.linspace(0,1,101):
        posed = []
        for points, origin, motion in leafs:
            start,end = motion['range']
            angle = np.clip((progress-start)/(end-start),0,1)*motion['angle']
            c,s = np.cos(angle),np.sin(angle)
            rotation = np.array([[c,0,s],[0,1,0],[-s,0,c]])
            posed.append(points@rotation.T+origin)
        forward, rear = posed
        assert forward[:,0].min()>max(mirror_x,inner_jamb[0])
        assert rear[:,0].max()<inner_jamb[1]
        assert rear[:,0].min() >= forward[:,0].max() - 3.e-6
        if progress==0:
            assert rear[:,0].min()-forward[:,0].max()<.004
        elif progress==1:
            assert max(p[:,2].min() for p in posed) < -1.55
            np.testing.assert_allclose(rear[:,0].min()-forward[:,0].max(),28.5*.0254,atol=2.e-6)
    step = coords(parts['Bus__Entrance step nosings'])
    levels=np.unique(step[:,1].round(5))
    exposed=levels[1::2]
    assert len(exposed)==4 and all(np.diff(exposed) > .18)
    landing_height=coords(parts['Bus__Underside'])[:,1].max()
    np.testing.assert_allclose(exposed[-1],landing_height+.0024,atol=2e-5)
    cabin = json.loads((ROOT/'site/survey-results/underbody.json').read_text())['cabin']
    ground = coords(parts['Bus__Front tire 1'])[:,1].min()
    np.testing.assert_allclose(landing_height-ground, cabin['finishedFloorAboveGroundIn']*INCH, atol=1e-6)
    ceiling = coords(parts['Bus__Cabin inner sheet finishes'])
    np.testing.assert_allclose(ceiling[:,1].max()-landing_height, reading('INT-003')*INCH, atol=1e-6)

    # Check each exported face against the entire front channel envelope, a
    # stronger condition than checking against just its thin web and flanges.
    channel = coords(parts['Bus__Front chassis section passenger'])
    lo, hi = channel.min(axis=0), channel.max(axis=0)
    for label in ('ribbed step treads and landing','step risers','step nosings','stairwell side sheets'):
        node = parts['Bus__Entrance '+label]
        prim, = doc['meshes'][node['mesh']]['primitives']
        faces = coords(node)[read_accessor(model,prim['indices']).reshape(-1,3)]
        assert lo[0] < faces[:,:,0].min() and hi[0] > faces[:,:,0].max()
        clear = (faces.max(axis=1) < lo) | (faces.min(axis=1) > hi)
        assert clear.any(axis=1).all(), f'{label} enters the passenger rail'
    risers = coords(parts['Bus__Entrance step risers'])
    np.testing.assert_allclose(lo[2]-risers[:,2].max(), cabin['upperRiserToRailGapIn']*INCH, atol=1e-6)
    return exposed


if __name__=='__main__':
    model=Model(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'site/assets/models/baaabs-earl-iteration13.glb')
    verify(model)
    print('Verified two single-pane entrance leaves, full swing and mirror clearance, 28½-inch clear width and three steps clear of the rail to the registered floor and crown.')
