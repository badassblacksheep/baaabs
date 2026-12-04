"""Finish the cabin side of Earl's clipped donor shell, following its actual openings."""
from collections import defaultdict

import numpy as np

from dj_booth import add_material, read_accessor
from earl_apertures import SURFACES
from field10 import INCH, reading
from field10_assembly import flat_primitive


# The auction interior photos (03, 13, 14) show a warm gray formed ceiling,
# neutral side sheets and a dark lower instrument area. The finish offset is
# a display allowance, not a measurement of Earl's sandwich wall thickness.
INSET_M = .006
FINISHES = {'ceiling': [.58, .56, .50, 1], 'wall': [.38, .38, .35, 1],
            'lower cowl': [.067, .072, .076, 1]}


def clip_height(triangles, height, above=True):
    """Clip in world Y and interpolate smooth normals on new boundary vertices."""
    if not len(triangles):
        return triangles
    signs = (triangles[:, :, 1]-height) * (1 if above else -1)
    whole = np.min(signs, axis=1) >= 0
    result = [triangles[whole]]
    split = (~whole) & (signs.max(axis=1)>0)
    for face, distance in zip(triangles[split], signs[split]):
        polygon = []
        for i, d in enumerate(distance):
            j = (i+1) % 3
            if d >= 0:
                polygon.append(face[i])
            if d*distance[j] < 0:
                polygon.append(face[i]+(face[j]-face[i])*(d/(d-distance[j])))
        result.append(np.array([[polygon[0],polygon[k],polygon[k+1]]
                                for k in range(1, len(polygon)-1)]))
    return np.concatenate(result)


def cabin_primitive(model, triangles, material, springline, crown_scale):
    rows, indices = np.unique(triangles.reshape(-1,6).round(8), axis=0, return_inverse=True)
    outward = rows[:,3:6]
    outward /= np.linalg.norm(outward, axis=1, keepdims=True)
    positions = rows[:,:3] - INSET_M*outward
    # Fit the interior crown to the surveyed headroom above the springline.
    # Apply the same map to both end linings so they still meet the ceiling.
    roof = positions[:,1] > springline
    positions[roof,1] = springline + (positions[roof,1] - springline) * crown_scale
    outward[roof,1] /= crown_scale
    outward[roof] /= np.linalg.norm(outward[roof], axis=1, keepdims=True)
    faces = indices.reshape(-1,3)[:,::-1]
    tri = positions[faces]
    area2 = np.linalg.norm(np.cross(tri[:,1]-tri[:,0], tri[:,2]-tri[:,0]), axis=1)
    faces = faces[area2 > 1e-10]
    return {'material':material, 'indices':model.accessor(faces.ravel().tolist(),1,True),
            'attributes':{'POSITION':model.accessor(positions.tolist(),3),
                          'NORMAL':model.accessor((-outward).tolist(),3)}}


def install_cabin_lining(model):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    nodes = [doc['nodes'][i] for i in donor['children']]
    floor = next(n for n in nodes if n['name']=='Bus__Underside')
    floor_part = doc['meshes'][floor['mesh']]['primitives'][0]
    floor_points = read_accessor(model,floor_part['attributes']['POSITION']) + floor['translation']
    floor_y = floor_points[:,1].max()
    glass = [n for n in nodes if n.get('extras',{}).get('windshield_role')=='fixed_glass']
    sill = min(read_accessor(model,p['attributes']['POSITION'])[:,1].min()+n.get('translation',[0,0,0])[1]
               for n in glass for p in doc['meshes'][n['mesh']]['primitives'])

    walls = SURFACES['driver'] + SURFACES['curb']
    groups = defaultdict(list)
    for n in nodes:
        name = n['name']
        roof = name=='Bus__Rolled roof'
        fascia = name in ('Bus__Front fascia','Bus__Rear fascia')
        side = name.startswith(walls) and name.rsplit(' ',1)[-1].isdigit()
        if 'mesh' not in n or not (roof or side or fascia):
            continue
        # Use the cut, visible mesh. Its archived predecessor includes the
        # photographed windows, door leaves, hatches and stairwell openings.
        for p in doc['meshes'][n['mesh']]['primitives']:
            if doc['materials'][p['material']].get('alphaMode','OPAQUE') != 'OPAQUE':
                continue
            a = p['attributes']
            xyz = read_accessor(model,a['POSITION']) + n.get('translation',[0,0,0])
            rows = np.column_stack((xyz,read_accessor(model,a['NORMAL'])))
            faces = rows[read_accessor(model,p['indices']).reshape(-1,3)]
            if roof:
                groups['ceiling'].append(faces)
                continue
            faces = clip_height(faces, floor_y)
            if name=='Bus__Front fascia':
                groups['lower cowl'].append(clip_height(faces, sill, above=False))
                faces = clip_height(faces, sill)
            groups['wall'].append(faces)

    ceiling = np.concatenate(groups['ceiling'])
    crown = np.max(ceiling[:,:,1] - INSET_M * ceiling[:,:,4])
    springline = floor_y + reading('INT-004') * INCH
    crown_scale = (floor_y + reading('INT-003') * INCH - springline) / (crown - springline)
    parts = []
    for finish, color in FINISHES.items():
        slot = add_material(model, 'Workshop_bus_Cabin_'+finish.replace(' ','_'), color, .78)
        doc['materials'][slot]['doubleSided'] = False
        parts.append(cabin_primitive(model,np.concatenate(groups[finish]),slot,springline,crown_scale))
    # Close the strip between the flat subfloor and the curved inner sheets.
    # Their cut lower edges already stop at the entrance and side door jambs.
    lo, hi = floor_points.min(axis=0), floor_points.max(axis=0)
    skirt = []
    for finish in ('wall', 'lower cowl'):
        triangles = np.concatenate(groups[finish])
        bottom = np.isclose(triangles[:,:,1],floor_y,atol=1.e-7,rtol=0)
        for face,mask in zip(triangles[bottom.sum(1)==2],bottom[bottom.sum(1)==2]):
            a,b = face[mask,:3] - INSET_M*face[mask,3:6]
            aa,bb = np.clip([a,b],lo,hi)
            for tri in (np.array([a,b,bb]), np.array([a,bb,aa])):
                tri[:,1] = floor_y
                if np.cross(tri[1]-tri[0],tri[2]-tri[0])[1] < 0:
                    tri = tri[::-1]
                skirt.append(tri)
    xyz = np.concatenate(skirt)
    parts.append(flat_primitive(model,xyz,np.arange(len(xyz)).reshape(-1,3),floor_part['material']))
    name = 'Bus__Cabin inner sheet finishes'
    mesh = len(doc['meshes'])
    doc['meshes'].append({'name':name,'primitives':parts})
    donor['children'].append(len(doc['nodes']))
    doc['nodes'].append({'name':name,'mesh':mesh,'extras':{'road_retained':True,'cabin_lining':True,
                         'finish_reference':'Earl auction interior photos 03, 13 and 14',
                         'display_inset_m':INSET_M}})
