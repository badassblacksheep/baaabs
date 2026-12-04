"""Fit nonstructural sheet edges to the existing head, frame and generator outlet."""
import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import gltf_coordinates, transform_points
from panel_patterns import clip, flat, inward_distances, set_contour, unit
from survey_fit import INCH


def trim_panels(parts, design):
    originals = {}

    def replace(panel, outline):
        originals[panel['id']] = panel['vertices_m']
        history = panel['source_faces']
        set_contour(panel, outline)
        panel['source_faces'] = history
        panel['vertex_average_m'] = outline.mean(0).tolist()

    # Keep the three upper corners registered to the skirt. Cut only the sole.
    clearance = design['groundClearance']
    sole = np.array([0, 0, clearance['targetIn'] * INCH])
    for pid in clearance['rearHoofPanels']:
        panel = parts[pid]
        replace(panel, clip(np.array(panel['vertices_m']), sole, [0, 0, 1], 1))

    for pair in design['neckReturns']:
        for side in ('D', 'P'):
            panel = parts[pair['panels'][side]]
            head = parts[f"H-{side}-{pair['headPlane']}"]
            normal = np.array(head['normal'])
            outward = normal * np.sign(normal[1]) * (-1 if side=='D' else 1)
            replace(panel, clip(np.array(panel['vertices_m']), head['origin_m'], outward, pair['keep']))
    # Relieve the buried aft corner of each cheek with one straight cut. Both
    # ends follow the same edge fractions on the mirrored blanks.
    relief = design['cheekRelief']
    for pid in relief['panels']:
        panel = parts[pid]
        v = np.array(panel['vertices_m'])
        front, upper = v[:,0].argmin(), v[:,2].argmax()
        aft, = set(range(len(v))) - {front,upper}
        a = v[aft] + relief['towardFront']*(v[front]-v[aft])
        b = v[aft] + relief['towardUpper']*(v[upper]-v[aft])
        direction = np.cross(b-a,panel['normal'])
        replace(panel,clip(v,a,direction,np.sign((v[front]-a)@direction)))
    # Match the narrower end of the transverse, centered crown. Trimming inward
    # preserves the slope, both end stations and all neighboring sheets.
    crown = parts[design['rectangularCrown']]
    outline = np.array(crown['vertices_m'])
    if outline.shape != (4, 3) or crown['holes_m']:
        raise ValueError('Expected a four-corner solid crown')
    half_width = min(abs(outline[:, 1]))
    outline[:, 1] = np.sign(outline[:, 1]) * half_width
    edges = np.roll(outline, -1, axis=0) - outline
    if not np.allclose((edges * np.roll(edges, 1, axis=0)).sum(1), 0, atol=1e-12):
        raise ValueError('The crown ends must be transverse to its centerline')
    replace(crown, outline)
    crown['outline_shape'] = 'rectangle'
    # Center the square between the transverse ends in the installed nose plane.
    spec = design['squareNose']
    nose = parts[spec['panel']]
    corners = np.array(nose['vertices_m'])
    bottom, top = corners[:2].mean(0), corners[2:].mean(0)
    across = unit(corners[1] - corners[0])
    rise = top - bottom
    up = unit(rise - (rise @ across) * across)
    half = spec['sideIn'] * INCH / 2
    outline = (bottom + top) / 2 + half * np.array([
        -across - up, across - up, across + up, -across + up,
    ])
    if np.min(inward_distances(flat(nose, corners), flat(nose, outline))) < -1e-8:
        raise ValueError(f"{nose['id']} square extends beyond the original nose")
    replace(nose, outline)
    nose['outline_shape'] = 'square'
    return originals


def fit_visual_outlet(model, config, pieces):
    from body_workshop import world_meshes
    sheet, = [p for p in pieces if p['id']==config['panel']]
    rim, = [gltf_coordinates(h) for h in sheet['holes_m']]
    center = rim.mean(0)
    axes = np.linalg.svd(rim-center,full_matrices=False)[2]
    normal = axes[-1]*np.sign(axes[-1]@center)
    node, world = next((n,w) for n,w in world_meshes(model) if n['name']==config['object'])
    prim, = model.doc['meshes'][node['mesh']]['primitives']
    attrs = prim['attributes']
    v = transform_points(read_accessor(model,attrs['POSITION']),world)
    distances = (v-center)@normal
    tip = distances > (distances.min()+distances.max())/2
    origin = np.unique(v[tip],axis=0).mean(0)
    projected = (v[tip]-origin)@axes[:2].T
    border = (rim-center)@axes[:2].T
    margins = inward_distances(border,np.zeros((1,2)))
    scale = min(1.,float(np.min(margins/np.maximum(margins-inward_distances(border,projected),1e-12))))
    v[tip] = center + scale*projected@axes[:2]
    local = transform_points(v,np.linalg.inv(world))
    attrs['POSITION'] = model.accessor(local.tolist(),3)
    indices = read_accessor(model,prim['indices']).reshape(-1,3)
    tri = local[indices]
    face = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    normals = np.zeros_like(local)
    for corners in indices.T:
        np.add.at(normals,corners,face)
    lengths = np.linalg.norm(normals,axis=1)
    valid = lengths>1e-12
    normals[valid] /= lengths[valid,None]
    normals[~valid] = read_accessor(model,attrs['NORMAL'])[~valid]
    attrs['NORMAL'] = model.accessor(normals.tolist(),3)
