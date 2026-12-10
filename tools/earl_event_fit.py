"""Fit removable BAAABS review geometry to the active donor assembly, in glTF coordinates."""
import numpy as np

from body_workshop import surfaces, world_meshes
from dj_booth import add_material, block
from earl_cabin_furniture import circular, in_frame, plate, solid
from earl_entry_door import tube
from earl_exterior import glyph_faces
from field10_assembly import flat_primitive


def display_mesh(model, name, batches, **meta):
    doc = model.doc
    primitives = []
    for polygons, material in batches:
        triangles = np.array([[face[0], face[i], face[i+1]] for face in polygons for i in range(1, len(face)-1)])
        primitives.append(flat_primitive(model, triangles.reshape(-1,3),
            np.arange(triangles.size//3).reshape(-1,3), material))
    mesh = len(doc['meshes'])
    doc['meshes'].append({'name':name, 'primitives':primitives})
    doc['scenes'][doc.get('scene', 0)]['nodes'].append(len(doc['nodes']))
    doc['nodes'].append({'name':name, 'mesh':mesh, 'extras':meta})


def stop_face():
    """Use the cockpit's existing lettering outlines for the white STOP legend."""
    outlines = []
    pen = 0.
    for char in 'STOP':
        glyph = glyph_faces(char)
        outlines.extend(glyph + [pen,0])
        pen += np.ptp(glyph[:,:,0]) + .095
    letters = np.asarray(outlines)
    lo, hi = letters.min(axis=(0,1)), letters.max(axis=(0,1))
    xy = (letters-(lo+hi)/2)/(hi-lo)*[.087,.024]
    return np.dstack((xy, np.full(xy.shape[:2], .0992)))


def driver_stop(center, shell, cap, bezel, ink):
    def place(faces):
        return in_frame(faces, center, [-1,0,0], [0,0,1])
    def ring(profile):
        return place(solid([circular(radius, height, 48) for radius, height in profile]))
    # Broad crown over a narrow stem. The case sits on the removable console shelf.
    return [
        (place(plate(.171,.158,.014,0,.029)), bezel),
        (place(plate(.175,.161,.014,.029,.043)), shell),
        (ring([(.048,.043),(.048,.048),(.034,.051),(.034,.065)]), bezel),
        (ring([(.039,.063),(.060,.067),(.068,.075),(.068,.087),(.063,.096),(.055,.099)]), cap),
        (place(stop_face()), ink),
    ]


def outer_frame(base, lower_ring):
    """Exterior silhouette only. The front and rear openings keep the bay visible."""
    lo, hi = base
    center = lower_ring.mean(axis=0)
    y0 = hi[1]
    y1 = lower_ring[:,1].min()
    hull = []
    for side in (-1, 1):
        for end in (-1, 1):
            foot = [(lo[0]+hi[0])/2+end*.45*(hi[0]-lo[0]), y0,
                    (lo[2]+hi[2])/2+side*.44*(hi[2]-lo[2])]
            shoulder = [foot[0], y1-.18, foot[2]]
            crest = [center[0]+end*.092, y1, center[2]+side*.065]
            hull += tube(np.array([foot, shoulder, crest]), .013)
    return hull


def install_flame_study(model, revision):
    doc = model.doc
    scene = doc['scenes'][doc.get('scene', 0)]
    bounds = {}
    event_materials = set()
    other_materials = set()
    masts = []
    mast_feet = {}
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
        if is_mast or name in {'Bus__Driver side switch console', 'Right_tote_end', 'Left_tote_base', 'Right_tote_base'}:
            cloud = np.vstack([tri.reshape(-1, 3) for _, tri in surfaces(model, node, world)])
            bounds[name] = (cloud.min(0), cloud.max(0))
            if is_mast:
                masts.append(cloud)
                side = 'Left' if cloud[:,2].mean() > 0 else 'Right'
                foot = cloud[cloud[:,1] < cloud[:,1].mean()]
                mast_feet[side] = np.unique(foot.round(6), axis=0)
    if len(masts) != 2 or event_materials & other_materials:
        raise ValueError('Expected two removable masts and materials exclusive to the flame kit')

    shell = add_material(model, 'Workshop_equipment_event_Stop case', [.9, .51, .04, 1])
    cap = add_material(model, 'Workshop_equipment_event_Stop button', [.83, .033, .052, 1])
    bezel = add_material(model, 'Workshop_equipment_event_Stop bezel', [.032,.037,.045,1], .48)
    ink = add_material(model, 'Workshop_equipment_event_Stop legend', [.96,.96,.90,1], .58)
    finish = add_material(model, 'Workshop_equipment_event_Mast jacket', [.16,.21,.25,1], .36,.62)
    event_materials.update([shell, cap, bezel, ink, finish])
    for side, foot in mast_feet.items():
        faces = outer_frame(bounds[side+'_tote_base'], foot)
        display_mesh(model, side+' removable mast jacket', [(faces, finish)],
                     component='equipment', flame_study_role='bay', road_retained=False)


    # A detachable case on the side console and a loose pendant shown in its
    # stowed position. Neither anchor locates an operator or proves reach.
    for role, datum in [('driver', 'Bus__Driver side switch console'), ('operator', 'Right_tote_end')]:
        low, high = bounds[datum]
        center = (low + high) / 2
        center[1] = high[1]
        x, y, z = center
        if role == 'driver':
            batches = driver_stop(center, shell, cap, bezel, ink)
            controls[role] = [x,y+.099,z]
        else:
            faces = block(x-.074, x+.074, y, y+.055, z-.056, z+.056)
            button = tube(np.array([[x,y+.055,z],[x,y+.088,z]]), .034)
            batches = [(faces, shell), (button, cap)]
            controls[role] = [x,y+.07,z]
        display_mesh(model, 'BAAABS removable '+role+' stop', batches,
                     component='equipment', flame_study_role=role, road_retained=False)

    cloud = np.vstack(masts)
    scene['extras']['flame_study'] = dict(revision=revision,
        target_m=((cloud.min(0)+cloud.max(0))/2).tolist(), controls=controls,
        cockpit_camera=dict(target_m=(np.array(controls['driver'])+[-.16,-.025,-.14]).tolist(),
                            azimuth_deg=146, polar_deg=51, radius_m=.88, fov_deg=52),
        materials=sorted(doc['materials'][i]['name'] for i in event_materials))
