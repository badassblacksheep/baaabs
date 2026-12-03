"""Register Earl's shop photographs and form the nose of the active donor roof."""
import copy
import json
from pathlib import Path

import numpy as np

from dj_booth import read_accessor
from earl_front_profile import FrontProfile
from panel_patterns import clip

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'reference/donor-bus/2007-thomas-hdx/shop-2026-12-03/registration.json').read_text())


def atlas_uv(photo, pixels):
    return (pixels - photo['cropXYWH'][:2] + photo['atlasOrigin']) / CONFIG['atlasSize']


def side_uv(points, eave=False):
    photo = CONFIG['side']
    x, height = points[:, :2].T
    station = np.array(photo['stations']).T
    column, *rows = [np.interp(x, station[0], line) for line in station[1:]]
    heights = photo['modelHeightsM']
    arch = np.vstack((station[:2].T, photo['archEnds']))
    arch = arch[np.argsort(arch[:,0])]
    blend = np.clip((heights[2]-height)/(heights[2]-heights[1]), 0, 1)
    column += blend*(np.interp(x, arch[:,0], arch[:,1])-column)
    row = [np.interp(h, heights, bands) for h, bands in zip(height, zip(*rows))]
    row = np.array(row)
    if eave:
        # The protruding mirror covers the short front corner in this photograph.
        clear_x, clear_y = photo['unobscuredEavePx']
        obscured = column < clear_x
        column[obscured] = clear_x
        row[obscured] = np.maximum(row[obscured], clear_y)
    else:
        for cx, cy, rx, ry in photo['wheelLipsPx']:
            dx = (column-cx)/rx
            inside = abs(dx) < 1
            lip = cy - ry*np.sqrt(1-dx[inside]**2)
            row[inside] = np.minimum(row[inside], lip)
    return atlas_uv(photo, np.column_stack((column, row)))


def front_uv(points, width, arch_height, bumper=False):
    photo = CONFIG['front']
    height, z = points[:, 1:].T
    stations, row, half_span = np.array(photo['bumperRows' if bumper else 'faceRows']).T
    lateral = z / width
    y = np.interp(height, stations, row)
    if not bumper:
        # Map the upper rim to the traced yellow outline all the way around the sign.
        span, outline = np.array(photo['crown']).T
        rise = (height - stations[-1]) / np.maximum(arch_height - stations[-1], 1e-6)
        y += np.clip(rise, 0, 1) * (np.interp(abs(lateral), span, outline) - row[-1])
    x = photo['frontCenterX'] + lateral * np.interp(height, stations, half_span)
    return atlas_uv(photo, np.column_stack((x, y)))


def set_shape(model, node, prim, original, fitted, triangles=None):
    changed = np.any(abs(original-fitted) > 1e-8, axis=1)
    if not np.any(changed):
        return
    attrs = prim['attributes']
    attrs['POSITION'] = model.accessor((fitted-node['translation']).tolist(), 3)
    tri = read_accessor(model, prim['indices']).reshape(-1, 3) if triangles is None else triangles
    a, b, c = fitted[tri].transpose(1, 0, 2)
    faces = np.cross(b-a, c-a)
    normals = read_accessor(model, attrs['NORMAL']).astype(float)
    # Smooth duplicated UV vertices at the same physical point.
    _, group = np.unique(original.round(6), axis=0, return_inverse=True)
    sums = np.zeros((group.max()+1, 3))
    for col in tri.T:
        np.add.at(sums, group[col], faces)
    sums = sums[group]
    lengths = np.linalg.norm(sums, axis=1)
    mask = changed & (lengths > 1e-12)
    smooth = sums[mask] / lengths[mask, None]
    normals[mask] = np.where((smooth*normals[mask]).sum(axis=1)[:,None] < 0, -smooth, smooth)
    attrs['NORMAL'] = model.accessor(normals.tolist(), 3)


def install_clearance_marker(model, roof, profile, material):
    """Project only the unobscured amber lens from the shop photo onto the formed eave."""
    photo = CONFIG['side']
    marker = photo['clearanceMarker']
    pixels = np.array(marker['outlinePx'])
    origin_px = pixels.mean(axis=0)
    origin = np.array([profile.roof_nose + marker['centerAftM'], marker['centerHeightM']])
    scale = marker['widthM'] / np.ptp(pixels[:,0]) * np.array([1.,-1.])
    outline = origin + (pixels - origin_px)*scale
    low, high = outline.min(axis=0), outline.max(axis=0)
    signed = np.sum(outline[:,0]*np.roll(outline[:,1],-1) - outline[:,1]*np.roll(outline[:,0],-1))
    vertices, faces = [], []
    for part in model.doc['meshes'][roof['mesh']]['primitives']:
        pos = read_accessor(model, part['attributes']['POSITION']) + roof['translation']
        tris = pos[read_accessor(model, part['indices']).reshape(-1,3)]
        candidates = ((tris[:,:,2].min(axis=1) > 0)
                      & (tris[:,:,:2].max(axis=1) >= low).all(axis=1)
                      & (tris[:,:,:2].min(axis=1) <= high).all(axis=1))
        for tri in tris[candidates]:
            polygon = tri
            for a,b in zip(outline,np.roll(outline,-1,axis=0)):
                dx,dy = b-a
                polygon = clip(polygon, [*a,0], [-dy,dx,0], np.sign(signed))
                if len(polygon) < 3:
                    break
            if len(polygon) >= 3:
                base = len(vertices)
                faces.extend(k for i in range(1,len(polygon)-1) for k in (base,base+i,base+i+1))
                vertices.extend(polygon)
    if not faces:
        raise ValueError('The clearance marker is outside the driver eave')
    points = np.array(vertices)
    uv = atlas_uv(photo, origin_px + (points[:,:2]-origin)/scale)
    points[:,2] += marker['projectionM']
    name = 'Bus__Driver clearance marker'
    node = model.mesh(name, points.tolist(), faces, material, uv.tolist())
    model.doc['nodes'][node].update(translation=[0,0,0], extras={'road_retained':True})
    donor = next(n for n in model.doc['nodes'] if n['name'] == 'DONOR_BUS')
    donor['children'].append(node)


def install_earl_photos(model):
    doc = model.doc
    nodes = {n['name']:n for n in doc['nodes'] if n.get('name','').startswith('Bus__')}
    def primitives(name):
        return doc['meshes'][nodes[name]['mesh']]['primitives']
    def xyz(name):
        attr = primitives(name)[0]['attributes']['POSITION']
        return read_accessor(model, attr).astype(float) + nodes[name]['translation']

    front, roof = 'Bus__Front fascia', 'Bus__Rolled roof'
    bumper = 'Bus__Front bumper'
    top = xyz(roof)
    side = np.vstack([xyz('Bus__Driver glazing band 01'), xyz('Bus__Driver lower skin 01')])
    profile = FrontProfile(top, xyz(front), side, CONFIG['side']['modelHeightsM'][2], CONFIG['brow'])
    edge, width = profile.rim, profile.width
    base_mat = primitives(front)[0]['material']
    photo_mat = copy.deepcopy(doc['materials'][base_mat])
    photo_mat['name'] = 'Workshop_bus_Shop_photographs'
    binding = photo_mat['pbrMetallicRoughness']['baseColorTexture']
    texture = doc['textures'][binding['index']].copy()
    path = ROOT / 'site/assets' / CONFIG['atlas']
    texture['source'] = len(doc['images'])
    doc['images'].append({'name':path.name, 'mimeType':'image/jpeg', 'bufferView':model.data(path.read_bytes())})
    binding['index'] = len(doc['textures'])
    doc['textures'].append(texture)
    material = len(doc['materials'])
    doc['materials'].append(photo_mat)

    shape = CONFIG['brow']
    # Match the unphotographed crown paint to the unobstructed eave sample.
    paint = copy.deepcopy(doc['materials'][primitives(roof)[0]['material']])
    paint['name'] = 'Workshop_bus_Roof_enamel'
    srgb = np.array(shape['paintSampleSrgb8']) / 255.
    paint['pbrMetallicRoughness']['baseColorFactor'] = [*(((srgb+.055)/1.055)**2.4).tolist(), 1.]
    primitives(roof)[0]['material'] = len(doc['materials'])
    doc['materials'].append(paint)

    for name, node in nodes.items():
        driver = name.startswith(('Bus__Driver glazing band ', 'Bus__Driver lower skin '))
        curb = name.startswith(('Bus__Curb glazing band ', 'Bus__Curb lower skin ')) and name.endswith((' 01', ' 02'))
        if not (driver or curb or name in (front, bumper, roof)):
            continue
        parts = primitives(name)
        for prim in list(parts):
            attrs = prim['attributes']
            points = read_accessor(model, attrs['POSITION']).astype(float) + node['translation']
            if name != bumper:
                part = 'roof' if name == roof else 'face' if name == front else 'side'
                set_shape(model, node, prim, points, profile.apply(points, part))
            if name == roof:
                # Only the visible driver's eave uses the broadside photograph.
                tri = read_accessor(model, prim['indices']).reshape(-1,3)
                eave = points[tri,2].mean(axis=1) > width*.68
                prim['indices'] = model.accessor(tri[~eave].ravel().tolist(), 1, True)
                prim = {**prim, 'attributes':attrs.copy(), 'indices':model.accessor(tri[eave].ravel().tolist(), 1, True)}
                parts.append(prim)
            elif prim['material'] != base_mat or curb:
                continue  # Independent DJ panes and the existing curb-side photograph.
            if name in (front, bumper):
                uv = front_uv(points, width if name == front else np.max(abs(points[:,2])),
                              np.interp(points[:,2],edge[:,2],edge[:,1]), name == bumper)
            else:
                uv = side_uv(points, eave=name == roof)
            prim['material'] = material
            prim['attributes']['TEXCOORD_0'] = model.accessor(uv.tolist(), 2)

    install_clearance_marker(model, nodes[roof], profile, material)


def pack_photos(originals):
    """Repack the two supplied photographs at their registered crops; strip camera metadata."""
    import subprocess
    width, height = CONFIG['atlasSize']
    photos = [CONFIG['side'], CONFIG['front']]
    filters, inputs = [], []
    for i, photo in enumerate(photos):
        inputs.extend(['-i', str(originals / photo['source'])])
        w, h = photo['referenceSize']
        x, y, cw, ch = photo['cropXYWH']
        filters.append(f'[{i}:v]scale={w}:{h}:flags=lanczos,crop={cw}:{ch}:{x}:{y}[tile{i}]')
    x, y = photos[0]['atlasOrigin']
    filters.append(f'[tile0]pad={width}:{height}:{x}:{y}[sheet]')
    x, y = photos[1]['atlasOrigin']
    filters.append(f'[sheet][tile1]overlay={x}:{y},format=yuvj444p[out]')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *inputs, '-filter_complex', ';'.join(filters),
                    '-map', '[out]', '-map_metadata', '-1', '-frames:v', '1', '-q:v', '2',
                    str(ROOT/'site/assets'/CONFIG['atlas'])], check=True)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=pack_photos.__doc__)
    parser.add_argument('originals', type=Path)
    pack_photos(parser.parse_args().originals)
