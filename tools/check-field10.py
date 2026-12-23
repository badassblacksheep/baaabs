"""Measure the live, exported geometry independently of its generation routines."""
import re
import runpy
import sys
from pathlib import Path

import numpy as np

from dj_booth import read_accessor
from dj_panel_layout import node_matrix,transform_points
from field10 import CONFIG, SURVEY, reading, INCH
from survey_fit import donor_datums,ROOT

model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model'](Path(sys.argv[1]))
doc = model.doc
scene = doc['scenes'][doc['scene']]
live = {}
def visit(i,parent):
    n = doc['nodes'][i]
    world = parent@node_matrix(n)
    if 'mesh' in n:
        primitives = doc['meshes'][n['mesh']]['primitives']
        pts = np.concatenate([transform_points(read_accessor(model,p['attributes']['POSITION']),world) for p in primitives])
        live[n['name']] = (n,pts/INCH)
    for child in n.get('children',[]): visit(child,world)
for root in scene['nodes']: visit(root,np.eye(4))
close = lambda a,b: np.testing.assert_allclose(a,b,rtol=0,atol=.003)
meta = doc['asset']['extras']
assert meta.get('donor_fit_revision',meta['structural_iteration'])==CONFIG['revision']
assert scene['extras']['field_survey_date']==SURVEY['last_survey_date']
assert not any('Reference •' in name and 'chassis rail' in name for name in live)
roof = live['Bus__Rolled roof'][1]
# The tape followed the roof centerline, including the shaped cab cap.
crown = np.unique(roof[np.isclose(roof[:,2], 0, atol=.001)], axis=0)
roof_tape = np.linalg.norm(np.diff(crown, axis=0), axis=1).sum()
assert round(roof_tape) == reading('EXT-005'), f"Roof tape {roof_tape:.3f} inches"
# Survey seam stations retain their original longitudinal coordinate system.
station_origin = scene['extras']['roof_front_world_x_m'] / INCH
stations = [reading('ROOF-%03d'%i) for i in range(2,8)]
for k in ('ROOF-009','ROOF-010'): stations.append(stations[-1]+reading(k))
for i,x in enumerate(stations,1):
    node,pts = live[f'Bus__Roof seam R{i}']
    close((pts[:,0].min()+pts[:,0].max())/2-station_origin,x)
    assert np.ptp(pts[:,2])>85 and np.ptp(pts[:,1])>14 and node['extras']['road_retained']
assert len(stations)==sum(n.get('extras',{}).get('field_role')=='roof_seam' for n,_ in live.values())
close(np.diff(donor_datums(doc)/INCH)[:2],[reading('EXT-004'),reading('EXT-002')])
wheel_count=0
for name,(node,points) in live.items():
    if not re.fullmatch(r'Bus__(?:Front tire|Rear (?:inner|tire)) -?1',name): continue
    wheel_count+=1
    close(np.ptp(points[:,0]),reading('WH-001'))
    close(points[:,1].min(),0)
    hub = SURVEY['inferences']['tire_geometry']['provisional_loaded_radius']
    close(points[:,1].max(),hub+reading('WH-001')/2)
    rim = live[name+' rim'][1]
    center = (rim[:,0].min()+rim[:,0].max())/2
    radial = np.hypot(rim[:,0]-center,rim[:,1]-hub)
    assert np.min(abs(radial-reading('WH-002')/2))<.02 and radial.max()>reading('WH-002')/2
assert wheel_count==6
for end,keys in [('front',('CH-001','CH-002','CH-003')),('rear',('CH-009','CH-010','CH-011'))]:
    outside,inside,height = [reading(k) for k in keys]
    bottom = reading('CH-006')
    end_nodes = [(name,pts) for name,(node,pts) in live.items() if ('Rear study' in name)==(end=='rear')]
    sills = [pts for name,pts in end_nodes if 'transverse sill | fixed' in name]
    seats = [pts for name,pts in end_nodes if 'sill seat' in name]
    shoes = [pts for name,pts in end_nodes if 'post shoe' in name]
    posts = [pts for name,pts in end_nodes if 'corner post' in name and '| fixed' in name]
    if 'corner_supports' in scene['extras'] or 'shoulder_rails' in scene['extras'] or 'bow_footers' in scene['extras']:
        assert not sills and not seats and not shoes and not posts, 'Superseded corner hardware remains in the scene'
    elif end=='front' and 'front_portal' in scene['extras']:
        assert not seats and not shoes and not posts
    else:
        assert len(seats)==len(shoes)==len(posts)==2
    for side in ('driver','passenger'):
        n,pts = live[f'Bus__{end.title()} chassis section {side}']
        y = abs(pts[:,2])
        close([y.min(),y.max(),pts[:,1].min(),pts[:,1].max()],[inside/2,outside/2,bottom,bottom+height])
        mid = SURVEY['inferences']['chassis_rail_geometry']['web_thickness']
        # The web's inner face is exclusive to the wall side of the section.
        web_edge = outside/2-mid if end=='front' else inside/2+mid
        assert np.any(np.isclose(y,web_edge,atol=.003))
        assert n['extras']['road_retained']
    if seats:
        sill, = sills
    for seat,shoe,post in zip(seats,shoes,posts,strict=True):
        close(abs((seat[:,2].min()+seat[:,2].max())/2),(inside+outside)/4)
        close(seat[:,1].min(),bottom+height)
        close(seat[:,1].max(),sill[:,1].min())
        close(sill[:,1].max(),shoe[:,1].min())
        close(shoe[:,1].max(),post[:,1].min())
print(f'Verified {roof_tape:.2f} in along the roof centerline, eight roof stations, six wheel envelopes and bead profiles, axle spacing and both chassis section profiles.')
