"""Reconstruct the fixed windshield on the already bowed, photo-registered Earl fascia."""
from collections import Counter
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_apertures import surface_fragments
from earl_photos import CONFIG, ROOT, atlas_uv
from earl_warning_lamps import FrontFace
from field10_assembly import new_mesh


# Outer weatherstrip, clockwise in pixels of the 1152 × 2048 front shop photo.
# The asymmetry at the sill and header follows the camera registration.
PERIMETER = np.array([[318.3,818.8], [864.,820.8], [877.5,1087.5], [302.5,1090.]])
GLASS_SETBACK = .004


def aperture(pixels):
    return {'surface':'front', 'projection':'uv',
            'polygon':atlas_uv(CONFIG['front'], np.asarray(pixels)).tolist()}


def divider_points(x):
    left_top, right_top, right_bottom, left_bottom = PERIMETER
    return [a+(b-a)*(x-a[0])/(b[0]-a[0])
            for a,b in [(left_top,right_top),(left_bottom,right_bottom)]]


def fixed_panes():
    top_left, top_right, bottom_right, bottom_left = PERIMETER
    lt, lb = divider_points(591.)
    rt, rb = divider_points(595.5)
    curb = np.array([top_left, lt, lb, bottom_left])
    driver = np.array([rt, top_right, bottom_right, rb])
    return (('curb',curb,curb+[[5.5,4.5],[-2.7,4.5],[-2.7,-5.],[5.5,-5.]]),
            ('driver',driver,driver+[[2.7,4.5],[-5.,4.5],[-5.,-5.],[2.7,-5.]])), [lt,rt,rb,lb]


def patch(model, polygons, outline, relief):
    """Clip the registered surface and retain each source facet's smooth normal and UV."""
    for _, face in surface_fragments(model, aperture(outline)):
        face = face.copy()
        face[:,:3] += face[:,3:6] * np.asarray(relief(face[:,6:8])).reshape(-1,1)
        polygons.append(face)


def primitive(model, polygons, material):
    vertices, indices = [], []
    for face in polygons:
        first = len(vertices)
        vertices.extend(face)
        for i in range(1,len(face)-1):
            a,b,c = face[[0,i,i+1],:3]
            if np.linalg.norm(np.cross(b-a,c-a)) > 1e-12:
                indices.extend((first, first+i, first+i+1))
    rows = np.asarray(vertices)
    return {'material':material, 'indices':model.accessor(indices,1,True),
            'attributes':{'POSITION':model.accessor(rows[:,:3].tolist(),3),
                          'NORMAL':model.accessor(rows[:,3:6].tolist(),3),
                          'TEXCOORD_0':model.accessor(rows[:,6:8].tolist(),2)}}


def seal(model, outer, inner):
    # A slightly raised rubber lip rolls down to the seated glass. Both
    # neighboring patches use identical sample depths at their shared edge.
    faces = []
    crest = .55*outer+.45*inner
    for rim, rim_depth, edge, edge_depth in [(outer,0.,crest,.005), (crest,.005,inner,-GLASS_SETBACK)]:
        for i in range(4):
            j = (i+1)%4
            band = np.array([rim[i],rim[j],edge[j],edge[i]])
            ring_uv = np.array(aperture(band)['polygon'])
            def depth(uv):
                def distance(p,q):
                    direction = q-p
                    return abs((uv-p) @ [-direction[1],direction[0]])/np.linalg.norm(direction)
                a,b = distance(*ring_uv[:2]), distance(*ring_uv[2:])
                return (rim_depth*b + edge_depth*a)/(a+b)
            patch(model, faces, band, depth)
    return faces


def mullion_solid(surface, depth):
    """Return the clipped front, recessed back, and reveal around its perimeter."""
    edges = {}
    solid = list(surface)
    for face in surface:
        back = face.copy()
        back[:,:3] -= depth*face[:,3:6]
        back[:,3:6] *= -1
        solid.append(back[::-1])
        for i, a in enumerate(face):
            j = (i+1)%len(face)
            key = tuple(sorted((tuple(a[:3].round(6)), tuple(face[j,:3].round(6)))))
            if key in edges:
                del edges[key]
            else:
                edges[key] = np.array([face[j],a,back[i],back[j]])
    for quad in edges.values():
        axis = np.cross(quad[1,:3]-quad[0,:3],quad[2,:3]-quad[0,:3])
        length = np.linalg.norm(axis)
        if length > 1e-12:
            quad[:,3:6] = axis/length
            solid.append(quad)
    return solid


def wiper(model, front, side, material):
    # The photo shows twin lower pivots, a parallel arm and a long blade.
    # Endpoints are traced in the original photo; cross sections are visual estimates.
    main, link, joint, link_joint, tip, heel = {
        'curb': [(438,1108),(449,1108),(554,963),(560,963),(569,878),(544,1009)],
        'driver': [(746,1108),(736,1108),(628,964),(623,965),(605,879),(641,1017)],
    }[side]
    vertices, triangles = [], []
    outward = np.array([-1.,0.,0.])

    def strip(start, finish, width, depth, standoff):
        center = np.array([front.sample(p) for p in np.linspace(start,finish,9)]) + standoff*outward
        tangent = np.gradient(center,axis=0)
        lateral = np.cross(outward, tangent)
        lateral /= np.linalg.norm(lateral,axis=1,keepdims=True)
        normal = np.cross(tangent,lateral)
        normal /= np.linalg.norm(normal,axis=1,keepdims=True)
        first = len(vertices)
        for p,r,n in zip(center,lateral,normal):
            vertices.extend(p + .5*(u*width*r+v*depth*n) for u,v in [(-1,-1),(1,-1),(1,1),(-1,1)])
        for k in range(len(center)-1):
            for i in range(4):
                a,b = first+4*k+i, first+4*k+(i+1)%4
                triangles.extend([(a,b,b+4),(a,b+4,a+4)])
        last = first+4*(len(center)-1)
        triangles.extend([(first,first+2,first+1),(first,first+3,first+2),
                          (last,last+1,last+2),(last,last+2,last+3)])
    strip(main,joint,.015,.010,.014)
    strip(link,link_joint,.008,.008,.013)
    strip(link_joint,joint,.014,.011,.013)
    strip(tip,heel,.009,.012,.002)
    name = f'Bus__Windshield wiper {side}'
    return new_mesh(model, name, vertices, triangles, material)


def install_windshield(model):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    front = FrontFace(model)

    def material(suffix, color, roughness):
        name = 'Workshop_bus_Window_windshield_'+suffix
        mat = {'name':name, 'doubleSided':True,
               'pbrMetallicRoughness':{'baseColorFactor':color,'metallicFactor':0.,'roughnessFactor':roughness}}
        if color[3] < 1:
            mat['alphaMode'] = 'BLEND'
        doc['materials'].append(mat)
        return len(doc['materials'])-1

    glass = material('glass',[.13,.20,.21,.31],.12)
    rubber = material('rubber',[.018,.021,.023,1.],.74)
    black = material('metal',[.037,.042,.046,1.],.51)

    def add(name, mesh, role):
        donor['children'].append(len(doc['nodes']))
        doc['nodes'].append({'name':name,'mesh':mesh,
                             'extras':{'road_retained':True,'windshield_role':role}})

    def add_patch(name, polygons, mat, role):
        mesh = len(doc['meshes'])
        doc['meshes'].append({'name':name,'primitives':[primitive(model,polygons,mat)]})
        add(name,mesh,role)

    panes, center = fixed_panes()
    for side, outer, inner in panes:
        pane = []
        patch(model, pane, inner, lambda uv: -GLASS_SETBACK)
        add_patch(f'Bus__Windshield {side} glass', pane, glass, 'fixed_glass')
        add_patch(f'Bus__Windshield {side} seal', seal(model,outer,inner), rubber, 'seal')
        add(f'Bus__Windshield wiper {side}', wiper(model,front,side,black), 'wiper')
    post = []
    patch(model,post,center,lambda uv: 0.)
    add_patch('Bus__Windshield center mullion', mullion_solid(post,.018), black, 'mullion')
    return [aperture(PERIMETER)]


def verify(model):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    nodes = {doc['nodes'][i]['name']:doc['nodes'][i] for i in donor['children']}
    roles = Counter(n.get('extras',{}).get('windshield_role') for n in nodes.values())
    assert [roles[k] for k in ['fixed_glass','seal','wiper','mullion']] == [2,2,2,1]
    fascia = nodes['Bus__Front fascia']
    assert aperture(PERIMETER) in fascia['extras']['aperture_cuts']
    prim, = doc['meshes'][fascia['mesh']]['primitives']
    fascia_uv = read_accessor(model,prim['attributes']['TEXCOORD_0'])
    face_tri = fascia_uv[read_accessor(model,prim['indices']).reshape(-1,3)]
    uv_to_pixel = np.array(CONFIG['atlasSize'])
    # Pick inside irregularly spaced triangle interiors to exclude any remaining
    # phototextured fascia behind either pane, including the bowed center.
    def contains(tri,p):
        origin, a, b = tri.transpose(1,0,2)
        basis = np.stack((a-origin,b-origin),axis=2)
        selected = abs(np.linalg.det(basis))>1e-12
        weights = np.einsum('nij,nj->ni', np.linalg.inv(basis[selected]), p-origin[selected])
        return np.any((weights.min(axis=1)>-1e-5) & (weights.sum(axis=1)<1+1e-5))

    animated = {c['target'].get('node') for a in doc.get('animations',[]) for c in a['channels']}
    for side, _, inner in fixed_panes()[0]:
        name = f'Bus__Windshield {side} glass'
        node = nodes[name]
        assert node['extras']['road_retained']
        assert all(i not in animated for i in donor['children'] if doc['nodes'][i]['name']==name)
        part, = doc['meshes'][node['mesh']]['primitives']
        material = doc['materials'][part['material']]
        assert material['alphaMode']=='BLEND' and material['doubleSided']
        assert 'baseColorTexture' not in material['pbrMetallicRoughness']
        uv = read_accessor(model,part['attributes']['TEXCOORD_0']).astype(float)
        tri = uv[read_accessor(model,part['indices']).reshape(-1,3)]
        tris = tri*uv_to_pixel
        edges = tris[:,1:]-tris[:,:1]
        area = abs(edges[:,0,0]*edges[:,1,1]-edges[:,0,1]*edges[:,1,0]).sum()/2
        expected = abs(inner[:,0] @ np.roll(inner[:,1],-1)-inner[:,1] @ np.roll(inner[:,0],-1))/2
        np.testing.assert_allclose(area,expected,atol=.15,rtol=0)
        for t in [.12,.48,.84]:
            for s in [.08,.46,.92]:
                top,bottom = (1-s)*inner[0]+s*inner[1],(1-s)*inner[3]+s*inner[2]
                probe = atlas_uv(CONFIG['front'],(1-t)*top+t*bottom)
                assert contains(tri,probe) and not contains(face_tri,probe)
        points = read_accessor(model,part['attributes']['POSITION'])
        plane = np.column_stack((points[:,1:],np.ones(len(points))))
        xfit = plane @ np.linalg.lstsq(plane,points[:,0],rcond=None)[0]
        assert np.ptp(points[:,0]-xfit) > .012, 'The windshield lost its compound bow'
    print('Verified two fixed curved windshield panes, a genuine aperture, two gaskets, center mullion and parked wipers.')


if __name__ == '__main__':
    Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    verify(Model(Path(sys.argv[1])))
