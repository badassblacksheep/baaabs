"""Native Blender instances of the manufactured sheet and its installed, clipped edges."""
import bpy
import numpy as np
from mathutils import Matrix

from perforated_stock import cell_mesh, cut_sheet, stock_outline


CELL_FLAG = "full_punch_cell"
SOURCE_COLLECTION = "McNICHOLS · stock and cut sources"
PANEL_MODIFIER = "Assemble stock cuts"
REALIZE = "Realize for mesh editing or export"


def stock_registrations(doc):
    cuts = {}
    for node in doc['nodes']:
        pid = node.get('extras', {}).get('panel_id')
        if pid and 'mesh' in node:
            for prim in doc['meshes'][node['mesh']]['primitives']:
                if shapes := prim.get('extras', {}).get('stockCuts'):
                    if pid in cuts:
                        raise ValueError(f"Repeated stock-cut registration for {pid}")
                    cuts[pid] = shapes
    return cuts


def installed_matrix(cut):
    def blender_point(v):
        return (v[0], -v[2], v[1])

    frame = np.column_stack([blender_point(cut[key]) for key in ('uAxis', 'vAxis', 'normal')])
    if not np.allclose(frame.T @ frame, np.eye(3), atol=3e-6) or np.linalg.det(frame) < 0.99999:
        raise ValueError("A stock registration must be a rigid, right-handed frame")
    matrix = Matrix(frame).to_4x4()
    matrix.translation = blender_point(cut['origin'])
    return matrix


def mesh_object(collection, name, vertices, triangles):
    mesh = bpy.data.meshes.new(name)
    triangles = np.asarray(triangles, dtype=np.int32).reshape(-1, 3)
    mesh.vertices.add(len(vertices))
    mesh.vertices.foreach_set('co', np.asarray(vertices, dtype=np.float32).ravel())
    mesh.loops.add(triangles.size)
    mesh.polygons.add(len(triangles))
    mesh.polygons.foreach_set('loop_start', 3 * np.arange(len(triangles), dtype=np.int32))
    mesh.polygons.foreach_set('vertices', triangles.ravel())
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj['stock_source'] = True
    return obj


def socket(tree, name, direction, kind):
    return tree.interface.new_socket(name=name, in_out=direction, socket_type='NodeSocket' + kind)


def node(tree, kind, x, y=0):
    result = tree.nodes.new(kind)
    result.location = (x, y)
    return result


def repeat_group():
    """Keep full cells instanced. Unique cut surfaces and perimeter walls are already meshed."""
    tree = bpy.data.node_groups.new("McNICHOLS · populate punched cells", "GeometryNodeTree")
    socket(tree, 'Geometry', 'INPUT', 'Geometry')
    socket(tree, 'Finish', 'INPUT', 'Material')
    socket(tree, 'Punch cell', 'INPUT', 'Object')
    socket(tree, 'Geometry', 'OUTPUT', 'Geometry')
    source = node(tree, 'NodeGroupInput', 0)
    output = node(tree, 'NodeGroupOutput', 1050)
    flag = node(tree, 'GeometryNodeInputNamedAttribute', 0, -180)
    flag.data_type = 'BOOLEAN'
    flag.inputs['Name'].default_value = CELL_FLAG
    cell_info = node(tree, 'GeometryNodeObjectInfo', 0, -390)
    tree.links.new(source.outputs['Punch cell'], cell_info.inputs['Object'])
    paint = node(tree, 'GeometryNodeSetMaterial', 240, -360)
    instance = node(tree, 'GeometryNodeInstanceOnPoints', 510, -180)
    # The carrier also contains the cut edges. Unconnected vertices are the full-cell locations.
    delete = node(tree, 'GeometryNodeDeleteGeometry', 470, 110)
    delete.domain = 'POINT'
    join = node(tree, 'GeometryNodeJoinGeometry', 810)
    link = tree.links.new
    link(cell_info.outputs['Geometry'], paint.inputs['Geometry'])
    link(source.outputs['Finish'], paint.inputs['Material'])
    link(source.outputs['Geometry'], instance.inputs['Points'])
    link(flag.outputs['Attribute'], instance.inputs['Selection'])
    link(paint.outputs['Geometry'], instance.inputs['Instance'])
    link(source.outputs['Geometry'], delete.inputs['Geometry'])
    link(flag.outputs['Attribute'], delete.inputs['Selection'])
    link(instance.outputs['Instances'], join.inputs['Geometry'])
    link(delete.outputs['Geometry'], join.inputs['Geometry'])
    link(join.outputs['Geometry'], output.inputs['Geometry'])
    return tree


def assembly_group(count):
    tree = bpy.data.node_groups.new(f"McNICHOLS · install {count} stock cut(s)", "GeometryNodeTree")
    socket(tree, 'Geometry', 'INPUT', 'Geometry')
    for i in range(count):
        socket(tree, f'Stock cut {i + 1}', 'INPUT', 'Object')
    socket(tree, REALIZE, 'INPUT', 'Bool')
    socket(tree, 'Geometry', 'OUTPUT', 'Geometry')
    source = node(tree, 'NodeGroupInput', 0)
    join = node(tree, 'GeometryNodeJoinGeometry', 860, 100)
    meshes = node(tree, 'GeometryNodeJoinGeometry', 860, -120)
    output = node(tree, 'NodeGroupOutput', 1280)
    for i in range(count):
        info = node(tree, 'GeometryNodeObjectInfo', 220, -200 * i)
        info.transform_space = 'ORIGINAL'
        tree.links.new(source.outputs[f'Stock cut {i + 1}'], info.inputs['Object'])
        tree.links.new(info.outputs['Geometry'], join.inputs['Geometry'])
        realize = node(tree, 'GeometryNodeRealizeInstances', 425, -240 * i - 100)
        weld = node(tree, 'GeometryNodeMergeByDistance', 650, -240 * i - 100)
        weld.inputs['Distance'].default_value = 6e-7
        tree.links.new(info.outputs['Geometry'], realize.inputs['Geometry'])
        tree.links.new(realize.outputs['Geometry'], weld.inputs['Geometry'])
        # Weld cells within each blank. Adjacent blanks remain separately cut edges.
        tree.links.new(weld.outputs['Geometry'], meshes.inputs['Geometry'])
    switch = node(tree, 'GeometryNodeSwitch', 1070)
    switch.input_type = 'GEOMETRY'
    link = tree.links.new
    link(join.outputs['Geometry'], switch.inputs['False'])
    link(meshes.outputs['Geometry'], switch.inputs['True'])
    link(source.outputs[REALIZE], switch.inputs['Switch'])
    link(switch.outputs['Output'], output.inputs['Geometry'])
    return tree


def modifier_input(modifier, key):
    identifier = modifier.node_group.interface.items_tree[key].identifier
    return getattr(modifier.properties.inputs, identifier)


def cut_object(sources, name, cut, material, repeats, spec, cell_geometry, stock_to_panel):
    centers, (border, faces) = cut_sheet(cut, spec)
    vertices = np.vstack([np.asarray(border).reshape(-1, 3),
                          np.column_stack([centers, np.zeros(len(centers))])])
    # Work in mesh-local coordinates so an installed panel remains editable and can
    # move independently of its excluded source collection after reopening the file.
    local = np.asarray(stock_to_panel)
    vertices = vertices @ local[:3, :3].T + local[:3, 3]
    obj = mesh_object(sources, name, vertices, faces)
    obj['stock_to_panel'] = local.ravel().tolist()
    obj.data.materials.append(material)
    obj['whole_cells'] = len(centers)
    if cut.get('solidSheet'):
        return obj
    cell_vertices, cell_faces = cell_geometry
    cell = mesh_object(sources, name + ' · punch', cell_vertices @ local[:3, :3].T, cell_faces)
    attribute = obj.data.attributes.new(CELL_FLAG, 'BOOLEAN', 'POINT')
    attribute.data.foreach_set('value', np.arange(len(vertices)) >= len(border))
    modifier = obj.modifiers.new("Repeat complete punches", 'NODES')
    modifier.node_group = repeats
    modifier_input(modifier, 'Punch cell').value = cell
    modifier_input(modifier, 'Finish').value = material
    return obj


def install(scene, registrations, spec):
    sources = bpy.data.collections.new(SOURCE_COLLECTION)
    scene.collection.children.link(sources)
    for layer in scene.view_layers:
        layer.layer_collection.children[sources.name].exclude = True
    # Snapshot the imported event poses before installing any procedural modifiers.
    bpy.context.view_layer.update()
    cell_geometry = cell_mesh(spec)
    repeats = repeat_group()
    groups = {n: assembly_group(n) for n in {len(cuts) for cuts in registrations.values()}}
    installed = {obj['panel_id']: obj for obj in scene.objects if obj.type == 'MESH' and obj.get('panel_id')}
    if not registrations or not registrations.keys() <= installed.keys():
        raise ValueError("Missing installed outline or stock cut registrations")
    transforms = {pid: o.matrix_world.inverted().copy() for pid, o in installed.items()}
    for pid, cuts in registrations.items():
        obj = installed[pid]
        modifier = obj.modifiers.new(PANEL_MODIFIER, 'NODES')
        modifier.node_group = groups[len(cuts)]
        material = obj.data.materials[0]
        for i, cut in enumerate(cuts, 1):
            piece = cut_object(sources, f"{pid} · cut {i}", cut,
                               material, repeats, spec, cell_geometry, transforms[pid] @ installed_matrix(cut))
            modifier_input(modifier, f'Stock cut {i}').value = piece
    stock_material = bpy.data.materials.new(spec['name'] + " · mill finish")
    stock_material.diffuse_color = (1, 1, 1, 1)
    stock_material.use_nodes = True
    bsdf = next(n for n in stock_material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    bsdf.inputs['Base Color'].default_value = stock_material.diffuse_color
    bsdf.inputs['Metallic'].default_value = spec['bareSteel']['metallic']
    bsdf.inputs['Roughness'].default_value = spec['bareSteel']['roughness']
    stock = cut_object(sources, 'McNICHOLS · 48 × 120 in stock', {'outline': stock_outline(spec)},
                       stock_material, repeats, spec, cell_geometry, Matrix.Identity(4))
    stock.asset_mark()
    stock.asset_data.description = "Full-size stock with punched holes, solid sides and sheared ends."
    scene['Perforated stock'] = (
        "Each panel's modifier links its physical cuts. Enable Realize for mesh editing or export "
        "to expand the shared cells. Disable its modifier to inspect the original registered outline. "
        "The full stock sheet and cut sources are in the excluded McNICHOLS collection."
    )


def verify_cut_sources(scene, registrations, spec):
    """Check saved native instancing, stock dimensions, installed placement and a real punched ray."""
    sources = bpy.data.collections[SOURCE_COLLECTION]
    stock = sources.objects['McNICHOLS · 48 × 120 in stock']
    assert stock.asset_data and stock['whole_cells'] > 0
    stock_vertices = np.empty(3 * len(stock.data.vertices), np.float32)
    stock.data.vertices.foreach_get('co', stock_vertices)
    extent = np.ptp(stock_vertices.reshape(-1, 3), axis=0)
    gauge = spec['stock']['thicknessInches'] * .0254
    assert np.allclose(extent, np.array([spec['stock']['lengthInches'] * .0254,
                                         spec['stock']['widthInches'] * .0254, gauge]), atol=1e-6)
    objects = {o.get('panel_id'): o for o in scene.objects if o.type == 'MESH'}
    probes = []
    for pid, cuts in registrations.items():
        obj = objects[pid]
        mod = obj.modifiers[PANEL_MODIFIER]
        assert not modifier_input(mod, REALIZE).value
        registered_vertices = []
        for i, cut in enumerate(cuts, 1):
            piece = modifier_input(mod, f'Stock cut {i}').value
            assert piece.name in sources.objects
            local = np.array(piece['stock_to_panel']).reshape(4, 4)
            matrix = np.array(obj.matrix_world) @ local
            expected = np.array(installed_matrix(cut))
            assert np.allclose(matrix, expected, atol=3e-6), (pid, matrix-expected)
            rings = np.vstack([cut['outline'], *cut.get('holes', [])])
            registered_vertices.extend(rings @ matrix[:3, :2].T + matrix[:3, 3])
            if cut.get('solidSheet'):
                assert not len(piece.modifiers) and piece['whole_cells'] == 0
                assert piece.data.materials[0] == obj.data.materials[0]
            else:
                assert piece.modifiers[0].node_group == stock.modifiers[0].node_group
                assert modifier_input(piece.modifiers[0], 'Finish').value == obj.data.materials[0]
            if piece['whole_cells'] and len(cuts) == 1 and obj.name in bpy.context.view_layer.objects:
                probes.append((int(piece['whole_cells']), pid, piece, installed_matrix(cut)))
        corners = np.array([tuple(obj.matrix_world @ v.co) for v in obj.data.vertices])
        distances = np.linalg.norm(corners[:, None] - np.array(registered_vertices)[None, :], axis=2)
        assert np.max(np.min(distances, axis=1)) < 4e-6, (pid, 'registered cut perimeter')
        if 'Road' in scene.view_layers:
            assert obj.name in scene.view_layers['Event'].objects and obj.name not in scene.view_layers['Road'].objects
    assert len(registrations) == len([o for o in scene.objects if PANEL_MODIFIER in o.modifiers])
    # Realize the smallest suitable installed panel temporarily. Cast one ray down a true
    # perforation and a second through the adjacent web, measuring its front and back faces.
    _, pid, piece, world = min(probes, key=lambda entry: entry[:2])
    obj = objects[pid]
    mod = obj.modifiers[PANEL_MODIFIER]
    modifier_input(mod, REALIZE).value = True
    obj.update_tag()
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    center = piece.data.vertices[-1].co
    cell = modifier_input(piece.modifiers[0], 'Punch cell').value.data
    cell_xyz, cell_faces = cell_mesh(spec)
    front_face = next(i for i,t in enumerate(cell_faces) if np.all(cell_xyz[t,2] == 0))
    web = center + cell.polygons[front_face].center
    inv = evaluated.matrix_world.inverted()
    normal = world.to_3x3().col[2]

    def probe(local_point, side):
        start = evaluated.matrix_world @ local_point + normal * (.01 * side)
        hit, point, *_ = evaluated.ray_cast(inv @ start, (inv.to_3x3() @ (-side * normal)).normalized())
        return hit, evaluated.matrix_world @ point

    assert not probe(center, 1)[0], (pid, 'blocked manufactured hole')
    hit_front, front = probe(web, 1)
    hit_back, back = probe(web, -1)
    assert hit_front and hit_back and abs((front-back).dot(normal) - gauge) < 4e-6, (pid, 'web thickness')
    modifier_input(mod, REALIZE).value = False
    obj.update_tag()
    bpy.context.view_layer.update()
