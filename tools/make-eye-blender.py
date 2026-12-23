"""Build and reopen the editable booth and animated-eye assembly.

blender --background --python tools/make-eye-blender.py -- baked.glb Earl.blend
or with the official bpy module: python tools/make-eye-blender.py -- baked.glb Earl.blend
"""
import json
from pathlib import Path
import struct
import re
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))


def gltf_document(path):
    with path.open("rb") as stream:
        stream.seek(12)
        size, chunk_type = struct.unpack("<I4s", stream.read(8))
        if chunk_type != b"JSON":
            raise ValueError(f"Missing glTF JSON chunk in {path}")
        return json.loads(stream.read(size))


def camera(name, location, target, lens):
    bpy.ops.object.camera_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
    obj.data.lens = lens
    return obj


def populate_scene(source):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source))
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 384
    for obj in scene.objects:
        if obj.animation_data:
            obj.animation_data.action = None
            for track in obj.animation_data.nla_tracks:
                track.mute = track.name != "BAAABS | Eye cycle"
                for strip in track.strips:
                    strip.extrapolation = "NOTHING"
                    strip.blend_type = "REPLACE"
    scene.frame_set(1)

    # Preserve the native eye study's close-up, lighting and studio world.
    camera("Eyes / front close-up", (-11.5, 0, 6), (-7.14, 0, 5.78), 48)
    for position, energy, size in [((-10, -5, 10), 1800, 7), ((-6, 5, 9), 1200, 5)]:
        bpy.ops.object.light_add(type="AREA", location=position)
        light = bpy.context.object
        light.data.energy = energy
        light.data.shape = "DISK"
        light.data.size = size
        light.rotation_euler = (Vector((-6, 0, 4)) - light.location).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("Eye study studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (.09, .07, .12, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = .5
    scene.world = world

    # The modeled DJ faces the negative-Y (driver) side. Check a nominal eye height
    # here; changing this camera never changes the window or the controller.
    booth_x = -1.110
    camera("DJ / through Earl's closed window", (booth_x, -.58, 2.39), (booth_x, -8, 1.70), 22)
    crowd = camera("DJ / crowd-side elevation", (booth_x - 1.7, -10.9, 2.05),
                   (booth_x, -1.5, 2.35), 35)
    scene.camera = crowd
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 24
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "Standard"

    notes = bpy.data.texts.new("READ ME · Animated eyes")
    notes.write(
        "BAAABS animated eyes and DJ booth\n\n"
        "Select the crowd or DJ camera to compare the audience and performer sightlines. "
        "The eye-study camera still frames the two shallow spherical caps. "
        "The booth opening crosses the former B-D-047, 048, 050 and 071 facets. "
        "Each removable panel is one flat plate, with the installed perimeter shown in the panel workshop. "
        "The six-sided opening is centered between the two speaker arrays. "
        "Earl's original window frames and sash remain. "
        "Check standing eye height, face visibility and exit clearance on Earl before fabrication.\n\n"
        "Play frames 1–384 at 24 fps for the active Ovine Sauron cycle. "
        "Backdraft, Double crest and Rolling bloom run in sequence. The right eye leads "
        "by 16 frames, a quarter of the 64-frame pulse. Each individual expression, "
        "including Hypnotoad, and the archived five-look show has its own muted NLA track. "
        "Mirror the selection across both eyes when auditioning the other looks. "
        "The caps are approximately 25 inches across and 3.5 inches deep. "
        "Projection requires physical lens, diffuser and warp calibration.\n"
    )
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
                area.spaces.active.shading.type = "MATERIAL"
    bpy.ops.file.pack_all()


def install_panel_visibility(scene, settings):
    """One shared camera-dependent cutout for all imported sheets in the editable master."""
    group = bpy.data.node_groups.new("Painted perforations at viewing distance", "ShaderNodeTree")
    group.interface.new_socket(name="Photo mask", in_out="INPUT", socket_type="NodeSocketFloat")
    group.interface.new_socket(name="Opacity", in_out="OUTPUT", socket_type="NodeSocketFloat")
    nodes, links = group.nodes, group.links
    inputs, output = nodes.new('NodeGroupInput'), nodes.new('NodeGroupOutput')
    camera_data = nodes.new('ShaderNodeCameraData')
    # Perspective cameras in this assembly use horizontal sensor fit and square pixels.
    factor = nodes.new('ShaderNodeValue')
    factor.label = "Vertical view span per metre of camera depth"
    driver = factor.outputs[0].driver_add("default_value").driver
    for name, path in [('lens','camera.data.lens'), ('sensor','camera.data.sensor_width'),
                       ('width','render.resolution_x'), ('height','render.resolution_y')]:
        var = driver.variables.new()
        var.name = name
        var.targets[0].id_type = 'SCENE'
        var.targets[0].id = scene
        var.targets[0].data_path = path
    driver.expression = 'sensor / lens * height / width'
    span = nodes.new('ShaderNodeMath')
    span.operation = 'MULTIPLY'
    links.new(camera_data.outputs['View Z Depth'],span.inputs[0])
    links.new(factor.outputs[0],span.inputs[1])
    detail = nodes.new('ShaderNodeMapRange')
    detail.interpolation_type = 'SMOOTHSTEP'
    detail.clamp = True
    detail.inputs['From Min'].default_value = settings['fullPerforations']
    detail.inputs['From Max'].default_value = settings['opaquePanels']
    detail.inputs['To Min'].default_value = settings['alphaCutoff']
    detail.inputs['To Max'].default_value = 0
    links.new(span.outputs[0],detail.inputs['Value'])
    hole = nodes.new('ShaderNodeMath')
    hole.operation = 'LESS_THAN'
    links.new(inputs.outputs['Photo mask'],hole.inputs[0])
    links.new(detail.outputs['Result'],hole.inputs[1])
    opacity = nodes.new('ShaderNodeMath')
    opacity.operation = 'SUBTRACT'
    opacity.inputs[0].default_value = 1
    links.new(hole.outputs[0],opacity.inputs[1])
    links.new(opacity.outputs[0],output.inputs['Opacity'])
    for col, column in enumerate(((camera_data,factor),(span,),(detail,inputs),(hole,),(opacity,),(output,))):
        for row, node in enumerate(column):
            node.location = (200*col, -200*row)
    for mat in bpy.data.materials:
        if not mat.name.startswith('Panel_') or not mat.use_nodes:
            continue
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED')
        photo = next(n for n in tree.nodes if n.type == 'TEX_IMAGE')
        rule = tree.nodes.new('ShaderNodeGroup')
        rule.node_tree = group
        rule.location = (shader.location.x - 250, shader.location.y - 380)
        tree.links.new(photo.outputs['Alpha'], rule.inputs['Photo mask'])
        tree.links.new(rule.outputs['Opacity'], shader.inputs['Alpha'])


def install_floor_views(scene):
    """Switch the editable assembly using Blender's native view-layer picker."""
    event_parts = bpy.data.collections.new('Event equipment and deployed wings')
    folded = bpy.data.collections.new('Folded wings and retained stays')
    for coll in (event_parts,folded):
        scene.collection.children.link(coll)
    for obj in list(scene.objects):
        if obj.type!='MESH' or (obj.get('road_retained') and obj.get('floor_pose')!='folded'):
            continue
        target = folded if obj.get('floor_pose')=='folded' else event_parts
        for collection in list(obj.users_collection):
            collection.objects.unlink(obj)
        target.objects.link(obj)
        if target == folded:
            for mat in obj.data.materials:
                if mat and mat.node_tree:
                    for node in mat.node_tree.nodes:
                        if node.type=='BSDF_PRINCIPLED':
                            node.inputs['Alpha'].default_value=1
    event = bpy.context.view_layer
    event.name = 'Event'
    travel = scene.view_layers.new('Road')
    event.layer_collection.children[folded.name].exclude=True
    travel.layer_collection.children[event_parts.name].exclude=True
    travel.use=False  # The default render outputs the event layer.
    scene['Floor configurations']='Select Event or Road in the view-layer picker.'

def add_survey_guides(doc):
    """Editable ruler geometry, separate from physical parts and hidden in renders."""
    meta = doc['scenes'][doc.get('scene', 0)]['extras']
    readings = {r['id']: r for r in meta['survey_field_readings']}
    inch = .0254
    def metres(key):
        return readings[key]['value'] * inch
    group = bpy.data.collections.new('Survey rulers · ' + meta.get('field_survey_date',meta['survey_date']))
    bpy.context.scene.collection.children.link(group)
    group.hide_render = True
    group['placement'] = 'Centered for comparison. Aisle endpoints, absolute pillar position, roof endpoints and cabin floor elevation need field registration.'
    def ruler(label, coords):
        mesh = bpy.data.meshes.new(label)
        mesh.from_pydata(coords, [(i, i+1) for i in range(len(coords)-1)], [])
        obj = bpy.data.objects.new(label, mesh)
        obj.show_in_front = True
        group.objects.link(obj)
    front, _, _, rear = meta['survey_stations_world_x_m']
    middle = (front + rear)/2
    floor = 1.01  # Existing booth model floor elevation, pending survey.
    half = metres('INT-002')/2
    wall, crown = metres('INT-004'), metres('INT-003')
    ruler('INT-002 · floor width', [(middle,-half,floor), (middle,half,floor)])
    ruler('INT-004 · wall height', [(middle,-half,floor), (middle,-half,floor+wall)])
    ruler('INT-003 · crown height', [(middle,0,floor), (middle,0,floor+crown)])
    for key, label, z in [('INT-001','aisle length',floor), ('EXT-005','roof tape length reference',3.13),
                          ('INT-006','one typical pillar interval',floor+wall)]:
        span = metres(key)
        ruler(key + ' · ' + label, [(middle-span/2,0,z), (middle+span/2,0,z)])
    if 'roof_stations_in' in meta:
        for i,station in enumerate(meta['roof_stations_in'],1):
            x = meta['roof_front_world_x_m'] + station*inch
            ruler(f'R{i} · {station:g} in aft of roof edge', [(x,-half,3.15),(x,half,3.15)])
        if 'bow_footers' in meta:
            for station in meta['bow_footers']['stations']:
                x = station['x']
                ruler(station['id']+' · proposed bow center, unmeasured', [(x,-half,3.15),(x,half,3.15)])
            group.hide_viewport = True
            return
        if 'shoulder_rails' in meta:
            for end, x in zip(('Front','Rear'),meta['shoulder_rails']['ends_m']):
                ruler(end+' end of trial rail · bow location unknown', [(x,-half,3.15),(x,half,3.15)])
            group.hide_viewport = True
            return
        for end,keys in [('front',('CH-001','CH-002','CH-003')),('rear',('CH-009','CH-010','CH-011'))]:
            x = meta['portal_x_world_m'][end]
            z = metres('CH-006')+metres(keys[2])
            for key in keys[:2]:
                width = metres(key)
                ruler(key+' · '+end+' rail pair',[(x,-width/2,z),(x,width/2,z)])
    group.hide_viewport = True


def verify(destination, doc):
    bpy.ops.wm.open_mainfile(filepath=str(destination))
    scene = bpy.context.scene
    if 'bow_footers' in doc['scenes'][doc.get('scene', 0)]['extras']:
        feet = [obj for obj in scene.objects if obj.type=='MESH' and obj.get('floor_role') in ('regular saddle','end saddle')]
        assert len(feet) == 30
        for view in ('Event','Road'):
            assert all(obj.name in scene.view_layers[view].objects for obj in feet), view
        assert not any(obj.get('floor_role') in ('shoulder shoe','shoulder web','shoulder cap','rivet symbols') for obj in scene.objects)
        print('Verified 30 native saddles in both Blender view layers')
    if doc['asset'].get('extras',{}).get('roof_iteration') in ('09','10','12'):
        for pose,layer,other in [('folded','Road','Event'),('event','Event','Road')]:
            permanent = 'rail_station_design' in doc['scenes'][doc.get('scene',0)]['extras']
            role = 'swing bar' if permanent else 'slide arm'
            count = 12 if permanent else 10 if doc['asset']['extras']['roof_iteration']=='12' else 8
            objs = [o for o in scene.view_layers[layer].objects if o.get('floor_role')==role]
            assert len(objs)==count and all(o.get('floor_pose')==pose for o in objs)
            assert all(o.name not in scene.view_layers[other].objects for o in objs)
    expected_tracks = {clip["name"] for clip in doc["animations"]}
    tracks = {track.name for obj in scene.objects if obj.animation_data
              for track in obj.animation_data.nla_tracks}
    assert tracks == expected_tracks and "BAAABS | Hypnotoad" in tracks, (tracks, expected_tracks)
    assert scene.camera.name == "DJ / crowd-side elevation"
    assert "DJ / through Earl's closed window" in scene.objects
    assert "Eyes / front close-up" in scene.objects
    # Measure the reopened meshes in world coordinates. Count the actual objects
    # as well as their IDs so a duplicated plate cannot mask an omitted one.
    site = Path(__file__).resolve().parents[1] / 'site'
    layout_file = site/('assets/earl-panel-layout.json' if int(doc['asset'].get('extras',{}).get('model_revision') or 0) >= 13
                        else 'structural/corners-12/panel-layout.json' if doc['asset'].get('extras',{}).get('model_revision')=='12'
                        else 'structural/floor-09/panel-layout.json')
    layout = json.loads(layout_file.read_text())
    expected_ids = {p['id'] for p in layout['pieces']}
    stock_spec = doc['asset'].get('extras', {}).get('panelStock')
    materials = {m['name']: m for m in doc['materials']}
    panel_ids = set()
    max_deviation = 0.
    for obj in scene.objects:
        if obj.type != "MESH" or obj.get("stock_source"):
            continue
        names = {match.group(1) for mat in obj.data.materials if mat
                 if (match := re.match(r"^Panel_([A-Z]-[A-Z]-\d{3})(?:_|$)", mat.name))}
        if not names:
            continue
        for material in obj.data.materials:
            if stock_spec and material:
                shader = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
                assert not shader.inputs['Alpha'].is_linked and shader.inputs['Alpha'].default_value == 1, material.name
            elif material and material.name.startswith('Panel_'):
                images = [node.image for node in material.node_tree.nodes if node.type == 'TEX_IMAGE']
                texture = materials[material.name]['pbrMetallicRoughness']['baseColorTexture']['index']
                image_name = doc['images'][doc['textures'][texture]['source']]['name']
                assert any(image and image.name == image_name and image.packed_file for image in images), material.name
                if doc['asset'].get('extras', {}).get('panelVisibility'):
                    shader = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
                    assert shader.inputs['Alpha'].links[0].from_node.type == 'GROUP', material.name
                assert obj.data.uv_layers.active, (obj.name, 'missing panel UVs')
        panel_id, = names
        assert panel_id not in panel_ids, ('duplicate panel',panel_id)
        panel_ids.add(panel_id)
        if panel_id == 'B-D-074':
            assert len(obj.data.polygons) == 1 and len(obj.data.polygons[0].vertices) == 3, 'DJ header is subdivided'
        world = np.array([tuple(obj.matrix_world @ v.co) for v in obj.data.vertices])
        centered = world-world.mean(axis=0)
        normal = np.linalg.svd(centered,full_matrices=False)[2][-1]
        deviation = float(np.max(abs(centered @ normal)))
        assert deviation < 3e-6,(panel_id,deviation)
        max_deviation = max(max_deviation,deviation)
    assert panel_ids == expected_ids and len(panel_ids) == layout['panel_count']
    if stock_spec:
        from blender_panel_stock import stock_registrations, verify_cut_sources
        registrations = stock_registrations(doc)
        assert registrations.keys() == panel_ids
        verify_cut_sources(scene, registrations, stock_spec)
    for tick in (0, 127, 255, 383):
        scene.frame_set(tick + 1)
        for side, phase in (("L", 0), ("R", 16)):
            active = [int(obj.name.rsplit("_", 1)[1]) for obj in scene.objects
                      if obj.name.startswith(f"Eye_{side}_Ovine_fire_") and obj.scale.x > .5]
            assert active == [(tick + phase) % 384], (tick, side, active)

    # Intersect each individual clipped skin in object space with broadside rays.
    # Importers may duplicate vertices; this checks the saved surface directly.
    checked = set()
    rim_sheets = [node["extras"] for node in doc["nodes"]
                  if node.get("extras", {}).get("dj_booth_revision") and "panel_id" in node["extras"]]
    ids = {sheet["panel_id"] for sheet in rim_sheets}
    sources = {source for sheet in rim_sheets for source in sheet["source_panels"]}
    assert {"B-D-047", "B-D-048", "B-D-050", "B-D-071"} <= sources
    for obj in scene.objects:
        if obj.type != "MESH" or obj.get("panel_id") not in ids:
            continue
        checked.add(obj["panel_id"])
        inv = obj.matrix_world.inverted()
        direction = (inv.to_3x3() @ Vector((0, 1, 0))).normalized()
        for x in (-1.45, -1.11, -.78):
            for z in (2.07, 2.27, 2.45):
                start = inv @ Vector((x, -3.4, z))
                hit, *_ = obj.ray_cast(start, direction)
                assert not hit, (obj.name, x, z)
    assert checked == ids, checked
    # The center of each saved camera must see through actual glazing all the
    # way across the port, even with the full six-shore assembly in the scene.
    graph = bpy.context.evaluated_depsgraph_get()
    for name, stop_y in (("DJ / through Earl's closed window", -4.0),
                         ("DJ / crowd-side elevation", -.58)):
        view = scene.objects[name]
        start = view.matrix_world.translation.copy()
        direction = view.matrix_world.to_quaternion() @ Vector((0, 0, -1))
        seen = set()
        while (distance := (stop_y - start.y) / direction.y) > 0:
            hit, point, _, face, surface, _ = scene.ray_cast(graph, start, direction, distance=distance)
            if not hit:
                break
            seen.add(surface.data.materials[surface.data.polygons[face].material_index].name)
            start = point + direction * .001
        assert seen == {"Workshop_bus_DJ_Glazing"}, (name, seen)
    new_objects = [o for o in scene.objects if o.name.startswith(("DJ ", "DJ_")) and o.type == "MESH"]
    assert new_objects, "Missing DJ geometry"
    image_files = [image for image in bpy.data.images if image.source == "FILE"]
    assert all(image.packed_file for image in image_files), "Found unpacked model textures"
    print(f"Verified reopened booth model: {len(panel_ids)} panels, {len(tracks)} eye clips, "
          f"{len(new_objects)} DJ meshes, {len(image_files)} packed textures, "
          f"maximum sheet-plane residual {max_deviation*1e6:.3f} micrometres")


if __name__ == "__main__":
    source, destination = [Path(arg).resolve() for arg in sys.argv[sys.argv.index("--") + 1:]]
    doc = gltf_document(source)
    populate_scene(source)
    if doc['asset'].get('extras',{}).get('roof_iteration') in ('09','10','12'):
        install_floor_views(bpy.context.scene)
    if stock_spec := doc['asset'].get('extras', {}).get('panelStock'):
        from blender_panel_stock import install, stock_registrations
        install(bpy.context.scene, stock_registrations(doc), stock_spec)
    elif visibility := doc['asset'].get('extras', {}).get('panelVisibility'):
        install_panel_visibility(bpy.context.scene, visibility)
    if 'survey_field_readings' in doc['scenes'][doc.get('scene', 0)]['extras']:
        add_survey_guides(doc)
    destination.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(destination), compress=True)
    verify(destination, doc)
