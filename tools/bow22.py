"""Fit individual saddle concepts beneath the Rev 21 side trusses.

World axes in metres, +X aft, +Y up, +Z driver. No holes or load rating.
"""
import json
from collections import Counter

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH
from field10_assembly import new_mesh
from seam_truss import roof_height
from survey_deck import mesh_bounds
from survey_fit import ROOT


def saddle_faces(cfg, roof, station, sign, top):
    """Preserve workshop triangle blocks: curved shoe 60, web 12, seat 12."""
    x = station['x']
    triangles = []

    def prism(length_mm, ring):
        dx = length_mm / 2000
        def pt(offset, i):
            z, y = ring[i]
            return x + offset, y, sign*z
        for i in range(4):
            j = (i+1) % 4
            triangles.extend([(pt(-dx,i), pt(dx,i), pt(dx,j)),
                              (pt(-dx,i), pt(dx,j), pt(-dx,j))])
            if i and j:
                triangles.extend([(pt(-dx,0), pt(-dx,i), pt(-dx,j)),
                                  (pt(dx,0), pt(dx,j), pt(dx,i))])

    # Sample the visible donor, never infer a bow location from a roof seam.
    # The nose rises across the footprint. The rear rolls away at the end cap.
    relief = cfg['frontReliefMm' if station['id']=='F' else 'displayReliefMm']/1000
    aft = station['id']=='A'
    shoe = cfg['rearShoeLengthMm' if aft else 'shoeLengthMm']
    web = cfg['rearWebLengthMm' if aft else 'webLengthMm']
    if not 0 < web <= min(shoe, cfg['seatLengthMm']):
        raise ValueError('Web must fit within both shoe and seat')
    zs = np.asarray(cfg['profileZmm'])/1000
    inner = np.array([(z,roof_height(roof,x,sign*z)+relief) for z in zs])
    outer = inner + np.asarray(cfg['outerOffsetZYmm'])/1000
    for i in range(1,len(zs)):
        prism(shoe, [inner[i-1],inner[i],outer[i],outer[i-1]])
    underside = top-cfg['seatThicknessMm']/1000
    a,b = np.array(cfg['seatZmm'])/1000
    if not (a <= outer[1,0] < outer[2,0] <= b and underside > max(outer[1:3,1])):
        raise ValueError('No room for the web below the chord seat')
    prism(web,[outer[1],outer[2],(outer[2,0],underside),(outer[1,0],underside)])
    prism(cfg['seatLengthMm'],[(a,underside),(b,underside),(b,top),(a,top)])
    faces = np.array(triangles)
    return faces if sign>0 else faces[:,[1,0,2]]


def install_bow_footers(model, path):
    cfg = json.loads((ROOT/'site'/path).read_text())
    doc = model.doc
    scene = doc['scenes'][doc['scene']]
    info, nodes = scene['extras'], doc['nodes']
    rails = info['shoulder_rails']
    live = {n['name']:(n,w) for n,w in world_meshes(model)}
    roof = np.vstack([tri for _,tri in surfaces(model,*live['Bus__Rolled roof'])])
    old = {'shoulder shoe':2,'shoulder web':2,'shoulder cap':2,'rivet symbols':18}
    remove = {i:n['extras']['floor_role'] for i,n in enumerate(nodes)
              if n.get('extras',{}).get('floor_role') in old and 'mesh' in n}
    if Counter(remove.values()) != old or cfg['regularBows'] != 13:
        raise ValueError('Expected the Rev 21 frame and 13 regular bows')
    template = nodes[next(i for i,role in remove.items() if role=='shoulder shoe')]
    material = doc['meshes'][template['mesh']]['primitives'][0]['material']
    # Leave animation and panel-register indices stable.
    for obj in [scene,*nodes]:
        key = 'nodes' if obj is scene else 'children'
        if key in obj:
            obj[key] = [i for i in obj[key] if i not in remove]
        if obj.get('name') == 'Rev 21 | Mild steel shoulder rail study':
            obj['name'] = 'Rev 21 | Retained perimeter truss'
    for i in remove:
        nodes[i] = {'name':f'Unused support index {i}'}

    origin = info['survey_stations_world_x_m'][0]
    labels = ['F',*[f'B{i:02}' for i in range(1,cfg['regularBows']+1)],'A']
    stations = [dict(id=label,x=origin+(cfg['firstOffsetIn']+i*cfg['displayPitchIn'])*INCH,
                     end=label in ('F','A'),measured=False) for i,label in enumerate(labels)]
    children = []
    sides = [('Driver',1),('Passenger',-1)]
    chords = {side:mesh_bounds(model,*live[f'Rev 16 | {side} straight pink lower chord'])
              for side,_ in sides}
    for station in stations:
        for side,sign in sides:
            name = f"Rev 22 | {station['id']} {side} saddle"
            faces = saddle_faces(cfg,roof,station,sign,chords[side][0,1])
            mesh = new_mesh(model,name,faces.reshape(-1,3),np.arange(faces.size//3).reshape(-1,3),material)
            children.append(len(nodes))
            nodes.append(dict(name=name,mesh=mesh,extras=dict(component='deckframe',
                floor_role='end saddle' if station['end'] else 'regular saddle',
                floor_pose='fixed',floor_layer='bow footers',road_retained=True,
                side=side,bow=station['id'],measured=False,material_basis=cfg['material'])))
    scene['nodes'].append(len(nodes))
    nodes.append(dict(name='Rev 22 | Paired bow saddles',children=children))
    path = str(path)
    summary = 'Thirty individual saddle concepts under the side trusses at fifteen provisional bow stations.'
    info.pop('shoulder_rails')
    info['Deck concept'] = summary
    info['Attachment study'] = cfg['status']
    info['seam_truss']['design'] = path
    ends = [stations[0]['x'],stations[-1]['x']]
    targets = []
    for i,end in enumerate(('front','rear')):
        tie = mesh_bounds(model,*live[f'Rev 21 | {end} full tie'])[:,0].mean()
        targets.append([(tie+ends[i])/2,*rails[end+'_target_m'][1:]])
    info['bow_footers'] = dict(design=path,status=cfg['status'],material=cfg['material'],
        ends_m=ends,axis_in=rails['axis_in'],stations=stations,station_basis=cfg['basis'],
        front_target_m=targets[0],rear_target_m=targets[1],detail_target_m=[stations[7]['x'],2.91,1.14])
    doc['asset']['extras'].update(model_revision=str(cfg['revision']),structural_geometry=path,
        structural_iteration=str(cfg['revision']),rear_roof_frame_status=cfg['status'],
        rear_roof_frame_method=summary,structural_variant='individual bow saddle study',
        structural_note=cfg['status'],roof_revision_note=summary)
