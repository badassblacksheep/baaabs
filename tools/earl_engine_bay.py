"""Visible low side of Earl's rear powertrain. Hidden faces close the display mesh."""
from math import cos, pi, sin

import numpy as np

from dj_booth import add_material, block
from earl_cabin_furniture import solid
from earl_engine_stereo import EngineStereo
from earl_entry_door import tube
from field10_assembly import flat_primitive


def cast_ring(x, low, high, left, right, bevel):
    # In the YZ plane (+X normal). Angled shoulders soften the cast return.
    return np.array([[x,y,z] for y,z in [
        (low,left+bevel),(low,right-bevel),(low+bevel,right),
        (high-bevel,right),(high,right-bevel),(high,left+bevel),
        (high-bevel,left),(low+bevel,left)]][::-1])


def profile_strip(a, b, half_width, height):
    """Triangular cast rib along the underside between two sections."""
    step = np.array([0,0,half_width])
    rise = np.array([0,height,0])
    return solid([np.array([p-step,p-rise,p+step]) for p in (a,b)])


def engine_castings(add, p):
    bottom = np.median([p[k][1] for k in ('blockFootFront','blockFootRear','blockLip')])
    x0 = min(p['blockTip'][0],p['blockFootFront'][0])
    x1 = p['upperCastLip'][0]
    curb = p['blockTip'][2]-.031
    # The driver-side return disappears off the left edge of both photos.
    driver = -curb+.074
    width = driver-curb
    # The casting has a deep forward bowl and a rising, ribbed aft section.
    sections = [(0,.036,.025),(.04,0,0),(.34,0,0),(.47,.034,.011),
                (.66,.10,.022),(.94,.15,.033),(1,.16,.042)]
    xs = np.array([x0+u*(x1-x0) for u,_,_ in sections])
    ys = np.array([bottom+dy for _,dy,_ in sections])
    rings = [cast_ring(x,y,bottom+.365,curb+t,driver-t,.037)
             for x,y,(_,_,t) in zip(xs,ys,sections)]
    add('Stepped lower casting','cast',solid(rings))
    # The un-ribbed lobe beside the grid makes a distinct rounded step in
    # both silhouettes. The hidden return blends into the main casting.
    cheek = [cast_ring(x0+dx,bottom+dy,bottom+.225,curb-dz,curb+.075,r)
             for dx,dy,dz,r in [(0,.041,.007,.021),(.038,.006,.034,.029),
                                  (.255,.012,.034,.028),(.325,.079,.013,.024)]]
    add('Casting side pocket','cast',solid(cheek))
    # Raised ribs follow the change of depth rather than cutting through the bowl.
    ribs = []
    for u in (.26,.43,.60,.77):
        z = curb+u*width
        for a,b,ya,yb in zip(xs,xs[1:],ys,ys[1:]):
            ribs.extend(profile_strip(np.array([a,ya,z]),np.array([b,yb,z]),.009,.013))
    for x in np.linspace(x0+.065,x1-.047,9):
        y = np.interp(x,xs,ys)
        for a,b in ((curb+.04,curb+.43*width),(curb+.43*width,driver-.045)):
            rings = [np.array([[x-.008,y,z],[x,y-.012,z],[x+.008,y,z]]) for z in (a,b)]
            ribs.extend(solid(rings))
    add('Lower casting ribs','rib',ribs)
    lip = bottom+.33
    add('Casting flange','rib',block(x0-.012,x1+.014,lip,lip+.022,curb-.012,driver+.012))
    # The forward casting is visible between the engine and the rear axle.
    center_z = (p['castForwardL'][2]+p['castForwardR'][2])/2
    front = p['castFwdFoot'][0]
    low = np.median([p[k][1] for k in ('castForwardL','castForwardR','castFwdFoot')])
    span = (p['castForwardL'][2]-p['castForwardR'][2])/2
    profiles = [(front,.10,.11),(front+.11,.034,.16),(front+.26,0,span),
                (front+.51,.031,span+.018),(x0+.024,.078,span-.017)]
    def case_loop(x,dy,w):
        return cast_ring(x,low+dy,low+.32,center_z-w,center_z+w,min(.057,.38*w))
    add('Forward ribbed housing','cast',solid([case_loop(*s) for s in profiles]))
    belts = []
    for x in np.linspace(front+.17,x0-.045,7):
        dy,w = [np.interp(x,[s[0] for s in profiles],[s[j] for s in profiles]) for j in (1,2)]
        belts.extend(solid([case_loop(x+dx,dy-.009,w+.009) for dx in (-.009,.009)]))
    add('Forward housing ribs','rib',belts)


def cooling_pack(add, stereo):
    p = stereo.points
    # The folded lower lip and its visible grid occupy different levels.
    bottom = np.median([p['coolerRibTip'][1],p['coolerCrown'][1],p['coolerCorner'][1]])
    outline = stereo.at_plane([[644,398],[680,402],[927,195],[777,208]],1,bottom)
    a,b,c,d = outline
    def sample(u,v):
        return (1-u)*((1-v)*a+v*b)+u*((1-v)*d+v*c)
    def layer(u0,u1,v0,v1,lo,hi):
        base = np.array([sample(u0,v0),sample(u1,v0),sample(u1,v1),sample(u0,v1)])
        return solid([base+[0,lo,0],base+[0,hi,0]])
    add('Curb cooler core','core',layer(0,1,0,1,.009,.266))
    # Raised fins and contact bars leave the dark interstitial slots visible.
    fins = []
    for u in np.linspace(.018,.982,38):
        fins.extend(layer(u-.0045,u+.0045,0,1,0,.045))
    for v in np.linspace(.08,.92,4):
        fins.extend(layer(.012,.988,v-.014,v+.014,-.005,.011))
    add('Cooler exposed fin rows','fin',fins)
    tanks = layer(-.068,.015,-.035,1.05,-.01,.34)+layer(.985,1.11,-.035,1.05,-.01,.34)
    add('Cooler header tanks','tank',tanks)
    # The photographed outboard sheet projects below and beyond the fin pack.
    low = p['coolerCoverBottom'][1]
    skirt = np.array([sample(-.10,1.05),sample(.98,1.05),sample(1.09,1.05),
                      sample(1.09,1.05),sample(-.10,1.05)])
    skirt[:,1] = [low,low+.083,bottom+.038,bottom+.318,bottom+.318]
    add('Cooler folded outer shroud','shroud',solid([skirt,skirt+[0,0,-.019]]))
    # Inboard fan disc lies in the longitudinal / vertical plane. Only the
    # lower arc and blade tips are exposed in the photo. The hub is inferred.
    cx = (a[0]+d[0])/2
    z = (a[2]+d[2])/2+.08
    radius = min(.29,(d[0]-a[0])*.38)
    cy = bottom+.19
    outer = []
    for r in (radius,radius+.018):
        outer.append(np.array([[cx+r*cos(t),cy+r*sin(t),z] for t in np.linspace(0,2*pi,49)[:-1]]))
    shroud = []
    for i in range(48):
        j = (i+1)%48
        face = np.array([outer[0][i],outer[0][j],outer[1][j],outer[1][i]])
        shroud.extend(solid([face,face+[0,0,-.044]]))
    # The folded surround behind the ring closes the corners of the pack.
    # Clip a rectangular perimeter radially around the circular air opening.
    for i in range(len(outer[1])):
        j = (i+1)%len(outer[1])
        corners = []
        for k in (i,j):
            direction = outer[1][k]-[cx,cy,z]
            stretch = min((d[0]-a[0])*.52/max(abs(direction[0]),1e-8),
                          (radius+.071)/max(abs(direction[1]),1e-8))
            corners.append([cx+direction[0]*stretch,cy+direction[1]*stretch,z-.055])
        face = np.array([outer[1][i]-[0,0,.044],outer[1][j]-[0,0,.044],corners[1],corners[0]])
        shroud.extend(solid([face,face-[0,0,.005]]))
    add('Fan ring and surround','shroud',shroud)
    blades = []
    for t in np.linspace(0,2*pi,8)[:-1]:
        face = np.array([[cx+r*cos(t+s),cy+r*sin(t+s),z+.006+pitch]
                         for r,s,pitch in [(radius*.14,0,0),(radius*.93,-.22,.005),
                                           (radius*.98,.04,.018),(radius*.45,.24,.018),(radius*.14,.27,.007)]])
        blades.extend(solid([face,face+[0,0,.004]]))
    blades.extend(tube([[cx,cy,z-.018],[cx,cy,z+.032]],radius*.18))
    add('Recessed cooler fan','fan',blades)


def pipework(add, stereo):
    p = stereo.points
    z = np.median([p[k][2] for k in ('pipeFirstBand','pipeSecondBand','pipeThirdBand')])
    x = np.median([p[k][0] for k in ('pipeTag','pipeElbow','pipeSocket')])
    start = stereo.at_plane([[281,48],[278,110],[277,163],[288,211],[300,243],[316,282]],2,z)
    cross = stereo.at_plane([[356,350],[366,353],[390,354],[455,357],[557,361],[623,365]],0,x)
    approach = np.array([x+.067,cross[0,1]+.007,z])
    turn = [approach]
    for a in np.linspace(0,pi/2,7)[1:]:
        turn.append(approach+[-.067*sin(a),-.007*sin(a),-.067*(1-cos(a))])
    path = np.vstack((start,turn,cross[2:]))
    add('Bent cooler crossover','pipe',tube(path,.025))
    # Visible returns behind the top steel lip and into the cooler header.
    back = np.array([p['upperCastEdge'][0],start[0,1]+.013,z])
    aft_end = tube([start[0],start[0]+[.013,.012,0],back],.031)
    aft_end.extend(tube([back-[.007,0,0],back+[.008,0,0]],.045))
    port = path[-1].copy()
    curb = p['loopCooler'][2]-.035
    aft_end.extend(tube([port,port+[0,0,curb-port[2]]],.034))
    add('Crossover ports','tank',aft_end)
    edge = p['upperCastLip']
    add('Aft lower return','shroud',block(back[0],back[0]+.043,edge[1],edge[1]+.102,z-.064,.32))
    sleeves,clamps = [],[]
    for a,b,r in [(4,5,.033),(5,6,.032),(-2,-1,.034)]:
        begin,end = path[a],path[b]
        travel = end-begin
        sleeves.extend(tube([begin+.02*travel,end],r))
        for t in (.09,.9):
            direction = travel/np.linalg.norm(travel)
            pos = begin+t*travel
            clamps.extend(tube([pos-.004*direction,pos+.004*direction],r+.0025))
    add('Crossover sleeves','rubber',sleeves)
    add('Crossover clamps','fin',clamps)
    # Ray casting on interpolated depth keeps both routing and sag from the
    # photographed silhouettes. The intervening hose depth is approximate.
    paths = [
        ([(209,442),(265,446),(315,458),(378,476),(430,481),(466,475),(508,457),
          (542,429),(571,388),(592,349),(614,333),(643,331)],
         [p['loopStart'][0],p['loop2'][0],p['loopCooler'][0]],.013),
        ([(213,439),(266,440),(329,452),(391,461),(433,459),(472,449),(506,433),
          (532,410),(555,381),(568,346),(583,292),(616,248),(650,209),(676,195),
          (716,186),(767,186)], [p['loopStart'][0],p['hoseBase'][0],p['hoseClamp'][0]],.011)]
    for label,(pixels,depths,r) in zip(('Lower hose loop','Cooler return line'),paths):
        depths = np.interp(np.linspace(0,1,len(pixels)),[0,.5,1],depths)
        points = [stereo.at_plane([xy],0,depth)[0] for xy,depth in zip(pixels,depths)]
        add(label,'rubber',tube(points,r))
    # The underside of the longitudinal steel strap is visible above the elbow.
    level = np.mean([p['strapBolt1'][1],p['strapBolt2'][1]])
    strap = stereo.at_plane([[331,80],[424,87],[428,314],[402,313],[378,305]],1,level)
    add('Lower mount strap','shroud',solid([strap,strap+[0,.026,0]]))
    bolts = []
    for key in ('strapBolt1','strapBolt2'):
        point = p[key].copy()
        point[1] = level
        bolts.extend(tube([point-[0,.008,0],point],.011))
    add('Mount strap fasteners','rib',bolts)


def install_engine_bay(model):
    doc = model.doc
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    stereo = EngineStereo(doc)
    finishes = {
        'cast':([.24,.215,.184],.87,.30), 'rib':([.31,.28,.24],.79,.36),
        'core':([.051,.053,.048],.85,.36), 'fin':([.34,.325,.278],.70,.52),
        'pipe':([.32,.265,.195],.71,.41), 'rubber':([.058,.052,.044],.92,.01),
        'tank':([.20,.192,.166],.80,.29), 'shroud':([.138,.128,.111],.80,.31),
        'fan':([.29,.267,.168],.83,.06)}
    materials = {k:add_material(model,'Workshop_bus_Engine_'+k,[*rgb,1.],r,m)
                 for k,(rgb,r,m) in finishes.items()}

    def add(label, finish, faces):
        name = 'Bus__Engine bay '+label
        pts,tri = [],[]
        for face in faces:
            start = len(pts)
            pts.extend(face)
            tri.extend((start,start+j,start+j+1) for j in range(1,len(face)-1))
        mesh = len(doc['meshes'])
        doc['meshes'].append({'name':name,'primitives':[flat_primitive(model,pts,tri,materials[finish])]})
        donor['children'].append(len(doc['nodes']))
        doc['nodes'].append({'name':name,'mesh':mesh,'extras':{'road_retained':True,'underbody_role':'engine_bay'}})

    engine_castings(add,stereo.points)
    cooling_pack(add,stereo)
    pipework(add,stereo)
    center = np.mean([stereo.points[k] for k in ('blockFootFront','castForwardR','hoseClamp','pipeSocket')],axis=0)
    return {'target_m':center.tolist(),'source':'survey-results/earl-engine-stereo.json',
            'fit':'Two-view reconstruction. Wheel-track scale, installed height and occluded returns are approximate.',
            **stereo.check}

