"""Rev 18 corner HSS, wide-flange cabin portals and local rail seats. Dimensions in inches."""
import numpy as np

from dj_booth import block
from earl_cabin_furniture import bridge
from earl_undercarriage import extrusion
from field10 import INCH


def corner_tube(x,z,base,top,section):
    half,wall,radius = section['outside']/2,section['nominalWall'],section['outsideCornerRadius']
    def rim(inset,y):
        points = []
        # Counterclockwise as seen from above (+Y); the inner radius is concentric.
        for sx,sz,start in ((1,-1,0),(-1,-1,90),(-1,1,180),(1,1,270)):
            for t in np.deg2rad(np.linspace(start,start+90,7)):
                points.append([x+sx*(half-radius)+(radius-inset)*np.cos(t),y,
                               z+sz*(half-radius)-(radius-inset)*np.sin(t)])
        return np.asarray(points)
    a,b = rim(0,base),rim(0,top)
    c,d = rim(wall,base),rim(wall,top)
    return bridge(a,b)+bridge(d,c)+bridge(b,d)+bridge(c,a)


def install_cabin_stations(cabin, limits, solid, upper_nodes, nose, top, colors):
    pink,lime,teal = colors
    W,D,t,w = (cabin[k] for k in ('flangeWidth','depth','flange','web'))
    # Cross section in local flange-width/depth coordinates. Rolled fillets are omitted.
    f,h = W/2,D/2
    profile = [(-f,-h),(f,-h),(f,-h+t),(w/2,-h+t),(w/2,h-t),(f,h-t),
               (f,h),(-f,h),(-f,h-t),(-w/2,h-t),(-w/2,-h+t),(-f,-h+t)]
    forward = (upper_nodes[cabin['forwardUpperNode']]-nose)/INCH
    joist = limits(f"Transverse floor joist {cabin['aftJoist']} | fixed")
    aft = joist[:,0].mean()
    edge = max(abs(limits('Continuous side bearer | fixed')[:,2]))
    sx,sz,plate = cabin['shoeLength']/2,cabin['shoeWidth']/2,cabin['plate']
    for station,x in [('forward',forward),('aft',aft)]:
        def member(name,faces,mat,role,**meta):
            solid(f'{station} cabin {name}',faces,mat,role,revision=18,station=station,**meta)
        head = [[x+u,top-D/2+v,-edge] for u,v in profile]
        member('header',extrusion(head,[0,0,2*edge]),lime,'cabin header')
        for side,sgn in [('driver',1),('passenger',-1)]:
            rail = limits('Bus__Front chassis section '+side)
            if not rail[0,0]<x-sx<x+sx<rail[1,0]:
                raise ValueError('Cabin shoe must land on the parallel rail section')
            z = rail[:,2].mean()
            y = rail[1,1]
            # Only the rail takes bearing. Step the foot clear of the adjacent
            # luggage-bay ceiling, which wraps the rail at the aft station.
            landing = y+cabin['bearingRiser']
            shoe = block(x-sx,x+sx,y,landing,rail[0,2],rail[1,2])
            shoe += block(x-sx,x+sx,landing,landing+plate,z-sz,z+sz)
            member(side+' rail saddle',shoe,teal,'cabin shoe',side=side)
            section = [[x+u,landing+plate,z+v] for u,v in profile]
            member(side+' column',extrusion(section,[0,top-D-landing-plate,0]),pink,'cabin post',side=side)
            if station=='aft':
                # The floor joist sits above the side-girder soffit. Bridge that gap
                # locally over each column without modifying the joist or floor.
                pack = block(joist[0,0],joist[1,0],top,joist[0,1],z-D/2,z+D/2)
                member(side+' joist seat',pack,teal,'cabin joist seat',side=side)
    return [float(forward),float(aft)]
