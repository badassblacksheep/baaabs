"""Verify stock registration, scale and compact correspondence on every installed sheet."""
import gzip
import json
import struct
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix, sheet_sources, transform_points
from panel_skin import ASSETS, CONFIG

Model = runpy.run_path(str(Path(__file__).with_name('build-animated-eyes.py')))['Model']
model = Model(Path(sys.argv[1]))
spec = json.loads(CONFIG.read_text())
assert model.doc['asset']['extras']['panelStock'] == spec
visibility = model.doc['asset']['extras']['panelVisibility']
assert visibility == {**spec['viewHeightMeters'], 'stockCut': True}
assert visibility['fullPerforations'] > 0 and spec['minimumDisplayPitchPixels'] > 0
panels = sheet_sources(model)
layout = json.loads((ASSETS / 'earl-panel-layout.json').read_text())
assert set(panels) == {p['id'] for p in layout['pieces']}
# Compare physical UV pairs, including shared corners with distinct per-sheet mapping.
home_vertices = set()
solid_register_vertices = set()
for path in (ASSETS / 'home-model').glob('*.mesh'):
    data = gzip.decompress(path.read_bytes())
    offset = 0
    while offset < len(data):
        count, indices = struct.unpack_from('<II',data,offset)
        offset += 8
        for x,y,z,r,g,b,surface,u,v in struct.iter_unpack('<hhhBBBBHH',data[offset:offset+14*count]):
            if surface == 6:
                solid_register_vertices.add((x,y,z))
            if surface == 5:
                assert r == g == b and r >= 96, 'Homepage vertex lighting would apply the paint twice'
                home_vertices.add((x,y,z,u,v))
        offset += 14*count + 2*indices
# The solid special items use the layer switch without inheriting the sheet cutout.
nodes = model.doc['nodes']
parents = {child: i for i,node in enumerate(nodes) for child in node.get('children', [])}
expected_solid = set()
for item in layout['special_items']:
    matches = [i for i,node in enumerate(nodes) if node.get('extras',{}).get('register_component', node.get('extras',{}).get('component')) == item['component']]
    assert matches, item['id']
    for index in matches:
        node = nodes[index]
        world = node_matrix(node)
        while index in parents:
            index = parents[index]
            world = node_matrix(nodes[index]) @ world
        for primitive in model.doc['meshes'][node['mesh']]['primitives']:
            points = transform_points(read_accessor(model,primitive['attributes']['POSITION']),world)
            indices = read_accessor(model,primitive['indices']).reshape(-1,3)
            triangles = points[indices]
            normals = np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0])
            used = triangles[np.linalg.norm(normals,axis=1)>1e-8].reshape(-1,3)
            expected_solid.update(map(tuple,np.rint(1000*used).astype(int)))
cut_count = 0
for pid, src in panels.items():
    mat = model.doc['materials'][src['material']]
    pbr = mat['pbrMetallicRoughness']
    assert mat['alphaMode'] == 'OPAQUE' and 'baseColorTexture' not in pbr, pid
    assert pbr['baseColorFactor'] == spec['baseColorFactor'], pid
    assert (pbr['metallicFactor'], pbr['roughnessFactor']) == (spec['metallic'],spec['roughness']), pid
    primitive = src['prim']
    cuts = primitive['extras']['stockCuts']
    cut_count += len(cuts)
    attrs = primitive['attributes']
    world = transform_points(read_accessor(model, attrs['POSITION']), src['world'])
    uv = read_accessor(model, attrs['TEXCOORD_0']).astype(float)
    size = np.array([spec['stock']['lengthInches'],spec['stock']['widthInches']]) * .0254
    assert (uv >= -2e-6).all() and (uv <= size+2e-6).all(), pid
    triangles = read_accessor(model, primitive['indices']).reshape(-1,3)
    # Every triangle must register to one and the same rigid stock frame.
    covered = np.zeros(len(triangles), bool)
    for cut in cuts:
        axes = np.array([cut['uAxis'],cut['vAxis'],cut['normal']])
        np.testing.assert_allclose(axes @ axes.T, np.eye(3), atol=1.e-9, err_msg=pid)
        delta = np.linalg.norm(uv @ axes[:2] + cut['origin'] - world, axis=1)
        covered |= (delta[triangles] < 2e-6).all(axis=1)
    assert covered.all(), (pid, 'stock-to-world mismatch')
    packed = np.column_stack([(world*1000).round(), (uv.astype(np.float32)*(256/.0254)).round()]).astype(int)
    solid = bool(mat['extras'].get('solid_sheet'))
    assert solid == pid.startswith(spec['solidHooves']['panelPrefix']), pid
    assert all(bool(cut.get('solidSheet')) == solid for cut in cuts), pid
    if solid:
        expected_solid.update(map(tuple, packed[:, :3]))
        continue
    for x,y,z,u,v in packed:
        assert any((x+dx,y+dy,z+dz,u,v) in home_vertices
                   for dx in (0,-1,1) for dy in (0,-1,1) for dz in (0,-1,1)), (pid,u,v)
assert solid_register_vertices == expected_solid, 'Solid plate and frame vertices must match the homepage panel-toggle group'
print(f'{len(panels)} registered panels, {cut_count} physical stock cuts. All transforms are rigid.')
