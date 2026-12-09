"""Continue Earl's surveyed donor wheel openings into the passenger compartment."""
from dataclasses import dataclass

import numpy as np

from dj_booth import read_accessor
from field10 import INCH, reading
from field10_assembly import flat_primitive


@dataclass
class WheelTub:
    # Donor coordinates. +X aft, +Y up, +Z driver.
    section: np.ndarray
    inner_z: float
    wall_z: float
    outer_z: float
    floor_outline: np.ndarray

    def floor_cut(self):
        return {'surface':'floor', 'polygon':self.floor_outline.tolist()}


def install_wheel_tubs(model, floor, fit):
    """Retain the outer mouth verbatim. Lift the liner inside the body and clear the duals."""
    doc = model.doc
    nodes = {n['name']: n for n in doc['nodes']}
    tubs = {}
    for side, sign in [('Driver', 1), ('Curb', -1)]:
        for end in ('Front', 'Rear'):
            # Donor wheel names use +1 on the curb side.
            node = nodes[f'Bus__{end} wheelhouse {-sign}']
            source, = doc['meshes'][node['mesh']]['primitives']
            origin = np.array(node['translation'])
            xyz = read_accessor(model, source['attributes']['POSITION']) + origin
            outer = max(sign*xyz[:, 2])
            at_lip = xyz[np.isclose(sign*xyz[:, 2], outer), :2]
            # The inlet mesh also has vertical returns. Keep the highest vertex
            # at each station to recover the actual opening, including its springline.
            stations = np.unique(at_lip[:, 0])
            lip = np.column_stack((stations, [max(at_lip[at_lip[:, 0] == x, 1]) for x in stations]))
            inner = min(sign*xyz[:, 2])
            if end == 'Rear':
                tire = nodes[f'Bus__Rear inner {-sign}']
                part, = doc['meshes'][tire['mesh']]['primitives']
                tire_z = read_accessor(model, part['attributes']['POSITION'])[:, 2] + tire['translation'][2]
                inner = min(inner, min(sign*tire_z) - fit['rearDualSideClearanceIn']*INCH)
            wall = reading('INT-002')*INCH/2
            crown = floor + fit['crownAboveFloorIn'][end.lower()]*INCH
            inside = lip + [0., crown - max(lip[:, 1])]
            # Explicit floor crossings keep the exposed trim, well and floor opening coincident.
            crossings = np.flatnonzero(np.diff(inside[:, 1] > floor))
            if len(crossings) != 2:
                raise ValueError(f'{end} wheel arch must cross the floor twice')
            for index in reversed(crossings):
                a, b = inside[index:index+2]
                x = a[0] + (b[0]-a[0])*(floor-a[1])/(b[1]-a[1])
                inside = np.insert(inside, index+1, [x, floor], axis=0)
            lip = np.column_stack((inside[:, 0], np.interp(inside[:, 0], lip[:, 0], lip[:, 1])))

            def ring(profile, z):
                return np.column_stack((profile, np.full(len(profile), sign*z)))

            # Keep the original outer rim and taper only within the wall thickness.
            # Inboard of the wall, the arched ceiling of the tire cavity runs to its end plate.
            rim, shoulder, endcap = ring(lip, outer), ring(inside, wall), ring(inside, inner)
            bottom = endcap.copy()
            bottom[:, 1] = xyz[:, 1].min()
            vertices = np.vstack((rim, shoulder, endcap, bottom))
            count = len(rim)
            faces = []
            for strip in range(3):
                for k in range(strip*count, (strip+1)*count-1):
                    faces.extend([(k, k+1, k+count), (k+1, k+1+count, k+count)])
            if sign == 1:
                faces = [tri[::-1] for tri in faces]
            updated = flat_primitive(model, vertices-origin, faces, source['material'])
            node.setdefault('extras', {})['exterior_source_mesh'] = node['mesh']
            node['mesh'] = len(doc['meshes'])
            doc['meshes'].append({'name':node['name'], 'primitives':[updated]})
            visible = inside[inside[:, 1] >= floor]
            # The shoulder slopes down to the outer rim. Its intersection with the
            # slab follows the rim instead of punching a rectangular hole in the sill.
            lift = crown - max(lip[:, 1])
            shoulder_z = wall + (outer-wall)*np.minimum(1., (visible[:, 1]-floor)/lift)
            footprint = np.vstack(([visible[0,0], sign*inner],
                                   np.column_stack((visible[:,0], sign*shoulder_z)),
                                   [visible[-1,0], sign*inner]))
            tubs[side, end] = WheelTub(visible, sign*inner, sign*wall, sign*outer, footprint)
    return tubs
