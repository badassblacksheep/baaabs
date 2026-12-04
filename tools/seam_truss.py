"""Fit two longitudinal Warren trusses to Earl's surveyed exterior seam planes.

Work in glTF world metres (aft, up, driver). The end portals and continuous
upper chords already belong to the folding-floor assembly.
"""
import json

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH, seams
from field10_assembly import new_mesh
from survey_deck import mesh_bounds, set_matrix
from survey_fit import ROOT


def roof_height(triangles, x, z):
    """Vertical ray intersection with the rolled roof, including its shaped ends."""
    a, b, c = triangles.transpose(1, 0, 2)
    u, v = b-a, c-a
    det = u[:, 0]*v[:, 2] - u[:, 2]*v[:, 0]
    ok = abs(det) > 1e-12
    dx, dz = x-a[:, 0], z-a[:, 2]
    s = np.divide(dx*v[:, 2]-dz*v[:, 0], det, where=ok, out=np.zeros_like(det))
    t = np.divide(dz*u[:, 0]-dx*u[:, 2], det, where=ok, out=np.zeros_like(det))
    hit = ok & (s >= -1e-7) & (t >= -1e-7) & (s+t <= 1+1e-7)
    if not hit.any():
        raise ValueError('Saddle footprint extends beyond the modeled roof')
    return (a[:, 1]+s*u[:, 1]+t*v[:, 1])[hit].max()


def rolled_surface(roof, x, across, thickness):
    """Upper face of a local circular roll through the two edges and middle."""
    mid = (across[0]+across[-1])/2
    z = np.array([across[0], mid, across[-1]])
    h = np.array([roof_height(roof, x, p) for p in z])
    pts = np.column_stack((z-mid, h-h[1]))
    edges = pts[[0, 2]]
    center = np.linalg.solve(2*edges, (edges**2).sum(axis=1))
    radius2 = center@center
    return h[1]+thickness+center[1]+np.sqrt(radius2-(across-mid-center[0])**2)


def plate_mesh(model, name, rows, across, bottom, top, material):
    """Closed rectangular-in-plan solid with separate curved upper/lower skins."""
    vertices = [[x, levels[i, j], z] for levels in (bottom, top)
                for i, x in enumerate(rows) for j, z in enumerate(across)]
    nx, nz = len(rows), len(across)
    offset = nx*nz
    faces = []
    def quad(a, b, c, d):
        faces.extend([(a,b,c), (a,c,d)])
    for i in range(nx-1):
        for j in range(nz-1):
            a = i*nz+j
            quad(a, a+nz, a+nz+1, a+1)
            a += offset
            quad(a, a+1, a+nz+1, a+nz)
    rim = [*range(nz), *(i*nz+nz-1 for i in range(1,nx)),
           *range(offset-2,offset-nz-1,-1), *(i*nz for i in range(nx-2,0,-1))]
    for a, b in zip(rim, rim[1:]+rim[:1]):
        quad(a, b, b+offset, a+offset)
    return new_mesh(model, name, vertices, faces, material)


def member_transform(a, b, size):
    a, b = np.asarray(a), np.asarray(b)
    along = b-a
    width = np.cross(along,[0,1,0])
    width /= np.linalg.norm(width)
    depth = np.cross(along/np.linalg.norm(along),width)
    matrix = np.eye(4)
    matrix[:3,:3] = np.column_stack((along,width*size,depth*size))
    matrix[:3,3] = (a+b)/2
    return matrix


def obstructed(matrix, triangles, bounds):
    """Separating-axis test between a candidate tube envelope and existing triangles."""
    center, axes = matrix[:3,3], matrix[:3,:3]
    radii = abs(axes).sum(axis=1)/2
    lo,hi = bounds
    mask = np.all((lo<=center+radii)&(hi>=center-radii),axis=1)
    tri = (triangles[mask]-center) @ np.linalg.inv(axes).T
    tri = tri[np.all((tri.min(1)<=.5)&(tri.max(1)>=-.5),axis=1)]
    if not len(tri):
        return False
    edges = np.roll(tri,-1,axis=1)-tri
    axes = [np.cross(edges[:,0],edges[:,1])]
    for side in np.eye(3):
        axes.extend(np.cross(edges,side).transpose(1,0,2))
    remaining = np.ones(len(tri),dtype=bool)
    for axis in axes:
        radius = np.abs(axis).sum(1)/2
        proj = np.einsum('tvc,tc->tv',tri,axis)
        keep = (proj.min(1)<=radius)&(proj.max(1)>=-radius)
        # Each surviving triangle must overlap on *all* axes tested so far.
        remaining &= keep
        if not remaining.any():
            return False
    return True


def install_seam_trusses(model, config_path):
    cfg = json.loads((ROOT/'site'/config_path).read_text())
    doc = model.doc
    scene = doc['scenes'][doc['scene']]
    info = scene['extras']
    live = list(world_meshes(model))
    roof_node, world = next((n,w) for n,w in live if n['name']=='Bus__Rolled roof')
    roof = np.concatenate([tri for _, tri in surfaces(model,roof_node,world)])
    size = cfg['tubeEnvelopeIn']*INCH
    thick = cfg['plateThicknessIn']*INCH
    retain = {}
    for n,w in live:
        role = n.get('extras',{}).get('floor_role')
        if role:
            retain.setdefault(role,[]).append((n,w))
    beams = sorted(retain['Continuous side bearer'], key=lambda pair: pair[1][2,3])
    joists = sorted(w[0,3] for role,items in retain.items() if role.startswith('Transverse floor joist ')
                    for n,w in items)
    stations = info['roof_front_world_x_m']+np.array(seams())*INCH
    portals = [info['portal_x_world_m'][end] for end in ('front','rear')]
    # The existing joists, wing receivers (both poses), end portals, X bracing
    # and equipment pickups constrain where diagonals can meet the upper chord.
    obstacles = []
    for n,w in live:
        meta = n.get('extras',{})
        if meta.get('floor_role')=='Continuous side bearer':
            continue
        if meta.get('floor_pose') or meta.get('hoist_role') or meta.get('rack_role'):
            obstacles.extend(tri for _,tri in surfaces(model,n,w))
    triangles = np.vstack(obstacles)
    bounds = triangles.min(1),triangles.max(1)

    colors = {}
    for key,hexcode in cfg['palette'].items():
        srgb = np.array([int(hexcode[i:i+2],16)/255 for i in (1,3,5)])
        colors[key] = np.where(srgb<=.04045,srgb/12.92,((srgb+.055)/1.055)**2.4).tolist()
    materials, boxes = {}, {}
    cube, = doc['meshes'][beams[0][0]['mesh']]['primitives']
    def paint(component, color, pose='fixed'):
        key = component,color,pose
        if key not in materials:
            mat = dict(name=f'Workshop_{component}_SeamTruss_{pose}_{color}',
                       extras={'floor_pose':pose,'deck_color':color},
                       pbrMetallicRoughness={'baseColorFactor':[*colors[color],int(pose!='folded')],
                                             'metallicFactor':.28,'roughnessFactor':.48})
            if pose=='folded':
                mat.update(alphaMode='MASK',alphaCutoff=.5)
            materials[key] = len(doc['materials'])
            doc['materials'].append(mat)
        return materials[key]

    def box_mesh(mat):
        if mat not in boxes:
            boxes[mat] = len(doc['meshes'])
            doc['meshes'].append({'name':doc['materials'][mat]['name'],'primitives':[dict(cube,material=mat)]})
        return boxes[mat]

    for items in retain.values():
        for n,w in items:
            meta = n['extras']
            if meta['component'] in ('deck','rails'):
                continue
            role = meta['floor_role']
            color = ('hot pink' if role=='Continuous side bearer' or role=='leaf-frame' else
                     'electric lime' if role.startswith('Plan diagonal ') else 'electric teal')
            mat = paint(meta['component'], color, meta['floor_pose'])
            n['mesh'] = box_mesh(mat)

    children, bases = [], []
    def add_mesh(name, mesh, role, side, seam=None, matrix=None):
        meta = dict(floor_role=role, floor_layer='seam truss', floor_pose='fixed',
                    component='deckframe', road_retained=True, side=side)
        if seam:
            meta['seam'] = seam
        node = dict(name=name, mesh=mesh, extras=meta)
        if matrix is not None:
            set_matrix(node,matrix)
        children.append(len(doc['nodes']))
        doc['nodes'].append(node)

    def tube(a,b,name,role,side,color):
        matrix = member_transform(a,b,size)
        add_mesh(name,box_mesh(paint('deckframe',color)),role,side,matrix=matrix)

    sides = {}
    for beam,world in beams:
        upper = mesh_bounds(model,beam,world)
        edge = upper[:,2].mean()
        side = 'Driver' if edge>0 else 'Passenger'
        foot = np.sign(edge)*cfg['footCenterFromCenterlineIn']*INCH
        half_w = cfg['footWidthAcrossIn']*INCH/2
        half_l = cfg['footLengthAlongIn']*INCH/2
        lows = []
        groove = cfg['seamRelief']
        flat = groove['flatWidthIn']*INCH/2
        margin = flat+groove['shoulderWidthIn']*INCH
        for idx,x in enumerate(stations,1):
            seam = f'R{idx}'
            name = f'{side} {seam}'
            # Include transverse facet breaks so the bearing face touches
            # Earl between samples as well as at the footprint corners.
            local = roof[(roof[:,:,0].min(1)<x+half_l)&(roof[:,:,0].max(1)>x-half_l)]
            breaks = local[:,:,2].ravel()
            across = np.unique(np.r_[np.linspace(foot-half_w,foot+half_w,13),
                                     breaks[(breaks>foot-half_w)&(breaks<foot+half_w)]])
            rows = x+np.array([-half_l,-margin,-flat,0,flat,margin,half_l])
            bottom = np.array([[roof_height(local,r,z) for z in across] for r in rows])
            bottom += np.array([0,0,1,1,1,0,0])[:,None]*groove['riseIn']*INCH
            top = np.array([rolled_surface(local,r,across,thick) for r in rows])
            mat = paint('deckframe','electric teal')
            mesh = plate_mesh(model,name+' saddle',rows,across,bottom,top,mat)
            add_mesh(name+' curved foot',mesh,'curved foot',side,seam)
            height = np.interp(foot,across,top[len(rows)//2])+cfg['lowerNodeAboveFootIn']*INCH
            low = np.array([x,height,foot])
            lows.append(low)
            bases.append([x,roof_height(local,x,foot),foot])
            # Flat seat on the rolled shoe picks up the lower chord at its node.
            rs = x+np.array([-.5,.5])*size
            zs = foot+np.array([-.5,0,.5])*size
            seat = np.array([np.interp(zs,across,rolled_surface(local,r,across,thick)) for r in rs])
            mesh = plate_mesh(model,name+' seat',rs,zs,seat,np.full_like(seat,height-size/2),mat)
            add_mesh(name+' bearing seat',mesh,'bearing seat',side,seam)
        sides[side] = (lows, edge, upper[0,1])

    tops = []
    for j in range(len(stations)+1):
        # At R8 the rear portal is within two inches. Allow the last web to
        # rake forwards to a clear pickup on the same continuous upper chord.
        left = stations[j-1] if j else portals[0]
        right = stations[j] if j<len(stations) else portals[1]
        target = (left+right)/2
        if j==len(stations):
            left = (stations[-2]+stations[-1])/2
        # Prefer a joist node close to mid-bay, then search the bay symmetrically.
        near_joists = sorted((x for x in joists if left < x < right and abs(x-target)<size*3),
                             key=lambda x:abs(x-target))
        trial = sorted(np.linspace(left,right,65)[1:-1],key=lambda x:abs(x-target))
        feet = [i for i in (j-1,j) if 0<=i<len(stations)]
        for x in [*near_joists,*trial]:
            if all(not obstructed(member_transform(lows[i],[x,height,edge],size),triangles,bounds)
                   for lows,edge,height in sides.values() for i in feet):
                tops.append(float(x))
                break
        else:
            raise ValueError(f'No clear upper chord pickup for bay {j}')

    for side,(lows,edge,height) in sides.items():
        for i,low in enumerate(lows):
            if i:
                tube(lows[i-1],low,f'{side} R{i}–R{i+1} lower chord','lower chord',side,'hot pink')
            for j,x in enumerate(tops[i:i+2]):
                tube(low,[x,height,edge],f'{side} R{i+1} '+('aft' if j else 'forward')+' web',
                     'diagonal web',side,'electric lime')
    scene['nodes'].append(len(doc['nodes']))
    doc['nodes'].append(dict(name='R1–R8 | longitudinal side trusses',children=children))
    info['seam_truss'] = dict(design=config_path,target_m=[float(stations.mean()),float((height+np.mean([p[1] for p in bases]))/2),0],
                              upper_nodes_world_x_m=tops)
    info['Deck concept'] = 'Two longitudinal trusses on eight paired seam saddles and two end portals.'
    doc['asset']['extras'].update(structural_geometry=config_path,concept_shoring_revision='R1–R8',
                                  concept_shore_positions_m=[[x,-z,y] for x,y,z in bases])
