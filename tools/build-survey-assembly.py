"""Apply the measured donor stations and registered sheets to the baked 38-foot assembly."""
import argparse
import copy
import json
from pathlib import Path
import re
import runpy

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import apply_sheet_spec, gltf_coordinates, install_piece, node_matrix, sheet_sources, transform_points
from panel_skin import apply_panel_skin
from body_workshop import install_display
from sub_rack import install_sub_rack
from earl_photos import install_earl_photos
from earl_undercarriage import install_undercarriage
from earl_chassis_rails import install_chassis_rails
from earl_storage_bay import install_storage_bay
from earl_engine_bay import install_engine_bay
from earl_cabin_furniture import install_cabin_furniture
from earl_exterior import install_exterior
from earl_mirrors import install_mirrors
from earl_wheelhouses import install_wheel_tubs
from earl_openings import install_openings
from earl_rear_joint import install_rear_joint
from earl_warning_lamps import install_warning_lamps
from generator_hoist import install_generator_hoist
from skirt_fit import DESIGN as BODY
from shell_clearance import fit_visual_outlet
from aft_corners import ARCHIVE as OLD_LAYOUT, DESIGN as DESIGN_FLOOR
from field10 import CONFIG as FIELD10, INCH
from panel_skin import CONFIG as ACTIVE_SKIN
from shell_refinement import register_totes
from field10_assembly import install_field_fit
from floor09_assembly import install_folding_floor
from front_portal import install_front_portal
from corner_angles15 import install_corner_angles
from seam_truss import install_seam_trusses
from survey_deck import install_deck
from survey_fit import ARCHIVE_LAYOUT, ROOT, SURVEY, LongitudinalFit, donor_datums

Model = runpy.run_path(str(ROOT / 'tools/build-animated-eyes.py'))['Model']
MODELS = ROOT / 'site/assets/models'
RELEASE = json.loads((ROOT / 'site/assets/vehicle-release.json').read_text())
LAYOUT = ROOT / 'site/assets/earl-panel-layout.json'


def install_underbody(model, design):
    install_chassis_rails(model, design['rail'])
    storage = install_storage_bay(model, design['bay'])
    scene = model.doc['scenes'][model.doc.get('scene', 0)]
    scene['extras']['engine_bay'] = install_engine_bay(model)
    scene['extras']['storage_bay'] = dict(storage, source='survey-results/underbody.json')

    # The field-fitted wheels have independent meshes but share paint with the
    # mirrors and bumpers. Give the wheels their own material slots for inspection.
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name'] == 'DONOR_BUS')
    paint = json.loads((Path(__file__).resolve().parents[1]/'site/model/paint/earl-finish.json').read_text())
    rim_node = re.compile(paint['rimNodePattern'])
    wheel_materials = {}
    for i in donor['children']:
        node = doc['nodes'][i]
        if node.get('extras', {}).get('field_role') != 'wheel':
            continue
        for prim in doc['meshes'][node['mesh']]['primitives']:
            original = prim['material']
            prefix = paint['rimMaterialPrefix'] if rim_node.fullmatch(node['name']) else 'Workshop_bus_Wheel_'
            key = (prefix, original)
            if key not in wheel_materials:
                source = doc['materials'][original]
                wheel_materials[key] = len(doc['materials'])
                doc['materials'].append(dict(source, name=prefix+source['name'].removeprefix('Workshop_bus_')))
            prim['material'] = wheel_materials[key]


def fit_panels(model, layout, skin=None):
    original = {p['id']: p for p in json.loads(ARCHIVE_LAYOUT.read_text())['pieces']}
    active = sheet_sources(model)
    kept = {p['id'] for p in layout['pieces']}
    omitted = set(layout['omitted'])
    # A daughter inherits its original mesh transform and texture coordinates.
    roots = {k:k for k in layout.get('untrimmed', {})}
    census = layout.get('census', {})
    for step in [*layout.get('paired_splits', []), *census.get('cuts', [])]:
        for parent,child in zip(step['parents'],step['added'],strict=True):
            roots[parent] = roots.get(parent,parent)
            roots[child] = roots[parent]
    for parent,child in layout.get('crown_returns', {}).items():
        roots[parent] = roots[child] = parent
    for join in census.get('joins', []):
        for retained, retired in zip(join['kept'], join['retired']):
            roots.setdefault(retained, retained)
            if retired in active:
                omitted.add(retired)
            else:
                roots.pop(retired)
    if active.keys() != original.keys() or kept & omitted or kept | omitted != active.keys() | roots.keys():
        raise ValueError('Source assembly and registered panel IDs differ')
    for pid in omitted:
        src = active[pid]
        node = model.doc['nodes'][src['node']]
        node.pop('mesh')
        node.pop('extras', None)
        node['name'] = 'Omitted crown / ' + pid
        mat = model.doc['materials'][src['material']]
        mat['name'] = 'Retired_' + mat['name']
    scene = model.doc['scenes'][model.doc.get('scene', 0)]
    scene.setdefault('extras', {})['panel_count'] = len(kept)
    for sheet in layout['pieces']:
        pid = sheet['id']
        if pid in roots:
            template = roots[pid]
            install_piece(model,sheet,active[template],active.get(pid),gltf_coordinates(original[template]['vertices_m']))
            continue
        a, b = [gltf_coordinates(p['vertices_m']) for p in (original[pid], sheet)]
        if np.array_equal(a, b):
            continue
        src = active[pid]
        world, prim = src['world'], src['prim']
        old_xyz = transform_points(read_accessor(model, prim['attributes']['POSITION']), world)
        # UV seams can duplicate a corner on a hoof. Match each mesh vertex to its
        # registered corner (including cutouts), so winding and pick IDs survive.
        old_outline = np.vstack([a, *map(gltf_coordinates, original[pid]['holes_m'])])
        new_outline = np.vstack([b, *map(gltf_coordinates, sheet['holes_m'])])
        distances = np.linalg.norm(old_xyz[:,None] - old_outline[None,:], axis=2)
        if max(distances.min(axis=1).max(), distances.min(axis=0).max()) > 2e-6:
            raise ValueError(f'{pid} does not match the source outline')
        mesh_xyz = old_xyz + (new_outline-old_outline)[distances.argmin(axis=1)]
        local = transform_points(mesh_xyz, np.linalg.inv(world))
        prim['attributes']['POSITION'] = model.accessor(local.tolist(), 3)
        tris = read_accessor(model, prim['indices']).reshape(-1, 3)
        normals = np.cross(local[tris[:,1]] - local[tris[:,0]], local[tris[:,2]] - local[tris[:,0]])
        direction = normals[np.argmax(np.linalg.norm(normals, axis=1))]
        direction /= np.linalg.norm(direction)
        old_normal = read_accessor(model, prim['attributes']['NORMAL'])
        normals = np.where((old_normal @ direction)[:,None] < 0., -direction, direction)
        prim['attributes']['NORMAL'] = model.accessor(normals.tolist(), 3)
        triangles = mesh_xyz[tris]
        area = np.linalg.norm(np.cross(triangles[:,1]-triangles[:,0], triangles[:,2]-triangles[:,0]), axis=1).sum()/2
        model.doc['nodes'][src['node']]['extras']['net_area_m2'] = float(area)

    apply_sheet_spec(model.doc, len(kept), skin)


def fit_donor(model, fit):
    bus = next(n for n in model.doc['nodes'] if n['name'] == 'DONOR_BUS')
    if not np.allclose(donor_datums(model.doc), fit.original, atol=1e-6, rtol=0):
        raise ValueError('Expected the pre-survey bumper and wheel datums')
    for index in bus['children']:
        node = model.doc['nodes'][index]
        name = node['name']
        if re.match(r'Bus__Front (?:tire|wheelhouse)', name):
            rigid_shift = fit.shift[1]
        elif re.match(r'Bus__Rear (?:tire|inner|wheelhouse)', name):
            rigid_shift = fit.shift[2]
        elif re.match(r'Bus__(?:Front (?:bumper|fascia)|Mirror)', name):
            rigid_shift = fit.shift[0]
        elif re.match(r'Bus__Rear (?:bumper|fascia)', name):
            rigid_shift = fit.shift[3]
        else:
            rigid_shift = None
        if rigid_shift is not None:
            node['translation'][0] += float(rigid_shift)
            continue
        # Donor skin primitives can share mesh and accessor data. Retain the UVs,
        # transform each instance independently, and carry normals through dx'/dx.
        world = node_matrix(node)
        if not np.allclose(world[:3,:3], np.eye(3)):
            raise ValueError(f'Unsupported donor skin transform on {name}')
        mesh = copy.deepcopy(model.doc['meshes'][node['mesh']])
        node['mesh'] = len(model.doc['meshes'])
        model.doc['meshes'].append(mesh)
        slopes = np.diff(fit.offsets) / np.diff(fit.anchors)
        for prim in mesh['primitives']:
            attrs = prim['attributes']
            local = read_accessor(model, attrs['POSITION']).astype(float)
            x = local[:,0] + world[0,3]
            local[:,0] += fit.displacement(x)
            attrs['POSITION'] = model.accessor(local.tolist(), 3)
            normals = read_accessor(model, attrs['NORMAL']).astype(float)
            derivative = 1 + np.r_[0., slopes, 0.][np.searchsorted(fit.anchors, x)]
            normals[:,0] /= derivative
            normals /= np.linalg.norm(normals, axis=1)[:,None]
            attrs['NORMAL'] = model.accessor(normals.tolist(), 3)
    if not np.allclose(donor_datums(model.doc), fit.target, atol=1e-6, rtol=0):
        raise ValueError('Baked donor does not reproduce the survey stations')


def apply_survey(model, layout=LAYOUT):
    fit = LongitudinalFit()
    skin = json.loads(ACTIVE_SKIN.read_text()) if layout == LAYOUT else None
    fit_panels(model, json.loads(layout.read_text()), skin)
    fit_donor(model, fit)
    survey = json.loads(SURVEY.read_text())
    extras = model.doc['scenes'][model.doc.get('scene', 0)]['extras']
    extras.update(survey_date=fit.date, survey_source='survey-results/measurements.json',
                  fit_revision='Longitudinal survey fit. Front axle fixed.',
                  survey_field_readings=survey['measurements'], survey_inferences=survey['inferences'],
                  survey_unmeasured=survey['unmeasured'], survey_release=survey['release'],
                  survey_stations_world_x_m=fit.target.tolist())
    return fit


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path, nargs='?', default=None)
    parser.add_argument('--field10', action='store_true', help='Reproduce the archived Rev 10 display')
    parser.add_argument('--shell11', action='store_true', help='Reproduce the archived Rev 11 model')
    parser.add_argument('--corners12', action='store_true', help='Reproduce the Rev 12 aft crowns')
    parser.add_argument('--portal14', action='store_true', help='Reproduce the setback front portal and its rear sill')
    parser.add_argument('--frame13', action='store_true', help='Reproduce the preceding front portal and seam trusses')
    parser.add_argument('--corners15', action='store_true', help='Reproduce the four independent Rev 15 corner pickups')
    parser.add_argument('--deck16', action='store_true', help='Reproduce the original permanent-deck pickups')
    parser.add_argument('--returns17', action='store_true', help='Reproduce the boxed returns with the four angle posts')
    parser.add_argument('--stations18', action='store_true', help='Reproduce the two-station frame before the perimeter truss')
    parser.add_argument('--perimeter19', action='store_true', help='Reproduce the perimeter frame before the fixed-floor revision')
    parser.add_argument('--floor20',action='store_true',help='Reproduce the fixed floor with chassis and cabin posts')
    parser.add_argument('--shoulder21', action='store_true', help='Reproduce the continuous shoulder rails')
    args = parser.parse_args()
    aft = not (args.field10 or args.shell11)
    model = Model(args.source)
    corners = ROOT/'site/structural/corners-12'
    active = aft and not args.corners12
    fit = apply_survey(model, (LAYOUT if active else corners/'panel-layout.json') if aft else OLD_LAYOUT)
    recipe = json.loads((ROOT / 'site/assets/earl-deck-model.json').read_text())
    install_deck(model, recipe, donor_datums(model.doc)[0])
    release = json.loads((ROOT/'site/structural/field-11-release.json').read_text()) if args.shell11 else (FIELD10 if args.field10 else RELEASE)
    if args.shoulder21:
        release = json.loads((ROOT/'site/structural/shoulder-21/release.json').read_text())
    if args.floor20:
        release = json.loads((ROOT/'site/structural/fixed-floor-20/release.json').read_text())
    if args.perimeter19:
        release = json.loads((ROOT/'site/structural/perimeter-19/release.json').read_text())
    if args.stations18:
        release = json.loads((ROOT/'site/structural/stations-18/release.json').read_text())
    if args.returns17:
        release = json.loads((ROOT/'site/structural/returns-17/release.json').read_text())
    if args.deck16:
        release = json.loads((ROOT/'site/structural/rail-16/release.json').read_text())
    if args.corners15:
        release = json.loads((ROOT/'site/structural/corner-15/release.json').read_text())
    if args.portal14:
        release = json.loads((ROOT/'site/structural/front-14/release.json').read_text())
    if args.frame13:
        release = json.loads((ROOT/'site/structural/seam-truss/release.json').read_text())
    if args.corners12:
        release = json.loads((corners/'release.json').read_text())
    perimeter = json.loads((ROOT/'site'/release['perimeter']).read_text()) if 'perimeter' in release else {}
    install_folding_floor(model, donor_datums(model.doc)[0], aft, clips=args.corners12, seam_truss=active,
                          trim=perimeter.get('coreTrimPerSideIn', 0)*INCH)
    install_field_fit(model)
    if not args.field10:
        register_totes(model, fit.shift[-1])
        survey = json.loads((ROOT / 'site' / release['survey']).read_text())
        scene = model.doc['scenes'][model.doc.get('scene', 0)]
        scene['extras']['survey_photographic_observations'] = survey['photographic_observations']
        model.doc['asset']['extras'].update(model_revision=release['revision'], asset_version=release['assetVersion'])
    if aft:
        model.doc['asset']['extras'].update(roof_iteration=DESIGN_FLOOR['revision'],floor_design_revision=DESIGN_FLOOR['revision'],
                                           structural_geometry=release['floor'],structural_iteration=DESIGN_FLOOR['revision'],
                                           donor_fit_revision=FIELD10['revision'])
    if active:
        install_display(model)
        install_sub_rack(model)
        install_earl_photos(model)
        install_rear_joint(model)
        install_warning_lamps(model)
        underbody = json.loads((ROOT/'site/survey-results/underbody.json').read_text())
        install_underbody(model, underbody)
        if not args.frame13:
            scene['extras']['undercarriage'] = install_undercarriage(model, underbody['undercarriage'])
        cabin = underbody['cabin']
        cabin_path = release.get('passengerCabin')
        passenger_fit = json.loads((ROOT/'site'/cabin_path).read_text()) if cabin_path else None
        tubs = install_wheel_tubs(model, cabin['finishedFloorAboveGroundIn'] * INCH, passenger_fit['wheelTubs']) if passenger_fit else {}
        install_openings(model, cabin, [t.floor_cut() for t in tubs.values()])
        install_exterior(model)
        install_mirrors(model)
        install_cabin_furniture(model, passenger_fit, tubs)
        install_generator_hoist(model)
        fit_visual_outlet(model,BODY['generatorOutlet'],json.loads(LAYOUT.read_text())['pieces'])
        install_seam_trusses(model, release['frame'])
        if 'frontPortal' in release:
            install_front_portal(model, release['frontPortal'])
        if 'cornerSupports' in release:
            install_corner_angles(model, release['cornerSupports'])
            model.doc['asset']['extras'].update(structural_iteration=release['revision'], structural_geometry=release['cornerSupports'],
                                             rear_roof_frame_method='Four corner pickups and R1–R8 seam feet')
        if path := release.get('permanentDeck'):
            from rail_station16 import install_rail_station
            install_rail_station(model, path, underbody['undercarriage'], release.get('endConnections'), release.get('cabinStations'), release.get('perimeter'))
            model.doc['asset']['extras'].update(structural_geometry=release.get('cabinStations') or release.get('endConnections', path), rear_roof_frame_method=('HSS corners, continuous side trusses and two cabin stations' if 'cabinStations' in release else 'Rectangular posts, continuous side trusses and row-three bearer'))
            if 'perimeter' in release:
                model.doc['asset']['extras'].update(structural_geometry=release['perimeter'],
                                                    rear_roof_frame_method=scene['extras']['Deck concept'])
    if floor_path := release.get('fixedFloor'):
        from fixed_floor20 import install_fixed_floor
        install_fixed_floor(model, floor_path)
    if path := release.get('shoulderRails'):
        from shoulder21 import install_shoulders
        install_shoulders(model, path)
    if path := release.get('bowFooters'):
        from bow22 import install_bow_footers
        install_bow_footers(model, path)
    if active and release.get('flameEffectStudy'):
        from earl_event_fit import install_flame_study
        install_flame_study(model, release['flameEffectStudy'])
    apply_panel_skin(model, ACTIVE_SKIN if active else ROOT/'reference/panels'/('field10-skin.json' if args.field10 else 'field11-skin.json'))
    model.save(args.destination or MODELS / release['glb'])
