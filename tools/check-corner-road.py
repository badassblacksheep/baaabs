#!/usr/bin/env python3
"""Measure Earl travel configurations in a baked Rev14/15 GLB. Distances are inches.

World axes are glTF X aft, Y up, Z driver. Closed donor openings are the road
pose. Only the active scene and indexed, installed geometry enter the report.
"""
import argparse
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from itertools import product
import hashlib
import json
from pathlib import Path
import runpy
import struct
import sys
from types import SimpleNamespace

sys.dont_write_bytecode = True
import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix, transform_points
from seam_truss import obstructed

ROOT = Path(__file__).resolve().parents[1]
INCH = .0254
EPS = .0001  # inches. Ignore coincident bearing/contact faces.
SIGNS = np.array(list(product((-1, 1), repeat=3)))


def bounds(points):
    pts = points.reshape(-1, 3)
    return np.array([pts.min(0), pts.max(0)])


def union(boxes):
    return np.array([np.min([b[0] for b in boxes], 0), np.max([b[1] for b in boxes], 0)])


def gaps(a, b):
    """Nonnegative separating distances of the two axis-aligned projections."""
    return np.maximum(0., np.maximum(a[0]-b[1], b[0]-a[1]))


def box_matrix(box):
    m = np.diag([*(box[1]-box[0]), 1.])
    m[:3, 3] = box.mean(0)
    return m


def rotation(axis, angle):
    c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
    if axis == 'x':
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def around(origin, axis, degrees):
    r = rotation(axis, degrees)
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = r, origin-r@origin
    return m


def matrix_box(m):
    radii = np.abs(m[:3, :3]).sum(axis=1)/2
    return np.array([m[:3, 3]-radii, m[:3, 3]+radii])


@dataclass(eq=False)
class Part:
    name: str
    group: str
    meta: dict
    tris: np.ndarray
    materials: dict
    node_id: int
    pivot: str = ''

    def __post_init__(self):
        self.box = bounds(self.tris)
        self.tri_bounds = self.tris.min(1), self.tris.max(1)


def classify(name, e, donor):
    if donor:
        if name.startswith('Bus__Mirror ') and name.endswith((' housing', ' arm')):
            return 'mirrors'
        if e.get('field_role') == 'wheel' and 'observed_od_in' in e:
            return 'tires'
        return 'donor'
    pose, layer = e.get('floor_pose'), e.get('floor_layer')
    if layer == 'wing':
        return 'wings_'+str(pose)
    if pose == 'folded' and e.get('floor_role') == 'slide arm':
        return 'nested_slides'
    if e.get('road_retained') or pose == 'fixed':
        return 'fixed'
    if e.get('hoist_role') in ('seat','clamp','receiver_pin') or e.get('rack_role') in ('Lower receiver arm','Receiver brace'):
        return 'deck_side_mounts'
    return {'sound_mount':'gear_mounts', 'gen_mount':'gear_mounts',
            'sound':'audio', 'generator':'generator', 'exhaust':'exhaust',
            'poofer':'risers', 'equipment':'event_equipment'}.get(e.get('component'), 'removed')


def load_scene(path):
    raw = path.read_bytes()
    magic,version,length = struct.unpack_from('<4sII',raw)
    size,kind = struct.unpack_from('<I4s',raw,12)
    if (magic,version,length,kind)!=(b'glTF',2,len(raw),b'JSON'):
        raise ValueError('Expected a complete glTF 2 binary container')
    offset = 20+size
    n,tag = struct.unpack_from('<I4s',raw,offset)
    if tag!=b'BIN\x00' or offset+8+n!=len(raw):
        raise ValueError('Expected an embedded GLB binary buffer')
    model = SimpleNamespace(doc=json.loads(raw[20:offset]),bin=memoryview(raw)[offset+8:])
    return (*scene_parts(model),hashlib.sha256(raw).hexdigest())


def scene_parts(model):
    doc = model.doc
    parts, pivots = [], {}

    def visit(i, parent, donor, pivot):
        node = doc['nodes'][i]
        name = node.get('name', f'node {i}')
        e = node.get('extras', {})
        world = parent @ node_matrix(node)
        donor |= name == 'DONOR_BUS'
        motion = e.get('earlMotion', {})
        if motion.get('group') == 'entry':
            pivot = name
            pivots[name] = world.copy(), motion
        group = classify(name, e, donor)
        if 'mesh' in node and group != 'removed':
            mats = defaultdict(list)
            for p in doc['meshes'][node['mesh']]['primitives']:
                if p.get('mode', 4) != 4 or p.get('targets') or 'skin' in node:
                    raise ValueError(f'Expected rigid triangle mesh: {name}')
                vertices = transform_points(read_accessor(model, p['attributes']['POSITION']), world)/INCH
                idx = read_accessor(model, p['indices']).ravel() if 'indices' in p else np.arange(len(vertices))
                mat = doc['materials'][p['material']]['name']
                mats[mat].append(vertices[idx.reshape(-1, 3)])
            mats = {k:np.concatenate(v) for k,v in mats.items()}
            parts.append(Part(name, group, e, np.concatenate(list(mats.values())), mats, i, pivot))
        for j in node.get('children', []):
            visit(j, world, donor, pivot)
    for i in doc['scenes'][doc.get('scene', 0)]['nodes']:
        visit(i, np.eye(4), False, '')
    return parts, pivots, doc['asset'].get('extras', {}).get('model_revision')


def describe(parts):
    if not parts:
        return None
    b = union([p.box for p in parts])
    def names(end, axis):
        return sorted({p.name for p in parts if abs(p.box[end,axis]-b[end,axis]) < EPS})
    return dict(count=len(parts), curb_z=b[0,2], driver_z=b[1,2], width=b[1,2]-b[0,2],
                bottom=b[0,1], top=b[1,1], vertical_span=b[1,1]-b[0,1],
                limits=dict(curb=names(0,2), driver=names(1,2), bottom=names(0,1), top=names(1,1)))


@cache
def containment_test():
    return runpy.run_path(str(ROOT/'tools/check-panel-clearance.py'))['encloses']


def crosses_box(matrix, obstacle):
    # Shrink the solid on each face by EPS so a tangent receiver/bearing is allowed.
    inner = matrix.copy()
    inner[:3,:3] *= 1-2*EPS/np.linalg.norm(inner[:3,:3], axis=0)
    if obstructed(inner, obstacle.tris, obstacle.tri_bounds):
        return True
    b = matrix_box(inner)
    if np.all(obstacle.box[0]<b[0]) and np.all(obstacle.box[1]>b[1]):
        return containment_test()(obstacle.tris,inner[:3,3])
    return False


def ray_hits(origin, target, triangles):
    """Two-sided Möller–Trumbore test on a finite, open eye-to-glass segment."""
    d = target-origin
    a, b, c = triangles.transpose(1,0,2)
    ab, ac = b-a, c-a
    h = np.cross(d, ac)
    det = (ab*h).sum(1)
    inv = np.divide(1., det, out=np.zeros_like(det), where=abs(det)>1.e-9)
    offset = origin-a
    u = inv*(offset*h).sum(1)
    q = np.cross(offset, ab)
    v = inv*(q@d)
    t = inv*(ac*q).sum(1)
    return ((u>=0)&(v>=0)&(u+v<=1)&(t>1.e-6)&(t<1-1.e-6)).any()


def lens_targets(housing):
    """Use three disjoint vertical glass bands. Aim five rays at each actual pane."""
    lens, = [t for mat,t in housing.materials.items() if 'glass' in mat.lower()]
    intervals = sorted(zip(lens.min(1)[:,1], lens.max(1)[:,1], range(len(lens))))
    bands, top = [], -np.inf
    for lo, hi, i in intervals:
        if lo > top+EPS:
            bands.append([])
        bands[-1].append(i)
        top = max(top, hi)
    if len(bands) != 3:
        raise ValueError(f'Expected three separate lens surfaces on {housing.name}')
    for band, label in zip(bands, ('lower','middle','upper')):
        t = lens[band]
        xyz = t.reshape(-1,3)
        box = bounds(xyz)
        # Intersect lines parallel to X at center and four inset corners in elevation.
        for i,(u,v) in enumerate(((.5,.5),(.2,.2),(.2,.8),(.8,.2),(.8,.8))):
            yz = box[0,1:]+[v,u]*(box[1,1:]-box[0,1:])
            a,b,c = t.transpose(1,0,2)
            ab, ac = b-a, c-a
            det = ab[:,1]*ac[:,2]-ab[:,2]*ac[:,1]
            dy,dz = (yz-a[:,1:]).T
            s = np.divide(dy*ac[:,2]-dz*ac[:,1],det,out=np.full_like(det,-1.),where=abs(det)>1.e-9)
            h = np.divide(dz*ab[:,1]-dy*ab[:,2],det,out=np.full_like(det,-1.),where=abs(det)>1.e-9)
            ok = (s>=-1.e-8)&(h>=-1.e-8)&(s+h<=1+1.e-8)
            if not np.any(ok):
                raise ValueError(f'Missing {housing.name} {label} glass at selected ray')
            yield label, i, np.array([(a[:,0]+s*ab[:,0]+h*ac[:,0])[ok].max(), *yz])


def segment_box(origin, target, box):
    """Finite ray/slab test, including a zero direction component."""
    low, high = 0., 1.
    for a, d, lo, hi in zip(origin, target-origin, box[0], box[1]):
        if abs(d) < 1.e-12:
            if a < lo or a > hi:
                return False
        else:
            first, last = sorted(((lo-a)/d,(hi-a)/d))
            low, high = max(low,first), min(high,last)
            if high < low:
                return False
    return True


def wing_study(parts, step):
    event = [p for p in parts if p.group == 'wings_event']
    baked = [p for p in parts if p.group == 'wings_folded']
    faces = [p for p in event if p.meta['component'] == 'deck']
    if not faces or len(event) != len(baked):
        raise ValueError('Missing matching event/folded wing assemblies')
    pivots, derived, swept_boxes = {}, [], []
    for side in (-1,1):
        assembly = [p for p in event if p.box.mean(0)[2]*side > 0]
        b = union([p.box for p in assembly])
        pivots[side] = np.array([0.,b[0,1],b[int(side<0),2]])
        for p in assembly:
            # Every moving member in these exports is a full rectangular solid.
            box = box_matrix(p.box)
            corners = box[:3,3]+SIGNS*np.diag(box[:3,:3])/2
            actual = np.unique(p.tris.reshape(-1,3).round(6),axis=0)
            if len(actual)!=8 or max(np.linalg.norm(corners[:,None]-actual, axis=2).min(1)) > EPS:
                raise ValueError(f'Expected deployed rectangular wing member: {p.name}')
            local = corners-pivots[side]
            constant = np.zeros_like(local)+pivots[side]
            constant[:,0] += local[:,0]
            local[:,0] = 0.
            sine = np.column_stack((np.zeros(len(local)), -local[:,2], local[:,1]))
            swept_boxes.append(arc_bounds(local,sine,constant,0.,side*np.pi/2))
            m = around(pivots[side], 'x', side*90)
            derived.append(Part(p.name.replace(' | event',' | down trial'), 'down_trial', p.meta,
                                transform_points(p.tris,m), {}, p.node_id))
    # Identical part names occur at different stations. Compare the multiset including bounds.
    def signature(ps):
        return sorted((p.name.split(' | ')[0], *p.box.round(4).ravel()) for p in ps)
    down_matches = signature(derived) == signature(baked)
    event_heights = describe(faces)
    folded_heights = describe([p for p in baked if p.meta['component']=='deck'])
    orientation = ('down' if folded_heights['top'] < event_heights['top']-EPS else
                   'up' if folded_heights['top'] > event_heights['top']+EPS else 'undetermined')
    obstacles = [p for p in parts if p.group not in ('wings_folded','wings_event')]
    ob = np.array([p.box for p in obstacles])
    contacts = defaultdict(set)
    down_hits = []
    for angle in np.linspace(0,90,int(np.ceil(90/step))+1):
        for p in event:
            side = 1 if p.box.mean(0)[2]>0 else -1
            m = around(pivots[side],'x',side*angle) @ box_matrix(p.box)
            b = matrix_box(m)
            near = ((ob[:,0]<b[1]-EPS)&(ob[:,1]>b[0]+EPS)).all(1)
            for i in np.flatnonzero(near):
                other = obstacles[i]
                if crosses_box(m,other):
                    contacts[other.group,other.name].add(float(angle))
                    if angle==90:
                        down_hits.append(dict(wing=p.name,wing_node=p.node_id,obstacle=other.name,
                                              obstacle_node=other.node_id,group=other.group,
                                              aabb_overlap_xyz=(np.minimum(b[1],ob[i,1])-np.maximum(b[0],ob[i,0])).tolist()))
    swept = union(swept_boxes)
    body = describe([p for p in parts if p.group in ('donor','tires','mirrors')])
    return dict(swept_bounds_xyz=swept.tolist(),full_swept_width=swept[1,2]-swept[0,2],
                full_sweep_vertical_gap_above_donor=swept[0,1]-body['top'],highest_donor=body['limits']['top'],
                baked_orientation=orientation, rigid_down_matches_baked=down_matches,
                pivot_xyz={('driver' if s==1 else 'curb'):v.tolist() for s,v in pivots.items()},
                baked=describe(baked), deployed=describe(event), down=describe(derived),
                swept_contacts=[dict(group=g,obstacle=n,angles_deg=sorted(a)) for (g,n),a in sorted(contacts.items())],
                down_contacts=down_hits,
                method='0 = deployed. Positive degrees lower each complete leaf about its inferred inboard underside. '
                       'Triangle vs shrunken solid leaf boxes. Fixed bearing touch excluded. Endpoints and discrete intermediate '
                       'angles only. No modeled hinge articulation, latch compliance, or continuous clearance certification.'), derived


def box_part(name, box):
    corners = box.mean(0)+SIGNS*(box[1]-box[0])/2
    faces = []
    for axis in range(3):
        for side in (-1,1):
            ids = np.flatnonzero(SIGNS[:,axis]==side)
            faces.extend([ids[[0,1,3]],ids[[0,3,2]]])
    return Part(name,'trial',{},corners[faces],{},-1)


def front_trials(parts):
    """Two test coupons positioned relative to the actual front bumper."""
    bumper, = [p for p in parts if p.name=='Bus__Front bumper']
    front = bumper.box[0,0]-1.43
    floor = min(p.box[0,1] for p in parts if p.meta.get('floor_layer')=='deck' and p.meta.get('component')=='deck')
    result = {}
    for label,radius in [('inset front face',40.),('outer corner wrap',48.)]:
        posts = []
        for s,side in ((1,'driver'),(-1,'curb')):
            for name,x,z in [('front return',.25,radius-2),('short side leg',1.25,radius-.25)]:
                box = np.sort([[front,8,s*z],[front+x,floor,s*radius]],axis=0)
                posts.append(box_part(f'{label} {side} {name}',box))
        result[label] = posts
    return result


def is_corner(p):
    return ('corner' in p.meta.get('floor_layer','').lower() or
            'corner' in p.name.lower() and ('15' in p.name or p.meta.get('floor_role') == 'portal') or
            p.meta.get('floor_layer')=='front portal')


def nominal_eye(parts, offset):
    cushion, = [p for p in parts if p.name=='Bus__Driver seat cushion']
    eye = cushion.box.mean(0)
    eye[1] = cushion.box[1,1]
    return eye + offset


def glass_ray(eye, target, parts):
    interposed = []
    for p in parts:
        if segment_box(eye,target,p.box):
            for mat, tris in p.materials.items():
                if mat in ('Workshop_bus_Window_windshield_glass','Workshop_bus_DJ_Glazing','Workshop_bus_Entry_glass'):
                    continue
                if ray_hits(eye,target,tris):
                    interposed.append(p.name)
                    break
    return sorted(set(interposed))


def aabb_distances(lo, hi, other):
    delta = np.maximum(0,np.maximum(lo-other[1],other[0]-hi))
    return np.linalg.norm(delta,axis=-1)


def nearest_surface(parts, target):
    ranked = sorted(parts,key=lambda p:np.linalg.norm(gaps(p.box,target.box)))
    best, winner = np.inf, None
    for p in ranked:
        if np.linalg.norm(gaps(p.box,target.box)) >= best:
            break
        distance = closest_surfaces(p,target)
        if distance < best:
            best, winner = distance,p.name
    return dict(distance=best,part=winner)


def mirror_motion(posts, mirror, origin, degrees):
    """Continuous yaw sensitivity. Bound each triangle over each yaw interval by
    the box of its two endpoints expanded by the maximum circular-arc sagitta.
    """
    xyz = mirror.tris
    radius = np.linalg.norm((xyz-origin)[:,:,[0,2]],axis=2).max()
    all_lo = np.concatenate([p.tri_bounds[0] for p in posts])
    all_hi = np.concatenate([p.tri_bounds[1] for p in posts])
    angles = np.linspace(-degrees,degrees,max(1,int(np.ceil(degrees)))+1)
    sagitta = radius*(1-np.cos(np.deg2rad(angles[1]-angles[0])/2))
    best = np.inf
    last = transform_points(xyz,around(origin,'y',angles[0]))
    for deg in angles[1:]:
        cur = transform_points(xyz,around(origin,'y',deg))
        lo = np.minimum(cur.min(1),last.min(1))-[sagitta,0,sagitta]
        hi = np.maximum(cur.max(1),last.max(1))+[sagitta,0,sagitta]
        # Only triangles near the entire rotating mirror can govern the minimum.
        outer = np.array([lo.min(0),hi.max(0)])
        order = np.argsort(aabb_distances(all_lo,all_hi,outer))
        for i in order:
            rect = np.array([all_lo[i],all_hi[i]])
            if np.linalg.norm(gaps(outer,rect)) >= best:
                break
            best = min(best,aabb_distances(lo,hi,rect).min())
        last = cur
    return best


def yaw_contact_samples(posts,mirror,origin,degrees):
    """Resolve inconclusive swept bounds at discrete poses of the rigid arm trial."""
    hits = []
    for deg in np.linspace(-degrees,degrees,max(1,int(np.ceil(2*degrees)))+1):
        tris = transform_points(mirror.tris,around(origin,'y',deg))
        trial = Part(mirror.name,'yaw trial',{},tris,{},mirror.node_id)
        near = [p for p in posts if np.all(gaps(p.box,trial.box)<EPS)]
        if near and nearest_surface(near,trial)['distance'] < EPS:
            hits.append(float(deg))
    return hits


def arc_extrema(a,b,origin,start,end):
    """Bounds of origin + a cos(t) + b sin(t), coordinate by coordinate."""
    low,high = sorted((start,end))
    extrema = [a*np.cos(t)+b*np.sin(t)+origin for t in (low,high)]
    theta = np.arctan2(b,a)
    for n in (-2,-1,0,1,2):
        t = theta+n*np.pi
        extrema.append(np.where((t>=low)&(t<=high),a*np.cos(t)+b*np.sin(t)+origin,extrema[0]))
    return np.min(extrema,axis=0),np.max(extrema,axis=0)


def arc_bounds(a,b,origin,start,end):
    low,high = arc_extrema(a,b,origin,start,end)
    return np.stack((low.min(0),high.max(0)))


def entry_sweep(parts, pivots):
    # In local hinge space the extrema of x/z = a*cos(t)+b*sin(t) occur at
    # endpoints or a stationary angle. This covers the full continuous swing.
    leaves, swept_triangles = [], []
    for key,(w,motion) in pivots.items():
        if not np.allclose(motion['axis'],[0,1,0]):
            raise ValueError(f'Unexpected door hinge axis: {key}')
        pts = np.concatenate([p.tris.reshape(-1,3) for p in parts if p.pivot==key])
        w = w.copy()
        w[:3,3] /= INCH
        local = transform_points(pts,np.linalg.inv(w))
        a = w[:3,0]*local[:,0,None]+w[:3,2]*local[:,2,None]
        b = w[:3,0]*local[:,2,None]-w[:3,2]*local[:,0,None]
        origin = w[:3,3]+local[:,1,None]*w[:3,1]
        end = motion['angle']
        opened = a*np.cos(end)+b*np.sin(end)+origin
        low,high = arc_extrema(a,b,origin,0.,end)
        swept_triangles.append(np.stack((low.reshape(-1,3,3).min(1),high.reshape(-1,3,3).max(1)),axis=1))
        leaves.append((key,arc_bounds(a,b,origin,0.,end),bounds(opened),np.rad2deg(end)))
    if len(leaves)!=2:
        raise ValueError('Expected both moving door leaves')
    leaves.sort()
    return union([v[1] for v in leaves]), np.concatenate(swept_triangles), dict(open_width=leaves[1][2][0,0]-leaves[0][2][1,0],
                leaves=[dict(pivot=n,swept_xyz=b.tolist(),angle_deg=a) for n,b,_,a in leaves])


def body_corner_at_height(fascia,height,side):
    """Outermost point on the actual front fascia cut by the horizontal plane."""
    a = fascia.tris.reshape(-1,3)
    b = np.roll(fascia.tris,-1,axis=1).reshape(-1,3)
    keep = ((a[:,1]-height)*(b[:,1]-height)<=0)&(abs(a[:,1]-b[:,1])>1.e-10)
    a,b = a[keep],b[keep]
    if not len(a):
        raise ValueError('Header section misses the installed front fascia')
    pts = a+(b-a)*((height-a[:,1])/(b[:,1]-a[:,1]))[:,None]
    return pts[np.argmax(side*pts[:,2])]


def header_templates(parts,arm,root,root_box,side):
    fascia, = [p for p in parts if p.name=='Bus__Front fascia']
    bumper, = [p for p in parts if p.name=='Bus__Front bumper']
    corner = body_corner_at_height(fascia,root[1],side)
    x,_,z = corner
    radius = side*z
    # The source has a 12-sided cap, seven boot transitions through station
    # t=.27, then the smooth elbow. The contact cap alone is the fixed footprint.
    if len(arm.tris)!=336:
        raise ValueError(f'Review mirror boot segmentation for {arm.name}')
    boot_end = 12+7*24
    regions = {name:Part(name,'mirror region',{},tri,{},arm.node_id) for name,tri in
               [('mount contact cap',arm.tris[:12]),('molded boot',arm.tris[12:boot_end]),
                ('forward arm',arm.tris[boot_end:])]}
    templates = []
    for leg in (1.,2.):
        width = .25
        inside_run = leg - width
        lo,hi = root_box[:,1]
        # Same inside heel and vertical band for both templates. Legs run aft
        # on the side and inboard on the front; thickness lies outside the heel.
        bs = [np.sort([[x-width,lo,side*(radius-inside_run)],[x,hi,side*(radius+width)]],axis=0),
              np.sort([[x,lo,side*radius],[x+inside_run,hi,side*(radius+width)]],axis=0)]
        coupon = [box_part(name,b) for name,b in zip(('front leg','side leg'),bs)]
        contacts = {}
        for name,region in regions.items():
            fit = nearest_surface(coupon,region)
            contacts[name] = dict(surface_gap=fit['distance'],leg=fit['part'],
                                  enters_template=any(crosses_box(box_matrix(p.box),region) for p in coupon))
        body_hits = sorted({q.name for p in coupon for q in parts if q.group=='donor' and
                            np.all(gaps(p.box,q.box)==0) and crosses_box(box_matrix(p.box),q)})
        templates.append(dict(leg=leg,inside_run=inside_run,wall=width,boxes_xyz=[b.tolist() for b in bs],
                              cap_fore_aft_gap=root_box[0,0]-(x+inside_run),regions=contacts,donor_crossings=body_hits))
    return dict(body_corner_xyz=corner.tolist(),bumper_nose_x=bumper.box[0,0],
                header_aft_of_bumper=x-bumper.box[0,0],cap_edge_aft_of_header=root_box[0,0]-x,
                cap_edge_aft_of_bumper=root_box[0,0]-bumper.box[0,0],root_center_aft_of_header=root[0]-x,
                corner_at_boot_band_edges=[body_corner_at_height(fascia,y,side).tolist() for y in root_box[:,1]],
                templates=templates, basis='Front fascia outer edge at boot center elevation. Quarter-inch wall; '
                '1 and 2 inch nominal outside legs from equal inside heel, axis-aligned 90 degree coupons through the boot height. '
                'No allowance for curved skin, bedding, bracket removal, wrench access or dimensional tolerance. '
                'Boot location inherited; photo registration fitted the head position. Owner reports 1-2 inches at actual body corner. '
                'The owner estimate and wheelbase-scale photo do not locate the concealed forward edge of the boot.')


def mirror_study(parts, pivots, offset, adjustment):
    mirrors = [p for p in parts if p.group=='mirrors']
    front = [p for p in parts if is_corner(p) and p.box.mean(0)[0]<0]
    trials = front_trials(parts)
    layouts = {'installed front supports':front, **trials}
    eye = nominal_eye(parts, offset)
    door, door_tris, door_info = entry_sweep(parts,pivots)

    def door_gap(p):
        # Each door triangle's box encloses the continuous arc, including the
        # between-frame extremum. Compare with individual stationary triangles.
        return min(aabb_distances(*p.tri_bounds,box).min() for box in door_tris)

    sight, physical = {}, {}
    for side,number in [('driver',-1),('curb',1)]:
        arm, = [p for p in mirrors if p.name==f'Bus__Mirror {number} arm']
        head, = [p for p in mirrors if p.name==f'Bus__Mirror {number} housing']
        # The first and last twelve triangles are the molded arm's end-cap fans.
        # Identify their common physical vertices, independent of node transforms.
        def cap(tris):
            pts,counts = np.unique(tris.reshape(-1,3).round(6),axis=0,return_counts=True)
            if len(pts)!=13 or counts.max()!=12:
                raise ValueError(f'Unrecognized mirror end-cap geometry on {arm.name}')
            return pts[counts.argmax()], bounds(pts)
        root, root_box = cap(arm.tris[:12])
        neck, _ = cap(arm.tris[-12:])
        xyz = np.concatenate((arm.tris,head.tris)).reshape(-1,3)
        # Conservative bound for any yaw up to +/- adjustment about a vertical
        # trial axis. The model supplies no actual detents, yaw/pitch or stops.
        yaw_r = np.linalg.norm((xyz-root)[:,[0,2]],axis=1).max()
        head_r = np.linalg.norm((head.tris.reshape(-1,3)-neck)[:,[0,2]],axis=1).max()
        mult = 2*np.sin(np.deg2rad(adjustment)/2)
        physical[side] = dict(arm_xyz=arm.box.tolist(),housing_xyz=head.box.tolist(),
            root_xyz=root.tolist(),root_footprint_xyz=root_box.tolist(),neck_xyz=neck.tolist(),
            root_to_neck_xyz=(neck-root).tolist(), root_to_neck_chord=np.linalg.norm(neck-root),
            assumed_yaw_deg=adjustment, head_yaw_displacement_bound=head_r*mult,
            whole_arm_yaw_displacement_bound=yaw_r*mult,
            door_to_arm_axis_gaps=gaps(door,arm.box).tolist(),door_to_housing_axis_gaps=gaps(door,head.box).tolist(),
            door_to_arm_clearance_bound=door_gap(arm),door_to_housing_clearance_bound=door_gap(head))
        physical[side]['body_corner_templates'] = header_templates(parts,arm,root,root_box,-number)
        targets = list(lens_targets(head))
        base = [p for p in parts if p.group in ('donor','mirrors','fixed') and p is not head]
        # Include the target mirror's opaque body for self-occlusion. Suppress only
        # its glass surface at the target; adjacent glass panes can also be checked.
        base.append(head)
        rays = []
        for lens, i, target in targets:
            blocked = glass_ray(eye,target,base)
            d = target-eye
            rays.append(dict(lens=lens,sample=i,target_xyz=target.tolist(),distance=np.linalg.norm(d),
                             yaw_from_forward_deg=np.rad2deg(np.arctan2(d[2],-d[0])),
                             elevation_deg=np.rad2deg(np.arctan2(d[1],np.hypot(d[0],d[2]))),
                             interposed=blocked,
                             steel_hits={k:[p.name for p in ps if segment_box(eye,target,p.box) and ray_hits(eye,target,p.tris)]
                                         for k,ps in layouts.items()}))
        sight[side] = rays
    comparisons = {}
    obstacles = [p for p in parts if p.group in ('donor','mirrors','fixed','tires')]
    for label,posts in layouts.items():
        if not posts:
            continue
        door_clearance,_,closest = min((door_gap(p),i,p) for i,p in enumerate(posts))
        row = dict(mirror_gaps={},
                   door_gap_lower_bound=door_clearance,
                   nearest_door_part=closest.name,
                   steel_hits_by_side={k:sum(bool(r['steel_hits'][label]) for r in rs) for k,rs in sight.items()})
        for side,number in [('driver',-1),('curb',1)]:
            arm, = [p for p in mirrors if p.name==f'Bus__Mirror {number} arm']
            head, = [p for p in mirrors if p.name==f'Bus__Mirror {number} housing']
            root = np.array(physical[side]['root_xyz'])
            neck = np.array(physical[side]['neck_xyz'])
            root_box = np.array(physical[side]['root_footprint_xyz'])
            arm_gap = nearest_surface(posts,arm)
            head_gap = nearest_surface(posts,head)
            row['mirror_gaps'][side] = dict(arm=arm_gap,housing=head_gap,
                root_axes=[dict(part=p.name,gap_xyz=gaps(p.box,root_box).tolist())
                           for p in posts if p.box.mean(0)[2]*root[2]>0],
                head_only_yaw_clearance_bound=min(arm_gap['distance'],mirror_motion(posts,head,neck,adjustment)),
                whole_arm_yaw_clearance_bound=min(mirror_motion(posts,arm,root,adjustment),
                                                  mirror_motion(posts,head,root,adjustment)))
            g = row['mirror_gaps'][side]
            if g['whole_arm_yaw_clearance_bound']<=EPS:
                g['whole_arm_yaw_sampled_contacts_deg'] = {p.name:yaw_contact_samples(posts,p,root,adjustment) for p in (arm,head)}
        # Eight independent eye-box corners, +-2 inches along each axis. Counts
        # describe candidate steel alone; body/trim hits at the nominal eye are separate.
        eye_box = []
        for delta in 2*SIGNS:
            shifted = eye+delta
            counts = {}
            for side,rays in sight.items():
                count = 0
                for ray in rays:
                    target = np.array(ray['target_xyz'])
                    count += any(segment_box(shifted,target,p.box) and ray_hits(shifted,target,p.tris) for p in posts)
                counts[side] = count
            eye_box.append(dict(delta_xyz=delta.tolist(),steel_hits=counts))
        row['eye_box_corners'] = eye_box
        if label in trials:
            row['trial_bounds_xyz'] = {p.name:p.box.tolist() for p in posts}
            row['obstructions'] = sorted({q.name for p in posts for q in obstacles
                if np.all(gaps(p.box,q.box)==0.) and crosses_box(box_matrix(p.box),q)})
        comparisons[label] = row
    templates = {s:info.pop('body_corner_templates') for s,info in physical.items()}
    coupons = [trial for info in templates.values() for trial in info['templates']]
    template_counts = {k:sum(t['regions'][k]['enters_template'] for t in coupons) for k in coupons[0]['regions']}
    return dict(header_templates=templates,header_template_count=len(coupons),
        header_template_intrusions=template_counts,eye_xyz=eye.tolist(),eye_offset_xyz_from_seat_top=list(offset),door=door_info,
        door_swept_xyz=door.tolist(), mirrors=physical, glass_rays=sight, layouts=comparisons,
        limitations='Single assumed seated eye. Sample 0 is pane center, four more per pane. Optical coverage behind Earl, '
                    'camera depth, seat suspension, head movement, glass adjustment and mechanical stops need field checks. '
                    'Trial angled pieces omit fasteners and joints. Static mirror distances use triangle surfaces. Continuous yaw and door lower bounds use swept triangle boxes. '
                    'The door bound encloses both moving leaves throughout their full sweep. A zero bound is inconclusive.')


def closest_surfaces(a,b):
    """Triangle-surface distance. Test face projections, edge pairs and piercing
    edges; a whole-object bounding-box overlap alone does not establish contact.
    """
    best = np.linalg.norm(a.tris[0,0]-b.tris[0,0])
    lo,hi = b.tri_bounds
    for t in a.tris:
        d = np.maximum(0,np.maximum(lo-t.max(0),t.min(0)-hi))
        u = b.tris[(d*d).sum(1)<best*best]
        if not len(u):
            continue
        def dot(v,w):
            return (v*w).sum(-1)
        def divide(v,w):
            return np.divide(v,w,out=np.zeros_like(v+w),where=np.abs(w)>1.e-18)
        for f,g in ((t[None],u),(u,t[None])):
            ea,eb = f[:,1]-f[:,0], f[:,2]-f[:,0]
            n = np.cross(ea,eb)
            n2 = dot(n,n)
            def inside(point):
                v = point-f[:,0]
                return ((dot(np.cross(v,eb),n)>=-1.e-9)&(dot(np.cross(ea,v),n)>=-1.e-9)&
                        (dot(np.cross(f[:,2]-f[:,1],point-f[:,1]),n)>=-1.e-9)&(n2>1.e-16))
            for j in range(3):
                a0,a1 = g[:,j],g[:,(j+1)%3]
                h0,h1 = dot(a0-f[:,0],n),dot(a1-f[:,0],n)
                ok = inside(a0)
                if ok.any():
                    best = min(best,np.sqrt(divide(h0*h0,n2)[ok].min()))
                fct = divide(h0,h0-h1)
                if ((h0*h1<0)&inside(a0+fct[:,None]*(a1-a0))).any():
                    return 0.
        for i,j in product(range(3), repeat=2):
            p,q = t[i],u[:,j]
            v,w = t[(i+1)%3]-p,u[:,(j+1)%3]-q
            r = p-q
            vv,ww,vw = dot(v,v),dot(w,w),dot(v,w)
            vr,wr = dot(v,r),dot(w,r)
            den = vv*ww-vw*vw
            s = divide(vw*wr-ww*vr,den).clip(0,1)
            h = divide(vw*s+wr,ww).clip(0,1)
            s = divide(vw*h-vr,np.broadcast_to(vv,len(u))).clip(0,1)
            diff = r+s[:,None]*v-h[:,None]*w
            best = min(best,np.sqrt(dot(diff,diff).min()))
        if best < 1.e-9:
            return 0.
    return best


def keeper_width(pose, wing, structure, extra):
    # Two hypothetical radial protrusions, outside the folded package or left
    # on the hinge line after detachment. These are explicit assumptions only.
    if pose=='down':
        low,high = wing['down']['curb_z'],wing['down']['driver_z']
    else:
        low,high = wing['pivot_xyz']['curb'][2],wing['pivot_xyz']['driver'][2]
    return max(structure['driver_z'],high+extra)-min(structure['curb_z'],low-extra)


def summarize(parts, wing, down, keeper):
    groups = defaultdict(list)
    for p in parts:
        groups[p.group].append(p)
    base = ['donor','tires','fixed','nested_slides']
    fits = [p for p in parts if is_corner(p)]
    reports = []
    for name,retain in [('gear and mounts removed',[]),
                        ('deck-side fittings only',['deck_side_mounts']),
                        ('empty audio and generator mounts',['deck_side_mounts','gear_mounts']),
                        ('audio and generator with exhaust',['deck_side_mounts','gear_mounts','audio','generator','exhaust']),
                        ('all modeled external gear incl. totes and risers',['deck_side_mounts','gear_mounts','audio','generator','exhaust',
                                                                            'event_equipment','risers'])]:
        installed = [p for key in base+retain for p in groups[key]]
        for pose,leaves in [('detached',[]),('down',down)]:
            structural = describe(installed+leaves)
            whole = describe(installed+leaves+groups['mirrors'])
            clear = describe([p for p in installed+leaves if p.group!='tires'])
            running = describe([p for p in installed+leaves if p.meta.get('field_role')!='wheel'])
            addition = describe([p for p in installed+leaves if p.group not in ('donor','tires')])
            relevant = set(base+retain+['mirrors'])
            hits = sorted({h['obstacle'] for h in wing['down_contacts'] if h['group'] in relevant}) if leaves else []
            travel_hits = [h for h in wing['swept_contacts'] if h['group'] in relevant] if leaves else []
            status = ('wings off vehicle' if not leaves else 'blocked at down endpoint' if hits else
                      'down endpoint clear; sampled swing obstructed' if travel_hits else 'no sampled interference')
            reports.append(dict(gear=name,wings=pose,status=status,without_exterior_mirrors=structural,
                                physical=whole,non_tire_clearance=clear['bottom'],non_tire_parts=clear['limits']['bottom'],
                                non_wheel_clearance=running['bottom'],non_wheel_parts=running['limits']['bottom'],
                                added_hardware_clearance=addition['bottom'],added_low_parts=addition['limits']['bottom'],
                                assumed_keeper_width_without_mirrors=keeper_width(pose,wing,structural,keeper),
                                down_obstructions=hits,first_sampled_obstruction_deg=min(
                                    (min(h['angles_deg']) for h in travel_hits),default=None)))
    categories = {k:describe(v) for k,v in groups.items()}
    categories.update(corner_structure=describe(fits),earl_without_mirrors=describe(groups['donor']+groups['tires']),
                      earl_non_wheel=describe([p for p in groups['donor'] if p.meta.get('field_role')!='wheel']))
    # Include every retained node, not just parts whose names contain "bolt".
    inventory = [dict(name=p.name,node=p.node_id,group=p.group,
                      role=p.meta.get('floor_role') or p.meta.get('rack_role') or p.meta.get('hoist_role'),
                      bounds_xyz=p.box.tolist()) for p in parts if p.group!='wings_event']
    return categories,inventory,reports


def rounded(v):
    if isinstance(v,dict):
        return {k:rounded(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)):
        return [rounded(x) for x in v]
    if isinstance(v,(np.floating,float)):
        return round(float(v),5)
    return v


def report(path,step,offset,adjustment,keeper):
    parts,pivots,rev,sha = load_scene(path)
    wing,down = wing_study(parts,step)
    categories,inventory,cases = summarize(parts,wing,down,keeper)
    corners = defaultdict(list)
    for p in parts:
        if p.meta.get('floor_layer')=='corner supports':
            corners[p.meta['end']+' '+p.meta['side']].append(p)
    if str(rev)=='15' and set(corners)!={'front driver','front passenger','rear driver','rear passenger'}:
        raise ValueError('Expected all four installed Rev15 corner assemblies')
    assemblies = {}
    for corner,ps in corners.items():
        posts = [p for p in ps if p.meta['floor_role']=='corner angle post']
        if len(posts)!=1:
            raise ValueError(f'Expected one separate post at {corner}')
        hardware = [p for p in ps if any(k in p.name.lower().replace('bolt-on','') for k in ('bolt','nut','washer','screw','pin','keeper'))]
        end,side = corner.split()
        bumper, = [p for p in parts if p.name=='Bus__'+end.title()+' bumper']
        end_index = int(end=='rear')
        lateral_index = int(side=='driver')
        post = posts[0].box
        inset = abs(post[end_index,0]-bumper.box[end_index,0])
        outside = abs(post[lateral_index,2])-abs(bumper.box[lateral_index,2])
        assemblies[corner] = dict(baked_heel_inset_from_bumper=inset, baked_heel_beyond_bumper_side=outside,
                                  post=describe(posts),with_fittings=describe(ps),names=[p.name for p in ps],
                                  separate_fastener_nodes=[p.name for p in hardware])
    m = mirror_study(parts,pivots,offset,adjustment)
    return rounded(dict(model=str(path),sha256=sha,revision=rev,units='inches; X aft, Y above model ground, Z toward driver',
        groups=categories,corner_assemblies=assemblies,scenarios=cases,wing=wing,mirror_and_entry=m,inventory=inventory,
        assumptions=[
            'Owner reports both one-piece stock mirror arms mounted flush at the upper windshield/header corners. '
            'Both roots stay occupied, including when the mirror glass is adjusted.',
            'Static modeled surfaces. Width is max Z minus min Z; top and bottom are measured above model ground Y=0. '
            'Exterior mirrors are separated solely for width accounting. Tire rubber is omitted only from the non-tire clearance.',
            'Detached removes all leaf skins and ribs. Fixed receivers, hangers, lock pins, and telescopes nested in sleeves stay. '
            'Removed loads are off the exterior. Plywood core and its permanent frame remain installed.',
            'Deck-side fittings sensitivity keeps generator bearer seats, cheeks and receiver pins plus the lower audio receiver arms '
            'and braces. It assumes those can stay separately; actual demounting boundaries need verification.',
            'Empty mounts includes all modeled sound shelves/cradles and generator hoist, pins and through-beams. '
            'Loaded cases include the concept exhaust outlet. Event shell, head, stairs, guards and extended arms/saddles come off.',
            f'Unmodeled keeper sensitivity adds {keeper:g} in per side to the folded outer wing faces or bare hinge lines. '
            'Keeper heights, hinge knuckles, latch heads, as-built fasteners, tolerances, movement and load deflection are unknown.',
            'Keep both OEM mirrors at their header mounts. Use physical clearance for travel and verify seated rearward vision, '
            'mirror adjustment, door travel and forward sightlines on Earl before selecting the forward return.']))


def display(r):
    print(f"Rev {r['revision']}  {r['model']}  SHA256 {r['sha256']}\n{r['units']}")
    print("Gear / wings                                  width    mirrors on    height    non-tire gap    added gap")
    for c in r['scenarios']:
        print(f"{c['gear']} / {c['wings']}:  {c['without_exterior_mirrors']['width']:.3f}  "
              f"{c['physical']['width']:.3f}  {c['physical']['top']:.3f}  {c['non_tire_clearance']:.3f}  "
              f"{c['added_hardware_clearance']:.3f}   {c['status']}")
    w = r['wing']
    print(f"Baked wing pose: {w['baked_orientation']}; rigid downward rotation matches exported fold: "
          f"{w['rigid_down_matches_baked']}. Folded bottom/top {w['baked']['bottom']:.3f}/{w['baked']['top']:.3f}.")
    print(f"Continuous wing sweep spans {w['full_swept_width']:.3f}; the lowest wing stays "
          f"{w['full_sweep_vertical_gap_above_donor']:.3f} above the donor's highest mesh.")
    for h in w['swept_contacts']:
        a = h['angles_deg']
        print(f"  {h['obstacle']}: first/last sampled contact {a[0]:g}/{a[-1]:g} deg")
    m = r['mirror_and_entry']
    print(f"Keep both mirrors. Assumed eye {m['eye_xyz']}; fully open modeled entrance {m['door']['open_width']:.2f} in.")
    for k,v in m['layouts'].items():
        print(f"  {k}: entrance sweep gap >= {v['door_gap_lower_bound']:.3f}; "
              f"added steel intercepts {v['steel_hits_by_side']} of 15 rays per side.")
        for side,g in v['mirror_gaps'].items():
            print(f"    {side}: stock arm {g['arm']['distance']:.3f}, housing {g['housing']['distance']:.3f}, "
                  f"assumed whole-arm yaw clearance >= {g['whole_arm_yaw_clearance_bound']:.3f}.")
        if 'obstructions' in v:
            print(f"    Static mesh crossings: {', '.join(v['obstructions']) or 'none'}")
    for s,rays in m['glass_rays'].items():
        center = [q for q in rays if q['sample']==0]
        info = m['header_templates'][s]
        print(f"  {s} cap edge aft of local header {info['cap_edge_aft_of_header']:.3f}; "
              f"aft of bumper {info['cap_edge_aft_of_bumper']:.3f}.")
        for trial in info['templates']:
            regions = ', '.join(k for k,g in trial['regions'].items() if g['enters_template'])
            print(f"    {trial['leg']:g}-in template: cap axial margin {trial['cap_fore_aft_gap']:.3f}; "
                  f"mirror region intrusions: {regions or 'none'}; skin/trim: {', '.join(trial['donor_crossings']) or 'clear'}.")
        print(f"  {s} lower/middle/upper eye distances: "+', '.join(f"{q['distance']:.2f}" for q in center))
    print("Use --json for the named extrema, measured geometry, contact pairs, and mirror/door clearances.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',nargs='?',type=Path,help='installed detailed Earl GLB (default: active release)')
    parser.add_argument('--json',action='store_true',help='print the complete machine-readable report')
    parser.add_argument('--step-deg',type=float,default=1.,help='maximum wing sweep step (default 1 degree)')
    parser.add_argument('--eye-offset-in',nargs=3,type=float,default=(0.,30.,0.),metavar=('AFT','UP','DRIVER'),
                        help='eye offsets from cushion top center, inches (default 0 30 0)')
    parser.add_argument('--adjustment-deg',type=float,default=10.,help='hypothetical mirror yaw about neck or boot')
    parser.add_argument('--keeper-in',type=float,default=0.,help='assumed lateral keeper projection on each side')
    args = parser.parse_args()
    if not (0<args.step_deg<=90 and 0<=args.adjustment_deg<=180 and np.isfinite(args.keeper_in)
            and args.keeper_in>=0 and np.isfinite(args.eye_offset_in).all()):
        parser.error('require 0 < step <= 90, 0 <= adjustment <= 180, finite eye offsets and nonnegative finite keeper')
    assets = ROOT/'site/assets'
    path = args.model or assets/'models'/json.loads((assets/'vehicle-release.json').read_text())['glb']
    if not path.is_file():
        parser.error(f'Missing GLB {path}. For the baseline, pass ../earl-end-channels/site/assets/models/baaabs-earl-iteration14.glb')
    result = report(path,args.step_deg,args.eye_offset_in,args.adjustment_deg,args.keeper_in)
    if args.json:
        print(json.dumps(result,indent=2,allow_nan=False))
    else:
        display(result)


if __name__=='__main__':
    main()
