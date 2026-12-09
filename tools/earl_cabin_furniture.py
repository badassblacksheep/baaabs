"""Photo-fitted interior of Morton's 2007 HDX. Local dimensions are visual estimates.

Morton auction 4108380: 03 and 04 show the seat, steering wheel, left switch bank
and instrument layout. 09, 10 and 13 register the rear exit, engine and last row.
The depth of the shelf and the concealed engine enclosure still need a field survey.
"""
from collections import defaultdict
from math import cos, pi, sin, tau

import numpy as np

from dj_booth import add_material, block, read_accessor
from earl_cockpit_stereo import cameras, cockpit_landmarks
from earl_cockpit_photos import CockpitPhotos, REFERENCE, SOURCE as PHOTO_MARKS, project
from earl_entry_door import tube
from body_workshop import surfaces, world_meshes
from earl_curb_exterior import clip_band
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


def plate(width, height, radius, bottom, top):
    uv = rounded([-width/2,width/2,-height/2,height/2],radius)
    return solid([np.column_stack((uv,np.full(len(uv),d))) for d in (bottom,top)])


def knob(radius, depth, count=12):
    return solid([circular(radius*.85,0,count),circular(radius,depth*.28,count),
                  circular(radius*.92,depth,count)])


def rocker(u, v):
    # Bevelled rectangular paddle with a shorter, raised upper end.
    def ring(width, height, lift, tilt):
        uv = np.array([[-.44,-.5],[.44,-.5],[.5,-.44],[.5,.44],
                       [.44,.5],[-.44,.5],[-.5,.44],[-.5,-.44]])*[width,height]
        return np.column_stack((u+uv[:,0],v+uv[:,1],lift+tilt*uv[:,1]))
    return solid([ring(.026,.048,.001,0.),ring(.023,.046,.008,.16)])


def dial_digits(value, center, height, depth):
    """Small printed numerals on Morton's dial faces, batched with the ticks."""
    rows = ('75557','26227','71747','71717','55711','74717','74757','71111','75757','75717')
    digits = str(value)
    pitch = height/5
    left = center[0]-(len(digits)*4-1)*pitch/2
    faces = []
    for i,ch in enumerate(digits):
        for row,bits in enumerate(rows[int(ch)]):
            x,y = left+i*4*pitch, center[1]+(1.5-row)*pitch
            for col in range(3):
                if int(bits)&(4>>col):
                    a = x+col*pitch
                    faces.append([[a,y,depth],[a+pitch,y,depth],[a+pitch,y+pitch,depth],[a,y+pitch,depth]])
    return faces


def dashboard(part, photos, landmarks, windshield_x):
    # The end cheek in 02 fixes the incline. Its stereo brow locates the working
    # plane in the cab. Register visible faces to 03 before extruding the returns.
    entry, station = cameras()
    brow = landmarks['dash_aisle_brow_m']
    def on_aisle_cheek(pixel):
        ray = entry.ray(pixel)
        return entry.center + ray*(brow[2]-entry.center[2])/ray[2]
    outline = PHOTO_MARKS['brow']
    top, lower = [on_aisle_cheek(p) for p in outline['entryFaceEdgePx']]
    up = (top-lower)/np.linalg.norm(top-lower)
    across = np.array([0.,0.,-1.])
    normal = np.cross(across,up)
    def on_panel(pixel, relief=0.):
        ray = station.ray(pixel)
        point = station.center + ray*((brow-station.center)@normal+relief)/(ray@normal)
        return np.array([(point-brow)@across,(point-brow)@up])
    def skin(faces):
        return in_frame(faces,brow,across,up)
    def insert(faces, u, v, depth=0.):
        return skin([np.asarray(face)+[u,v,depth] for face in faces])
    def control(name, relief=0.):
        return on_panel(PHOTO_MARKS['forwardControlsPx'][name],relief)

    shell, lip, strip = [], [], []
    for u,v in [on_panel(px) for px in outline['stationUpperEdgePx']]:
        # Roll the brow over the sloping face and taper the molded aisle end.
        shell.append([[u,v+h,d] for h,d in [(-.370,-.140),(-.370,-.025),
                      (-.343,-.005),(-.025,-.005),(-.010,-.016),
                      (-.008,-.045),(-.058,-.096),(-.279,-.165)]])
        strip.append([[u,v+h,d] for h,d in [(-.352,-.009),(-.350,.003),
                      (-.229,.003),(-.224,-.008)]])
        lip.append([[u,v+h,d] for h,d in [(-.035,-.016),(-.031,.003),
                     (-.018,.013),(-.003,.006),(0.,-.013),(-.004,-.039),
                     (-.018,-.055),(-.040,-.052)]])
    # Depth behind the fascia is unobserved. Form its forward return on the
    # cabin side of the actual glass/gasket envelope, including the curved edges.
    def cowl(rings):
        faces = skin(solid([r[::-1] for r in rings]))
        for face in faces:
            face[:,0] = np.maximum(face[:,0],windshield_x+.020)
        return faces
    # The switch bank supports the outboard end. The aisle-end heater case
    # stands beside the pedals. Keep the space behind the two treadles open.
    plinth = pad(.249,.062,[(.003,0,.219,.150,.035),(.25,-.004,.237,.155,.033),
                             (.36,.015,.253,.161,.034),(.435,.018,.248,.150,.031)])
    heater = pad(.234,-.143,[(.021,0,.183,.419,.038),(.245,.006,.216,.441,.040),
                              (.316,.009,.232,.434,.044),(.348,0,.217,.397,.041)])
    part('Driver dashboard',{'molded black':cowl(shell)+plinth, 'dash molding':cowl(lip)+heater})
    part('Driver lower dash strip',{'dash trim':skin(solid([s[::-1] for s in strip]))})

    # Register the 04 dial glass to the inclined 03 instrument face. Use a
    # rigid in-plane similarity so the photographed dials stay circular.
    w,h = PHOTO_MARKS['cluster']['sizeEstimateM']
    corners = np.array([[-1,1],[1,1],[1,-1],[-1,-1]])*[w/2,h/2]
    pixels = project(np.linalg.inv(photos.station_plane),corners)
    fitted = np.array([on_panel(p) for p in pixels])
    a,values,b = np.linalg.svd(corners.T @ (fitted-fitted.mean(axis=0)))
    similarity = (a@b)*(sum(values)/np.sum(corners**2))
    def instrument(faces):
        polygon = []
        for f in faces:
            uvw = np.asarray(f,dtype=float).copy()
            uvw[:,:2] = fitted.mean(axis=0) + uvw[:,:2] @ similarity
            uvw[:,2] += .003
            polygon.append(uvw)
        return skin(polygon)
    def gauge_plate(faces,xy):
        return instrument([np.asarray(f)+[*xy,0.] for f in faces])
    parts = defaultdict(list)
    parts['dash trim'] = instrument(plate(.411,.210,.028,-.005,.005))
    parts['dial face'] = instrument(plate(*PHOTO_MARKS['cluster']['sizeEstimateM'],.024,.004,.010))
    gauge_names = ['tach','speed','oil','water','transmission','fuel','primaryAir','secondaryAir']
    for i,name in enumerate(gauge_names):
        u,v = photos.gauge(name)
        r = .051 if i<2 else .024
        offset = np.array([u,v,0.])
        edge = [circular(r,.011),circular(r,.014),circular(r*.94,.014)]
        parts['dial bezel'] += instrument([np.asarray(q)+offset for q in
            bridge(edge[0],edge[1])+bridge(edge[1],edge[2])])
        lo = pi*.22 if name=='tach' else -pi*.22
        for j,angle in enumerate(np.linspace(lo,pi*1.24,30 if i<2 else 10)):
            tip = np.array([cos(angle),sin(angle)])
            side = np.array([-tip[1],tip[0]])*.00105
            inner = r*(.83 if j%3==0 else .87)
            uv = np.array([[u,v]+r*.95*tip+side,[u,v]+r*.95*tip-side,
                           [u,v]+inner*tip-side,[u,v]+inner*tip+side])
            parts['dial ink'] += instrument([np.column_stack((uv,np.full(4,.015)))])
        if i<2:
            values = range(0,31,5) if name=='tach' else range(5,86,10)
            for value,angle in zip(values,np.linspace(pi*1.23,lo,len(values)),strict=True):
                xy = np.array([u,v])+.70*r*np.array([cos(angle),sin(angle)])
                parts['dial ink'] += instrument(dial_digits(value,xy,.006,.015))
        angle = pi*np.array([1.,1.25,.48,1.,1.18,1.23,.0,-.05])[i]
        tip = np.array([cos(angle),sin(angle)])
        side = np.array([-tip[1],tip[0]])*.002
        uv = np.array([[u,v]-r*.18*tip+side,[u,v]-r*.18*tip-side,[u,v]+r*.81*tip])
        parts['release red'] += instrument([np.column_stack((uv,np.full(3,.016)))])
    lcd = project(photos.cluster_plane,PHOTO_MARKS['cluster']['lcdPx'])
    parts['LCD'] = gauge_plate(plate(.048,.022,.001,.013,.016),lcd)
    parts['dial face'] += instrument(dial_digits(163649,lcd,.006,.017))
    reset = project(photos.cluster_plane,PHOTO_MARKS['cluster']['resetPx'])
    parts['dial ink'] += gauge_plate(plate(.015,.014,.002,.014,.025),reset)
    part('Driver instrument cluster',parts)

    # The bus-shaped lamp monitor is behind the upper left of Earl's wheel.
    u,v = control('lampMonitor')
    monitor = defaultdict(list)
    monitor['dial face'] = insert(plate(.13,.106,.011,0,.005),u,v)
    monitor['monitor ochre'] = insert(plate(.050,.079,.012,0,.0015),u,v,.005)
    for sign in (-1,1):
        for h in (-.025,-.006,.022,.039):
            monitor['dial face'] += insert([circular(.004,.008,8)],u+sign*.019,v+h)
    # Spare plates and black rocker groups flank the steering column.
    for du,dv in [(-.095,-.042),(-.066,-.042),(.075,.034),(.212,.019),(.212,-.044)]:
        monitor['rocker'] += insert(rocker(u+du,v+dv),0,0)
    part('Driver warning monitor and dash switches',monitor)

    # Allison keypad on the upper dash. Earl's small red neutral display appears
    # above six buttons. The brake is a separate pull knob on the lower strip.
    selector_u,display_v = control('selectorDisplay',.008)
    selector = defaultdict(list)
    selector['dial face'] = insert(plate(.105,.164,.010,0,.008),selector_u,display_v-.049)
    selector['LCD dark'] = insert(plate(.055,.024,.002,0,.002),selector_u,display_v,.008)
    display = block(-.007,-.005,-.006,.006,0,.001)+block(.005,.007,-.006,.006,0,.001)
    display.append([[-.005,.006,.001],[-.003,.006,.001],[.005,-.006,.001],[.003,-.006,.001]])
    selector['release red'] = insert(display,selector_u,display_v,.011)
    for u in (-.018,.018):
        for v in (.021,-.010,-.041):
            selector['rocker'] += insert(plate(.032,.025,.004,.007,.011),selector_u+u,display_v-.056+v)
    part('Driver transmission selector',selector)

    # Back-project each visible control to its own relief above the dash face.
    brake_u,brake_v = control('parkFace',.0475)
    key_u,key_v = control('keyCylinder',.012)
    radio_u,radio_v = control('radio',.009)
    right_vent,vent_v = control('rightDiffuser',.010)
    valve = defaultdict(list)
    valve['brushed metal'] = insert(knob(.027,.005),brake_u,brake_v,.002)
    valve['molded black'] = insert(knob(.019,.029),brake_u,brake_v,.007)
    valve['molded black'] += insert(plate(.048,.041,.009,0.,.012),brake_u,brake_v,.034)
    valve['brake ivory'] = insert(plate(.038,.031,.006,0.,.0015),brake_u,brake_v,.046)
    part('Driver parking brake valve',valve)
    controls = defaultdict(list)
    controls['brushed metal'] = insert(knob(.017,.008),key_u,key_v,.003)
    controls['dial face'] = insert([circular(.008,.012,12)],key_u,key_v)
    key = plate(.013,.024,.004,0,.006)
    controls['brushed metal'] += insert(key,key_u,key_v-.010,.012)
    controls['seat piping'] = insert(plate(.015,.031,.005,.016,.020),key_u+.002,key_v-.034)
    controls['dial face'] += insert(plate(.169,.050,.004,.002,.009),radio_u,radio_v)
    controls['LCD dark'] = insert(plate(.101,.016,.003,.009,.011),radio_u,radio_v+.006)
    controls['dash trim'] += insert(knob(.012,.009),radio_u-.064,radio_v,.010)
    controls['dash trim'] += insert(knob(.010,.009),radio_u+.068,radio_v,.010)
    for u in (-.889,right_vent):
        controls['dial face'] += insert(plate(.109,.052,.009,.002,.010),u,vent_v)
        for v in (-.014,-.005,.004,.013):
            controls['rocker'] += insert(block(-.046,.046,v,v+.003,.010,.013),u,vent_v)
    part('Driver ignition radio and diffusers',controls)


def side_console(part, photos, landmarks):
    # Upper sill is horizontal. The two switch rows face the driver's left hand.
    along = np.array([-1.,0.,0.])
    slope = np.array([0.,.86,np.sqrt(1-.86**2)])
    side = PHOTO_MARKS['side']
    front_switch = .332
    red_u,red_v = photos.side(side['upperFrontFirstPx'][side['redUpperIndex']])
    center = landmarks['red_rocker_center_m'] - along*(front_switch+red_u) - slope*red_v - np.cross(along,slope)*.008
    wall = center[2]+.132
    def place(faces):
        return in_frame(faces,center,along,slope)
    housing = pad(center[0]-.012,wall-.081,[(.006,.025,1.032,.167,.030),
                  (.375,.011,1.120,.197,.030),(.415,0,1.146,.205,.031)])
    cap = pad(center[0]-.012,wall-.050,[(.608,0,1.155,.145,.032),(.625,0,1.157,.146,.031),
                              (.642,0,1.141,.132,.032)])
    parts = defaultdict(list)
    parts['molded black'] = housing+place(plate(1.148,.237,.022,-.032,0.))
    parts['dash molding'] = cap
    # Photo coordinates remain editable independently of the switch solids.
    for row in ('upper','lower'):
        for i,(u,v) in enumerate(photos.side(side[row+'FrontFirstPx'])):
            u += front_switch
            key = 'switch amber' if row=='upper' and i==side['redUpperIndex'] else 'rocker'
            parts[key] += place(rocker(u,v))
            parts['switch lens'] += place(block(u-.006,u+.006,v+.004,v+.012,.011,.012))
    u,v = photos.side(side['pilotPx'])
    parts['release red'] += place(block(front_switch+u-.010,front_switch+u+.010,v-.014,v+.014,0.,.007))
    for u,v in photos.side(side['aftRotariesPx']):
        u += front_switch
        parts['dial face'] += place([np.asarray(f)+[u,v,.002] for f in knob(.019,.011)])
        parts['dash trim'] += place(block(u-.002,u+.002,v+.006,v+.015,.012,.014))
    # The defroster is on the horizontal sill above this face.
    # Project longitudinal station on the sill; the vent is above the switches.
    _,camera = cameras()
    vent_y,vent_z = .645,wall-.050
    ends = []
    for pixel in side['ventEndsPx']:
        ray = camera.ray(pixel)
        ends.append((camera.center + ray*(vent_y-camera.center[1])/ray[1])[0])
    vent_x = np.mean(ends)
    vent_length = abs(ends[1]-ends[0])
    parts['dial face'] += pad(vent_x,vent_z,[(.640,0,vent_length,.042,.016),(.645,0,vent_length-.008,.038,.015)])
    for x in np.linspace(vent_x-vent_length*.42,vent_x+vent_length*.42,9):
        parts['rocker'] += block(x-.0025,x+.0025,.645,.649,vent_z-.015,vent_z+.015)
    part('Driver side switch console',parts)


def overhead(part, wall):
    # Photo 14 centers the wide pupil mirror under the destination panel. It is
    # tipped down toward the aisle. The defroster fans are visible in photo 02.
    across = np.array([0.,0.,-1.])
    up = np.array([.17,np.sqrt(1-.17**2),0.])
    origin = [.201,1.464,-.086]
    bracket = []
    for z in (-.30,.14):
        bracket += tube([(.075,1.548,z),(.108,1.543,z),(.194,1.482,z)],.0065)
    part('Driver interior rearview mirror',{'molded black':bracket+
         in_frame(plate(.69,.129,.023,-.018,.002),origin,across,up),
         'interior mirror glass':in_frame(plate(.668,.109,.016,.002,.004),origin,across,up)})
    for label,z,x,h in [('window',wall-.149,.71,1.449),('windshield',-.636,.186,1.499)]:
        pivot = np.array([x,h,z])
        # Mesh grille and three broad blades. Use narrow ribbons on the guard to
        # preserve the skeleton at inspection zoom without texture dependencies.
        up = np.array([.28,np.sqrt(1-.28**2),0.])
        guard, blades = [], []
        for r in (.033,.058,.082):
            outer,inner = circular(r,.024),circular(r-.0024,.024)
            guard.extend(bridge(inner,outer))
        for i in range(8):
            angle=i*tau/8
            axis=np.array([cos(angle),sin(angle)])
            side=np.array([-axis[1],axis[0]])*.0014
            uv=np.array([.012*axis+side,.082*axis+side,.082*axis-side,.012*axis-side])
            guard.append(np.column_stack((uv,np.full(4,.0245))))
        for i in range(3):
            angle = i*tau/3
            rot = np.array([[cos(angle),sin(angle)],[-sin(angle),cos(angle)]])
            uv = np.array([[.008,0],[.041,-.024],[.073,-.013],[.066,.012],[.021,.015]])@rot
            blades.append(np.column_stack((uv,np.full(len(uv),.012))))
        housing = solid([circular(.071,-.022,24),circular(.083,0.,24)])
        # Open front; the dark shallow face is behind the blades.
        housing += knob(.013,.029)
        base = ([x,h+.085,wall+.072] if label=='window' else [.057,h+.106,z])
        mount = tube([base,tuple(pivot+[-.038,.102,0.]),tuple(pivot+[-.035,.022,0.])],.008)
        part('Driver '+label+' defroster fan',{'molded black':mount+
             in_frame(housing,pivot,across,up),'dash trim':in_frame(guard,pivot,across,up),
             'rocker':in_frame(blades,pivot,across,up)})


def cockpit(add, nose, floor, wall, windshield_x):
    # Local y=0 is the modeled cabin floor, x=0 the surveyed bumper datum.
    landmarks = cockpit_landmarks()
    welt = landmarks['seat_forward_aisle_welt_m']
    seat_x,z = welt[0]+.253,welt[2]+.246
    black, metal, vinyl = 'molded black', 'brushed metal', 'driver upholstery'
    def part(name, groups):
        add(name, groups, [nose, floor, 0.])

    def seat_part(label, groups):
        raised = {}
        for key,faces in groups.items():
            result = []
            for f in faces:
                a = np.asarray(f,dtype=float).copy()
                a[:,1] += (welt[1]-.406)*np.clip((a[:,1]-.065)/(.316-.065),0.,1.)
                result.append(a)
            raised[key] = result
        part(label,raised)

    frame = block(seat_x-.21,seat_x+.22,0,.026,z-.19,z+.19)
    for side in (-.14, .14):
        frame += block(seat_x-.23,seat_x+.24,.026,.065,z+side-.018,z+side+.018)
    seat_part('Driver seat tracks', {black: frame})
    # The flared folds make the suspension boot readable from the stepwell.
    folds = [(.063,0,.33,.31,.026)]
    for i in range(5):
        y = .077+i*.044
        folds.extend([(y,0,.36,.34,.032),(y+.010,0,.36,.34,.032),
                      (y+.031,0,.31,.29,.024)])
    folds.append((.323,0,.39,.36,.028))
    seat_part('Driver seat pedestal', {black: pad(seat_x,z,folds)})
    seam = (.405,-.012,.506,.495,.076)
    skirt = pad(seat_x,z,[(.318,0,.42,.43,.066),(.347,-.008,.50,.49,.076),
                         (.391,-.012,.52,.50,.079),seam])
    cloth = pad(seat_x,z,[seam,(.435,-.014,.49,.48,.075),(.45,-.016,.42,.41,.073)])
    seat_part('Driver seat cushion', {black:skirt,vinyl:cloth})
    # Raised piping follows the upholstery break around the seat pan.
    perimeter = rounded([-.253,.247,-.246,.246],.074)
    piping = [[seat_x+x,.406,z-u] for x,u in perimeter]
    seat_part('Driver cushion welt', {'seat piping':tube(piping+piping[:1],.0034)})
    back = pad(seat_x,z,[(.388,.188,.100,.422,.042),(.455,.196,.128,.482,.049),
                          (.62,.215,.145,.483,.056),(.77,.238,.115,.442,.049),
                          (.98,.268,.104,.415,.044),(1.044,.275,.090,.356,.039),
                          (1.063,.278,.064,.304,.030)])
    buckle = tube([(seat_x+.14,.31,z-.188),(seat_x+.115,.438,z-.258)], .012)
    buckle += block(seat_x+.081,seat_x+.143,.429,.481,z-.275,z-.247)
    seat_part('Driver high back and belt buckle', {vinyl:back, black:buckle,
         'release red':block(seat_x+.09,seat_x+.134,.477,.485,z-.272,z-.249)})

    photos = CockpitPhotos()
    dashboard(part,photos,landmarks,windshield_x)
    side_console(part,photos,landmarks)
    overhead(part,wall)
    across = np.array([0.,0.,-1.])
    wheel = landmarks['wheel_center_m']
    tilt = landmarks['wheel_inclination_rad']
    up = np.array([-cos(tilt),sin(tilt),0.])
    outer_radius = landmarks['wheel_outer_radius_m']
    normal = np.cross(across,up)
    column = tube([wheel-.34*normal,wheel-.038*normal],.039)
    rim = []
    a = np.arange(48)*tau/48
    for b in np.arange(10)*tau/10:
        radius = outer_radius-.016+.016*cos(b)
        rim.append(np.column_stack((radius*np.cos(a),radius*np.sin(a),np.full(48,.016*sin(b)))))
    rubber = [p for k,r in enumerate(rim) for p in bridge(r,rim[(k+1)%len(rim)])]
    # Photo 03 shows two dished metal spokes, each pierced by a long opening.
    # Trace the outer edge and the hole separately so a close view sees through.
    _,station = cameras()
    spokes = []
    for outline in PHOTO_MARKS['wheelSpokesPx']:
        loops = []
        for pixels in (outline['rim'],outline['cutout']):
            loop = []
            for pixel in pixels:
                ray = station.ray(pixel)
                delta = station.center-wheel
                point = delta-ray*(delta@normal)/(ray@normal)
                uv = np.array([point@across,point@up])
                distance = np.linalg.norm(uv)
                # Correct the photo's small reprojection offset on the two lugs.
                if pixels is outline['rim'] and distance>outer_radius*.72:
                    uv *= (outer_radius-.013)/distance
                dish = np.interp(np.linalg.norm(uv),[.060,outer_radius],[-.037,-.006])
                loop.append([*uv,dish])
            loops.append(np.array(loop))
        outer,inner = loops
        back = np.array([0.,0.,-.007])
        spokes += bridge(outer,inner)+bridge(inner,inner+back)+bridge(outer+back,outer)+bridge(inner+back,outer+back)
    horn = solid([circular(.059,-.060),circular(.067,-.043),circular(.065,-.016),
                  circular(.055,-.003),circular(.044,.002)])
    part('Driver steering wheel and column', {black: column+in_frame(rubber+horn,wheel,across,up),
         'spoke metal':in_frame(spokes,wheel,across,up),
         metal:in_frame(solid([circular(.021,.003),circular(.017,.006)]),wheel,across,up)})
    # Multi-function stalk on the window side and tilt shroud behind the hub.
    shroud = in_frame(solid([circular(.053,-.207,16),circular(.067,-.115,16),
                             circular(.058,-.070,16)]),wheel,across,up)
    stalk = wheel+np.array([[-.119,-.091,.025],[-.147,-.076,.122],[-.167,-.047,.165]])
    shroud += tube(stalk,.008) + tube([stalk[-1],stalk[-1]+[-.014,.018,.032]],.012)
    part('Driver steering column shroud and stalk',{black:shroud})
    # Treadle positions in 03, intersected with estimated pad elevations. The
    # suspended service pedal is left of the long floor-hinged accelerator.
    _,station = cameras()
    pedals, ribs = [], []
    for spec in PHOTO_MARKS['pedals']:
        y = spec['heightEstimateM']
        ray = station.ray(spec['centerPx'])
        pos = station.center + ray*(y-station.center[1])/ray[1]
        width,length = spec['sizeEstimateM']
        pad_up = np.array([-.78,np.sqrt(1-.78**2),0.])
        pedals += in_frame(plate(width,length,.008,-.010,.002),pos,across,pad_up)
        if spec['type']=='service':
            pedals += tube([pos+[-.085,.13,0.],pos+[-.066,.06,0.],pos],.009)
        else:
            pedals += tube([pos+[.052,-y+.004,0.],pos],.009)
        for u in np.linspace(-width*.34,width*.34,5):
            ribs += in_frame(block(u-.0014,u+.0014,-length*.39,length*.39,.002,.004),pos,across,pad_up)
    part('Driver pedals',{black:pedals,'rocker':ribs})
    return (wheel+[nose+.018,floor-.127,-.095]).tolist()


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


def vinyl_primitive(model, points, triangles, material):
    # Average triangle normals by corner angle, so long faces and the fan
    # triangulation of a padded crown do not introduce diagonal highlights.
    positions, ids = np.unique(np.round(points, 8), axis=0, return_inverse=True)
    indices = ids[np.asarray(triangles)]
    xyz = positions[indices]
    normals = np.cross(xyz[:,1]-xyz[:,0], xyz[:,2]-xyz[:,0])
    lengths = np.linalg.norm(normals, axis=1)
    keep = lengths > 1e-12
    normals = normals[keep]/lengths[keep,None]
    indices, xyz = indices[keep], xyz[keep]
    smooth = np.zeros_like(positions)
    for i in range(3):
        a, b = xyz[:,(i+1)%3]-xyz[:,i], xyz[:,(i+2)%3]-xyz[:,i]
        angle = np.arctan2(np.linalg.norm(np.cross(a,b), axis=1), (a*b).sum(axis=1))
        np.add.at(smooth, indices[:,i], normals*angle[:,None])
    smooth /= np.maximum(np.linalg.norm(smooth, axis=1, keepdims=True), 1e-12)
    return {'attributes': {'POSITION': model.accessor(positions.tolist(),3),
                           'NORMAL': model.accessor(smooth.tolist(),3)},
            'indices': model.accessor(indices.ravel().tolist(),1,True), 'material': material}


def bus_seat(width):
    # A single recovered school-bus seat. The tall back leans away from the
    # rolled cushion nose. The top corners narrow into the rounded shoulders.
    cushion = pad(.013, 0, [
        (.357, 0, .325, width-.035, .048), (.370, 0, .361, width-.006, .052),
        (.405, 0, .369, width, .060), (.435, .003, .358, width-.012, .062),
        (.452, .011, .320, width-.047, .068)])
    back = pad(.165, 0, [
        (.375, 0, .062, width-.048, .028), (.444, .006, .096, width, .041),
        (.555, .024, .106, width-.004, .048), (.888, .066, .107, width-.030, .048),
        (.967, .076, .101, width-.057, .044), (1.003, .077, .094, width-.092, .041),
        (1.023, .077, .073, width-.151, .034), (1.029, .076, .043, width-.192, .019)])
    return cushion, back


def seat_legs(z):
    frame = tube([(-.113, .007, z), (-.113, .323, z), (-.100, .352, z),
                  (.132, .352, z), (.148, .326, z), (.148, .007, z)], .013)
    frame += tube([(-.113, .217, z), (-.071, .349, z)], .011)
    for x in (-.113, .148):
        frame += block(x-.026, x+.026, 0., .009, z-.021, z+.021)
    return frame


def lounge_frame(half_span):
    frame = []
    for x in (-.113, .148):
        frame += tube([(x, .360, -half_span), (x, .360, half_span)], .014)
    return frame + seat_legs(-half_span) + seat_legs(half_span)


def cabin_side_surfaces(model):
    triangles = []
    for node, world in world_meshes(model):
        extras = node.get('extras', {})
        lining = extras.get('cabin_lining')
        if not (lining or extras.get('window_role') == 'split_fixed' or
                node['name'] == 'DJ lounge / charcoal liner below passenger windows'):
            continue
        for primitive, faces in surfaces(model, node, world):
            material = model.doc['materials'][primitive['material']]['name']
            if not lining or material == 'Workshop_bus_Cabin_wall':
                triangles.extend(faces)
    return np.asarray(triangles)


def wall_fitted_seat(pads, origin, sign, walls):
    """Extend only each pad's wall end. Fit the pan below the sill and the back past it."""
    fitted = []
    for pad_faces in pads:
        points = np.vstack(pad_faces)
        lo, hi = points.min(0) + origin, points.max(0) + origin
        nearby = walls[(sign*walls[:,:,2]).min(1) > 0]
        nearby = nearby[((nearby[:,:,:2].min(1) <= hi[:2]) &
                         (nearby[:,:,:2].max(1) >= lo[:2])).all(1)]
        edges = []
        for face in nearby:
            for axis, bound, direction in ((0, lo[0], 1), (0, hi[0], -1), (1, lo[1], 1), (1, hi[1], -1)):
                face = clip_band(face, axis, bound, direction)
                if not len(face):
                    break
            if len(face):
                edges.append((sign*face[:,2]).min())
        extension = min(edges) - sign*origin[2] - (sign*points[:,2]).max()
        for face in pad_faces:
            face = np.array(face, copy=True)
            face[sign*face[:,2] > 0, 2] += sign*extension
            fitted.append(face)
    return fitted


def wheelhouse_trim(tub, axle, floor):
    # Apply the photographed finish directly over the inboard liner. Only the
    # three perimeter flanges lie on the floor; the wheel cavity stays open below.
    arc = tub.section - [axle, floor]
    sign = np.sign(tub.wall_z)
    inner = tub.inner_z - sign*.002
    arc[:, 1] += .003
    def strip(z):
        return np.column_stack((arc, np.full(len(arc), z)))
    outer_ring, inner_ring = strip(tub.wall_z), strip(inner)
    shell = [[a,b,c,d] for a,b,c,d in zip(inner_ring[:-1],inner_ring[1:],outer_ring[1:],outer_ring[:-1])]
    cap = [*inner_ring, [arc[-1,0], 0., inner], [arc[0,0], 0., inner]]
    if sign == 1:
        shell = [face[::-1] for face in shell]
    else:
        cap.reverse()
    z0,z1 = sorted((inner-sign*.028, inner))
    x0,x1 = arc[[0,-1],0]
    flange = block(x0-.028, x1+.028, 0., .006, z0,z1)
    for a,b in [(x0-.028,x0), (x1,x1+.028)]:
        flange += block(a,b,0.,.006,*sorted((inner,tub.wall_z)))
    return {'wheelhouse enamel':shell, 'molded black':[cap]+flange, 'dash trim':tube(inner_ring,.004)}


def longitudinal_section(faces, height):
    """Longitudinal extent of the upholstery where it crosses the hip-height plane."""
    hits = []
    for face in faces:
        a = np.asarray(face)
        b = np.roll(a, -1, axis=0)
        use = (a[:,1] <= height) != (b[:,1] <= height)
        a, b = a[use], b[use]
        hits.extend(a[:,0]+(height-a[:,1])*(b[:,0]-a[:,0])/(b[:,1]-a[:,1]))
    return min(hits), max(hits)


def passenger_cabin(add, fit, tubs, side_surfaces, floor, wall, front_axle, rear_axle, entry_end, exit_start, bench_start):
    width = fit['seatWidthM']
    pads = bus_seat(width)
    seat = pads[0] + pads[1]
    spacing = fit['seating']
    hip_height = spacing['referenceHeightIn']*INCH
    seat_face = longitudinal_section(seat, hip_height)[0]
    partition_x = entry_end + fit['partitionBehindEntranceJambM']
    gap = fit['loungeCushionGapM']
    lounge_end = exit_start - fit['loungeEndBeforeCurbExitM']
    lounge_mid = lounge_end - width - gap/2
    wall -= .012
    for side, sign in [('Driver', 1), ('Curb', -1)]:
        z = sign*(wall-width/2)
        for name, axle in [('Front', front_axle), ('Rear', rear_axle)]:
            trim = wheelhouse_trim(tubs[side, name], axle, floor)
            add(side+' '+name.lower()+' wheelhouse', trim, [axle, floor, 0.])

        # Freestanding padded barriers ahead of row one, with a clear central
        # passage. The driver's top sits higher in the forward-facing photos.
        height = 1.10 if sign == 1 else 1.05
        barrier = pad(0., 0., [
            (.188, 0, .047, width-.052, .021), (.220, 0, .070, width, .031),
            (.435, -.004, .077, width-.009, .035), (.670, -.009, .086, width-.017, .039),
            (.816, -.012, .091, width-.023, .041),
            (height-.140, -.014, .092, width-.027, .042),
            (height-.060, -.016, .091, width-.052, .040),
            (height-.020, -.017, .075, width-.103, .033),
            (height, -.018, .043, width-.172, .019)])
        # At the cockpit the barrier follows the reclined driver's back. Its
        # lower outboard corner ends inboard of the switch console.
        if sign == 1:
            barrier = [np.array(face) for face in barrier]
            for face in barrier:
                face[:,0] += np.interp(face[:,1], [.18,.45,.65,.82,1.10], [0.,.063,.094,.130,.161])
                limit = wall - z - np.interp(face[:,1], [.18,.68,.80], [.114,.114,0.])
                face[:,2] = np.minimum(face[:,2], limit)
        feet = []
        for zz in (-width*.39, width*.39):
            feet += tube([(0., .003, zz), (0., .219, zz)], .015)
            feet += block(-.029, .029, 0., .009, zz-.023, zz+.023)
        add(side+' front partition', {'passenger vinyl': barrier, 'molded black': feet}, [partition_x, floor, z])

        barrier_face = longitudinal_section(barrier, hip_height)[1]
        first_x = partition_x + barrier_face + spacing['barrierToBackrestIn']*INCH - seat_face
        pitch = spacing['pitchIn'][side]*INCH
        aisle_legs = seat_legs(-sign*(width/2-.048))
        for row in (1, 3):
            origin = [first_x + (row-1)*pitch, floor, z]
            upholstery = wall_fitted_seat(pads, origin, sign, side_surfaces)
            add(f'{side} row {row} seat', {'passenger vinyl': upholstery, 'molded black': aisle_legs}, origin)

        def turn(faces):
            # Local +X points toward the backrest. After rotation it points
            # toward the side wall, preserving face winding on both sides.
            return in_frame(faces, [0., 0., 0.], [0., 0., sign], [0., 1., 0.])
        lounge_z = sign*(wall-.30)
        for label, direction in [('forward', -1), ('aft', 1)]:
            station = lounge_mid + direction*(width+gap)/2
            add(side+' lounge '+label+' seat', {'passenger vinyl': turn(seat)}, [station, floor, lounge_z])
        add(side+' lounge frame', {'molded black': turn(lounge_frame(width+gap/2-.024))},
            [lounge_mid, floor, lounge_z])

    # The photographed ribbed runner stops at the rear bench and lies between
    # the rows. Keep the finish behind the entrance and above the donor slab.
    runner = fit['runnerWidthM']/2
    walk = block(partition_x, bench_start, .001, .004, -runner, runner)
    ribs = []
    for z in np.arange(-runner+.005, runner, .012):
        ribs += block(partition_x, bench_start, .004, .0055, z, z+.003)
    sides = []
    for side, sign in [('Driver', 1), ('Curb', -1)]:
        last_x = partition_x
        for end in ('Front', 'Rear'):
            tub = tubs[side, end]
            x0,x1 = tub.section[[0,-1], 0]
            for a,b,edge in [(last_x,x0,wall), (x0,x1,abs(tub.inner_z))]:
                z0,z1 = sorted((sign*runner, sign*edge))
                sides.append([[a,.001,z1], [b,.001,z1], [b,.001,z0], [a,.001,z0]])
            last_x = x1
        z0,z1 = sorted((sign*runner, sign*wall))
        sides.append([[last_x,.001,z1],[bench_start,.001,z1],[bench_start,.001,z0],[last_x,.001,z0]])
    add('Passenger aisle and floor finish', {'floor covering': sides, 'sill rubber': walk, 'dash trim': ribs},
        [0., floor, 0.])
    return {'front_rows_target_m': [partition_x+.43, floor+.48, .63],
            'front_wheelhouse_target_m': [front_axle, floor+.15, tubs['Driver','Front'].inner_z],
            'lounge_target_m': [lounge_mid+.10, floor+.52, 0.], 'passenger_fit': fit['source']}


def install_cabin_furniture(model, passenger_fit=None, tubs=None):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    donor_nodes = {doc['nodes'][i]['name']:doc['nodes'][i] for i in donor['children']}
    def extent(name, axis, end):
        n = donor_nodes['Bus__'+name]
        p = doc['meshes'][n['mesh']]['primitives']
        op = min if end=='min' else max
        return op(doc['accessors'][part['attributes']['POSITION']][end][axis] for part in p) + n.get('translation',[0,0,0])[axis]
    palette = {
        'driver upholstery':([.252,.243,.225],.94,0.), 'bench vinyl':([.123,.149,.192],.53,0.),
        'seat piping':([.225,.219,.206],.88,0.), 'bench piping':([.086,.106,.14],.61,0.),
        'molded black':([.030,.033,.036],.77,.03), 'dash trim':([.09,.098,.105],.62,.28),
        'brushed metal':([.41,.42,.41],.46,.65), 'dial face':([.010,.014,.016],.62,.02),
        'dial bezel':([.17,.18,.18],.48,.52), 'dial ink':([.81,.80,.74],.81,0.),
        'LCD':([.226,.263,.178],.68,0.), 'release red':([.46,.020,.012],.66,.04),
        'spoke metal':([.205,.226,.252],.36,.61), 'dash molding':([.126,.144,.159],.66,.10), 'brake ivory':([.78,.744,.605],.70,.02),
        'switch lens':([.26,.32,.37],.55,.13), 'monitor ochre':([.55,.36,.049],.68,0.),
        'switch amber':([.46,.089,.040],.72,.02), 'LCD dark':([.019,.034,.043],.46,.12),
        'interior mirror glass':([.26,.32,.36],.32,.24), 'rocker':([.067,.075,.084],.70,.04), 'engine enclosure':([.27,.27,.25],.76,.12),
        'sill rubber':([.090,.092,.086],.89,.04)}
    if passenger_fit:
        palette.update({'wheelhouse enamel': ([.53,.54,.49],.55,.13),
                        'floor covering': ([.31,.30,.26],.87,0.),
                        'passenger vinyl': ([.105,.120,.146],.51,0.)})
    mats = {key:add_material(model,'Workshop_bus_Cabin_'+key.replace(' ','_'),[*rgb,1.],rough,metal)
            for key,(rgb,rough,metal) in palette.items()}
    fabric = PHOTO_MARKS['seatCloth']
    image = len(doc['images'])
    doc['images'].append({'name':fabric['file'],'mimeType':'image/png',
                          'bufferView':model.data((REFERENCE/fabric['file']).read_bytes())})
    texture = len(doc['textures'])
    doc['textures'].append({'source':image})
    doc['materials'][mats['driver upholstery']]['pbrMetallicRoughness']['baseColorTexture'] = {'index':texture}
    def add(label, groups, offset):
        name = 'Bus__'+label
        primitives = []
        for key,faces in groups.items():
            points, triangles = [], []
            for face in faces:
                start = len(points)
                points.extend(face)
                triangles.extend((start,start+j,start+j+1) for j in range(1,len(face)-1))
            make_primitive = vinyl_primitive if key == 'passenger vinyl' else flat_primitive
            prim = make_primitive(model,points,triangles,mats[key])
            if key=='driver upholstery':
                xyz = read_accessor(model,prim['attributes']['POSITION'])
                uv = xyz[:,[2,1]].copy()
                uv[:,1] += xyz[:,0]  # weave follows the curved front, crown and back
                prim['attributes']['TEXCOORD_0'] = model.accessor((uv/fabric['repeatM']).tolist(),2)
            primitives.append(prim)
        mesh = len(doc['meshes'])
        doc['meshes'].append({'name':name,'primitives':primitives})
        donor['children'].append(len(doc['nodes']))
        node = {'name':name,'mesh':mesh,'translation':offset,
                'extras':{'road_retained':True,'cabin_furniture':True}}
        doc['nodes'].append(node)
        donor_nodes[name] = node
    floor = extent('Underside',1,'max')
    half = reading('INT-002') * INCH/2
    nose, front_axle, rear_axle, _ = donor_datums(doc)
    windshield_x = max(extent(n.removeprefix('Bus__'),0,'max') for n in donor_nodes
                       if n.startswith('Bus__Windshield') and 'wiper' not in n) - nose
    front = cockpit(add, nose, floor, half, windshield_x)
    rear = rear_cabin(add, extent('Rear emergency window jamb',0,'min')-.008,
                      extent('Rear emergency window jamb',1,'min'), floor, half)
    cabin = doc['scenes'][doc.get('scene',0)]['extras']['cabin_furniture'] = {
        'driver_target_m':front, 'rear_target_m':rear,
        'registration':'reference/donor-bus/2007-thomas-hdx/cockpit',
        'source':'Morton 4108380 photos 02–04, 09, 10, 13, 14; Earl field reading INT-002.',
        'fit':'Sparse two-view driver landmarks and rectified instrument layouts; scale tied to modeled glazing and entrance. Rear furniture is a visual fit.'}
    if passenger_fit:
        cabin.update(passenger_cabin(add, passenger_fit, tubs, cabin_side_surfaces(model), floor, half, front_axle, rear_axle,
                     extent('Entrance fixed jamb and stops',0,'max'), extent('Curb emergency exit jamb',0,'min'),
                     extent('Rear engine compartment cover',0,'min')))
