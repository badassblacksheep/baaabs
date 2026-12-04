"""Earl's split passenger sashes and the horizontal slider at the driving position.

Morton auction photos 01, 03, 07, 08, 13 and 14 establish the arrangement.
Thomas Saf-T-Liner HDX Operator's Manual, §6, pp. 6.5–6.6, identifies the
fixed lower glass and sliding upper section. Travel and extrusion sizes are fits.
"""
from collections import defaultdict

import numpy as np

from dj_booth import block
from field10 import INCH


# Driver sash outside edges in metres. Traced against the registered broadside
# shop photograph at the meeting rails. The three ahead of the exit include a
# narrow unit, seen through the DJ opening in the assembled vehicle.
DRIVER_SASHES = (
    (-5.242, -4.399), (-4.265, -3.568), (-3.479, -2.803), (-2.709, -2.029),
    (-1.988, -1.389), (-1.317, -.649), (-.568, -.197),
    (.831, 1.473), (1.562, 2.183), (2.268, 2.882),
    (2.975, 3.585), (3.680, 4.298),
)
SILL = 1.91
HEAD = 2.636
MEETING = 2.267
RAKE = -.015 / .73  # Side glazing leans in from sill to head.


def window_glass(doc):
    name = 'Workshop_bus_Window_glass'
    for i, mat in enumerate(doc['materials']):
        if mat['name'] == name:
            return i
    index = len(doc['materials'])
    doc['materials'].append({
        'name': name, 'alphaMode': 'BLEND', 'doubleSided': True,
        'pbrMetallicRoughness': {'baseColorFactor': [.075, .14, .17, .43],
                                 'metallicFactor': 0., 'roughnessFactor': .19},
    })
    return index


def finish(doc, name, color, roughness, metallic=0.):
    index = len(doc['materials'])
    doc['materials'].append({'name': 'Workshop_bus_Window_'+name, 'pbrMetallicRoughness': {
        'baseColorFactor': [*color, 1.], 'metallicFactor': metallic, 'roughnessFactor': roughness}})
    return index


class Frame:
    """Batch the extrusions of one rigid assembly into a primitive per finish."""

    def __init__(self, side):
        self.sign = 1 if side == 'driver' else -1
        self.faces = defaultdict(list)

    def bar(self, material, left, right, bottom, top, inner, outer):
        self.faces[material].extend(block(left, right, bottom, top, inner, outer))

    def rim(self, material, left, right, bottom, top, width, inner, outer):
        self.bar(material, left, left+width, bottom, top, inner, outer)
        self.bar(material, right-width, right, bottom, top, inner, outer)
        self.bar(material, left+width, right-width, bottom, bottom+width, inner, outer)
        self.bar(material, left+width, right-width, top-width, top, inner, outer)

    def pane(self, material, left, right, bottom, top, depth):
        self.faces[material].append([(left,bottom,depth), (right,bottom,depth),
                                     (right,top,depth), (left,top,depth)])

    def write(self, model, donor, name, meta, motion=None):
        parts = []
        for material, faces in self.faces.items():
            quads = np.array(faces, dtype=float)
            z = 1.209 + RAKE*(quads[:,:,1]-SILL)
            quads[:,:,2] = self.sign*(z+quads[:,:,2])
            if self.sign < 0:
                quads = quads[:,::-1]
            normals = np.cross(quads[:,1]-quads[:,0], quads[:,2]-quads[:,0])
            normals /= np.linalg.norm(normals, axis=1)[:,None]
            corners = np.arange(4*len(quads)).reshape(-1,4)
            parts.append({'material':material, 'attributes': {
                'POSITION':model.accessor(quads.reshape(-1,3).tolist(),3),
                'NORMAL':model.accessor(normals.repeat(4,axis=0).tolist(),3)},
                'indices':model.accessor(corners[:,[0,1,2,0,2,3]].ravel().tolist(),1,True)})
        mesh = len(model.doc['meshes'])
        model.doc['meshes'].append({'name':name,'primitives':parts})
        donor['children'].append(len(model.doc['nodes']))
        extras = {'road_retained': True, **meta}
        if motion is not None:
            extras['earlMotion'] = {'group':'windows','translation':motion}
        model.doc['nodes'].append({'name':name,'mesh':mesh,'extras':extras})


def split_sash(model, donor, mats, glass, side, index, opening, left, right):
    _, cut_left, cut_right, bottom, top = opening
    fixed, slider = Frame(side), Frame(side)
    metal, rubber, paint = mats
    # The curb photo is steeply oblique. Its ten photographed pillars lean
    # across the apertures; reconstruct their yellow sheet returns to plumb.
    if cut_left < left:
        fixed.bar(paint, cut_left, left, bottom, top, -.024, 0.)
    if right < cut_right:
        fixed.bar(paint, right, cut_right, bottom, top, -.024, 0.)
    fixed.rim(metal, left, right, bottom, top, .016, -.036, .004)
    # Liner inside the jamb makes the clear opening visible in a grazing view.
    fixed.rim(rubber, left+.016, right-.016, bottom+.016, top-.016, .007, -.036, -.005)
    fixed.bar(metal, left+.016, right-.016, MEETING-.009, MEETING+.007, -.020, .001)
    fixed.pane(glass, left+.018, right-.018, bottom+.018, MEETING-.004, -.012)

    # Sliding sash rides a separate inboard track, so its pane and rails pass
    # behind the fixed glass and meeting rail without coplanar faces.
    l, r = left+.017, right-.017
    b, t = MEETING-.003, top-.013
    slider.rim(metal, l, r, b, t, .012, -.033, -.023)
    slider.pane(glass, l+.012, r-.012, b+.012, t-.012, -.028)
    for x in (l+.014, r-.053):
        slider.bar(rubber, x, x+.039, t-.023, t-.004, -.043, -.033)
    travel = MEETING-bottom-.025
    prefix = f'Bus__{side.title()} window {index:02}'
    meta = {'window_station':index, 'window_side':side, 'window_opening_m':list(opening[1:])}
    fixed.write(model, donor, prefix+' fixed sash', dict(meta, window_role='split_fixed'))
    slider.write(model, donor, prefix+' upper sash', dict(meta, window_role='split_sliding'),
                 [0., -travel, -slider.sign*RAKE*travel])


def cab_slider(model, donor, mats, glass):
    left, right, bottom, top = -5.985, -5.354, 1.755, 2.536
    mid = (left+right)/2
    fixed, slider = Frame('driver'), Frame('driver')
    metal, rubber, _ = mats
    # The donor skin turns inward by up to 51.4 mm at the forward jamb.
    # The frame return meets that edge while the glazing stays on the side plane.
    fixed.rim(metal, left, right, bottom, top, .021, -.055, .024)
    fixed.rim(rubber, left+.021, right-.021, bottom+.021, top-.021, .008, -.016, .005)
    fixed.bar(metal, mid-.009, mid+.009, bottom+.021, top-.021, -.008, .010)
    fixed.pane(glass, left+.024, mid, bottom+.023, top-.023, 0.)
    slider.rim(metal, mid-.006, right-.020, bottom+.014, top-.014, .011, -.023, -.014)
    slider.pane(glass, mid+.005, right-.030, bottom+.025, top-.025, -.018)
    slider.bar(rubber, right-.042, right-.025, 2.02, 2.104, -.041, -.023)
    opening = ('driver',left,right,bottom,top)
    meta = {'window_station':0,'window_side':'driver','window_opening_m':list(opening[1:])}
    fixed.write(model, donor, 'Bus__Cab slider fixed sash',dict(meta,window_role='cab_fixed'))
    travel = (right-left)/2-.048
    slider.write(model, donor, 'Bus__Cab slider moving sash',dict(meta,window_role='cab_sliding'),
                 [-travel, 0., 0.])
    return opening


def install_earl_windows(model):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name'] == 'DONOR_BUS')
    glass = window_glass(doc)
    clear = next(i for i,m in enumerate(doc['materials']) if m['name']=='Workshop_bus_DJ_Glazing')
    metal = finish(doc,'sash_aluminum',[.32,.35,.37],.44,.63)
    rubber = finish(doc,'sash_rubber',[.015,.017,.018],.88)
    paint = finish(doc,'post_enamel',[.66,.315,.039],.55)
    mats = (metal, rubber, paint)
    openings = [cab_slider(model,donor,mats,clear)]
    for i,(left,right) in enumerate(DRIVER_SASHES,1):
        opening = ('driver',left,right,SILL,HEAD if i!=1 else 2.631)
        split_sash(model,donor,mats,clear if i in (5,6,7) else glass,
                   'driver',i,opening,left,right)
        openings.append(opening)
    # Measured nominal body-post pitch, with the curb bank registered to the
    # square entrance jamb. The lone sash aft of the egress has solid skin on
    # either side in photo 08 and is independent of the forward bank.
    pitch = 29*INCH
    jamb = next(n for n in doc['nodes'] if n['name']=='Bus__Entrance fixed jamb and stops')
    bank_front = max(doc['accessors'][p['attributes']['POSITION']]['max'][0]
                     for p in doc['meshes'][jamb['mesh']]['primitives'])
    for i in range(10):
        left, right = bank_front+i*pitch, bank_front+(i+1)*pitch
        opening = ('curb',left,right,SILL,HEAD)
        split_sash(model,donor,mats,glass,'curb',i+1,opening,left+.041,right-.041)
        openings.append(opening)
    opening = ('curb',3.582,4.262,SILL,HEAD)
    split_sash(model,donor,mats,glass,'curb',11,opening,3.594,4.247)
    return [*openings,opening]


def verify_windows(model):
    """Check the exported panes, their open daylight and their separated tracks."""
    from dj_booth import read_accessor
    from earl_apertures import surface_fragments

    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    stations = defaultdict(dict)
    for i in donor['children']:
        node = doc['nodes'][i]
        meta = node.get('extras', {})
        if 'window_station' in meta:
            stations[meta['window_side'], meta['window_station']][meta['window_role']] = node
    expected = {('driver',i) for i in range(13)} | {('curb',i) for i in range(1,12)}
    assert stations.keys()==expected, 'Incomplete donor window bank'

    def pane(node, name):
        parts = doc['meshes'][node['mesh']]['primitives']
        glass, = [p for p in parts if doc['materials'][p['material']].get('alphaMode')=='BLEND']
        mat = doc['materials'][glass['material']]
        assert mat['name']==name and mat['doubleSided'], node['name']
        a = read_accessor(model,glass['attributes']['POSITION'])
        assert len(a)==4 and len(read_accessor(model,glass['indices']))==6, node['name']
        return a

    for (side, index), roles in stations.items():
        cab = index==0
        kind = 'cab' if cab else 'split'
        fixed, slider = (roles[kind+'_'+role] for role in ('fixed','sliding'))
        material = ('Workshop_bus_DJ_Glazing' if side=='driver' and index in (0,5,6,7)
                    else 'Workshop_bus_Window_glass')
        fixed_glass, moving_glass = pane(fixed,material),pane(slider,material)
        normal = np.cross(fixed_glass[1]-fixed_glass[0],fixed_glass[2]-fixed_glass[0])
        normal /= np.linalg.norm(normal)
        motion = slider['extras']['earlMotion']
        displacement = np.array(motion['translation'])
        opened = moving_glass+displacement
        assert 'earlMotion' not in fixed['extras'] and motion['group']=='windows'
        if cab:
            # Compare to the donor sheet behind the aft half of the opening,
            # clear of the rounded nose. The glass should continue its plane.
            left, right, bottom, top = fixed['extras']['window_opening_m']
            side_wall = np.vstack([face[:, :3] for _, face in surface_fragments(
                model, (side, (left+right)/2, right, bottom, top))])
            assert np.max(np.abs((side_wall-fixed_glass[0]) @ normal)) < .001, fixed['name']
            assert np.allclose(displacement[1:], 0.), slider['name']
        # The two parallel panes must retain positive track clearance at both
        # endpoints. An upper glass coplanar with the lower would flicker open.
        separation = np.r_[(moving_glass-fixed_glass[0])@normal, (opened-fixed_glass[0])@normal]
        assert separation.max() < -.008 and np.ptp(separation)<2.e-6, slider['name']
        axis = 0 if cab else 1
        assert np.linalg.norm(displacement)>.24 and displacement[axis]<-.24, slider['name']
        closed_lo, closed_hi = moving_glass[:,axis].min(),moving_glass[:,axis].max()
        # A ray halfway across the closed moving glass clears the open unit;
        # its inboard edge is still on the fixed pane's side of the rail.
        assert opened[:,axis].max() < (closed_lo+closed_hi)/2
        assert opened[:,axis].min() > fixed_glass[:,axis].min()
        assert abs(opened[:,axis].max()-fixed_glass[:,axis].max())<.065
