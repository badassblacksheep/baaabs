"""Verify physical GLB geometry and rigid mounting against the registered workshop model."""
import argparse
import json
from pathlib import Path
import runpy

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix, sheet_sources
from panel_skin import CONFIG

Model = runpy.run_path(str(Path(__file__).with_name('build-animated-eyes.py')))['Model']
INSTANCING = 'EXT_mesh_gpu_instancing'


def primitive(model, node):
    prim, = model.doc['meshes'][node['mesh']]['primitives']
    points = read_accessor(model, prim['attributes']['POSITION'])
    faces = read_accessor(model, prim['indices']).reshape(-1, 3)
    assert len(faces) and faces.max() < len(points)
    assert 'baseColorTexture' not in model.doc['materials'][prim['material']]['pbrMetallicRoughness']
    return points, faces


def check_master(folder, spec):
    model = Model(folder / 'perforated-stock.glb')
    d = model.doc
    assert INSTANCING in d['extensionsRequired']
    root, = d['scenes'][d['scene']]['nodes']
    full, border = [d['nodes'][i] for i in d['nodes'][root]['children']]
    cell, faces = primitive(model, full)
    edge, _ = primitive(model, border)
    s = spec['stock']
    np.testing.assert_allclose(np.ptp(edge, axis=0), .0254*np.array([
        s['lengthInches'], s['widthInches'], s['thicknessInches']]), atol=2e-7, rtol=0)
    # The outermost cell vertices belong to its rectangular perimeter. The
    # inner, regularly spaced ring is the wall of the physical circular hole.
    face_xy = cell[cell[:, 2] == 0, :2]
    r = .0254*spec['holeDiameterInches']/2
    rings = np.linalg.norm(face_xy, axis=1)
    assert len(rings) >= 12 and np.isclose(rings, r, atol=1e-9).sum() >= 12
    assert np.all(rings >= r-1e-9)
    tri = cell[faces]
    # Point-in-triangle at the center must fail on both the front and back.
    caps = tri[np.ptp(tri[:, :, 2], axis=1) == 0, :, :2]
    edges = np.roll(caps, -1, axis=1)-caps
    cross = edges[:, :, 1]*caps[:, :, 0]-edges[:, :, 0]*caps[:, :, 1]
    assert not np.any((cross >= 0).all(axis=1) | (cross <= 0).all(axis=1))
    centers = read_accessor(model, full['extensions'][INSTANCING]['attributes']['TRANSLATION'])
    pitch = spec['nearestCenterInches']*.0254
    rows = np.unique(centers[:, 1])
    np.testing.assert_allclose(np.diff(rows), np.sqrt(3)/2*pitch, atol=2e-7)
    a, b = [np.sort(centers[centers[:, 1] == y, 0]) for y in rows[:2]]
    np.testing.assert_allclose(np.diff(a), pitch, atol=3e-7)
    np.testing.assert_allclose(abs(b[0]-a[0]), pitch/2, atol=3e-7)


def compare_geometry(full, part, cut_root, piece_root, panel_id):
    def children(model, root):
        return [model.doc['nodes'][i] for i in root['children']]
    for f, p in zip(children(full, cut_root), children(part, piece_root), strict=True):
        for a, b in zip(primitive(full, f), primitive(part, p), strict=True):
            np.testing.assert_array_equal(a, b, err_msg=panel_id)
        for model, node in ((full, f), (part, p)):
            prim, = model.doc['meshes'][node['mesh']]['primitives']
            assert model.doc['materials'][prim['material']]['name'].split('_')[1] == panel_id
        ext = p.get('extensions', {}).get(INSTANCING)
        if ext:
            xyz = read_accessor(part, ext['attributes']['TRANSLATION'])
            actual = read_accessor(full, f['extensions'][INSTANCING]['attributes']['TRANSLATION'])
            np.testing.assert_array_equal(actual, xyz)
            assert np.all(xyz[:, 2] == 0)


def verify(proxy, folder):
    spec = json.loads(CONFIG.read_text())
    check_master(folder, spec)
    full = Model(folder / 'perforated-assembly.glb')
    registered = sheet_sources(Model(proxy))
    assert {p.stem for p in (folder/'perforated-panels').glob('*.glb')} == set(registered)
    n = 0
    for pid, src in registered.items():
        part = Model(folder/'perforated-panels'/f'{pid}.glb')
        assert part.doc['asset']['extras']['panel_id'] == pid
        panel_node = full.doc['nodes'][src['node']]
        assert 'mesh' not in panel_node, f'{pid} has a solid backing over its punches'
        installed = [full.doc['nodes'][i] for i in panel_node['children']
                     if full.doc['nodes'][i].get('extras', {}).get('stockCut')]
        local, metric = [part.doc['scenes'][s]['nodes'] for s in (0, part.doc['scene'])]
        assert part.doc['scenes'][0]['name'] == 'Viewer local'
        for cut, root, mounted, sized in zip(src['prim']['extras']['stockCuts'], installed, local, metric, strict=True):
            piece_root = part.doc['nodes'][mounted]
            compare_geometry(full, part, root, piece_root, pid)
            if pid.startswith(spec['solidHooves']['panelPrefix']):
                assert cut['solidSheet'] and not root['extras']['completeCells']
                assert INSTANCING not in part.doc.get('extensionsUsed', [])
                child, = (part.doc['nodes'][i] for i in piece_root['children'])
                points, triangles = primitive(part, child)
                gauge = spec['stock']['thicknessInches'] * .0254
                assert np.isclose(np.ptp(points[:,2]), gauge, atol=1e-9)
                # Both flat faces cover the entire registered contour, with edge walls.
                outline = np.asarray(cut['outline'])
                signed_area = lambda poly: np.sum(poly[:,0]*np.roll(poly[:,1],-1)-poly[:,1]*np.roll(poly[:,0],-1))/2
                for face_z in (0, -gauge):
                    flat = points[triangles[np.all(np.isclose(points[triangles,2], face_z), axis=1)]]
                    area = sum(abs(signed_area(tri[:,:2])) for tri in flat)
                    assert np.isclose(area, abs(signed_area(outline)), rtol=2e-5), pid
            transform = node_matrix(root)
            np.testing.assert_allclose(transform, node_matrix(piece_root), atol=1e-10)
            expected = np.eye(4)
            expected[:3, :] = np.column_stack([cut[k] for k in ('uAxis', 'vAxis', 'normal', 'origin')])
            np.testing.assert_allclose(src['world'] @ transform, expected, atol=1e-9)
            axes = node_matrix(part.doc['nodes'][sized])[:3, :3]
            np.testing.assert_allclose(axes.T @ axes, np.eye(3), atol=1e-9)
            n += 1
    print(f'Verified master sheet, {len(registered)} downloadable panels, and {n} physical cut frames on Earl.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('proxy_glb', type=Path)
    parser.add_argument('output_dir', type=Path)
    args = parser.parse_args()
    verify(args.proxy_glb, args.output_dir)
