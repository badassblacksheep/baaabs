"""Rectify the photographed surfaces of Earl's switch cabinet and gauge panel."""
import json
from pathlib import Path

import numpy as np


REFERENCE = Path(__file__).resolve().parents[1] / 'reference/donor-bus/2007-thomas-hdx/cockpit'
SOURCE = json.loads((REFERENCE / 'panels.json').read_text())


def homography(pixels, destination):
    """Least-squares planar projectivity, with centered and scaled inputs."""
    def normalize(points):
        p = np.asarray(points, dtype=float)
        center = p.mean(axis=0)
        scale = np.sqrt(2.) / np.linalg.norm(p-center,axis=1).mean()
        t = np.array([[scale,0,-scale*center[0]],[0,scale,-scale*center[1]],[0,0,1]])
        return (p-center)*scale, t
    a, ta = normalize(pixels)
    b, tb = normalize(destination)
    rows = []
    for (x,y),(u,v) in zip(a,b,strict=True):
        rows.extend(([-x,-y,-1,0,0,0,u*x,u*y,u],
                     [0,0,0,-x,-y,-1,v*x,v*y,v]))
    return np.linalg.solve(tb,np.linalg.svd(rows)[2][-1].reshape(3,3) @ ta)


def project(h, points):
    p = np.asarray(points)
    q = np.concatenate((p,np.ones((*p.shape[:-1],1))),axis=-1) @ h.T
    return q[...,:2]/q[...,2,None]


class CockpitPhotos:
    def __init__(self):
        cluster = SOURCE['cluster']
        w,h = cluster['sizeEstimateM']
        rect = np.array([[-1,1],[1,1],[1,-1],[-1,-1]]) * [w/2,h/2]
        self.cluster_plane = homography(cluster['cornersPx'],rect)
        fit = [p for name,p in cluster['marks'].items() if name not in cluster['checkMarks']]
        self.station_to_closeup = homography(*np.transpose(fit,(1,0,2)))
        self.station_plane = self.cluster_plane @ self.station_to_closeup

        side = SOURCE['side']
        upper,lower = (np.array(side[row+'FrontFirstPx']) for row in ('upper','lower'))
        u = -np.arange(len(upper))*side['pitchEstimateM']
        v = np.full(len(u),side['rowSpacingEstimateM']/2)
        xy = np.vstack((np.column_stack((u,v)),np.column_stack((u,-v))))
        # Use alternating columns as calibration; the interleaved rockers check it.
        use = np.tile(np.arange(len(u))%2==0,2)
        self.side_plane = homography(np.vstack((upper,lower))[use],xy[use])

    def gauge(self, name):
        return project(self.cluster_plane,SOURCE['cluster']['marks'][name][1])

    def side(self, pixels):
        return project(self.side_plane,pixels)

    def check(self):
        c = SOURCE['cluster']
        points = np.array([c['marks'][k] for k in c['checkMarks']])
        err = np.linalg.norm(project(np.linalg.inv(self.station_to_closeup),points[:,1])-points[:,0],axis=1)
        s = SOURCE['side']
        errors = []
        for row,sign in [('upper',1),('lower',-1)]:
            for j,pixel in enumerate(s[row+'FrontFirstPx']):
                if j%2:
                    target = [-j*s['pitchEstimateM'],sign*s['rowSpacingEstimateM']/2]
                    errors.append(np.linalg.norm(project(np.linalg.inv(self.side_plane),target)-pixel))
        return {'gauge_held_out_max_px':float(max(err)), 'rocker_held_out_max_px':float(max(errors))}
