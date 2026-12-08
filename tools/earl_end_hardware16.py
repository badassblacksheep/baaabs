"""Owner's December 7 observations, fitted to the bumper body and the rail cavities."""
import numpy as np

from dj_booth import block
from earl_undercarriage import exposed_nut, hook, round_part
from field10 import INCH, SURVEY, reading


def install_end_hardware(solid, limits, fit, materials):
    observed = fit['endHardwareSurvey']
    trial = observed['illustrative']
    steel, forging, hardware, rubber = materials
    # Section ordinates use inches from the front bumper datum, Y up and Z across.
    bumper = limits('Bus__Rear bumper')
    rear_web = bumper[0, 0] - observed['rearInsideFaceGapIn']
    radius = max(abs(bumper[:, 2])) - observed['rearSideInsetIn']
    rail = limits('Bus__Rear chassis section driver')
    low = rail[0, 1] + reading('CH-004')
    high = rail[1, 1] - reading('CH-005')
    wall = fit['rear']['wallIn']
    nose = rear_web - trial['rearFlangeProjectionIn']
    inner = rail[0, 2]
    web_wall = SURVEY['inferences']['chassis_rail_geometry']['web_thickness']
    # The web crosses behind the rail tips. Relieve the two forward flanges
    # where the longitudinal webs intersect their leading edges.
    rear = block(rear_web-wall, rear_web, low, high, -radius, radius)
    for y0, y1 in ((low, low+wall), (high-wall, high)):
        for z0, z1 in ((-radius, -inner-web_wall), (-inner, inner), (inner+web_wall, radius)):
            rear += block(nose, rear_web-wall, y0, y1, z0, z1)
        for sign in (-1, 1):
            z0, z1 = sorted((sign*inner, sign*(inner+web_wall)))
            rear += block(rail[1, 0], rear_web-wall, y0, y1, z0, z1)
    solid('Rear End channel', rear, steel, 'donor', end='rear')
    # Carry the two photographed circular stacks onto the corrected lower flange.
    stacks = []
    center_x = (nose+rear_web)/2
    for z in (-.071/INCH,.071/INCH):
        profile = np.array([(0,.043),(.012,.043),(.018,.036),(.033,.036),(.04,.04)])/INCH
        stacks += round_part([center_x,low,z],[0,-1,0],profile)
    solid('Rear Round underside pads',stacks,rubber,'donor',end='rear')
    template = hook(0, 0, 0)
    hook_top = max(np.max(np.asarray(f)[:, 1]) for f in template)/INCH
    for side, sign in [('driver', 1), ('passenger', -1)]:
        front = limits('Bus__Front chassis section '+side)
        z0, z1 = front[:, 2]
        z = (z0+z1)/2
        top = front[0, 1]
        y = top - trial['frontBoxHeightIn']
        x = trial['frontBoxInsetIn']
        back = x + trial['frontBoxLengthIn']
        t = trial['frontBoxWallIn']
        faces = block(x, back, y, y+t, z0, z1) + block(x, back, top-t, top, z0, z1)
        faces += block(x, back, y+t, top-t, z0, z0+t) + block(x, back, y+t, top-t, z1-t, z1)
        solid('Front recovery box '+side, faces, steel, 'donor', side=side, end='front')
        # Keep the traced rear forging; its mirrored forward-facing counterpart
        # is a display envelope pending a close-up of the front hooks.
        rz = sign*rail[:, 2].mean()
        for end, xyz, turn in [('Front', [(x+back)/2, y-hook_top, z], -1),
                               ('Rear', [(nose+rear_web)/2, low-hook_top, rz], 1)]:
            faces = [np.asarray(f)/INCH*[turn, 1, turn]+xyz for f in template]
            solid(end+' Tow hook '+side, faces, forging, 'donor', side=side, end=end.lower())
        # Bolt locations and head dimensions are illustrative. The lower and
        # upper channel flanges seat against the inside faces of the rail lips.
        bolt_x = (nose+rail[1, 0])/2
        bolts = exposed_nut([bolt_x, rail[1, 1], rz], [0, 1, 0], .43)
        bolts += exposed_nut([bolt_x, rail[0, 1], rz], [0, -1, 0], .43)
        solid('Rear flange bolts '+side, bolts, hardware, 'donor', side=side, end='rear')
    return rear_web, radius, high
