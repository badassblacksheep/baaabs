"""Register Earl's auction photos 02 and 03, intersect paired rays in donor metres."""
from functools import cache
import json
from pathlib import Path

import numpy as np

from earl_entry_door import FRAME_WIDTH
from earl_windows import RAKE
from survey_fit import INCH

ROOT = Path(__file__).resolve().parents[1]
SOURCE = json.loads((ROOT / 'reference/donor-bus/2007-thomas-hdx/cockpit/stereo.json').read_text())
ENTRY = SOURCE['entryPhoto']
STATION = SOURCE['stationPhoto']


def rotation(vector):
    """Axis-angle rotation, smoothly defined at zero."""
    x, y, z = vector
    theta = np.linalg.norm(vector)
    skew = np.array([[0., -z, y], [z, 0., -x], [-y, x, 0.]])
    return np.eye(3) + np.sinc(theta / np.pi)*skew + .5*np.sinc(theta/(2*np.pi))**2*(skew @ skew)


class Camera:
    def __init__(self, params, photo):
        self.center = params[:3]
        self.orientation = rotation(params[3:6]) @ np.diag([-1., -1., 1.])
        self.focal = np.exp(params[6])
        self.principal = np.array(photo['sizePx']) / 2.

    def project(self, xyz):
        p = (np.asarray(xyz) - self.center) @ self.orientation.T
        return self.principal + self.focal * p[..., :2] / p[..., 2, None]

    def ray(self, pixel):
        d = np.r_[(pixel-self.principal)/self.focal, 1.] @ self.orientation
        return d / np.linalg.norm(d)


def fit(residual, initial):
    """Small damped least-squares resection; no external optimizer dependency."""
    p = np.array(initial, dtype=float)
    steps = 1.e-5*np.eye(len(p))
    damping = 1.e-3
    for _ in range(100):
        r = residual(p)
        jac = np.column_stack([(residual(p+s)-r)/1.e-5 for s in steps])
        hess = jac.T @ jac
        update = np.linalg.solve(hess + damping*np.diag(np.diag(hess)+1.e-10), -jac.T @ r)
        if np.linalg.norm(update) < 1.e-7:
            break
        candidate = residual(p+update)
        if candidate @ candidate < r @ r:
            p += update
            damping = max(1.e-12, damping*.3)
        else:
            damping *= 5.
    return p


def line_distance(a, b, points):
    """Signed pixel distances from observations to the projected physical upright."""
    dx, dy = b-a
    delta = np.asarray(points)-a
    return (dx*delta[..., 1]-dy*delta[..., 0])/np.hypot(dx, dy)


@cache
def cameras(height_delta=0., focal_scale=1., width_delta=0.):
    sash = SOURCE['window']
    height = sash['clearHeightEstimateM'] + height_delta
    origin = np.array(sash['frontSillApproxM'])
    target_width = sash['nominalWidthM'] + width_delta

    def window(width):
        x = np.tile([0., width/2, width], 2)
        y = np.repeat([0., height], 3)
        return origin + np.column_stack((x, y, sash['foreAftTaper']*x + RAKE*y))

    measured = np.vstack((ENTRY['sillMidAftPx'], ENTRY['headFrontMidAftPx']))
    entry = SOURCE['entry']
    curb = np.array(entry['outboardNoseM'])
    floor = json.loads((ROOT/'site/survey-results/underbody.json').read_text())['cabin']
    curb[1] -= floor['finishedFloorAboveGroundIn']*INCH
    jambs = [np.array([[x, -.7, entry['jambZM']], [x, 1.44, entry['jambZM']]])
             for x in (entry['frontJambXM'], entry['frontJambXM']+FRAME_WIDTH)]
    focal02 = ENTRY['focalPriorPx']*focal_scale

    def entry_residual(p):
        camera = Camera(p, ENTRY)
        uv = camera.project(window(p[7]))
        # Clear sash features can be picked more closely than the door's trim.
        parts = [((uv[1:]-measured)/1.8).ravel()]
        for jamb, observations in zip(jambs, ENTRY['jambLinesFrontAftPx'], strict=True):
            parts.append(line_distance(*camera.project(jamb), observations)/12.)
        parts += [(camera.project(curb)-ENTRY['outboardNosePx'])/12.,
                  [(np.log(focal02)-p[6])/.15, (p[7]-target_width)/.12]]
        return np.concatenate(parts)

    p = fit(entry_residual, [.5, .55, -3., 0., 0., 0., np.log(focal02), target_width])
    corners = window(p[7])
    focal03 = STATION['focalPriorPx']*focal_scale

    def station_residual(p):
        camera = Camera(p, STATION)
        bottom, top = np.split(camera.project(corners), 2)
        upright_errors = [line_distance(a, b, pixel) for a, b, pixel in
                          zip(bottom, top, STATION['pointsOnUprightsFrontMidAftPx'], strict=True)]
        return np.r_[((bottom-STATION['sillFrontMidAftPx'])/1.7).ravel(),
                     np.asarray(upright_errors)/1.7, (p[6]-np.log(focal03))/.25]

    q = fit(station_residual, [1.5, 1.7, -.3, -.6, -.5, .1, np.log(focal03)])
    return Camera(p, ENTRY), Camera(q, STATION)


@cache
def station_camera():
    """Return K, world-to-camera R and camera center C; p ~ K @ R @ (X - C)."""
    _, camera = cameras()
    u, v = camera.principal
    k = np.array([[camera.focal, 0., u], [0., camera.focal, v], [0., 0., 1.]])
    return k, camera.orientation, camera.center


def triangulate(pair, observations):
    a, b = (c.ray(pixel) for c, pixel in zip(pair, observations, strict=True))
    if np.linalg.norm(np.cross(a, b)) < .1:
        raise ValueError('Insufficient parallax in cockpit landmark')
    t, s = np.linalg.lstsq(np.column_stack((a, -b)), pair[1].center-pair[0].center, rcond=None)[0]
    if min(t, s) <= 0:
        raise ValueError('Landmark reconstructed behind one camera')
    p, q = pair[0].center+t*a, pair[1].center+s*b
    return (p+q)/2, np.linalg.norm(p-q)


def reconstruct(**options):
    pair = cameras(**options)
    positions, separation = {}, {}
    for name, pixels in SOURCE['marks'].items():
        positions[name], separation[name] = triangulate(pair, pixels)
    hub = positions['wheelCenter']
    # The extreme top/bottom of the near edge-on rim in 02 approximate the
    # sagittal diameter. Validate this assumption with the unused outer rim in 03.
    extreme = []
    for pixel in ENTRY['wheelRimFrontAftExtremaPx']:
        direction = pair[0].ray(pixel)
        extreme.append(pair[0].center + direction*(hub[2]-pair[0].center[2])/direction[2])
    span = extreme[0]-extreme[1]
    diameter = np.linalg.norm(span)
    angle = np.linspace(0., 2*np.pi, 360, endpoint=False)
    ring = hub + .5*(np.cos(angle)[:,None]*span + np.sin(angle)[:,None]*[0., 0., diameter])
    projected = pair[1].project(ring)
    bounds = np.r_[projected.min(axis=0), projected.max(axis=0)]
    result = {'wheel_center_m': hub, 'wheel_outer_radius_m': diameter/2,
              'wheel_inclination_rad': np.arctan2(span[1], -span[0]),
              'red_rocker_center_m': positions['upperRedRocker'],
              'seat_forward_aisle_welt_m': positions['seatForwardAisleWelt'],
              'dash_aisle_brow_m': positions['dashAisleBrow']}
    checks = {'ray_separation_m': separation,
              'wheel_held_out_bounds_error_px': bounds - STATION['wheelRimBoundsCheckPx']}
    return result, checks


@cache
def cockpit_landmarks():
    """Nominal 02/03 triangulation in bumper/landing coordinates; metres and radians."""
    return reconstruct()[0]


if __name__ == '__main__':
    # Co-vary the most important scale assumptions, independently of fit residuals.
    from itertools import product
    nominal, checks = reconstruct()
    variants = [reconstruct(height_delta=h, focal_scale=f, width_delta=w)[0]
                for h, f, w in product([-.04, .04], [.85, 1.15], [-.05, .05])]
    for key, value in nominal.items():
        sample = np.stack([item[key] for item in variants])
        print(key, np.round(value, 3), 'sensitivity range',
              np.round(sample.min(axis=0), 3), np.round(sample.max(axis=0), 3))
    print('closest ray separation (m)', {k:round(float(v),3) for k,v in checks['ray_separation_m'].items()})
    print('held-out rim bounding edges (pixels)', np.round(checks['wheel_held_out_bounds_error_px'],1))
