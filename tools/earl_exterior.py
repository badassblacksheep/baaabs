"""Reconstruct the visible fittings on Earl from marked elevations and oblique views."""
from collections import defaultdict
from functools import lru_cache
import json

import numpy as np

from dj_booth import add_material, read_accessor
from dj_panel_layout import triangulate, triangulate_surface
from earl_photos import CONFIG as PHOTOS, ROOT
from earl_warning_lamps import DESIGN as LAMPS, FrontFace, lamp_mesh, unit
from field10_assembly import flat_primitive

REFERENCE = ROOT/'reference/donor-bus/2007-thomas-hdx/exterior'
DESIGN = json.loads((REFERENCE/'registration.json').read_text())
GLYPHS = json.loads((REFERENCE/'lettering.json').read_text())


def homography(source, target):
    """Normalized DLT. Source and target may be in very different units."""
    def normalize(points):
        points = np.asarray(points)
        center = points.mean(axis=0)
        scale = np.sqrt(2)/np.linalg.norm(points-center, axis=1).mean()
        t = np.array([[scale,0,-scale*center[0]],[0,scale,-scale*center[1]],[0,0,1]])
        return (points-center)*scale, t
    a, ta = normalize(source)
    b, tb = normalize(target)
    rows = []
    for (x,y),(u,v) in zip(a,b,strict=True):
        rows.extend([[x,y,1,0,0,0,-u*x,-u*y,-u],[0,0,0,x,y,1,-v*x,-v*y,-v]])
    h = np.linalg.inv(tb) @ np.linalg.svd(rows)[2][-1].reshape(3,3) @ ta
    def project(pixel):
        p = h @ [*pixel,1.]
        return p[:2]/p[2]
    return project


class Skin:
    """Intersect elevation coordinates with the photographed triangulated sheet."""
    def __init__(self, model, nodes, name):
        self.model = model
        self.name = name
        self.basis = np.array({'Front': [[0,0,1],[0,1,0],[-1,0,0]],
                               'Rear': [[0,0,-1],[0,1,0],[1,0,0]],
                               'Curb': [[-1,0,0],[0,1,0],[0,0,-1]]}[name], float)
        triangles = []
        for n in nodes:
            source = n.get('extras',{}).get('aperture_source_mesh',n.get('mesh'))
            for part in model.doc['meshes'][source]['primitives']:
                xyz = read_accessor(model,part['attributes']['POSITION'])+n.get('translation',[0,0,0])
                faces=xyz[read_accessor(model,part['indices']).reshape(-1,3)]
                if n['name']=='Bus__Rolled roof' and name=='Curb':
                    faces=faces[faces[:,:,2].max(axis=1)<0]
                triangles.extend(faces)
        local = np.asarray(triangles) @ self.basis.T
        a,b,c = local[:,:,:2].transpose(1,0,2)
        matrices = np.stack((b-a,c-a),axis=2)
        valid = abs(np.linalg.det(matrices))>1e-10
        self.xyz = np.asarray(triangles)[valid]
        self.projected = local[valid,:,:2]
        self.a, self.inverse = a[valid],np.linalg.inv(matrices[valid])
        self.bounds = self.projected.min(axis=(0,1)), self.projected.max(axis=(0,1))
        self.parts = defaultdict(list)
        self.cowl_relief = 0.

    @lru_cache(maxsize=16384)
    def surface(self,s,y):
        bc = np.einsum('nij,nj->ni',self.inverse,[s,y]-self.a)
        w = np.column_stack((1-bc.sum(axis=1),bc))
        i = np.argmax(w.min(axis=1))
        point = w[i] @ self.xyz[i]
        # Earl's removable front cowling covers the rail ends. The surveyed
        # chassis baseline reaches the bumper at the bottom of this cowling.
        relief = self.cowl_relief*np.interp(abs(s),[0,.48,1.07],[1,1,0])
        relief *= np.interp(y,[.52,.64,1.32,1.42],[0,1,1,0])
        return point+relief*self.basis[2]

    def place(self, points):
        return np.array([self.surface(float(s),float(y)) + d*self.basis[2] for s,y,d in points])

    def fit(self,center):
        s,h = center
        ds, dh = .012, .012
        right = unit(self.surface(s+ds,h)-self.surface(s-ds,h))
        up = self.surface(s,h+dh)-self.surface(s,h-dh)
        outward = unit(np.cross(right,up))
        return self.surface(s,h),np.stack([right,np.cross(outward,right),outward])

    def back_distances(self,points,normal):
        # Use the same surface contact calculation as the front lamp pressing.
        return FrontFace.back_distances(self,points,normal)

    @property
    def points(self):
        return self.xyz

    def triangles(self, material, points, indices):
        self.parts[material].append(self.place(points)[indices])

    def plate(self, center, width, height, depth, material, radius=.005, base=0., pocket=None):
        """Folded edge and face follow the underlying sheet across its creases."""
        s,h = center
        r = min(radius,width*.46,height*.46)
        # A wide lid crosses several fascia creases. Sample its full area so a
        # chord from the corners cannot bury the lid or expose the frame behind it.
        half_w,half_h=width/2,height/2
        corners=np.sin(np.linspace(0,np.pi/2,5))*r
        rows=np.unique(np.r_[-half_h+r-corners,np.linspace(-half_h+r,half_h-r,
                          max(2,int(np.ceil(height/.055))+1)),half_h-r+corners])
        cols=np.linspace(-1,1,max(2,int(np.ceil(width/.060))+1))
        points=[]
        for y in rows:
            delta=max(0.,abs(y)-(half_h-r))
            span=half_w-r+np.sqrt(max(0.,r*r-delta*delta))
            points.extend([[s+x*span,h+y,depth] for x in cols])
        grid=np.arange(len(points)).reshape(len(rows),len(cols))
        a,b,c,d=grid[:-1,:-1],grid[:-1,1:],grid[1:,1:],grid[1:,:-1]
        cells=np.stack([a,b,c,a,c,d],axis=2)
        if pocket is not None:
            # Drop complete grid cells, retaining their boundary ring. Fill from
            # that ring to the mouth of the stamping and roll the rim into its bed.
            mouth, bed, drop = pocket
            uv = np.asarray(points)[:,:2]
            lo,hi = mouth.min(axis=0),mouth.max(axis=0)
            grid_x = uv[grid[len(rows)//2],0]
            grid_y = uv[grid[:,0],1]
            x0,x1 = np.searchsorted(grid_x,[lo[0],hi[0]]) - [1,0]
            y0,y1 = np.searchsorted(grid_y,[lo[1],hi[1]]) - [1,0]
            window = grid[y0:y1+1,x0:x1+1]
            perimeter = np.r_[window[0],window[1:,-1],window[-1,-2::-1],window[-2:0:-1,0]]
            keep = np.ones(cells.shape[:2],dtype=bool)
            keep[y0:y1,x0:x1] = False
            cells = cells[keep]
            def level(ring, elevation):
                return np.column_stack((ring, np.full(len(ring), elevation)))
            patch,indices = triangulate_surface(level(uv[perimeter],depth),[level(mouth,depth)])
            self.triangles(material,patch,indices)
            floor=level(bed,depth-drop)
            self.triangles(material,floor,triangulate(floor))
            i=np.arange(len(mouth));j=np.roll(i,-1);n=len(i)
            sides=np.vstack((np.column_stack((mouth,np.full(n,depth))),np.column_stack((bed,np.full(n,depth-drop)))))
            self.triangles(material,sides,np.vstack((np.stack((i,j,j+n),1),np.stack((i,j+n,i+n),1))))
        faces=cells.reshape(-1,3).tolist()
        rim=np.r_[grid[0],grid[1:,-1],grid[-1,-2::-1],grid[-2:0:-1,0]]
        first=len(points)
        points.extend([[*points[i][:2],base] for i in rim])
        for j,outer in enumerate(rim):
            k=(j+1)%len(rim)
            faces.extend([[first+j,first+k,rim[k]],[first+j,rim[k],outer]])
        self.triangles(material,points,faces)

    def disc(self, center, radius, rings):
        """Concentric profiled bezel, reflector and prismatic lens."""
        axis = np.linspace(0,2*np.pi,33)[:-1]
        circle = np.stack([np.cos(axis),np.sin(axis)],axis=1)
        for (r0,d0,_),(r1,d1,material) in zip(rings,rings[1:]):
            rims = [np.column_stack((center+circle*(radius*r),np.full(len(axis),d))) for r,d in ((r0,d0),(r1,d1))]
            i = np.arange(len(axis));j=(i+1)%len(axis);n=len(axis)
            self.triangles(material,np.vstack(rims), np.vstack([np.stack([i,j,j+n],1),np.stack([i,j+n,i+n],1)]))

    def polygon(self,material,uv,depth):
        uv = np.asarray(uv)
        self.triangles(material,np.column_stack((uv,np.full(len(uv),depth))),
                       [[0,i,i+1] for i in range(1,len(uv)-1)])

    def text(self, value, center, width, height, depth, material):
        triangles, pen = [], 0.
        for char in value:
            if char == ' ':
                pen += .27
                continue
            glyph = glyph_faces(char)
            triangles.extend(glyph + [pen,0])
            pen += np.ptp(glyph[:,:,0])+.095
        pts = np.array(triangles).reshape(-1,2)
        low,high = pts.min(0),pts.max(0)
        pts = (pts-(low+high)/2)/(high-low)*[width,height]+center
        self.triangles(material,np.column_stack((pts,np.full(len(pts),depth))),
                       np.arange(len(pts)).reshape(-1,3))

    def finish(self,label,parent=None):
        model = self.model
        nodes = model.doc['nodes']
        donor = next(n for n in nodes if n['name']=='DONOR_BUS')
        parent = donor if parent is None else parent
        origin = np.array(parent.get('translation',[0,0,0]))
        prims = []
        for mat, group in self.parts.items():
            tris = np.concatenate(group)-origin
            prims.append(flat_primitive(model,tris.reshape(-1,3),np.arange(tris.size//3).reshape(-1,3),mat))
        self.parts.clear()
        name = 'Bus__'+self.name+' '+label
        mesh = len(model.doc['meshes'])
        model.doc['meshes'].append({'name':name,'primitives':prims})
        parent.setdefault('children',[]).append(len(nodes))
        nodes.append({'name':name,'mesh':mesh,'extras':{'road_retained':True,'exterior_surface':self.name}})


@lru_cache(maxsize=None)
def glyph_faces(char):
    """Tessellate the printed outlines, including counters in letters and digits."""
    return contour_faces(GLYPHS[char])


def contour_faces(contours):
    """Fill closed outlines with the even-odd rule, preserving counters."""
    segments = [(a,b) for contour in contours for a,b in zip(contour,np.roll(contour,-1,axis=0))
                if a[1]!=b[1]]
    ys = sorted({p[1] for seg in segments for p in seg})
    out = []
    for low,high in zip(ys,ys[1:]):
        edges = sorted((tuple(a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1]) for y in (low,high))
                        for a,b in segments if min(a[1],b[1])<=low and high<=max(a[1],b[1])),key=sum)
        for left,right in zip(edges[::2],edges[1::2],strict=True):
            a,b,c,d = [(left[0],low),(right[0],low),(right[1],high),(left[1],high)]
            if right[0]>left[0]+1e-10:out.append([a,b,c])
            if right[1]>left[1]+1e-10:out.append([a,c,d])
    return np.asarray(out)


def palette(model):
    colors = {'enamel':([.82,.368,.022],.48,.08),'charcoal':([.019,.023,.026],.63,.12),
              'rubber':([.011,.014,.016],.85,.0),'alloy':([.39,.43,.44],.28,.62),
              'reflector':([.74,.77,.76],.23,.44),'glass':([.50,.59,.61],.21,.30),
              'amber':([.86,.185,.009],.27,.16),'red':([.49,.009,.016],.25,.12),
              'white':([.79,.79,.74],.72,0.),'ink':([.012,.014,.017],.75,.0),
              'rib':([.062,.067,.067],.55,.31),'amber rib':([.53,.092,.003],.39,.15),
              'red rib':([.31,.005,.008],.39,.15)}
    return {key:add_material(model,'Workshop_bus_Exterior_'+key.replace(' ','_'),[*rgb,1],rough,metal)
            for key,(rgb,rough,metal) in colors.items()}


def road_lamp(skin,c,r,kind,m):
    color = ('red' if kind in ('stop lamp','tail lamp','low reflector') else
             'amber' if kind in ('turn signal','turn arrow') else 'glass')
    chrome = kind in ('outer headlamp','inner road lamp','reverse lamp')
    trim = m['alloy'] if chrome else m['charcoal']
    skin.disc(c,r,[(1,0,None),(1,.013,m['rubber']),(.92,.020,trim),(.87,.021,m['rubber']),
                   (.83,.023,m[color]),(.70,.029,m[color]),(.65,.030,m.get(color+' rib',trim)),
                   (.50,.034,m[color]),(.44,.035,m[color]),(.23,.039,m[color]),(0,.040,m[color])])
    # Moulded optics. The flutes sit on the dome and pick up grazing light.
    for frac in (-.60,-.40,-.20,0,.20,.40,.60):
        half = r*np.sqrt(.71**2-frac**2)
        for k in range(6):
            y0,y1 = np.array([k,k+1])/3*half-half
            def ridge(y):
                return .024+.017*(1-(frac*frac+(y/r)**2))
            x=frac*r; w=.014*r
            p=[[c[0]+x-w,c[1]+y0,ridge(y0)],[c[0]+x+w,c[1]+y0,ridge(y0)+.0009],
               [c[0]+x+w,c[1]+y1,ridge(y1)+.0009],[c[0]+x-w,c[1]+y1,ridge(y1)]]
            skin.triangles(m.get(color+' rib',m['alloy']),p,[[0,1,2],[0,2,3]])
    if kind=='turn arrow':
        direction = np.sign(c[0])
        shape = np.array([[-.61,-.17],[.04,-.17],[.04,-.55],[.71,0],[.04,.55],[.04,.17],[-.61,.17]])
        # Rectangular shaft and triangular head are separately convex.
        skin.plate(c+[-.29*r*direction,0],.66*r,.32*r,.044,m['ink'],.001,.04)
        skin.polygon(m['ink'],c+shape[[2,3,4]]*[r*direction,r],.044)


def paired_lights(skin, rows, project, other_to_main, scale, m):
    for kind,left,l_oblique,right,r_oblique,pixel_radius in rows:
        l,r = [project(.85*np.array(a)+.15*other_to_main(b)) for a,b in ((left,l_oblique),(right,r_oblique))]
        height = .5*(l[1]+r[1])
        span = (r[0]-l[0])/2
        radius = pixel_radius*scale
        for sign,label in [(-1,'left'),(1,'right')]:
            road_lamp(skin,np.array([sign*span,height]),radius,kind,m)
            skin.finish(kind+' '+label)


def paint_caps(skin,m):
    # Clip flush black cap fields to the real roof silhouette and all existing apertures.
    tri = skin.xyz @ skin.basis.T
    width = max(skin.bounds[1][0],-skin.bounds[0][0])
    front = skin.name=='Front'
    # At the front the arch columns sweep in at the shoulder; use only the
    # crest envelope (the roof rim has seventeen distinct transverse stations).
    roof = next(n for n in skin.model.doc['nodes'] if n['name']=='Bus__Rolled roof')
    p = skin.model.doc['meshes'][roof['mesh']]['primitives'][0]
    xyz = read_accessor(skin.model,p['attributes']['POSITION'])+roof['translation']
    # Take the most outward point per roof cross-section at this end.
    norm = xyz @ skin.basis.T
    near = norm[norm[:,2]>np.max(norm[:,2])-.19]
    # Discard the next longitudinal station on the roof by retaining its outermost point per lateral station.
    lat = abs(near[:,0]).round(3)
    arch = np.array([(s,near[np.flatnonzero(lat==s)[np.argmax(near[lat==s,2])],1]) for s in np.unique(lat)])
    for xyz,local in zip(skin.xyz,tri):
        u,v = local[:,:2].T
        if max(v)<(2.52 if front else 2.60):continue
        margins = [np.interp(abs(u),arch[:,0],arch[:,1])-v-(.021 if front else .002),
                   v-(2.552 if front else 2.607),width-abs(u)-(.024 if front else .013)]
        fields = [np.ones(3)] if front else [u-.555,-u-.555]
        for field in fields:
            values=np.column_stack([xyz,*margins,field])
            for j in range(3,7):
                if len(values)<3:break
                d=values[:,j]
                if np.all(d>=0):continue
                inner=[]
                for i,a in enumerate(values):
                    b=values[(i+1)%len(values)];db=b[j]
                    if a[j]>=0:inner.append(a)
                    if a[j]*db<0:inner.append(a+(b-a)*a[j]/(a[j]-db))
                values=np.array(inner)
            if len(values)>=3:
                p=values[:,:3]+.0012*skin.basis[2]
                skin.parts[m['charcoal']].append(np.array([[p[0],p[i],p[i+1]] for i in range(1,len(p)-1)]))
    skin.finish('warning lamp field')


def badge(skin,c,w,m,base):
    skin.plate(c,w,.32*w,base+.003,m['alloy'],.004,base)
    skin.plate(c,w*.95,.19*w,base+.006,m['charcoal'],.002,base+.003)
    skin.text('THOMAS',c,w*.78,w*.13,base+.008,m['white'])


def markers(skin,c,step,w,h,color,m):
    for i in (-1,0,1):
        pos=c+[i*step,0]
        skin.plate(pos,w,h,.015,m['charcoal'],.005)
        skin.plate(pos,w*.83,h*.7,.027,m[color],.006,.014)
        for j in (-1,0,1):
            skin.plate(pos+[j*w*.22,0],w*.055,h*.52,.029,m[color+' rib'],.001,.026)
    skin.finish('identification light cluster')


def fit_rear(skin):
    cfg=DESIGN['rear']
    w = skin.bounds[1][0]
    roof_edge = skin.projected.reshape(-1,2)
    gutter = roof_edge[np.isclose(roof_edge[:,0],w),1].max()
    node = next(n for n in skin.model.doc['nodes'] if n['name']=='Bus__Rear bumper')
    p = skin.model.doc['meshes'][node['mesh']]['primitives'][0]
    lip = (read_accessor(skin.model,p['attributes']['POSITION'])+node['translation'])[:,1].max()
    rectify = homography(cfg['register09'],[[-w,gutter],[w,gutter],[w,lip],[-w,lip]])
    crown = rectify(cfg['crown09'])[1]
    def project(pixel):
        s,h=rectify(pixel)
        if h>gutter:
            h=gutter+(h-gutter)*(skin.bounds[1][1]-gutter)/(crown-gutter)
        return np.array([s,h])
    return project


def fit_pair(cfg,key):
    main,oblique = np.array(cfg[key]).transpose(1,0,2)
    return homography(oblique,main)


def front_detail(skin,m):
    front=FrontFace(skin.model)
    crop = PHOTOS['front']['cropXYWH'][:2]
    def project(pixel):
        x,y = np.array(pixel)+crop
        if y > 1100:
            # The yellow corner returns run beyond the old cropped UV silhouette.
            # Carry the frontal row scale to the side seam, independently of that crop.
            mid = PHOTOS['front']['frontCenterX']
            a,b = (front.sample([col,y])[[2,1]] for col in (mid,mid+160))
            return a+(b-a)*(x-mid)/160
        return front.sample([x,y])[[2,1]]
    cfg=DESIGN['front']
    translate=fit_pair(cfg,'tiesShopTo01')
    scale=(project([547,562])[0]-project([511,562])[0])/36
    paint_caps(skin,m)
    def rect(a,b,depth,color,rad=.005,under=0,pocket=None):
        p,q=project(a),project(b)
        skin.plate((p+q)/2,*abs(q-p),depth,m[color],rad,under,pocket)
    rect([194,42],[452,111],.012,'enamel',.021)
    rect([199,51],[448,100],.016,'charcoal',.010,.011)
    skin.finish('blank destination sign')
    markers(skin,project([322,26]),.176,.145,.051,'amber',m)
    rails=[n for n in skin.model.doc['nodes'] if n['name'].startswith('Bus__Front chassis section')]
    reach=min(read_accessor(skin.model,p['attributes']['POSITION'])[:,0].min()+n.get('translation',[0,0,0])[0]
              for n in rails for p in skin.model.doc['meshes'][n['mesh']]['primitives'])
    skin.cowl_relief=max(0.,skin.surface(0,.9)[0]-reach+.006)
    skin.surface.cache_clear()
    skin.plate([0,.950],2.19,.802,.0025,m['enamel'],.014)
    rect([34,398],[601,425],.014,'rubber',.012)
    skin.finish('windshield bottom cowl')
    # Three individual access leaves share the dark reveal at their edges.
    from earl_badges import BadgeFit, cast_badge
    fit = BadgeFit(skin, project)
    pocket = fit.pressing()
    lid_depth = .012
    for start,end in [(28,148),(149,498),(500,612)]:
        rect([start,426],[end,526],.005,'charcoal',.008)
        rect([start+1.4,428],[end-1.4,523],lid_depth,'enamel',.007,.005,
             pocket if start==149 else None)
    for x in (196,452):
        skin.disc(project([x,436]),.013,[(1,.012,None),(1,.016,m['charcoal']),(0,.016,m['ink'])])
    skin.text('3-1',project([58,464]),.201,.154,.016,m['ink'])
    skin.finish('service covers and fleet number')
    badge_target = cast_badge(skin, fit, lid_depth - pocket[2])
    paired_lights(skin,cfg['roadLights'],project,translate,scale,m)
    c=project([326,568])
    skin.plate(c,.308,.152,.009,m['alloy'],.012)
    skin.plate(c,.299,.143,.013,m['white'],.008,.008)
    skin.text('WASHINGTON',c+[0,.050],.168,.018,.0145,m['red'])
    skin.text('CYC6111',c+[0,-.010],.244,.067,.015,m['ink'])
    skin.finish('registration plate')
    return badge_target


def visor_projection(skin,curb,nodes,centers,radius):
    """Use parallax in the aft-quarter view to recover the hood's axial reach.

    Register a pinhole camera to noncoplanar points on the back and side of
    Earl. Fit lip-to-lens displacements to cancel local registration bias.
    """
    cfg=DESIGN['rear']
    rectify=fit_rear(skin)
    world=[skin.surface(*rectify(rear)) for rear,_ in cfg['ties09To08']]
    pixels=[uv for _,uv in cfg['ties09To08']]
    x0,x1,y0,y1=nodes['Bus__Curb emergency exit']['extras']['opening_m']
    for x,h in [(x0,y1),(x1,y1),(x0,y0),(x1,y0)]:
        world.append(curb.surface(-x,h))
    for label in ('Rear','Front'):
        wheel=nodes[f'Bus__{label} tire 1']
        prim=skin.model.doc['meshes'][wheel['mesh']]['primitives'][0]
        tire=read_accessor(skin.model,prim['attributes']['POSITION'])+wheel['translation']
        world.append([*wheel['translation'][:2],-np.max(abs(tire[:,2]))])
    pixels.extend(DESIGN['curb']['ties08'])
    rows=[]
    for point,(u,v) in zip(world,pixels,strict=True):
        w=np.r_[point,1]
        rows.extend([np.r_[w,np.zeros(4),-u*w[:3]],np.r_[np.zeros(4),w,-v*w[:3]]])
    solution=np.linalg.lstsq(rows,np.ravel(pixels),rcond=None)[0]
    camera=np.r_[solution,1].reshape(3,4)
    def image(point):
        q=camera@np.r_[point,1]
        return q[:2]/q[2]
    # Constrain the lip to the normal ray at the crown. Solve its projected
    # point against both image coordinates instead of assuming pixels/metre.
    reaches=[]
    for center,(_,_,mount_px),tip_px in zip(centers,cfg['warningPairs'],cfg['visorCrown08'],strict=True):
        mount,axes=skin.fit(center)
        crown=mount+radius*axes[1]+LAMPS['bezelDepthM']*axes[2]
        tip=image(mount+(LAMPS['bezelDepthM']+LAMPS['lensRiseM'])*axes[2])+np.subtract(tip_px,mount_px)
        start=camera@np.r_[crown,1]
        direction=camera[:,:3]@axes[2]
        residual=start[:2]-tip*start[2]
        gradient=direction[:2]-tip*direction[2]
        reaches.append(float(-residual@gradient/(gradient@gradient)))
    return float(np.median(reaches))


def rear_detail(skin,curb,nodes,m):
    cfg=DESIGN['rear']; project=fit_rear(skin);translate=fit_pair(cfg,'ties09To08')
    scale=abs(project([765,514])[0]-project([735,514])[0])/30
    paint_caps(skin,m)
    def panel(a,b,depth,mat,r=.005,base=0):
        p,q=project(a),project(b)
        skin.plate((p+q)/2,*abs(q-p),depth,m[mat],r,base)
    # The blanked sign and black corner fields are distinct on the actual rear cap.
    panel([485,261],[683,303],.004,'charcoal',.004)
    skin.finish('blank destination sign')
    markers(skin,np.array([0.,project([580,240])[1]]),.174,.148,.063,'red',m)
    doc=skin.model.doc
    materials={k:next(i for i,v in enumerate(doc['materials']) if v['name']=='Workshop_bus_Warning_'+k)
               for k in ('bezel','visor','lens')}
    front_lamps=[n for n in doc['nodes'] if n.get('extras',{}).get('warning_lamp')]
    radius=float(np.median([n['extras']['bezel_radius_m'] for n in front_lamps]))
    centers=[project(.85*np.array(a)+.15*translate(b)) for _,a,b in cfg['warningPairs']]
    donor=next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    reach=visor_projection(skin,curb,nodes,centers,radius)
    for i,(label,_,_) in enumerate(cfg['warningPairs']):
        center=(centers[i]+centers[3-i]*[-1,1])/2
        origin,normal,prims=lamp_mesh(skin.model,skin,center,radius,materials,projection=reach)
        name='Bus__Rear warning lamp '+label
        donor['children'].append(len(doc['nodes']))
        doc['nodes'].append({'name':name,'translation':origin.tolist(),'mesh':len(doc['meshes']),
                             'extras':{'road_retained':True,'rear_warning_lamp':label,'bezel_radius_m':radius,'visor_projection_m':reach,
                                       'outward_normal':normal.tolist(),'elevation_m':center.tolist()}})
        doc['meshes'].append({'name':name,'primitives':prims})
    header = project([590,333])
    skin.plate([0,header[1]],2.11,.030,.012,m['enamel'],.003)
    panel([382,475],[798,645],.006,'charcoal',.012)
    door_depth = .015
    panel([384,477],[796,643],door_depth,'enamel',.009,.005)
    panel([570,602],[591,627],.027,'charcoal',.014,.015)
    panel([574,606],[587,620],.029,'rubber',.006,.027)
    skin.text('3-1',project([457,552]),.208,.146,.018,m['ink'])
    skin.text('EMERGENCY EXIT',project([594,466]),.49,.048,.004,m['ink'])
    skin.finish('engine service door and exit markings')
    from earl_badges import BadgeFit, cast_badge
    badge_target = cast_badge(skin, BadgeFit(skin, project), door_depth)
    c=project([582,561])
    skin.plate(c,.739,.385,.022,m['alloy'],.009,.016)
    skin.plate(c,.732,.378,.025,m['white'],.006,.022)
    for label,delta,w,col in [('UNLAWFUL TO PASS',.116,.67,'ink'),('WHEN',0,.24,'ink'),('RED LIGHTS FLASH',-.113,.67,'red')]:
        skin.text(label,c+[0,delta],w,.081,.027,m[col])
    skin.finish('rear warning placard')
    paired_lights(skin,cfg['roadLights'],project,translate,scale,m)
    c=project([429,606]);skin.plate(c,.295,.150,.023,m['alloy'],.011,.016)
    skin.plate(c,.285,.140,.025,m['white'],.008,.023)
    # Match the registration visible on the current front shop photograph.
    skin.text('WASHINGTON',c+[0,.048],.169,.018,.027,m['red'])
    skin.text('CYC6111',c+[0,-.010],.234,.065,.028,m['ink'])
    skin.finish('registration plate')
    return badge_target


def bumpers(model,nodes,end,m):
    node=nodes['Bus__'+end+' bumper']
    skin=Skin(model,[node],end)
    lo,hi=skin.bounds[0][1],skin.bounds[1][1]
    # Keep the photographed bumper envelope. Draw the rolled channel returns
    # inside it by recessing the web between the upper and lower lips.
    p=model.doc['meshes'][node['mesh']]['primitives'][0]
    xyz=read_accessor(model,p['attributes']['POSITION'])+node['translation']
    local=xyz @ skin.basis.T
    z,x=np.unique(local[:,0].round(5),return_inverse=True)
    depth=np.full(len(z),-np.inf);np.maximum.at(depth,x,local[:,2])
    if end=='Front':
        # The two outer folds wrap the yellow nose clear of the original
        # bumper's overly tight corner bend, within the measured bumper datum.
        fascia=Skin(model,[nodes['Bus__Front fascia']],end)
        for i,u in enumerate(z):
            if abs(u)>.8:
                edge=fascia.surface(np.clip(u,-1.10,1.10),hi) @ skin.basis[2]
                depth[i]=max(depth[i],edge+.012-.09*max(0.,(abs(u)-1.12)/.10))
    vertices=[];indices=[]
    fractions=[(0,0),(.12,0),(.21,-.012),(.30,-.020),(.72,-.020),(.82,-.009),(.88,0),(1,0)]
    for u,d in zip(z,depth):
        for frac,offset in fractions:
            vertices.append(np.array([u,lo+(hi-lo)*frac,d+offset*np.interp(abs(u),[.85,1.12],[1,0])]) @ skin.basis)
    for i in range(len(z)-1):
        for j in range(len(fractions)-1):
            a=i*len(fractions)+j;b=a+len(fractions)
            indices.extend([[a,b,b+1],[a,b+1,a+1]])
    replacement=flat_primitive(model,np.array(vertices)-node['translation'],indices,m['charcoal'])
    # Retain the original top, bottom and wraparound closure if present.
    tri=read_accessor(model,p['indices']).reshape(-1,3)
    a,b,c=xyz[tri].transpose(1,0,2)
    keep=np.abs(np.cross(b-a,c-a) @ skin.basis[2])<1e-8
    prims=[replacement]
    if keep.any():
        prims.append({**p,'material':m['charcoal'],'indices':model.accessor(tri[keep].ravel().tolist(),1,True)})
    # Fasteners and recesses at the ends of the front channel; dark outlet
    # cutout in the left of the rear bumper. Use the actual formed web depth.
    def on_web(u,h):
        return np.array([u,h,np.interp(u,z,depth)-.020*np.interp(abs(u),[.85,1.12],[1,0])])@skin.basis
    skin.surface=on_web
    mid=(lo+hi)/2
    if end=='Front':
        for sign in (-1,1):
            c=np.array([sign*.99,mid])
            skin.plate(c,.135,.109,.008,m['rubber'],.007)
            for dx in (-.041,.041):
                skin.disc(c+[dx,0],.008,[(1,.009,None),(1,.012,m['alloy']),(0,.014,m['rib'])])
        skin.finish('bumper pads and fasteners')
    else:
        c=np.array([-.98,mid])
        skin.disc(c,.053,[(1,0,None),(1,.003,m['rib']),(.86,.004,m['rubber']),(0,.003,m['ink'])])
        skin.finish('bumper outlet surround')
    node['extras']['exterior_source_mesh']=node['mesh']
    node['mesh']=len(model.doc['meshes'])
    model.doc['meshes'].append({'name':node['name']+' formed channel','primitives':prims})


def install_exterior(model):
    from earl_curb_exterior import curb_detail
    nodes={n['name']:n for n in model.doc['nodes']}
    m=palette(model)
    front,rear=[Skin(model,[nodes['Bus__'+end+' fascia']],end) for end in ('Front','Rear')]
    curb=Skin(model,[n for k,n in nodes.items() if k.startswith(('Bus__Curb lower skin','Bus__Curb glazing band'))],'Curb')
    front_badge = front_detail(front,m)
    badge_target = rear_detail(rear,curb,nodes,m)
    curb_detail(curb,nodes,m)
    for end in ('Front','Rear'):
        bumpers(model,nodes,end,m)
    for name,n in nodes.items():
        if not (name in ('Bus__Front fascia','Bus__Rear fascia','Bus__Curb emergency exit')
                or name.startswith(('Bus__Curb glazing band','Bus__Curb lower skin','Bus__Curb luggage hatch'))):
            continue
        if 'mesh' not in n:continue
        mesh=model.doc['meshes'][n['mesh']]
        # Copy rendered materials only. Registration and animated cutting still
        # have their original UV-split geometry for independent verification.
        new=[]
        for p in mesh['primitives']:
            mat=model.doc['materials'][p['material']]
            if 'baseColorTexture' in mat.get('pbrMetallicRoughness',{}):
                new.append({**p,'material':m['enamel'],'extras':{'registration_material':p['material']}})
            else:new.append(p)
        if any(p is not q for p,q in zip(new,mesh['primitives'])):
            n['extras'].setdefault('exterior_source_mesh',n['mesh'])
            n['mesh']=len(model.doc['meshes'])
            model.doc['meshes'].append({**mesh,'name':name+' enamel','primitives':new})
    scene=model.doc['scenes'][model.doc.get('scene',0)]
    scene['extras']['earl_exterior']={'front_target_m':front.surface(0,1.65).tolist(),
                                     'aft_target_m':rear.surface(0,1.70).tolist(),
                                     'badge_target_m':badge_target, 'front_badge_target_m':front_badge}
