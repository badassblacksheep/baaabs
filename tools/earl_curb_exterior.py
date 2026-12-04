"""Passenger side relief from Earl's two auction quarter views and the survey stations."""
import numpy as np

from dj_booth import read_accessor
from earl_exterior import DESIGN, Skin, homography, badge



def side_registration(skin,nodes):
    leaf=nodes['Bus__Curb emergency exit']
    forward,aft,low,high=leaf['extras']['opening_m']
    points=[[-forward,high],[-aft,high],[-forward,low],[-aft,low]]
    for end in ('Rear','Front'):
        wheel=nodes[f'Bus__{end} tire -1']
        points.append([-wheel['translation'][0],wheel['translation'][1]])
    r = homography(DESIGN['curb']['ties08'],points)
    sash = nodes['Bus__Curb window 01 fixed sash']['extras']['window_opening_m']
    f,a,lo,hi = sash
    f_view = [[-f,hi],[-a,hi],[-f,lo],[-a,lo],*points[-2:]]
    return r,homography(DESIGN['curb']['ties01'],f_view)


def clip_band(poly, axis, bound, direction):
    vals=direction*(poly[:,axis]-bound)
    if np.all(vals>=-1e-8):return poly
    if np.max(vals)<=0:return np.empty((0,3))
    out=[]
    for i,d in enumerate(vals):
        j=(i+1)%len(vals)
        if d>=0:out.append(poly[i])
        if d*vals[j]<0:out.append(poly[i]+(poly[j]-poly[i])*(d/(d-vals[j])))
    return np.array(out)


def rub_rails(skin,nodes,m,vent_front):
    """Clip the roll-formed channels to each *visible* sheet, including the wheel arches."""
    doc=skin.model.doc
    exit_bounds=nodes['Bus__Curb emergency exit']['extras']['opening_m']
    body=[n for k,n in nodes.items() if k.startswith('Bus__Curb lower skin') and 'mesh' in n]
    start=nodes['Bus__Curb window 01 fixed sash']['extras']['window_opening_m'][0]
    end=4.43
    door_start,door_end=exit_bounds[:2]
    sections=[(1.812,.108,[(start,door_start-.012),(door_end+.012,end)]),
              (1.36,.098,[(start,door_start-.012),(door_end+.012,vent_front-.02)]),
              (1.085,.092,[(start,door_start-.012),(door_end+.012,vent_front-.02)]),
              (.448,.096,[(start,vent_front-.02)])]
    # Split at the two crown beads, web and turned edges of each rail.
    profile=[(-.5,.002),(-.43,.014),(-.27,.023),(-.13,.014),(.13,.014),(.27,.023),(.43,.014),(.5,.002)]
    for node in body:
        for prim in doc['meshes'][node['mesh']]['primitives']:
            xyz=read_accessor(skin.model,prim['attributes']['POSITION'])+node['translation']
            triangles=xyz[read_accessor(skin.model,prim['indices']).reshape(-1,3)]
            for center,height,runs in sections:
                for left,right in runs:
                    for (h0,d0),(h1,d1) in zip(profile,profile[1:]):
                        y0,y1=center+h0*height,center+h1*height
                        low=triangles.min(axis=1);high=triangles.max(axis=1)
                        relevant=(low[:,0]<right)&(high[:,0]>left)&(low[:,1]<y1)&(high[:,1]>y0)
                        for tri in triangles[relevant]:
                            p=tri
                            for axis,bound,sign in [(0,left,1),(0,right,-1),(1,y0,1),(1,y1,-1)]:
                                p=clip_band(p,axis,bound,sign)
                                if len(p)<3:break
                            if len(p)<3:continue
                            p=p.copy()
                            p[:,2]-=d0+(p[:,1]-y0)*(d1-d0)/(y1-y0)
                            skin.parts[m['charcoal']].append(np.array([[p[0],p[j],p[j+1]] for j in range(1,len(p)-1)]))
    skin.finish('formed rub rails')


def grille(skin,c,w,h,m):
    skin.plate(c,w,h,.009,m['charcoal'],.008)
    skin.plate(c,w-.012,h-.012,.012,m['enamel'],.006,.009)
    # Real mesh lands over the dark opening; two banks split at the horizontal stiffener.
    pitch=.040
    for center,hh in ((c+[0,h*.116],h*.65),(c-[0,h*.353],h*.19)):
        ww=w-.062
        skin.plate(center,ww,hh,.015,m['rubber'],.002,.012)
        for slope in (-.48,.48):
            for intercept in np.arange(-hh/2-ww*abs(slope)/2,hh/2+ww*abs(slope)/2,pitch*.52):
                a,b=sorted([(-hh/2-intercept)/slope,(hh/2-intercept)/slope])
                a,b=max(a,-ww/2),min(b,ww/2)
                if b-a<.003:continue
                coords=np.array([[a,intercept+slope*a],[b,intercept+slope*b]])
                rise=np.array([0,.0025])
                skin.polygon(m['alloy'],center+np.array([coords[0]-rise,coords[1]-rise,coords[1]+rise,coords[0]+rise]),.018)
    for pos in (-.32,.32):
        skin.plate(c+[pos*w,-h*.215],.082,.027,.025,m['charcoal'],.004,.012)
    skin.finish('engine ventilation screen and catches')


def curb_detail(skin,nodes,m):
    rear,front=side_registration(skin,nodes)
    # The grille runs between the rear quarter return and the last window post.
    a,b=rear([264,512]),rear([415,666])
    b[1]=max(b[1],skin.bounds[0][1]+.012)
    center=(a+b)/2
    w,h=abs(b-a)
    grille(skin,center,w,h,m)
    rub_rails(skin,nodes,m,-center[0]-w/2)
    for end in ('Front','Rear'):
        tire=nodes['Bus__'+end+' tire -1']
        xc = tire['translation'][0]
        outline={}
        for key,node in nodes.items():
            if not key.startswith('Bus__Curb lower skin') or 'mesh' not in node:continue
            for part in skin.model.doc['meshes'][node.get('extras',{}).get('aperture_source_mesh',node['mesh'])]['primitives']:
                points=read_accessor(skin.model,part['attributes']['POSITION'])+node['translation']
                for x,y,_ in points[abs(points[:,0]-xc)<.64]:
                    xx=round(float(x),5)
                    outline[xx]=min(outline.get(xx,float('inf')),y)
        arch=np.array(sorted(outline.items()))
        arch=arch[arch[:,1]>.40]
        if len(arch)>2:
            for a,b in zip(arch,arch[1:]):
                if b[0]-a[0]>.22:continue
                local=np.array([[-a[0],a[1]],[-b[0],b[1]],[-b[0],b[1]+.031],[-a[0],a[1]+.031]])
                skin.polygon(m['rubber'],local,.007)
            skin.finish(end.lower()+' wheel arch lip')
    for name,project,pos,width in [('aft',rear,[302,475],.26),('forward',front,[474,471],.27)]:
        c=project(pos)
        skin.text('3-1',c,width,.147,.006,m['ink'])
        skin.finish(name+' fleet number')
    badge(skin,front([515,472]),.213,m,.003)
    c=rear([864,490])
    c[1]=front([474,471])[1]
    skin.text('OOL DISTRICT NO.',c,2.02,.120,.004,m['ink'])
    skin.finish('body markings')
    roof=Skin(skin.model,[nodes['Bus__Rolled roof']],'Curb')
    driver_marker=nodes['Bus__Driver clearance marker']
    p=skin.model.doc['meshes'][driver_marker['mesh']]['primitives'][0]
    xyz=read_accessor(skin.model,p['attributes']['POSITION'])+driver_marker['translation']
    nose=np.mean(xyz,axis=0)
    for x,h,w,col in [(nose[0],nose[1],.139,'amber'),(-.45,2.84,.11,'amber'),(4.27,2.84,.15,'red')]:
        c=np.array([-x,h])
        roof.plate(c,w,.047,.008,m['charcoal'],.010)
        roof.plate(c,w*.82,.034,.020,m[col],.009,.007)
    roof.finish('roof clearance markers')
    for name in ('aft','forward'):
        leaf=nodes['Bus__Curb luggage hatch '+name]
        x0,x1,y0,y1=leaf['extras']['opening_m']
        for x in (x0+.008,x1-.008):
            skin.plate([-x,(y0+y1)/2],.008,y1-y0-.020,.002,m['charcoal'],.001)
        skin.plate([-(x0+x1)/2,y1-.008],x1-x0-.020,.008,.002,m['charcoal'],.001)
        c=np.array([-(x0+x1)/2,y0+.075])
        skin.plate(c,.094,.065,.009,m['enamel'],.009)
        skin.plate(c,.062,.038,.012,m['charcoal'],.006,.009)
        skin.plate(c+[0,-.004],.049,.014,.017,m['alloy'],.003,.012)
        skin.finish(name+' luggage latch',leaf)
    leaf=nodes['Bus__Curb emergency exit']
    x0,x1,y0,y1=leaf['extras']['opening_m']
    for x in (x0+.008,x1-.008):
        skin.plate([-x,(y0+y1)/2],.012,y1-y0-.018,.003,m['rubber'],.002)
    for y in (y0+.009,y1-.009):
        skin.plate([-(x0+x1)/2,y],x1-x0-.016,.012,.003,m['rubber'],.002)
    c=np.array([-x0-.085,1.72])
    skin.plate(c,.027,.119,.012,m['charcoal'],.009)
    skin.plate(c+[0,-.042],.073,.029,.018,m['charcoal'],.009,.009)
    skin.finish('emergency exit release',leaf)
    for c,r,color in [(rear([427,587]),.039,'red'),(front([506,626]),.038,'amber'),
                      (front([426,486]),.034,'amber')]:
        skin.disc(c,r,[(1,0,None),(1,.009,m['alloy']),(.83,.013,m[color]),(0,.021,m[color])])
    skin.finish('side reflectors')
