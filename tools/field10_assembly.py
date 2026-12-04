"""Install the measured chassis sections, tire envelopes and exterior roof seams in Earl."""
import re

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix, transform_points
from field10 import CONFIG, SURVEY, INCH, rail, reading, seams
from survey_deck import mesh_bounds, set_matrix


def flat_primitive(model, vertices, triangles, material):
    # Duplicate face corners for crisp folds on the roof and channel edges.
    faces = np.asarray(vertices)[np.asarray(triangles)]
    normals = np.cross(faces[:,1]-faces[:,0], faces[:,2]-faces[:,0])
    lengths = np.linalg.norm(normals,axis=1)
    keep = lengths > 1e-12
    faces, normals = faces[keep], normals[keep]/lengths[keep,None]
    attrs = {'POSITION':model.accessor(faces.reshape(-1,3).tolist(),3),
             'NORMAL':model.accessor(np.repeat(normals,3,axis=0).tolist(),3)}
    # The lightweight renderers also use the index accessor.
    return {'attributes':attrs, 'indices':model.accessor(list(range(len(faces)*3)),1,True), 'material':material}


def new_mesh(model, name, vertices, triangles, material):
    prim = flat_primitive(model, vertices, triangles, material)
    meshes = model.doc['meshes']
    meshes.append({'name':name,'primitives':[prim]})
    return len(meshes)-1


def install_field_fit(model):
    doc = model.doc
    nodes = doc['nodes']
    scene = doc['scenes'][doc.get('scene',0)]
    bus = next(n for n in nodes if n['name']=='DONOR_BUS')
    def material(name, rgb):
        mats = doc['materials']
        mats.append({'name':name, 'doubleSided':True,
                     'pbrMetallicRoughness':{'baseColorFactor':[*rgb,1],'metallicFactor':.36,'roughnessFactor':.7}})
        return len(mats)-1

    def add(name, mesh, **meta):
        bus['children'].append(len(nodes))
        nodes.append({'name':name,'mesh':mesh,'extras':dict(road_retained=True,**meta)})

    # DONOR_BUS has identity transform. Work in donor world coordinates for the roof.
    roof = next(nodes[i] for i in bus['children'] if nodes[i]['name']=='Bus__Rolled roof')
    prim, = doc['meshes'][roof['mesh']]['primitives']
    attrs = prim['attributes']
    world = node_matrix(roof)
    xyz = transform_points(read_accessor(model,attrs['POSITION']), world)
    lo, hi = xyz[:,0].min(),xyz[:,0].max()
    scale = reading('EXT-005')*INCH/(hi-lo)
    xyz[:,0] = (xyz[:,0]-(hi+lo)/2)*scale+(hi+lo)/2
    attrs['POSITION'] = model.accessor(transform_points(xyz,np.linalg.inv(world)).tolist(),3)
    normals = read_accessor(model,attrs['NORMAL']).astype(float)
    normals[:,0] /= scale
    attrs['NORMAL'] = model.accessor((normals/np.linalg.norm(normals,axis=1)[:,None]).tolist(),3)
    roof_front = xyz[:,0].min()
    tri = xyz[read_accessor(model,prim['indices']).reshape(-1,3)]
    seam_material = material('Workshop_bus_Field10_roof_seams',[.29,.32,.33])
    for i, station in enumerate(seams(),1):
        x = roof_front+station*INCH
        # Intersect the actual triangulated skin with the transverse station plane.
        points = []
        for a,b in zip(tri.transpose(1,0,2),tri[:,[1,2,0]].transpose(1,0,2)):
            hit = (a[:,0]<=x) != (b[:,0]<=x)
            a,b = a[hit],b[hit]
            points.extend(a+(x-a[:,0,None])/(b[:,0,None]-a[:,0,None])*(b-a))
        curve = np.unique(np.round(points,7),axis=0)
        curve = curve[np.argsort(curve[:,2])]
        if len(curve)<5 or np.ptp(curve[:,2])<2:
            raise ValueError(f'Incomplete roof section at R{i}')
        # Offset a thin display strip just outside the sheet along its local normal.
        tangent = np.gradient(curve,axis=0)
        normal = np.column_stack([np.zeros(len(curve)),tangent[:,2],-tangent[:,1]])
        curve += .002 * normal/np.linalg.norm(normal,axis=1)[:,None]
        verts = np.vstack((curve-[.004,0,0],curve+[.004,0,0]))
        j = np.arange(len(curve)-1)
        n = len(curve)
        faces = np.vstack((np.column_stack((j,j+1,j+n)), np.column_stack((j+1,j+n+1,j+n))))
        name = f'Bus__Roof seam R{i}'
        add(name,new_mesh(model,name,verts,faces,seam_material),field_role='roof_seam',station_in=station)

    loaded = SURVEY['inferences']['tire_geometry']['provisional_loaded_radius']*INCH
    radius = reading('WH-001')*INCH/2
    bead = reading('WH-002')*INCH/2
    wheels = {nodes[i]['name']:nodes[i] for i in bus['children']
              if re.fullmatch(r'Bus__(?:Front tire|Rear (?:inner|tire)) -?1',nodes[i]['name'])}
    for name,tire in wheels.items():
        group = [tire, next(nodes[i] for i in bus['children'] if nodes[i]['name']==name+' rim'),
                 next(nodes[i] for i in bus['children'] if nodes[i]['name']==name+' lug nuts')]
        # Tire, rim and lugs have concentric local origins. The rim profile has a
        # distinct bead shoulder immediately inside the rolled outer lip.
        def positions(n):
            p, = doc['meshes'][n['mesh']]['primitives']
            return read_accessor(model,p['attributes']['POSITION']).astype(float)
        rim_radii = np.unique(np.round(np.linalg.norm(positions(group[1])[:,:2],axis=1),3))
        rim_scale = bead/rim_radii[-2]
        for n in group:
            n['translation'][1] = loaded
            # Some wheels instance their mesh. Keep attributes local to this instance.
            old, = doc['meshes'][n['mesh']]['primitives']
            attrs = dict(old['attributes'])
            verts = positions(n)
            if n is tire:
                r = np.linalg.norm(verts[:,:2],axis=1)
                mapped = np.interp(r,[r.min(),r.max()],[r.min()*rim_scale,radius])
                verts[:,:2] *= (mapped/r)[:,None]
                verts[:,1] = np.maximum(verts[:,1],-loaded)
            else:
                verts[:,:2] *= rim_scale
            attrs['POSITION'] = model.accessor(verts.tolist(),3)
            n['mesh'] = len(doc['meshes'])
            doc['meshes'].append({'name':n['name'],'primitives':[dict(old,attributes=attrs)]})
            n.setdefault('extras',{})['field_role'] = 'wheel'
        tire['extras'].update(observed_od_in=reading('WH-001'),nominal_bead_seat_in=reading('WH-002'))

    interfaces = {end:material('Workshop_mounts_Field10_'+end,[.35,.38,.39]) for end in ['front','rear']}
    fit_materials = {}
    # Traverse only live nodes. The document keeps inactive archival assemblies.
    ends = {}
    def visit(indices, parent):
        for idx in list(indices):
            node = nodes[idx]
            name = node['name']
            world = parent @ node_matrix(node)
            if name.startswith('Reference •') and 'chassis rail' in name:
                indices.remove(idx)
                continue
            if node.get('extras',{}).get('floor_role')=='portal' and 'transverse sill' in name:
                end = 'rear' if 'Rear study' in name else 'front'
                node['extras']['field_role'] = 'transverse_sill'
            if 'post shoe' in name or 'sill seat' in name:
                end = 'rear' if 'Rear study' in name else 'front'
                outside,inside,bottom,top = rail(end)
                depth = mesh_bounds(model,node,world)[:,1]
                seat = 'sill seat' in name
                thickness = CONFIG['seatThicknessM' if seat else 'shoeThicknessM']
                if not np.isclose(np.ptp(depth),thickness,atol=1e-5):
                    raise ValueError('Unexpected inherited plate thickness')
                if seat:
                    world[2,3] = np.sign(world[2,3])*(outside+inside)/4
                    ends[end] = world[0,3]
                else:
                    sill, = [n for n in nodes if n.get('extras',{}).get('floor_pose')=='fixed'
                             and 'transverse sill' in n['name'] and ('Rear study' in n['name'])==(end=='rear')]
                    top = mesh_bounds(model,sill,node_matrix(sill))[1,1]
                world[1,3] = top+thickness/2
                set_matrix(node,np.linalg.solve(parent,world))
                node['extras']['field_role'] = 'sill_seat' if seat else 'post_shoe'
            if node.get('extras',{}).get('field_role') in ('sill_seat','post_shoe','transverse_sill'):
                # Separate materials let the inspection view expose the actual installed fittings.
                fixed = node['extras']['field_role']=='transverse_sill'
                if fixed and end not in fit_materials:
                    mid = material('Workshop_deckframe_Field10_'+end+'_fixed',[.13,.29,.26])
                    doc['materials'][mid]['extras'] = {'floor_pose':'fixed'}
                    fit_materials[end] = mid
                old, = doc['meshes'][node['mesh']]['primitives']
                node['mesh'] = len(doc['meshes'])
                doc['meshes'].append({'name':name,'primitives':[dict(old,material=fit_materials[end] if fixed else interfaces[end])]})
            if 'children' in node:
                visit(node['children'],world)
    visit(scene['nodes'],np.eye(4))
    if len(ends)!=2: raise ValueError('Expected both end sills')
    for end,x in ends.items():
        outside,inside,bottom,top = rail(end)
        inner,outer = inside/2,outside/2
        # Known sections terminate at the portal seats. Only the inboard span is drawn.
        front,_,_,rear = scene['extras']['survey_stations_world_x_m']
        span = CONFIG['sectionDisplayLengthIn']*INCH
        start = max(front,x-.095) if end=='front' else min(rear,x+.095)-span
        length = (start,start+span)
        web = SURVEY['inferences']['chassis_rail_geometry']['web_thickness']*INCH
        lower,upper = reading('CH-004')*INCH,reading('CH-005')*INCH
        wall,tip = (outer,inner) if end=='front' else (inner,outer)
        step = np.sign(tip-wall)
        # Three touching plates form an open C, including the exposed ends.
        boxes = [(wall,tip,bottom,bottom+lower),(wall,tip,top-upper,top),
                 (wall,wall+step*web,bottom+lower,top-upper)]
        for side,sign in [('driver',1),('passenger',-1)]:
            vs,fs = [],[]
            for y0,y1,z0,z1 in boxes:
                index = len(vs)
                vs.extend([[xx,zz,yy] for xx in sorted(length) for zz in [z0,z1] for yy in sorted([sign*y0,sign*y1])])
                for a,b,c,d in [(0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)]:
                    fs.extend([(index+a,index+b,index+c),(index+a,index+c,index+d)])
            label = f'Bus__{end.title()} chassis section {side}'
            add(label,new_mesh(model,label,vs,fs,interfaces[end]),field_role='rail_section',end=end,side=side)
    extras = scene['extras']
    extras.update(field_survey_date=SURVEY['last_survey_date'], roof_front_world_x_m=float(roof_front),
                  roof_stations_in=seams(), portal_x_world_m=ends,
                  fit_revision='Iteration 10 | measured roof seams, chassis ends and wheels')
    doc['asset']['extras'].update(roof_iteration=CONFIG['revision'],floor_design_revision='09',
                                  structural_iteration=CONFIG['revision'],field_survey_date=SURVEY['last_survey_date'],
                                  structural_geometry='structural/field-10/design.json')
