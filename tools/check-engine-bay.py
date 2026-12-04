"""Check the exported low-bay geometry against the independent view and the donor."""
import json
from pathlib import Path
import runpy
import sys

import numpy as np

from dj_booth import read_accessor
from earl_engine_stereo import EngineStereo, SOURCE
from survey_fit import donor_datums


def verify(model):
    doc = model.doc
    fit = EngineStereo(doc)
    data = json.loads(SOURCE.read_text())
    donor = next(n for n in doc['nodes'] if n['name']=='DONOR_BUS')
    parts = {}
    for i in donor['children']:
        n = doc['nodes'][i]
        if n.get('extras',{}).get('underbody_role') != 'engine_bay':
            continue
        assert n['extras']['road_retained']
        prim, = doc['meshes'][n['mesh']]['primitives']
        assert doc['materials'][prim['material']]['name'].startswith('Workshop_bus_Engine_')
        parts[n['name'].removeprefix('Bus__Engine bay ')] = read_accessor(model,prim['attributes']['POSITION'])
    xyz = np.concatenate(list(parts.values()))
    _,_,axle,bumper = donor_datums(doc)
    assert np.isfinite(xyz).all() and axle < xyz[:,0].min() < xyz[:,0].max() < bumper
    assert xyz[:,1].min() > 0 and xyz[:,1].max() < 1.1
    assert parts['Curb cooler core'][:,2].max() < parts['Stepped lower casting'][:,2].min()
    assert parts['Forward ribbed housing'][:,0].mean() < parts['Stepped lower casting'][:,0].mean()
    assert fit.check['held_out_count'] >= 50 and fit.check['p90_reprojection_px'] < 1
    # Independent of the camera-pose residual: compare actual exported surfaces
    # with the identified features in photo 2. Pixel tolerances include pipe
    # radius and the simplified shape of the display mesh.
    for component,marks,radius in [
        ('Bent cooler crossover',('pipeFirstBand','pipeSecondBand','pipeElbow','pipeTag','pipeSocket'),25),
        ('Stepped lower casting',('blockTip','blockFootFront','blockLip'),40),
        ('Cooler exposed fin rows',('coolerCorner','coolerRibTip'),25)]:
        camera1 = ((parts[component]-fit.offset)/fit.scale) @ fit.axes.T + fit.origin
        camera2 = camera1 @ fit.rotation.T + fit.translation
        assert np.all(camera2[:,2] > 0)
        xy = camera2[:,:2]/camera2[:,2:]*fit.focal + fit.center
        tris = xy.reshape(-1,3,2)
        start,end = tris.reshape(-1,2),np.roll(tris,-1,axis=1).reshape(-1,2)
        edge = end-start
        lengths = np.maximum(1e-12,(edge*edge).sum(axis=1))
        for mark in marks:
            delta = data['landmarks'][mark][2:]-start
            t = np.clip((delta*edge).sum(axis=1)/lengths,0,1)
            distance = np.linalg.norm(delta-t[:,None]*edge,axis=1).min()
            assert distance < radius, (component,mark,distance)
    print(f"Engine underside verified against {fit.check['held_out_count']} held-out ties and photographed component edges.")


if __name__ == '__main__':
    model_type = runpy.run_path(str(Path(__file__).with_name('build-animated-eyes.py')))['Model']
    verify(model_type(Path(sys.argv[1])))

