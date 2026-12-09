"""Rev 17 boxed chassis connections. Origin at Earl's front bumper, inches."""
import numpy as np

from dj_booth import block
from earl_undercarriage import extrusion


def boxed_knee(outline, z0, z1, wall):
    """Two cut side plates, edge strips between them, open at the toe (last edge)."""
    p = np.array(outline, dtype=float)
    edges = np.roll(p, -1, axis=0) - p
    normal = np.column_stack((-edges[:,1], edges[:,0])) / np.linalg.norm(edges,axis=1)[:,None]
    if np.sum(p[:,0]*np.roll(p[:,1],-1) - p[:,1]*np.roll(p[:,0],-1)) < 0:
        normal *= -1
    offsets = (normal*p).sum(axis=1) + wall
    offsets[-1] -= wall  # Open end. The top and bottom strips finish flush with the toe.
    inside = [np.linalg.solve(normal[[i-1,i]], offsets[[i-1,i]]) for i in range(len(p))]
    def plate(profile, start, stop):
        return extrusion([[x,y,start] for x,y in profile], [0,0,stop-start])
    faces = plate(p,z0,z0+wall) + plate(p,z1-wall,z1)
    for i in range(len(p)-1):
        faces += plate([p[i],p[i+1],inside[i+1],inside[i]], z0+wall,z1-wall)
    return faces


def install_returns(cfg, limits, solid, rect, ends, rear, channel_wall, lime, teal, tube_radius=None, rear_beam=False):
    p, b, k, pickup = (cfg[key] for key in ('frontPlate','frontBeam','returns','rearPickup'))
    rad, leg = rect['postOutsideRadiusIn'], rect['angleLegIn']
    center = rad-leg/2
    base = {}
    targets = {}
    for end in ('front','rear'):
        nose = end == 'front'
        bumper = limits('Bus__'+end.title()+' bumper')
        top = bumper[0,1]-k['bumperGap']
        low = top-b['depth']
        seat_y = top+k['seatThickness']
        base[end] = seat_y
        post_x = ends[end]+(1 if nose else -1)*leg/2
        a, bck = post_x-b['foreAft']/2, post_x+b['foreAft']/2
        if nose or rear_beam:
            # Open tube ends show both the hollow section and its actual wall.
            t = b['wall']
            section = [(a,low,bck,low+t),(a,top-t,bck,top),
                       (a,low+t,a+t,top-t),(bck-t,low+t,bck,top-t)]
            faces = []
            for x0,y0,x1,y1 in section:
                faces += block(x0,x1,y0,y1,-center-k['width']/2,center+k['width']/2)
            solid(end+' transverse beam',faces,lime,end+' crossmember',end=end,revision=17 if nose else 19)
        for side, sign in [('driver',1),('passenger',-1)]:
            def part(name,faces,material,role):
                solid(end+' '+side+' '+name,faces,material,role,side=side,end=end,revision=17)
            def plate(x0,x1,y0,y1,r0,r1):
                z0,z1 = sorted((sign*r0,sign*r1))
                return block(x0,x1,y0,y1,z0,z1)
            rail = limits('Bus__'+end.title()+' chassis section '+side)
            shoe_in, shoe_out = center-k['width']/2, center+k['width']/2
            if nose:
                web = max(sign*rail[:,2])
                r0 = web+p['thickness']
                y0,y1 = rail[:,1].mean()+np.array([-1,1])*p['height']/2
                x0,x1 = p['stationStart'],p['stationEnd']
                part('rail web plate',plate(x0,x1,y0,y1,web,r0),teal,'provisional bolt-on web plate')
                # The rise sits between the bumper cap and stairwell.
                outline = [(bck,low),(x1,low),(x1,y1),(5.75,y1),
                           (5.75,16),(4,top),(bck,top)]
                seat_front,seat_back = a,bck
            else:
                channel_front, channel_back = rear[:,0]
                bottom,high = rear[:,1]
                radius = max(abs(rear[:,2]))
                t = pickup['saddlePlate']
                # Each doubler starts at its rail overlap and follows the inboard face
                # of the original channel web to the end saddle.
                inner_web = channel_back-channel_wall
                start = min(sign*rail[:,2])+channel_wall
                part('channel web doubler',plate(inner_web-pickup['webDoubler'],inner_web,
                     bottom+channel_wall,high-channel_wall,start,radius),lime,'channel web doubler')
                # Wrap the upper flange, web and lower flange. The top lip can bear
                # on the existing channel when the post loads the underhung return.
                saddle = plate(channel_front,channel_back+t,high,high+t,shoe_in,radius)
                saddle += plate(channel_back,channel_back+t,bottom,high,shoe_in,radius)
                saddle += plate(channel_front,channel_back+t,bottom-t,bottom,shoe_in,radius)
                part('channel saddle',saddle,teal,'rear channel saddle')
                r0 = shoe_in
                rise_a,rise_b = channel_front+.12,channel_back-pickup['kneeSetbackFromWeb']
                toe = post_x+leg/2+.75
                if rear_beam:
                    joint_x = a
                elif tube_radius is not None:
                    # Keep the original outboard drop clear of the cooler. A short
                    # transverse box at its toe carries the foot to the new post line.
                    joint_x = post_x-leg/2-.5
                    rmin = tube_radius-k['width']/2
                    wall = k['wall']
                    box_toe = plate(joint_x,toe,low,low+wall,rmin,shoe_out)
                    box_toe += plate(joint_x,toe,top-wall,top,rmin,shoe_out)
                    box_toe += plate(joint_x,joint_x+wall,low+wall,top-wall,rmin,shoe_out)
                    box_toe += plate(toe-wall,toe,low+wall,top-wall,rmin,shoe_out)
                    part('transverse toe',box_toe,teal,'boxed toe')
                else:
                    joint_x = toe
                outline = [(joint_x,low),(rise_a,low),(rise_a,bottom-t),(rise_b,bottom-t),
                           (rise_b,16),(rise_b+1.25,top),(joint_x,top)]
                seat_front,seat_back = post_x-leg/2-.25,toe
            z0,z1 = sorted((sign*r0,sign*(r0+k['width'])))
            part('boxed return',boxed_knee(outline,z0,z1,k['wall']),teal,'boxed chassis return')
            foot_center = center if tube_radius is None else tube_radius
            part('angle foot' if tube_radius is None else 'tube foot',
                 plate(seat_front,seat_back,top,seat_y,foot_center-k['width']/2,foot_center+k['width']/2),
                 lime,'corner foot')
        targets[end] = [post_x, (low+rear[1,1])/2, 15 if nose else 24]
    return base,targets
