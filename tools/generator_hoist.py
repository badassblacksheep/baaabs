"""Event-only generator cradle and its modeled load points, in glTF metres."""
import json
import math

import numpy as np

from body_workshop import world_meshes
from field10_assembly import new_mesh
from survey_deck import mesh_bounds, set_matrix
from survey_fit import ROOT

STUDY = ROOT / 'site/structural/generator-hoist'
DESIGN = json.loads((STUDY/'design.json').read_text())


def install_generator_hoist(model):
    doc = model.doc
    scene = doc['scenes'][doc.get('scene', 0)]
    seen = list(world_meshes(model))
    former = [n for n, _ in seen if n.get('extras', {}).get('component') == 'gen_mount']
    if not former:
        raise ValueError('Expected the inherited generator platform and receiver arms')
    for node in former:
        node.pop('mesh')
        node.pop('extras')
    donors = [(n, w) for n, w in seen if n.get('extras', {}).get('floor_role') == 'Continuous side bearer']
    bearers = sorted([mesh_bounds(model, n, w) for n,w in donors], key=lambda bounds: bounds[0,2])
    near, far = [float(bounds.mean(0)[2]) for bounds in bearers]
    gen, world = next((n,w) for n,w in seen if n['name'] == DESIGN['referenceNode'])
    lo, hi = mesh_bounds(model,gen,world)
    cg = (lo+hi)/2
    xs = [lo[0]-DESIGN['endSpacingBeyondHousingM'], hi[0]+DESIGN['endSpacingBeyondHousingM']]
    outer, inner = lo[2]-DESIGN['sideSpacingBeyondHousingM'], hi[2]+DESIGN['sideSpacingBeyondHousingM']
    sizes = {name: np.array(dims)/1000 for name,dims in DESIGN['sectionsMM'].items()}
    ch, cw, _ = sizes['crosshead']
    th, tw, _ = sizes['tray']
    pad = DESIGN['bearerSeatPlateM']
    top = bearers[0][0,1]-pad-ch/2
    cross_y = lo[1]-th/2   # Crossrails touch the bottom of the generator housing.
    tray_y = cross_y-th    # Crossrails sit on the two continuous side rails.
    children, members = [], []
    mats = {}
    for name, color in [('steel',[.23,.32,.36]),('tray',[.32,.40,.41]),('hardware',[.77,.38,.076]),('chain',[.42,.44,.44])]:
        mats[name] = len(doc['materials'])
        doc['materials'].append({'name':'Workshop_equipment_Generator_'+name, 'pbrMetallicRoughness':{
            'baseColorFactor':[*color,1],'metallicFactor':.62,'roughnessFactor':.46}})
    boxprim, = doc['meshes'][donors[0][0]['mesh']]['primitives']
    boxes = {}
    for role, mat in mats.items():
        boxes[role] = len(doc['meshes'])
        doc['meshes'].append({'name':'Generator frame '+role, 'primitives':[dict(boxprim,material=mat)]})
    # Cylinders are aligned with local X, matching the local long axis of the tubes.
    ring = np.column_stack((np.cos(np.arange(12)*math.tau/12),np.sin(np.arange(12)*math.tau/12)))*.5
    vs = [[x,*v] for x in (-.5,.5) for v in ring]
    faces = []
    for i in range(12):
        j=(i+1)%12
        faces.extend([(i,j,i+12),(j,j+12,i+12)])
    faces.extend([(0,i+1,i) for i in range(1,11)]+[(12,i+12,i+13) for i in range(1,11)])
    round_mesh = {name:new_mesh(model,'Generator '+name+' cylinder',vs,faces,mats[name])
                  for name in ('chain','hardware')}

    def part(label, a, b, height, width, role, finish, section=None, round_bar=False):
        a,b = np.asarray(a),np.asarray(b)
        axis = b-a
        length = np.linalg.norm(axis)
        u = axis/length
        up = np.array([0.,1.,0.]) if abs(u[1])<.95 else np.array([1.,0.,0.])
        v = up - (u@up)*u
        v /= np.linalg.norm(v)
        transform = np.eye(4)
        transform[:3,:3] = np.column_stack((axis, v*height, np.cross(u,v)*width))
        transform[:3,3] = (a+b)/2
        node = dict(name='Generator hoist | '+label, mesh=(round_mesh if round_bar else boxes)[finish],
                    extras=dict(component='gen_mount',road_retained=False,hoist_role=role))
        set_matrix(node,transform)
        children.append(len(doc['nodes']))
        doc['nodes'].append(node)
        if section:
            h,w,t = sizes[section]
            area = h*w-(h-2*t)*(w-2*t)
            members.append({'role':role,'section':section,'mass_kg':float(length*area*DESIGN['assumedDensityKgM3']),
                            'center_m':transform[:3,3].tolist()})

    def tube(label,a,b,section,role):
        h,w,_ = sizes[section]
        part(label,a,b,h,w,role,'tray' if section=='tray' else 'steel',section)
    for end,x in zip(('forward','aft'),xs):
        tube(end+' through-beam',[x,top,far+.06],[x,top,outer-.04],'crosshead','crosshead')
        for label,z in [('curb',near),('opposite',far)]:
            seat_y = top + ch/2 + pad/2
            part(end+' '+label+' bearer seat',[x-.085,seat_y,z],[x+.085,seat_y,z],pad,.09,'seat','hardware')
            # Side cheeks register the through-beam at the fixed bearer.
            for side in (-1,1):
                cz = z+side*(np.ptp(bearers[0][:,2])/2+.004)
                part(f'{end} {label} cheek {side}',[x-.049,seat_y+.027,cz],[x+.049,seat_y+.027,cz],
                     .066,.008,'clamp','hardware')
            # Positive bearing in both directions. Sleeve, pin and bearer web are unrated.
            pin_y = seat_y+.032
            half_pin = np.ptp(bearers[0][:,2])/2+.016
            part(end+' '+label+' receiver pin',[x,pin_y,z-half_pin],[x,pin_y,z+half_pin],
                 .019,.019,'receiver_pin','hardware',round_bar=True)
        for side,z in [('inboard',inner),('outboard',outer)]:
            tube(end+' '+side+' drop',[x,top-ch/2,z],[x,tray_y,z],'hanger','drop')
            # Tray end pin shown through the indexed guide and lug; operating load rests on these four stations.
            part(end+' '+side+' lock lug',[x-.043,tray_y,z],[x+.043,tray_y,z],.102,.076,'lock_lug','hardware')
            part(end+' '+side+' locking pin',[x-.065,tray_y,z],[x+.065,tray_y,z],.030,.030,'park_pin','hardware',round_bar=True)
        tube(end+' end brace',[x,top-ch/2,inner],[x,tray_y+.11,outer],'brace','brace')
        tube(end+' tray end',[x,tray_y,inner],[x,tray_y,outer],'tray','tray_end')
        pick = cg[2]
        # A vertical hoist at each end picks the tray end, clear of the housing.
        # Put its chain beside the braced frame to avoid passing it through the diagonal.
        px = x + (-1 if end=='forward' else 1)*.072
        part(end+' top hanger lug',[x,top-.072,pick],[px,top-.072,pick],.060,.065,'hoist_lug','hardware')
        part(end+' chain block',[px,top-.093,pick],[px,top-.235,pick],.095,.106,'hoist_block','hardware')
        part(end+' load chain',[px,top-.235,pick],[px,tray_y+.08,pick],.014,.014,'lift_line','chain',round_bar=True)
        part(end+' tray pick lug',[x,tray_y+.04,pick],[px,tray_y+.04,pick],.085,.051,'lift_lug','hardware')
    for side,z in [('inboard',inner),('outboard',outer)]:
        tube(side+' tray rail',[xs[0],tray_y,z],[xs[1],tray_y,z],'tray','tray_rail')
    # Longitudinal sway bracing stays on the inboard side of the generator service face.
    tube('inboard sway diagonal',[xs[0],top-ch/2,inner],[xs[1],tray_y+.115,inner],'brace','brace')
    for end,x in [('forward',lo[0]+DESIGN['traySupportInsetM']),('aft',hi[0]-DESIGN['traySupportInsetM'])]:
        tube(end+' housing support',[x,cross_y,inner],[x,cross_y,outer],'tray','housing_support')
    scene['nodes'].append(len(doc['nodes']))
    doc['nodes'].append({'name':'Deck-hung generator hoist and locking cradle', 'children':children})
    scene['extras']['generator_hoist'] = dict(target_m=[cg[0],(top+tray_y)/2,cg[2]], source='structural/generator-hoist/',
        status='Unrated parked-event concept; assembly removed for road travel', generator_mass_kg=gen['extras']['reference_mass_kg'],
        housing_center_m=cg.tolist(), end_x_m=xs, hanger_z_m=[outer,inner], bearer_z_m=[near,far],
        beam_tip_z_m=[outer-.04,far+.06], members=members)
