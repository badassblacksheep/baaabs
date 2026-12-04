"""Check rendered donor surfaces, articulated trim and the rear lamp pressings."""
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_exterior import DESIGN, Skin, fit_pair, fit_rear
from earl_photos import ROOT
from earl_warning_lamps import DESIGN as LAMP


def verify(model):
    doc=model.doc
    nodes={n['name']:n for n in doc['nodes']}
    def parts(node):
        return doc['meshes'][node['mesh']]['primitives']
    def textures(node):
        return [doc['materials'][p['material']]['name'] for p in parts(node)
                if 'baseColorTexture' in doc['materials'][p['material']]['pbrMetallicRoughness']]
    for key,node in nodes.items():
        if 'mesh' not in node:
            continue
        if (key.startswith(('Bus__Curb ','Bus__Front warning lamp','Bus__Rear warning lamp','Bus__Entrance '))
                or key in ('Bus__Front fascia','Bus__Rear fascia','Bus__Front bumper','Bus__Rear bumper')
                or node.get('extras',{}).get('exterior_surface')):
            assert not textures(node), key
        if key.startswith(('Bus__Driver lower skin','Bus__Driver glazing band','Bus__Driver luggage hatch')) and not key.endswith(' jamb'):
            assert 'Workshop_bus_Shop_photographs' in textures(node),key

    for label,feature in [('Curb luggage hatch forward','forward luggage latch'),
                          ('Curb luggage hatch aft','aft luggage latch'),('Curb emergency exit','emergency exit release')]:
        parent=nodes['Bus__'+label]
        child,=[doc['nodes'][i] for i in parent['children'] if doc['nodes'][i]['name']=='Bus__Curb '+feature]
        assert parent['extras']['earlMotion']['group'] in ('bays','exits') and not textures(child)

    face=Skin(model,[nodes['Bus__Rear fascia']],'Rear')
    rectify=fit_rear(face)
    rear=[n for n in nodes.values() if n.get('extras',{}).get('rear_warning_lamp')]
    assert len(rear)==4
    for n,(_,center,_) in zip(rear,DESIGN['rear']['warningPairs'],strict=True):
        info=n['extras']
        mount,axes=face.fit(info['elevation_m'])
        np.testing.assert_allclose(n['translation'],mount,atol=1e-6)
        assert axes[2,0]>.88 and info['road_retained']
        assert np.linalg.norm(rectify(center)-info['elevation_m'])<.035
        slots={doc['materials'][p['material']]['name'].split('_')[-1]:p for p in parts(n)}
        assert set(slots)=={'bezel','visor','lens'}
        def local(role):
            return read_accessor(model,slots[role]['attributes']['POSITION'])@axes.T
        bezel,hood,lens=[local(k) for k in ('bezel','visor','lens')]
        depth=face.back_distances(mount+bezel@axes,axes[2])
        assert abs(depth).min()<1e-6 and depth.max()<2e-6
        assert hood[:,1].min()>-.25*info['bezel_radius_m'] and lens[:,1].min()<-.75*info['bezel_radius_m']
        reach=hood[:,2].max()-bezel[:,2].max()
        assert .09<reach<.20
        assert abs(reach-info['visor_projection_m'])<.002
        np.testing.assert_allclose(np.ptp(lens[:,0]),2*info['bezel_radius_m']*LAMP['lensDiameterFraction'],atol=2e-6)
    for key,table in [('front','tiesShopTo01'),('rear','ties09To08')]:
        warp=fit_pair(DESIGN[key],table)
        residual=[np.linalg.norm(warp(q)-p) for _,l,lo,r,ro,_ in DESIGN[key]['roadLights']
                  for p,q in ((l,lo),(r,ro))]
        assert np.median(residual)<12 and max(residual)<20,(key,residual)
    print(f"Verified painted end caps and curb, driver photo mapping, moving trim, and four rear visors ({reach*1000:.0f} mm projection).")


if __name__=='__main__':
    Model=runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    verify(Model(Path(sys.argv[1])))
