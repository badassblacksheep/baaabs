"""Earl's glazed curb entrance, outward-opening leaves and recessed stepwell.

Morton auction 4108380 photos 01/02 register the jambs, single panes, black
kick plates, steps and grab rails. Thomas HDX Operator's Manual TBB 61500716
pp. 6.1–2 gives the clear opening and closing sequence. The frame width, post
position, step rise/run and hinge offsets are photo fits to the active donor.
"""
import math

import numpy as np

from dj_booth import add_material, block, read_accessor
from dj_panel_layout import node_matrix, transform_points
from field10 import INCH, rail
from field10_assembly import new_mesh


OPEN_CLEAR = 28.5 * .0254
LEAF_DEPTH = .030
PIVOT_INSET = .041
FRAME_WIDTH = OPEN_CLEAR + LEAF_DEPTH + 2 * PIVOT_INSET


def tube(path, radius):
    """Sweep a round grab rail along its centerline, including both returns."""
    points = np.asarray(path)
    rings = []
    for i, p in enumerate(points):
        along = points[min(i+1, len(points)-1)] - points[max(i-1, 0)]
        along /= np.linalg.norm(along)
        # Most of the rail runs in the YZ plane. Use a nonparallel reference
        # on the short X-directed mounting returns.
        ref = [1., 0., 0.] if abs(along[0]) < .9 else [0., 0., 1.]
        v = np.cross(along, ref)
        v /= np.linalg.norm(v)
        u = np.cross(v, along)
        if rings:
            # Maintain a common clocking through the swept bends and returns.
            shift = rings[-1][0] - points[i-1]
            u = shift - (shift @ along) * along
            if np.linalg.norm(u) > 1e-6:
                u /= np.linalg.norm(u)
                v = np.cross(along, u)
            else:
                u = np.cross(v, along)
        rings.append([p + radius*(math.cos(j*math.tau/12)*u + math.sin(j*math.tau/12)*v)
                      for j in range(12)])
    faces = [rings[0][::-1], rings[-1]]
    for a, b in zip(rings, rings[1:]):
        faces.extend([a[i], a[(i+1)%12], b[(i+1)%12], b[i]] for i in range(12))
    return faces


def install_entry_door(model, cabin):
    doc, nodes = model.doc, model.doc['nodes']
    donor = next(n for n in nodes if n['name'] == 'DONOR_BUS')
    by_name = {n['name']:n for n in nodes if n.get('name','').startswith('Bus__')}

    def world(node, primitive):
        return transform_points(read_accessor(model, primitive['attributes']['POSITION']), node_matrix(node))

    # The straight jambs are set behind the bowed fascia and ahead of the
    # wheelhouse. Fully open, the forward leaf clears Earl's curb-side mirror.
    bumper = by_name['Bus__Front bumper']
    nose = world(bumper, doc['meshes'][bumper['mesh']]['primitives'][0])[:,0].min()
    front = float(nose + .266)
    back = front + FRAME_WIDTH
    sill, head, hinge_z = .385, 2.556, -1.194
    skin_01 = ['Bus__Curb lower skin 01', 'Bus__Curb glazing band 01']
    for name in skin_01:
        node = by_name[name]
        for prim in doc['meshes'][node['mesh']]['primitives']:
            uv = read_accessor(model, prim['attributes']['TEXCOORD_0']).astype(float)
            x = world(node,prim)[:,0]
            # The source image looks down the curb side. Trace the yellow
            # A-post over its height so the remaining curved nose return samples
            # the jamb/fascia side of the old photograph, even at the sill.
            jamb_u = (461. - .033*(uv[:,1]*1800.-1344.))/1600.
            registered_u = jamb_u - (x-front)*.050
            fade = np.clip((front+.44-x)/.21, 0., 1.)
            uv[:,0] += fade*(registered_u - uv[:,0])
            prim['attributes']['TEXCOORD_0'] = model.accessor(uv.tolist(),2)

    materials = {}
    for label, rgba, rough, metal in [
        ('jamb', [.056,.066,.068,1], .65, .35),
        ('leaf', [.036,.045,.049,1], .54, .50),
        ('gasket', [.012,.016,.017,1], .91, .03),
        ('glass', [.20,.34,.34,.32], .18, .10),
        ('rubber', [.054,.058,.055,1], .91, .02),
        ('aluminum', [.46,.47,.46,1], .52, .66),
        ('steel', [.16,.18,.18,1], .61, .45),
        ('trim', [.23,.245,.235,1], .83, .05),
        ('paint', [.82,.38,.045,1], .51, .23),
    ]:
        materials[label] = add_material(model, 'Workshop_bus_Entry_'+label, rgba, rough, metal)

    def part(label, faces, finish, parent=donor):
        vertices, triangles = [], []
        for face in faces:
            offset=len(vertices)
            vertices.extend(face)
            triangles.extend((offset,offset+i,offset+i+1) for i in range(1,len(face)-1))
        name = 'Bus__Entrance '+label
        mesh = new_mesh(model, name, vertices, triangles, materials[finish])
        parent['children'].append(len(nodes))
        nodes.append({'name':name, 'mesh':mesh, 'extras':{'road_retained':True}})

    # Replace the slanted photograph above the leaves with a real painted
    # header. Its upper edge follows the surveyed donor's curved roof gutter.
    rim = []
    for name in ['Bus__Curb glazing band 01','Bus__Curb glazing band 02']:
        node = by_name[name]
        p = world(node, doc['meshes'][node['mesh']]['primitives'][0])
        rim.extend(p[p[:,1]>2.52])
    rim = np.unique(np.round(rim, 7), axis=0)
    xs = np.unique(np.r_[front, rim[(rim[:,0]>front)&(rim[:,0]<back),0], back])
    roofline = np.column_stack([xs, np.interp(xs,rim[:,0],rim[:,1]), np.interp(xs,rim[:,0],rim[:,2])])
    part('painted header', [[(a[0],head,hinge_z-.012), (a[0],a[1],a[2]),
                             (b[0],b[1],b[2]), (b[0],head,hinge_z-.012)]
                            for a,b in zip(roofline,roofline[1:])], 'paint')
    jamb = .022
    frame = block(front,front+jamb,sill,head,-1.222,-1.157)
    frame += block(back-jamb,back,sill,head,-1.222,-1.157)
    frame += block(front+jamb,back-jamb,head-.036,head,-1.215,-1.136)
    frame += block(front+jamb,back-jamb,sill,sill+.020,-1.218,-1.157)
    part('fixed jamb and stops', frame, 'jamb')

    mid = (front+back)/2
    for label, sign, pivot, timing in [
        ('front', 1, front+PIVOT_INSET, [0.,.9]),
        ('rear', -1, back-PIVOT_INSET, [.1,1.]),
    ]:
        hinge = {'name':'Bus__Entrance '+label+' leaf pivot', 'children':[],
                 'translation':[pivot, sill+.022, hinge_z],
                 'extras':{'road_retained':True, 'earlMotion':{
                     'group':'entry', 'axis':[0,1,0], 'angle':sign*math.pi/2, 'range':timing}}}
        donor['children'].append(len(nodes))
        nodes.append(hinge)
        span = abs(mid-pivot)-.0015
        height = head-.041-hinge['translation'][1]
        def piece(a,b,y0,y1,d0,d1):
            return block(*sorted((sign*a,sign*b)),y0,y1,d0,d1)
        half_d = LEAF_DEPTH/2
        # Black aluminum extrusion and short recessed kick plate per photo 01.
        outer = piece(-.008,.027,0,height,-half_d,half_d)
        outer += piece(span-.036,span-.006,0,height,-half_d,half_d)
        outer += piece(.027,span-.036,height-.045,height,-half_d,half_d)
        outer += piece(.027,span-.036,0,.050,-half_d,half_d)
        outer += piece(.027,span-.036,.050,.181,-.010,.010)
        outer += piece(.027,span-.036,.181,.208,-half_d,half_d)
        part(label+' leaf extrusion and kick plate', outer, 'leaf', hinge)
        gasket = piece(.027,.037,.208,height-.045,-.011,.011)
        gasket += piece(span-.046,span-.036,.208,height-.045,-.011,.011)
        gasket += piece(.037,span-.046,.208,.219,-.011,.011)
        gasket += piece(.037,span-.046,height-.055,height-.045,-.011,.011)
        gasket += piece(span-.006,span,0,height,-.010,.010)
        part(label+' glazing and meeting seals', gasket,'gasket',hinge)
        # One unbroken, double-sided pane; a transparent box would stack two
        # shaded surfaces on this narrow sightline.
        left,right = sorted((sign*.037, sign*(span-.046)))
        part(label+' tall glass', [[(left,.219,-.001), (left,height-.055,-.001),
                                    (right,height-.055,-.001), (right,.219,-.001)]], 'glass', hinge)

    # The three lower treads stay outboard of the rail. Only the landing
    # crosses its upper flange, then meets the edge of the cut cabin floor.
    xa, xb = front+.025, back-.025
    floor = by_name['Bus__Underside']
    landing_y = float(world(floor,doc['meshes'][floor['mesh']]['primitives'][0])[:,1].max())
    y = np.linspace(sill+.031,landing_y,4)
    riser_depth = .010
    rail_outer = -rail('front')[0] / 2
    last_riser = rail_outer - cabin['upperRiserToRailGapIn'] * INCH - riser_depth
    z = np.r_[np.linspace(-1.195, last_riser, len(y)), -.273]
    treads, risers, nosings, cheeks = [], [], [], []
    for i,level in enumerate(y):
        treads += block(xa,xb,level-.018,level,z[i],z[i+1])
        # Rib profiles sit just behind each bright leading edge.
        for groove in np.arange(z[i]+.052,z[i+1]-.009,.026):
            treads += block(xa+.004,xb-.004,level,level+.002,groove,groove+.004)
        nosings += block(xa,xb,level-.009,level+.0024,z[i]-.002,z[i]+.040)
        if i:
            risers += block(xa,xb,y[i-1]-.016,level-.009,z[i],z[i]+riser_depth)
        for x in (xa-.008,xb):
            cheeks += block(x,x+.008,level-.022,landing_y+.105,z[i],z[i+1])
    part('ribbed step treads and landing', treads,'rubber')
    part('step risers', risers,'aluminum')
    part('step nosings', nosings,'aluminum')
    part('stairwell side sheets', cheeks,'steel')
    # Both rails mount on the stairwell walls and rise toward the cabin.
    for label, wall, inward in [('forward',xa,1), ('aft',xb,-1)]:
        x = wall+inward*.042
        path = [(wall,.68,-.987), (x,.68,-.987), (x,.686,-.972),
                (x,.701,-.963), (x,1.191,-.951), (x,1.243,-.932),
                (x,1.288,-.891), (x,1.584,-.520), (x,1.614,-.480),
                (x,1.618,-.450), (x,1.606,-.431), (x,1.58,-.425),
                (x,1.195,-.425), (wall,1.195,-.425)]
        part(label+' grab rail',tube(path,.014),'aluminum')
    # The opposite photographed skin is double-sided. Through the open
    # doorway one sees the gray inner cab and the stepwell-side dash return
    # (auction 02/03). Stop below the driver's low sliding window sill.
    cab_front, cab_division = nose+.18, nose+.782
    liner = block(cab_front,cab_division,landing_y,1.742,1.09,1.105)
    liner += block(cab_division,back+1.45,landing_y,1.89,1.09,1.105)
    liner += block(cab_front,cab_division,1.704,1.742,.975,1.09)
    part('opposite cab inner kick panel', liner, 'trim')
    # Extrude the sloping molded panel along X, between the stepwell and
    # windshield. The front side is under the windshield's lower gasket.
    dash = [(1.135,-1.137),(1.30,-1.137),(1.325,-1.11),(1.331,-1.07),
            (1.40,-.84),(1.436,-.75),(1.442,-.65),(1.442,-.34),(1.135,-.34)]
    front_ring = [(cab_front,y0,z0) for y0,z0 in dash]
    back_ring = [(front+.021,y0,z0) for y0,z0 in dash]
    # Side profile has one shallow concavity. The middle point lies in its
    # kernel; a fan from there triangulates the two caps without overshoot.
    faces = []
    for i in range(len(dash)):
        j = (i+1)%len(dash)
        faces += [[(cab_front,1.245,-.71),front_ring[i],front_ring[j]],
                  [(front+.021,1.245,-.71),back_ring[j],back_ring[i]],
                  [front_ring[i],back_ring[i],back_ring[j],front_ring[j]]]
    part('molded front stepwell return', faces, 'trim')
    scene = doc['scenes'][doc.get('scene',0)]
    scene.setdefault('extras',{})['entry_door'] = {
        'target_m':[mid,1.41,-1.16], 'open_clear_m':OPEN_CLEAR,
        'section_target_m':[mid, float((y[0]+landing_y)/2), float((z[0]+z[-1])/2)],
        'source':'Thomas HDX operator manual 6.1; Morton 4108380 photos 01 and 02',
        'fit':'Frame, hinges and stair dimensions photo-fitted to donor nose and cabin floor.'}
    return [('curb',front,back,sill,2.75), ('floor',xa-.008,xb+.008,z[0],z[-1])]
