"""Check the two connected channel skins on the exported donor, including their joins."""
from collections import Counter
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from field10 import INCH, SURVEY, rail, reading
from survey_fit import ROOT, donor_datums


def verify_undercarriage(model, nodes):
    """Check the exported material, hook orientation, bumper fit and hub alignment."""
    doc = model.doc
    def triangles(label):
        node = nodes['Bus__'+label]
        assert node['extras']['road_retained']
        prim, = doc['meshes'][node['mesh']]['primitives']
        assert doc['materials'][prim['material']]['name'].startswith('Workshop_bus_Chassis_')
        pts = read_accessor(model,prim['attributes']['POSITION'])
        return pts[read_accessor(model,prim['indices']).reshape(-1,3)]

    def verify_old_channel(end,bumper):
        mesh = triangles(end+' End channel')
        pts = mesh.reshape(-1,3)
        inside = (pts[:,0]-bumper)*(1 if end=='Front' else -1)
        assert inside.min()>0 and inside.max()<.4
        rail_width = rail(end.lower())[0]
        assert pts[:,2].min() < -rail_width/2 and pts[:,2].max() > rail_width/2
        # The folded channel is a closed solid, including the walls of the holes.
        _, ids = np.unique(pts.round(6),axis=0,return_inverse=True)
        edges = Counter((a,b) for tri in ids.reshape(-1,3) for a,b in zip(tri,np.roll(tri,-1)))
        assert all(a!=b and count==1 and edges[b,a]==1 for (a,b),count in edges.items())

    nose, steer, drive, tail = donor_datums(doc)
    for end, bumper, axle in [('Front',nose,steer),('Rear',tail,drive)]:
        surveyed = 'end_hardware_survey' in doc['scenes'][doc['scene']]['extras'].get('undercarriage',{})
        if not surveyed:
            verify_old_channel(end,bumper)
        label = 'Steering knuckles and hubs' if end=='Front' else 'Drive axle housing and hubs'
        hubs = triangles(end+' '+label).reshape(-1,3)
        for side in (-1,1):
            ring = hubs[np.isclose(hubs[:,2]*side,(hubs[:,2]*side).max())]
            center = (ring.min(0)+ring.max(0))/2
            rim = nodes[f'Bus__{end} tire {-side} rim']['translation']
            np.testing.assert_allclose(center,rim,atol=1e-6,rtol=0)
            np.testing.assert_allclose(center[0],axle,atol=1e-6,rtol=0)
    hooks = [triangles('Rear Tow hook '+side).reshape(-1,3) for side in ('driver','passenger')]
    assert len([n for n in nodes if ' Tow hook ' in n]) == (4 if surveyed else 2)
    for pts in hooks:
        top = pts[:,1].max()
        bottom = pts[:,1].min()
        assert 0 < bottom < top < (rail('rear')[3] if surveyed else rail('rear')[2])
        # The tip curls toward the axle with an open throat above it.
        lower = pts[pts[:,1] < (bottom+top)/2]
        tip = lower[lower[:,0] < lower[:,0].min()+.004]
        assert bottom+.015 < tip[:,1].mean() < top-.045
        heel = lower[lower[:,0] > lower[:,0].max()-.01]
        assert heel[:,0].mean()-tip[:,0].mean() > .09
    offset = hooks[0][:,2].mean()-hooks[1][:,2].mean()
    np.testing.assert_allclose(hooks[0]-hooks[1],np.broadcast_to([0,0,offset],hooks[0].shape),atol=1e-6)
    print('Verified rear hook geometry and four coaxial wheel ends.')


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
        # The Rev 15 corner post can extend beyond the rail end. Its return
        # connects to the web plate further inboard. Check that actual pickup.
        # Rev 21 retains the donor channels but has no added pickups.
        pickups = dict(scene['portal_x_world_m'])
        if 'shoulder_rails' in scene or 'bow_footers' in scene:
            assert 'corner_supports' not in scene
            pickups = {'front': spans[0][0], 'rear': spans[2][1]}
        if 'corner_supports' in scene:
            from body_workshop import world_meshes
            from survey_deck import mesh_bounds
            for node, world in world_meshes(model):
                meta = node.get('extras', {})
                if meta.get('floor_role') == 'provisional bolt-on web plate' and meta['side'] == side:
                    lo, hi = mesh_bounds(model, node, world)[:, 0]
                    span = spans[0] if meta['end'] == 'front' else spans[2]
                    assert span[0]-1e-6 <= lo <= hi <= span[1]+1e-6
                    pickups[meta['end']] = (lo+hi)/2
        if 'rail_station_design' in scene:
            pickups['rear'] = spans[2][1]  # Flange engagement checked on the exported channel.
        assert front-1e-6 <= spans[0][0] <= pickups['front'] < front_axle < spans[0][1]
        assert spans[1][0] < rear_axle < spans[1][1] < pickups['rear'] <= spans[2][1] <= rear+1e-6
        skin = np.concatenate(sections)
        # No hidden caps at the section changes. After welding UV/normal copies,
        # every geometric edge belongs to exactly two oppositely wound triangles.
        planes = skin[np.ptp(skin[:,:,0], axis=1) < 1e-7, 0, 0]
        np.testing.assert_allclose(np.unique(planes), [spans[0][0], spans[2][1]], atol=1e-6, rtol=0)
        _, faces = np.unique(skin.reshape(-1,3).round(6), axis=0, return_inverse=True)
        faces = faces.reshape(-1,3)
        edges = Counter((a,b) for tri in faces for a,b in zip(tri,np.roll(tri,-1)))
        assert all(a!=b and count==1 and edges[b,a]==1 for (a,b),count in edges.items())
    release = json.loads((ROOT/'site/assets/vehicle-release.json').read_text())
    if doc['asset']['extras'].get('asset_version') == release['assetVersion']:
        verify_undercarriage(model, nodes)
    print('Verified two continuous, outward-wound chassis channels with no interior end caps.')


if __name__ == '__main__':
    Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    verify(Model(Path(sys.argv[1])))
