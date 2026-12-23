"""Compare the exported body study to its predecessor, including split seams and picking."""
import json
from pathlib import Path
import runpy
import sys

import numpy as np
from body_workshop import crossings, exhausts, world_meshes
from flat_panels import corners, junctions
from skirt_fit import DESIGN, SITE
from earl_photos import CONFIG as PHOTOS
from earl_cockpit_photos import REFERENCE, SOURCE as COCKPIT
from survey_fit import INCH

geometry = runpy.run_path(str(Path(__file__).with_name('check-aft-corners.py')))
old, new = [geometry['Model'](Path(p)) for p in sys.argv[1:]]
old_skin, skin = [geometry['sheets'](m) for m in (old,new)]
layout=json.loads((SITE/'assets/earl-panel-layout.json').read_text())
census=layout['census']
children={k:n for c in census['cuts'] for k,n in zip(c['parents'],c['added'])}
trimmed=set(layout['untrimmed'])
assert old_skin.keys()-skin.keys() == set(DESIGN['removed'])
assert skin.keys()-old_skin.keys() == set(children.values())
# Verify the registered stock shell here; check-earl-apertures tests the actual cut triangles.
before = geometry['geometry'](old)
after = geometry['geometry'](new, before_apertures=True)
audio = {n['name'] for n, _ in world_meshes(old) if n.get('extras', {}).get('component') in ('sound', 'sound_mount')}
old_generator_frame = {n['name'] for n, _ in world_meshes(old) if n.get('extras', {}).get('component') == 'gen_mount'}
brow_parts = {'Bus__Rolled roof', 'Bus__Front fascia',
              *(f'Bus__{side} {surface} {band}' for side in ('Driver','Curb')
                for surface in ('glazing band','lower skin') for band in ('01','02'))}
rear_sides = {f'Bus__{side} {band} 13' for side in ('Driver','Curb')
              for band in ('glazing band','lower skin')}
rear_limit = before['Bus__Roof seam R8'][0][:,0].max()
archived_rail_sections = {f'Bus__{end} chassis section {side}' for end in ('Front','Rear')
                          for side in ('driver','passenger')}
mirrors = {f'Bus__Mirror {side} {part}' for side in (-1,1) for part in ('arm','housing')}
retired_front = {n['name'] for n,_ in world_meshes(old) if
                 (n.get('extras',{}).get('floor_role')=='portal' and not n['name'].startswith('Rear study'))
                 or n['name'].startswith(('Front post shoe','Transverse sill seat'))}
retired_corners = {n['name'] for n, _ in world_meshes(old)
                   if n.get('extras', {}).get('floor_role') == 'portal'
                   or n.get('extras', {}).get('field_role') in ('post_shoe', 'sill_seat')}
permanent = 'rail_station_design' in new.doc['scenes'][new.doc['scene']]['extras']
old_slides = {n['name'] for n,_ in world_meshes(old) if n.get('extras',{}).get('floor_layer')=='supports'}
perimeter_path = new.doc['scenes'][new.doc['scene']]['extras'].get('perimeter_design')
resized = set()
if perimeter_path:
    trim = json.loads((SITE/perimeter_path).read_text())['coreTrimPerSideIn']*INCH
    resized = {n['name'] for n,_ in world_meshes(old)
               if n.get('extras',{}).get('floor_layer') in ('primary','wing','deck')
               and n.get('extras',{}).get('floor_role')!='portal'}
fixed_floor = 'fixed_floor_design' in new.doc['scenes'][new.doc['scene']]['extras']
for name,clouds in before.items():
    if fixed_floor and (name=='Transverse floor joist 1 | fixed' or
                        name.startswith(('Plan diagonal ', 'Center seam block '))):
        # Rev 20 replaces these Rev 12 meshes. The dedicated floor check compares
        # the complete retained framing and measures the new parts in the export.
        assert name not in after, name
        continue
    if permanent and name in old_slides:
        assert name not in after
        continue
    if permanent and name in ('Continuous side bearer | fixed','Perimeter guard | event','Guard post | event'):
        assert len(clouds)==len(after[name])
        continue
    if name in resized:
        # check-survey-deck verifies the trimmed member matrices and both deployed poses.
        for original, current in zip(clouds, after[name], strict=True):
            geometry['close'](original[:,1],current[:,1])
            assert np.abs(current-original).max() <= trim+0.0002, name
        continue
    if name in retired_corners and any(k in new.doc['scenes'][new.doc['scene']]['extras'] for k in ('corner_supports','shoulder_rails','bow_footers')):
        assert name not in after
        continue
    if 'front_portal' in new.doc['scenes'][new.doc['scene']]['extras'] and name in retired_front:
        assert name not in after
        continue
    if name.startswith(('Body shore ', 'Upper bearing plate |', 'Provisional body landing |')):
        assert name not in after
    elif 'crown clip' in name:
        assert name not in after
    elif name in old_generator_frame:
        assert name not in after  # The active frame and its supports have a separate fit check.
    elif name in mirrors:
        assert name in after  # Photo-fitted heads and arms have their own checks in check-earl-openings.
    elif name in archived_rail_sections:
        assert name in after  # Active spans are verified by check-chassis-rails.py.
    elif name in rear_sides:
        source, = clouds
        result, = after[name]
        ahead = source[:,0] <= rear_limit
        geometry['close'](source[ahead],result[ahead])
        # Only the skirt's bottom row rises to meet the back panel at the bumper.
        fixed_height = source[:,1] > source[:,1].min()+2e-6 if 'lower skin' in name else slice(None)
        geometry['close'](source[fixed_height,1],result[fixed_height,1])
    elif name == 'Bus__Underside':
        # The active floor moves vertically as one surface before the step cut.
        source, = clouds
        result, = after[name]
        geometry['close'](source[:,[0,2]], result[:,[0,2]])
        geometry['close'](source[:,1]-source[:,1].max(), result[:,1]-result[:,1].max())
    elif name == 'Bus__Rear fascia':
        source, = clouds
        result, = after[name]
        geometry['close'](source[:,1:],result[:,1:])
    elif name in brow_parts:
        source, = clouds
        result, = after[name]
        if name == 'Bus__Rolled roof':
            # The eave has its own photo material and reuses the same geometry.
            result, eave = np.split(result,2)
            geometry['close'](result,eave)
        gasket = PHOTOS['brow']['windshieldSillM']
        if name == 'Bus__Front fascia':
            # The corners follow the cab width. The front mask retains the position
            # and height of its painted lower section down to its bumper.
            lower = source[:,1]<=gasket+2e-6
            geometry['close'](source[lower,:2],result[lower,:2])
            center = np.abs(source[:,2])<2e-6
            geometry['close'](source[center,2],result[center,2])
            continue
        if name != 'Bus__Rolled roof':
            geometry['close'](source[:,2],result[:,2])
            below_sill = source[:,1] <= PHOTOS['side']['modelHeightsM'][2]+2e-6
            geometry['close'](source[below_sill,1],result[below_sill,1])
        cab_front = before['Bus__Driver glazing band 01'][0][:,0].min()
        protected = source[:,0] > cab_front+PHOTOS['brow']['runM']
        if name == 'Bus__Rolled roof':
            # The complete region between the two cap corrections stays identical.
            protected = source[:,0] > source[:,0].min()+PHOTOS['brow']['runM']
            aft = source[:,0] > rear_limit
            rear_rings = np.unique(source[aft,0].round(5))
            moving_width = np.isin(source[:,0].round(5),rear_rings[-3:-1])
            geometry['close'](source[~moving_width,2],result[~moving_width,2])
            geometry['close'](source[aft,1],result[aft,1])
            protected &= ~aft
        geometry['close'](source[protected],result[protected])
    elif name in audio:
        if 'hump_support_' in name or name == 'Bass bay | black backing panel':
            assert name not in after
        else:
            previous, = clouds
            current, = after[name]
            shift = current.mean(0) - previous.mean(0)
            geometry['close'](shift[0], 0)
            geometry['close'](current, previous + shift)
    elif name.endswith('_accumulator_envelope') or name.startswith('Poofer_aft_'):
        # Only a horizontal translation is permitted for the two display meshes.
        old_cloud, = clouds
        current, = after[name]
        translation = current.mean(0) - old_cloud.mean(0)
        geometry['close'](current, old_cloud + translation)
        assert abs(translation[1]) < 2e-6
    elif name==DESIGN['generatorOutlet']['object']:
        base, = clouds
        current, = after[name]
        inlet=base[:,2]>base[:,2].mean()
        geometry['close'](current[inlet],base[inlet])
    elif name.split(' | ')[0] not in trimmed and not name.startswith(('B-','Omitted crown')):
        geometry['expect_same'](clouds,after[name])
for pid in skin:
    if not pid.startswith('B-') and pid not in trimmed:
        np.testing.assert_array_equal(skin[pid],old_skin[pid])
assert old.doc['animations'] == [a for a in new.doc['animations'] if not a['name'].startswith('Earl | ')]
extra_photo = Path(PHOTOS['atlas']).name
assert sum(image.get('name') == extra_photo for image in new.doc['images']) == 1
cloth = COCKPIT['seatCloth']['file']
image, = [im for im in new.doc['images'] if im.get('name')==cloth]
v = new.doc['bufferViews'][image['bufferView']]
offset = v.get('byteOffset',0)
assert new.bin[offset:offset+v['byteLength']] == (REFERENCE/cloth).read_bytes()
retained_images = [im for im in new.doc['images'] if im.get('name') not in (extra_photo,cloth)]
archived_skin = json.loads((SITE.parent/'reference/panels/field11-skin.json').read_text())['name']
retained_originals = [image for image in old.doc['images'] if image.get('name') != archived_skin]
assert len(retained_originals) == len(old.doc['images'])-1
for a,b in zip(retained_originals,retained_images,strict=True):
    def blob(m, image):
        v = m.doc['bufferViews'][image['bufferView']]
        off = v.get('byteOffset',0)
        return m.bin[off:off+v['byteLength']]
    assert a.get('name')==b.get('name') and blob(old,a)==blob(new,b)
for i in [0,1]:
    # Lateral extent is signed in glTF. Longitudinal and vertical extents hold.
    pts,prev=[np.vstack([v for k,v in group.items() if k.startswith('B-')]) for group in (skin,old_skin)]
    sign = (1,-1)[i]
    np.testing.assert_allclose((sign*pts[:,2]).max()-(sign*prev[:,2]).max(),DESIGN['peakExtensionIn']*INCH,atol=2e-6)

old_layout=json.loads((SITE/'structural/corners-12/panel-layout.json').read_text())
def to_map(layout):
    return {p['id']:dict(p,region='Body') for p in layout['pieces'] if p['id'] in skin}
old_parts,parts=map(to_map,(old_layout,layout))
xyz,ids,_=corners(old_parts)
installed=np.zeros_like(xyz)
seen={}
for k,ix in ids.items():
    outline=layout['untrimmed'].get(k,census['parents'].get(k,parts[k]['vertices_m']))
    for i,pt in zip(ix,outline,strict=True):
        assert np.linalg.norm(seen.setdefault(i,pt)-np.asarray(pt))<2e-6,k
        installed[i]=pt
retained = np.ones(len(xyz), dtype=bool)
for seam in DESIGN['aftSkirtSeams']:
    opposing = set.intersection(*(set(ids[k]) for k in seam['opposingPair']))
    shared, = opposing
    candidates = set.intersection(*(set(ids[k]) for k in seam['splitPair']))
    moved, = [i for i in candidates if np.linalg.norm(installed[i]-installed[shared]) < 2e-6]
    retained[moved] = False
    # Both segments of each repaired seam must share two actual GLB corners.
    for triangle in seam['splitPair']:
        matches = []
        v = np.unique(np.vstack([skin[k] for k in (triangle,children.get(triangle)) if k]),axis=0)
        for neighbor in seam['opposingPair']:
            distance = np.linalg.norm(v[:,None]-skin[neighbor][None,:], axis=2)
            matches.append(np.count_nonzero(distance.min(axis=1) < 2e-6))
        assert sorted(matches) == [1,2], (triangle, matches)
np.testing.assert_allclose(installed[retained][:,[0,2]],xyz[retained][:,[0,2]],atol=2e-6)
for i,a,b,t in junctions(xyz,ids):
    np.testing.assert_allclose(installed[i],installed[a]+t*(installed[b]-installed[a]),atol=2e-6)
items={s['id']:s for s in layout['special_items']}
assert len(items)==3
used=set()
for item,node,prims,triangles in exhausts(new):
    reg=items[item['id']]
    assert node['extras']['register_component']==item['component']
    for prim,_ in prims:
        idx=prim['material']
        assert idx not in used and new.doc['materials'][idx]['pbrMetallicRoughness']==DESIGN['chrome']
        used.add(idx)
    prefix = 'Left' if item['side'] == 'Driver' else 'Right'
    def center(name):
        cloud, = after[prefix+'_'+name]
        return (cloud.min(0)+cloud.max(0))/2
    source = center('source_cylinder_envelope')
    accumulator = center('accumulator_envelope')
    vertices = np.unique(triangles.reshape(-1,3), axis=0)
    low = vertices[:,1] < vertices[:,1].mean()
    lower, upper = (vertices[ring].mean(0) for ring in (low, ~low))
    for point in (accumulator, lower):
        geometry['close'](point[[0,2]],source[[0,2]])
    assert source[1] < accumulator[1] < lower[1]
    direction = upper-lower
    assert abs(np.degrees(np.arctan2(direction[0],direction[1]))-15.) < .05
    assert abs(direction[2]) < 2e-6
    # Confirm the displayed contact endpoints against the baked pipe triangles.
    register=json.JSONDecoder().raw_decode((SITE/'the_build.html').read_text().split('const DATA=',1)[1])[0]
    sheet_triangles = triangles[:,:,[0,2,1]] * [1,-1,1]
    actual = {p['id'] for p in register['panels'] if crossings(sheet_triangles,p)}
    displayed = {p['id'] for p in register['panels']
                 if any(c['item']==item['id'] for c in p.get('mesh_crossings',[]))}
    assert actual == displayed == set(reg['contacts'])
    for pid in reg['contacts']:
        p=next(p for p in register['panels'] if p['id']==pid)
        seg=next(c['segments'] for c in p['mesh_crossings'] if c['item']==item['id'])
        uv=np.asarray(seg).reshape(-1,2)
        world=(uv@np.asarray([p['u_axis'],p['v_axis']])+p['origin_m'])[:,[0,2,1]]*[1,1,-1]
        for pt in world:
            for tri in triangles:
                v=tri[1:]-tri[0]
                weights=np.linalg.lstsq(v.T,pt-tri[0],rcond=None)[0]
                if min(weights)>=-2e-5 and sum(weights)<=1.00002 and np.linalg.norm(weights@v+tri[0]-pt)<2e-6:
                    break
            else:
                raise AssertionError('Intersection trace leaves the pipe on '+pid)
zones=[n for n,_ in world_meshes(new) if n.get('extras',{}).get('component')=='review_volume']
assert len(zones)==2
print(f'{len(skin)} panels, {len(used)} chrome picks, {len(zones)} review volumes. Retained head meshes, eye clips, deck, stairs, donor and original seam connections verified.')
