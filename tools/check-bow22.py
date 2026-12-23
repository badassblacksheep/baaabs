"""Verify the native Rev 22 assembly, optionally its web copy and archived Rev 21 source.

Usage: python3 tools/check-bow22.py full.glb [web.glb] [--before rev21.glb]
These are model and workshop checks, not a structural or road approval.
"""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import runpy

import numpy as np

from body_workshop import surfaces, world_meshes
from survey_fit import ROOT


Model = runpy.run_path(str(ROOT / 'tools/build-animated-eyes.py'))['Model']
RETIRED = {'shoulder shoe', 'shoulder web', 'shoulder cap', 'rivet symbols'}
SADDLES = {'regular saddle', 'end saddle'}
BOWS = ['F', *(f'B{i:02d}' for i in range(1, 14)), 'A']
SIDES = {'Driver': 1, 'Passenger': -1}


def geometry(model, exclude):
    """Compare world-space geometry without relying on indices the eye atlas repacks."""
    result = Counter()
    for node, world in world_meshes(model):
        data = node.get('extras', {})
        role = data.get('floor_role')
        if role in exclude:
            continue
        digest = hashlib.sha256()
        for _, triangles in surfaces(model, node, world):
            digest.update(triangles.tobytes())
        result[node['name'], role, data.get('floor_pose'), digest.digest()] += 1
    return result


def check(model):
    doc = model.doc
    asset = doc['asset']['extras']
    scene = doc['scenes'][doc.get('scene', 0)]['extras']
    assert asset['model_revision'] == asset['structural_iteration'] == '22'
    assert 'shoulder_rails' not in scene
    study = scene['bow_footers']
    assert study['design'] == asset['structural_geometry']
    stations = study['stations']
    assert [s['id'] for s in stations] == BOWS
    assert all(s['measured'] is False and s['end'] == (s['id'] in ('F', 'A')) for s in stations)
    centers = {s['id']: s['x'] for s in stations}
    assert np.all(np.diff(list(centers.values())) > 0)

    roles, poses, found = Counter(), Counter(), Counter()
    panels = 0
    chords = {}
    seats = []
    for node, world in world_meshes(model):
        data = node.get('extras', {})
        role = data.get('floor_role')
        assert role not in RETIRED, node['name']
        roles[role] += 1
        if role:
            poses[data['component'], data['floor_pose']] += 1
        primitives = doc['meshes'][node['mesh']]['primitives']
        materials = [doc['materials'][p['material']]['name'] for p in primitives]
        panels += any(name.startswith('Panel_') for name in materials)
        if role == 'continuous lower chord':
            points = np.vstack([a for _, a in surfaces(model, node, world)]).reshape(-1, 3)
            chords['Driver' if points[:, 2].mean() > 0 else 'Passenger'] = (points.min(0), points.max(0))
        if role not in SADDLES:
            continue
        bow, side = data['bow'], data['side']
        found[bow, side] += 1
        assert role == ('end saddle' if bow in ('F', 'A') else 'regular saddle')
        assert data['measured'] is False and data['floor_pose'] == 'fixed' and data['road_retained'] is True
        assert data['floor_layer'] == 'bow footers' and data['component'] == 'deckframe'
        assert len(materials) == 1 and materials[0].startswith('Workshop_deckframe_')
        # Workshop selection splits a single primitive at the two block boundaries.
        (_, triangles), = surfaces(model, node, world)
        assert triangles.shape == (84, 3, 3) and np.isfinite(triangles).all()
        assert np.all(triangles[:, :, 2] * SIDES[side] > 0)
        shoe, web, seat = (block.reshape(-1, 3) for block in np.split(triangles, (60, 72)))
        for block in (shoe, web, seat):
            x = block[:, 0]
            assert abs((x.max() + x.min()) / 2 - centers[bow]) < 1e-4, node['name']
        assert shoe[:, 1].min() < web[:, 1].min() < seat[:, 1].min()
        assert abs(web[:, 1].max() - seat[:, 1].min()) < 1e-4
        seats.append((side, seat))

    assert found == Counter((bow, side) for bow in BOWS for side in SIDES), found
    for side, seat in seats:
        lo, hi = chords[side]
        assert abs(seat[:, 1].max() - lo[1]) < 1e-4
        assert all(seat[:, i].max() > lo[i] and seat[:, i].min() < hi[i] for i in (0, 2))
    assert panels == 206
    assert poses == {('deckframe', 'fixed'): 215, ('deckframe', 'event'): 82,
                     ('deckframe', 'folded'): 82, ('rails', 'event'): 54,
                     ('deck', 'fixed'): 10, ('deck', 'event'): 6, ('deck', 'folded'): 6}, poses
    for role, count in {'diagonal web': 32, 'truss gusset': 18, 'Perimeter guard': 34,
                        'Guard post': 18, 'Rear access gate': 2, 'wing hinge': 12,
                        'swing bar': 24, 'leaf fittings': 24, 'travel keeper': 12}.items():
        assert roles[role] == count, (role, roles[role])
    return study


def check_packed(native, before):
    """Match the actual triangles in both compact viewers, including homepage visibility."""
    import gzip
    import struct

    def faces(model, roles):
        return np.vstack([tris for node, world in world_meshes(model)
                          if node.get('extras', {}).get('floor_role') in roles
                          for _, tris in surfaces(model, node, world)])

    def keys(triangles):
        return map(bytes, triangles.astype('<i4').reshape(-1, 9))

    saddles, retired = faces(native, SADDLES), faces(before, RETIRED)
    # Homepage batches have 14-byte vertices and 16-bit indices. Surface 0
    # survives the switch between the complete sheep and the road pose.
    expected = Counter(keys(np.rint(saddles * 1000)))
    removed = set(keys(np.rint(retired * 1000)))
    vertex = np.dtype([('xyz', '<i2', 3), ('rgb', 'u1', 3), ('surface', 'u1'), ('uv', '<u2', 2)])
    found = Counter()
    for name in ('shell.mesh', 'details.mesh'):
        data = gzip.decompress((ROOT / 'site/assets/home-model' / name).read_bytes())
        offset = 0
        while offset < len(data):
            count, size = struct.unpack_from('<II', data, offset)
            offset += 8
            vertices = np.frombuffer(data, vertex, count, offset)
            offset += vertices.nbytes
            indices = np.frombuffer(data, '<u2', size, offset).reshape(-1, 3)
            offset += indices.nbytes
            fixed = (vertices['surface'][indices] == 0).all(axis=1)
            for key, visible in zip(keys(vertices['xyz'][indices]), fixed):
                assert key not in removed, f'{name} still contains Rev 21 supports'
                if key in expected:
                    assert visible, f'{name} hides a saddle in one pose'
                    found[key] += 1
    assert found == expected, 'Missing or duplicated homepage saddle triangles'

    # Driving mesh starts with two outlet locations, then unindexed XYZ/RGB
    # vertices. Its writer uses JavaScript Math.round at 0.1 mm precision.
    data = gzip.decompress((ROOT / 'site/test-drive/drive-model.mesh').read_bytes())
    xyz = np.frombuffer(data, '<f4', offset=24).reshape(-1, 3, 6)[:, :, :3]
    expected = Counter(keys(np.floor(saddles * 10000 + .5)))
    removed = set(keys(np.floor(retired * 10000 + .5)))
    packed = keys(np.rint(xyz * 10000))
    found = Counter(key for key in packed if key in expected or key in removed)
    assert found == expected, 'Driving mesh differs from the native saddle design'
    print('Verified all 30 saddles and no retired rail geometry on the homepage and test drive.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('full', type=Path)
    parser.add_argument('web', type=Path, nargs='?')
    parser.add_argument('--before', type=Path)
    parser.add_argument('--perforated', type=Path)
    args = parser.parse_args()
    native = Model(args.full)
    study = check(native)
    print('Rev 22: 13 regular and two end bow pairs. Both wing poses, guards and 206 panels present.')
    if args.before:
        before = Model(args.before)
        assert before.doc['asset']['extras']['model_revision'] == '21'
        assert geometry(before, RETIRED) == geometry(native, SADDLES), 'Retained Rev 21 geometry changed'
        print('All other active geometry matches the archived Rev 21 assembly.')
        check_packed(native, before)
    if args.web:
        web = Model(args.web)
        assert web.doc['asset']['extras']['eyePages']
        assert check(web) == study
        assert geometry(native, set()) == geometry(web, set()), 'Streaming geometry changed'
        print('Streaming and native geometry match, including all 30 saddles.')

    if args.perforated:
        def supports(model):
            return {n['name']: np.vstack([a for _, a in surfaces(model, n, w)])
                    for n, w in world_meshes(model)
                    if n.get('extras', {}).get('floor_role') in SADDLES | RETIRED}
        expected = supports(native)
        actual = supports(Model(args.perforated))
        assert actual.keys() == expected.keys() and len(actual) == 30
        for name in expected:
            np.testing.assert_array_equal(actual[name], expected[name])
        print('All 30 saddle meshes match the physical perforated assembly.')
