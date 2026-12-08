"""Inspect the actual Rev 18 steel and compute a longitudinal reaction sensitivity."""
import argparse
import json
from pathlib import Path
import runpy

import numpy as np

from body_workshop import surfaces, world_meshes
from field10 import INCH
from seam_truss import obstructed
from survey_deck import mesh_bounds
from survey_fit import ROOT


def footprint_hull(points):
    """Monotone-chain convex hull in the longitudinal/transverse plane."""
    points = sorted(set(map(tuple,points)))
    def chain(points):
        h = []
        for p in points:
            while len(h)>=2:
                a,b = h[-2:]
                if (b[0]-a[0])*(p[1]-a[1])>(b[1]-a[1])*(p[0]-a[0]):
                    break
                h.pop()
            h.append(p)
        return h[:-1]
    return np.asarray(chain(points)+chain(reversed(points)))


def glass_clearance(parts,road):
    # The eye and lenses lie inside the height of both front posts. Test their
    # entire plan-view cones against the full bounding square of each actual HSS.
    eye = road['nominal_eye'](parts,(0,30,0))[[0,2]]
    eyes = eye+np.array([[-.5,-.5],[-.5,.5],[.5,-.5],[.5,.5]])
    posts = [p.box[:,[0,2]] for p in parts if p.meta.get('floor_role')=='corner tube post' and p.meta['end']=='front']
    mirrors = [p for p in parts if p.group=='mirrors' and p.name.endswith('housing')]
    assert len(posts)==len(mirrors)==2
    gaps = []
    for m in mirrors:
        glass = np.concatenate([t for k,t in m.materials.items() if 'glass' in k.lower()]).reshape(-1,3)
        hull = footprint_hull(np.vstack([eyes,glass[:,[0,2]]]))
        edges = np.roll(hull,-1,axis=0)-hull
        axes = np.vstack([np.eye(2),np.stack([edges[:,1],-edges[:,0]],axis=1)])
        axes /= np.linalg.norm(axes,axis=1)[:,None]
        projected = hull@axes.T
        for box in posts:
            center = axes@box.mean(0); half = abs(axes)@((box[1]-box[0])/2)
            gap = np.maximum(center-half-projected.max(0),projected.min(0)-center-half)
            assert gap.max()>0, m.name
            gaps.append(gap.max())
    return float(min(gaps))


def reactions(stations):
    """Continuous constant-EI beam, free end rotations, rigid vertical supports, unit line load."""
    n = len(stations)
    stiffness = np.zeros((n,n)); load = np.zeros(n)
    spans = np.diff(stations)
    for i,L in enumerate(spans):
        stiffness[i:i+2,i:i+2] += np.array([[4,2],[2,4]])/L
        load[i:i+2] += np.array([-1,1])*L**2/12
    theta = np.linalg.solve(stiffness,load)
    forces = np.zeros(n)
    for i,L in enumerate(spans):
        force = 6*(theta[i]+theta[i+1])/L**2
        forces[i:i+2] += [L/2+force,L/2-force]
    np.testing.assert_allclose([sum(forces),forces@stations],[sum(spans),sum(spans)*np.mean(stations[[0,-1]])])
    return np.round(forces/sum(forces)*100,2).tolist()


def inspect(path):
    Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    model = Model(path)
    info = model.doc['scenes'][model.doc['scene']]['extras']
    cfg = json.loads((ROOT/'site'/info['cabin_station_design']).read_text())
    cabin,tube = cfg['cabin'],cfg['cornerTube']
    origin = [info['survey_stations_world_x_m'][0],0,0]
    source = {n['name']:(n,w) for n,w in world_meshes(model)}
    def bounds(name):
        return (mesh_bounds(model,*source[name])-origin)/INCH
    def triangles(name):
        return (np.concatenate([t for _,t in surfaces(model,*source[name])])-origin)/INCH
    def same(a,b):
        np.testing.assert_allclose(a,b,rtol=0,atol=.002)
    def clear(names,obstacles):
        for name in names:
            box = bounds(name)
            for obstacle in obstacles:
                bb = bounds(obstacle)
                if np.any(box[1]<=bb[0]) or np.any(bb[1]<=box[0]):
                    continue
                tri = triangles(obstacle)
                m = np.diag([*(box[1]-box[0]),1.]);m[:3,3] = box.mean(0)
                assert not obstructed(m,tri,(tri.min(1),tri.max(1))), (name,obstacle)
    W,D = cabin['flangeWidth'],cabin['depth']
    xs = []
    station_members = []
    for station in ('forward','aft'):
        prefix = f'Rev 18 | {station} cabin '
        head = bounds(prefix+'header'); station_members.append(prefix+'header')
        sx = head[:,0].mean();xs.append(sx)
        same(head[1,:2]-head[0,:2],[W,D])
        for side in ('driver','passenger'):
            name = prefix+side+' column';station_members.append(name)
            post = bounds(name); shoe = bounds(prefix+side+' rail saddle')
            rail = bounds('Bus__Front chassis section '+side)
            same(post.mean(0)[[0,2]],[sx,rail.mean(0)[2]])
            same(post[1,[0,2]]-post[0,[0,2]],[W,D])
            same([post[0,1],post[1,1],shoe[1,1]],[shoe[1,1],head[0,1],rail[1,1]+cabin['plate']+cabin['bearingRiser']])
            if station=='aft':
                seat = bounds(prefix+side+' joist seat')
                joist = bounds(f"Transverse floor joist {cabin['aftJoist']} | fixed")
                same(seat[:,1],[head[1,1],joist[0,1]])
                same(seat[:,0],joist[:,0])
                # At ceiling level the narrow bearing riser fits the factory rail slot.
                saddle_pts = triangles(prefix+side+' rail saddle').reshape(-1,3)
                ceiling = bounds('Bus__Storage bay '+('driver' if side=='driver' else 'curb')+' ceiling')
                low = saddle_pts[saddle_pts[:,1]<=ceiling[1,1]+.002]
                same([low[:,2].min(),low[:,2].max()],rail[:,2])
                assert rail[1,1]+cabin['bearingRiser']>ceiling[1,1]
            pts = triangles(name).reshape(-1,3)
            same(np.unique(np.round(pts[:,0]-sx,3)),[-W/2,-cabin['web']/2,cabin['web']/2,W/2])
    same(xs,info['corner_supports']['cabin_stations_in'])
    same(xs[1],bounds(f"Transverse floor joist {cabin['aftJoist']} | fixed")[:,0].mean())
    assert bounds('Bus__Driver row 3 seat')[1,0]<xs[0]-W/2<xs[0]+W/2<bounds('DJ lounge / couch')[0,0]
    assert bounds('DJ lounge / couch')[1,0]<xs[1]-W/2<xs[1]+W/2<bounds('Bus__Driver lounge forward seat')[0,0]
    obstacles = [n for n in source if n.startswith(('Generator hoist |','DJ ','Bus__Driver row','Bus__Curb row')) or
                 any(k in n.lower() for k in ('rear wheelhouse','lounge forward seat','lounge aft seat','exit door'))]
    clear(station_members,obstacles)
    posts = [n for n in source if n.endswith(' corner tube')]
    assert len(posts)==4 and not any(n.endswith(' corner angle') for n in source)
    for name in posts:
        bb = bounds(name); sx,sz = bb.mean(0)[[0,2]]
        points = triangles(name).reshape(-1,3)
        # Flat walls on both X and Z have the nominal stock thickness, with an open bore.
        for axis,center in [(0,sx),(2,sz)]:
            half = tube['outside']/2
            flat = points[np.abs(points[:,2-axis]-bb.mean(0)[2-axis])<=half-tube['outsideCornerRadius']+.002]
            same(np.unique((flat[:,axis]-center).round(3)),[-half,-half+tube['nominalWall'],half-tube['nominalWall'],half])
    road = runpy.run_path(str(ROOT/'tools/check-corner-road.py'))
    parts,_,_,_ = road['load_scene'](path)
    gap = glass_clearance(parts,road)
    ends = [bounds('Rev 18 | '+end+' driver corner tube')[:,0].mean() for end in ('front','rear')]
    stations = np.array([ends[0],*xs,ends[1]])
    previous = np.array([-4.75,xs[0],bounds('Bus__Rear bumper')[1,0]+1.5])
    return dict(stationsFromFrontBumperIn=stations.round(3).tolist(),spansIn=np.diff(stations).round(2).tolist(),
                rev17UniformReactionPercent=reactions(previous),rev18UniformReactionPercent=reactions(stations),
                alternate252InUniformReactionPercent=reactions(np.array([ends[0],xs[0],252.,ends[1]])),
                aisleBetweenBareColumnsIn=round(2*abs(bounds('Rev 18 | aft cabin driver column')[0,2]),2),
                mirrorEyePlanHalfRangeIn=.5,minimumMirrorConeSeparatingGapIn=round(gap,3))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',type=Path);parser.add_argument('--write',action='store_true')
    args = parser.parse_args()
    result = inspect(args.model)
    report = ROOT/'site/structural/stations-18/fit.json'
    if args.write:
        report.write_text(json.dumps(result,indent=2)+'\n')
    else:
        assert result==json.loads(report.read_text()),result
    print(json.dumps(result))
