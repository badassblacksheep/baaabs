"""Photo-fitted windshield, adjacent cab returns and first roof bays, in metres."""
import numpy as np


def smooth_step(t):
    t = np.clip(t, 0, 1)
    return t*t*(3-2*t)


class FrontProfile:
    def __init__(self, roof, face, side, side_sill, dimensions):
        self.d = dimensions
        self.side_sill = side_sill
        self.roof_nose = roof[:, 0].min()
        self.side_nose = side[:, 0].min()
        rim = np.unique(roof[np.isclose(roof[:, 0], self.roof_nose, atol=1e-5)], axis=0)
        self.rim = rim[np.argsort(rim[:, 2])]
        self.gutter, self.crown = min(rim[:, 1]), max(rim[:, 1])
        self.width = max(rim[:, 2])
        # Preserve the lower fascia's original plan at each transverse station.
        base = face[np.isclose(face[:, 1], face[:, 1].min(), atol=1e-5)]
        self.base = np.unique(base[:, [2, 0]].round(6), axis=0)
        # Each side begins with a short polyline of A-post/body-edge stations.
        # Use those actual vertices for the common front/side corner so adjoining
        # meshes have the same piecewise-linear section between samples.
        lead = side[np.isclose(side[:, 0], self.side_nose, atol=1e-5)]
        self.side_edge = np.unique(lead[:, 1:].round(6), axis=0)
        self.corner_base = self.base[-1, 1]
        self.corner_head = self.roof_nose + self.d['gutterSetbackM']

    def envelope(self, x):
        # Short nose round, a flatter shoulder over the driver's bay, and a
        # second shallow rise into the full crown in the broadside photograph.
        d = self.d
        short = 1 - smooth_step(x / d['noseRunM'])
        long = 1 - smooth_step((x - d['shoulderEndM']) / (d['runM'] - d['shoulderEndM']))
        return d['noseDropFraction']*short + (1 - d['noseDropFraction'])*long

    def glass_fraction(self, height):
        sill = self.d['windshieldSillM']
        return np.clip((height - sill) / (self.gutter - sill), 0, 1)

    def corner_x(self, height):
        side_h = self.side_edge[:, 0]
        t = self.glass_fraction(side_h)
        edge_x = (1-t)*self.corner_base + t*self.corner_head - self.d['glassCornerBowM']*4*t*(1-t)
        return np.interp(height, side_h, edge_x)

    def apply(self, points, part):
        x, h, z = points.T
        out = points.copy()
        d = self.d
        s = np.minimum(abs(z)/self.width, 1)
        upright = np.clip((h-self.side_sill)/(self.gutter-self.side_sill), 0, 1)
        rise = np.clip((h-self.gutter)/(self.crown-self.gutter), 0, 1)
        falloff = 1 if part == 'face' else self.envelope(x - (self.roof_nose if part == 'roof' else self.side_nose))
        out[:, 1] -= falloff * (d['gutterDropM']*upright + (d['crownDropM']-d['gutterDropM'])*rise)
        # Across the roof's leading ring the sign is slightly proud of the cab corners.
        rim_setback = d['crownSetbackM'] + (d['gutterSetbackM']-d['crownSetbackM'])*s**2
        if part == 'roof':
            out[:, 0] += falloff * rim_setback
        elif part == 'face':
            t = self.glass_fraction(h)
            across_base = np.interp(z, self.base[:,0], self.base[:,1]) - self.corner_base
            out[:,0] = (self.corner_x(h) + (1-t)*across_base - t*d['upperGlassSweepM']*(1-s*s)
                        - (d['glassCenterBowM']-d['glassCornerBowM'])*(1-s*s)*4*t*(1-t))
            arch = np.interp(z, self.rim[:,2], self.rim[:,1])
            cap = np.clip((h - self.gutter)/np.maximum(arch - self.gutter, 1e-6), 0, 1)
            out[:,0] += cap * (self.roof_nose + rim_setback - out[:,0])
            # The lower corners of the original fascia stopped inside the cab's
            # leading edge. Wrap the outer columns onto the actual A-post width.
            side_width = np.interp(h, self.side_edge[:,0], self.side_edge[:,1])
            out[:,2] += np.sign(z)*(side_width - self.width)*s**4
        else:
            out[:,0] += falloff * (self.corner_x(h) - self.side_nose)
        return out
