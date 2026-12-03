"""Join Earl's rear roof and quarter panels to the existing photographed rear face."""
import numpy as np

from dj_booth import read_accessor
from earl_photos import set_shape


def profile(points, axis):
    """Reduce a boundary to its distinct vertices, ordered along the given axis."""
    unique = np.unique(points, axis=0)
    return unique[np.argsort(unique[:, axis])]


def install_rear_joint(model):
    doc = model.doc
    nodes = {n['name']: n for n in doc['nodes'] if n.get('name', '').startswith('Bus__')}

    def geometry(name):
        n = nodes[name]
        primitives = doc['meshes'][n['mesh']]['primitives']
        vertices = read_accessor(model, primitives[0]['attributes']['POSITION']).astype(float)
        return n, primitives, vertices + n['translation']

    roof_name, face_name = 'Bus__Rolled roof', 'Bus__Rear fascia'
    roof = geometry(roof_name)[2]
    face = geometry(face_name)[2]
    side_name = 'Bus__Driver glazing band 13'
    side = geometry(side_name)[2]
    bumper = geometry('Bus__Rear bumper')[2]
    extent = roof[:, 0].max()
    end_ring = profile(roof[np.isclose(roof[:, 0], extent, rtol=0, atol=1e-5)], 2)
    width, gutter = end_ring[:, 2].max(), end_ring[:, 1].min()
    arch = np.array([face[np.argmin(np.linalg.norm(face[:, 1:]-v[1:], axis=1))] for v in end_ring])
    crown = np.argmax(arch[:, 1])
    # Keep the crown station while sweeping the shoulders forward to the rear face.
    crown_shift = extent-arch[crown, 0]
    arch_x = arch[:, 0] + crown_shift * (1-(arch[:, 2]/width)**2)**2
    edge = profile(face[np.isclose(face[:, 2], width, rtol=0, atol=1e-5)], 1)
    bottom = edge[0, 1]
    bumper_lip = profile(bumper[np.isclose(bumper[:, 1], bumper[:, 1].max())], 2)
    center_reveal = bumper[:, 0].max()-face[np.argmin(np.hypot(face[:, 1]-bottom, face[:, 2])), 0]
    foot_x = min(edge[0, 0], np.interp(width, bumper_lip[:, 2], bumper_lip[:, 0])-center_reveal)

    def corner_x(h):
        return np.interp(h, [bottom, gutter], [foot_x, arch_x[-1]])

    def gutter_edge(vertices):
        at_gutter = np.isclose(vertices[:, 1], gutter, rtol=0, atol=1e-5)
        return profile(vertices[at_gutter & (vertices[:, 2]>0)], 0)

    roof_edge, side_edge = gutter_edge(roof), gutter_edge(side)
    # The source profiles have the same roll but different stations for the
    # last full-width, intermediate and terminal rings.
    roof_stations = roof_edge[-4:, 0]
    side_stations = side_edge[-4:, 0]
    # Round the returns in plan. The four existing sections follow a quarter
    # ellipse, tangent first to the sides and then to the rear face.
    angles = np.linspace(0., np.pi / 2, len(side_stations))
    advance, turn = np.sin(angles), 1-np.cos(angles)
    if not np.allclose(roof_edge[-3:, 2], side_edge[-3:, 2], atol=2e-6):
        raise ValueError("Rear roof and side taper stations do not correspond")
    side_names = [f'Bus__{flank} {band} 13' for flank in ('Curb', 'Driver')
                  for band in ('glazing band', 'lower skin')]
    for name in [roof_name, face_name, *side_names]:
        node, parts, points = geometry(name)
        x, h, z = points.T
        fitted = points.copy()
        triangles = np.concatenate([read_accessor(model, p['indices']).reshape(-1, 3) for p in parts])
        if name == roof_name:
            source_width = np.interp(x, roof_edge[:, 0], roof_edge[:, 2])
            lateral = np.clip(z / source_width, -1, 1)
            station_x = side_stations[0] + (corner_x(gutter)-side_stations[0])*advance
            station_width = side_edge[-4,2] + (width-side_edge[-4,2])*turn
            # Only the final two interior stations move; both first sections lie on
            # the same straight gutter ahead of the tangent point on each mesh.
            shift = np.interp(x, np.r_[roof_edge[-5,0], roof_stations],
                              [0, *(station_x[:-1]-roof_stations[:-1]), 0])
            last_bay = np.interp(x, roof_stations[-2:], [0, 1])
            fitted[:, 0] += shift*lateral**2 + last_bay*(np.interp(width*lateral, arch[:, 2], arch_x)-extent)
            fitted[:, 2] += lateral*np.interp(x, roof_stations, station_width-roof_edge[-4:,2])
        elif name == face_name:
            shoulder = np.clip((h-gutter) / np.maximum(np.interp(z, arch[:, 2], arch[:, 1])-gutter, 1e-8), 0, 1)
            fitted[:, 0] += (z/width)**2 * (corner_x(h)-np.interp(h, edge[:, 1], edge[:, 0]))
            fitted[:, 0] += shoulder**2 * crown_shift * (1-(z/width)**2)**2
        else:
            segment = x > side_stations[0]+1e-5
            terminal = np.isclose(x, side_stations[-1], rtol=0, atol=1e-5)
            tangent = profile(points[np.isclose(x, side_stations[0], rtol=0, atol=1e-5)], 1)
            full = np.interp(h[segment], tangent[:,1], abs(tangent[:,2]))
            fitted[segment, 0] = side_stations[0] + (corner_x(h[segment])-side_stations[0])*np.interp(
                x[segment], side_stations, advance)
            fitted[segment, 2] = np.sign(z[segment])*(full+(width-full)*np.interp(x[segment], side_stations, turn))
            fitted[terminal, 1] = np.maximum(h[terminal], bottom)
            # The low side wraps inside the bumper; keep it inside the rounded lip.
            skirt = h < bumper[:, 1].max()
            limit = np.interp(fitted[skirt, 2], bumper_lip[:, 2], bumper_lip[:, 0])
            fitted[skirt, 0] = np.minimum(fitted[skirt, 0], limit)
            # Also constrain the triangle edges where they cross the top of the bumper.
            lip_h = bumper[:, 1].max()
            if skirt.any():
                # UV seams duplicate some vertices: apply the tightest constraint to
                # all vertices sharing a physical skirt corner.
                _, shared = np.unique(points.round(6), axis=0, return_inverse=True)
                limits = np.full(shared.max()+1, np.inf)
                for a, b in zip(triangles.T, triangles[:, [1, 2, 0]].T):
                    low = np.where(fitted[a,1] < fitted[b,1], a, b)
                    high = np.where(low == a, b, a)
                    cross = (fitted[low,1] < lip_h) & (fitted[high,1] > lip_h)
                    low, high = low[cross], high[cross]
                    t = (lip_h - fitted[low,1]) / (fitted[high,1]-fitted[low,1])
                    z_lip = (1-t)*fitted[low,2]+t*fitted[high,2]
                    limit = np.interp(z_lip, bumper_lip[:,2], bumper_lip[:,0])
                    np.minimum.at(limits, shared[low], (limit-t*fitted[high,0])/(1-t))
                fitted[:,0] = np.minimum(fitted[:,0], limits[shared])
        set_shape(model, node, parts[0], points, fitted, triangles)
        # The enamel and photographed roof eave have separate UVs on the same surface.
        for p in parts[1:]:
            for attr in ('POSITION', 'NORMAL'):
                p['attributes'][attr] = parts[0]['attributes'][attr]
