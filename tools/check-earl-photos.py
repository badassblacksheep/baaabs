"""Verify the installed cap joint and the scope of the two shop projections."""
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_photos import CONFIG, ROOT

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
old, current = [Model(Path(path)) for path in sys.argv[1:]]
def donor(model):
    return {n['name']:n for n in model.doc['nodes'] if n.get('name','').startswith('Bus__') and 'mesh' in n}
def parts(model,node):
    return model.doc['meshes'][node['mesh']]['primitives']
def points(model,node):
    return read_accessor(model,parts(model,node)[0]['attributes']['POSITION']) + node['translation']

nodes, previous = donor(current), donor(old)
image = next(im for im in current.doc['images'] if im['name'] == Path(CONFIG['atlas']).name)
v = current.doc['bufferViews'][image['bufferView']]
assert current.bin[v['byteOffset']:v['byteOffset']+v['byteLength']] == (ROOT/'site/assets'/CONFIG['atlas']).read_bytes()
for name, node in nodes.items():
    textured = False
    for prim in parts(current,node):
        mat = current.doc['materials'][prim['material']]
        if mat['name'] == 'Workshop_bus_Shop_photographs':
            textured = True
            uv = read_accessor(current,prim['attributes']['TEXCOORD_0'])
            used = uv[read_accessor(current,prim['indices']).ravel()] * CONFIG['atlasSize']
            photo = CONFIG['front' if name.startswith('Bus__Front') else 'side']
            origin = np.array(photo['atlasOrigin'])
            assert np.all(used >= origin) and np.all(used < origin+photo['cropXYWH'][2:]),name
        if mat['name'] == 'Workshop_bus_DJ_Glazing':
            assert mat['alphaMode'] == 'BLEND' and 'baseColorTexture' not in mat['pbrMetallicRoughness']
    assert textured == (name.startswith(('Bus__Driver lower skin','Bus__Driver glazing band'))
                        or name in ('Bus__Front fascia','Bus__Front bumper','Bus__Rolled roof')), name
    if name in previous and name.startswith(('Bus__Rear','Bus__Curb')):
        for a,b in zip(parts(old,previous[name]),parts(current,node),strict=True):
            assert old.doc['materials'][a['material']]['name'] == current.doc['materials'][b['material']]['name'], name
            if 'TEXCOORD_0' in a['attributes']:
                np.testing.assert_array_equal(read_accessor(old,a['attributes']['TEXCOORD_0']),
                                              read_accessor(current,b['attributes']['TEXCOORD_0']))
roof, fascia = [points(current,nodes[key]) for key in ('Bus__Rolled roof','Bus__Front fascia')]
original = points(old,previous['Bus__Rolled roof'])
rim = np.unique(roof[np.isclose(original[:,0],original[:,0].min(),atol=1e-5)],axis=0)
assert len(rim) == 17
np.testing.assert_allclose(roof[:,0].min(), original[:,0].min(), atol=2e-6)
assert max(np.linalg.norm(fascia-p,axis=1).min() for p in rim) < 2e-5
crest = rim[rim[:,1].argmax()]
np.testing.assert_allclose(original[np.isclose(original[:,0],original[:,0].min(),atol=1e-5),1].max()-crest[1],
                           CONFIG['brow']['crownDropM'],atol=2e-6)
np.testing.assert_allclose(crest[0]-rim[rim[:,1].argmin(),0],CONFIG['brow']['crownSetbackM'],atol=2e-6)
aft = original[:,0] > original[:,0].min()+CONFIG['brow']['runM']
np.testing.assert_allclose(roof[aft], original[aft],atol=2e-6)
print('Verified two shop-photo projections, preserved rear/curb UVs, and 17 joined brow and windshield landmarks.')
