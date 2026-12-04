"""Check both cap joints, the aft bumper envelope and the two registered shop projections."""
from pathlib import Path
import json
import re
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_photos import CONFIG, ROOT, side_uv

Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
old, current = [Model(Path(path)) for path in sys.argv[1:]]
def donor(model):
    return {n['name']:n for n in model.doc['nodes'] if n.get('name','').startswith('Bus__')
            and ('mesh' in n or 'aperture_source_mesh' in n.get('extras', {}))}
def parts(model,node):
    # The aperture check verifies clipped triangle geometry and interpolated UVs
    # against this registered mesh. The historical survey uses its original indices.
    extras = node.get('extras', {})
    mesh = extras.get('aperture_source_mesh', extras.get('exterior_source_mesh', node.get('mesh')))
    return model.doc['meshes'][mesh]['primitives']
def points(model,node):
    return read_accessor(model,parts(model,node)[0]['attributes']['POSITION']) + node.get('translation',[0,0,0])

nodes, previous = donor(current), donor(old)
paint = json.loads((ROOT/'site/model/paint/earl-finish.json').read_text())
rim_nodes = set()
for name, node in nodes.items():
    if node.get('extras', {}).get('field_role') != 'wheel':
        continue
    is_rim = bool(re.fullmatch(paint['rimNodePattern'], name))
    for primitive in parts(current, node):
        material_name = current.doc['materials'][primitive['material']]['name']
        assert material_name.startswith(paint['rimMaterialPrefix']) == is_rim, name
    if is_rim:
        rim_nodes.add(name)
assert len(rim_nodes) == 6, rim_nodes
image = next(im for im in current.doc['images'] if im['name'] == Path(CONFIG['atlas']).name)
v = current.doc['bufferViews'][image['bufferView']]
assert current.bin[v['byteOffset']:v['byteOffset']+v['byteLength']] == (ROOT/'site/assets'/CONFIG['atlas']).read_bytes()
for name, node in nodes.items():
    textured = False
    for prim in parts(current,node):
        mat = current.doc['materials'][prim['material']]
        if mat['name'] == 'Workshop_bus_Shop_photographs':
            textured = True
            uv = read_accessor(current,prim['attributes']['TEXCOORD_0'])
            used = uv[read_accessor(current,prim['indices']).ravel()] * CONFIG['atlasSize']
            photo = CONFIG['front' if name.startswith('Bus__Front') else 'side']
            origin = np.array(photo['atlasOrigin'])
            assert np.all(used >= origin) and np.all(used < origin+photo['cropXYWH'][2:]),name
            if name=='Bus__Rolled roof' or (
                    name.startswith(('Bus__Driver lower skin ','Bus__Driver glazing band '))
                    and name.endswith((' 01',' 02',' 13'))):
                # Silhouette corrections carry the coordinates of the registered photograph.
                archived = points(old,previous[name])
                expected = side_uv(archived,eave=name=='Bus__Rolled roof')
                np.testing.assert_allclose(uv,expected,atol=2e-6,rtol=0,err_msg=name)
        if mat['name'] == 'Workshop_bus_DJ_Glazing':
            assert mat['alphaMode'] == 'BLEND' and 'baseColorTexture' not in mat['pbrMetallicRoughness']
    if name not in previous:
        continue
    assert textured == (name.startswith(('Bus__Driver lower skin','Bus__Driver glazing band'))
                        or name in ('Bus__Front fascia','Bus__Front bumper','Bus__Rolled roof',
                                    'Bus__Driver clearance marker')), name
    if (name in previous and name.startswith(('Bus__Rear','Bus__Curb'))
            and node.get('extras', {}).get('underbody_role') != 'chassis_rail'):
        for a,b in zip(parts(old,previous[name]),parts(current,node),strict=True):
            old_mat = old.doc['materials'][a['material']]
            new_mat = current.doc['materials'][b['material']]
            if node.get('extras', {}).get('field_role') == 'wheel':
                prefix = paint['rimMaterialPrefix'] if name in rim_nodes else 'Workshop_bus_Wheel_'
                assert new_mat == dict(old_mat, name=prefix+old_mat['name'].removeprefix('Workshop_bus_')), name
            else:
                assert old_mat['name'] == new_mat['name'], name
            if 'TEXCOORD_0' in a['attributes']:
                prior = read_accessor(old,a['attributes']['TEXCOORD_0'])
                registered = read_accessor(current,b['attributes']['TEXCOORD_0'])
                if name in ('Bus__Curb glazing band 01', 'Bus__Curb lower skin 01'):
                    # The forward A-post was rectified lengthwise before cutting the doorway.
                    np.testing.assert_array_equal(prior[:,1], registered[:,1])
                    assert np.any(prior[:,0] != registered[:,0])
                    np.testing.assert_array_equal(prior[points(current,node)[:,0]>-5.20],
                                                  registered[points(current,node)[:,0]>-5.20])
                else:
                    np.testing.assert_array_equal(prior, registered)
roof, fascia = [points(current,nodes[key]) for key in ('Bus__Rolled roof','Bus__Front fascia')]
original = points(old,previous['Bus__Rolled roof'])
rim = np.unique(roof[np.isclose(original[:,0],original[:,0].min(),atol=1e-5)],axis=0)
assert len(rim) == 17
assert max(np.linalg.norm(fascia-p,axis=1).min() for p in rim) < 2e-5
crest = rim[rim[:,1].argmax()]
np.testing.assert_allclose(original[np.isclose(original[:,0],original[:,0].min(),atol=1e-5),1].max()-crest[1],
                           CONFIG['brow']['crownDropM'],atol=2e-6)
brow = CONFIG['brow']
gutter_points = rim[np.isclose(rim[:,1],rim[:,1].min(),atol=2e-6,rtol=0)]
assert len(gutter_points)==2
np.testing.assert_allclose(crest[0]-original[:,0].min(),brow['crownSetbackM'],atol=2e-6,rtol=0)
np.testing.assert_allclose(gutter_points[:,0]-original[:,0].min(),brow['gutterSetbackM'],atol=2e-6,rtol=0)
assert crest[0]<gutter_points[:,0].min()
assert crest[0]>=points(current,nodes['Bus__Front bumper'])[:,0].min()-2e-6
last_seam = points(old,previous['Bus__Roof seam R8'])[:,0].max()
middle = (original[:,0] > original[:,0].min()+CONFIG['brow']['runM']) & (original[:,0]<=last_seam)
np.testing.assert_allclose(roof[middle],original[middle],rtol=0,atol=2e-6)


def station(points, axis, last=True):
    coordinate = points[:,axis]
    target = max(coordinate) if last else min(coordinate)
    return np.isclose(coordinate,target,rtol=0,atol=2e-6)


def curve(points, axis):
    """Ordered GLB seam vertices, collapsing duplicated UV corners."""
    _, first, group = np.unique(points[:,axis].round(6),return_index=True,return_inverse=True)
    ordered = points[first]
    np.testing.assert_allclose(points,ordered[group],atol=2e-6,rtol=0)
    return ordered


def same_curve(first, second, axis, name, start=None):
    """At every breakpoint of either linear mesh edge, the two profiles coincide."""
    a,b = (curve(points,axis) for points in (first,second))
    if start is None:
        np.testing.assert_allclose(a[0],b[0],atol=2e-6,rtol=0,err_msg=name)
        start = max(a[0,axis],b[0,axis])
    np.testing.assert_allclose(a[-1],b[-1],atol=2e-6,rtol=0,err_msg=name)
    stops = np.unique(np.r_[start,a[:,axis],b[:,axis]])
    stops = stops[stops>=start]
    def evaluate(line):
        return np.column_stack([np.interp(stops,line[:,axis],col) for col in line.T])
    np.testing.assert_allclose(evaluate(a),evaluate(b),atol=2e-6,rtol=0,err_msg=name)


def geometry(name):
    return points(old,previous[name]),points(current,nodes[name])


def top_border(source):
    # Fascia rows slope with the crown; the highest point at each lateral station
    # is its exterior top boundary. This extraction is independent of roof topology.
    columns = source[:,2].round(6)
    return [rows[source[rows,1].argmax()] for value in np.unique(columns)
            for rows in [np.flatnonzero(columns==value)]]


def at_or_below_lip(name, lip):
    """Check the meshed surface including interpolated crossings of bumper-top height."""
    node = nodes[name]
    xyz = points(current,node)
    tri = read_accessor(current,parts(current,node)[0]['indices']).reshape(-1,3)
    h = lip[:,1].mean()
    a = xyz[tri].reshape(-1,3)
    b = xyz[np.roll(tri,-1,axis=1)].reshape(-1,3)
    cut = (a[:,1]-h)*(b[:,1]-h)<0
    verts = np.vstack((a[a[:,1]<=h],a[cut]+(b[cut]-a[cut])*((h-a[cut,1])/(b[cut,1]-a[cut,1]))[:,None]))
    # The bumper lip is a convex outline. Every edge whose endpoints are behind
    # it stays behind it, including where the lower body crosses the lip height.
    assert np.all(verts[:,2]>=lip[0,2]-2e-6) and np.all(verts[:,2]<=lip[-1,2]+2e-6),name
    assert np.all(verts[:,0]<=np.interp(verts[:,2],lip[:,2],lip[:,0])+2e-6),name


old_front, _ = geometry('Bus__Front fascia')
same_curve(rim,fascia[top_border(old_front)],2,'front roof-to-fascia arch')
# In a longitudinal section the middle of the windshield bows forward of the
# straight chord between its lower gasket and header on the optical centerline.
center = np.flatnonzero(np.abs(old_front[:,2])<2e-6)
order = center[np.argsort(old_front[center,1])]
glass_bounds = [brow['windshieldSillM'],CONFIG['side']['modelHeightsM'][3]]
profile_x = np.interp([glass_bounds[0],np.mean(glass_bounds),glass_bounds[1]],
                      old_front[order,1],fascia[order,0])
assert profile_x[1] < (profile_x[0]+profile_x[2])/2, 'windshield centerline lacks outward bow'
old_cap, rear_cap = geometry('Bus__Rear fascia')
end = station(original,0)
rear_ring = curve(roof[end],2)
assert len(rear_ring)==17
same_curve(rear_ring,rear_cap[top_border(old_cap)],2,'rear roof-to-fascia arch')
old_center = original[end & (abs(original[:,2])<2e-6)][0]
np.testing.assert_allclose(rear_ring[rear_ring[:,1].argmax()],old_center,atol=2e-6,rtol=0)

old_bumper,bumper = geometry('Bus__Rear bumper')
np.testing.assert_array_equal(bumper,old_bumper)
lip = curve(bumper[station(bumper,1)],2)
at_or_below_lip('Bus__Rear fascia',lip)
for side,sign in [('Driver',1),('Curb',-1)]:
    low_name = f'Bus__{side} lower skin 13'
    old_low,low = geometry(low_name)
    old_glass,glass = geometry(f'Bus__{side} glazing band 13')
    side_edge = np.vstack((low[station(old_low,0)],glass[station(old_glass,0)]))
    same_curve(side_edge,rear_cap[station(sign*old_cap,2)],1,f'{side} vertical closure')
    same_curve(low[station(old_low,1)],glass[station(old_glass,1,last=False)],0,f'{side} window sill')
    gutter_height = old_glass[:,1].max()
    gutter = (np.abs(original[:,1]-gutter_height)<2e-6) & (original[:,2]*sign>0)
    same_curve(roof[gutter],glass[station(old_glass,1)],0,f'{side} rear gutter',start=last_seam)
    # In plan the last three chords of the rounded quarter turn successively
    # farther inward on both sides, all the way from the straight side to the cap.
    quarter = curve(glass[station(old_glass,1)],0)[-4:]
    dx, _, dz = np.diff(quarter,axis=0).T
    angles = np.arctan2(-sign*dz,dx)
    assert np.all(dx>0) and np.all(angles>0) and np.all(np.diff(angles)>0),side
    at_or_below_lip(low_name,lip)
print('Verified both photo projections, both 17-point fascia arches, aft gutters, side seams and bumper clearance.')
