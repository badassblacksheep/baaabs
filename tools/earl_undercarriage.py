"""Earl's bumper-end channels and running gear, in donor coordinates (+X aft, +Y up)."""
from math import tau

import numpy as np

from dj_booth import add_material, block
from dj_panel_layout import triangulate, triangulate_surface
from earl_cabin_furniture import bridge, solid
from earl_entry_door import tube
from field10 import INCH, rail
from field10_assembly import new_mesh
from survey_fit import donor_datums


def extrusion(outline, travel):
    """Extrude a concave outline without fanning across the mouth of a channel."""
    a = np.asarray(outline, dtype=float)
    travel = np.asarray(travel)
    if np.cross(a, np.roll(a, -1, axis=0)).sum(axis=0) @ travel < 0:
        a = a[::-1]
    b = a + travel
    cap = triangulate(a)
    return list(a[cap[:, ::-1]]) + list(b[cap]) + bridge(a, b)


def drilled_slab(rim, hole, travel, *, close_edges=True):
    """Closed plate with one through-hole. Both loops face the extrusion direction."""
    rim, hole, travel = np.asarray(rim), np.asarray(hole), np.asarray(travel)
    loops = [loop if np.cross(loop, np.roll(loop,-1,axis=0)).sum(axis=0) @ travel > 0
             else loop[::-1] for loop in (rim,hole)]
    rim, hole = loops
    vertices, cap = triangulate_surface(rim,[hole])
    faces = list(vertices[cap[:,::-1]]) + list(vertices[cap] + travel)
    if close_edges:
        faces += bridge(rim, rim+travel)
    return faces + bridge(hole[::-1], hole[::-1]+travel)


def round_part(start, direction, sections, sides=16):
    """Axial stations and radii, for cast shoulders, washers and hex fasteners."""
    axis = np.asarray(direction, dtype=float)
    ref = [0, 1, 0] if abs(axis[1]) < .9 else [0, 0, 1]
    u = np.cross(axis, ref)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    angles = np.arange(sides) * tau / sides
    circle = np.outer(np.cos(angles), u) + np.outer(np.sin(angles), v)
    return solid([start + axis * depth + circle * radius for depth, radius in sections])


def exposed_nut(point, direction, radius):
    faces = round_part(point, direction, [(0, 1.29*radius), (.22*radius, 1.29*radius)])
    faces += round_part(point, direction, [(.22*radius, radius), (.99*radius, radius)], 6)
    return faces + round_part(point, direction, [(.99*radius, .59*radius), (1.33*radius, .59*radius)])


def hook(x, y, z):
    # Centerline traced along the tang, heel, throat and tapered point in the
    # owner's second photo. Width through the photograph is a visual estimate.
    sections = [(-.147,-.013,.014,.025),(-.130,-.014,.016,.027),(-.060,-.014,.016,.027),
                (.000,-.016,.018,.027),(.043,-.025,.020,.026),(.065,-.043,.023,.026),
                (.078,-.068,.025,.025),(.082,-.099,.026,.025),(.075,-.127,.025,.024),
                (.059,-.149,.024,.023),(.033,-.163,.022,.021),(.004,-.169,.020,.019),
                (-.025,-.168,.016,.016),(-.048,-.163,.012,.013),(-.067,-.154,.008,.009),
                (-.072,-.149,.002,.003)]
    path = np.array([[x+dx, y+dy, z] for dx, dy, _, _ in sections])
    tangent = np.gradient(path, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1)[:, None]
    angles = np.arange(16)*tau/16
    rings = []
    for p, t, (_, _, height, width) in zip(path, tangent, sections):
        normal = np.array([-t[1], t[0], 0.])
        rings.append(p + np.outer(height*np.cos(angles),normal)
                     + np.outer(width*np.sin(angles),[0.,0.,1.]))
    return solid(rings)


def end_channel(add, end, bumper, fit):
    outer, inner, rail_low, rail_high = rail(end)
    inward = 1 if end == 'front' else -1
    x = bumper + inward * fit['centerInsetIn'] * INCH
    y = fit['undersideHeightIn'] * INCH
    width, height, wall = np.array([fit['foreAftWidthIn'], fit['lipHeightIn'], fit['wallIn']])*INCH
    half_span = outer/2 + fit['beyondRailsIn']*INCH
    half = width/2
    # Broad bottom web and two upturned lips. Both cut ends expose the section.
    profile = [(-half,height),(-half,.012),(-half+.004,.004),(-half+.012,0),
               (half-.012,0),(half-.004,.004),(half,.012),(half,height),
               (half-wall,height),(half-wall,.014),(half-.012,wall),
               (-half+.012,wall),(-half+wall,.014),(-half+wall,height)]
    section = np.array([(x+dx,y+dy,0.) for dx,dy in profile])
    if end == 'rear':
        # Two small daylight holes are visible beside the round hardware. Cut
        # the central flat from lip to lip and leave the folded edges intact.
        cap = triangulate(section)
        shell = list(section[cap[:,::-1]] - [0,0,half_span]) + list(section[cap] + [0,0,half_span])
        left, right = x-half+.012, x+half-.012
        for z0,z1,zc in [(-half_span,-.168,-.195),(-.168,half_span,-.141)]:
            rim = [[a,y,b] for a,b in [(left,z0),(right,z0),(right,z1),(left,z1)]]
            angles = np.arange(16)*tau/16
            hole = np.column_stack((x-.045+.008*np.cos(angles),np.full(16,y),zc+.008*np.sin(angles)))
            shell += drilled_slab(rim,hole,[0,wall,0],close_edges=False)
            for f in bridge(section+[0,0,z0],section+[0,0,z1]):
                levels = np.asarray(f)[:,1]
                if np.allclose(levels,y) or np.allclose(levels,y+wall):
                    continue
                shell.append(f)
    else:
        shell = extrusion(section-[0,0,half_span],[0,0,2*half_span])
    add('End channel', 'steel', shell)
    plates, bolts = [], []
    for side in (-1,1):
        # The rail webs face different ways at the two ends. Put the plate
        # against the accessible face, with its foot meeting the channel web.
        web_z = side * (outer if end == 'front' else inner)/2
        face = side if end == 'front' else -side
        plate_z = web_z + face*.012
        x0,x1 = sorted((x + inward*.185, x - inward*.024))
        # Rear attachment overlaps the modeled rail end toward the axle.
        top = rail_low+(rail_high-rail_low)*.57
        if end == 'rear':
            rim = [[a,b,web_z] for a,b in [(x0,y+wall),(x1,y+wall),(x1,top),(x0,top)]]
            angles = np.arange(16)*tau/16
            hole = np.column_stack((x-.094+.012*np.cos(angles),y+.16+.012*np.sin(angles),np.full(16,web_z)))
            plates += drilled_slab(rim,hole,[0,0,plate_z-web_z])
            # Right-angle return at the end of the side plate, with two
            # large fasteners pointing along the bus in the oblique close-up.
            return_z = plate_z+face*.058
            plates += block(x+.012,x+.024,y+.09,top,*sorted((plate_z,return_z)))
            for h in (.145,.300):
                bolts += exposed_nut([x+.012,y+h,plate_z+face*.031],[-1,0,0],.016)
            saddle_z = side*(inner+outer)/4
            plates += block(x-.151,x+.074,y-.009,y,saddle_z-.044,saddle_z+.044)
            # Three lower bolt heads on the short lap plate and two higher on the web.
            doubler = plate_z + face*.007
            plates += block(x-.15,x-.03,y+.023,y+.083,*sorted((plate_z,doubler)))
            for dx in (-.128,-.089,-.05):
                bolts += exposed_nut([x+dx,y+.054,doubler],[0,0,face],.010)
            for dx in (-.145,-.075):
                bolts += exposed_nut([x+dx,rail_low+.067,plate_z],[0,0,face],.013)
            add('Tow hook '+('driver' if side>0 else 'passenger'), 'forging', hook(x,y-.009,saddle_z))
            for dx in (-.122,-.030):
                bolts += exposed_nut([x+dx,y-.040,saddle_z],[0,-1,0],.014)
                bolts += round_part([x+dx,y+(wall if dx > -half else 0),saddle_z],
                                    [0,1,0],[(0,.014),(.010,.014)],6)
        else:
            plates += block(x0,x1,y+wall,top,*sorted((web_z,plate_z)))
            for dx in (.060,.135):
                bolts += exposed_nut([x+dx,rail_low+.067,plate_z],[0,0,face],.012)
    add('Rail attachment plates','steel',plates)
    if end == 'rear':
        # Paired circular stacks on the lower face in the fifth photograph.
        pads = []
        for z in (-.071,.071):
            p = np.array([x,y,z])
            pads += round_part(p,[0,-1,0],[(0,.043),(.012,.043),(.018,.036),(.033,.036),(.04,.04)])
            bolts += exposed_nut(p-[0,.04,0],[0,-1,0],.024)
            bolts += exposed_nut(p+[.055,0,0],[0,-1,0],.010)
        add('Round underside pads','rubber',pads)
    add('Channel fasteners','hardware',bolts)
    return [x, y, 0.]


def steer_axle(add, x, y, hub_span):
    # Three strips form a dropped I-beam, rising at the kingpin bosses.
    kingpin = hub_span-.32
    stations = np.array([-1.,-.90,-.67,-.46,.46,.67,.90,1.])
    rise = np.interp(abs(stations),[0,.46,.67,.90,1.],[-.096,-.096,-.087,-.022,0])
    beam = []
    for lo, hi, half_width in [(-.054,-.036,.048),(-.036,.036,.015),(.036,.054,.048)]:
        rings = [np.array([[x+a,y+h+b,z*kingpin] for a,b in
                           [(-half_width,lo),(half_width,lo),(half_width,hi),(-half_width,hi)]])
                 for z,h in zip(stations,rise)]
        beam += solid(rings)
    add('Dropped steer axle beam','steel',beam)
    ends, arms = [], []
    for s in (-1,1):
        z = s*kingpin
        ends += round_part([x,y-.075,z],[0,1,0],[(0,.051),(.15,.051)])
        ends += round_part([x,y,z],[0,0,s],[(0,.070),(.09,.070),(.10,.094),(hub_span-kingpin,.094)])
        arms += tube([[x,y-.047,z],[x+.09,y-.065,z-s*.025],[x+.16,y-.07,z-s*.051]],.021)
    arms += round_part([x+.16,y-.07,-kingpin+.051],[0,0,1],[(0,.015),(2*(kingpin-.051),.015)])
    add('Steering knuckles and hubs','forging',ends)
    add('Steering arms and tie rod','hardware',arms)


def drive_axle(add, x, y, hub_span):
    # The axle housing widens into the central bowl. The removable carrier
    # and pinion face aft toward Earl's transmission.
    angles = np.arange(20)*tau/20
    half = [(0,.183,.186),(.105,.17,.174),(.185,.108,.128),(.28,.073,.087),
            (hub_span-.135,.069,.071),(hub_span-.11,.092,.092),(hub_span,.092,.092)]
    sections = [(-z,a,b) for z,a,b in half[:0:-1]] + half
    rings = [np.column_stack((x+a*np.cos(angles), y+b*np.sin(angles), np.full(len(angles),z)))
             for z,a,b in sections]
    add('Drive axle housing and hubs','steel',solid(rings))
    carrier = round_part([x+.085,y,0],[1,0,0],[(0,.166),(.043,.166),(.072,.143),
                         (.127,.115),(.21,.065),(.245,.052),(.254,.074),(.271,.074)],24)
    add('Differential carrier and pinion flange','forging',carrier)


def install_undercarriage(model, fit):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    nodes = {doc['nodes'][i]['name']: doc['nodes'][i] for i in donor['children']}
    face_front, _, _, face_rear = donor_datums(doc)
    palette = {'steel':([.094,.095,.088],.36), 'forging':([.181,.151,.116],.43),
               'hardware':([.258,.235,.195],.55), 'rubber':([.040,.040,.037],.03)}
    mats = {key:add_material(model,'Workshop_bus_Chassis_'+key,[*rgb,1.],.78,metal)
            for key,(rgb,metal) in palette.items()}
    for end, bumper in [('front',face_front),('rear',face_rear)]:
        def add(label, finish, faces):
            name = f'Bus__{end.title()} {label}'
            vertices, triangles = [], []
            for f in faces:
                i = len(vertices)
                vertices.extend(f)
                triangles.extend((i,i+j,i+j+1) for j in range(1,len(f)-1))
            mesh = new_mesh(model,name,vertices,triangles,mats[finish])
            donor['children'].append(len(doc['nodes']))
            doc['nodes'].append({'name':name,'mesh':mesh,'extras':{'underbody_role':'undercarriage',
                                 'road_retained':True,'end':end,'source':'survey-results/underbody.json'}})

        target = end_channel(add,end,bumper,fit[end])
        if end == 'rear':
            rear_target = target
        # All wheel meshes use their real (unflattened) axle center as the
        # local origin. Fit the hub ends to the two existing outer rim dishes.
        hubs = [nodes[f'Bus__{end.title()} tire {s} rim']['translation'] for s in (1,-1)]
        x,y,_ = np.mean(hubs,axis=0)
        hub_span = (hubs[1][2]-hubs[0][2])/2
        (steer_axle if end=='front' else drive_axle)(add,x,y,hub_span)
    return {'rear_target_m':rear_target, 'axle_models':fit['axleModels']}
