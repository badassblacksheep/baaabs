"""Fit removable BAAABS review geometry to the active donor assembly, in glTF coordinates."""
import numpy as np

from body_workshop import surfaces, world_meshes
from dj_booth import add_material, block
from earl_entry_door import tube
from field10_assembly import flat_primitive


def install_flame_study(model, revision):
    doc = model.doc
    scene = doc['scenes'][doc.get('scene', 0)]
    bounds = {}
    event_materials = set()
    other_materials = set()
    masts = []
    controls = {}
    for node, world in world_meshes(model):
        name = node['name']
        meta = node.get('extras', {})
        is_mast = meta.get('component') == 'poofer'
        is_bay = (meta.get('display_tote') or name.endswith('_accumulator_envelope')
                  or name in {'Left enclosure space · review volume', 'Right enclosure space · review volume'})
        indices = {p['material'] for p in doc['meshes'][node['mesh']]['primitives']}
        if is_mast or is_bay:
            meta.update(flame_study_role='mast' if is_mast else 'bay', road_retained=False)
            event_materials.update(indices)
        else:
            other_materials.update(indices)
        if is_mast or name in {'Bus__Driver side switch console', 'Right_tote_end'}:
            cloud = np.vstack([tri.reshape(-1, 3) for _, tri in surfaces(model, node, world)])
            bounds[name] = (cloud.min(0), cloud.max(0))
            if is_mast:
                masts.append(cloud)
    if len(masts) != 2 or event_materials & other_materials:
        raise ValueError('Expected two removable masts and materials exclusive to the flame kit')

    shell = add_material(model, 'Workshop_equipment_event_Stop case', [.9, .51, .04, 1])
    cap = add_material(model, 'Workshop_equipment_event_Stop button', [.83, .033, .052, 1])
    event_materials.update([shell, cap])

    # A detachable case on the side console and a loose pendant shown in its
    # stowed position. Neither anchor locates an operator or proves reach.
    for role, datum in [('driver', 'Bus__Driver side switch console'), ('operator', 'Right_tote_end')]:
        low, high = bounds[datum]
        center = (low + high) / 2
        center[1] = high[1]
        x, y, z = center
        faces = block(x-.074, x+.074, y, y+.055, z-.056, z+.056)
        button = tube(np.array([[x,y+.055,z],[x,y+.088,z]]), .034)
        primitives = []
        for polygons, material in [(faces, shell), (button, cap)]:
            triangles = np.array([[face[0], face[i], face[i+1]] for face in polygons for i in range(1, len(face)-1)])
            primitives.append(flat_primitive(model, triangles.reshape(-1,3),
                np.arange(triangles.size//3).reshape(-1,3), material))
        name = 'BAAABS removable ' + role + ' stop · envelope'
        mesh = len(doc['meshes'])
        doc['meshes'].append({'name':name, 'primitives':primitives})
        scene['nodes'].append(len(doc['nodes']))
        doc['nodes'].append({'name':name, 'mesh':mesh, 'extras':{
            'component':'equipment', 'flame_study_role':role, 'road_retained':False}})
        controls[role] = [x,y+.07,z]

    cloud = np.vstack(masts)
    scene['extras']['flame_study'] = dict(revision=revision,
        target_m=((cloud.min(0)+cloud.max(0))/2).tolist(), controls=controls,
        materials=sorted(doc['materials'][i]['name'] for i in event_materials))
