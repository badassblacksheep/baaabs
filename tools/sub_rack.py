"""Fit the event audio to the donor wall and hang the display cradle from the fixed deck."""
import json

import numpy as np

from body_workshop import world_meshes
from dj_panel_layout import node_matrix
from skirt_fit import DESIGN
from survey_deck import mesh_bounds, set_matrix
from survey_fit import INCH, ROOT


def install_sub_rack(model):
    doc = model.doc
    scene = doc['scenes'][doc.get('scene', 0)]
    items = list(world_meshes(model))
    audio = {n['name']: (n, w, mesh_bounds(model, n, w)) for n, w in items
             if n.get('extras', {}).get('component') in ('sound', 'sound_mount')}
    cabinets = np.array([bounds for name, (_, _, bounds) in audio.items() if name.endswith('JBL_SRX918S')])
    subs = np.stack([cabinets[:, 0].min(0), cabinets[:, 1].max(0)])
    # Intersect the bank's longitudinal span with Earl's modeled lower bodywork.
    skins = [mesh_bounds(model, n, w) for n, w in items if n['name'].startswith('Bus__Driver lower skin ')]
    wall = max(hi[2] for lo, hi in skins if lo[0] < subs[1, 0] and hi[0] > subs[0, 0])
    array = audio['Front_hump_JBL_SRX906LA_1'][2]
    tray = audio['Front_hump_array_support_shelf'][2]
    shelf = audio['Front_hump_sub_shelf'][2]
    rail = audio['Front_hump_support_rail'][2]
    tube = rail[1, 0] - rail[0, 0]  # Reuse the inherited display section.
    # The cabinet sits on the tray, which sits on the lower rail. Set clearance
    # at the underside of the steel, using the assembly's tire-ground datum.
    rail_bottom = subs[0, 1] - np.ptp(shelf[:, 1]) - tube
    bank_lift = max(0., DESIGN['groundClearance']['targetIn'] * INCH - rail_bottom)
    subs[:, 1] += bank_lift
    array_lift = subs[1, 1] + np.ptp(tray[:, 1]) - array[0, 1]
    shelf_lift = subs[0, 1] - shelf[1, 1]
    shelves = []
    for name, (node, world, bounds) in audio.items():
        if 'hump_support_' in name or name == 'Bass bay | black backing panel':
            # These floating arms and backing occupied the former stand-off.
            node.pop('mesh')
            node.pop('extras', None)
            continue
        if name.endswith('_sub_shelf'):
            dy, dz = shelf_lift, wall - bounds[0, 2]
            shelves.append(bounds + [0, dy, dz])
        elif name.endswith('_array_support_shelf'):
            dy, dz = subs[1, 1] - bounds[0, 1], wall - bounds[0, 2]
        elif '_array_' in name.lower() or 'JBL_SRX906LA' in name:
            dy, dz = array_lift, wall - array[0, 2]
        else:
            dy, dz = bank_lift, wall - subs[0, 2]
        local = node_matrix(node)
        parent = world @ np.linalg.inv(local)
        local[:3, 3] += np.linalg.solve(parent[:3, :3], [0, dy, dz])
        set_matrix(node, local)

    # The two end frames flank the cabinet bank. Locate both receiver points on
    # the fixed side bearer and the longitudinal rails against the tray undersides.
    (beam,) = [mesh_bounds(model, n, w) for n, w in items
               if n.get('extras', {}).get('floor_role') == 'Continuous side bearer' and w[2, 3] > 0]
    source = json.loads((ROOT/'site/structural/modular-07/design.json').read_text())['audio']
    shelves = np.asarray(shelves)
    start = min(shelves[:, 0, 0]) - tube/2
    end = max(shelves[:, 1, 0]) + tube/2
    level = min(shelves[:, 0, 1]) - tube/2
    inside, outside = wall + tube/2, max(shelves[:, 1, 2]) - tube/2
    beam_face = beam[1, 2]
    upper, lower = beam[1, 1] - tube/2, beam[0, 1] + tube/2
    # The fixed-floor bearer already instances a centered unit box with flat normals.
    template = next(n for n, _ in items if n.get('extras', {}).get('floor_role') == 'Continuous side bearer')
    primitive, = doc['meshes'][template['mesh']]['primitives']
    mat = len(doc['materials'])
    doc['materials'].append(dict(name='Workshop_equipment_Sub_cradle', pbrMetallicRoughness=dict(
        baseColorFactor=[.26, .32, .35, 1], metallicFactor=.64, roughnessFactor=.46)))
    mesh = len(doc['meshes'])
    doc['meshes'].append(dict(name='Sub cradle member envelope', primitives=[dict(primitive, material=mat)]))
    children = []

    def member(label, a, b, role):
        axis = np.subtract(b, a)
        unit = axis/np.linalg.norm(axis)
        # End frames are transverse. The common longitudinal axis is their tube width.
        width = np.array([1, 0, 0]) if role != 'rail' else np.array([0, 1, 0])
        matrix = np.eye(4)
        matrix[:3, :3] = np.column_stack((axis, width*tube, np.cross(unit, width)*tube))
        matrix[:3, 3] = np.add(a, b)/2
        node = dict(name='Sub cradle | '+label, mesh=mesh,
                    extras=dict(component='sound_mount', rack_role=role, road_retained=False))
        set_matrix(node, matrix)
        children.append(len(doc['nodes']))
        doc['nodes'].append(node)

    for end_name, x in [('front', start), ('rear', end)]:
        points = dict(root=[x, lower, beam_face], top=[x, upper, beam_face],
                      elbow=[x, lower, inside], heel=[x, level, inside], toe=[x, level, outside])
        for a, b, label in source['cradleMembers']:
            member(f'{end_name} {label.lower()}', points[a], points[b], label)
    for edge, z in [('inside', inside), ('outside', outside)]:
        member(edge+' lower rail', [start, level, z], [end, level, z], 'rail')
    index = len(doc['nodes'])
    scene['nodes'].append(index)
    doc['nodes'].append(dict(name='Driver-side JBL sub cradle', children=children))
    scene['extras']['sub_rack'] = dict(target_m=[(start+end)/2, (upper+level)/2, (inside+outside)/2],
                                       source='structural/iteration-07.html', status='Unrated display geometry')
