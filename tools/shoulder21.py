"""Replace the complete post-and-saddle system after baking the Rev 20 floor.

World axes in inches from front bumper: +X aft, +Y up, +Z driver.
Geometry only. No hidden bow map, drill pattern or rated structural sections.
"""
import json

import numpy as np

from body_workshop import surfaces, world_meshes
from dj_booth import block
from earl_undercarriage import extrusion, round_part
from field10 import INCH
from field10_assembly import new_mesh
from perimeter19 import cross_braces
from seam_truss import plate_mesh, roof_height
from survey_deck import mesh_bounds
from survey_fit import ROOT


def install_shoulders(model, path):
    cfg = json.loads((ROOT/'site'/path).read_text())
    doc = model.doc
    scene = doc['scenes'][doc['scene']]
    info, nodes = scene['extras'], doc['nodes']
    origin = np.array([info['survey_stations_world_x_m'][0], 0, 0])
    live = list(world_meshes(model))
    items = {n['name']:(n,w) for n,w in live}
    perimeter = json.loads((ROOT/'site'/info['perimeter_design']).read_text())
    frame = json.loads((ROOT/'site'/info['seam_truss']['design']).read_text())
    r = cfg['formedRail']
    t = r['displayThickness']
    gu, symbol = cfg['gusset'], cfg['symbol']

    def box(name):
        return (mesh_bounds(model,*items[name])-origin)/INCH

    def point(x,y,z):
        return (origin+np.array([x,y,z])*INCH).tolist()

    # Keep node indices stable for existing animation targets and panel references.
    retire = {'diagonal web','terminal side web','curved foot','bearing seat','saddle arm',
              'front crossmember','rear crossmember','boxed chassis return','corner foot',
              'corner tube post','upper bearer seat','cabin shoe','cabin post','cabin header',
              'provisional bolt-on web plate','channel web doubler','rear channel saddle',
              'cabin joist seat','lower end chord','pink X brace','end stile'}
    remove = {i for i,n in enumerate(nodes) if n.get('extras',{}).get('floor_role') in retire}
    for n in [scene,*nodes]:
        key = 'nodes' if n is scene else 'children'
        if key in n:
            n[key] = [j for j in n[key] if j not in remove]
    # Retired meshes are never instanced. Clear stale object labels from the node table.
    for i in remove:
        nodes[i] = {'name':f'Unused support index {i}'}
    children = []
    mats = {}
    for name, color in (frame['palette'] | cfg['reviewColors']).items():
        rgb = np.array([int(color[i:i+2],16)/255 for i in (1,3,5)])
        linear = np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
        mats[name] = len(doc['materials'])
        doc['materials'].append(dict(name='Workshop_deckframe_Shoulder21_fixed_'+name,
            extras=dict(floor_pose='fixed',deck_color=name),
            pbrMetallicRoughness=dict(baseColorFactor=[*linear.tolist(),1],metallicFactor=.24,roughnessFactor=.5)))

    def add(label,role,color,faces=None,mesh=None,**meta):
        name = 'Rev 21 | '+label
        if mesh is None:
            verts, tris = [], []
            for face in faces:
                start = len(verts)
                verts.extend(face)
                tris.extend((start,start+i,start+i+1) for i in range(1,len(face)-1))
            mesh = new_mesh(model,name,np.array(verts)*INCH+origin,tris,mats[color])
        children.append(len(nodes))
        nodes.append(dict(name=name,mesh=mesh,extras=dict(component='deckframe',
            floor_role=role,floor_layer='shoulder rails',floor_pose='fixed',road_retained=True,
            material_basis=cfg['material'] if color!='rivet' else 'Symbol only',**meta)))

    # Use actual joist faces for this *layout*, independent of the exterior seam pitch.
    j0,j1 = [box(f'Transverse floor joist {i} | fixed') for i in (cfg['firstJoist'],cfg['lastJoist'])]
    a,b = j0[0,0],j1[1,0]
    stations = np.linspace(j0[:,0].mean(),j1[:,0].mean(),cfg['bays']+1)
    # The deployed stay pins remain on the lower chord. Leave the fixed
    # latch tabs out of the path of a web as it leaves each lower node.
    catches = [box(n['name'])[:,0].mean() for n,w in live
               if n.get('extras',{}).get('floor_role')=='travel latch tab']
    for k, x in enumerate(stations[1:-1],1):
        catch = min(catches,key=lambda v:abs(v-x))
        if abs(x-catch)<cfg['latchSetback']:
            stations[k] = catch+np.copysign(cfg['latchSetback'],x-catch)
    assert np.all(np.diff(stations)>2*gu['halfWidth'])
    roof = (np.vstack([tri for _,tri in surfaces(model,*items['Bus__Rolled roof'])])-origin)/INCH
    lower = box('Rev 16 | Driver straight pink lower chord')
    upper = box('Continuous side bearer | fixed')
    axis = lower[:,2].mean()
    width = np.ptp(lower[:,2])
    y0,y1 = lower[:,1]
    top = upper[0,1]
    end_boxes = [box('Rev 20 | combined front floor joist and end chord'),
                 box('Rev 19 | rear upper transverse chord')]
    ends = [v[:,0].mean() for v in end_boxes]
    # Replace the six interrupted ties and shortened diagonals with two complete end walls.
    for label, x, header in zip(('front','rear'),ends,end_boxes,strict=True):
        outer = axis+width/2
        inner = axis-width/2
        add(label+' full tie','lower end chord','hot pink',
            block(x-width/2,x+width/2,y0,y1,-outer,outer),end=label)
        members = cross_braces(-inner,inner,y1,header[0,1],2,x,perimeter['crossBrace'])
        for hand, member in zip(('rising','falling'),members,strict=True):
            add(label+' '+hand,'pink X brace','joint',member,end=label)

    # Keep the diagonal pair clear of the hoist beams at the upper chord.
    # Pick a common peak for both sides, moving only within the affected bay.
    obstacles = [box(n['name']) for n,w in live if n.get('extras',{}).get('hoist_role') in ('crosshead','seat','clamp')
                 and np.max(np.abs(box(n['name'])[:,2])) >= axis-width/2]
    def peak_x(l,h):
        for x in sorted(np.linspace(l,h,65)[8:-8],key=lambda x:abs(x-(l+h)/2)):
            for obstacle in obstacles:
                lo,hi = obstacle
                if hi[1]<y1 or lo[1]>top:
                    continue
                u = np.clip((lo[1]-y1)/(top-y1),0,1)
                envelope = width/2*np.hypot(1,max(x-l,h-x)/(top-y1))
                if l*(1-u)+x*u-envelope <= hi[0] and h*(1-u)+x*u+envelope >= lo[0]:
                    break
            else:
                return x
        raise ValueError('No clear truss peak over this rail bay')
    peaks = [peak_x(l,h) for l,h in zip(stations,stations[1:])]
    # Cover the factory seam relief, leaving the surveyed seam rows visible below.
    # Use the same sampled profile for both the web and the bearing strip.
    seam_boxes = [box(f'Bus__Roof seam R{i+1}') for i in range(len(info['roof_stations_in']))]
    rows = [a,b]
    lift = {}
    for seam in seam_boxes:
        l,h = seam[:,0]
        if a < l < h < b:
            rows.extend([l-t*2,l-t,h+t,h+t*2])
            lift[l-t] = lift[h+t] = r['seamReliefHeight']
    rows = np.array(sorted(rows))
    for side, sign in [('Driver',1),('Passenger',-1)]:
        z = axis*sign
        low,high = sorted([z-sign*r['inboardReach'],z+sign*r['outboardReach']])
        # Include the rolled donor mesh's facet boundaries in the long contact patch.
        vertices = roof.reshape(-1,3)
        zs = vertices[(vertices[:,0]>a)&(vertices[:,0]<b),2]
        zs = np.unique(np.r_[low,z-t/2,z,z+t/2,high,zs[(zs>low)&(zs<high)]])
        heights = np.array([[roof_height(roof,x,k)+lift.get(x,0) for k in zs] for x in rows])
        if len(zs)*len(rows)*12>65535:
            raise ValueError('Subdivide the roof mesh before exporting 16-bit indices')
        name = side+' formed shoe'
        shoe = plate_mesh(model,'Rev 21 | '+name,rows*INCH+origin[0],zs*INCH,
                          heights*INCH,(heights+t)*INCH,mats['electric teal'])
        add(name,'shoulder shoe','electric teal',mesh=shoe,side=side)
        web_z = np.array([z-t/2,z+t/2])
        web_lo = heights[:,np.searchsorted(zs,web_z)]+t
        web_top = np.full_like(web_lo,y0-t)
        web = plate_mesh(model,'Rev 21 | '+side+' rail web',rows*INCH+origin[0],web_z*INCH,
                         web_lo*INCH,web_top*INCH,mats['electric teal'])
        add(side+' rail web','shoulder web','electric teal',mesh=web,side=side)
        add(side+' rail cap','shoulder cap','electric teal',
            block(a,b,y0-t,y0,z-width/2,z+width/2),side=side)

        # The new side webs meet the vertical plane of the retained lower chord.
        # At each tip, a deep triangle returns to the rail end, with no column below.
        def member(label,role,base,peak,half):
            span = top-y1
            dx = half*np.hypot(1,(peak-base)/span)
            poly = [[base-dx,y1],[base+dx,y1],[peak+dx,top],[peak-dx,top]]
            # Use the inboard part of the chord face. The folded stays occupy
            # the outer strip. A visible width is not a specified wall gauge.
            inside = z-sign*width/2
            faces = extrusion([[x,y,inside] for x,y in poly],[0,0,sign*cfg['webDisplayDepth']])
            add(side+' '+label,role,'electric lime',faces,side=side)
        for label,x,base in zip(('front','rear'),ends,stations[[0,-1]],strict=True):
            member(label+' end stile','end stile',x,x,width/2)
            member(label+' knee','cantilever knee',base,x,width/2)
            member(label+' rail upright','rail end upright',base,base,width/2)
        for bay,(l,h) in enumerate(zip(stations,stations[1:]),1):
            for hand,base in [('fore',l),('aft',h)]:
                member(f'bay {bay} {hand}','diagonal web',base,peaks[bay-1],width/2)

        # Inboard detail avoids the outboard folded wing hardware. No holes, pitch,
        # or rear bulbs are implied. Head symbols identify a candidate lap only.
        for k,x in enumerate(stations,1):
            w = gu['halfWidth']
            depth = gu['rise']
            face_z = z-sign*width/2
            profile = [(x-w,y0),(x+w,y0),(x+w,y1),(x+w*.48,y1+depth),
                       (x-w*.48,y1+depth),(x-w,y1)]
            add(f'{side} node {k} gusset','truss gusset','joint',
                extrusion([[u,y,face_z] for u,y in profile],[0,0,-sign*gu['displayThickness']]),side=side)
            caps = []
            for u,y in [(x-w/2,(y0+y1)/2),(x+w/2,(y0+y1)/2),
                        (x-depth*.45,y1+depth*.55),(x+depth*.45,y1+depth*.55)]:
                caps += round_part(np.array([u,y,face_z-sign*gu['displayThickness']]),[0,0,-sign],
                    [(0,symbol['radius']),(symbol['height']*.55,symbol['radius']),
                     (symbol['height'],symbol['radius']*.65)],12)
            add(f'{side} joint {k} symbols','rivet symbols','rivet',caps,
                side=side,symbolic=True,description='Frame concept only. No pattern, count, size or bow location specified.')

    scene['nodes'].append(len(nodes))
    nodes.append(dict(name='Rev 21 | Mild steel shoulder rail study',children=children))
    for key in ('corner_supports','bumper_returns','end_connection_design','cabin_station_design'):
        info.pop(key,None)
    summary = 'Two continuous shoulder rails under the side trusses. Both ends cantilever. No cabin or chassis posts.'
    info['Deck concept'] = summary
    info['Attachment study'] = cfg['status']
    info['seam_truss'] = dict(design=path,target_m=point((a+b)/2,(y0+top)/2,0))
    info['shoulder_rails'] = dict(design=path,status=cfg['status'],material=cfg['material'],
        ends_m=[point(x,0,0)[0] for x in (a,b)],axis_in=axis,rail_span_in=b-a,
        front_target_m=point((a+ends[0])/2,(top+y0)/2,-axis),
        rear_target_m=point((b+ends[1])/2,(top+y0)/2,axis),
        detail_target_m=point(stations[1],y0,axis),
        station_basis=cfg['basis'])
    doc['asset']['extras'].update(structural_geometry=path,structural_iteration=str(cfg['revision']),
        rear_roof_frame_status=cfg['status'],rear_roof_frame_method=summary,
        structural_variant='body-supported riveted shoulder study',structural_note=cfg['status'],
        roof_revision_note=summary,cabin_uprights=0)
