"""Check the cut donor triangles against the uncut photo registration saved in the GLB."""
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_apertures import WORLD_AXES

ROOT = Path(__file__).resolve().parents[1]
Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']


def triangles(model, mesh, origin):
    grouped = {}
    for p in mesh['primitives']:
        attrs = p['attributes']
        points = read_accessor(model, attrs['POSITION']).astype(float) + origin
        normals = read_accessor(model, attrs['NORMAL'])
        uv = read_accessor(model, attrs['TEXCOORD_0'])
        rows = np.column_stack((points, normals, uv))
        grouped.setdefault(p.get('extras', {}).get('registration_material', p['material']), []).append(rows[read_accessor(model, p['indices']).reshape(-1, 3)])
    return {mat: np.concatenate(group) for mat, group in grouped.items()}


def fraction(poly):
    # Barycentric coordinates b and c span a reference triangle with twice-area 1.
    b, c = poly[:, 1:].T
    return abs(b @ np.roll(c, -1) - c @ np.roll(b, -1))


def interior(poly, planes):
    """Clip in barycentric space, independently of the production world-space cutter."""
    for plane in planes:
        d = poly @ plane
        if d.max() <= 0:
            return None
        if d.min() >= 0:
            continue
        corners = []
        for i, a in enumerate(poly):
            j = (i+1) % len(poly)
            if d[i] >= 0:
                corners.append(a)
            if d[i]*d[j] < 0:
                corners.append((d[i]*poly[j]-d[j]*a)/(d[i]-d[j]))
        poly = np.array(corners)
    return poly


def covered_fraction(poly, cutters):
    # Inclusion/exclusion handles overlapping or adjacent apertures across source triangles.
    total = 0.
    for i, planes in enumerate(cutters):
        overlap = interior(poly, planes)
        if overlap is not None:
            total += fraction(overlap) - covered_fraction(overlap, cutters[i+1:])
    return total


def cut_areas(tris, cuts):
    size = np.linalg.norm(np.cross(tris[:, 1, :3]-tris[:, 0, :3], tris[:, 2, :3]-tris[:, 0, :3]), axis=1)/2
    covered = np.zeros(len(tris))
    candidates = [[] for _ in tris]
    for cut in cuts:
        points = np.array(cut['polygon'])
        axes = (6, 7) if cut['projection']=='uv' else WORLD_AXES[cut['surface']]
        edges = np.roll(points, -1, axis=0)-points
        normal = np.column_stack((-edges[:, 1], edges[:, 0]))
        normal *= np.sign(np.sum(points[:, 0]*edges[:, 1]-points[:, 1]*edges[:, 0]))
        offsets = np.sum(normal*points, axis=1)
        planes = tris[:, :, axes] @ normal.T - offsets
        for j in np.flatnonzero(np.all(planes.max(axis=1) > 1.e-13, axis=1)):
            candidates[j].append(planes[j].T)
    for i, group in enumerate(candidates):
        if group:
            covered[i] = covered_fraction(np.eye(3), group)
    return size.sum(), covered @ size


def cross(a, b):
    return a[..., 0]*b[..., 1] - a[..., 1]*b[..., 0]


def verify_registration(source, result, axes, name):
    # Every surviving face belongs to one original triangle. A face that bridges across
    # a UV seam or smooths over a bend fails even if total projected area is correct.
    projected = source[:, :, axes]
    base = projected[:, :1, :]
    u = projected[:, 1]-base[:, 0]
    v = projected[:, 2]-base[:, 0]
    det = cross(u, v)
    # Barycentric epsilon alone depends on triangle aspect ratio. Some real skin
    # strips are only 0.16 mm wide. Convert the weights to distances in metres.
    opposite_edges = np.roll(projected, -1, axis=1) - np.roll(projected, 1, axis=1)
    altitude = abs(det[:, None])/np.linalg.norm(opposite_edges, axis=2)
    low, high = projected.min(axis=1), projected.max(axis=1)
    for face in result:
        q = face[:, axes]
        possible = np.flatnonzero(((q.min(axis=0) >= low-1e-6) &
                                  (q.max(axis=0) <= high+1e-6)).all(axis=1))
        p = q-base[possible]
        b = cross(p, v[possible, None, :])/det[possible, None]
        c = cross(u[possible, None, :], p)/det[possible, None]
        weights = np.stack((1-b-c, b, c), axis=-1)
        turn = cross(q[1]-q[0], q[2]-q[0])
        for tri, w, winding, h in zip(source[possible], weights, det[possible], altitude[possible]):
            if turn*winding < -1e-10 or (w*h).min() < -2e-6:
                continue
            expected = w @ tri
            if np.abs(expected[:, :3]-face[:, :3]).max() > 3e-6:
                continue
            if np.abs(expected[:, 6:]-face[:, 6:]).max() > 3e-6:
                continue
            normals = expected[:, 3:6]
            normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-10)
            if np.abs(normals-face[:, 3:6]).max() < 2e-4:
                break
        else:
            raise AssertionError(f'{name}: a retained triangle departs from its source surface or UV')


def verify(model):
    count = 0
    for n in model.doc['nodes']:
        info = n.get('extras', {})
        if 'aperture_source_mesh' not in info:
            continue
        count += 1
        name, cuts = n['name'], info['aperture_cuts']
        axes = WORLD_AXES[cuts[0]['surface']]
        origin = np.array(n.get('translation', [0, 0, 0]))
        meshes = model.doc['meshes']
        before = triangles(model, meshes[info['aperture_source_mesh']], origin)
        after = triangles(model, meshes[n['mesh']], origin) if 'mesh' in n else {}
        assert after.keys() <= before.keys(), name
        for material, original in before.items():
            surface, excluded = cut_areas(original, cuts)
            retained, covered = 0., 0.
            if material in after:
                actual = after[material]
                verify_registration(original, actual, axes, name)
                retained, covered = cut_areas(actual, cuts)
            assert covered < 2e-6, (name, 'blocked opening', covered)
            assert abs(surface-excluded-retained) < 3e-6, (name, 'missing skin area', surface, excluded, retained)
    assert count, 'No registered donor apertures in the model'
    return count


if __name__ == '__main__':
    model = Model(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'site/assets/models/baaabs-earl-iteration13.glb')
    print(f'{verify(model)} cut donor meshes passed area, opening clearance, winding and photo registration checks.')
