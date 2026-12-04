"""Cut glazed/hinged openings from the registered donor skins, retaining their UV fit."""
from collections import defaultdict

import numpy as np

from dj_booth import read_accessor


# glTF is Y-up. Z points toward the driver's side and X toward the rear.
WORLD_AXES = {'curb': (0, 1), 'driver': (0, 1), 'front': (2, 1),
              'rear': (2, 1), 'floor': (0, 2)}
SURFACES = {
    'curb': ('Bus__Curb lower skin ', 'Bus__Curb glazing band '),
    'driver': ('Bus__Driver lower skin ', 'Bus__Driver glazing band '),
    'front': ('Bus__Front fascia',), 'rear': ('Bus__Rear fascia',),
    'floor': ('Bus__Underside',),
}
EPS = 1.e-10


def _matches(name, surface):
    if surface in ('driver', 'curb'):
        return name.startswith(SURFACES[surface]) and name.rsplit(' ', 1)[-1].isdigit()
    return name in SURFACES[surface]


class _Opening:
    def __init__(self, opening):
        if isinstance(opening, dict):
            surface = opening['surface']
            projection = opening.get('projection', 'world')
            polygon = np.asarray(opening['polygon'], dtype=float)
        else:
            surface, u0, u1, v0, v1 = opening
            if not (u0 < u1 and v0 < v1):
                raise ValueError(f'Empty aperture: {opening}')
            projection = 'world'
            polygon = np.asarray([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
        if surface not in SURFACES or projection not in ('world', 'uv'):
            raise ValueError(f'Unknown aperture projection: {opening}')
        if polygon.ndim != 2 or polygon.shape[1] != 2 or len(polygon) < 3 or not np.isfinite(polygon).all():
            raise ValueError(f'Invalid aperture polygon: {opening}')
        edges = np.roll(polygon, -1, axis=0) - polygon
        lengths = np.linalg.norm(edges, axis=1)
        area2 = np.sum(polygon[:, 0]*edges[:, 1] - polygon[:, 1]*edges[:, 0])
        if (lengths <= EPS).any() or abs(area2) <= EPS**2:
            raise ValueError(f'Degenerate aperture: {opening}')
        self.normals = np.column_stack((-edges[:, 1], edges[:, 0])) * (np.sign(area2)/lengths[:, None])
        if any(((polygon - a) @ n < -EPS).any() for a, n in zip(polygon, self.normals)):
            raise ValueError(f'Nonconvex aperture: {opening}')
        self.axes = WORLD_AXES[surface] if projection == 'world' else (6, 7)
        self.surface = surface
        self.polygon = polygon
        self.record = {'surface': surface, 'projection': projection, 'polygon': polygon.tolist()}
        self.low, self.high = polygon.min(axis=0), polygon.max(axis=0)

    def split(self, face):
        """Partition a convex face; intersection points interpolate all eight attributes."""
        projected = face[:, self.axes]
        if (projected.max(axis=0) < self.low-EPS).any() or (projected.min(axis=0) > self.high+EPS).any():
            return (face,), None
        # Each exterior fragment comes off one half-plane. Unchanged faces stay intact
        # even when their bounding boxes overlap but their triangles do not.
        remaining, outside = face, []
        for a, normal in zip(self.polygon, self.normals):
            distance = (remaining[:, self.axes] - a) @ normal
            if distance.min() >= -EPS:
                continue
            if distance.max() <= EPS:
                return (face,), None
            keep, drop = [], []
            for i, d in enumerate(distance):
                j = (i+1) % len(remaining)
                p, q = remaining[i], remaining[j]
                if d >= -EPS:
                    keep.append(p)
                if d <= EPS:
                    drop.append(p)
                if (d > EPS and distance[j] < -EPS) or (d < -EPS and distance[j] > EPS):
                    hit = p + (q-p) * (d/(d-distance[j]))
                    keep.append(hit)
                    drop.append(hit)
            remaining = np.asarray(keep)
            outside.append(np.asarray(drop))
        return outside, remaining


def _normals(face):
    result = face.copy()
    normals = result[:, 3:6]
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), EPS)
    return result


def _read(model, node, primitive):
    if primitive.get('mode', 4) != 4 or set(primitive['attributes']) != {'POSITION', 'NORMAL', 'TEXCOORD_0'}:
        raise ValueError(f'Unsupported donor primitive on {node["name"]}')
    if set(node).intersection(('matrix', 'rotation', 'scale')):
        raise ValueError(f'Unexpected donor transform: {node["name"]}')
    a = primitive['attributes']
    world = read_accessor(model, a['POSITION']).astype(float) + node.get('translation', [0, 0, 0])
    vertices = np.column_stack((world, read_accessor(model, a['NORMAL']), read_accessor(model, a['TEXCOORD_0'])))
    return vertices[read_accessor(model, primitive['indices']).reshape(-1, 3)]


def surface_fragments(model, opening):
    """Yield (material, polygon) for the removed patch, packed as world XYZ, unit normal, UV."""
    cut = _Opening(opening)
    for node in model.doc['nodes']:
        if not _matches(node.get('name', ''), cut.surface):
            continue
        source = node.get('extras', {}).get('aperture_source_mesh', node.get('mesh'))
        if source is None:
            continue
        for primitive in model.doc['meshes'][source]['primitives']:
            for face in _read(model, node, primitive):
                _, inner = cut.split(face)
                if inner is not None:
                    yield primitive['material'], _normals(inner)


def _write(model, primitive, polygons, origin):
    # Weld complete attribute tuples, preserving original UV and normal seams.
    vertices, indices, lookup = [], [], {}
    for polygon in polygons:
        face = []
        for row in _normals(polygon):
            key = row.round(10).tobytes()
            index = lookup.get(key)
            if index is None:
                index = len(vertices)
                lookup[key] = index
                vertices.append(row)
            face.append(index)
        for i in range(1, len(face)-1):
            indices.extend((face[0], face[i], face[i+1]))
    rows = np.asarray(vertices)
    attrs = {'POSITION': model.accessor((rows[:, :3] - origin).tolist(), 3),
             'NORMAL': model.accessor(rows[:, 3:6].tolist(), 3),
             'TEXCOORD_0': model.accessor(rows[:, 6:8].tolist(), 2)}
    return {**primitive, 'attributes': attrs, 'indices': model.accessor(indices, 1, True)}


def cut_apertures(model, openings):
    """Subtract all specified openings, retaining each source mesh for survey/UV validation."""
    by_surface = defaultdict(list)
    for opening in openings:
        cut = _Opening(opening)
        by_surface[cut.surface].append(cut)
    for node in model.doc['nodes']:
        if 'mesh' not in node:
            continue
        cuts = next((group for surface, group in by_surface.items()
                     if _matches(node.get('name', ''), surface)), ())
        if not cuts:
            continue
        if 'aperture_source_mesh' in node.get('extras', {}):
            raise ValueError(f'Donor apertures already cut on {node["name"]}')
        mesh = model.doc['meshes'][node['mesh']]
        new_parts, touched = [], set()
        for primitive in mesh['primitives']:
            faces = _read(model, node, primitive)
            hits = set()
            for i, cut in enumerate(cuts):
                survivors = []
                for face in faces:
                    outer, inner = cut.split(face)
                    if inner is not None:
                        hits.add(i)
                    survivors.extend(outer)
                faces = survivors
            if not hits:
                new_parts.append(primitive)
            elif faces:
                new_parts.append(_write(model, primitive, faces, node.get('translation', [0, 0, 0])))
            touched.update(hits)
        if not touched:
            continue
        extras = node.setdefault('extras', {})
        extras['aperture_source_mesh'] = node.pop('mesh')
        extras['aperture_cuts'] = [cuts[i].record for i in sorted(touched)]
        if new_parts:
            node['mesh'] = len(model.doc['meshes'])
            model.doc['meshes'].append(dict(mesh, name=node['name']+' / apertures', primitives=new_parts))
