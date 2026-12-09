"""Check that Earl's downloadable glTF carries the same working joints as the viewer."""
from collections import Counter
import math
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_windshield import verify as verify_windshield
from earl_windows import verify_windows
from survey_fit import INCH, ROOT, donor_datums

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
model = Model(Path(sys.argv[1]))
doc = model.doc
scene = doc['scenes'][doc['scene']]
motions = {i:n for i,n in enumerate(doc['nodes']) if 'earlMotion' in n.get('extras',{})}
counts = Counter(n['extras']['earlMotion']['group'] for n in motions.values())
assert counts == {'entry':2, 'windows':24, 'exits':3, 'bays':4}, counts
targets = set()
for group, name in scene['extras']['opening_clips'].items():
    clip, = [a for a in doc['animations'] if a['name'] == name]
    assert len(clip['channels']) == counts[group]
    for channel in clip['channels']:
        i = channel['target']['node']
        assert i not in targets
        targets.add(i)
        n = motions[i]
        motion = n['extras']['earlMotion']
        assert motion['group'] == group and n['extras']['road_retained']
        sampler = clip['samplers'][channel['sampler']]
        times = read_accessor(model,sampler['input']).ravel()
        goal = read_accessor(model,sampler['output'])
        assert times[0] == 0 and times[-1] == 1 and np.all(np.diff(times) > 0)
        assert len(times) == len(goal) and sampler['interpolation'] == 'LINEAR'
        path = channel['target']['path']
        if 'translation' in motion:
            assert path == 'translation'
            rest = np.array(n.get('translation',[0.,0.,0.]))
            opened = rest + motion['translation']
        else:
            assert path == 'rotation'
            rest = np.array([0.,0.,0.,1.])
            half = motion['angle']/2
            opened = np.r_[np.array(motion['axis'])*math.sin(half), math.cos(half)]
        start, end = motion.get('range',[0.,1.])
        for t,v in zip(times,goal,strict=True):
            np.testing.assert_allclose(v, rest if t < end-1e-6 else opened, atol=1e-6, rtol=0)
        np.testing.assert_allclose(times, sorted({0.,start,end,1.}),atol=1e-6,rtol=0)
assert targets == motions.keys()
verify_windshield(model)
verify_windows(model)
print('Verified 33 independent hinge and sash tracks in four glTF clips.')

# Inspect world positions in the exported donor, including the existing translations.
donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
fixtures = {doc['nodes'][i]['name']:doc['nodes'][i] for i in donor['children']}
def points(label):
    n = fixtures['Bus__'+label]
    return np.concatenate([read_accessor(model,p['attributes']['POSITION'])
                           for p in doc['meshes'][n['mesh']]['primitives']]) + n.get('translation',[0,0,0])

floor = points('Underside')[:,1].max()
seat, pedals = points('Driver seat cushion'), points('Driver pedals')
wheel, cluster = points('Driver steering wheel and column'), points('Driver instrument cluster')
switches = points('Driver side switch console')
assert min(seat[:,2]) > 0 and max(pedals[:,0]) < min(seat[:,0])
assert max(cluster[:,0]) < np.median(wheel[:,0]) < np.median(seat[:,0])
assert min(switches[:,2]) > max(seat[:,2]) and min(seat[:,1]) > floor
np.testing.assert_allclose(points('Driver seat tracks')[:,1].min(),floor,atol=1e-6)
bench, shelf = points('Rear bench seat and backrest'), points('Rear emergency exit sill')
cover, jamb = points('Rear engine compartment cover'), points('Rear emergency window jamb')
assert bench[:,2].min() < -.9 and bench[:,2].max() > .9
assert bench[:,0].mean() < shelf[:,0].mean() < jamb[:,0].min()
assert cover[:,1].max() <= shelf[:,1].max() < jamb[:,1].min()
assert bench[:,1].max() < jamb[:,1].min()
np.testing.assert_allclose(cover[:,1].min(),floor,atol=1e-6)
leaf = fixtures['Bus__Rear emergency window']
origin = np.array(leaf['translation'])
relative = points('Rear emergency window')-origin
for angle in np.linspace(0.,leaf['extras']['earlMotion']['angle'],31):
    bottom = origin[1]+(relative[:,0]*math.sin(angle)+relative[:,1]*math.cos(angle)).min()
    assert bottom > max(bench[:,1].max(),shelf[:,1].max())
print('Verified cabin floor bearings, driver controls and rear exit swing above the bench and sill.')

# Both stationary thresholds meet the slab across the full side opening.
# Sweep the moving lower door skin past the outermost edge of each threshold.
slab = points('Underside')
for label, sign in (('Driver emergency exit',1),('Curb emergency exit',-1)):
    leaf = fixtures['Bus__'+label]
    sill = points(label+' threshold')
    walk = sill[np.isclose(sill[:,1],floor,atol=1e-6)]
    a,b,_,_ = leaf['extras']['opening_m']
    np.testing.assert_allclose([walk[:,0].min(),walk[:,0].max()], [a,b], atol=1e-6)
    np.testing.assert_allclose((sign*walk[:,2]).min(), (sign*slab[:,2]).max(), atol=1e-6)
    jamb = points(label+' jamb')
    np.testing.assert_allclose([sill[:,1].min(),sill[:,1].max()], [jamb[:,1].min(),floor], atol=1e-6)
    # Clip all door triangles to the height band swept by the fixed apron.
    # The rotation axis is vertical, so their height is constant during travel.
    band = []
    for p in doc['meshes'][leaf['mesh']]['primitives']:
        xyz = read_accessor(model,p['attributes']['POSITION'])
        for face in xyz[read_accessor(model,p['indices']).reshape(-1,3)]:
            height = face[:,1]+leaf['translation'][1]
            band.extend(face[height<=floor])
            for i,j in ((0,1),(1,2),(2,0)):
                if (height[i]-floor)*(height[j]-floor) < 0:
                    band.append(face[i]+(face[j]-face[i])*((floor-height[i])/(height[j]-height[i])))
    band = np.asarray(band)
    for angle in np.linspace(0,leaf['extras']['earlMotion']['angle'],101):
        z = leaf['translation'][2]-np.sin(angle)*band[:,0]+np.cos(angle)*band[:,2]
        assert (sign*z).min() > (sign*sill[:,2]).max(), label+' clips its threshold'
print('Verified walking thresholds at both side exits through the full outward swing.')

# A positive fore/aft separation of the full vertex envelopes also bounds
# every interior point of every triangle, including both curved windshield panes.
from earl_cockpit_photos import CockpitPhotos, SOURCE as panel_marks
from earl_cockpit_stereo import cameras, reconstruct, SOURCE as stereo_marks
from earl_mirrors import MARKS as mirror_marks

glazing = np.vstack([points(n.removeprefix('Bus__')) for n in fixtures
                     if n.startswith('Bus__Windshield') and 'wiper' not in n])
dash_names = ['Driver dashboard','Driver lower dash strip','Driver instrument cluster',
              'Driver transmission selector','Driver ignition radio and diffusers',
              'Driver warning monitor and dash switches','Driver parking brake valve','Driver side switch console']
dash_points = np.vstack([points(n) for n in dash_names])
separation = dash_points[:,0].min()-glazing[:,0].max()
assert separation > .010, f'Dash/windshield envelope separation {separation:.4f} m'
_, checks = reconstruct()
assert checks['ray_separation_m']['wheelCenter'] < .012
assert checks['ray_separation_m']['upperRedRocker'] < .012
assert max(abs(checks['wheel_held_out_bounds_error_px'])) < 16
assert max(CockpitPhotos().check().values()) < 5
# These color-isolated faces are on the exported meshes. Their image locations
# verify the generator uses the reconstructed anchors and the correct dash side.
_, station = cameras()
for label,material,pixel in [
    ('Driver side switch console','switch_amber',stereo_marks['marks']['upperRedRocker'][1]),
    ('Driver parking brake valve','brake_ivory',panel_marks['forwardControlsPx']['parkFace']),
    ('Driver steering wheel and column','brushed_metal',stereo_marks['marks']['wheelCenter'][1])
]:
    mesh = doc['meshes'][fixtures['Bus__'+label]['mesh']]
    prim, = [p for p in mesh['primitives'] if doc['materials'][p['material']]['name'].endswith(material)]
    xyz = read_accessor(model,prim['attributes']['POSITION'])
    center = (xyz.min(axis=0)+xyz.max(axis=0))/2
    # Cabin mesh coordinates are local to the bumper and landing camera frame.
    assert np.linalg.norm(station.project(center)-pixel) < 5, label
brake = points('Driver parking brake valve').mean(axis=0)
selector = points('Driver transmission selector').mean(axis=0)
assert brake[2] < np.median(wheel[:,2]) and brake[1] < selector[1]
for side in (-1,1):
    housing = fixtures[f'Bus__Mirror {side} housing']
    case,glass = doc['meshes'][housing['mesh']]['primitives']
    mat = doc['materials'][glass['material']]
    assert not mat['doubleSided'] and 'blue gray glass' in mat['name']
    normals = read_accessor(model,glass['attributes']['NORMAL'])
    assert normals[:,0].mean() > .6 and np.sign(normals[:,2].mean())==side
    assert doc['materials'][case['material']]['name'].endswith('molded housing')
    if side == -1:
        lens = read_accessor(model,glass['attributes']['POSITION']) + housing['translation']
        lower = lens[lens[:,1] < lens[:,1].max()-.397]
        camera_frame = np.array([donor_datums(doc)[0],floor,0.])
        uv = station.project(lower-camera_frame)
        np.testing.assert_allclose(np.r_[uv.min(0),uv.max(0)],mirror_marks['station']['lowerGlassBoundsPx'],atol=7)
print(f'Cockpit photo registration, controls and mirror faces verified. Dash/trim clears windshield envelope by at least {separation*1000:.1f} mm.')

if 'lounge_target_m' in scene['extras']['cabin_furniture']:
    _, front_axle, rear_axle, _ = donor_datums(doc)
    release = json.loads((ROOT/'site/assets/vehicle-release.json').read_text())
    fit = json.loads((ROOT/'site'/release['passengerCabin']).read_text())
    seating = fit['seating']
    hip_y = floor + seating['referenceHeightIn']*INCH

    def upholstered_section(label, height):
        node = fixtures['Bus__'+label]
        part, = [p for p in doc['meshes'][node['mesh']]['primitives']
                 if doc['materials'][p['material']]['name'].endswith('passenger_vinyl')]
        vertices = read_accessor(model, part['attributes']['POSITION']) + node['translation']
        tris = vertices[read_accessor(model, part['indices']).reshape(-1, 3)]
        a = tris.reshape(-1,3)
        b = np.roll(tris, -1, axis=1).reshape(-1,3)
        use = (a[:,1] <= height) != (b[:,1] <= height)
        a,b = a[use],b[use]
        hits = a[:,0]+(height-a[:,1])*(b[:,0]-a[:,0])/(b[:,1]-a[:,1])
        return hits.min(),hits.max()

    lounge_points = {}
    for side, sign in [('Driver', 1), ('Curb', -1)]:
        first, third = (points(f'{side} row {row} seat') for row in (1, 3))
        partition = points(side+' front partition')
        front_hump, rear_hump = (points(f'{side} {end} wheelhouse') for end in ('front','rear'))
        for hump, axle in [(front_hump,front_axle), (rear_hump,rear_axle)]:
            np.testing.assert_allclose((hump[:,0].min()+hump[:,0].max())/2, axle, atol=1e-5)
            np.testing.assert_allclose(hump[:,1].min(),floor,atol=1e-6)
        assert partition[:,0].min() > points('Entrance fixed jamb and stops')[:,0].max()-.03
        barrier = upholstered_section(side+' front partition', hip_y)[1]
        row1, row3 = (upholstered_section(f'{side} row {row} seat', hip_y)[0] for row in (1,3))
        np.testing.assert_allclose((row1-barrier)/INCH, seating['barrierToBackrestIn'], atol=.001)
        np.testing.assert_allclose((row3-row1)/INCH, 2*seating['pitchIn'][side], atol=.001)
        nose_y = floor+.405
        nose_gap = (upholstered_section(side+' row 1 seat',nose_y)[0] -
                    upholstered_section(side+' front partition',nose_y)[1])/INCH
        assert partition[:,0].max() < first[:,0].min() < front_axle < third[:,0].min()
        assert front_hump[:,0].max() < third[:,0].min()
        print(f'{side}: row 1 knee room {(row1-barrier)/INCH:.2f} in, cushion clearance {nose_gap:.2f} in, row 1 to 3 {(row3-row1)/INCH:.2f} in.')
        for end in ('Front', 'Rear'):
            outside = points(f'{end} wheelhouse {-sign}')
            inside = points(f'{side} {end.lower()} wheelhouse')
            rim = outside[np.isclose(sign*outside[:,2],max(sign*outside[:,2]))]
            well = fixtures[f'Bus__{end} wheelhouse {-sign}']
            source, = doc['meshes'][well['extras']['exterior_source_mesh']]['primitives']
            original = read_accessor(model, source['attributes']['POSITION']) + well['translation']
            lip = original[np.isclose(sign*original[:,2], max(sign*original[:,2]))]
            xs = np.unique(lip[:,0])
            ys = [max(lip[lip[:,0] == x,1]) for x in xs]
            np.testing.assert_allclose(rim[:,1], np.interp(rim[:,0],xs,ys), atol=2e-6)
            assert rim[:,1].max() < floor < outside[:,1].max()
            np.testing.assert_allclose((outside[:,1].max()-floor)/INCH,
                                       fit['wheelTubs']['crownAboveFloorIn'][end.lower()],atol=.001)
            np.testing.assert_allclose(inside[:,1].max(),outside[:,1].max(),atol=.009)
            assert (inside[:,0].min() > rim[:,0].min() and inside[:,0].max() < rim[:,0].max())
            assert (min(sign*outside[:,2]) < min(sign*points(f'{end} {"inner" if end=="Rear" else "tire"} {-sign}')[:,2]))
            if end == 'Front':
                for row in (first,third):
                    feet = row[row[:,1] < inside[:,1].max()]
                    assert np.all((sign*feet[:,2] < (sign*inside[:,2]).min()) |
                                  (feet[:,0] < inside[:,0].min()) | (feet[:,0] > inside[:,0].max()))
        for number, row in ((1, first), (3, third)):
            node = fixtures[f'Bus__{side} row {number} seat']
            vinyl, frame = (read_accessor(model, p['attributes']['POSITION']) + node['translation']
                            for p in doc['meshes'][node['mesh']]['primitives'])
            feet = frame[np.isclose(frame[:,1],floor)]
            # Two floor plates, both on the aisle side. All supporting tubes
            # stay within their lateral footprint all the way up to the pan.
            assert len(np.unique(feet[:,0].round(5))) == 4
            assert np.ptp(feet[:,2]) < .045 and np.ptp(feet[:,0]) > .25
            assert frame[:,2].min() >= feet[:,2].min() and frame[:,2].max() <= feet[:,2].max()
            assert np.all(sign*feet[:,2] < sign*node['translation'][2])
            assert np.ptp(vinyl[:,2]) > fit['seatWidthM']
            np.testing.assert_allclose((sign*vinyl[:,2]).min(), sign*node['translation'][2] - fit['seatWidthM']/2, atol=1e-6)
            assert np.mean(row[row[:,1]>floor+.85,0]) > np.mean(row[row[:,1]<floor+.45,0])
        fore, aft = (points(f'{side} lounge {end} seat') for end in ('forward','aft'))
        assert fore[:,0].max() < aft[:,0].min() < rear_axle < aft[:,0].max()
        for cushion in (fore, aft):
            assert np.mean(sign*cushion[cushion[:,1]>floor+.85,2]) > np.mean(sign*cushion[cushion[:,1]<floor+.45,2])
            assert cushion[:,1].min() > rear_hump[:,1].max()
        frame = points(side+' lounge frame')
        legs = frame[frame[:,1] < rear_hump[:,1].max()]
        assert np.all((legs[:,0] < rear_hump[:,0].min()) | (legs[:,0] > rear_hump[:,0].max()))
        assert fore[:,0].min() > points('Driver emergency exit jamb')[:,0].max()
        assert aft[:,0].max() < points('Curb emergency exit jamb')[:,0].min()
        for part in (partition,first,third,front_hump,rear_hump,fore,aft,frame):
            assert (sign*part[:,2]).min() > .15
        lounge_points[side] = np.vstack((fore,aft,frame))*[1,1,sign]
    def bounds(points):
        return np.array([points.min(0),points.max(0)])
    np.testing.assert_allclose(bounds(lounge_points['Driver']),bounds(lounge_points['Curb']),atol=1e-6)
    for label in ('DJ lounge / couch','DJ booth / console'):
        node, = [n for n in doc['nodes'] if n['name'] == label]
        aft_edge = max(doc['accessors'][p['attributes']['POSITION']]['max'][0]
                       for p in doc['meshes'][node['mesh']]['primitives']) + node.get('translation',[0,0,0])[0]
        assert aft_edge < lounge_points['Driver'][:,0].min()
    print('Verified both passenger rows, partitions, axle-centered wheelhouses, mirrored lounge seats and side-exit openings.')
