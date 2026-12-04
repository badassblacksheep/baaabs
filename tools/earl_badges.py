"""Cast Earl's Thomas Built Buses emblems from its rectified photo outlines."""
import json

import numpy as np

from dj_booth import add_material
from earl_exterior import REFERENCE, contour_faces


def bevel_contours(rings, inset):
    """Inset the face, including its counters, for the rolled casting edge."""
    outer, inner = [], []
    for i, ring in enumerate(rings):
        p = np.asarray(ring, float)
        q = np.roll(p, -1, axis=0)
        area = np.sum(p[:, 0]*q[:, 1] - p[:, 1]*q[:, 0])
        if (area > 0) != (i == 0):
            p = p[::-1]
        edges = np.roll(p, -1, axis=0) - p
        normals = edges[:, [1, 0]] * [-1, 1] / np.linalg.norm(edges, axis=1)[:, None]
        previous = np.roll(normals, 1, axis=0)
        miter = (normals + previous) / np.maximum(.45, 1 + np.sum(normals*previous, axis=1))[:, None]
        outer.append(p)
        inner.append(p + inset*miter)
    return outer, inner


def rounded_rect(box, radius):
    x0, y0, x1, y1 = box
    corners = [[x1-radius, y0+radius], [x1-radius, y1-radius],
               [x0+radius, y1-radius], [x0+radius, y0+radius]]
    points = []
    for i, corner in enumerate(corners):
        a = np.linspace((i-1)*np.pi/2, i*np.pi/2, 7)
        points.extend(corner + radius*np.stack((np.cos(a), np.sin(a)), axis=1))
    return np.array(points)


class BadgeFit:
    def __init__(self, skin, project):
        self.design = json.loads((REFERENCE/'thomas-badge.json').read_text())
        self.mount = self.design['mounts'][skin.name]
        left, right = map(project, self.mount['endpoints'])
        self.center = (left + right)/2
        self.scale = (right[0] - left[0])/self.design['widthUnits']

    def elevation(self, pixel):
        origin = np.array([self.design['widthUnits'], self.design['heightUnits']])/2
        return (np.asarray(pixel) - origin)*[self.scale, -self.scale] + self.center

    def pressing(self):
        spec = self.mount['pressing']
        corners = np.array(spec['outline'],float)
        points = []
        for i, c in enumerate(corners):
            v, w = corners[i-1]-c, corners[(i+1)%len(corners)]-c
            a = c + spec['cornerTrim']*v/np.linalg.norm(v)
            b = c + spec['cornerTrim']*w/np.linalg.norm(w)
            t = np.linspace(0, 1, 7)[:, None]
            points.extend((1-t)**2*a + 2*(1-t)*t*c + t**2*b)
        outer, inner = bevel_contours([self.elevation(points)], spec['shoulderWidth']*self.scale)
        return outer[0], inner[0], spec['depthMm']/1000


def cast_badge(skin, fit, door_depth):
    design, scale, center = fit.design, fit.scale, fit.center
    elevation = fit.elevation
    mount, axes = skin.fit(center)
    mount = mount + door_depth*skin.basis[2]
    relief = {k: v/1000 for k, v in design['reliefMm'].items()}
    def finish(role):
        color, roughness, metallic = fit.mount[role]
        return add_material(skin.model, 'Workshop_bus_Badge_'+skin.name+'_'+role,
                            [*color, 1], roughness, metallic)
    silver, red = finish('metal'), finish('enamel')

    def vertices(uv, depth):
        return mount + (uv-center) @ axes[:2] + depth*axes[2]

    def band(p, d0, q, d1):
        i = np.arange(len(p))
        j = np.roll(i, -1)
        triangles = np.vstack((np.stack((i, j, j+len(p)), 1), np.stack((i, j+len(p), i+len(p)), 1)))
        skin.parts[silver].append(np.vstack((vertices(p, d0), vertices(q, d1)))[triangles])

    def casting(group, bottom, top, chamfer):
        outer, inner = bevel_contours([elevation(r) for r in group], chamfer*scale)
        for p, q in zip(outer, inner, strict=True):
            band(p, bottom, p, top-chamfer*scale)
            band(p, top-chamfer*scale, q, top)
        face = contour_faces(inner).reshape(-1, 2)
        skin.parts[silver].append(vertices(face, top).reshape(-1, 3, 3))

    for a, b in design['ties']:
        casting([rounded_rect([a, 60, b, 103], 1)], 0, relief['ties'], .45)
    # The narrow lower spine joins the serif feet to the plaque.
    casting([rounded_rect([117, 225, 890, 238], 2)], 0, relief['ties'], .6)
    for group in design['word']:
        casting(group, 0, relief['word'], fit.mount['wordBevel'])

    # Move clockwise in photo space and counter-clockwise in the elevation.
    def rectangle(box, pad, radius):
        return elevation(rounded_rect(np.array(box)+[pad, pad, -pad, -pad], radius))[::-1]

    frame = design['plaque']
    border = design['inset']
    outer = rectangle(frame, 0, 11)
    crown = rectangle(frame, 2.7, 9)
    lip = rectangle(border, -2, 6)
    well = rectangle(border, 0, 5)
    band(outer, 0, outer, relief['rim']-.0006)
    band(outer, relief['rim']-.0006, crown, relief['rim'])
    band(crown, relief['rim'], lip, relief['rim'])
    band(lip, relief['rim'], well, relief['insert'])
    enamel = vertices(well, relief['insert'])
    skin.parts[red].append(np.array([[enamel[0], enamel[i], enamel[i+1]] for i in range(1,len(well)-1)]))
    for group in design['letters']:
        casting(group, relief['insert'], relief['letters'], .75)
    skin.finish('Thomas Built Buses badge')
    return (mount + relief['word']*axes[2]).tolist()
