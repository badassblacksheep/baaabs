"""Check rendered donor surfaces, articulated trim and the rear lamp pressings."""
from pathlib import Path
import json
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_exterior import DESIGN, REFERENCE, Skin, fit_pair, fit_rear
from earl_photos import ROOT
from earl_warning_lamps import DESIGN as LAMP


def verify_badges(model, nodes, rear_project):
    """Probe real triangle depths at letter faces, counters and the stamped front cover."""
    from earl_exterior import FrontFace, PHOTOS
    config=json.loads((REFERENCE/'thomas-badge.json').read_text())
    front=FrontFace(model)
    def front_project(pixel):
        x,y=np.array(pixel)+PHOTOS['front']['cropXYWH'][:2]
        mid=PHOTOS['front']['frontCenterX']
        a,b=(front.sample([col,y])[[2,1]] for col in (mid,mid+160))
        return a+(b-a)*(x-mid)/160

    def triangles(node, material):
        ps=model.doc['meshes'][node['mesh']]['primitives']
        p,=[p for p in ps if model.doc['materials'][p['material']]['name']==material]
        return read_accessor(model,p['attributes']['POSITION'])[read_accessor(model,p['indices']).reshape(-1,3)]

    extras=model.doc['scenes'][model.doc.get('scene',0)]['extras']['earl_exterior']
    for end,project,sign,key in [('Front',front_project,-1,'front_badge_target_m'),('Rear',rear_project,1,'badge_target_m')]:
        badge=nodes[f'Bus__{end} Thomas Built Buses badge']
        assert badge['extras']['road_retained']
        left,right=map(project,config['mounts'][end]['endpoints'])
        width=right[0]-left[0]
        scale=width/config['widthUnits']
        center=(left+right)/2
        def probe(pixel,tri):
            uv=tri[:,:,[2,1]]*[-sign,1]
            a,b,c=uv.transpose(1,0,2)
            matrix=np.stack((b-a,c-a),axis=2)
            keep=abs(np.linalg.det(matrix))>1e-12
            p=center+(np.asarray(pixel)-[config['widthUnits']/2,config['heightUnits']/2])*[scale,-scale]
            w=np.linalg.solve(matrix[keep],(p-a[keep])[:,:,None])[:,:,0]
            weights=np.column_stack((1-w.sum(axis=1),w))
            hit=weights.min(axis=1)>-1e-7
            return sign*(weights[hit]*tri[keep][hit,:,0]).sum(axis=1)
        metal,enamel=[triangles(badge,f'Workshop_bus_Badge_{end}_{role}') for role in ('metal','enamel')]
        for pixel in [(401,162),(705,185),(84,151)]:
            assert not probe(pixel,metal).size and not probe(pixel,enamel).size, (end,pixel)
        assert not probe((113,267),metal).size and probe((113,267),enamel).size
        assert probe((109,280),metal).max()>probe((109,280),enamel).max()+.0006
        np.testing.assert_allclose(np.ptp(metal[:,:,2]),width,atol=.001)
        assert np.linalg.norm(extras[key]-(metal.min(axis=(0,1))+metal.max(axis=(0,1)))/2)<.005
        if end=='Front':
            cover=triangles(nodes['Bus__Front service covers and fleet number'],'Workshop_bus_Exterior_enamel')
            # Both points lie left of the T. The waist is at lid level and the top bar sits in the bed.
            depth=probe((50,145),cover).max()-probe((50,38),cover).max()
            np.testing.assert_allclose(depth,config['mounts'][end]['pressing']['depthMm']/1000,atol=.0004)
            assert probe((50,38),metal).max()>probe((50,38),cover).max()+.002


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
    verify_badges(model,nodes,rectify)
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
    print(f"Verified both raised Thomas badges, pressed front cover, painted end caps and curb, driver photo mapping, moving trim, and four rear visors ({reach*1000:.0f} mm projection).")


if __name__=='__main__':
    Model=runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    verify(Model(Path(sys.argv[1])))
