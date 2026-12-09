"""Rev 16 front crossmember, rectangular perimeter and rail-supported interior station."""
import json

import numpy as np

from body_workshop import world_meshes
from corner_angles15 import _prism
from dj_booth import block
from dj_panel_layout import triangulate
from earl_end_hardware16 import install_end_hardware
from deck_wings16 import install_wing_hardware
from field10 import INCH
from field10_assembly import new_mesh
from seam_truss import member_transform
from survey_deck import mesh_bounds, set_matrix
from survey_fit import ROOT


def install_rail_station(model, path, underbody, end_connections=None, station_path=None, perimeter_path=None):
    cfg = json.loads((ROOT/'site'/path).read_text())
    doc = model.doc
    scene = doc['scenes'][doc['scene']]
    info = scene['extras']
    nodes = doc['nodes']
    source = {n['name']:(n,w) for n,w in world_meshes(model)}
    nose = info['survey_stations_world_x_m'][0]
    origin = np.array([nose,0.,0.])

    def limits(name):
        return (mesh_bounds(model,*source[name])-origin)/INCH

    def group(part):
        nodes.append(part)
        return len(nodes)-1

    def material(name):
        return next(i for i,m in enumerate(doc['materials']) if m['name']==name)

    pink = material('Workshop_deckframe_SeamTruss_fixed_hot pink')
    lime = material('Workshop_deckframe_SeamTruss_fixed_electric lime')
    teal = material('Workshop_deckframe_SeamTruss_fixed_electric teal')
    # Keep the new hardware separately selectable in the cutaway.
    def finish(base):
        m = dict(doc['materials'][base])
        m['name'] = m['name'].replace('SeamTruss','Rail16')
        doc['materials'].append(m)
        return len(doc['materials'])-1
    pink16,lime16,teal16 = map(finish,(pink,lime,teal))
    by_name = {n['name']:i for i,n in enumerate(nodes)}
    donor = nodes[by_name['DONOR_BUS']]
    old_front = {'Bus__Front '+s for s in ['End channel','Rail attachment plates','Channel fasteners']}
    if not old_front.issubset(source):
        raise ValueError('Missing original front hardware')
    old_rear = {n for n in source if n.startswith('Bus__Rear ') and any(t in n for t in
                ('End channel', 'Rail attachment plates', 'Channel fasteners', 'Tow hook', 'Round underside pads'))}
    donor['children'] = [i for i in donor['children'] if nodes[i]['name'] not in old_front | old_rear]
    scene['nodes'].remove(by_name['Rev 15 | independent corner supports'])
    parts = []
    def add(name, verts, faces, mat, role, **meta):
        is_donor = role=='donor'
        revision = meta.pop('revision', 16)
        title = ('Bus__' if is_donor else f'Rev {revision} | ')+name
        metadata = (dict(underbody_role='end hardware') if is_donor else
                    dict(floor_layer='corner supports',floor_pose='fixed',component='deckframe',floor_role=role))
        pose = meta.pop('pose', 'fixed')
        if not is_donor:
            metadata['floor_pose'] = pose
        mesh = new_mesh(model,title,np.asarray(verts)*INCH+origin,faces,mat)
        (donor['children'] if is_donor else parts).append(group(dict(name=title,mesh=mesh,
              extras=dict(metadata,road_retained=pose!='event',**meta))))

    def solid(name, polygons, mat, role, **meta):
        vs,ts = [],[]
        for poly in polygons:
            a=np.asarray(poly)
            ts.extend(np.asarray([[0,j,j+1] for j in range(1,len(a)-1)])+len(vs))
            vs.extend(a)
        add(name,vs,ts,mat,role,**meta)

    def box(name, xa,xb, ya,yb, za,zb, mat, role, **meta):
        solid(name,block(*sorted((xa,xb)),*sorted((ya,yb)),*sorted((za,zb))),mat,role,**meta)

    def cheek(name, outline, z, thickness, mat, **meta):
        # Folded attachment envelope in side elevation, on the outside of the rail flange.
        a = np.array([[x,y,z] for x,y in outline])
        if np.cross(a,np.roll(a,-1,axis=0)).sum(axis=0)[2]*thickness < 0:
            a = a[::-1]
        count = len(a)
        cap = triangulate(a)
        faces = [*cap[:,::-1],*(cap+count)]
        for i in range(count):
            j=(i+1)%count
            faces.extend([(i,j,j+count),(i,j+count,i+count)])
        add(name,np.vstack((a,a+[0,0,thickness])),faces,mat,'end bracket',**meta)

    rect,beam,cabin = (cfg[k] for k in ('rectangle','endBeam','cabin'))
    span = limits('Bus__Rear bumper')[1,0]
    rad,leg,t = (rect[k] for k in ('postOutsideRadiusIn','angleLegIn','angleWallIn'))
    ends = {'front':-rect['frontBeyondBumperIn'],'rear':span+rect['rearBeyondBumperIn']}
    donor_materials = [material('Workshop_bus_Chassis_'+m) for m in ('steel','forging','hardware','rubber')]
    rear_web,rear_radius,rear_top = install_end_hardware(solid,limits,underbody,donor_materials)
    info['undercarriage']['rear_target_m'] = (origin+np.array([rear_web,rear_top,0])*INCH).tolist()
    info['undercarriage']['end_hardware_survey'] = '2026-12-07'
    # Extend the two side girders and add one strip to the permanent deck
    # forward of the original edge joist. Move the end guard with this edge.
    deck = limits('Continuous side bearer | fixed')
    old_x = deck[0,0]
    new_x = ends['front']
    ext = (old_x-new_x)*INCH
    for node,world in list(world_meshes(model)):
        role = node.get('extras',{}).get('floor_role')
        if role not in ('Continuous side bearer','Perimeter guard','Guard post'): continue
        bb = (mesh_bounds(model,node,world)-origin)/INCH
        if bb[0,0] > old_x+.01: continue
        adjust = np.eye(4)
        if bb[1,0] < old_x+1:
            adjust[0,3] = -ext
        else:
            adjust[0,0] = 1+ext/((bb[1,0]-bb[0,0])*INCH)
            adjust[0,3] = (origin[0]+bb[1,0]*INCH)*(1-adjust[0,0])
        set_matrix(node,adjust @ world)
    ply = limits('Plywood face 1 | fixed')
    ply_mat = doc['meshes'][source['Plywood face 1 | fixed'][0]['mesh']]['primitives'][0]['material']
    edge = max(abs(ply[:,2]))
    box('fixed front deck strip',new_x,old_x,ply[0,1],ply[1,1],-edge,edge,ply_mat,'front floor strip')
    beam_top = limits('Continuous side bearer | fixed')[0,1]
    cap_y = beam_top-rect['upperSeatThicknessIn']
    corner_info = {}
    stations = json.loads((ROOT/'site'/station_path).read_text()) if station_path else None
    wing_radius = rad-leg/2
    if stations:
        from cabin_stations18 import corner_tube, install_cabin_stations
        tube = stations['cornerTube']
        leg = tube['outside']
        rad = tube['centerRadius']+leg/2
        ends = {'front':-tube['frontCenterAheadOfBumper']-leg/2,
                'rear':span+tube['rearCenterBehindBumper']+leg/2}

    perimeter = json.loads((ROOT/'site'/perimeter_path).read_text()) if perimeter_path else None
    if end_connections:
        from bumper_returns17 import install_returns
        settings = json.loads((ROOT/'site'/end_connections).read_text())
        rear_wall = underbody['rear']['wallIn']
        rear_node = next(nodes[i] for i in donor['children'] if nodes[i]['name']=='Bus__Rear End channel')
        rear = (mesh_bounds(model,rear_node,np.eye(4))-origin)/INCH
        bases,targets = install_returns(settings,limits,solid,rect,ends,rear,rear_wall,lime16,teal16, tube['centerRadius'] if stations else None, rear_beam=bool(perimeter))
        info['bumper_returns'] = {end+'_target_m':(origin+np.asarray(point)*INCH).tolist()
                                  for end,point in targets.items()}
        info['end_connection_design'] = end_connections
        # Give the original bumper surfaces their own display slots for cutaways.
        slots = {}
        for end in ('Front','Rear'):
            for suffix in (' bumper',' bumper cap'):
                node,_ = source['Bus__'+end+suffix]
                original = node['mesh']
                node.setdefault('extras', {}).setdefault('exterior_source_mesh', original)
                mesh = doc['meshes'][original]
                display = dict(mesh,primitives=[dict(prim) for prim in mesh['primitives']])
                node['mesh'] = len(doc['meshes'])
                doc['meshes'].append(display)
                for prim in display['primitives']:
                    old = prim['material']
                    if old not in slots:
                        slots[old] = len(doc['materials'])
                        mat = doc['materials'][old]
                        doc['materials'].append(dict(mat,name='Workshop_bus_Bumper_'+mat['name']))
                    prim['material'] = slots[old]
    for end,x in ends.items():
        direction = 1 if end=='front' else -1
        xc = x+direction*leg/2
        half = beam['foreAftIn']/2
        xa,xb=xc-half,xc+half
        bottom = beam['bottomIn'] if end=='front' else rear_top
        base = bottom + (beam['depthIn'] if end=='front' else rect['upperSeatThicknessIn'])
        root_x = beam['frontWebStationIn']
        cheek_r = beam['frontCheekRadiusIn']
        if end_connections:
            base = bases[end]
        elif end=='front':
            box('front transverse beam',xa,xb,bottom,base,-rad,rad,lime16,'front crossmember',end=end)
        for side,sign in [('driver',1),('passenger',-1)]:
            tag = end+' '+side
            meta = dict(end=end,side=side)
            rail = limits('Bus__'+end.title()+' chassis section '+side)
            web = max(sign*rail[:,2]) if end=='front' else min(sign*rail[:,2]) + 0.25
            rail_y=rail[:,1].mean()
            if end=='rear' and not end_connections:
                pickup = underbody['endHardwareSurvey']['illustrative']['rearSeatWidthIn']
                box(tag+' rear channel seat',rear_web-underbody['endHardwareSurvey']['illustrative']['rearFlangeProjectionIn'],
                    xb,bottom,base,sign*(rad-pickup),sign*rad,teal16,'rear channel seat',**meta)
            if stations:
                solid(tag+' corner tube',corner_tube(xc,sign*tube['centerRadius'],base,cap_y,tube),
                      pink16,'corner tube post',revision=18,**meta)
            else:
                outline=[(0,rad),(leg,rad),(leg,rad-t),(t,rad-t),(t,rad-leg),(0,rad-leg)]
                if end=='front':
                    # Put the longitudinal flange inboard of the driver's sightline.
                    outline = [(u,2*rad-leg-r) for u,r in outline]
                vs,fs=_prism([[x+direction*u,base,sign*r] for u,r in outline],cap_y-base)
                add(tag+' corner angle',vs,fs,pink16,'corner angle post',**meta)
            outer = max(abs(limits('Continuous side bearer | fixed')[:,2]))
            inner = min(abs(limits('Continuous side bearer | fixed')[:,2]))
            # Pick up the end girder behind the rear post's short local overhang.
            seat_start = min(xa,deck[1,0]-leg) if stations and end=='rear' else xa
            box(tag+' upper seat',seat_start,xb,cap_y,beam_top,sign*min(inner,rad-leg),sign*max(outer,rad),teal16,'upper bearer seat',**meta)
            # A single swept side plate takes the place of the old five-piece return.
            # Its foot reaches under the bumper after the plate drops below the bumper skin.
            if end=='rear' or end_connections: continue
            h=beam['plateZoneHeightIn']/2
            w=beam['plateZoneLengthIn']/2
            bumper = limits('Bus__Front bumper')
            knee = bumper[1,0]+1
            throat = bumper[0,1]-.5
            out = [(xa,base),(xb,base),(knee,base),(root_x+w,rail_y-h),
                   (root_x+w,rail_y+h),(root_x-w,rail_y+h),(root_x-w,rail_y-h),
                   (knee,throat),(xa,throat)]
            cheek(tag+' swept hanger',out,sign*cheek_r,sign*beam['cheekThicknessIn'],teal16,**meta)
            box(tag+' web transfer seat',root_x-w,root_x+w,rail_y-h,rail_y+h,
                sign*web,sign*cheek_r,teal16,'provisional bolt-on web plate',**meta)
        corner_info[end+'_target_m']=(origin+np.array([xc,(beam_top+base)/2,0])*INCH).tolist()
        info['portal_x_world_m'][end]=nose+xc*INCH

    # Square posts straddle the aisle. Top shoes span each rail head as a bearing
    # envelope; attachment, uplift, side restraint and local rail checks remain open.
    upper_nodes=info['seam_truss']['upper_nodes_world_x_m']
    if stations:
        xx = install_cabin_stations(stations['cabin'],limits,solid,upper_nodes,nose,beam_top,
                                    (pink16,lime16,teal16))
        corner_info['cabin_station_in'] = xx[0]
        corner_info['cabin_stations_in'] = xx
        corner_info['cabin_target_m'] = (origin+np.array([np.mean(xx),92,0])*INCH).tolist()
        info['cabin_station_design'] = station_path
    else:
        i,j=cabin['betweenSeams']
        if j!=i+1: raise ValueError('Choose adjacent roof seams')
        sx=(upper_nodes[i]-nose)/INCH
        seats=[limits('Bus__'+s+' row 3 seat')[1,0] for s in ('Driver','Curb')]
        furniture=min(limits(n)[0,0] for n in ('DJ lounge / couch','DJ booth / console'))
        dx=cabin['bearerForeAftIn']/2
        post=cabin['postEnvelopeIn']/2
        if sx-max(dx,post)<=max(seats) or sx+max(dx,post)>=furniture:
            raise ValueError('Cabin station no longer fits behind row 3')
        by=beam_top-cabin['bearerDepthIn']
        deck_edge=abs(limits('Continuous side bearer | fixed')[:,2]).mean()
        box('row 3 transverse deck bearer',sx-dx,sx+dx,by,beam_top,-deck_edge,deck_edge,lime16,'cabin header')
        for side in ('driver','passenger'):
            r=limits('Bus__Front chassis section '+side)
            z=r[:,2].mean()
            shoe=r[1,1]+cabin['shoeThicknessIn']
            d=cabin['shoeForeAftIn']/2
            box('row 3 '+side+' rail shoe',sx-d,sx+d,r[1,1],shoe,r[0,2],r[1,2],teal16,'cabin shoe',side=side)
            box('row 3 '+side+' column',sx-post,sx+post,shoe,by,z-post,z+post,pink16,'cabin post',side=side)
        corner_info['cabin_target_m']=(origin+np.array([sx,87,0])*INCH).tolist()
        corner_info['cabin_station_in']=float(sx)
    info['corner_supports']=corner_info
    truss_root=nodes[by_name['R1–R8 | longitudinal side trusses']]
    # Replace the inset lower chords. Keep the measured curved feet and the
    # existing upper work points. Redirect the paired webs to the straight line.
    truss_root['children']=[n for n in truss_root['children'] if nodes[n]['extras']['floor_role']!='lower chord']
    chord=cfg['lowerChord']
    cw=chord['widthIn'];cd=chord['depthIn'];arm_depth=chord['saddleArmDepthIn']
    chord_radius = abs(deck[:,2].mean()) if perimeter else rad-leg/2
    for side,sign in [('Driver',1),('Passenger',-1)]:
        z=sign*chord_radius
        seats=[limits(f'{side} R{k} bearing seat') for k in range(1,9)]
        low=max(s[1,1] for s in seats)+arm_depth
        cy=low+cd/2
        inset = leg if stations else t
        x0,x1=ends['front']+inset,ends['rear']-inset
        if perimeter:
            x0 = ends['front']+leg/2+cw/2
            x1 = ends['rear']-leg/2-cw/2
        box(side+' straight pink lower chord',x0,x1,low,low+cd,z-cw/2,z+cw/2,pink16,'continuous lower chord',side=side)
        for k,seat in enumerate(seats,1):
            sx0,sz=seat.mean(axis=0)[[0,2]]
            box(f'{side} R{k} saddle arm',sx0-cw/2,sx0+cw/2,seat[1,1],low,
                sz-sign*cw/2,z+sign*cw/2,teal16,'saddle arm',side=side,seam=f'R{k}')
            for direction in ('forward','aft'):
                node,world=source[f'{side} R{k} {direction} web']
                a=world[:3,3]-world[:3,0]/2
                a[1:]=np.array([cy,z])*INCH
                b=world[:3,3]+world[:3,0]/2
                set_matrix(node,member_transform(a,b,cw*INCH))
    if perimeter:
        from perimeter19 import install_walls
        centers = {end:(x + (leg/2 if end=='front' else -leg/2)) for end,x in ends.items()}
        install_walls(perimeter,limits,solid,centers,tube,deck,chord_radius,cy,chord,cap_y,
                      stations['cabin'],xx,(upper_nodes[0]-nose)/INCH,(upper_nodes[-1]-nose)/INCH,pink16,lime16)
        wing_radius = chord_radius
        info['perimeter_design'] = perimeter_path
    install_wing_hardware(model, cfg['wingHardware'], origin, solid, cy,
                          wing_radius, pink16, lime16, teal16, anchor_radius=chord_radius)
    info['Deck concept']='Rev 16 · rectangular corner angles, continuous lower chords and one cabin station behind row 3.'
    if end_connections:
        info['Deck concept'] = 'Rev 17 · boxed chassis pickups and under-bumper returns at all four corner angles.'
    if stations:
        info['Deck concept'] = 'Rev 18 · four square HSS corner posts and two rail-supported wide-flange cabin stations.'
    if perimeter:
        info['Deck concept'] = 'Four vertical perimeter trusses, high cabin X braces and matching under-bumper beams.'
    info['rail_station_design']=path
    scene['nodes'].append(group(dict(name='Rev 16 | rectangular chassis-supported deck',children=parts)))
