"""Install the Rev15 corner assemblies on a fitted Rev14 scene. Axes: aft, up, driver."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from body_workshop import surfaces, world_meshes
from dj_panel_layout import triangulate
from field10 import INCH
from field10_assembly import new_mesh
from survey_deck import mesh_bounds
from survey_fit import ROOT


def _prism(base, height):
    """Closed solid, with the notch of a concave L preserved at both ends."""
    base = np.asarray(base, dtype=float)
    if np.cross(base, np.roll(base, -1, axis=0)).sum(axis=0)[1] < 0:
        base = base[::-1]
    n = len(base)
    cap = triangulate(base)
    faces = [*cap[:, ::-1], *(cap+n)]
    for i in range(n):
        j = (i+1) % n
        faces.extend(((i,j,j+n), (i,j+n,i+n)))
    return np.vstack((base, base + [0,height,0])), faces


def _web_face(triangles, x, y, side):
    """Outboard surface of the vertical web at this station, inside the flange gap."""
    flat = triangles[np.ptp(triangles[:,:,2], axis=1) < 1e-7]
    a, b = flat, np.roll(flat,-1,axis=1)
    crossed = (a[:,:,1] < y) != (b[:,:,1] < y)
    edges = np.argwhere(crossed)
    a, b = a[crossed], b[crossed]
    xs = a[:,0]+(y-a[:,1])*(b[:,0]-a[:,0])/(b[:,1]-a[:,1])
    lo, hi = np.full(len(flat), np.inf), np.full(len(flat), -np.inf)
    np.minimum.at(lo, edges[:,0], xs)
    np.maximum.at(hi, edges[:,0], xs)
    values = side*flat[(lo<=x) & (x<=hi),0,2]
    if not len(values):
        raise ValueError('Pickup misses the modeled chassis web')
    return float(max(values))


def _corner(model, end, side_name, case, section, lower, bumper, rail, bearer):
    inward = 1 if end == 'front' else -1
    side = 1 if side_name == 'driver' else -1
    origin = bumper[0 if inward==1 else 1,0]
    def station(u):
        return origin+inward*u
    def point(u,y,r):
        return [station(u),y,side*r]
    parts = []
    def solid(role, outline, bottom, top, finish):
        if top <= bottom:
            raise ValueError('Nonpositive height in '+role)
        pts, faces = _prism([point(u,bottom,r) for u,r in outline], top-bottom)
        parts.append((role, pts, faces, finish))
    def box(role, u0,u1, r0,r1, y0,y1, finish):
        if u0>=u1 or r0>=r1:
            raise ValueError('Nonpositive footprint in '+role)
        solid(role, [(u0,r0),(u1,r0),(u1,r1),(u0,r1)], y0,y1,finish)

    u = case['heelInsetIn']*INCH
    r = max(side*bumper[:,2])+case['outerHeelBeyondBumperSideIn']*INCH
    length = case['longitudinalLegIn']*INCH
    width = case['endFaceLegIn']*INCH
    wall = section['thicknessIn']*INCH
    foot = lower['outriggerTopIn']*INCH
    bottom = foot-lower['outriggerDepthIn']*INCH
    top = bearer[0,1]
    cap = top-section['upperSeatThicknessIn']*INCH
    if not 0 < wall < min(length,width):
        raise ValueError('Invalid angle section')
    outline = [(u,r),(u+length,r),(u+length,r-wall),
               (u+wall,r-wall),(u+wall,r-width),(u,r-width)]
    solid('corner angle post', outline, foot, cap, 'post')
    inner = min(side*bearer[:,2])
    if not (bearer[0,0] <= min(station(u),station(u+length)) and
            max(station(u),station(u+length)) <= bearer[1,0]):
        raise ValueError('Upper seat misses the side bearer')
    box('upper bearer seat', u,u+length, min(inner,r-width),r, cap,top,'seat')

    tris = np.vstack([t for _,t in surfaces(model,*rail)])
    web_y = (tris[:,:,1].min()+tris[:,:,1].max())/2
    pickup = case['webCenterInsetIn']*INCH
    half = case['webPlateLengthIn']*INCH/2
    plate0, plate1 = pickup-half,pickup+half
    mid = _web_face(tris, station(pickup), web_y, side)
    ph = lower['webPlateHeightIn']*INCH/2
    for ux in (plate0,plate1):
        for y in (web_y-ph, web_y+ph):
            if abs(_web_face(tris,station(ux),y,side)-mid)>1e-6:
                raise ValueError('Rail-web face changes across proposed pickup')
    outer = mid+lower['webPlateThicknessIn']*INCH
    box('provisional bolt-on web plate', plate0,plate1, mid,outer, web_y-ph,web_y+ph,'seat')
    drop = case['dropCenterInsetIn']*INCH
    depth = lower['dropWidthIn']*INCH
    drop0, drop1 = drop-depth/2,drop+depth/2
    neck0, neck1 = pickup-depth/2,pickup+depth/2
    r1 = case['dropOuterRadiusIn']*INCH
    r0 = r1-lower['dropRadialWidthIn']*INCH
    nh = lower['neckHeightIn']*INCH/2
    box('web pickup neck', neck0,neck1, outer,r1, web_y-nh,web_y+nh,'tie')
    tie0,tie1 = (neck1,drop1) if drop>pickup else (drop0,neck0)
    box('upper longitudinal return', tie0,tie1, r0,r1, web_y-nh,web_y+nh,'tie')
    box('outboard drop', drop0,drop1, r0,r1, foot,web_y-nh,'tie')
    box('lower longitudinal return', u+length,drop1, r0,r1, bottom,foot,'tie')
    box('corner outrigger', u,u+length, r0,r, bottom,foot,'post')
    return parts, station(u+length/2), (top+bottom)/2


def _rev14_branches(doc, scene):
    """Identify only the active Rev14 group, rear portal members and their fittings."""
    nodes = doc['nodes']
    front = 'Rev 14 | setback portal and forward overhang'
    roots = list(scene['nodes'])
    portals = [i for i in roots if nodes[i]['name']==front]
    shoes = [i for i in roots if nodes[i]['name'].startswith('Rear study · mirror of ')
             and nodes[i].get('extras',{}).get('field_role') in ('post_shoe','sill_seat')]
    floors = [i for i in roots if any(nodes[c].get('extras',{}).get('floor_role')=='portal'
                                      for c in nodes[i].get('children',[]))]
    if len(portals)!=1 or len(shoes)!=4 or len(floors)!=1:
        raise ValueError('Expected the fitted Rev14 portal, four rear fittings and rear floor members')
    floor, = floors
    old = [i for i in nodes[floor]['children'] if nodes[i]['name'].startswith('Rear study · mirror of ')
           and nodes[i].get('extras',{}).get('floor_role')=='portal']
    if len(old)!=11:
        raise ValueError('Unexpected rear portal inventory')
    return set(portals+shoes), floor, set(old)


def install_corner_angles(model, design):
    """Call after install_front_portal, on Rev15 only. Accept parsed JSON or a site-relative path."""
    if not isinstance(design, dict):
        design = json.loads((ROOT/'site'/Path(design)).read_text())
    if design['revision'] != 15:
        raise ValueError('Expected the Rev15 corner support recipe')
    doc = model.doc
    nodes = doc['nodes']
    scene = doc['scenes'][doc.get('scene',0)]
    signature = sha256(json.dumps(design,sort_keys=True).encode()).hexdigest()
    installed = scene.get('extras',{}).get('corner_supports')
    if installed is not None:
        if installed.get('recipe_sha256') != signature:
            raise ValueError('Recipe changed. Apply it to the fitted Rev14 source scene.')
        return
    remove, floor, old = _rev14_branches(doc,scene)
    live = list(world_meshes(model))
    by_name = {n['name']:(n,w) for n,w in live}
    beams = sorted((mesh_bounds(model,n,w) for n,w in live
                    if n.get('extras',{}).get('floor_role')=='Continuous side bearer'),
                   key=lambda b: b[0,2])
    curb,driver = beams
    finishes = {}
    for role, source in [('post','Continuous side bearer | fixed'),('tie','Front 14 | driver backstay'),
                         ('seat','Driver R1 curved foot')]:
        node,_ = by_name[source]
        finishes[role] = doc['meshes'][node['mesh']]['primitives'][0]['material']

    assemblies, stations = [], {}
    info = dict(recipe_sha256=signature, front_selection=design['front']['selection'])
    for end in ('front','rear'):
        bumper = mesh_bounds(model,*by_name['Bus__'+end.title()+' bumper'])
        for side,bearer in [('driver',driver),('passenger',curb)]:
            rail = by_name[f'Bus__{end.title()} chassis section {side}']
            parts,x,y = _corner(model,end,side,design[end],design['section'],design['lower'],bumper,rail,bearer)
            assemblies.append((end,side,parts))
        stations[end] = x
        info[end+'_target_m'] = [x,y,0.]

    def add(node):
        nodes.append(node)
        return len(nodes)-1
    for role, source in finishes.items():
        material = deepcopy(doc['materials'][source])
        material['name'] = 'Workshop_deckframe_Corner15_fixed_' + material['extras']['deck_color']
        finishes[role] = len(doc['materials'])
        doc['materials'].append(material)

    groups = []
    for end,side,parts in assemblies:
        children = []
        label = f'Corner 15 | {end} {side}'
        for role,pts,faces,finish in parts:
            name = label+' '+role
            mesh = new_mesh(model,name,pts,faces,finishes[finish])
            meta = dict(component='deckframe', floor_layer='corner supports', floor_role=role,
                        floor_pose='fixed', end=end, side=side, road_retained=True)
            if role == 'provisional bolt-on web plate':
                meta['connection_status'] = 'Proposed web zone. Bolt layout and reinforcement require vehicle-specific review.'
            children.append(add(dict(name=name,mesh=mesh,extras=meta)))
        groups.append(add(dict(name=label,children=children)))
    root = add(dict(name='Rev 15 | independent corner supports',children=groups))
    kept = [i for i in nodes[floor]['children'] if i not in old]
    # glTF allows multiple scenes to use the same root. Isolate a shared static
    # floor tree before pruning, retaining the historical root and its children.
    replacement = floor
    if any(floor in s['nodes'] for s in doc['scenes'] if s is not scene):
        def clone(i):
            node = nodes[i].copy()
            if 'children' in node:
                node['children'] = [clone(c) for c in node['children']]
            return add(node)
        replacement = add(dict(nodes[floor],children=[clone(i) for i in kept]))
    else:
        nodes[floor]['children'] = kept
    scene['nodes'] = [replacement if i==floor else i for i in scene['nodes'] if i not in remove]+[root]
    meta = scene['extras']
    meta.pop('front_portal',None)
    meta.update(corner_supports=info,portal_x_world_m=stations)
    meta['Deck concept'] = 'Rev 15 · Four independent web pickups and corner supports with R1–R8 seam supports.'
