"""Check the two connected channel skins on the exported donor, including their joins."""
from collections import Counter
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from field10 import INCH, SURVEY, rail, reading
from survey_fit import ROOT, donor_datums


def verify(model):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name'] == 'DONOR_BUS')
    nodes = {doc['nodes'][i]['name']: doc['nodes'][i] for i in donor['children']}
    scene = doc['scenes'][doc.get('scene',0)]['extras']
    front, front_axle, rear_axle, rear = donor_datums(doc)
    materials = doc['materials']
    web = SURVEY['inferences']['chassis_rail_geometry']['web_thickness'] * INCH
    lower, upper = reading('CH-004')*INCH, reading('CH-005')*INCH
    for side in ['driver', 'passenger']:
        spans, sections = [], []
        for title, role in [('Front chassis section','chassis_rail'), ('Chassis rail transition','rail_transition'),
                            ('Rear chassis section','chassis_rail')]:
            node = nodes[f'Bus__{title} {side}']
            assert node['extras']['road_retained'] and node['extras']['underbody_role'] == role
            assert not any(k in node for k in ('translation','rotation','scale','matrix'))
            prim, = doc['meshes'][node['mesh']]['primitives']
            assert materials[prim['material']]['name'].startswith('Workshop_bus_Chassis_')
            points = read_accessor(model, prim['attributes']['POSITION'])
            triangles = points[read_accessor(model, prim['indices']).reshape(-1,3)].astype(float)
            sections.append(triangles)
            span = (points[:,0].min(), points[:,0].max())
            spans.append(span)
            if role == 'chassis_rail':
                end = node['extras']['end']
                outer, inner, bottom, top = rail(end)
                np.testing.assert_allclose([abs(points[:,2]).min(), abs(points[:,2]).max(),
                                            points[:,1].min(), points[:,1].max()],
                                           [inner/2, outer/2, bottom, top], rtol=0, atol=1e-6)
                # The exposed endpoint must have the physical C area, including
                # the web between the two flanges, and must be closed outward.
                endpoint = span[0 if end == 'front' else 1]
                cap = triangles[np.all(triangles[:,:,0] == endpoint, axis=1)]
                areas = np.cross(cap[:,1]-cap[:,0], cap[:,2]-cap[:,0])[:,0] / 2
                assert (areas < 0).all() if end == 'front' else (areas > 0).all()
                np.testing.assert_allclose(abs(areas).sum(),
                                           (outer-inner)/2*(lower+upper)+(top-bottom-lower-upper)*web,
                                           rtol=0, atol=1e-7)
        np.testing.assert_allclose([spans[0][1], spans[1][1]], [spans[1][0], spans[2][0]], atol=1e-6, rtol=0)
        assert front-1e-6 <= spans[0][0] <= scene['portal_x_world_m']['front'] < front_axle < spans[0][1]
        assert spans[1][0] < rear_axle < spans[1][1] < scene['portal_x_world_m']['rear'] <= spans[2][1] <= rear+1e-6
        skin = np.concatenate(sections)
        # No hidden caps at the section changes. After welding UV/normal copies,
        # every geometric edge belongs to exactly two oppositely wound triangles.
        planes = skin[np.ptp(skin[:,:,0], axis=1) < 1e-7, 0, 0]
        np.testing.assert_allclose(np.unique(planes), [spans[0][0], spans[2][1]], atol=1e-6, rtol=0)
        _, faces = np.unique(skin.reshape(-1,3).round(6), axis=0, return_inverse=True)
        faces = faces.reshape(-1,3)
        edges = Counter((a,b) for tri in faces for a,b in zip(tri,np.roll(tri,-1)))
        assert all(a!=b and count==1 and edges[b,a]==1 for (a,b),count in edges.items())
    print('Verified two continuous, outward-wound chassis channels with no interior end caps.')


if __name__ == '__main__':
    Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    verify(Model(Path(sys.argv[1])))
