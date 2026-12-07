#!/usr/bin/env python3
"""CI gate for the installed Rev15 bearer-to-web connections. Run on a baked GLB.

    python3 tools/check-corner-supports.py [MODEL] [--baseline REV14_GLB]

The Rev14 sibling supplies the donor and seam-truss preservation baseline.
Dimensions below are in glTF world inches (aft, up, driver). This checks
geometric continuity and clearance in the static model, not joint capacity.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import runpy
import sys

sys.dont_write_bytecode = True
import numpy as np

from body_workshop import world_meshes
from field10 import INCH, SURVEY, rail, reading
from panel_patterns import clip
from seam_truss import obstructed

TOOLS = Path(__file__).resolve().parent
ASSETS = TOOLS.parent / 'site/assets'
ROAD = runpy.run_path(str(TOOLS/'check-corner-road.py'))
TOL = .0001  # Inch, above float32 rounding at both bumper stations.
LEG_IN = 2.0  # Owner-selected equal-leg section at all four corners.
POST = 'corner angle post'
SEAT = 'upper bearer seat'
ARM = 'corner outrigger'
LOW = 'lower longitudinal return'
DROP = 'outboard drop'
HIGH = 'upper longitudinal return'
NECK = 'web pickup neck'
PLATE = 'provisional bolt-on web plate'
ROLES = {POST, SEAT, ARM, LOW, DROP, HIGH, NECK, PLATE}
DONOR = {'donor', 'tires', 'mirrors'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items, context):
    require(len(items) == 1, f'{context}: expected one instance, found {len(items)}')
    return items[0]


def active_scene(path, revision):
    Model = runpy.run_path(str(TOOLS/'build-animated-eyes.py'))['Model']
    model = Model(path)
    parts, _, rev = ROAD['scene_parts'](model)
    require(str(rev) == str(revision), f'{path}: expected Rev{revision}, found {rev}')
    if revision == 15:
        # Include every reachable mesh, even one with missing road metadata.
        for n, _ in world_meshes(model):
            name, e = n.get('name',''), n.get('extras',{})
            legacy = (e.get('floor_role') == 'portal' or e.get('floor_layer') == 'front portal'
                      or e.get('field_role') in ('post_shoe','sill_seat')
                      or name.startswith(('Front 14 |','Rear study · mirror of ','Front post shoe',
                                          'Front corner post','Front portal','Front transverse sill',
                                          'Transverse sill seat','Portal knee brace','Side knee brace')))
            require(not legacy, f'Active legacy portal mesh: {name}')
            if name.startswith('Corner 15 |') or e.get('floor_layer') == 'corner supports':
                require(e.get('floor_layer')=='corner supports' and e.get('road_retained') is True
                        and e.get('floor_pose')=='fixed', f'{name}: missing fixed corner membership')
    return parts


def preserved(parts):
    return [p for p in parts if p.group in DONOR or p.meta.get('floor_layer')=='seam truss']


def canonical(tris):
    # Ignore primitive/triangle order and cyclic starting corner; preserve winding.
    t = tris.round(5)
    order = np.lexsort((t[:,:,2],t[:,:,1],t[:,:,0]), axis=1)
    t = t[np.arange(len(t))[:,None], (order[:,:1]+np.arange(3))%3].reshape(-1,9)
    return t[np.lexsort(t.T[::-1])]


def preserve_donor(parts, baseline):
    def index(items):
        result = {}
        for p in preserved(items):
            require(p.name not in result, f'Duplicate installed donor or truss: {p.name}')
            result[p.name] = p
        return result
    new, old = index(parts), index(baseline)
    require(new.keys()==old.keys(), f'Donor or seam-truss inventory differs: {sorted(old.keys() ^ new.keys())}')
    for name, source in old.items():
        t,u = new[name].tris,source.tris
        if not np.array_equal(t,u):
            require(t.shape==u.shape and np.allclose(canonical(t),canonical(u),rtol=0,atol=TOL),
                    f'{name}: installed world geometry differs from Rev14')
    # Both GLBs may be generated in the same CI run. Also verify the donor
    # landmarks independently so losing an axle in both cannot pass the gate.
    required = ['Front End channel','Rear End channel','Rear Tow hook driver','Rear Tow hook passenger',
                'Front Dropped steer axle beam','Front Steering arms and tie rod',
                'Rear Differential carrier and pinion flange']
    for label in required:
        require('Bus__'+label in new, f'Missing protected donor hardware: {label}')
    stations = []
    for end,hub in [('Front','Steering knuckles and hubs'),('Rear','Drive axle housing and hubs')]:
        xyz = new[f'Bus__{end} {hub}'].tris.reshape(-1,3)
        for side in (-1,1):
            ring = xyz[abs(side*xyz[:,2]-(side*xyz[:,2]).max())<=TOL]
            center = (ring.min(0)+ring.max(0))/2
            rim = new[f'Bus__{end} tire {-side} rim'].box.mean(0)
            require(np.allclose(center,rim,rtol=0,atol=TOL), f'{end} axle end misses its wheel center')
        stations.append(center[0])
    wheelbase = SURVEY['inferences']['nominal_longitudinal_model']['wheelbase']
    require(abs(stations[1]-stations[0]-wheelbase)<=TOL, 'Installed axle spacing differs from the survey')
    return len(new)


def volume(part):
    """Require a consistently wound, closed triangle boundary before using a solid."""
    t = part.tris-part.box.mean(0)
    require(np.isfinite(t).all(), f'{part.name}: nonfinite triangle')
    _, labels = np.unique(t.reshape(-1,3).round(5),axis=0,return_inverse=True)
    f = labels.reshape(-1,3)
    edges = Counter(zip(f.ravel(),np.roll(f,-1,axis=1).ravel()))
    require(all(i!=j and n==1 and edges[j,i]==1 for (i,j),n in edges.items()),
            f'{part.name}: open, duplicate or inconsistently wound faces')
    return abs(np.einsum('ij,ij->i',t[:,0],np.cross(t[:,1],t[:,2])).sum())/6


def solid_cells(part, post_spec=None):
    """Recover disjoint solid cells only after verifying the *mesh* fills them."""
    b = part.box
    span = b[1]-b[0]
    require(np.all(span>TOL), f'{part.name}: degenerate dimensions')
    v = volume(part)
    if post_spec is None:
        on_plane = [np.all(abs(part.tris[:,:,i]-b[k,i])<=TOL,axis=1)
                    for i in range(3) for k in (0,1)]
        require(np.any(on_plane,axis=0).all(), f'{part.name}: fitting is not the expected solid prism')
        cells = [b]
    else:
        end,side,length,width,wall = post_spec
        require(np.allclose(span[[0,2]],LEG_IN,rtol=0,atol=TOL),
                f'{part.name}: installed {span[0]:.3f} x {span[2]:.3f} in; expected 2 x 2 in equal legs')
        require(0<wall<min(length,width), f'{part.name}: invalid angle section in recipe')
        require(np.allclose(span[[0,2]],[length,width],rtol=0,atol=TOL),
                f'{part.name}: measured legs {span[[0,2]]} differ from recipe {[length,width]}')
        # One longitudinal outboard leg, one transverse end-face leg. Exclude
        # their shared heel from the second cell. Preserve the empty quadrant.
        long_leg, end_leg, notch = b.copy(), b.copy(), b.copy()
        out = int(side=='driver')
        nose = int(end=='rear')
        zcut = b[out,2] + (1-2*out)*wall
        xcut = b[nose,0] + (1-2*nose)*wall
        long_leg[1-out,2] = zcut
        end_leg[out,2] = notch[out,2] = zcut
        end_leg[1-nose,0] = notch[nose,0] = xcut
        require(not ROAD['crosses_box'](ROAD['box_matrix'](notch),part),
                f'{part.name}: steel occupies the required open L notch')
        cells = [long_leg,end_leg]
    expected = sum(np.prod(c[1]-c[0]) for c in cells)
    require(abs(v-expected)<=TOL*2*sum(span*np.roll(span,-1)),
            f'{part.name}: mesh volume {v:.6f}, expected solid {expected:.6f} in³')
    return cells


def face_area(a,b,axis):
    """Common positive area on opposing exterior faces of two solid cells."""
    if min(abs(a[1,axis]-b[0,axis]),abs(a[0,axis]-b[1,axis])) > TOL:
        return 0.
    overlap = np.minimum(a[1],b[1])-np.maximum(a[0],b[0])
    return np.prod(np.maximum(0.,np.delete(overlap,axis)))


def web_contact(plate, chassis, end, side):
    """Clip the actual rail web triangles to the entire pickup footprint."""
    b = plate.box
    outer, inner, bottom, top = np.array(rail(end))/INCH
    web_radius = outer/2 if end=='front' else inner/2+SURVEY['inferences']['chassis_rail_geometry']['web_thickness']
    z = web_radius*(1 if side=='driver' else -1)
    require(abs(b[int(side=='passenger'),2]-z)<=TOL,
            f'{plate.name}: inboard face misses surveyed outboard web plane at Z={z:g}')
    require(b[0,1]>bottom+reading('CH-004')+TOL and b[1,1]<top-reading('CH-005')-TOL,
            f'{plate.name}: plate reaches a chassis flange')
    tris = chassis.tris[np.all(abs(chassis.tris[:,:,2]-z)<=TOL,axis=1)]
    total = 0.
    for t in tris:
        poly = t
        for i in (0,1):
            for k in (0,1):
                if len(poly)>=3:
                    poly = clip(poly,b[k],np.eye(3)[i],1-2*k)
        if len(poly)>=3:
            q = poly-poly[0]
            total += abs(np.cross(q,np.roll(q,-1,axis=0))[:,2].sum())/2
    size = b[1,:2]-b[0,:2]
    require(abs(total-np.prod(size))<=TOL*2*sum(size),
            f'{plate.name}: web supports {total:.4f} of {np.prod(size):.4f} in²')
    return total


def check_clearance(part,cells,donors,permitted_rail):
    for obstacle in donors:
        if np.any(ROAD['gaps'](part.box,obstacle.box)>TOL):
            continue
        for cell in cells:
            m = ROAD['box_matrix'](cell)
            # Penetration is forbidden everywhere. Contact is permitted only
            # at the independently verified plate-to-web interface.
            hit = ROAD['crosses_box'](m,obstacle)
            if not hit and obstacle is not permitted_rail:
                m[:3,:3] += 2*TOL*np.eye(3)
                hit = obstructed(m,obstacle.tris,obstacle.tri_bounds)
            require(not hit, f'{part.name}: obstruction {obstacle.name}')


def verify_corner(ps, parts, end, side, design):
    roles = {role:unique([p for p in ps if p.meta['floor_role']==role],f'{end} {side} {role}')
             for role in sorted(ROLES)}
    require(len(ps)==len(roles), f'{end} {side}: unverified extra support mesh or duplicate')
    spec = design[end]
    section = (end,side,spec['longitudinalLegIn'],spec['endFaceLegIn'],design['section']['thicknessIn'])
    cells = {k:solid_cells(p,section if k==POST else None) for k,p in roles.items()}
    driver = side=='driver'
    rail_name = f'Bus__{end.title()} chassis section {side}'
    chassis = unique([p for p in parts if p.name==rail_name and p.meta.get('underbody_role')=='chassis_rail'],rail_name)
    bearer = unique([p for p in parts if p.meta.get('floor_role')=='Continuous side bearer'
                     and p.meta.get('floor_pose')=='fixed' and (p.box.mean(0)[2]>0)==driver],f'{side} bearer')
    cells['bearer'] = solid_cells(bearer)
    bumper = unique([p for p in parts if p.name==f'Bus__{end.title()} bumper'],f'{end} bumper')
    end_index,side_index = int(end=='rear'),int(driver)
    post = roles[POST].box
    inset = (1-2*end_index)*(post[end_index,0]-bumper.box[end_index,0])
    beyond = (2*side_index-1)*(post[side_index,2]-bumper.box[side_index,2])
    require(np.allclose([inset,beyond],[spec['heelInsetIn'],spec['outerHeelBeyondBumperSideIn']],rtol=0,atol=TOL),
            f'{roles[POST].name}: heel differs from current bumper-relative recipe')
    pickup = (1-2*end_index)*(roles[PLATE].box.mean(0)[0]-bumper.box[end_index,0])
    require(abs(pickup-spec['webCenterInsetIn'])<=TOL, f'{roles[PLATE].name}: wrong rail station')
    joints = [('bearer',SEAT,1),(SEAT,POST,1),(POST,ARM,1),(ARM,LOW,0),
              (LOW,DROP,1),(DROP,HIGH,1),(HIGH,NECK,0),(NECK,PLATE,2)]
    for a,b,axis in joints:
        area = sum(face_area(i,j,axis) for i in cells[a] for j in cells[b])
        require(area>TOL*TOL, f'{end} {side}: no face-bearing area between {a} and {b}')
        if POST in (a,b):
            cap = sum(np.prod((i[1]-i[0])[[0,2]]) for i in cells[POST])
            require(abs(area-cap)<=TOL*2*(section[2]+section[3]), f'{end} {side}: unsupported L-post end at {a}/{b}')
    for i,a in enumerate(cells):
        for b in list(cells)[i+1:]:
            for u in cells[a]:
                for v in cells[b]:
                    require(not np.all(np.minimum(u[1],v[1])-np.maximum(u[0],v[0])>TOL),
                            f'{end} {side}: solid overlap between {a} and {b}')
    area = web_contact(roles[PLATE],chassis,end,side)
    donors = [p for p in parts if p.group in DONOR]
    for k,p in roles.items():
        check_clearance(p,cells[k],donors,chassis if k==PLATE else None)
    return f'{end} {side}: {len(ps)} solids, {len(joints)+1} face interfaces, {area:.2f} in² on {rail_name}'


def verify(model_path,baseline_path,design):
    parts = active_scene(model_path,15)
    count = preserve_donor(parts,active_scene(baseline_path,14))
    corners = [p for p in parts if p.meta.get('floor_layer')=='corner supports']
    keys = {(p.meta.get('end'),p.meta.get('side')) for p in corners}
    expected = [(e,s) for e in ('front','rear') for s in ('driver','passenger')]
    require(keys==set(expected), f'Expected four installed corner assemblies, found {keys}')
    result, failures = [], []
    for end,side in expected:
        members = [p for p in corners if (p.meta['end'],p.meta['side'])==(end,side)]
        try:
            result.append(verify_corner(members,parts,end,side,design))
        except ValueError as exc:
            failures.append(str(exc))
    require(not failures,'\n'.join(failures))
    return [*result,f'{count} donor and seam-truss meshes match Rev14 in world space.']


def main():
    release = json.loads((ASSETS/'vehicle-release.json').read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',nargs='?',type=Path,default=ASSETS/'models'/release['glb'])
    parser.add_argument('--baseline',type=Path,help='Rev14 reference (default: sibling of MODEL)')
    args = parser.parse_args()
    baseline = args.baseline or args.model.with_name('baaabs-earl-iteration14.glb')
    design = json.loads((ASSETS.parent/release['cornerSupports']).read_text())
    try:
        rows = verify(args.model,baseline,design)
    except (ValueError,OSError,KeyError) as exc:
        parser.exit(1,f'FAIL: {exc}\n')
    print('\n'.join(rows))


if __name__=='__main__':
    main()
