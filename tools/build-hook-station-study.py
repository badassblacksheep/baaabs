"""Export the two bumper-end cutaways from Earl's published Rev 15 GLB."""
import argparse
import json
from pathlib import Path
import runpy
import sys

import numpy as np


def export(project, output):
    tools = project / 'tools'
    sys.path.insert(0, str(tools))
    from dj_booth import block
    from field10 import INCH
    from panel_patterns import clip
    road = runpy.run_path(str(tools / 'check-corner-road.py'))
    model_type = runpy.run_path(str(tools / 'build-animated-eyes.py'))['Model']
    source = project / 'site/assets/models/baaabs-earl-iteration15.glb'
    parts, _, revision, _ = road['load_scene'](source)
    if str(revision) != '15':
        raise ValueError('Expected the Rev 15 mesh')
    by_name = {p.name: p for p in parts}
    donors = [p for p in parts if p.group in {'donor', 'tires', 'mirrors'}]
    output.mkdir(parents=True, exist_ok=True)
    reports = {}
    palette = {
        'chassis': [0.15, 0.21, 0.24], 'channel': [0.025, 0.40, 0.45],
        'hook': [0.32, 0.35, 0.38], 'plates': [0.27, 0.43, 0.47],
        'post': [0.96, 0.022, 0.33], 'lower': [0.58, 0.94, 0.015],
        'guide': [1.0, 0.49, 0.045], 'higher': [0.91, 0.17, 0.045],
        'context': [0.21, 0.24, 0.29],
    }

    def triangles(faces):
        return np.asarray([[p[0], p[i], p[i+1]] for p in faces for i in range(1, len(p)-1)])

    def boxed(bounds):
        return triangles(block(*bounds.T.ravel()))

    def collisions(bounds):
        matrix = road['box_matrix'](bounds)
        return sorted(p.name.removeprefix('Bus__') for p in donors
                      if np.all(np.minimum(bounds[1], p.box[1]) > np.maximum(bounds[0], p.box[0]))
                      and road['crosses_box'](matrix, p))

    for end in ('front', 'rear'):
        title = end.title()
        channel = by_name[f'Bus__{title} End channel'].box
        station = channel[:, 0].mean()
        posts = [by_name[f'Corner 15 | {end} {side} corner angle post'] for side in ('driver', 'passenger')]
        arm = by_name[f'Corner 15 | {end} driver corner outrigger'].box
        beam = arm.copy()
        beam[:, 2] = [posts[1].box[0, 2], posts[0].box[1, 2]]
        if any(not np.isclose(beam[1, 1], p.box[0, 1])
               or not np.allclose(beam[:, 0], p.box[:, 0]) for p in posts):
            raise ValueError('The low trial should bear under the entire footprint of both posts')
        checks = {'lowerHits': collisions(beam), 'higherHits': set(),
                  'bottomIn': round(beam[0, 1], 2), 'spanIn': round(np.ptp(beam[:, 2]), 2),
                  'foreAftOffsetIn': round(abs(beam[:, 0].mean()-station), 3)}
        # Empty glTF uses the same binary writer/accessor conventions as the donor.
        model = model_type.__new__(model_type)
        model.bin, model.tracks, model.accessor_cache = bytearray(), {}, {}
        model.doc = dict(asset={'version':'2.0', 'generator':'BAAABS hook-station cutaway'},
                         scene=0, scenes=[{'nodes':[]}], nodes=[], meshes=[], materials=[],
                         accessors=[], bufferViews=[])
        for label, rgb in palette.items():
            alpha = 0 if label in {'higher', 'context'} else 1
            model.doc['materials'].append(dict(name=label, doubleSided=True,
                alphaMode='BLEND' if alpha == 0 else 'OPAQUE',
                pbrMetallicRoughness={'baseColorFactor':[*rgb, alpha],
                                      'roughnessFactor':0.72, 'metallicFactor':0.15}))

        def draw(name, tris, label):
            points = np.asarray(tris) - [station, 0, 0]
            vertices, indices = np.unique((points.reshape(-1,3)*INCH).astype('f'), axis=0, return_inverse=True)
            attrs = {'POSITION':model.accessor(vertices.tolist(), 3)}
            primitive = dict(attributes=attrs, indices=model.accessor(indices.ravel().tolist(), 1, True),
                             material=list(palette).index(label))
            index = len(model.doc['meshes'])
            model.doc['meshes'].append({'name':name, 'primitives':[primitive]})
            model.doc['scenes'][0]['nodes'].append(len(model.doc['nodes']))
            model.doc['nodes'].append({'name':name, 'mesh':index})

        def cropped(part, axis, value, sign):
            point = np.eye(3)[axis]*value
            return triangles(poly for tri in part.tris
                             if len(poly := clip(tri, point, np.eye(3)[axis], sign)) >= 3)

        inward = 1 if end == 'front' else -1
        for p in donors:
            name = p.name.removeprefix('Bus__')
            if name in {f'{title} chassis section driver', f'{title} chassis section passenger'}:
                draw(name, cropped(p, 0, station+inward*28, -inward), 'chassis')
            elif name == f'{title} End channel':
                draw(name, p.tris, 'channel')
            elif name.startswith(f'{title} Tow hook') or (end == 'rear' and 'hook' in name.lower() and 'Rear' in name):
                draw(name, p.tris, 'hook')
            elif name in {f'{title} Rail attachment plates', f'{title} Channel fasteners', f'{title} Round underside pads'}:
                draw(name, p.tris, 'plates')
            elif name in {f'{title} bumper', 'Entrance step risers', 'Entrance stairwell side sheets',
                          'Engine bay Cooler header tanks', 'Engine bay Stepped lower casting'}:
                if np.min(abs(p.box[:,0]-station)) < 40:
                    subset = cropped(p, 0, station+inward*28, -inward)
                    if len(subset):
                        draw(name, subset, 'context')
        draw('Independent transverse member | size envelope only', boxed(beam), 'lower')
        for p in posts:
            draw(p.name, cropped(p, 1, 51, -1), 'post')
            side = 1 if p.box.mean(0)[2] > 0 else -1
            high = channel.copy()
            high[:,2] = sorted([channel[int(side > 0), 2], p.box[int(side > 0), 2]])
            draw('Factory-height straight extension envelope', boxed(high), 'higher')
            checks['higherHits'].update(collisions(high))
            # These broken lines identify unresolved load transfer between different elevations.
            # They carry no modeled stiffness and are deliberately not solid brackets or bolts.
            rail = by_name[f'Bus__{title} chassis section '+('driver' if side > 0 else 'passenger')].box
            web = rail[int((end == 'front') == (side > 0)), 2]
            start = np.array([beam[:,0].mean(), beam[1,1], web])
            stop = np.array([station, rail[0,1], web])
            for i in range(6):
                center = start + (stop-start)*(i+0.5)/6
                draw('Rail-end attachment zone | unresolved', boxed(np.stack((center-0.60, center+0.60))), 'guide')
        if end == 'rear':
            hook = by_name['Bus__Rear Tow hook driver']
            checks['hookForeAftGapIn'] = round(float(beam[0,0] - hook.box[1,0]), 2)
        checks['higherHits'] = sorted(checks['higherHits'])
        reports[end] = checks
        model.save(output / f'{end}.glb')
    (output/'fit.json').write_text(json.dumps(reports, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    export(args.project, args.output or args.project/'site/model/hook-stations')
