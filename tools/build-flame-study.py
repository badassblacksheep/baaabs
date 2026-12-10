"""Export only the removable flame-study objects from the current, installed GLB.

Usage: python3 tools/build-flame-study.py [installed.glb] [output-directory]
"""
import argparse
import copy
import json
from pathlib import Path
import runpy

import numpy as np

from body_workshop import world_meshes
from dj_booth import read_accessor
from dj_panel_layout import transform_points
from survey_fit import ROOT
import flame_parts_display


def blank_model(model_type, revision, layout):
    model = model_type.__new__(model_type)
    model.bin, model.tracks, model.accessor_cache = bytearray(), {}, {}
    model.doc = dict(asset={'version':'2.0','generator':'BAAABS flame study'}, scene=0,
        scenes=[{'nodes':[], 'extras':{'revision':revision, 'configuration':layout}}],
        nodes=[], meshes=[], materials=[], bufferViews=[], accessors=[])
    return model


def export(source, dest):
    model_type = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    assembly = model_type(source)
    scene = assembly.doc['scenes'][assembly.doc.get('scene', 0)]
    study = scene['extras']['flame_study']
    model = blank_model(model_type,study['revision'],'Detached exhibit layout')
    material_map = {}
    centers = {}
    bays = []
    roles = []
    for node, world in world_meshes(assembly):
        role = node.get('extras', {}).get('flame_study_role')
        if not role:
            continue
        if node['extras'].get('road_retained') is not False:
            raise ValueError('Every flame effect object must be removable')
        primitives = []
        # Display the two loose controls together between the masts, raised
        # to inspection height. The aft geometry keeps its registered spacing.
        offset = np.zeros(3)
        if role in study['controls']:
            target = study['target_m']
            center = np.array([target[0], 2.0, .14 if role == 'driver' else -.14])
            offset = center - study['controls'][role]
            centers[role] = center.tolist()
        for p in assembly.doc['meshes'][node['mesh']]['primitives']:
            mat = p['material']
            if mat not in material_map:
                material_map[mat] = len(model.doc['materials'])
                model.doc['materials'].append(copy.deepcopy(assembly.doc['materials'][mat]))
            xyz = transform_points(read_accessor(assembly,p['attributes']['POSITION']), world) + offset
            if role == 'bay':
                bays.extend([xyz.min(0), xyz.max(0)])
            attrs = {'POSITION':model.accessor(xyz.tolist(),3)}
            if 'NORMAL' in p['attributes']:
                normal = read_accessor(assembly,p['attributes']['NORMAL']) @ np.linalg.inv(world[:3,:3])
                normal /= np.maximum(np.linalg.norm(normal, axis=1)[:,None], 1e-12)
                attrs['NORMAL'] = model.accessor(normal.tolist(),3)
            indices = read_accessor(assembly,p['indices']).ravel().tolist()
            primitives.append(dict(attributes=attrs,indices=model.accessor(indices,1,True),material=material_map[mat]))
        mesh = len(model.doc['meshes'])
        model.doc['meshes'].append(dict(name=node['name'],primitives=primitives))
        model.doc['scenes'][0]['nodes'].append(len(model.doc['nodes']))
        model.doc['nodes'].append(dict(name=node['name'],mesh=mesh,extras={'flame_study_role':role,'road_retained':False}))
        roles.append(role)
    if roles.count('mast') != 2 or roles.count('driver') != 1 or roles.count('operator') != 1 or 'bay' not in roles:
        raise ValueError('Incomplete detached kit')
    bounds = np.array(bays)
    model.doc['scenes'][0]['extras'].update(controls=centers,
        bays=((bounds.min(0)+bounds.max(0))/2).tolist())
    dest.mkdir(parents=True,exist_ok=True)
    model.save(dest/'flame-effect.glb')
    parts = blank_model(model_type,study['revision'],'Unconnected component references, illustrative display scale')
    flame_parts_display.build(parts)
    parts.save(dest/'loose-parts.glb')


if __name__ == '__main__':
    release = json.loads((ROOT/'site/assets/vehicle-release.json').read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, nargs='?', default=ROOT/'site/assets/models'/release['glb'])
    parser.add_argument('destination', type=Path, nargs='?', default=ROOT/'site/flame-effects')
    args = parser.parse_args()
    export(args.source,args.destination)
