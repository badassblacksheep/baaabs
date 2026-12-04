"""Photo-fitted interior of Morton's 2007 HDX. Local dimensions are visual estimates.

Morton auction 4108380: 03 and 04 show the seat, steering wheel, left switch bank
and instrument layout. 09, 10 and 13 register the rear exit, engine and last row.
The depth of the shelf and the concealed engine enclosure still need a field survey.
"""
from collections import defaultdict
from math import cos, pi, sin, tau

import numpy as np

from dj_booth import add_material, block
from earl_entry_door import tube
from earl_service_openings import rounded
from field10 import INCH, reading
from field10_assembly import flat_primitive
from survey_fit import donor_datums


def bridge(a, b):
    return [[p, q, s, r] for p, q, r, s in zip(a, np.roll(a, -1, axis=0),
                                                  b, np.roll(b, -1, axis=0))]


def solid(rings):
    """Cap and connect closed rings ordered counterclockwise toward the last ring."""
    faces = [rings[0][::-1], rings[-1]]
    for a, b in zip(rings, rings[1:]):
        faces.extend(bridge(a, b))
    return faces


def pad(cx, cz, sections):
    """Horizontal upholstery profiles, from lower welt to crown; +X is aft."""
    rings = []
    for height, shift, depth, width, corner in sections:
        x, z = rounded([-.5*depth, .5*depth, -.5*width, .5*width], corner).T
        rings.append(np.column_stack((cx+shift+x, np.full_like(x, height), cz-z)))
    return solid(rings)


def in_frame(faces, center, across, up):
    axes = np.array([across, up, np.cross(across, up)])
    return [np.asarray(face) @ axes + center for face in faces]


def circular(radius, depth, count=32):
    a = np.arange(count) * tau/count
    return np.column_stack((radius*np.cos(a), radius*np.sin(a), np.full(count, depth)))


def cockpit(add, nose, floor, wall):
    # Local y=0 is the modeled cabin floor, x=0 the surveyed bumper datum.
    seat_x, z = .97, wall-.52
    black, metal, vinyl = 'molded black', 'brushed metal', 'driver upholstery'
    def part(name, groups):
        add(name, groups, [nose, floor, 0.])

    frame = block(seat_x-.21,seat_x+.22,0,.026,z-.19,z+.19)
    for side in (-.14, .14):
        frame += block(seat_x-.23,seat_x+.24,.026,.065,z+side-.018,z+side+.018)
    part('Driver seat tracks', {metal: frame})
    # The flared folds make the suspension boot readable from the stepwell.
    folds = [(.063,0,.33,.31,.026)]
    for i in range(5):
        y = .077+i*.044
        folds.extend([(y,0,.36,.34,.032),(y+.010,0,.36,.34,.032),
                      (y+.031,0,.31,.29,.024)])
    folds.append((.323,0,.39,.36,.028))
    part('Driver seat pedestal', {black: pad(seat_x,z,folds)})
    part('Driver seat cushion', {vinyl: pad(seat_x,z,[
        (.318,0,.42,.43,.066),(.347,-.008,.50,.49,.076),
        (.396,-.012,.52,.50,.079),(.435,-.014,.49,.48,.075),
        (.45,-.016,.42,.41,.073)])})
    # Raised piping follows the upholstery break around the seat pan.
    perimeter = rounded([-.253,.247,-.246,.246],.074)
    piping = [[seat_x+x,.406,z-u] for x,u in perimeter]
    part('Driver cushion welt', {'seat piping':tube(piping+piping[:1],.0034)})
    back = pad(seat_x,z,[(.388,.188,.100,.422,.042),(.455,.196,.128,.482,.049),
                          (.62,.215,.145,.483,.056),(.77,.238,.115,.442,.049),
                          (.98,.268,.104,.415,.044),(1.044,.275,.090,.356,.039),
                          (1.063,.278,.064,.304,.030)])
    buckle = tube([(seat_x+.14,.31,z-.188),(seat_x+.115,.438,z-.258)], .012)
    buckle += block(seat_x+.081,seat_x+.143,.429,.481,z-.275,z-.247)
    part('Driver high back and belt buckle', {vinyl:back, black:buckle,
         'release red':block(seat_x+.09,seat_x+.134,.477,.485,z-.272,z-.249)})

    # Broad upper dash with a narrower footwell, then a sloped two-dial binnacle.
    dash = pad(.255,.423,[(.005,-.064,.245,.67,.046),(.285,-.045,.30,.81,.050),
                          (.39,-.016,.39,.99,.065),(.51,.040,.526,1.18,.073),
                          (.56,.032,.530,1.19,.073),(.695,.007,.458,1.18,.070),
                          (.730,-.004,.432,1.16,.063),(.739,-.014,.404,1.12,.057)])
    part('Driver dashboard', {black:dash})
    across = np.array([0.,0.,-1.])
    up = np.array([-.52,np.sqrt(1-.52**2),0.])
    face = np.array([.564,.638,z-.206])
    def instrument(faces):
        return in_frame(faces,face,across,up)
    def plaque(w,h,r,d):
        return np.column_stack((rounded([-w/2,w/2,-h/2,h/2],r),
                                np.full(20,d)))
    parts = defaultdict(list)
    parts['dash trim'] = instrument(solid([plaque(.476,.204,.034,-.035),
                                            plaque(.468,.201,.031,.006)]))
    parts['dial face'] = instrument(solid([plaque(.450,.184,.025,.006),
                                            plaque(.446,.182,.024,.010)]))
    # The close-up shows tach and speed at center, three auxiliaries on each side.
    gauges = [(-.060,-.015,.056),(.060,-.015,.056)]
    gauges += [(side,y,.022) for side in (-.166,.166) for y in (-.053,0,.054)]
    for i,(u,v,r) in enumerate(gauges):
        offset = np.array([u,v,0.])
        edge = [circular(r,.011),circular(r,.015),circular(r*.92,.015)]
        parts['dial bezel'] += instrument([np.asarray(q)+offset for q in
            bridge(edge[0],edge[1])+bridge(edge[1],edge[2])])
        # Small triangular divisions and a tapered needle keep the dials legible
        # through the steering rim without embedding glare from the auction photo.
        for angle in np.linspace(-pi*.22,pi*1.22,19 if i<2 else 7):
            tip = np.array([cos(angle),sin(angle)])
            cross = np.array([-tip[1],tip[0]])*.0013
            uv = np.array([[u,v]+r*.83*tip+cross,[u,v]+r*.83*tip-cross,[u,v]+r*.69*tip])
            parts['dial ink'] += instrument([np.column_stack((uv,np.full(3,.016)))])
        angle = [pi,.25+pi,pi*.48,pi,pi*1.18,pi*.19,0.,-.15][i]
        tip = np.array([cos(angle),sin(angle)])
        side = np.array([-tip[1],tip[0]])*.0022
        uv = np.array([[u,v]-r*.18*tip+side,[u,v]-r*.18*tip-side,[u,v]+r*.79*tip])
        parts['release red'] += instrument([np.column_stack((uv,np.full(3,.018)))])
    parts['LCD'] = instrument(block(-.036,.036,.042,.067,.010,.013))
    part('Driver instrument cluster', parts)

    wheel = np.array([.666,.726,z])
    up = np.array([-.74,np.sqrt(1-.74**2),0.])
    normal = np.cross(across,up)
    column = tube([wheel-.34*normal,wheel-.038*normal],.039)
    rim = []
    a = np.arange(48)*tau/48
    for b in np.arange(10)*tau/10:
        radius = .214+.016*cos(b)
        rim.append(np.column_stack((radius*np.cos(a),radius*np.sin(a),np.full(48,.016*sin(b)))))
    rubber = [p for k,r in enumerate(rim) for p in bridge(r,rim[(k+1)%len(rim)])]
    spokes = []
    for angle in (pi*.15,pi*.85,pi*1.48):
        radial = np.array([cos(angle),sin(angle)])
        side = np.array([-radial[1],radial[0]])
        outline = np.array([.043*radial-.024*side,.205*radial-.013*side,
                            .205*radial+.013*side,.043*radial+.024*side])
        spokes += solid([np.column_stack((outline,np.array([-.038,-.005,-.005,-.038])+d))
                         for d in (0.,.011)])
    horn = solid([circular(.056,-.055),circular(.064,-.032),circular(.055,-.012),circular(.037,.003)])
    part('Driver steering wheel and column', {black: column+in_frame(rubber+horn,wheel,across,up),
         'dash trim':in_frame(spokes,wheel,across,up),
         metal:in_frame(solid([circular(.017,.004),circular(.015,.006)]),wheel,across,up)})

    # The rocker faces rise toward the side glass. The passage to the steps stays open.
    bank_z = wall-.105
    shell = pad(.664,bank_z,[(.025,0,.94,.185,.045),(.53,0,1.03,.214,.051),
                             (.565,0,1.04,.218,.049)])
    panel = np.array([.669,.572,bank_z])
    along = np.array([-1.,0.,0.])
    slope = np.array([0.,.54,np.sqrt(1-.54**2)])
    # Local outward normal points up and inboard.
    switches = []
    for i in range(10):
        u = -.382+i*.068
        switches += block(u,u+.034,-.030,.017,.012,.023)
        switches += block(u+.004,u+.030,.017,.035,.012,.020)
    controls = {black:shell, 'dash trim':in_frame(block(-.49,.49,-.099,.099,-.066,.011),panel,along,slope),
                'rocker':in_frame(switches,panel,along,slope),
                'release red':in_frame(block(.284,.316,-.030,.035,.013,.024),panel,along,slope)}
    part('Driver side switch console',controls)
    pedals = []
    for pz,w,h in ((z+.062,.087,.072),(z-.094,.054,.112)):
        pedals += tube([(.39,.208,pz),(.47,.080,pz)],.012)
        pedals += in_frame(block(-w/2,w/2,-h/2,h/2,-.007,.007),
                           [.47,.081,pz],across,np.array([-.80,.60,0.]))
    part('Driver pedals',{black:pedals})
    return [nose+.71,floor+.57,z-.075]


def rear_cabin(add, rear, sill, floor, half):
    # The shelf is fixed to the donor, ahead of the inward face of the exit seal.
    # Its nose and the upholstered bench have separate profiles in side elevation.
    deck = sill-floor-.021
    def part(name, groups):
        add(name, groups, [rear,floor,0.])
    width = 2*half-.075
    case = pad(-.276,0,[(0.,0,.552,width-.040,.025),
                        (.33,0,.552,width,.026),(deck-.024,0,.552,width,.028)])
    part('Rear engine compartment cover',{'engine enclosure':case})
    top = pad(-.282,0,[(deck-.026,0,.562,width+.010,.025),
                        (deck-.008,0,.562,width+.010,.026),(deck,0,.548,width,.025)])
    part('Rear emergency exit sill',{'sill rubber':top,
         'brushed metal':block(-.564,-.554,deck-.029,deck-.010,-width/2+.033,width/2-.033)})
    # The last-row back spans the aisle in photo 13. Keep both the bench and
    # deck below the lowest corner of the existing moving window.
    seat = pad(-.775,0,[(.282,0,.368,width-.080,.053),(.314,0,.420,width-.038,.060),
                        (.387,-.005,.426,width-.032,.065),(.419,-.005,.392,width-.046,.057)])
    back = pad(-.585,0,[(.341,0,.088,width-.072,.034),(.399,-.015,.104,width-.032,.040),
                         (deck-.099,-.009,.108,width-.038,.044),
                         (deck-.037,.001,.093,width-.060,.037),
                         (deck-.021,.003,.065,width-.103,.027)])
    part('Rear bench seat and backrest',{'bench vinyl':seat+back})
    frames = []
    for side in (-1,1):
        for u in (.35,.82):
            z = side*u*half
            frames += tube([(-.895,0.,z),(-.895,.257,z),(-.865,.286,z),(-.569,.286,z)],.014)
    part('Rear bench frame',{'dash trim':frames})
    rim = rounded([-.209,.203,-width/2+.018,width/2-.018],.061)
    piping = [[-.775+x,.369,-z] for x,z in rim]
    part('Rear bench cushion welt',{'bench piping':tube(piping+piping[:1],.004)})
    return [rear-.52,floor+.50,0.]


def install_cabin_furniture(model):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    donor_nodes = {doc['nodes'][i]['name']:doc['nodes'][i] for i in donor['children']}
    def extent(name, axis, end):
        n = donor_nodes['Bus__'+name]
        p = doc['meshes'][n['mesh']]['primitives']
        op = min if end=='min' else max
        return op(doc['accessors'][part['attributes']['POSITION']][end][axis] for part in p) + n.get('translation',[0,0,0])[axis]
    palette = {
        'driver upholstery':([.18,.177,.166],.94,0.), 'bench vinyl':([.123,.149,.192],.53,0.),
        'seat piping':([.116,.115,.108],.88,0.), 'bench piping':([.086,.106,.14],.61,0.),
        'molded black':([.030,.033,.036],.77,.03), 'dash trim':([.09,.098,.105],.62,.28),
        'brushed metal':([.41,.42,.41],.46,.65), 'dial face':([.010,.014,.016],.62,.02),
        'dial bezel':([.17,.18,.18],.48,.52), 'dial ink':([.81,.80,.74],.81,0.),
        'LCD':([.226,.263,.178],.68,0.), 'release red':([.46,.020,.012],.66,.04),
        'rocker':([.055,.058,.063],.70,.04), 'engine enclosure':([.27,.27,.25],.76,.12),
        'sill rubber':([.090,.092,.086],.89,.04)}
    mats = {key:add_material(model,'Workshop_bus_Cabin_'+key.replace(' ','_'),[*rgb,1.],rough,metal)
            for key,(rgb,rough,metal) in palette.items()}
    def add(label, groups, offset):
        name = 'Bus__'+label
        primitives = []
        for key,faces in groups.items():
            points, triangles = [], []
            for face in faces:
                start = len(points)
                points.extend(face)
                triangles.extend((start,start+j,start+j+1) for j in range(1,len(face)-1))
            primitives.append(flat_primitive(model,points,triangles,mats[key]))
        mesh = len(doc['meshes'])
        doc['meshes'].append({'name':name,'primitives':primitives})
        donor['children'].append(len(doc['nodes']))
        doc['nodes'].append({'name':name,'mesh':mesh,'translation':offset,
                             'extras':{'road_retained':True,'cabin_furniture':True}})
    floor = extent('Underside',1,'max')
    half = reading('INT-002') * INCH/2
    front = cockpit(add, float(donor_datums(doc)[0]), floor, half)
    rear = rear_cabin(add, extent('Rear emergency window jamb',0,'min')-.008,
                      extent('Rear emergency window jamb',1,'min'), floor, half)
    doc['scenes'][doc.get('scene',0)]['extras']['cabin_furniture'] = {
        'driver_target_m':front, 'rear_target_m':rear,
        'source':'Morton 4108380 photos 03, 04, 09, 10, 13; Earl field reading INT-002.',
        'fit':'Visual estimates for seat, dash, bench and engine-cover dimensions.'}
