"""Recover Earl's lower engine-bay landmarks from the two November shop photos."""
import json
from pathlib import Path

import numpy as np

from survey_fit import donor_datums


SOURCE = Path(__file__).resolve().parents[1] / 'site/survey-results/earl-engine-stereo.json'


def unit(v):
    return v / np.linalg.norm(v)


class EngineStereo:
    def __init__(self, doc):
        data = json.loads(SOURCE.read_text())
        self.center = np.asarray(data['principalPx'])
        self.focal = data['focalPx']
        self.rotation = np.asarray(data['rotation'])
        self.translation = np.asarray(data['translation'])
        reg = data['registration']
        front = unit(self.rays([reg['longitudinalVanishingPx']])[0])
        flap_rays = self.rays(reg['flapMarksPx'])
        lateral = unit(np.cross(np.cross(*flap_rays[:2]), front))
        # Image left is the driver's side when looking forward from the rear.
        if lateral[0] > 0:
            lateral = -lateral
        up = unit(np.cross(lateral, -front))
        self.axes = np.stack([-front, up, lateral]).T
        ties = np.array(data['fitTies'])
        on_flap = np.zeros(len(ties), dtype=bool)
        for x0,y0,x1,y1 in reg['flapRegionsPx']:
            on_flap |= (ties[:,0]>x0)&(ties[:,0]<x1)&(ties[:,1]>y0)&(ties[:,1]<y1)
        depth = np.median(self.triangulate(ties[on_flap]) @ front)
        left,right,right_inner = flap_rays * (depth / (flap_rays @ front))[:,None]
        nodes = {n['name']: n for n in doc['nodes']}
        def dual_center(side):
            return np.mean([nodes[f'Bus__Rear {kind} {side}']['translation'][2]
                            for kind in ('tire','inner')])
        track = abs(dual_center(1)-dual_center(-1))
        self.scale = track/((left-right) @ lateral)
        self.origin = (left+right)/2 + lateral*((right_inner-right) @ lateral)/2
        axle = donor_datums(doc)[2]
        self.offset = np.array([axle + reg['flapFromAxleM'],0.,0.])
        camera2 = -self.rotation.T @ self.translation
        contact_ray = self.rays([reg['tireContactSecondPx']])[0] @ self.rotation
        along = (axle-self.world(camera2)[0]) / (contact_ray @ self.axes[:,0] * self.scale)
        self.offset[1] = -self.world(camera2+contact_ray*along)[1]
        names = list(data['landmarks'])
        cloud = self.triangulate(np.array([data['landmarks'][name] for name in names]))
        self.points = dict(zip(names, self.world(cloud)))
        # Independent pixel check: these rows were excluded from camera fitting.
        held = ties[::5]
        cloud = self.triangulate(held)
        second = cloud@self.rotation.T+self.translation
        def project(x):
            return self.center+self.focal*x[:,:2]/x[:,2:]
        error = np.maximum(np.linalg.norm(project(cloud)-held[:,:2],axis=1),
                           np.linalg.norm(project(second)-held[:,2:],axis=1))
        self.check = {'held_out_count':len(held), 'median_reprojection_px':float(np.median(error)),
                      'p90_reprojection_px':float(np.percentile(error,90))}

    def rays(self, pixels):
        return np.column_stack(((np.asarray(pixels)-self.center)/self.focal, np.ones(len(pixels))))

    def triangulate(self, pairs):
        a,b = self.rays(pairs[:,:2]), self.rays(pairs[:,2:])
        camera1 = np.eye(3,4)
        camera2 = np.column_stack((self.rotation,self.translation))
        rows = [rays[:,i,None]*cam[2]-cam[i] for rays,cam in ((a,camera1),(b,camera2)) for i in (0,1)]
        homogeneous = np.linalg.svd(np.stack(rows,axis=1))[2][:,-1]
        return homogeneous[:,:3]/homogeneous[:,3:]

    def world(self, p):
        return (p-self.origin)@self.axes*self.scale+self.offset

    def at_plane(self, pixels, axis, value):
        """Back-project a traced contour onto a locally estimated support plane."""
        cam = self.world(np.zeros(3))
        ray = self.rays(pixels) @ self.axes
        return cam + ray*((value-cam[axis])/ray[:,axis])[:,None]

