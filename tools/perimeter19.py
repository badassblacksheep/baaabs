"""Rev 19 perimeter walls and high cabin X braces, in bumper-relative inches."""
import numpy as np

from dj_booth import block
from earl_undercarriage import extrusion
from seam_truss import member_transform


def cross_braces(start, stop, low, high, axis, plane, section):
    """One continuous diagonal and two coped halves in the same vertical plane."""
    width, thickness = section['faceWidth'], section['plateThickness']
    slope = (high-low)/(stop-start)
    half = width*np.hypot(1, slope)/2
    middle, height = (start+stop)/2, (low+high)/2
    offset = half/slope

    def strap(outline):
        across = 2-axis
        base = np.zeros((len(outline), 3))
        base[:, [axis, 1]] = outline
        base[:, across] = plane-thickness/2
        return extrusion(base, np.eye(3)[across]*thickness)

    rising = strap([(start,low-half),(stop,high-half),(stop,high+half),(start,low+half)])
    falling = strap([(start,high-half),(middle-offset,height),(middle,height+half),(start,high+half)])
    falling += strap([(middle,height-half),(stop,low-half),(stop,low+half),(middle+offset,height)])
    return rising, falling


def install_walls(cfg, limits, solid, ends, tube, deck, radius, cy, chord, cap_y, cabin, stations,
                  first_top, last_top, pink, lime):
    cw, cd = chord['widthIn'], chord['depthIn']
    leg = tube['outside']
    top = deck[0,1]
    post_radius = tube['centerRadius']
    section = cfg['crossBrace']

    def box(name, xa, xb, ya, yb, za, zb, color, role, **meta):
        solid(name, block(xa,xb,ya,yb,za,zb), color, role, revision=19, **meta)

    def cross(label, axis, plane, start, stop, low, high, **meta):
        for hand, faces in zip(('rising','falling'), cross_braces(start,stop,low,high,axis,plane,section)):
            solid(f'{label} {hand} diagonal',faces,pink,'pink X brace',revision=19,**meta)

    half = cw/2
    for end,x in ends.items():
        xa,xb = x-half,x+half
        box(end+' upper transverse chord',xa,xb,top,top+cw,-radius+half,radius-half,
            lime,'upper end chord',end=end)
        inner = post_radius-leg/2
        outer = post_radius+leg/2
        # The lower transverse is interrupted by the two existing full-height HSS posts.
        for label,za,zb in [('passenger',-radius-half,-outer),('center',-inner,inner),('driver',outer,radius+half)]:
            box(f'{end} {label} lower transverse chord',xa,xb,cy-cd/2,cy+cd/2,za,zb,
                pink,'lower end chord',end=end)
        cross(end+' wall',2,x,-inner,inner,cy,cap_y-section['faceWidth'],end=end)
        for side,sign in [('driver',1),('passenger',-1)]:
            z = sign*radius
            box(f'{end} {side} end stile',xa,xb,cy+cd/2,cap_y,z-half,z+half,
                lime,'end stile',end=end,side=side)
            if end=='rear':
                # Continue each upper side girder over its rear seat to the end wall.
                box('rear '+side+' girder tip',deck[1,0],xb,top,deck[1,1],z-half,z+half,
                    pink,'upper girder extension',end=end,side=side)
            upper = first_top if end=='front' else last_top
            matrix = member_transform([x,cy,z],[upper,top,z],cw)
            faces = [np.asarray(face)@matrix[:3,:3].T+matrix[:3,3]
                     for face in block(-.5,.5,-.5,.5,-.5,.5)]
            solid(f'{end} {side} terminal web',faces,lime,'terminal side web',revision=19,end=end,side=side)

    # Fit between the ends of the outboard column flanges, above the donor roof.
    roof = limits('Bus__Rolled roof')
    low = max(cy, roof[1,1]+cfg['cabinBraceRoofClearanceIn']+section['faceWidth'])
    high = top-cabin['depth']-section['faceWidth']
    x0,x1 = stations
    rail_centers = {side: limits('Bus__Front chassis section '+side)[:,2].mean()
                    for side in ('driver','passenger')}
    for side,sign in [('driver',1),('passenger',-1)]:
        rail_z = rail_centers[side]
        flange = rail_z + sign*(cabin['depth']-cabin['flange'])/2
        cross(side+' cabin bay',0,flange,x0+cabin['flangeWidth']/2,x1-cabin['flangeWidth']/2,
              low,high,side=side)
    # The cross-bus braces land on the two aisle-facing flange surfaces.
    inner_left = rail_centers['passenger'] + cabin['depth']/2
    inner_right = rail_centers['driver'] - cabin['depth']/2
    for station,x in zip(('forward','aft'), stations, strict=True):
        cross(station+' cabin bay',2,x,inner_left,inner_right,low,high,station=station)
