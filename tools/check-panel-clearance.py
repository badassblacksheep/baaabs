"""Detect surface penetrations and positive-area coplanar overlaps on deployed sheets."""
import argparse
import json
from pathlib import Path
import runpy

import numpy as np

from body_workshop import surfaces, world_meshes
from dj_panel_layout import gltf_coordinates, sheet_sources
from panel_patterns import area, validate_outline
from survey_fit import ROOT

EPS = 2e-6  # Metres, including export precision. A shared seam is permitted.


def coplanar_overlap(a, candidates, normal):
    """Check all six in-plane separating axes for each triangle pair."""
    axis = np.argmax(abs(normal))
    a = np.delete(a,axis,axis=1)
    b = np.delete(candidates,axis,axis=2)
    overlaps = np.ones(len(b),dtype=bool)
    edges = [*np.roll(a,-1,axis=0)-a, *np.moveaxis(np.roll(b,-1,axis=1)-b,1,0)]
    for edge in edges:
        direction = edge[...,::-1]*[1,-1]
        direction /= np.linalg.norm(direction,axis=-1,keepdims=True)
        if direction.ndim == 1:
            x,y = a@direction,b@direction
        else:
            x,y = direction@a.T,(b*direction[:,None]).sum(axis=2)
        overlaps &= np.minimum(x.max(-1),y.max(-1))-np.maximum(x.min(-1),y.min(-1))>EPS
    return overlaps


def section(triangles, distance, axis):
    """Interval on the line shared by the two triangle planes."""
    samples = []
    for i in range(3):
        j = (i+1)%3
        a,b = distance[:,i],distance[:,j]
        fraction = a/np.where(a!=b,a-b,1.)
        point = triangles[:,i]+fraction[:,None]*(triangles[:,j]-triangles[:,i])
        inside = (a!=b)&(fraction>=0)&(fraction<=1)
        samples.append(np.where(inside,(point*axis).sum(1),np.nan))
    return np.nanmin(samples,axis=0),np.nanmax(samples,axis=0)


def crosses_at_edge(tri,distances,mesh,plane_point,normal):
    on = abs(distances)<=EPS
    if np.count_nonzero(on)!=2:
        return False
    edge = tri[on]
    # An interior triangulation edge can lie in the other face's plane.
    # If faces continue through that plane the object genuinely penetrates it.
    near_first = np.linalg.norm(mesh-edge[0],axis=2).min(1)<EPS
    neighbors = mesh[near_first]
    neighbors = neighbors[np.linalg.norm(neighbors-edge[1],axis=2).min(1)<EPS]
    side = (neighbors-plane_point)@normal
    return bool((side<-EPS).any() and (side>EPS).any())


def penetrations(a,b,mesh_a,mesh_b):
    n = np.cross(a[1]-a[0],a[2]-a[0])
    n /= np.linalg.norm(n)
    m = np.cross(b[:,1]-b[:,0],b[:,2]-b[:,0])
    m /= np.linalg.norm(m,axis=1)[:,None]
    db = (b-a[0])@n
    da = np.einsum('ijk,ik->ij',a-b[:,0,None],m)
    parallel = (np.max(abs(db),axis=1)<EPS)&(np.max(abs(da),axis=1)<EPS)
    result = np.zeros(len(b),dtype=bool)
    if parallel.any():
        result[parallel] = coplanar_overlap(a,b[parallel],n)
    through_a = (da.min(1)<-EPS)&(da.max(1)>EPS)
    through_b = (db.min(1)<-EPS)&(db.max(1)>EPS)
    for j in np.flatnonzero(through_b & ((abs(da)<=EPS).sum(1)==2)):
        through_a[j] = crosses_at_edge(a,da[j],mesh_a,b[j,0],m[j])
    for j in np.flatnonzero(through_a & ((abs(db)<=EPS).sum(1)==2)):
        through_b[j] = crosses_at_edge(b[j],db[j],mesh_b(j),a[0],n)
    crossing = through_a & through_b
    da[abs(da)<=EPS] = 0.
    db[abs(db)<=EPS] = 0.
    if crossing.any():
        line = np.cross(n,m[crossing])
        line /= np.linalg.norm(line,axis=1)[:,None]
        x,y = section(np.broadcast_to(a,b[crossing].shape),da[crossing],line)
        z,w = section(b[crossing],db[crossing],line)
        result[crossing] = np.minimum(y,w)-np.maximum(x,z)>EPS
    return result


def encloses(mesh, point):
    """Winding number for a closed oriented mesh around a sheet interior."""
    edges = np.concatenate((mesh[:,[0,1]], mesh[:,[1,2]], mesh[:,[2,0]]))
    ends = np.round(edges,6)
    _, labels = np.unique(ends.reshape(-1,3),axis=0,return_inverse=True)
    _, counts = np.unique(np.sort(labels.reshape(-1,2),axis=1),axis=0,return_counts=True)
    if not np.all(counts==2):
        return False
    a,b,c = np.moveaxis(mesh-point,1,0)
    la,lb,lc = (np.linalg.norm(v,axis=1) for v in (a,b,c))
    numerator = (a*np.cross(b,c)).sum(1)
    denominator = la*lb*lc+(a*b).sum(1)*lc+(b*c).sum(1)*la+(c*a).sum(1)*lb
    return abs(np.arctan2(numerator,denominator).sum())>np.pi


def check_outline(piece, mesh):
    outline = gltf_coordinates(piece['vertices_m'])
    holes = [gltf_coordinates(h) for h in piece['holes_m']]
    center = outline.mean(0)
    axes = np.linalg.svd(outline-center,full_matrices=False)[2]
    flat = (outline-center)@axes[:2].T
    validate_outline(flat,piece['id'])
    cloud = np.unique(mesh.reshape(-1,3),axis=0)
    if max(abs((cloud-center)@axes[-1]))>EPS:
        raise ValueError('exported surface leaves its sheet plane')
    corners = np.vstack([outline,*holes])
    distance = np.linalg.norm(corners[:,None]-cloud[None,:],axis=2)
    if distance.min(1).max()>EPS:
        raise ValueError('an outline or aperture corner is missing in the export')
    blank_area = area(flat)-sum(area((h-center)@axes[:2].T) for h in holes)
    triangle_area = np.linalg.norm(np.cross(mesh[:,1]-mesh[:,0],mesh[:,2]-mesh[:,0]),axis=1).sum()/2
    if abs(blank_area-triangle_area)>EPS*max(1.,blank_area):
        raise ValueError('exported triangle area differs from the perforated outline')


def inspect(model):
    panels = {id(model.doc['nodes'][s['node']]):pid for pid,s in sheet_sources(model).items()}
    names, groups, clouds, sheet_indices = [], [], [], []
    for node,world in world_meshes(model):
        if node.get('extras',{}).get('floor_pose')=='folded':
            continue  # The road configuration stows all sheets.
        index = len(names)
        pid = panels.get(id(node))
        names.append(pid or node['name'])
        if pid:
            sheet_indices.append(index)
        for _,tri in surfaces(model,node,world):
            normals = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
            real = tri[np.linalg.norm(normals,axis=1)>1e-10]
            clouds.append(real)
            groups.extend([index]*len(real))
    triangles = np.vstack(clouds)
    groups = np.array(groups)
    lo,hi = triangles.min(1),triangles.max(1)
    meshes = {i:triangles[groups==i] for i in np.unique(groups)}
    hits = set()
    boxes = {j:(v.min((0,1)),v.max((0,1))) for j,v in meshes.items() if len(v)}
    for i in sheet_indices:
        low,high = boxes[i]
        for j,(lower,upper) in boxes.items():
            if j!=i and np.all(lower<low-EPS) and np.all(upper>high+EPS):
                if encloses(meshes[j],meshes[i][0].mean(0)):
                    hits.add(tuple(sorted((names[i],names[j]))))
        for a in meshes[i]:
            near = np.flatnonzero((groups!=i)&np.all((lo<=a.max(0)+EPS)&(hi>=a.min(0)-EPS),axis=1))
            if len(near):
                mask = penetrations(a,triangles[near],meshes[i],lambda j:meshes[groups[near[j]]])
                for j in np.unique(groups[near[mask]]):
                    hits.add(tuple(sorted((names[i],names[j]))))
    return {names[i]:meshes[i] for i in sheet_indices}, hits


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model',type=Path)
    args = parser.parse_args()
    Model = runpy.run_path(str(ROOT/'tools/build-animated-eyes.py'))['Model']
    sheets,hits = inspect(Model(args.model))
    layout = json.loads((ROOT/'site/assets/earl-panel-layout.json').read_text())
    target = json.loads((ROOT/'site/structural/floor-09/design.json').read_text())['targetPanelCount']
    assert len(sheets)==layout['panel_count']==target
    assert sheets.keys()=={p['id'] for p in layout['pieces']}
    invalid = []
    for piece in layout['pieces']:
        try:
            check_outline(piece,sheets[piece['id']])
        except ValueError as err:
            invalid.append((piece['id'],str(err)))
    for pid,reason in invalid:
        print(pid,reason)
    for pair in sorted(hits):
        print(' × '.join(pair))
    print(f'{len(sheets)} sheets checked, {len(invalid)} invalid outlines, {len(hits)} intersecting object pairs.')
    raise SystemExit(bool(hits or invalid))
