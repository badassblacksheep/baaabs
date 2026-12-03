"""Fit Earl's four blacked-out warning lamps to the photographed front-cap mesh."""
import copy
import json

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix, transform_points
from earl_photos import CONFIG as PHOTOS, ROOT, atlas_uv

DESIGN = json.loads((ROOT/'reference/donor-bus/2007-thomas-hdx/shop-2026-12-03/warning-lamps.json').read_text())


def unit(v):
    return v/np.linalg.norm(v)


class FrontFace:
    """Back-project a photographed landmark onto the active, already-fitted fascia."""

    def __init__(self, model):
        doc = model.doc
        fascia = next(n for n in doc['nodes'] if n['name'] == 'Bus__Front fascia')
        part, = [p for p in doc['meshes'][fascia['mesh']]['primitives']
                 if doc['materials'][p['material']]['name'] == 'Workshop_bus_Shop_photographs']
        faces = read_accessor(model, part['indices']).reshape(-1, 3)
        self.material = part['material']
        self.points = transform_points(read_accessor(model,part['attributes']['POSITION']), node_matrix(fascia))[faces]
        self.uv = read_accessor(model,part['attributes']['TEXCOORD_0']).astype(float)[faces]
        a, b, c = self.uv.transpose(1,0,2)
        self.origins = a
        self.basis = np.stack((b-a,c-a), axis=2)
        self.valid = np.abs(np.linalg.det(self.basis)) > 1e-14
        self.inverse = np.linalg.inv(self.basis[self.valid])

    def sample(self, pixel):
        photo_uv = atlas_uv(PHOTOS['front'], np.asarray(pixel))
        ab = np.einsum('ijk,ik->ij', self.inverse, photo_uv-self.origins[self.valid])
        weights = np.column_stack((1-ab.sum(axis=1),ab))
        hit = np.argmax(np.min(weights,axis=1))
        if np.min(weights[hit]) < -1e-6:
            raise ValueError(f'Warning lamp landmark outside front fascia: {pixel}')
        return weights[hit] @ self.points[self.valid][hit]

    def fit(self, center):
        x, y = np.asarray(center,dtype=float)
        # Sample over the mount footprint to average the neighboring face facets.
        span = DESIGN['bezelDiameterPx']/4
        right = unit(self.sample([x+span,y])-self.sample([x-span,y]))
        vertical = self.sample([x,y-span])-self.sample([x,y+span])
        normal = unit(np.cross(right,vertical))
        if normal[0] >= 0:
            raise ValueError('Front warning lamp points into the cab')
        return self.sample(center), np.stack((right,np.cross(normal,right),normal))

    def backing(self, model, landmark, origin, normal, material):
        # The photograph already depicts the projecting visor. Replace its
        # footprint on the fixed cab with a sliver of adjacent photographed
        # cap paint, so orbiting the physical hood never reveals a second hood.
        cx, cy, rx, ry, shear = landmark['silhouettePx']
        theta = np.linspace(0,2*np.pi,41)[:-1]
        ring = np.array([cx+rx*np.cos(theta)+shear*np.sin(theta), cy+ry*np.sin(theta)]).T
        photo = PHOTOS['front']
        pixels = self.uv*np.array(PHOTOS['atlasSize'])-photo['atlasOrigin']+photo['cropXYWH'][:2]
        relevant = np.all((pixels.max(axis=1)>=ring.min(axis=0)) & (pixels.min(axis=1)<=ring.max(axis=0)),axis=1)
        outline_edges = np.roll(ring,-1,axis=0)-ring
        inward = np.column_stack((-outline_edges[:,1],outline_edges[:,0]))
        verts, uv, faces = [], [], []
        for corners, xyz in zip(pixels[relevant], self.points[relevant]):
            # Clip individual fitted face triangles, preserving curved joins
            # exactly. Just above the original mesh to avoid depth fighting.
            basis = (corners[1:]-corners[:1]).T
            if abs(np.linalg.det(basis)) < 1e-8:
                continue
            poly = corners
            for a,side in zip(ring,inward):
                distance = (poly-a) @ side
                if np.all(distance>=0):
                    continue
                clipped = []
                for j,d in enumerate(distance):
                    k = (j+1)%len(poly)
                    if d >= 0:
                        clipped.append(poly[j])
                    if (d>=0) != (distance[k]>=0):
                        clipped.append(poly[j]+(poly[k]-poly[j])*(d/(d-distance[k])))
                poly = np.asarray(clipped)
                if len(poly)<3:
                    break
            if len(poly)<3:
                continue
            bary = np.linalg.solve(basis,(poly-corners[0]).T).T
            offset = len(verts)
            verts.extend(xyz[0]+bary@(xyz[1:]-xyz[0])-origin + .0003*normal)
            source = poly.copy()
            source[:,0] = landmark['cleanColumnPx'] + .04*(source[:,0]-cx)
            uv.extend(atlas_uv(photo,source))
            faces.extend((offset,offset+j,offset+j+1) for j in range(1,len(poly)-1))
        return {'attributes': {'POSITION': model.accessor(np.asarray(verts).tolist(),3),
                               'NORMAL': model.accessor(np.tile(normal,(len(verts),1)).tolist(),3),
                               'TEXCOORD_0': model.accessor(np.asarray(uv).tolist(),2)},
                'indices':model.accessor(np.ravel(faces).tolist(),1,True),'material':material}

    def back_distances(self, points, normal):
        """Project each back-rim vertex onto the fascia along the lamp axis."""
        a, b, c = self.points.transpose(1,0,2)
        edges = np.stack((b-a,c-a,np.broadcast_to(-normal,a.shape)),axis=2)
        valid = abs(np.linalg.det(edges)) > 1e-12
        inverse = np.linalg.inv(edges[valid])
        basis = a[valid]
        depths = []
        for point in points:
            u,v,t = np.einsum('ijk,ik->ij',inverse,point-basis).T
            hits = t[(u >= -1e-6) & (v >= -1e-6) & (u+v <= 1+1e-6)]
            if not len(hits):
                raise ValueError('Warning lamp bezel extends outside the front fascia')
            depths.append(hits[np.argmin(abs(hits))])
        return np.asarray(depths)


class Surface:
    """Join profile rings while keeping a distinct normal at each formed edge."""

    def __init__(self):
        self.vertices, self.faces = [], []

    def strip(self, a, b, closed=True, reverse=False):
        start = len(self.vertices)
        self.vertices.extend(a)
        self.vertices.extend(b)
        n = len(a)
        for i in range(n if closed else n-1):
            j = (i+1)%n
            for tri in ((i,j,j+n),(i,j+n,i+n)):
                self.faces.append(tuple(start+k for k in (tri[::-1] if reverse else tri)))

    def cap(self, rim, tip):
        start = len(self.vertices)
        self.vertices.extend(rim)
        self.vertices.append(tip)
        n = len(rim)
        self.faces.extend((start+i,start+(i+1)%n,start+n) for i in range(n))

    def primitive(self, model, material):
        pts, faces = np.asarray(self.vertices), np.array(self.faces)
        a, b, c = pts[faces].transpose(1,0,2)
        fn = np.cross(b-a,c-a)
        normals = np.zeros_like(pts)
        for corner in faces.T:
            np.add.at(normals,corner,fn)
        normals /= np.linalg.norm(normals,axis=1,keepdims=True)
        return {'attributes': {'POSITION': model.accessor(pts.tolist(),3),
                               'NORMAL': model.accessor(normals.tolist(),3)},
                'indices': model.accessor(faces.ravel().tolist(),1,True), 'material':material}


def lamp_mesh(model, face, center, radius, materials):
    origin, axes = face.fit(center)
    normal = axes[2]
    def ring(angle, r, depth):
        return (np.column_stack((r*np.cos(angle),r*np.sin(angle),np.broadcast_to(depth,len(angle))))
                @ axes)
    def back(angle,r):
        flat = ring(angle,r,0)
        return face.back_distances(origin+flat,normal)
    angle = np.arange(64) * (2*np.pi/64)
    lens_radius = radius*DESIGN['lensDiameterFraction']
    seat = back(angle,radius)
    rim_z = seat.max()+DESIGN['bezelDepthM']
    bezel, lens, hood = Surface(), Surface(), Surface()
    bezel.strip(ring(angle,radius,seat),ring(angle,radius,rim_z))
    bezel.strip(ring(angle,radius,rim_z),ring(angle,lens_radius,rim_z+0.001))
    # A shallow convex dark lens catches a reflection on its otherwise unlit face.
    lens_rim = ring(angle,lens_radius,rim_z+0.001)
    for fraction in (0.75,0.45,0.18):
        next_rim = ring(angle,lens_radius*fraction,rim_z+0.001+DESIGN['lensRiseM']*(1-fraction**2))
        lens.strip(lens_rim,next_rim)
        lens_rim = next_rim
    lens.cap(lens_rim,normal*(rim_z+0.001+DESIGN['lensRiseM']))

    half = np.deg2rad(DESIGN['visorArcDegrees']/2)
    arch = np.linspace(np.pi/2-half,np.pi/2+half,37)
    inside = radius+0.001
    thickness = DESIGN['visorMetalM']
    # At the crown the visor projects furthest. Its lower wings taper back
    # beside the bezel, leaving the entire underside open.
    forward = rim_z+DESIGN['visorProjectionM']*(.18+.82*np.maximum(0,np.sin(arch)))
    rear = back(arch,inside)
    outer0,outer1 = ring(arch,inside+thickness,rear),ring(arch,inside+thickness,forward)
    inner0,inner1 = ring(arch,inside,rear),ring(arch,inside,forward)
    hood.strip(outer0,outer1,closed=False)
    hood.strip(inner0,inner1,closed=False,reverse=True)
    hood.strip(outer1,inner1,closed=False)
    hood.strip(inner0,outer0,closed=False)
    # Close only the two cut ends of the visor wall.
    hood.strip([outer0[0],outer1[0]],[inner0[0],inner1[0]],closed=False)
    hood.strip([outer0[-1],outer1[-1]],[inner0[-1],inner1[-1]],closed=False,reverse=True)
    parts = [surface.primitive(model,materials[role])
             for role,surface in [('bezel',bezel),('lens',lens),('visor',hood)]]
    return origin, normal, parts


def install_warning_lamps(model):
    doc = model.doc
    face = FrontFace(model)
    positions = DESIGN['landmarks']
    offset = np.array([DESIGN['bezelDiameterPx']/2,0])
    radii = []
    for item in positions:
        center = np.asarray(item['centerPx'])
        radii.append(np.linalg.norm(face.sample(center+offset)-face.sample(center-offset))/2)
    radius = float(np.median(radii))
    materials = {}
    for role, color, roughness in [
        ('bezel',[.008,.009,.011],.82), ('lens',[.008,.011,.015],.38), ('visor',[.016,.019,.023],.57)
    ]:
        materials[role] = len(doc['materials'])
        doc['materials'].append({'name':'Workshop_bus_Warning_'+role,'pbrMetallicRoughness':{
            'baseColorFactor':[*color,1.],'roughnessFactor':roughness,'metallicFactor':.0}})
    cap_paint = copy.deepcopy(doc['materials'][face.material])
    cap_paint['name'] = 'Workshop_bus_Warning_cap_paint'
    materials['backing'] = len(doc['materials'])
    doc['materials'].append(cap_paint)
    donor = next(n for n in doc['nodes'] if n['name'] == 'DONOR_BUS')
    for item in positions:
        name = 'Bus__Front warning lamp '+item['position']
        origin, normal, parts = lamp_mesh(model,face,item['centerPx'],radius,materials)
        parts.append(face.backing(model,item,origin,normal,materials['backing']))
        mesh = len(doc['meshes'])
        doc['meshes'].append({'name':name,'primitives':parts})
        donor['children'].append(len(doc['nodes']))
        doc['nodes'].append({'name':name,'translation':origin.tolist(),'mesh':mesh,
                             'extras':{'road_retained':True,'warning_lamp':item['position'],
                                       'photo_center_px':item['centerPx'],'bezel_radius_m':radius,
                                       'outward_normal':normal.tolist()}})
