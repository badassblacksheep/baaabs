"""Measure the installed Rev 16 hardware in the exported GLB, including both wing poses."""
from collections import Counter
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH
from seam_truss import obstructed
from survey_deck import mesh_bounds
from survey_fit import ROOT

model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model'](Path(sys.argv[1]))
doc = model.doc
scene = doc['scenes'][doc['scene']]['extras']
cfg = json.loads((ROOT/'site'/scene['rail_station_design']).read_text())
survey = json.loads((ROOT/'site/survey-results/underbody.json').read_text())['undercarriage']['endHardwareSurvey']
rect = cfg['rectangle']
origin = np.array([scene['survey_stations_world_x_m'][0],0,0])
live = list(world_meshes(model))
items = {n['name']:(n,w) for n,w in live}
def bounds(name):
    return (mesh_bounds(model,*items[name])-origin)/INCH

def triangles(name):
    return (np.concatenate([tri for _,tri in surfaces(model,*items[name])])-origin)/INCH

def close(actual, expected):
    np.testing.assert_allclose(actual,expected,rtol=0,atol=.001)

roles = Counter(n.get('extras',{}).get('floor_role') for n,_ in live)
perimeter = 'perimeter_design' in scene
stations = 'cabin_station_design' in scene
post_role = 'corner tube post' if stations else 'corner angle post'
if stations:
    config18 = json.loads((ROOT/'site'/scene['cabin_station_design']).read_text())
    tube = config18['cornerTube']
assert roles[post_role]==4 and roles['continuous lower chord']==2
reinforced = 'end_connection_design' in scene
assert roles['front crossmember']==1
assert roles['rear channel seat']==(0 if reinforced else 2)
if reinforced:
    assert roles['boxed chassis return']==roles['corner foot']==4
    assert roles['channel web doubler']==roles['rear channel saddle']==2
assert roles['wing hinge']==roles['brace bolt']==roles['brace anchor']==roles['travel keeper']==12
assert roles['swing bar']==24 and roles['slide arm']==roles['receiver wall']==0
assert 'Bus__Front End channel' not in items
bumper = bounds('Bus__Rear bumper')
rear = bounds('Bus__Rear End channel')
close(max(abs(bumper[:,2]))-rear[1,2],survey['rearSideInsetIn'])
close(bumper[0,0]-rear[1,0],survey['rearInsideFaceGapIn'])
# The mid-height web lies aft of both forward lips. The rail tips interleave with them.
pts = triangles('Bus__Rear End channel').reshape(-1,3)
lip = pts[np.isclose(pts[:,0],rear[0,0],atol=.001)]
assert np.all((lip[:,1]<rear[0,1]+1)|(lip[:,1]>rear[1,1]-1))
strip = bounds('Rev 16 | fixed front deck strip')
close(strip[0,0],-rect['frontBeyondBumperIn'])
close(strip[1,0],bounds('Plywood face 1 | fixed')[0,0])
close(strip[1,1],bounds('Plywood face 1 | fixed')[1,1])
for side,sgn in [('driver',1),('passenger',-1)]:
    post_suffix = 'corner tube' if stations else 'corner angle'
    prefix = 'Rev 18 | ' if stations else 'Rev 16 | '
    posts = [bounds(prefix+end+' '+side+' '+post_suffix) for end in ('front','rear')]
    chord = bounds('Rev 16 | '+side.title()+' straight pink lower chord')
    for post in posts:
        if not perimeter:
            close(post[:,2].mean(),chord[:,2].mean())
        close(max(sgn*post[:,2]),tube['centerRadius']+tube['outside']/2 if stations else rect['postOutsideRadiusIn'])
    if stations:
        close(posts[0][:,0].mean(),-tube['frontCenterAheadOfBumper'])
        close(posts[1][:,0].mean(),bumper[1,0]+tube['rearCenterBehindBumper'])
        if perimeter:
            half = cfg['lowerChord']['widthIn']/2
            close(chord[:,0],[posts[0][:,0].mean()+half,posts[1][:,0].mean()-half])
        else:
            close(chord[:,0],[posts[0][1,0],posts[1][0,0]])
    else:
        close(posts[0][0,0],-rect['frontBeyondBumperIn'])
        close(posts[1][1,0],bumper[1,0]+rect['rearBeyondBumperIn'])
        close(chord[:,0],np.array([posts[0][0,0]+rect['angleWallIn'],posts[1][1,0]-rect['angleWallIn']]))
    if reinforced:
        for end,post in zip(('front','rear'),posts):
            kind = 'tube' if stations else 'angle'
            foot = bounds(f'Rev 17 | {end} {side} {kind} foot')
            knee = bounds(f'Rev 17 | {end} {side} boxed return')
            skin = bounds('Bus__'+end.title()+' bumper')
            close(post[0,1],foot[1,1])
            assert np.all(foot[0,[0,2]] <= post[0,[0,2]]+.001)
            assert np.all(foot[1,[0,2]] >= post[1,[0,2]]-.001)
            close(foot[0,1],skin[0,1]-1)
            close(knee[0,1],skin[0,1]-5)
            if end=='front':
                cross = bounds('Rev 17 | front transverse beam')
                plate = bounds(f'Rev 17 | front {side} rail web plate')
                close(foot[0,1],cross[1,1])
                close(knee[0,0],cross[1,0])
                close(min(sgn*knee[:,2]),max(sgn*plate[:,2]))
                close(min(sgn*plate[:,2]),max(sgn*bounds('Bus__Front chassis section '+side)[:,2]))
            else:
                saddle = bounds(f'Rev 17 | rear {side} channel saddle')
                close(knee[1,1],saddle[0,1])
                if perimeter:
                    cross = bounds('Rev 19 | rear transverse beam')
                    close(knee[1,0],cross[0,0]);close(cross[1,1],foot[0,1])
                elif stations:
                    toe = bounds(f'Rev 17 | rear {side} transverse toe')
                    close(knee[1,0],toe[0,0]);close(toe[1,0],foot[1,0])
                    close(toe[1,1],foot[0,1])
                else:
                    close(knee[1,0],foot[1,0])
                close(saddle[:,1],rear[:,1]+np.array([-.75,.75]))
                assert max(sgn*knee[:,2])<=max(sgn*rear[:,2])
                assert min(sgn*knee[:,2])>40
    else:
        close(posts[0][0,1],bounds('Rev 16 | front transverse beam')[1,1])
        seat = bounds('Rev 16 | rear '+side+' rear channel seat')
        close(posts[1][0,1],seat[1,1]);close(seat[0,1],rear[1,1])
    for title in ('Front','Rear'):
        part = 'Bus__'+title+' Tow hook '+side
        support = bounds('Bus__Front recovery box '+side) if title=='Front' else rear
        close(bounds(part)[1,1],support[0,1])
    rail = bounds('Bus__Rear chassis section '+side)
    assert rear[0,0]<rail[1,0]<rear[1,0] and rail[0,1]<rear[0,1]<rear[1,1]<rail[1,1]
    for k in range(1,9):
        arm = bounds(f'Rev 16 | {side.title()} R{k} saddle arm')
        foot = bounds(f'{side.title()} R{k} bearing seat')
        close(arm[0,1],foot[1,1]);close(arm[1,1],chord[0,1])
        for end in ('forward','aft'):
            _, w = items[f'{side.title()} R{k} {end} web']
            point = (w[:3,3]-w[:3,0]/2-origin)/INCH
            close(point, [foot[:,0].mean(),chord[:,1].mean(),chord[:,2].mean()])
    # Conservative mirror clearance around the entire angle's section envelope,
    # against both modeled arms and housings in their displayed setting.
    post = posts[0]
    for name in items:
        if name.startswith('Bus__Mirror'):
            t = triangles(name)
            a = np.diag([*(post[1]-post[0]+.25),1])
            a[:3,3] = post.mean(0)
            assert not obstructed(a,t,(t.min(1),t.max(1))),name
    cabin_tag = 'Rev 18 | forward cabin ' if stations else 'Rev 16 | row 3 '
    cabin = bounds(cabin_tag+side+' column')
    assert cabin[0,0]>max(bounds('Bus__'+s+' row 3 seat')[1,0] for s in ('Driver','Curb'))
    shoe = bounds(cabin_tag+side+(' rail saddle' if stations else ' rail shoe'))
    close(shoe[0,1],bounds('Bus__Front chassis section '+side)[1,1])
    close(cabin[0,1],shoe[1,1])
    for i in range(1,4):
        leaf = f'{side.title()} wing {i}'
        opened,folded = [bounds(leaf+' | '+p) for p in ('event','folded')]
        close(np.diff(opened,axis=0)[0],np.diff(folded,axis=0)[0][[0,2,1]])
        close(opened[:,0],folded[:,0]);assert folded[1,1]<opened[0,1]
        for end in ('front','rear'):
            def bar(pose):
                t=triangles(f'Rev 16 | {leaf} {end} {pose} swing bar').reshape(-1,3)
                return np.unique(t.round(4),axis=0)
            a,b = bar('event'),bar('folded')
            # A stowed stay keeps its full rigid length and lies along the wing.
            close(np.max(np.linalg.norm(a[:,None]-a,axis=2)),np.max(np.linalg.norm(b[:,None]-b,axis=2)))
            assert np.ptp(b[:,0])>10*np.ptp(b[:,1]) and np.ptp(a[:,1])>10*np.ptp(a[:,0])
            bolt = bounds(f'Rev 16 | {leaf} {end} deployed bolt')
            close(bolt[:,1].mean(),chord[:,1].mean())
# Sample the two actual mirror lens meshes from the same nominal eye as Rev 15.
road = runpy.run_path(str(ROOT/'tools/check-corner-road.py'))
pieces,_,_,_ = road['load_scene'](Path(sys.argv[1]))
eye = road['nominal_eye'](pieces,(0,30,0))
fronts = [p for p in pieces if p.meta.get('floor_role')==post_role and p.meta['end']=='front']
assert len(fronts)==2
for housing in (p for p in pieces if p.group=='mirrors' and p.name.endswith('housing')):
    targets = list(road['lens_targets'](housing))
    assert len(targets)==15
    assert not any(road['ray_hits'](eye,t,p.tris) for _,_,t in targets for p in fronts)
retained = [mesh_bounds(model,n,w) for n,w in live if n.get('extras',{}).get('floor_pose') in ('fixed','folded')]
bb = np.asarray(retained)
print(f'Permanent deck and folded fittings span {(bb[:,1,2].max()-bb[:,0,2].min())/INCH:.2f} in across.')
print('Verified rectangular corner posts, chord contacts, 16 saddles, two front boxes, rear channel registration and six folding leaves with twelve stays.')
