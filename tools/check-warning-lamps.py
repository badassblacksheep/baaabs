"""Verify all four black warning lamps, their seated bezels and open-bottom visors."""
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_warning_lamps import DESIGN, FrontFace, ROOT


def verify(model):
    face = FrontFace(model)
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name'] == 'DONOR_BUS')
    lamps = {n['extras']['warning_lamp']: n for i in donor['children'] for n in [doc['nodes'][i]]
             if 'warning_lamp' in n.get('extras',{})}
    assert len(lamps) == len(DESIGN['landmarks']) == 4
    centers = []
    for item in DESIGN['landmarks']:
        n = lamps[item['position']]
        mount, axes = face.fit(item['centerPx'])
        np.testing.assert_allclose(n['translation'], mount, atol=3e-6, rtol=0)
        assert n['extras']['road_retained'] and axes[2,0] < -.9
        centers.append(mount)
        geometry = {}
        for p in doc['meshes'][n['mesh']]['primitives']:
            material = doc['materials'][p['material']]
            if material['name'] == 'Workshop_bus_Warning_cap_paint':
                assert 'baseColorTexture' in material['pbrMetallicRoughness']
                assert 'TEXCOORD_0' in p['attributes']
                continue
            assert 'emissiveTexture' not in material and not any(material.get('emissiveFactor', []))
            assert max(material['pbrMetallicRoughness']['baseColorFactor'][:3]) < .04
            verts = read_accessor(model,p['attributes']['POSITION'])
            index = read_accessor(model,p['indices']).reshape(-1,3)
            a,b,c = verts[index].transpose(1,0,2)
            assert np.all(np.linalg.norm(np.cross(b-a,c-a),axis=1)>1e-9)
            np.testing.assert_allclose(np.linalg.norm(read_accessor(model,p['attributes']['NORMAL']),axis=1),
                                       1.,atol=2e-6)
            geometry[material['name'].rsplit('_',1)[1]] = verts @ axes.T
        assert set(geometry) == {'bezel','lens','visor'}
        radius = n['extras']['bezel_radius_m']
        bezel = geometry['bezel']
        # Every back-rim sample touches the actual triangle surface. At the same
        # polar angle the other bezel rings sit entirely ahead of that contact.
        back_distance = face.back_distances(mount + bezel @ axes, axes[2])
        assert np.min(-back_distance) > -2e-6
        contact = bezel[abs(back_distance)<2e-6]
        assert len(contact)>=16 and np.ptp(contact[:,0])>1.98*radius and np.ptp(contact[:,1])>1.98*radius
        hood = geometry['visor']
        assert hood[:,2].max() >= bezel[:,2].max()+DESIGN['visorProjectionM']-.0011
        assert np.hypot(hood[:,0],hood[:,1]).min() >= radius
        assert hood[:,1].min() > -radius*.25  # the lower half of the lens is uncovered
        assert hood[:,1].max() > radius
        lens = geometry['lens']
        np.testing.assert_allclose(np.ptp(lens[:,:2],axis=0),2*radius*DESIGN['lensDiameterFraction'],atol=2e-6)
        assert np.ptp(lens[:,2]) > .99*DESIGN['lensRiseM']
    assert centers[0][2] < centers[1][2] < 0 < centers[2][2] < centers[3][2]
    print('Verified four photo-registered, road-retained black lenses and four open projecting visors.')


if __name__=='__main__':
    Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    verify(Model(Path(sys.argv[1])))
