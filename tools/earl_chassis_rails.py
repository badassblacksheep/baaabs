"""Connect Earl's measured inward/front and outward/rear rail sections for display."""
import numpy as np

from field10 import INCH, SURVEY, rail, reading
from field10_assembly import new_mesh
from survey_fit import donor_datums


def section_grid(end, x, sign):
    outer, inner, bottom, top = rail(end)
    lower = reading('CH-004') * INCH
    upper = reading('CH-005') * INCH
    web = SURVEY['inferences']['chassis_rail_geometry']['web_thickness'] * INCH
    inner, outer = inner / 2, outer / 2
    web_inner = outer - web if end == 'front' else inner
    web_outer = outer if end == 'front' else inner + web
    # Nodes at the free flange edge coincide with the web on the closed side.
    # Connecting corresponding nodes tapers the flanges across the assumed
    # transition while the web remains upright and continuous.
    return np.array([[x, y, sign*z]
                     for y in (bottom, bottom+lower, top-upper, top)
                     for z in (inner, web_inner, web_outer, outer)])


def run_mesh(model, name, a, b, sign, material, *, cap_start=False, cap_end=False):
    # A cross-section has seven material cells: two full-width flanges and
    # the central web. Only their perimeter is skinned, including exposed tips.
    cells = [(row, col) for row in range(3) for col in range(3) if row != 1 or col == 1]
    triangles = []

    def quad(i, j, k, l):
        for tri in [(i, j, k), (i, k, l)]:
            triangles.append(tri if sign > 0 else tri[::-1])

    for row, col in cells:
        i = 4*row+col
        corners = [i, i+1, i+5, i+4]
        for j, k, neighbour in zip(corners, corners[1:]+corners[:1],
                                    [(row-1,col), (row,col+1), (row+1,col), (row,col-1)]):
            if neighbour not in cells:
                quad(j, j+16, k+16, k)
        if cap_start:
            quad(*corners)
        if cap_end:
            quad(*(j+16 for j in reversed(corners)))
    return new_mesh(model, name, np.concatenate((a, b)), triangles, material)


def install_chassis_rails(model, design):
    doc = model.doc
    bus = next(n for n in doc['nodes'] if n['name'] == 'DONOR_BUS')
    nodes = {doc['nodes'][i]['name']: doc['nodes'][i] for i in bus['children']}
    _, _, axle, _ = donor_datums(doc)
    join_start, join_end = axle + np.array(design['railTransitionFromRearAxleIn']) * INCH
    material = len(doc['materials'])
    doc['materials'].append({'name':'Workshop_bus_Chassis_painted_steel',
                             'pbrMetallicRoughness':{'baseColorFactor':[.061,.070,.077,1.],
                                                     'metallicFactor':.32, 'roughnessFactor':.76}})
    for side, sign in [('driver',1), ('passenger',-1)]:
        front, rear = [nodes[f'Bus__{end} chassis section {side}'] for end in ['Front','Rear']]
        # Keep the measured-section display endpoints under the existing portal
        # seats. The survey places no physical rail termination aft of that seat.
        def bounds(node):
            prim, = doc['meshes'][node['mesh']]['primitives']
            pos = doc['accessors'][prim['attributes']['POSITION']]
            return pos['min'][0], pos['max'][0]
        start, old_front_end = bounds(front)
        old_rear_start, end = bounds(rear)
        if not old_front_end <= join_start < join_end <= old_rear_start:
            raise ValueError('Rail transition must lie between the two surveyed sections')
        a, b = section_grid('front', start, sign), section_grid('front', join_start, sign)
        c, d = section_grid('rear', join_end, sign), section_grid('rear', end, sign)
        for node, p, q, at_front in [(front, a, b, True), (rear, c, d, False)]:
            run_mesh(model, node['name'], p, q, sign, material, cap_start=at_front, cap_end=not at_front)
            doc['meshes'][node['mesh']] = doc['meshes'].pop()
            node['extras']['underbody_role'] = 'chassis_rail'
        name = f'Bus__Chassis rail transition {side}'
        mesh = run_mesh(model, name, b, c, sign, material)
        bus['children'].append(len(doc['nodes']))
        doc['nodes'].append({'name':name, 'mesh':mesh,
                             'extras':{'underbody_role':'rail_transition', 'side':side, 'road_retained':True,
                                       'geometry_basis':'Illustrative flange handoff near rear axle. '
                                                        'Station, joint detail and rear drop unmeasured.'}})
