"""Rev 14 front portal. glTF world metres, X aft, Y up, Z driver-side."""
import json

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH
from field10_assembly import new_mesh
from seam_truss import obstructed
from survey_deck import mesh_bounds, set_matrix
from survey_fit import ROOT


def old_front(node):
    name = node['name']
    return (node.get('extras', {}).get('floor_role') == 'portal' and not name.startswith('Rear study')
            or name.startswith(('Front post shoe', 'Transverse sill seat')))


def install_front_portal(model, path):
    cfg = json.loads((ROOT/'site'/path).read_text())
    doc = model.doc
    scene = doc['scenes'][doc['scene']]
    live = list(world_meshes(model))
    by_name = {n['name']: (n, w) for n, w in live}
    def bounds(name):
        return mesh_bounds(model, *by_name[name])

    jamb = bounds('Bus__Entrance fixed jamb and stops')[1, 0]
    arch = min(bounds('Bus__Front wheelhouse '+i)[0, 0] for i in ('1', '-1'))
    middle = (jamb+arch)/2
    skin = bounds('Bus__Curb lower skin 02')
    ribs = bounds('Bus__Curb formed rub rails')
    post = bounds('Front corner post | fixed')
    post_size = np.ptp(post, axis=0)[0]
    outside_body = max(abs(ribs[:, 2]))
    leg = outside_body + cfg['bodyStandOffIn']*INCH + post_size/2
    beams = [mesh_bounds(model,n,w) for n,w in live if n.get('extras',{}).get('floor_role')=='Continuous side bearer']
    edge = max(b[:,2].mean() for b in beams)
    top = beams[0][0,1]
    nose = bounds('Transverse floor joist 1 | fixed')[:,0].mean()
    rail = bounds('Bus__Front chassis section driver')
    lower = bounds('Front portal crossmember | fixed')[:,1].mean()
    head_size = np.ptp(bounds('Front portal crossmember | fixed'),axis=0)[1]
    web = np.ptp(bounds('Side knee brace | fixed'),axis=0)[2]
    sill_w, sill_h = np.array(cfg['sillEnvelopeIn'])*INCH
    sill_top = skin[0,1]-cfg['sillAccessGapIn']*INCH
    hanger_w, hanger_t = np.array(cfg['hangerEnvelopeIn'])*INCH
    gap = cfg['railSideGapIn']*INCH
    cap_h = np.ptp(bounds('Transverse sill seat | assumed rail interface'),axis=0)[1]
    # Keep the upper header clear of the existing Warren web faces. Centre the
    # post in the remaining door/wheelhouse interval, then minimise the shift.
    webs = np.concatenate([t for n,w in live if n.get('extras',{}).get('floor_role')=='diagonal web'
                           for _,t in surfaces(model,n,w)])
    limits = webs.min(1),webs.max(1)
    candidates = sorted(np.linspace(jamb+post_size/2,arch-post_size/2,121), key=lambda t: abs(t-middle))
    for x in candidates:
        envelope = np.diag([head_size,head_size,2*leg+post_size,1.])
        envelope[:3,3] = [x,top-head_size/2,0.]
        if not obstructed(envelope,webs,limits):
            break
    else:
        raise ValueError('No clear portal header between the entrance and wheelhouse')
    # Coordinates come from the assembled mesh, including the photo-fitted door.
    # Drop the old portal AND its fittings from scene traversal without altering donor nodes.
    retired = {i for i,n in enumerate(doc['nodes']) if old_front(n)}
    if len(retired)!=15:
        raise ValueError(f'Unexpected front portal inventory: {len(retired)}')
    for parent in [scene,*doc['nodes']]:
        key = 'nodes' if parent is scene else 'children'
        if key in parent:
            parent[key] = [i for i in parent[key] if i not in retired]
    finishes = {}
    for n,w in live:
        role = n.get('extras',{}).get('floor_role')
        if role in ('diagonal web','lower chord','portal'):
            finishes[role] = n['mesh']
    children = []
    def member(label, a, b, width, depth, role, finish):
        delta = np.array(b)-a
        axis = delta/np.linalg.norm(delta)
        # Width is normal to the member in plan. Vertical posts have their
        # first transverse axis along Earl's longitudinal datum.
        across = np.cross([0,1,0],axis)
        across = across/np.linalg.norm(across) if np.linalg.norm(across)>1e-9 else np.array([1,0,0])
        mat = np.eye(4)
        mat[:3,:3] = np.column_stack((delta, across*width, np.cross(axis,across)*depth))
        mat[:3,3] = (np.array(a)+b)/2
        n = dict(name='Front 14 | '+label,mesh=finishes[finish],
                 extras=dict(floor_layer='front portal',floor_pose='fixed',component='deckframe',
                             floor_role=role,road_retained=True,front_fit_study=True))
        if role in ('nose strut','backstay'):
            # Horizontal upper bevel gives the brace an actual bearing face at
            # the underside of the side girder, below the occupied plan-brace zone.
            corners = []
            for endpoint in (np.array(a),np.array(b)):
                for u,v in [(-1,-1),(-1,1),(1,1),(1,-1)]:
                    transverse = (u*mat[:3,1]+v*mat[:3,2])/2
                    offset = transverse - axis*transverse[1]/axis[1]
                    corners.append(endpoint+offset)
            faces = [(0,1,2,3),(4,7,6,5),(0,4,5,1),(1,5,6,2),(2,6,7,3),(3,7,4,0)]
            if role=='nose strut':
                # A horizontal bevel alone leaves a toe projecting beyond the front
                # of the deck. Cut the finished envelope on its front plane.
                clipped, cut = [], []
                for face in faces:
                    ring = []
                    for i,j in zip(face,(*face[1:],face[0])):
                        start,end = corners[i],corners[j]
                        if start[0]>=nose:
                            ring.append(i)
                        if (start[0]<nose)!=(end[0]<nose):
                            pt=start+(end-start)*(nose-start[0])/(end[0]-start[0])
                            ring.append(len(corners))
                            cut.append(len(corners))
                            corners.append(pt)
                    if len(ring)>=3:
                        clipped.append(ring)
                # The clip creates a vertical end face facing the front bumper.
                points, unique = np.unique(np.round(np.array(corners)[cut],9),axis=0,return_index=True)
                mid = points.mean(axis=0)
                order = np.argsort(np.arctan2(points[:,2]-mid[2],points[:,1]-mid[1]))[::-1]
                clipped.append([cut[unique[k]] for k in order])
                faces=clipped
            triangles = [(face[0],face[j],face[j+1]) for face in faces for j in range(1,len(face)-1)]
            color = doc['meshes'][n['mesh']]['primitives'][0]['material']
            n['mesh'] = new_mesh(model,n['name'],corners,triangles,color)
        else:
            set_matrix(n,mat)
        children.append(len(doc['nodes']))
        doc['nodes'].append(n)

    def cross(label,height,z0,z1,width,depth,role):
        member(label,[x,height,z0],[x,height,z1],width,depth,role,'portal')

    cross('underbody trial sill',sill_top-sill_h/2,-leg-post_size/2,leg+post_size/2,
          sill_w,sill_h,'trial sill')
    cross('lower portal tie',lower,-leg,leg,head_size,head_size,'lower tie')
    cross('transverse deck header',top-head_size/2,-leg-post_size/2,leg+post_size/2,
          head_size,head_size,'deck header')
    joists = sorted(w[0,3] for n,w in live if n.get('extras',{}).get('floor_role','').startswith('Transverse floor joist '))
    back = next(station for station in joists if station>x+post_size)
    for side,s in [('driver',1),('passenger',-1)]:
        outer = leg*s
        member(side+' HSS post',[x,sill_top,outer],[x,top-head_size,outer],post_size,post_size,'post','portal')
        # Longitudinal faces share the header, lower tie and permanent side bearer.
        # Both diagonals can reverse force. The projection at the nose is entirely above the cab.
        for label,station in [('nose strut',nose),('backstay',back)]:
            member(side+' '+label,[x,lower,outer],[station,top,s*edge],web,web,label,'diagonal web')
        member(side+' portal diagonal',[x,lower,outer],[x,top-head_size/2,0],
               web,web,'cross brace','diagonal web')
        # Candidate removable rail yoke. Legs hang from a cap bearing on the rail.
        # Clamp hardware, hole pattern and positive shear restraint await OEM review.
        inner,outer_flange = rail[:,2]
        inner -= gap+hanger_t/2
        outer_flange += gap+hanger_t/2
        cross(side+' trial cap',rail[1,1]+cap_h/2,s*(inner-hanger_t/2),s*(outer_flange+hanger_t/2),
              hanger_w,cap_h,'trial rail cap')
        for name,z in [('inboard',inner),('outboard',outer_flange)]:
            member(side+' '+name+' hanger',[x,sill_top,s*z],[x,rail[1,1],s*z],
                   hanger_w,hanger_t,'trial hanger','portal')
    scene['nodes'].append(len(doc['nodes']))
    doc['nodes'].append(dict(name='Rev 14 | setback portal and forward overhang',children=children))
    info = scene['extras']
    info['portal_x_world_m']['front']=float(x)
    info['front_portal'] = dict(design=path,target_m=[float((x+nose)/2),float((lower+sill_top)/2),0],
                                backstay_world_x_m=float(back), status=cfg['status'])
    info['Deck concept']='Rev 14 · Setback chassis portal and braced front overhang with R1–R8 saddles.'
    doc['asset']['extras'].update(structural_iteration='14',structural_geometry=path,
                                  rear_roof_frame_method='Rear portal retained; front portal set behind entrance')
