"""Working emergency exits and luggage hatches, traced on Earl's registered skins."""
from collections import defaultdict

import numpy as np

from dj_booth import add_material, difference, make_surface
from earl_apertures import surface_fragments
from earl_windows import window_glass


def rounded(bounds, radius=0., slope=0.):
    """CCW local silhouette in the side XY (or aft ZY) plane."""
    a,b,c,d = bounds
    if not radius:
        return np.array([[a,c],[b,c],[b,d],[a,d]])
    points = []
    for i,(u,v) in enumerate(((b-radius,c+radius),(b-radius,d-radius),
                              (a+radius,d-radius),(a+radius,c+radius))):
        for angle in np.linspace((i-1)*np.pi/2,i*np.pi/2,5):
            s = u+radius*np.cos(angle)
            points.append([s,v+radius*np.sin(angle)+slope*s])
    return np.array(points)


def inset(bounds, gap):
    a,b,c,d = bounds
    return [a+gap,b-gap,c+gap,d-gap]


def surface_points(faces, axes, uv):
    """Lift projected perimeter samples onto the original triangulated donor skin."""
    triangles = np.array([face[[0,j,j+1],:3] for _,face in faces for j in range(1,len(face)-1)])
    a,b,c = triangles[:,:,axes].transpose(1,0,2)
    basis = np.stack((b-a,c-a),axis=2)
    valid = abs(np.linalg.det(basis)) > 1e-12
    inv = np.linalg.inv(basis[valid])
    out = []
    for p in uv:
        bc = np.einsum('ijk,ik->ij',inv,p-a[valid])
        weights = np.column_stack((1-bc.sum(1),bc))
        i = np.argmax(weights.min(1))
        if weights[i].min() < -.001:
            raise ValueError(f'Service opening sample lies outside donor skin: {p}')
        out.append(weights[i] @ triangles[valid][i])
    return np.asarray(out)


def polygon_face(points):
    pts = np.asarray(points)
    norm = np.cross(pts[1]-pts[0],pts[-1]-pts[0])
    norm /= np.linalg.norm(norm)
    return np.column_stack((pts,np.tile(norm,(len(pts),1)),np.zeros((len(pts),2))))


def edge_faces(perimeter, depth):
    return [polygon_face([a,b,b-depth,a-depth]) for a,b in zip(perimeter,np.roll(perimeter,-1,axis=0))]


def install_leaf(model, spec, glass, backing, rubber, hardware):
    surface, group, label, bounds, radius, slope, pane_bounds = spec
    rear = surface == 'rear'
    is_bay = group == 'bays'
    sign = 1 if surface == 'driver' else -1
    outward = np.array([1.,0.,0.]) if rear else np.array([0.,0.,sign])
    axes = (2,1) if rear else (0,1)
    loop = rounded(bounds,radius,slope)
    opening = {'surface':surface,'polygon':loop.tolist()}
    source = list(surface_fragments(model,opening))
    # Stay inside the stationary throat, including at the hinge corners.
    edge = rounded(inset(bounds,.003),max(0.,radius-.003),slope)
    outline = rounded(pane_bounds, .074 if rear else .057, slope) if pane_bounds else None
    pane = rounded(inset(pane_bounds,.019), .055 if rear else .038, slope) if pane_bounds else None
    skin, gap, backs, glass_faces, gaskets = defaultdict(list), [], [], [], []
    thickness = .023 if is_bay else .034
    depth = outward*thickness

    for mat,source_face in source:
        packed = np.column_stack((source_face[:,axes],source_face))
        trim, leaf = difference(packed,edge)
        gap.extend(poly[:,2:] for poly in trim)
        if leaf is None:
            continue
        metal, center = difference(leaf,outline) if outline is not None else ([leaf],None)
        for piece in metal:
            front = piece[:,2:]
            skin[rubber if rear else mat].append(front)
            back = front[::-1].copy()
            back[:,:3] -= depth
            back[:,3:6] *= -1
            backs.append(back)
        if center is not None:
            gasket, center = difference(center,pane)
            for piece in gasket:
                front = piece[:,2:].copy()
                front[:,:3] += .001*outward
                gaskets.append(front)
                inner = front[::-1].copy()
                inner[:,:3] -= depth
                inner[:,3:6] *= -1
                backs.append(inner)
            if center is not None:
                center = center[:,2:].copy()
                center[:,:3] -= .008*outward
                glass_faces.append(center)

    # Multiple samples per straight edge keep the vertical relief contiguous at
    # both belt-line creases, including when the leaf has swung clear.
    def perimeter(curve):
        uv = np.concatenate([a+(b-a)*np.arange(n)[:,None]/n
                             for a,b in zip(curve,np.roll(curve,-1,axis=0))
                             for n in [max(1,int(np.ceil(np.linalg.norm(b-a)/.10)))]])
        return surface_points(source,axes,uv)

    moving_edge = perimeter(edge)
    backs.extend(edge_faces(moving_edge,depth))
    if pane is not None:
        gaskets.extend(edge_faces(perimeter(pane)+.001*outward,depth+.001*outward))
    gap.extend(edge_faces(perimeter(loop),depth+.006*outward))
    # Hinge lines, lift poses and reveal thicknesses are visual estimates. The
    # two side exits pivot about their forward jambs. Keep bay lids below those
    # exits' lower edges in the interactive open pose.
    if rear:
        origin = np.array([moving_edge[:,0].max()+.003,bounds[3]+.007,0.])
        axis, angle = [0,0,1], 72.
    else:
        hinge_u = (bounds[0]+bounds[1])/2 if is_bay else bounds[0]
        hinge_v = bounds[3] if is_bay else (bounds[2]+bounds[3])/2
        origin = np.array([hinge_u,hinge_v,sign*(abs(moving_edge[:,2]).max()+.004)])
        axis, angle = ([1,0,0], -sign*86.) if is_bay else ([0,1,0], -sign*93.)

    # The lower edge of each bay lid has a folded inner stiffener, visible
    # with its hold-open catch in the auction photos. Exits have an inside
    # release lever, installed on their free side or below the rear glass.
    a,b,c,d = bounds
    if is_bay:
        handle_area = [a+.032,b-.032,c+.035,c+.054]
    elif rear:
        handle_area = [(a+b)/2-.065,(a+b)/2+.065,c+.018,c+.042]
    else:
        handle_area = [b-.093,b-.054,1.58,1.70]
    # Sample the plane inside the perimeter. The rear's lower edge has a
    # slight diagonal due to the perspective retained in its registered image.
    handle_uv = rounded(handle_area)
    handle_uv[:,1] += slope*handle_uv[:,0]
    base = surface_points(source,axes,handle_uv)-depth
    cap = base-.016*outward
    skin[hardware].extend(edge_faces(base,.016*outward))
    skin[hardware].append(polygon_face(cap))
    skin[backing].extend(backs)
    skin[rubber].extend(gaskets)
    skin[glass].extend(glass_faces)

    def mesh(label, batches, pivot, extras):
        parts = []
        for mat, faces in batches.items():
            if faces:
                for face in faces:
                    face[:,3:6] /= np.linalg.norm(face[:,3:6], axis=1)[:,None]
                parts.append(make_surface(model,faces,mat,pivot))
        mesh_id = len(model.doc['meshes'])
        model.doc['meshes'].append({'name':label,'primitives':parts})
        node = {'name':label,'mesh':mesh_id,'translation':pivot.tolist(),
                'extras':dict(road_retained=True,**extras)}
        idx = len(model.doc['nodes'])
        model.doc['nodes'].append(node)
        return idx

    base_name = 'Bus__'+label
    root = next(n for n in model.doc['nodes'] if n['name']=='DONOR_BUS')
    root['children'].append(mesh(base_name+' jamb', {rubber:gap}, origin, {'service_role':'jamb'}))
    if not rear and not is_bay:
        doc = model.doc
        # The outline traced on the outside includes the door's lower skirt.
        # Bridge the aisle slab to the inside of the closed door at walking
        # height. A recessed apron closes the exposed floor edge below it.
        floor = next(n for n in doc['nodes'] if n['name'] == 'Bus__Underside')
        slab = doc['meshes'][floor['mesh']]['primitives'][0]
        extent = doc['accessors'][slab['attributes']['POSITION']]
        floor_y = floor['translation'][1] + extent['max'][1]
        floor_z = floor['translation'][2] + extent['max' if sign > 0 else 'min'][2]
        low_a, low_b, top_b, top_a = surface_points(
            source, axes, [(a,c), (b,c), (b,floor_y), (a,floor_y)]
        ) - depth - .006*outward
        walk = np.array([[a,floor_y,floor_z], [b,floor_y,floor_z], top_b, top_a])
        apron = np.array([low_a, top_a, top_b, low_b])
        # Winding faces the walking surface upward and the apron outward.
        if sign > 0:
            walk, apron = walk[::-1], apron[::-1]
        root['children'].append(mesh(base_name+' threshold',
                                     {hardware:[polygon_face(walk)], backing:[polygon_face(apron)]},
                                     origin, {'service_role':'threshold'}))
    motion = {'group':group,'axis':axis,'angle':float(np.deg2rad(angle))}
    root['children'].append(mesh(base_name, skin, origin, {'earlMotion':motion,'service_role':'leaf',
        'surface':surface,'opening_m':list(bounds)}))
    return opening


def install_service_openings(model):
    """Return cutter footprints after registering closed-position movable meshes."""
    doc = model.doc
    glass = window_glass(doc)
    backing = add_material(model,'Workshop_bus_Service_inner_panel',[.115,.131,.138,1],.78,.26)
    rubber = add_material(model,'Workshop_bus_Service_weatherseal',[.022,.025,.026,1],.85)
    hardware = add_material(model,'Workshop_bus_Service_hardware',[.077,.083,.088,1],.54,.42)

    # Side emergency door locations are asymmetric. Register to Earl's driver
    # shop broadside and the curb-side panels in auction 08, respectively.
    from earl_exterior import Skin, fit_rear
    end = next(n for n in doc['nodes'] if n['name']=='Bus__Rear fascia')
    rectify = fit_rear(Skin(model,[end],'Rear'))
    # Average matching left/right edges after projective rectification of photo 09.
    # This removes the old camera roll from the hatch and its horizontal hinge.
    outer = np.array([rectify(p) for p in ([445,354],[728,343],[728,452],[444,462])])
    width = np.mean(outer[[1,2],0])-np.mean(outer[[0,3],0])
    bounds = [-width/2,width/2,float(outer[2:,1].mean()),float(outer[:2,1].mean())]
    specs = [
        ('driver','exits','Driver emergency exit',[-.153,.531,.947,2.636],0.,0.,[-.083,.467,1.951,2.602]),
        ('curb','exits','Curb emergency exit',[2.456,3.146,.944,2.635],0.,0.,[2.538,3.086,1.952,2.596]),
        ('rear','exits','Rear emergency window',bounds,.090,0.,inset(bounds,.013)),
    ]
    # The hatch flanges extend from the photographed skirt edge up to the
    # hinge just above the storage opening. Start from the installed clear
    # openings on both sides and leave the shared center jamb fixed.
    bay = doc['scenes'][doc.get('scene',0)]['extras']['storage_bay']
    for side in ('driver','curb'):
        for name,(a,b) in zip(('forward','aft'),bay['openings_x_m']):
            specs.append((side,'bays',side.title()+' luggage hatch '+name,
                          [a-.012,b+.012,.391,bay['door_head_m']],0.,0.,None))
    return [install_leaf(model,s,glass,backing,rubber,hardware) for s in specs]
