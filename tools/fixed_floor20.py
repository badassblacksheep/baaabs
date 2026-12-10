"""Fit the fixed-floor members to the as-modeled Rev 19 bearing faces (inches)."""
import json
from collections import defaultdict

import numpy as np

from body_workshop import world_meshes
from earl_undercarriage import drilled_slab, extrusion
from field10 import INCH
from field10_assembly import new_mesh
from survey_deck import mesh_bounds
from survey_fit import ROOT


def install_fixed_floor(model, path):
    config = json.loads((ROOT/'site'/path).read_text())
    doc = model.doc
    scene = doc['scenes'][doc['scene']]
    origin = np.array([scene['extras']['survey_stations_world_x_m'][0], 0, 0])
    live = list(world_meshes(model))
    steel = {n['name']: (n, w) for n, w in live if 'floor_role' in n.get('extras', {})}
    nodes = doc['nodes']
    replaced = set()
    added = []

    def bounds(name):
        return (mesh_bounds(model, *steel[name])-origin)/INCH

    def add(label, faces, template, role, **tags):
        old, _ = steel[template]
        material = doc['meshes'][old['mesh']]['primitives'][0]['material']
        name = 'Rev 20 | '+label
        vertices, triangles = [], []
        for face in faces:
            offset = len(vertices)
            vertices.extend(face)
            triangles.extend((offset, offset+i, offset+i+1) for i in range(1,len(face)-1))
        mesh = new_mesh(model, name, np.asarray(vertices)*INCH+origin, triangles, material)
        added.append(len(nodes))
        nodes.append(dict(name=name, mesh=mesh, extras=dict(component='deckframe',
            floor_layer='fixed floor', floor_pose='fixed', road_retained=True, floor_role=role, **tags)))

    girder = [mesh_bounds(model,n,w) for n,w in live
              if n.get('extras',{}).get('floor_role')=='Continuous side bearer']
    left, right = sorted(
        [(b-origin)/INCH for b in girder], key=lambda b:b[:,2].mean())
    z0,z1 = left[1,2],right[0,2]

    first = 'Transverse floor joist 1 | fixed'
    front = 'Rev 19 | front upper transverse chord'
    top = bounds(first)[1,1]
    center = bounds(front)[:,0].mean()
    h = config['frontHeader']
    xa, xb = center-h['width']/2, center+h['width']/2
    bottom = top-h['depth']
    def rim(inset):
        return [[x,y,z0] for x,y in [(xa+inset,bottom+inset),(xb-inset,bottom+inset),
                                      (xb-inset,top-inset),(xa+inset,top-inset)]]
    add('combined front floor joist and end chord', drilled_slab(rim(0),rim(h['wall']),[0,0,z1-z0]),
        front,'upper end chord',end='front',floor20_family='header')
    replaced.update((first,front))

    angle = config['seamAngle']
    leg, t = angle['leg'], angle['thickness']
    for name in steel:
        if not name.startswith('Center seam block '):
            continue
        bay = int(name.split()[3])
        box = bounds(name)
        start = xb if bay==1 else box[0,0]
        end = box[1,0]
        # The flat top straddles the panel joint. The downward leg clears both sheet edges.
        z = box[:,2].mean()-leg/2
        profile = [[start,top-y,z+dz] for y,dz in
                   [(0,0),(0,leg),(t,leg),(t,t),(leg,t),(leg,0)]]
        add(f'center seam angle {bay}',extrusion(profile,[end-start,0,0]),
            name,'center seam angle',bay=bay,floor20_family='angles')
        replaced.add(name)

    # Reuse the six bay stations. Each upper and lower strap has its own lap tab on
    # the inner girder face. Terminate the two end bays clear of the transverse chords.
    bays = defaultdict(dict)
    for name,(_,world) in steel.items():
        if name.startswith('Plan diagonal '):
            _,_,index,side,*_ = name.split()
            endpoints = np.array([world[:3,3]-world[:3,0]/2,world[:3,3]+world[:3,0]/2])
            bays[int(index)][side] = (name,(endpoints-origin)/INCH)
    strap, tab = config['strap'],config['endTab']
    upper = bounds(first)[0,1]-strap['joistClearance']
    lower = upper-strap['thickness']-tab['thickness']-strap['tierClearance']
    last_x = bounds('Rev 19 | rear upper transverse chord')[0,0]
    # Put a shared brace node directly over the aft cabin header. In Rev 19
    # both diagonals of this bay passed through the two joist bearing blocks.
    aft_x = bounds('Rev 18 | aft cabin header')[:,0].mean()
    stations = {bay: pair['driver'][1][:,0].min() for bay,pair in bays.items()}
    last = max(bays)
    stations[last+1] = max(bays[last]['driver'][1][:,0])
    closest = min(sorted(bays)[1:], key=lambda bay:abs(stations[bay]-aft_x))
    stations[closest] = aft_x
    for bay,pair in sorted(bays.items()):
        for side,(name,ends) in pair.items():
            p,q = sorted(ends,key=lambda v:v[0])
            x0 = max(stations[bay],xb+tab['widthAlongGirder']/2)
            x1 = min(stations[bay+1],last_x-tab['widthAlongGirder']/2)
            start_z, stop_z = (z1,z0) if p[2]>q[2] else (z0,z1)
            slope = (x1-x0)/(stop_z-start_z)
            y = upper if side=='driver' else lower

            def strip(za,zb,along,high,thickness):
                def center_x(z):
                    return x0+(z-start_z)*slope
                profile = [[center_x(z)+shift,high,z] for z,shift in
                           [(za,-along/2),(zb,-along/2),(zb,along/2),(za,along/2)]]
                return extrusion(profile,[0,-thickness,0])

            width_x = strap['width']*np.hypot(1,slope)
            add(f'bay {bay} {side} tension strap',strip(start_z,stop_z,width_x,y,strap['thickness']),
                name,'plan tension strap',bay=bay,hand=side,floor20_family='straps')
            for end,z,other in [('front',start_z,stop_z),('rear',stop_z,start_z)]:
                inner = z+np.sign(other-z)*tab['lengthAcrossBus']
                add(f'bay {bay} {side} {end} strap tab',
                    strip(z,inner,tab['widthAlongGirder'],y-strap['thickness'],tab['thickness']),
                    first,'strap lap tab',bay=bay,hand=side,end=end,floor20_family='tabs')
            replaced.add(name)
    for node in nodes:
        if 'children' in node:
            node['children'] = [i for i in node['children'] if nodes[i]['name'] not in replaced]
    scene['nodes'].append(len(nodes))
    nodes.append(dict(name='Rev 20 | fixed dancefloor framing',children=added))
    scene['extras']['fixed_floor_design'] = path
    doc['asset']['extras'].update(floor_design_revision=str(config['revision']),structural_geometry=path)
