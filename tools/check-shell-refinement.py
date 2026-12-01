"""Compare the live Rev 10 and Rev 11 meshes, including the finite rear panels."""
import argparse
import json
from pathlib import Path
import runpy

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix, sheet_sources, transform_points
from survey_fit import donor_datums, INCH, ROOT

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']


def tote_groups(model):
    doc = model.doc
    groups = {'Left': {}, 'Right': {}}
    def visit(index, parent):
        node = doc['nodes'][index]
        world = parent @ node_matrix(node)
        side, _, part = node['name'].partition('_')
        if side in groups and part.startswith(('tote_', 'wood_insert_', 'yellow_rim_', 'source_cylinder_')):
            group = groups[side]
            assert part not in group
            group[part] = np.vstack([
                transform_points(read_accessor(model, p['attributes']['POSITION']), world)
                for p in doc['meshes'][node['mesh']]['primitives']
            ])
        for child in node.get('children', []):
            visit(child, world)
    for root in doc['scenes'][doc['scene']]['nodes']:
        visit(root, np.eye(4))
    return groups


def clip(poly, axis, boundary, sense):
    """Clip a finite triangle/polygon to one closed half-space."""
    out = []
    for start, end in zip(poly, np.roll(poly, -1, axis=0)):
        a, b = sense*(start[axis]-boundary), sense*(end[axis]-boundary)
        if a >= 0:
            out.append(start)
        if (a < 0) != (b < 0):
            out.append(start + a/(a-b)*(end-start))
    return np.asarray(out)


def panel_sections(model, box):
    for pid, source in sheet_sources(model).items():
        prim = source['prim']
        pts = transform_points(read_accessor(model, prim['attributes']['POSITION']), source['world'])
        if np.any(pts.max(0)[1:] < box[0,1:]) or np.any(pts.min(0)[1:] > box[1,1:]):
            continue
        for triangle in pts[read_accessor(model, prim['indices']).reshape(-1,3)]:
            polygon = triangle
            for axis in [1, 2]:
                for index, sense in [(0,1), (1,-1)]:
                    if len(polygon):
                        polygon = clip(polygon, axis, box[index,axis], sense)
            if len(polygon):
                yield pid, polygon[:,0].min(), polygon[:,0].max()


def check(previous, current):
    old, new = tote_groups(previous), tote_groups(current)
    doc = current.doc
    scene = doc['scenes'][doc['scene']]['extras']
    release = json.loads((ROOT/'site/assets/vehicle-release.json').read_text())
    survey = json.loads((ROOT/'site'/release['survey']).read_text())
    assert doc['asset']['extras']['model_revision'] == release['revision']
    for source, target in [('measurements','survey_field_readings'), ('inferences','survey_inferences'),
                           ('photographic_observations','survey_photographic_observations'), ('unmeasured','survey_unmeasured')]:
        assert survey[source] == scene[target]
    last_bumper = donor_datums(previous.doc)[-1]
    donor = Model(ROOT/'site/assets/models/earl-roof-attachment-study.glb')
    shift = donor_datums(doc)[-1] - donor_datums(donor.doc)[-1]
    assert np.isclose(last_bumper, donor_datums(doc)[-1]) and shift < 0
    results = []
    for side in old:
        assert len(old[side]) == 11 and old[side].keys() == new[side].keys()
        for key in old[side]:
            np.testing.assert_allclose(new[side][key], old[side][key] + [shift,0,0], rtol=0, atol=2e-6)
        points = np.vstack(list(new[side].values()))
        box = np.array([points.min(0), points.max(0)])
        sections = list(panel_sections(current, box))
        old_end = box[1,0] - shift
        assert any(lo <= old_end and hi >= box[0,0]-shift for _,lo,hi in sections)
        assert not any(lo <= box[1,0] and hi >= box[0,0] for _,lo,hi in sections)
        skin = min(lo for _,lo,hi in sections if lo > box[1,0])
        assert box[0,0] > last_bumper
        results.append((side, box, skin))
        print(f'{side}: old aft projection {(old_end-skin)/INCH:.2f} in; '
              f'new longitudinal gap {(skin-box[1,0])/INCH:.2f} in; shift {shift/INCH:.2f} in.')
    return results, shift, last_bumper


def diagram(results, shift, bumper):
    # A registered top projection. The rear skin line is the nearest sheet point
    # within each tote assembly's vertical and lateral envelope.
    scale = 255
    def x(world): return 42 + (world-bumper)*scale
    def y(world): return 101 + (1.50-world)*scale
    # The two assemblies are mirrored; draw one at a legible size.
    _, box, skin = results[0]
    left, right, aft = x(box[0,0]), x(box[1,0]), x(box[1,0]-shift)
    top, bottom = y(box[1,2]), y(box[0,2])
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 520 304" role="img" aria-labelledby="title desc">
<title id="title">Rear tote and sheep skin, viewed from above</title>
<desc id="desc">The dashed Rev 10 footprint crossed the rear skin. The solid Rev 11 footprint sits forward of the skin. Both sides share this fit.</desc>
<rect width="520" height="304" rx="10" fill="#201e26"/>
<g font-family="monospace" font-size="14" fill="#eeeaf1">
<text x="22" y="31">Plan view · driver side</text>
<text x="22" y="294" fill="#d1ffe9">Forward shift {-shift/INCH:.2f} in · rear gap {(skin-box[1,0])/INCH:.2f} in</text>
<text x="22" y="57" fill="#c3bacb">Front ←</text><text x="412" y="57" fill="#c3bacb">→ Rear</text>
<path d="M42 85V244" stroke="#a8a4b1" stroke-width="4"/>
<rect x="{left:.2f}" y="{top:.2f}" width="{right-left:.2f}" height="{bottom-top:.2f}" rx="2" fill="#36564e" stroke="#a1e4c9" stroke-width="3"/>
<rect x="{left-shift*scale:.2f}" y="{top:.2f}" width="{right-left:.2f}" height="{bottom-top:.2f}" rx="2" fill="none" stroke="#ffc581" stroke-width="2" stroke-dasharray="6 5"/>
<path d="M{x(skin):.2f} 83V244" stroke="#e9a5d8" stroke-width="4"/>
<text x="22" y="272" fill="#c3bacb">Earl bumper</text><text x="{x(skin)-40:.2f}" y="272" fill="#e9a5d8">Rear skin</text>
<text x="{left+12:.2f}" y="{(top+bottom)/2:.2f}" fill="#d1ffe9">Rev 11</text>
<text x="{aft+6:.2f}" y="{bottom-6:.2f}" fill="#ffc581">Rev 10</text>
</g></svg>
'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous', type=Path)
    parser.add_argument('current', type=Path)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    picture = diagram(*check(Model(args.previous), Model(args.current)))
    target = ROOT/'site/assets/images/earl/rev11-tote-fit.svg'
    if args.write:
        target.write_text(picture)
    else:
        assert target.read_text() == picture, 'Stale tote section diagram'
