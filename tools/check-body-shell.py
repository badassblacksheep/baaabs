"""Compare the exported body study to its predecessor, including split seams and picking."""
import json
from pathlib import Path
import runpy
import sys

import numpy as np
from body_workshop import exhausts, world_meshes
from flat_panels import corners, junctions
from skirt_fit import DESIGN, SITE
from survey_fit import INCH

geometry = runpy.run_path(str(Path(__file__).with_name('check-aft-corners.py')))
old, new = [geometry['Model'](Path(p)) for p in sys.argv[1:]]
old_skin, skin = [geometry['sheets'](m) for m in (old,new)]
assert old_skin.keys()-skin.keys() == set(DESIGN['removed']) and not skin.keys()-old_skin.keys()
before,after = map(geometry['geometry'],(old,new))
for name,clouds in before.items():
    if 'crown clip' in name:
        assert name not in after
    elif not name.startswith('B-') and not name.startswith('Omitted crown'):
        geometry['expect_same'](clouds,after[name])
for pid in skin:
    if not pid.startswith('B-'):
        np.testing.assert_array_equal(skin[pid],old_skin[pid])
assert old.doc['animations']==new.doc['animations']
for a,b in zip(old.doc['images'],new.doc['images'],strict=True):
    def blob(m, image):
        v = m.doc['bufferViews'][image['bufferView']]
        off = v.get('byteOffset',0)
        return m.bin[off:off+v['byteLength']]
    assert a.get('name')==b.get('name') and blob(old,a)==blob(new,b)
for i in [0,1]:
    # Lateral extent is signed in glTF. Longitudinal and vertical extents hold.
    pts,prev=[np.vstack([v for k,v in group.items() if k.startswith('B-')]) for group in (skin,old_skin)]
    sign = (1,-1)[i]
    np.testing.assert_allclose((sign*pts[:,2]).max()-(sign*prev[:,2]).max(),DESIGN['peakExtensionIn']*INCH,atol=2e-6)

old_layout=json.loads((SITE/'structural/corners-12/panel-layout.json').read_text())
layout=json.loads((SITE/'assets/earl-panel-layout.json').read_text())
def to_map(layout):
    return {p['id']:dict(p,region='Body') for p in layout['pieces'] if p['id'] in skin}
old_parts,parts=map(to_map,(old_layout,layout))
xyz,ids,_=corners(old_parts)
installed=np.zeros_like(xyz)
seen={}
for k,ix in ids.items():
    for i,pt in zip(ix,parts[k]['vertices_m'],strict=True):
        assert np.linalg.norm(seen.setdefault(i,pt)-np.asarray(pt))<2e-6,k
        installed[i]=pt
np.testing.assert_allclose(installed[:,[0,2]],xyz[:,[0,2]],atol=2e-6)
for i,a,b,t in junctions(xyz,ids):
    np.testing.assert_allclose(installed[i],installed[a]+t*(installed[b]-installed[a]),atol=2e-6)
items={s['id']:s for s in layout['special_items']}
assert len(items)==3
used=set()
for item,node,prims,triangles in exhausts(new):
    reg=items[item['id']]
    assert node['extras']['register_component']==item['component']
    for prim,_ in prims:
        idx=prim['material']
        assert idx not in used and new.doc['materials'][idx]['pbrMetallicRoughness']==DESIGN['chrome']
        used.add(idx)
    assert reg['contacts']
    # Confirm the displayed contact endpoints against the baked pipe triangles.
    register=json.JSONDecoder().raw_decode((SITE/'the_build.html').read_text().split('const DATA=',1)[1])[0]
    for pid in reg['contacts']:
        p=next(p for p in register['panels'] if p['id']==pid)
        seg=next(c['segments'] for c in p['mesh_crossings'] if c['item']==item['id'])
        uv=np.asarray(seg).reshape(-1,2)
        world=(uv@np.asarray([p['u_axis'],p['v_axis']])+p['origin_m'])[:,[0,2,1]]*[1,1,-1]
        for pt in world:
            for tri in triangles:
                v=tri[1:]-tri[0]
                weights=np.linalg.lstsq(v.T,pt-tri[0],rcond=None)[0]
                if min(weights)>=-2e-5 and sum(weights)<=1.00002 and np.linalg.norm(weights@v+tri[0]-pt)<2e-6:
                    break
            else:
                raise AssertionError('Intersection trace leaves the pipe on '+pid)
zones=[n for n,_ in world_meshes(new) if n.get('extras',{}).get('component')=='review_volume']
assert len(zones)==2
print(f'{len(skin)} panels, {len(used)} chrome picks, {len(zones)} review volumes. Head meshes, eye clips, deck, stairs, donor and original seam connections verified.')
