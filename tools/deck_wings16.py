"""Two rigid poses of the permanently hinged leaves and their captive swing-down stays."""
import copy
import numpy as np

from body_workshop import world_meshes
from dj_booth import block
from earl_undercarriage import round_part
from field10 import INCH
from seam_truss import member_transform
from survey_deck import mesh_bounds


def install_wing_hardware(model, cfg, origin, solid, chord_height, chord_radius, pink, lime, teal, anchor_radius=None):
    if anchor_radius is None:
        anchor_radius = chord_radius
    doc = model.doc
    nodes = doc['nodes']
    # Retire every part of the sliding mechanism, including the fixed sleeve walls.
    for node in nodes:
        if 'children' in node:
            node['children'] = [i for i in node['children']
                                if nodes[i].get('extras', {}).get('floor_layer') != 'supports']
    live = list(world_meshes(model))
    mats = {}
    def finish(base, pose):
        if (base, pose) not in mats:
            m = copy.deepcopy(doc['materials'][base])
            m['name'] = m['name'].replace('_fixed_', '_'+pose+'_')
            m['extras']['floor_pose'] = pose
            if pose == 'folded':
                m.update(alphaMode='MASK', alphaCutoff=.5)
                m['pbrMetallicRoughness']['baseColorFactor'][3] = 0.
            mats[base,pose] = len(doc['materials'])
            doc['materials'].append(m)
        return mats[base,pose]

    width = cfg['braceWidthIn']
    pin_r = cfg['pivotPinRadiusIn']
    lug = cfg['lugWallIn']
    unit_box = block(-.5,.5,-.5,.5,-.5,.5)
    def bar_faces(a,b,w):
        m = member_transform(a,b,w)
        return [np.asarray(f) @ m[:3,:3].T + m[:3,3] for f in unit_box]
    def pin(center, axis, half, radius):
        return round_part(center-axis*half, axis, [(0,radius),(2*half,radius)])

    leaves = {n['name']: (mesh_bounds(model,n,w)-origin)/INCH for n,w in live
              if n.get('extras',{}).get('floor_layer')=='wing' and n['extras']['component']=='deck'}
    girder_outer = max(abs((mesh_bounds(model,n,w)-origin)[:,2]/INCH).max()
                       for n,w in live if n.get('extras',{}).get('floor_role')=='Continuous side bearer')
    for name, bounds in leaves.items():
        if not name.endswith(' | event'): continue
        leaf = name.split(' | ')[0]
        sign = np.sign(bounds[:,2].mean())
        xlo, xhi = bounds[:,0]
        radius, outside = sorted(abs(bounds[:,2]))
        folded = leaves[leaf+' | folded']
        hy = folded[1,1]
        axis_x = np.array([1.,0.,0.])
        def fold(p):
            x,y,z = p
            return np.array([x,hy-(sign*z-radius),sign*(radius+y-hy)])
        def part(label, faces, color, role, pose='fixed'):
            mat = color if pose=='fixed' else finish(color,pose)
            solid(leaf+' '+label,faces,mat,role,pose=pose,leaf=leaf)
        # Each leaf has two independent supports. Each stays attached to its
        # leaf as the free end rotates from the chord to its longitudinal clip.
        for end, x, inward in [('front',xlo+cfg['braceEndInsetIn'],1),('rear',xhi-cfg['braceEndInsetIn'],-1)]:
            def emit(label, faces, color, role, pose='fixed'):
                part(end+' '+label,faces,color,role,pose)
            at = np.array([x,hy,sign*radius])
            radius_h = cfg['hingeRadiusIn']
            third = cfg['hingeLengthIn']/3
            # Interleaved knuckles rotate around a common pin along Earl's length.
            barrel = []
            for i in (-1,0,1):
                barrel += pin(at+i*third*axis_x,axis_x,third*.46,radius_h)
            barrel += pin(at,axis_x,third*1.54,radius_h*.55)
            # Fixed hinge leaf bridges the setback from the upper side girder.
            barrel += block(x-third*1.5,x+third*1.5,hy-radius_h,hy,
                            *sorted((sign*girder_outer,sign*radius)))
            emit('hinge pin and knuckles',barrel,teal,'wing hinge')
            pivot = np.array([x,hy-width*.65,sign*(outside-cfg['leafPivotInsetIn'])])
            foot = np.array([x,chord_height,sign*(chord_radius+width)])
            arm = foot-pivot
            stored = np.array([inward*np.linalg.norm(arm),0.,0.])
            axis = np.cross(arm,stored)
            axis /= np.linalg.norm(axis)
            retainer = pivot+stored
            # Lug axis is normal to both arm directions. The captured end can
            # therefore swing under the raised leaf on one pin.
            for pose,end_pt in [('event',foot),('folded',retainer)]:
                transform = fold if pose=='folded' else np.asarray
                lower,upper = transform(end_pt),transform(pivot)
                emit(pose+' swing bar',bar_faces(lower,upper,width),lime,'swing bar',pose)
                joint = pin(pivot,axis,width/2+2*lug,pin_r)
                for s in (-1,1):
                    c = pivot+s*axis*(width/2+lug/2)
                    joint += block(c[0]-lug,c[0]+lug,min(c[1]-.25,hy),max(hy+.1,c[1]+.25),
                                   c[2]-.35,c[2]+.35)
                # Saddles on the underside connect both the pivot and stow clip to the leaf.
                for c in (pivot,retainer):
                    joint += block(c[0]-width,c[0]+width,hy-.12,hy+.12,
                                   *sorted((c[2]-sign*width,sign*(outside-.5))))
                joint += pin(retainer,axis_x,width*.8,pin_r) if pose=='folded' else []
                emit(pose+' leaf fittings',[[transform(v) for v in f] for f in joint],teal,'leaf fittings',pose)
            anchor = []
            for s in (-1,1):
                xx = x+s*(width/2+lug/2)
                anchor += block(xx-lug/2,xx+lug/2,chord_height-width/2,chord_height+width/2,
                                *sorted((sign*anchor_radius, foot[2]+sign*width/2)))
            emit('lower bolting ears',anchor,teal,'brace anchor')
            emit('deployed bolt',pin(foot,axis_x,width/2+2*lug,pin_r),pink,'brace bolt','event')
            # The folded leaf is positively retained at its free edge. The tab
            # stays on the truss; the keeper is shown inserted in driving trim.
            latch_x = x+inward*third
            catch = np.array([latch_x,folded[0,1]+width,sign*(radius-.25)])
            tab = bar_faces([latch_x,chord_height,sign*anchor_radius],catch,width*.65)
            emit('travel latch tab',tab,teal,'travel latch tab')
            emit('travel keeper',pin(catch+[0,0,sign*width],np.array([0.,0.,sign]),
                                     width*1.5,pin_r),pink,'travel keeper','folded')
