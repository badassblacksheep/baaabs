"""Earl's common through-storage tray, formed end walls and paired side openings."""
import numpy as np

from field10 import INCH, rail
from field10_assembly import new_mesh
from survey_fit import donor_datums


def extrude_cells(cells, axis, depth):
    """Extrude adjoining CCW quads; only perimeter edges receive thickness faces."""
    vertices, triangles = [], []
    perimeter = set()

    def quad(points):
        i = len(vertices)
        vertices.extend(points)
        triangles.extend([(i, i+1, i+2), (i, i+2, i+3)])

    def far(p):
        q = list(p)
        q[axis] += depth
        return q

    for cell in cells:
        quad(cell[::-1])
        quad([far(p) for p in cell])
        for a, b in zip(cell, cell[1:]+cell[:1]):
            if (b, a) in perimeter:
                perimeter.remove((b, a))
            else:
                perimeter.add((a, b))
    for a, b in sorted(perimeter):
        quad([a, b, far(b), far(a)])
    return vertices, triangles


def xy_rect(x0, x1, y0, y1, z):
    return [(x0,y0,z), (x1,y0,z), (x1,y1,z), (x0,y1,z)]


def yz_rect(x, y0, y1, z0, z1):
    return [(x,y0,z0), (x,y1,z0), (x,y1,z1), (x,y0,z1)]


def install_storage_bay(model, design):
    """Install into the road-retained donor. Configuration dimensions are in inches."""
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name'] == 'DONOR_BUS')
    center = float(donor_datums(doc)[0]) + design['centerFromFrontBumperIn']*INCH
    length = design['insideLengthIn']*INCH
    xmin, xmax = center-length/2, center+length/2
    half = design['insideWidthIn']*INCH/2
    jamb = design['centerJambWidthIn']*INCH/2
    outer, inner, rail_bottom, rail_top = rail('front')
    floor = rail_bottom-design['underRailClearanceIn']*INCH
    ceiling = floor + design['insideHeightIn']*INCH
    head = design['doorHeadAboveGroundIn']*INCH
    pitch = design['corrugationPitchIn']*INCH
    # Small sheet folds, stock gauge and installation gaps are visual estimates.
    gauge, relief, clearance = .002, .009, .005
    sill_drop, sill_return = .024, .029
    if not (floor < rail_bottom < head < ceiling and abs(ceiling-rail_top) <= clearance):
        raise ValueError('Storage heights do not meet the surveyed rail and door elevations')
    mats = {}
    for key, color, metal, roughness in (
        ('pan', [.28,.30,.32], .55, .66),
        ('box', [.105,.121,.125], .34, .78),
        ('surround', [.26,.275,.265], .46, .65),
    ):
        mats[key] = len(doc['materials'])
        doc['materials'].append({'name':'Workshop_bus_Bay_'+key, 'pbrMetallicRoughness':{
            'baseColorFactor':[*color, 1.], 'roughnessFactor':roughness, 'metallicFactor':metal}})

    def add(label, role, material, cells, axis, depth):
        name = 'Bus__Storage bay '+label
        vertices, triangles = extrude_cells(cells, axis, depth)
        mesh = new_mesh(model, name, vertices, triangles, mats[material])
        donor['children'].append(len(doc['nodes']))
        doc['nodes'].append({'name':name, 'mesh':mesh, 'extras':{
            'road_retained':True, 'underbody_role':role}})

    # One folded sheet runs beneath both channels and through the central door
    # jamb. The seller's quoted 11-inch clearance is from the top of the ribs.
    sample = [(xmin, floor)]
    for i in range(int(np.ceil(length/pitch))):
        for u, down in ((.23,0),(.33,relief),(.67,relief),(.77,0),(1.,0)):
            x = xmin+(i+u)*pitch
            if x < xmax-1e-7:
                sample.append((x, floor-down))
            else:
                # Trim the last rib to the wall for a non-integral pitch count.
                x0, y0 = sample[-1]
                sample.append((xmax, y0 + (floor-down-y0)*(xmax-x0)/(x-x0)))
                break
        if sample[-1][0] == xmax:
            break
    pan = [[(a,ha-gauge,-half), (b,hb-gauge,-half), (b,hb,-half), (a,ha,-half)]
           for (a,ha),(b,hb) in zip(sample, sample[1:])]
    add('corrugated floor', 'bay_pan', 'pan', pan, 2, 2*half)

    # Both end walls have real openings around the surveyed channel envelopes.
    # The lips and ceiling run outside those slots; neither rail ends at a wall.
    z_edges = [-half, -outer/2-clearance, -inner/2+clearance,
               inner/2-clearance, outer/2+clearance, half]
    notch = rail_bottom-clearance
    floor_under = floor-relief-gauge
    for label, x in [('front',xmin-gauge), ('rear',xmax)]:
        cells = [yz_rect(x,floor_under,notch,a,b) for a,b in zip(z_edges,z_edges[1:])]
        cells += [yz_rect(x,notch,ceiling,z_edges[i],z_edges[i+1]) for i in (0,2,4)]
        add(label+' end wall', 'bay_bulkhead', 'box', cells, 0, gauge)

    # Thin upper closing sheets flank the rails. Leave the full transverse
    # aisle below the rails open, as seen with both pairs of side doors lifted.
    for label, i in [('curb',0),('center',2),('driver',4)]:
        cells = [xy_rect(xmin,xmax,ceiling,ceiling+gauge,z_edges[i])]
        add(label+' ceiling', 'bay_ceiling', 'box', cells, 2, z_edges[i+1]-z_edges[i])

    # The open inspection geometry sits behind the photographed exterior doors.
    # The second pair faces the first across a common floor.
    reveal = .012
    xs = [xmin-reveal, xmin, center-jamb, center+jamb, xmax, xmax+reveal]
    for name, z0 in [('driver',half),('curb',-half-sill_return)]:
        bands = [(floor-sill_drop,floor), (floor,head), (head,ceiling)]
        cells = [xy_rect(a,b,y0,y1,z0) for i,(a,b) in enumerate(zip(xs,xs[1:]))
                 for k,(y0,y1) in enumerate(bands) if k!=1 or i in (0,2,4)]
        add(name+' twin door surround', 'bay_openings', 'surround', cells, 2, sill_return)

    return {
        'target_m':[center,(floor+ceiling)/2,0.], 'bay_x_m':[xmin,xmax], 'width_m':2*half,
        'floor_crest_m':floor, 'ceiling_m':ceiling, 'rail_bottom_m':rail_bottom,
        'door_head_m':head, 'openings_x_m':[[xmin,center-jamb],[center+jamb,xmax]],
    }
