"""Earl's roof-hung Rosco IntegraStyle mirrors, fitted to Morton photos 01, 03, 06–08."""
import json

import numpy as np

from dj_booth import add_material, read_accessor
from dj_panel_layout import node_matrix, sheet_sources, transform_points
from earl_cockpit_stereo import Camera, cameras, fit
from earl_service_openings import rounded
from earl_warning_lamps import Surface, unit
from field10 import INCH
from survey_fit import ROOT, donor_datums

MARKS = json.loads((ROOT/'reference/donor-bus/2007-thomas-hdx/cockpit/mirrors.json').read_text())


def loft(surface, rings):
    """Connect successive CCW sections, sharing vertices for smooth molded surfaces."""
    start = len(surface.vertices)
    count = len(rings[0])
    for section in rings:
        surface.vertices.extend(section)
    for row in range(len(rings)-1):
        for i in range(count):
            a = start + row*count + i
            b = start + row*count + (i+1) % count
            surface.faces.extend(((a,b,b+count), (a,b+count,a+count)))


def lid(surface, ring):
    surface.cap(ring, np.mean(ring, axis=0))


def mirror_head(face, sign):
    # The opposing driver/curb assemblies turn toward the driver's eye by
    # different amounts. Their exposed backs face the direction of travel (-X).
    yaw = np.deg2rad(14 if sign > 0 else 33)
    aft = np.array([np.cos(yaw), 0., -sign*np.sin(yaw)])
    across = np.array([aft[2], 0., -aft[0]])
    up = np.array([0., 1., 0.])
    width, upper, lower = np.array([9.6,16.,8.5])*INCH
    body, glass = Surface(), Surface()

    def section(top, bottom, half_width, corner, taper):
        bounds = [-half_width,half_width,bottom,top]
        outline = rounded(bounds, corner[0])
        foot = outline[:,1] < (top+bottom)/2
        outline[foot] = rounded(bounds, corner[1])[foot]
        height = (outline[:,1]-bottom)/(top-bottom)
        outline[:,0] *= np.interp(height,[0.,1.],taper)
        return outline

    def world(uv, depth, tilt):
        d = depth + tilt*(uv[:,1]+upper)
        return face + uv[:,:1]*across + uv[:,1:]*up + d[:,None]*aft

    def case(top, bottom, corner, taper, tilt):
        outline = section(top, bottom, width/2, corner, taper)
        center = np.mean(outline, axis=0)
        # The black nose narrows in two directions. Its rear ends at a wide,
        # nearly flat face with enough reveal to surround each glass pane.
        profiles = [(.16,.79,-.104), (.62,.91,-.091), (.92,.98,-.062),
                    (1.,1.,-.028), (1.,1.,-.007), (.97,.99,0.)]
        rings = [world(center+(outline-center)*[w,h], d, tilt) for w,h,d in profiles]
        lid(body, rings[0][::-1])
        loft(body, rings)
        lid(body, rings[-1])

    def pane(top, bottom, half_width, corner, taper, tilt, rise):
        outline = section(top, bottom, half_width, corner, taper)
        # Opaque static blue-gray glass occurs only on this rearward face.
        # The middle and crossover lenses have independent convex profiles.
        if not rise:
            lid(glass, world(outline, .002, tilt))
            return
        center = np.array([0., (top+bottom)/2])
        samples = []
        for a,b in zip(outline, np.roll(outline,-1,axis=0)):
            count = max(1, int(np.ceil(np.linalg.norm(b-a)/.05)))
            samples.extend(np.linspace(a,b,count,endpoint=False))
        rings = []
        for scale in (1.,.70,.36,.10):
            uv = center + scale*(np.array(samples)-center)
            unit_uv = (uv-center)/[half_width,(top-bottom)/2]
            crown = rise*np.prod(1.-unit_uv**2, axis=1)
            rings.append(world(uv,.002+crown,tilt))
        loft(glass, rings)
        lid(glass, rings[-1])

    case(0., -upper, (.026,.006), (1.,.94), 0.)
    case(-upper-.0015, -upper-lower, (.009,.053), (.91,1.), .17)
    pane(-.010, -.267, width/2-.009, (.016,.010), (.98,.94), 0., 0.)
    pane(-.277, -upper+.009, width/2-.009, (.010,.007), (1.,.98), 0., .010)
    pane(-upper-.012, -upper-lower+.011, width/2-.011, (.008,.046), (.91,1.), .17, .029)
    return body, glass, face-.076*aft


def mirror_arm(mount, neck, sign):
    """Sweep the roof boot and the molded elbow outward, forward and down onto the head."""
    arm = Surface()
    end = neck - [0.,.025,0.]
    a = mount + [-.16,.035,sign*.13]
    b = neck + [0.,.17,0.]
    side = unit(np.cross(end-mount, [0.,1.,0.]))
    angles = np.arange(12)*2*np.pi/12

    def ring(t, width, height):
        s = 1.-t
        center = s**3*mount + 3*s*s*t*a + 3*s*t*t*b + t**3*end
        tangent = unit(s*s*(a-mount) + 2*s*t*(b-a) + t*t*(end-b))
        vertical = unit(np.cross(tangent, side))
        horizontal = np.cross(vertical, tangent)
        return (center + width*np.cos(angles)[:,None]*horizontal
                + height*np.sin(angles)[:,None]*vertical)

    # The hinge gaiter is widest at the roof and steps down to the smooth elbow.
    stations = [(0.,.084,.070), (.12,.084,.070), (.15,.076,.064),
                (.18,.080,.068), (.20,.075,.063), (.22,.079,.066),
                (.24,.072,.061), (.27,.065,.055), (.40,.056,.050),
                (.58,.056,.051), (.74,.060,.054), (.87,.067,.057),
                (.95,.076,.062), (1.,.079,.063)]
    rings = [ring(*station) for station in stations]
    lid(arm, rings[0][::-1])
    loft(arm, rings)
    lid(arm, rings[-1])
    return arm


def exterior_cameras(vertices):
    def center(points):
        return (points.min(0)+points.max(0))/2

    corners = []
    for label, side in [('driver',1), ('curb',-1)]:
        glass = vertices('Windshield '+label+' glass')
        for vertical in (1,-1):
            corners.append(glass[np.argmax(side*glass[:,2]+vertical*glass[:,1])])
    mullion = vertices('Windshield center mullion')
    for limit in (mullion[:,1].max(), mullion[:,1].min()):
        corners.append(center(mullion[np.abs(mullion[:,1]-limit)<.005]))

    result = []
    for photo, number, near in [('driverOblique',-1,'right'), ('curbOblique',1,'left')]:
        spec = MARKS[photo]
        features = [f'Front tire {number} rim', f'Rear tire {number} rim',
                    'Front outer headlamp '+near, 'Front turn signal '+near]
        xyz = np.array([center(vertices(name)) for name in features] + corners)
        focal = np.log(MARKS['focalPriorPx'])

        def residual(p):
            delta = Camera(p,spec).project(xyz)-spec['registrationPx']
            return np.r_[(delta/[3.,4.]).ravel(), (p[6]-focal)/.19]

        initial = [-5.,.3,-number*7., 0.,2.55 if number==-1 else .7,0.,focal]
        result.append(Camera(fit(residual,initial),spec))
    return result


def head_position(sign, exterior, body, glass, sheet):
    """Fit the glass in the driver's photo and the pod silhouette in the obliques."""
    side = 'driver' if sign==1 else 'curb'
    case = np.asarray(body.vertices)
    lens = np.asarray(glass.vertices)
    lower = lens[lens[:,1] < -16.*INCH]
    station = cameras()[1]
    # The photo fit is least certain along the viewing rays. Use that freedom
    # to clear the installed sheet while preserving the observed lens position.
    normal = np.linalg.svd(sheet-sheet.mean(0),full_matrices=False)[2][-1]
    normal *= -np.sign(normal[0])  # toward the front of the bus
    support = max(case @ normal) - sheet[0] @ normal

    def bounds(camera, vertices):
        uv = camera.project(vertices)
        return np.r_[uv.min(0),uv.max(0)]

    def residual(face):
        primary = MARKS['driverOblique'][side+'HousingPx']
        oblique = (bounds(exterior[0],case+face)-primary)/2.
        if sign == 1:
            other = (bounds(station,lower+face)-MARKS['station']['lowerGlassBoundsPx'])/2.5
        else:
            other = (bounds(exterior[1],case+face)-MARKS['curbOblique']['curbHousingPx'])/3.
        intrusion = max(0., support + face @ normal + .006)
        return np.r_[oblique,other,intrusion/.0001]

    return fit(residual, [-.2,1.4,sign*1.4])


def install_mirrors(model):
    doc = model.doc
    nodes = doc['nodes']
    donor = next(n for n in nodes if n['name']=='DONOR_BUS')
    parts = {nodes[i]['name']: nodes[i] for i in donor['children']}
    def points(label):
        node = parts['Bus__'+label]
        return np.concatenate([transform_points(read_accessor(model,p['attributes']['POSITION']),node_matrix(node))
                               for p in doc['meshes'][node['mesh']]['primitives']])

    origin = np.array([donor_datums(doc)[0],points('Underside')[:,1].max(),0.])
    exterior = exterior_cameras(lambda label: points(label)-origin)
    plastic = add_material(model, 'Workshop_bus_Mirror molded housing', [.021,.026,.032,1.], .52)
    glass = add_material(model, 'Workshop_bus_Mirror blue gray glass', [.30,.43,.52,1.], .24, .20)
    for material in (plastic, glass):
        doc['materials'][material]['doubleSided'] = False

    def replace(node, surfaces):
        # Retain the donor node, its transform, and references used by clearance
        # checks and stock view. Store the new vertices in its existing local frame.
        primitives = []
        for surface, material in surfaces:
            surface.vertices = np.asarray(surface.vertices) - node['translation']
            primitives.append(surface.primitive(model, material))
        node['mesh'] = len(doc['meshes'])
        doc['meshes'].append({'name':node['name'], 'primitives':primitives})

    sheets = sheet_sources(model)
    for number, panel in [(-1,'B-D-007'), (1,'B-P-003')]:
        name = f'Bus__Mirror {number} '
        housing, arm = parts[name+'housing'], parts[name+'arm']
        sign = -number  # +Z is Earl's driver side.
        datum = np.array(housing['translation'])
        mount = datum + [.082,.416,-sign*.345]
        body, lenses, neck = mirror_head(np.zeros(3), sign)
        sheet = sheets[panel]
        vertices = read_accessor(model,sheet['prim']['attributes']['POSITION'])
        sheet_xyz = transform_points(vertices,sheet['world']) - origin
        face = origin + head_position(sign, exterior, body, lenses, sheet_xyz)
        body.vertices = np.asarray(body.vertices)+face
        lenses.vertices = np.asarray(lenses.vertices)+face
        replace(housing, [(body,plastic), (lenses,glass)])
        replace(arm, [(mirror_arm(mount,neck+face,sign),plastic)])
