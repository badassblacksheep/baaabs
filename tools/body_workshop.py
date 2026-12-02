"""Workshop appearance, review volumes and finite mesh crossings for the body study."""
import runpy

import numpy as np
from dj_booth import read_accessor
from dj_panel_layout import node_matrix, transform_points
from panel_patterns import flat, inward_distances, points
from skirt_fit import DESIGN
from survey_fit import ROOT, SOURCE


def world_meshes(model):
    doc = model.doc
    def visit(i, parent):
        node = doc['nodes'][i]
        world = parent @ node_matrix(node)
        if 'mesh' in node:
            yield node, world
        for child in node.get('children', []):
            yield from visit(child, world)
    for root in doc['scenes'][doc.get('scene',0)]['nodes']:
        yield from visit(root,np.eye(4))


def surfaces(model, node, world):
    for primitive in model.doc['meshes'][node['mesh']]['primitives']:
        vertices = transform_points(read_accessor(model, primitive['attributes']['POSITION']), world)
        triangles = read_accessor(model,primitive['indices']).reshape(-1,3)
        yield primitive, vertices[triangles]


def exhausts(model):
    items = {i['side']:i for i in DESIGN['exhausts']}
    found = set()
    for node,world in world_meshes(model):
        if node.get('extras',{}).get('component') != 'poofer':
            continue
        mesh = list(surfaces(model,node,world))
        triangles = np.concatenate([tri for _,tri in mesh])
        side = 'Driver' if triangles[:,:,2].mean() > 0 else 'Passenger'
        if side in found:
            raise ValueError('Duplicate exterior pipe on '+side)
        found.add(side)
        yield items[side], node, mesh, triangles
    if found != items.keys():
        raise ValueError('Missing exterior pipe geometry')


def inside_interval(outline, segment):
    dist = inward_distances(np.array(outline), segment)
    lo,hi = 0.,1.
    for a,b in dist:
        if max(a,b) < 0:
            return None
        if min(a,b) < 0:
            u = a/(a-b)
            if a < 0:
                lo = max(lo,u)
            else:
                hi = min(hi,u)
    return (lo,hi) if hi-lo>1e-8 else None


def crossings(triangles, panel):
    # A finite triangle cut by a plane yields a segment. Keep the part that
    # lands inside the sheet boundary and exclude existing openings.
    normal, center = np.array(panel['normal']), panel['origin_m']
    distances = (triangles-center) @ normal
    result = []
    for i in np.flatnonzero((distances.min(axis=1)<0) & (distances.max(axis=1)>0)):
        tri, ds = triangles[i], distances[i]
        hits = []
        for a,b,da,db in zip(tri,np.roll(tri,-1,axis=0),ds,np.roll(ds,-1)):
            if abs(da)<1e-10:
                hits.append(a)
            elif da*db<0:
                hits.append(a + (b-a)*da/(da-db))
        if len(hits)!=2:
            continue
        seg = flat(panel,np.array(hits))
        extent = inside_interval(panel['flat_vertices_m'],seg)
        if not extent:
            continue
        intervals = [extent]
        for hole in panel['flat_holes_m']:
            cut = inside_interval(hole,seg)
            if cut:
                intervals = [(a,b) for l,h in intervals for a,b in [(l,min(h,cut[0])),(max(l,cut[1]),h)] if b>a]
        for l,h in intervals:
            result.append(points([seg[0]+t*(seg[1]-seg[0]) for t in (l,h)]))
    return result


def review_items(panels):
    model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model'](SOURCE)
    items = []
    for item,_,_,tris in exhausts(model):
        cloud = tris.reshape(-1,3)
        lo,hi = cloud.min(0),cloud.max(0)
        entry = dict(item, target_gltf_m=((lo+hi)/2).tolist(), span_m=float(np.linalg.norm(hi-lo)), contacts=[])
        # Transform Y-up glTF to the register's Z-up world coordinates.
        tri = tris[:,:,[0,2,1]] * [1,-1,1]
        for panel in panels:
            if panel['side'] != item['side']:
                continue
            segments = crossings(tri,panel)
            if segments:
                panel.setdefault('mesh_crossings',[]).append(dict(item=item['id'],segments=segments))
                entry['contacts'].append(panel['id'])
        items.append(entry)
    return items


def install_display(model):
    doc = model.doc
    for item,node,mesh,_ in exhausts(model):
        mat = len(doc['materials'])
        doc['materials'].append(dict(name='Workshop_equipment_Chrome_'+item['id'],
                                     pbrMetallicRoughness=DESIGN['chrome'],doubleSided=True))
        node['extras']['register_component'] = item['component']
        for primitive,_ in mesh:
            primitive['material'] = mat

    # Ghost the volumes occupied by the existing equipment for enclosure review.
    # The open meshes are annotations and carry no support or installation details.
    zones = {}
    for node,world in world_meshes(model):
        side = node.get('extras',{}).get('display_tote')
        if node['name'].endswith('_accumulator_envelope'):
            side = node['name'].split('_')[0]
        if side:
            for _,tri in surfaces(model,node,world):
                zones.setdefault(side,[]).append(tri.reshape(-1,3))
    material = len(doc['materials'])
    doc['materials'].append(dict(name='Workshop_equipment_Enclosure_review',alphaMode='BLEND',doubleSided=True,
        pbrMetallicRoughness=dict(baseColorFactor=[.12,.75,.83,.16],metallicFactor=0,roughnessFactor=1)))
    scene = doc['scenes'][doc.get('scene',0)]
    for side,clouds in zones.items():
        cloud = np.vstack(clouds)
        lo,hi = cloud.min(0),cloud.max(0)
        corners = [[x,y,z] for y in (lo[1],hi[1]) for x,z in
                   [(lo[0],lo[2]),(lo[0],hi[2]),(hi[0],hi[2]),(hi[0],lo[2])]]
        faces = [v for a in range(4) for b in [(a+1)%4] for v in [a,b,b+4,a,b+4,a+4]]
        name = side+' enclosure space · review volume'
        index = model.mesh(name,corners,faces,material)
        doc['nodes'][index]['extras'] = dict(component='review_volume',purpose='Existing equipment envelope; support design pending')
        scene['nodes'].append(index)
