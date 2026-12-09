"""Assemble Earl's openings and export their independent glTF motion clips."""
import math

from earl_apertures import cut_apertures
from earl_cabin_lining import install_cabin_lining
from earl_entry_door import install_entry_door
from earl_service_openings import install_service_openings
from earl_windows import install_earl_windows
from earl_windshield import install_windshield
from field10 import INCH


CLIPS = {'entry': 'Passenger entrance', 'windows': 'Window sashes',
         'exits': 'Emergency exits', 'bays': 'Luggage hatches'}


def install_openings(model, cabin, floor_cuts=()):
    floor = next(n for n in model.doc['nodes'] if n['name'] == 'Bus__Underside')
    mesh = model.doc['meshes'][floor['mesh']]
    local_top = max(model.doc['accessors'][p['attributes']['POSITION']]['max'][1] for p in mesh['primitives'])
    floor['translation'][1] = cabin['finishedFloorAboveGroundIn'] * INCH - local_top
    # Each builder samples the uncut, registered donor before the shell is trimmed.
    outlines = install_entry_door(model, cabin)
    for install in (install_earl_windows, install_service_openings, install_windshield):
        outlines.extend(install(model))
    cut_apertures(model, [*outlines, *floor_cuts])
    install_cabin_lining(model)

    clips = {key: {'name': 'Earl | '+label, 'channels': [], 'samplers': []} for key, label in CLIPS.items()}
    for i, node in enumerate(model.doc['nodes']):
        motion = node.get('extras', {}).get('earlMotion')
        if not motion:
            continue
        clip = clips[motion['group']]
        start, end = motion.get('range', (0, 1))
        assert 0 <= start < end <= 1 and 'matrix' not in node
        times = sorted({0., start, end, 1.})
        if 'translation' in motion:
            path = 'translation'
            closed = node.get(path, [0, 0, 0])
            opened = [p+d for p,d in zip(closed, motion[path], strict=True)]
        else:
            path = 'rotation'
            closed = [0., 0., 0., 1.]
            assert node.get(path, closed) == closed and math.isclose(math.hypot(*motion['axis']), 1.)
            half = motion['angle']/2
            opened = [v*math.sin(half) for v in motion['axis']] + [math.cos(half)]
        values = [closed if t <= start else opened for t in times]
        sampler = {'input': model.accessor(times, 1), 'output': model.accessor(values, len(closed)),
                   'interpolation': 'LINEAR'}
        clip['channels'].append({'sampler': len(clip['samplers']), 'target': {'node': i, 'path': path}})
        clip['samplers'].append(sampler)
    for clip in clips.values():
        if not clip['channels']:
            raise ValueError(f"No moving parts for {clip['name']}")
        model.doc['animations'].append(clip)
    scene = model.doc['scenes'][model.doc.get('scene', 0)]
    scene['extras']['opening_clips'] = {k: clip['name'] for k, clip in clips.items()}
